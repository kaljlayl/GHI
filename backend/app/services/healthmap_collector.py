"""
HealthMap collector for disease outbreak surveillance.
Fetches outbreak alerts from HealthMap (healthmap.org) API.

HealthMap is a team of researchers, epidemiologists and software developers
at Boston Children's Hospital, providing real-time intelligence on infectious diseases.
"""

import logging
import os
import re
from html import unescape
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy.orm import Session

from app.services.base_collector import BaseCollector
from app.services.data_standards import GeocodeSource

logger = logging.getLogger(__name__)


class HealthMapCollector(BaseCollector):
    """
    Collector for HealthMap disease outbreak alerts.

    HealthMap aggregates data from multiple sources including:
    - ProMED-mail
    - WHO
    - Google News (multiple languages)
    - Ministry of Health sites
    - Social media and community reports

    On first run (no existing HealthMap signals in DB), fetches historical data
    using HEALTHMAP_INITIAL_INTERVAL (default: 1 month) for backfill.
    """

    SOURCE_NAME = "HealthMap"

    # API endpoint
    ALERTS_URL = "https://www.healthmap.org/getAlerts.php"

    def __init__(self, db: Session):
        min_interval = int(os.getenv("HEALTHMAP_MIN_INTERVAL_MINUTES", "15"))
        super().__init__(db, min_interval_minutes=min_interval)

        self.timeout = int(os.getenv("HEALTHMAP_TIMEOUT_SECONDS", "60"))
        self.time_interval = os.getenv("HEALTHMAP_TIME_INTERVAL", "1 week")
        self.initial_interval = os.getenv("HEALTHMAP_INITIAL_INTERVAL", "1 month")
        self._is_initial_run: Optional[bool] = None

    def _check_is_initial_run(self) -> bool:
        """Check if this is the first run (no existing HealthMap signals)."""
        if self._is_initial_run is None:
            from app.models.schema import Signal
            count = self.db.query(Signal).filter(Signal.source == self.SOURCE_NAME).count()
            self._is_initial_run = count == 0
            if self._is_initial_run:
                logger.info(f"[{self.SOURCE_NAME}] First run detected - will use initial backfill interval: {self.initial_interval}")
        return self._is_initial_run

    async def _fetch_raw_data(self) -> Dict[str, Any]:
        """
        Fetch alerts from HealthMap API.
        Returns JSON response with markers array.

        On first run, uses initial_interval for historical backfill.
        """
        # Determine time interval - use longer period for initial backfill
        is_initial = self._check_is_initial_run()
        time_interval = self.initial_interval if is_initial else self.time_interval

        logger.info(f"[{self.SOURCE_NAME}] Fetching alerts from {self.ALERTS_URL} (interval: {time_interval})")

        params = {
            "locations": "",
            "diseases": "",
            "sources": "",
            "species": "",
            "category[]": ["1", "2", "29"],  # Disease categories
            "vaccines": "",
            "time_interval": time_interval,
            "zoom_lat": "0",
            "zoom_lon": "0",
            "zoom_level": "1",  # Global view
            "displayapi": "",
            "heatscore": "1",
            "partner": "hm",
        }

        headers = {
            "User-Agent": "GHI-PHA Disease Surveillance System/1.0",
            "Accept": "application/json, text/javascript, */*",
            "Referer": "https://www.healthmap.org/en/",
        }

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout,
                follow_redirects=True,
            ) as client:
                response = await client.get(
                    self.ALERTS_URL,
                    params=params,
                    headers=headers,
                )
                response.raise_for_status()

                data = response.json()
                markers = data.get("markers", [])
                logger.info(f"[{self.SOURCE_NAME}] Fetched {len(markers)} location markers")
                return data

        except httpx.HTTPStatusError as e:
            logger.error(f"[{self.SOURCE_NAME}] HTTP error: {e.response.status_code}")
            raise
        except Exception as e:
            logger.error(f"[{self.SOURCE_NAME}] Fetch failed: {e}")
            raise

    def _parse_events(self, raw_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Parse HealthMap markers into event dictionaries.

        Each marker represents a location with potentially multiple diseases
        and multiple alerts. We create separate events for each disease-alert
        combination.
        """
        events = []
        markers = raw_data.get("markers", [])

        for marker in markers:
            marker_events = self._parse_marker(marker)
            events.extend(marker_events)

        logger.info(f"[{self.SOURCE_NAME}] Parsed {len(events)} events from {len(markers)} markers")
        return events

    def _parse_marker(self, marker: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Parse a single marker into one or more events."""
        events = []

        place_name = marker.get("place_name", "")
        lat = marker.get("lat")
        lon = marker.get("lon")
        label = marker.get("label", "")
        html_content = marker.get("html", "")
        alert_ids = marker.get("alertids", [])
        place_id = marker.get("place_id")

        # Parse country and location from place_name
        # Format: "City, Country" or "State, Country" or just "Country"
        country, location = self._parse_place_name(place_name)

        if not country:
            logger.debug(f"[{self.SOURCE_NAME}] Skipping marker with no country: {place_name}")
            return []

        # Parse diseases from label (comma-separated)
        diseases = self._parse_diseases(label)

        if not diseases:
            logger.debug(f"[{self.SOURCE_NAME}] Skipping marker with no diseases: {label}")
            return []

        # Parse articles from HTML
        articles = self._parse_html_articles(html_content)

        # Create events for each disease-article combination
        # If no articles found, create one event per disease with marker info
        if articles:
            for disease in diseases:
                for article in articles:
                    alert_id = article.get("alert_id")
                    if not alert_id and alert_ids:
                        # Use first available alert ID
                        alert_id = alert_ids[0] if isinstance(alert_ids, list) else alert_ids

                    event = {
                        "disease": disease,
                        "country": country,
                        "location": location,
                        "description": article.get("title", f"{disease} alert in {place_name}"),
                        "source_url": article.get("url"),
                        "source_event_id": f"healthmap-{alert_id}" if alert_id else None,
                        "date_reported": article.get("date"),
                        "cases": 0,
                        "deaths": 0,
                        "native_id": alert_id,
                        # Store coordinates to skip geocoding
                        "_latitude": float(lat) if lat else None,
                        "_longitude": float(lon) if lon else None,
                        "_place_id": place_id,
                    }
                    events.append(event)
        else:
            # No articles parsed, create one event per disease
            for i, disease in enumerate(diseases):
                alert_id = None
                if alert_ids:
                    if isinstance(alert_ids, list) and i < len(alert_ids):
                        alert_id = alert_ids[i]
                    elif isinstance(alert_ids, list):
                        alert_id = alert_ids[0]
                    else:
                        alert_id = alert_ids

                event = {
                    "disease": disease,
                    "country": country,
                    "location": location,
                    "description": f"{disease} alert in {place_name}",
                    "source_url": f"https://www.healthmap.org/en/?d={place_id}" if place_id else None,
                    "source_event_id": f"healthmap-{alert_id}" if alert_id else None,
                    "date_reported": None,
                    "cases": 0,
                    "deaths": 0,
                    "native_id": alert_id,
                    "_latitude": float(lat) if lat else None,
                    "_longitude": float(lon) if lon else None,
                    "_place_id": place_id,
                }
                events.append(event)

        return events

    def _parse_place_name(self, place_name: str) -> tuple[Optional[str], Optional[str]]:
        """
        Parse place_name into (country, location).

        Examples:
        - "Florida, United States" -> ("United States", "Florida")
        - "Spain" -> ("Spain", None)
        - "Western Australia, Australia" -> ("Australia", "Western Australia")
        - "São Paulo, Brazil" -> ("Brazil", "São Paulo")
        """
        if not place_name:
            return None, None

        parts = [p.strip() for p in place_name.split(",")]

        if len(parts) == 1:
            # Just country name
            return parts[0], None
        elif len(parts) == 2:
            # Location, Country format
            return parts[1], parts[0]
        elif len(parts) >= 3:
            # City, State, Country or similar
            return parts[-1], ", ".join(parts[:-1])

        return None, None

    def _parse_diseases(self, label: str) -> List[str]:
        """
        Parse comma-separated disease names from label.
        Returns list of cleaned disease names.
        """
        if not label:
            return []

        diseases = []
        for disease in label.split(","):
            disease = disease.strip()
            if disease and len(disease) > 1:
                # Normalize common variations
                disease = self._normalize_disease_name(disease)
                if disease:
                    diseases.append(disease)

        return diseases

    def _normalize_disease_name(self, disease: str) -> Optional[str]:
        """Normalize disease name to standard form."""
        if not disease:
            return None

        # Remove common suffixes/prefixes that don't add value
        disease = disease.strip()

        # Map common variations to standard names
        disease_map = {
            "Coronavirus": "COVID-19",
            "Novel Coronavirus": "COVID-19",
            "2019-nCoV": "COVID-19",
            "SARS-CoV-2": "COVID-19",
            "Flu": "Influenza",
            "Bird Flu": "Avian Influenza",
            "Swine Flu": "Influenza A (H1N1)",
            "Monkeypox": "Mpox",
        }

        return disease_map.get(disease, disease)

    def _parse_html_articles(self, html: str) -> List[Dict[str, Any]]:
        """
        Parse article information from HTML content.

        The HTML typically contains entries like:
        <div>30 Jan 2026</div><a href="url">Title</a>
        """
        articles = []

        if not html:
            return articles

        # Unescape HTML entities
        html = unescape(html)

        # Pattern for dates: "DD Mon YYYY" or "D Mon YYYY"
        date_pattern = re.compile(r"(\d{1,2})\s+(\w{3})\s+(\d{4})")

        # Pattern for links with titles
        link_pattern = re.compile(r'<a[^>]*href=["\']([^"\']+)["\'][^>]*>([^<]+)</a>', re.IGNORECASE)

        # Find all dates and links
        dates = date_pattern.findall(html)
        links = link_pattern.findall(html)

        # Month name to number mapping
        month_map = {
            "jan": "01", "feb": "02", "mar": "03", "apr": "04",
            "may": "05", "jun": "06", "jul": "07", "aug": "08",
            "sep": "09", "oct": "10", "nov": "11", "dec": "12",
        }

        # Match dates with links (they usually appear in order)
        for i, (url, title) in enumerate(links):
            article = {
                "url": url if url.startswith("http") else f"https://www.healthmap.org{url}",
                "title": title.strip(),
                "date": None,
                "alert_id": None,
            }

            # Try to extract alert ID from URL
            alert_match = re.search(r"[?&]alertId=(\d+)", url)
            if alert_match:
                article["alert_id"] = alert_match.group(1)

            # Try to match with a date
            if i < len(dates):
                day, month_str, year = dates[i]
                month = month_map.get(month_str.lower()[:3])
                if month:
                    article["date"] = f"{year}-{month}-{day.zfill(2)}"

            articles.append(article)

        return articles

    async def _normalize_events(self, events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Override to use provided coordinates instead of geocoding.
        """
        normalized = await super()._normalize_events(events)

        # Post-process to use provided coordinates
        for i, event in enumerate(events):
            if i < len(normalized):
                lat = event.get("_latitude")
                lon = event.get("_longitude")
                if lat is not None and lon is not None:
                    normalized[i]["latitude"] = lat
                    normalized[i]["longitude"] = lon
                    normalized[i]["geocode_source"] = GeocodeSource.SOURCE_PROVIDED.value
                    normalized[i]["geocoded_at"] = None  # Not geocoded, coordinates from source

        return normalized
