"""
WHO Disease Outbreak News (DON) collector.
Fetches official WHO disease outbreak reports via their API.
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


class WHODONCollector(BaseCollector):
    """
    Collector for WHO Disease Outbreak News.

    WHO DON provides official reports on outbreaks of international concern.
    Uses the WHO website's news API.
    """

    SOURCE_NAME = "WHO DON"

    def __init__(self, db: Session):
        min_interval = int(os.getenv("WHO_DON_MIN_INTERVAL_MINUTES", "60"))
        super().__init__(db, min_interval_minutes=min_interval)

        self.api_url = os.getenv(
            "WHO_DON_API_URL",
            "https://www.who.int/api/hubs/diseaseoutbreaknews"
        )
        self.timeout = int(os.getenv("WHO_DON_TIMEOUT_SECONDS", "30"))
        self.page_size = int(os.getenv("WHO_DON_PAGE_SIZE", "50"))
        # WHO DON publishing office GUID
        self.publishing_office_guid = os.getenv(
            "WHO_DON_PUBLISHING_OFFICE_GUID",
            "3a8a9c8c-a135-4b9a-a7a8-9a9e3e8e9f2e"  # WHO Global office
        )

    async def _fetch_raw_data(self) -> Dict[str, Any]:
        """Fetch DON articles from WHO API."""
        logger.info(f"[{self.SOURCE_NAME}] Fetching from WHO API: {self.api_url}")

        # OData query parameters for DON articles
        # Use sf_provider for Sitefinity-based API filtering
        params = {
            "sf_provider": "OpenAccessDataProvider",
            "$filter": f"PublishingOffice/OriginalContentId eq '{self.publishing_office_guid}'",
            "$select": "Title,UrlName,PublicationDate,Summary,Country,Disease",
            "$orderby": "PublicationDate desc",
            "$top": str(self.page_size),
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(
                self.api_url,
                params=params,
                headers={
                    "User-Agent": "GHI-PHA Disease Surveillance System/1.0",
                    "Accept": "application/json",
                }
            )
            response.raise_for_status()
            return response.json()

    def _parse_events(self, raw_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Parse WHO API response into event dictionaries."""
        if not raw_data:
            return []

        events: List[Dict[str, Any]] = []

        # WHO API returns data in "value" array
        items = raw_data.get("value", [])
        if not items and isinstance(raw_data, list):
            items = raw_data

        for item in items:
            event = self._parse_item(item)
            if event:
                events.append(event)

        logger.info(f"[{self.SOURCE_NAME}] Parsed {len(events)} DON reports")
        return events

    def _parse_item(self, item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Parse a single DON item into an event dictionary."""
        title = item.get("Title", "")
        url_name = item.get("UrlName", "")
        url_path = item.get("ItemDefaultUrl", "")  # Fallback for old API
        publication_date = item.get("PublicationDate", "")
        summary = item.get("Summary", "")
        # New API fields
        api_country = item.get("Country", "")
        api_disease = item.get("Disease", "")

        if not title:
            return None

        # Use API-provided disease/country if available, else parse from title
        if api_disease and api_country:
            disease = api_disease
            country = api_country
            location = None
        else:
            # Fallback: parse from title for old API responses
            disease, country, location = self._parse_don_title(title)

        if not disease:
            logger.debug(f"[{self.SOURCE_NAME}] Could not parse disease from title: {title}")
            return None

        # For multi-country outbreaks, default country to "Multiple Countries"
        if not country:
            if "multi-country" in title.lower() or "global" in title.lower():
                country = "Multiple Countries"
            else:
                logger.debug(f"[{self.SOURCE_NAME}] Could not parse country from title: {title}")
                return None

        # Build full URL - prefer url_name for new API
        if url_name:
            source_url = f"https://www.who.int/emergencies/disease-outbreak-news/{url_name}"
        elif url_path and not url_path.startswith("http"):
            source_url = f"https://www.who.int{url_path}"
        else:
            source_url = url_path

        # Parse date
        date_reported = None
        if publication_date:
            date_reported = self._parse_who_date(publication_date)

        # Generate event ID from URL
        source_event_id = None
        if url_path:
            # Extract item ID from URL path
            match = re.search(r"/item/([^/]+)$", url_path)
            if match:
                source_event_id = match.group(1)

        return {
            "disease": disease,
            "country": country,
            "location": location,
            "description": title,  # Full title as description
            "source_url": source_url,
            "source_event_id": source_event_id,
            "date_reported": date_reported,
            "cases": 0,  # WHO DON titles don't usually include case counts
            "deaths": 0,
            "native_id": source_event_id,
        }

    def _parse_don_title(self, title: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
        """
        Parse disease and location from WHO DON title.
        Returns (disease, country, location).
        """
        title = title.strip()

        # Remove common prefixes
        prefixes = [
            r"^Disease Outbreak News\s*[-–:]\s*",
            r"^DON\s*[-–:]\s*",
        ]
        for prefix in prefixes:
            title = re.sub(prefix, "", title, flags=re.IGNORECASE)

        # Pattern: "DISEASE in COUNTRY"
        match = re.match(
            r"^(.+?)\s+in\s+(.+?)(?:\s*[-–]\s*(.+))?$",
            title,
            re.IGNORECASE
        )
        if match:
            disease = match.group(1).strip()
            country = match.group(2).strip()
            location = match.group(3).strip() if match.group(3) else None
            return disease, country, location

        # Pattern: "DISEASE - COUNTRY"
        match = re.match(
            r"^(.+?)\s*[-–]\s*([A-Z][A-Za-z\s]+?)(?:\s*[-–:]\s*(.+))?$",
            title
        )
        if match:
            disease = match.group(1).strip()
            country = match.group(2).strip()
            location = match.group(3).strip() if match.group(3) else None
            return disease, country, location

        # Pattern: "Multi-country outbreak of DISEASE"
        match = re.match(
            r"^Multi-country\s+outbreak\s+of\s+(.+)$",
            title,
            re.IGNORECASE
        )
        if match:
            return match.group(1).strip(), None, None

        # Pattern: "DISEASE, COUNTRY"
        match = re.match(r"^(.+?)\s*,\s*([A-Z][A-Za-z\s]+)$", title)
        if match:
            return match.group(1).strip(), match.group(2).strip(), None

        # If we can identify a disease but not country, return disease only
        # Common diseases to look for
        diseases = [
            "Ebola", "Marburg", "COVID-19", "SARS", "MERS", "Cholera",
            "Yellow fever", "Plague", "Anthrax", "Mpox", "Monkeypox",
            "Avian influenza", "H5N1", "H7N9", "Zika", "Dengue",
            "Chikungunya", "Nipah", "Lassa fever", "Rift Valley fever",
            "Measles", "Polio", "Diphtheria", "Meningitis", "Hepatitis",
        ]
        for disease in diseases:
            if disease.lower() in title.lower():
                return disease, None, None

        return None, None, None

    def _parse_who_date(self, date_str: str) -> Optional[str]:
        """Parse WHO date format to ISO format."""
        if not date_str:
            return None

        # Try ISO format
        try:
            if "T" in date_str:
                dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
                return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass

        # Try common formats
        formats = [
            "%Y-%m-%d",
            "%d %B %Y",
            "%B %d, %Y",
            "%d/%m/%Y",
        ]
        for fmt in formats:
            try:
                dt = datetime.strptime(date_str.strip(), fmt)
                return dt.strftime("%Y-%m-%d")
            except ValueError:
                continue

        return None
