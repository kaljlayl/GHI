"""
ECDC (European Centre for Disease Prevention and Control) collector.
Fetches disease threats and outbreak reports from EU Open Data Portal API.

Updated: Uses the stable EU Open Data CKAN API instead of unreliable RSS feeds.
"""

import logging
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy.orm import Session

from app.services.base_collector import BaseCollector

logger = logging.getLogger(__name__)


class ECDCCollector(BaseCollector):
    """
    Collector for ECDC Communicable Disease Threats Reports.

    ECDC publishes weekly threat reports covering communicable diseases
    of concern to the EU/EEA. This collector uses the EU Open Data Portal
    API (data.europa.eu) which provides stable, structured access to ECDC datasets.
    """

    SOURCE_NAME = "ECDC"

    def __init__(self, db: Session):
        min_interval = int(os.getenv("ECDC_MIN_INTERVAL_MINUTES", "120"))
        super().__init__(db, min_interval_minutes=min_interval)

        # EU Open Data Portal search API
        self.api_url = os.getenv(
            "ECDC_API_URL",
            "https://data.europa.eu/api/hub/search/search"
        )
        # Direct ECDC dataset endpoint (alternative)
        self.ecdc_dataset_url = os.getenv(
            "ECDC_DATASET_URL",
            "https://data.europa.eu/api/hub/search/datasets"
        )
        self.timeout = int(os.getenv("ECDC_TIMEOUT_SECONDS", "30"))
        # Search queries for ECDC disease data
        self.search_queries = [
            "Communicable disease threats report",
            "ECDC weekly surveillance",
            "disease outbreak ECDC",
        ]

    async def _fetch_raw_data(self) -> Dict[str, Any]:
        """Fetch ECDC datasets from EU Open Data Portal API."""
        logger.info(f"[{self.SOURCE_NAME}] Fetching from EU Open Data Portal API")

        all_results = []

        async with httpx.AsyncClient(
            timeout=self.timeout,
            follow_redirects=True
        ) as client:
            # Search for ECDC disease-related datasets
            for query in self.search_queries:
                try:
                    params = {
                        "q": query,
                        "filter": "dataset",
                        "facets": '{"publisher":["European Centre for Disease Prevention and Control"]}',
                        "limit": 20,
                    }

                    response = await client.get(
                        self.api_url,
                        params=params,
                        headers={
                            "User-Agent": "GHI-PHA Disease Surveillance System/1.0",
                            "Accept": "application/json",
                        }
                    )

                    if response.status_code == 200:
                        data = response.json()
                        results = data.get("result", {}).get("results", [])
                        all_results.extend(results)
                        logger.info(f"[{self.SOURCE_NAME}] Query '{query}' returned {len(results)} datasets")
                    else:
                        logger.warning(f"[{self.SOURCE_NAME}] Query '{query}' returned status {response.status_code}")

                except Exception as e:
                    logger.warning(f"[{self.SOURCE_NAME}] Query '{query}' failed: {e}")
                    continue

        # Deduplicate by dataset ID
        seen_ids = set()
        unique_results = []
        for result in all_results:
            dataset_id = result.get("id")
            if dataset_id and dataset_id not in seen_ids:
                seen_ids.add(dataset_id)
                unique_results.append(result)

        logger.info(f"[{self.SOURCE_NAME}] Total unique datasets found: {len(unique_results)}")
        return {"datasets": unique_results}

    def _parse_events(self, raw_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Parse EU Open Data Portal API response into event dictionaries."""
        if not raw_data:
            return []

        events: List[Dict[str, Any]] = []
        datasets = raw_data.get("datasets", [])

        for dataset in datasets:
            parsed_events = self._parse_dataset(dataset)
            events.extend(parsed_events)

        logger.info(f"[{self.SOURCE_NAME}] Parsed {len(events)} events from {len(datasets)} datasets")
        return events

    def _parse_dataset(self, dataset: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Parse a single dataset into event dictionaries.
        May return multiple events if the dataset contains multiple diseases.
        """
        events: List[Dict[str, Any]] = []

        # Extract dataset metadata
        dataset_id = dataset.get("id", "")
        title = dataset.get("title", {})
        title_en = title.get("en", "") if isinstance(title, dict) else str(title)

        description = dataset.get("description", {})
        description_en = description.get("en", "") if isinstance(description, dict) else str(description)

        # Get modification/publication date
        modified = dataset.get("modification_date") or dataset.get("issued")

        # Build source URL
        source_url = f"https://data.europa.eu/data/datasets/{dataset_id}"

        if not title_en:
            return events

        # Check if this is a CDTR (Communicable Disease Threats Report)
        if "communicable disease threats" in title_en.lower():
            date_reported = self._parse_eu_date(modified)

            # Extract diseases mentioned in description or title
            diseases = self._extract_diseases_from_text(f"{title_en} {description_en}")

            if diseases:
                for disease_info in diseases:
                    events.append({
                        "disease": disease_info["disease"],
                        "country": "European Union",
                        "location": None,
                        "description": f"ECDC Weekly Threat Report: {disease_info['disease']}. {title_en}",
                        "source_url": source_url,
                        "source_event_id": f"{dataset_id}-{disease_info['disease'].lower().replace(' ', '-')}",
                        "date_reported": date_reported,
                        "cases": disease_info.get("cases", 0),
                        "deaths": disease_info.get("deaths", 0),
                        "native_id": dataset_id,
                    })
            else:
                # If no specific diseases found, create a general event
                events.append({
                    "disease": "Multiple (CDTR)",
                    "country": "European Union",
                    "location": None,
                    "description": f"ECDC Weekly Threat Report: {title_en}",
                    "source_url": source_url,
                    "source_event_id": dataset_id,
                    "date_reported": date_reported,
                    "cases": 0,
                    "deaths": 0,
                    "native_id": dataset_id,
                })
        else:
            # Regular dataset - try to parse disease and location
            disease, country, location = self._parse_title(title_en)

            if disease:
                date_reported = self._parse_eu_date(modified)

                events.append({
                    "disease": disease,
                    "country": country or "European Union",
                    "location": location,
                    "description": description_en[:500] if description_en else title_en,
                    "source_url": source_url,
                    "source_event_id": dataset_id,
                    "date_reported": date_reported,
                    "cases": 0,
                    "deaths": 0,
                    "native_id": dataset_id,
                })

        return events

    def _parse_title(self, title: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
        """
        Parse disease and location from ECDC dataset title.
        Returns (disease, country, location).
        """
        title = title.strip()

        # Pattern: "DISEASE in COUNTRY"
        match = re.match(
            r"^(.+?)\s+in\s+([A-Z][A-Za-z\s]+?)(?:\s*[-–:]\s*(.+))?$",
            title,
            re.IGNORECASE
        )
        if match:
            return match.group(1).strip(), match.group(2).strip(), match.group(3) if match.group(3) else None

        # Pattern: "DISEASE - COUNTRY"
        match = re.match(
            r"^(.+?)\s*[-–]\s*([A-Z][A-Za-z\s]+?)$",
            title
        )
        if match:
            return match.group(1).strip(), match.group(2).strip(), None

        # Look for known diseases in title
        diseases = self._get_disease_list()
        title_lower = title.lower()
        for disease in diseases:
            if disease.lower() in title_lower:
                return disease, None, None

        return None, None, None

    def _extract_diseases_from_text(self, text: str) -> List[Dict[str, Any]]:
        """
        Extract disease mentions from text.
        Returns list of dicts with disease info.
        """
        diseases: List[Dict[str, Any]] = []
        disease_list = self._get_disease_list()

        text_lower = text.lower()

        for disease in disease_list:
            if disease.lower() in text_lower:
                # Try to extract case numbers for this disease
                cases = 0
                deaths = 0

                # Look for numbers near the disease mention
                pattern = rf"{re.escape(disease)}[^.]*?(\d+)\s*cases?"
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    cases = int(match.group(1))

                pattern = rf"{re.escape(disease)}[^.]*?(\d+)\s*deaths?"
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    deaths = int(match.group(1))

                diseases.append({
                    "disease": disease,
                    "cases": cases,
                    "deaths": deaths,
                })

        return diseases

    def _get_disease_list(self) -> List[str]:
        """Return list of diseases to look for in ECDC reports."""
        return [
            # Respiratory
            "COVID-19", "Influenza", "SARS", "MERS", "RSV",
            # Vector-borne
            "Dengue", "Chikungunya", "Zika", "West Nile virus", "Malaria",
            "Yellow fever", "Tick-borne encephalitis",
            # Vaccine-preventable
            "Measles", "Mumps", "Rubella", "Pertussis", "Diphtheria",
            "Polio", "Tetanus", "Hepatitis A", "Hepatitis B",
            # Gastrointestinal
            "Salmonella", "Listeria", "E. coli", "Campylobacter",
            "Norovirus", "Cholera", "Shigella",
            # Hemorrhagic fevers
            "Ebola", "Marburg", "Lassa fever", "Crimean-Congo hemorrhagic fever",
            # Other
            "Mpox", "Monkeypox", "Meningococcal disease", "Legionella",
            "Tuberculosis", "HIV", "Rabies", "Anthrax", "Botulism",
        ]

    def _parse_eu_date(self, date_str: Optional[str]) -> Optional[str]:
        """Parse EU Open Data date format to ISO format."""
        if not date_str:
            return None

        # Try ISO format
        try:
            if "T" in str(date_str):
                dt = datetime.fromisoformat(str(date_str).replace("Z", "+00:00"))
                return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass

        # Try common formats
        formats = [
            "%Y-%m-%d",
            "%Y-%m-%dT%H:%M:%S",
            "%d/%m/%Y",
            "%d %B %Y",
        ]
        for fmt in formats:
            try:
                dt = datetime.strptime(str(date_str).strip()[:10], fmt)
                return dt.strftime("%Y-%m-%d")
            except ValueError:
                continue

        return None
