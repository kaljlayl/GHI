"""
CDC NNDSS (National Notifiable Diseases Surveillance System) collector.
Fetches disease surveillance data from CDC's Socrata data portal.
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


class CDCNNDSSCollector(BaseCollector):
    """
    Collector for CDC NNDSS surveillance data.

    CDC NNDSS provides weekly counts of notifiable diseases
    from US states and territories via the Socrata open data platform.
    """

    SOURCE_NAME = "CDC NNDSS"

    # Common NNDSS dataset IDs on data.cdc.gov
    # These may need to be updated as CDC publishes new datasets
    DATASET_IDS = {
        "current_week": "x9gk-5huc",  # NNDSS - Weekly Tables
        "annual": "pb4z-432k",  # NNDSS - Annual Tables
    }

    def __init__(self, db: Session):
        min_interval = int(os.getenv("CDC_NNDSS_MIN_INTERVAL_MINUTES", "720"))
        super().__init__(db, min_interval_minutes=min_interval)

        self.base_url = os.getenv(
            "CDC_NNDSS_BASE_URL",
            "https://data.cdc.gov/resource"
        )
        self.dataset_id = os.getenv(
            "CDC_NNDSS_DATASET_ID",
            self.DATASET_IDS["current_week"]
        )
        self.timeout = int(os.getenv("CDC_NNDSS_TIMEOUT_SECONDS", "60"))
        self.page_size = int(os.getenv("CDC_NNDSS_PAGE_SIZE", "1000"))
        self.app_token = os.getenv("CDC_SOCRATA_APP_TOKEN", "")

    async def _fetch_raw_data(self) -> List[Dict[str, Any]]:
        """Fetch NNDSS data from CDC Socrata API."""
        url = f"{self.base_url}/{self.dataset_id}.json"
        logger.info(f"[{self.SOURCE_NAME}] Fetching from CDC API: {url}")

        # Build SoQL query for recent data
        params = {
            "$limit": str(self.page_size),
            "$order": "mmwr_year DESC, mmwr_week DESC",
        }

        headers = {
            "User-Agent": "GHI-PHA Disease Surveillance System/1.0",
            "Accept": "application/json",
        }

        # Add app token if configured (increases rate limits)
        if self.app_token:
            headers["X-App-Token"] = self.app_token

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(url, params=params, headers=headers)
            response.raise_for_status()
            return response.json()

    def _parse_events(self, raw_data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Parse Socrata API response into event dictionaries."""
        if not raw_data:
            return []

        events: List[Dict[str, Any]] = []

        for record in raw_data:
            event = self._parse_record(record)
            if event:
                events.append(event)

        logger.info(f"[{self.SOURCE_NAME}] Parsed {len(events)} records")
        return events

    def _parse_record(self, record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Parse a single NNDSS record into an event dictionary."""
        # NNDSS records typically have these fields:
        # - disease: Disease name
        # - reporting_area: State/territory name
        # - mmwr_year: Year
        # - mmwr_week: MMWR week number
        # - current_week: Cases this week
        # - cum_2024: Cumulative cases for year

        disease = record.get("disease") or record.get("label")
        reporting_area = record.get("reporting_area") or record.get("location1")
        mmwr_year = record.get("mmwr_year")
        mmwr_week = record.get("mmwr_week")
        current_week_cases = record.get("current_week")
        cumulative_cases = record.get(f"cum_{mmwr_year}")

        if not disease:
            return None

        # Skip "Total" or aggregate rows
        if disease.lower() in ["total", "all", "unknown"]:
            return None

        # Clean disease name
        disease = self._clean_disease_name(disease)

        # Determine country and location
        country = "United States"
        location = self._normalize_reporting_area(reporting_area)

        # Parse case counts
        cases = self._parse_case_count(current_week_cases)
        cumulative = self._parse_case_count(cumulative_cases)

        # Skip records with no cases
        if cases == 0 and cumulative == 0:
            return None

        # Calculate date from MMWR week
        date_reported = None
        if mmwr_year and mmwr_week:
            date_reported = self._mmwr_week_to_date(int(mmwr_year), int(mmwr_week))

        # Generate event ID
        source_event_id = f"{mmwr_year}-W{mmwr_week}-{disease}-{reporting_area}"

        return {
            "disease": disease,
            "country": country,
            "location": location,
            "description": f"NNDSS Week {mmwr_week}, {mmwr_year}: {cases} new cases of {disease} in {location}. Cumulative: {cumulative}",
            "source_url": f"https://data.cdc.gov/d/{self.dataset_id}",
            "source_event_id": source_event_id,
            "date_reported": date_reported,
            "cases": cases,
            "deaths": 0,  # NNDSS typically doesn't include deaths
            "native_id": source_event_id,
            "mmwr_year": mmwr_year,
            "mmwr_week": mmwr_week,
            "cumulative_cases": cumulative,
        }

    def _clean_disease_name(self, disease: str) -> str:
        """Clean and normalize disease name."""
        if not disease:
            return ""

        # Remove footnote markers
        disease = re.sub(r"\s*[\*†‡§¶#]+\s*$", "", disease)
        disease = re.sub(r"\s*\(\d+\)\s*$", "", disease)

        # Normalize common disease names
        normalizations = {
            "salmonellosis": "Salmonella",
            "shigellosis": "Shigella",
            "campylobacteriosis": "Campylobacter",
            "cryptosporidiosis": "Cryptosporidium",
            "giardiasis": "Giardia",
            "legionellosis": "Legionella",
            "listeriosis": "Listeria",
            "pertussis": "Whooping Cough (Pertussis)",
            "varicella": "Chickenpox (Varicella)",
        }

        disease_lower = disease.lower().strip()
        if disease_lower in normalizations:
            return normalizations[disease_lower]

        return disease.strip()

    def _normalize_reporting_area(self, area: Optional[str]) -> Optional[str]:
        """Normalize reporting area name."""
        if not area:
            return None

        # Map common abbreviations and variations
        state_names = {
            "NYC": "New York City",
            "DC": "District of Columbia",
            "PR": "Puerto Rico",
            "VI": "Virgin Islands",
            "GU": "Guam",
            "AS": "American Samoa",
            "MP": "Northern Mariana Islands",
        }

        area = area.strip()
        if area.upper() in state_names:
            return state_names[area.upper()]

        return area

    def _parse_case_count(self, value: Any) -> int:
        """Parse case count from various formats."""
        if value is None:
            return 0

        if isinstance(value, (int, float)):
            return int(value)

        if isinstance(value, str):
            # Handle special markers
            value = value.strip()
            if value in ["-", "U", "N", "NN", "", "—"]:
                return 0

            # Remove commas and parse
            try:
                return int(value.replace(",", ""))
            except ValueError:
                return 0

        return 0

    def _mmwr_week_to_date(self, year: int, week: int) -> str:
        """
        Convert MMWR year and week to approximate date.
        MMWR weeks start on Sunday and week 1 is the first week with 4+ days in January.
        """
        from datetime import date, timedelta

        # Find the first Sunday of the MMWR year
        jan1 = date(year, 1, 1)
        # Days until first Sunday (0 = Monday in weekday())
        days_to_sunday = (6 - jan1.weekday()) % 7

        # If Jan 1 is a Sunday, Monday, Tuesday, or Wednesday, week 1 starts that week
        # Otherwise, week 1 starts the following week
        if jan1.weekday() <= 3:  # Mon-Thu
            first_mmwr_sunday = jan1 - timedelta(days=(jan1.weekday() + 1) % 7)
        else:  # Fri-Sun
            first_mmwr_sunday = jan1 + timedelta(days=days_to_sunday)

        # Calculate date of the given MMWR week
        target_date = first_mmwr_sunday + timedelta(weeks=week - 1)

        return target_date.strftime("%Y-%m-%d")
