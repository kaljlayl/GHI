"""
ECDC RSS Feed collector for disease outbreak surveillance.
Fetches disease-specific alerts from ECDC RSS feeds.

Verified from https://www.ecdc.europa.eu/en/rss-feeds (Jan 2026):
- Avian influenza: https://www.ecdc.europa.eu/en/taxonomy/term/323/feed
- COVID-19 pandemic: https://www.ecdc.europa.eu/en/taxonomy/term/2942/feed
- Mpox (Monkeypox): https://www.ecdc.europa.eu/en/taxonomy/term/2794/feed
- West Nile virus: https://www.ecdc.europa.eu/en/taxonomy/term/197/feed
- Epidemiological updates: https://www.ecdc.europa.eu/en/taxonomy/term/1310/feed
- Communicable disease threats: https://www.ecdc.europa.eu/en/taxonomy/term/1505/feed
- Risk assessments: https://www.ecdc.europa.eu/en/taxonomy/term/1295/feed
- Surveillance reports: https://www.ecdc.europa.eu/en/taxonomy/term/1253/feed
"""

import hashlib
import logging
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional
from xml.etree import ElementTree

import httpx
from sqlalchemy.orm import Session

from app.services.base_collector import BaseCollector

logger = logging.getLogger(__name__)

# Default ECDC RSS feeds to poll (verified from https://www.ecdc.europa.eu/en/rss-feeds)
DEFAULT_ECDC_FEEDS = {
    "avian_influenza": {
        "url": "https://www.ecdc.europa.eu/en/taxonomy/term/323/feed",
        "disease": "Avian Influenza",
    },
    "covid19": {
        "url": "https://www.ecdc.europa.eu/en/taxonomy/term/2942/feed",
        "disease": "COVID-19",
    },
    "mpox": {
        "url": "https://www.ecdc.europa.eu/en/taxonomy/term/2794/feed",
        "disease": "Mpox",
    },
    "west_nile": {
        "url": "https://www.ecdc.europa.eu/en/taxonomy/term/197/feed",
        "disease": "West Nile Virus",
    },
    "epidemiological": {
        "url": "https://www.ecdc.europa.eu/en/taxonomy/term/1310/feed",
        "disease": None,  # Multiple diseases
    },
    "threats": {
        "url": "https://www.ecdc.europa.eu/en/taxonomy/term/1505/feed",
        "disease": None,  # Communicable disease threats report
    },
    "risk_assessments": {
        "url": "https://www.ecdc.europa.eu/en/taxonomy/term/1295/feed",
        "disease": None,  # Risk assessments
    },
    "surveillance": {
        "url": "https://www.ecdc.europa.eu/en/taxonomy/term/1253/feed",
        "disease": None,  # Surveillance reports
    },
}


class ECDCRSSCollector(BaseCollector):
    """
    Collector for ECDC RSS feeds.

    ECDC (European Centre for Disease Prevention and Control) publishes
    disease-specific RSS feeds with outbreak news, epidemiological updates,
    and surveillance reports.
    """

    SOURCE_NAME = "ECDC-RSS"

    def __init__(self, db: Session):
        min_interval = int(os.getenv("ECDC_RSS_MIN_INTERVAL_MINUTES", "60"))
        super().__init__(db, min_interval_minutes=min_interval)

        self.timeout = int(os.getenv("ECDC_RSS_TIMEOUT_SECONDS", "30"))

        # Parse enabled feeds from environment or use defaults
        self.feeds = self._parse_feed_config()

    def _parse_feed_config(self) -> Dict[str, Dict[str, Any]]:
        """Parse feed configuration from environment."""
        # Check for custom feed list
        custom_feeds = os.getenv("ECDC_RSS_FEEDS")
        if custom_feeds:
            # Format: "avian_influenza,covid19,mpox" (comma-separated keys)
            enabled_keys = [k.strip() for k in custom_feeds.split(",")]
            return {k: v for k, v in DEFAULT_ECDC_FEEDS.items() if k in enabled_keys}

        # Check for disabled feeds
        disabled = os.getenv("ECDC_RSS_DISABLED_FEEDS", "")
        if disabled:
            disabled_keys = [k.strip() for k in disabled.split(",")]
            return {k: v for k, v in DEFAULT_ECDC_FEEDS.items() if k not in disabled_keys}

        return DEFAULT_ECDC_FEEDS.copy()

    async def _fetch_raw_data(self) -> Dict[str, Any]:
        """Fetch RSS data from all configured ECDC feeds."""
        logger.info(f"[{self.SOURCE_NAME}] Fetching from {len(self.feeds)} RSS feeds")

        all_items: List[Dict[str, Any]] = []

        async with httpx.AsyncClient(
            timeout=self.timeout,
            follow_redirects=True,
            max_redirects=5
        ) as client:
            for feed_key, feed_config in self.feeds.items():
                try:
                    response = await client.get(
                        feed_config["url"],
                        headers={
                            "User-Agent": "GHI Disease Surveillance System/1.0",
                            "Accept": "application/rss+xml, application/xml, text/xml, */*",
                        }
                    )
                    response.raise_for_status()

                    items = self._parse_rss_feed(
                        response.text,
                        feed_key,
                        feed_config.get("disease")
                    )
                    all_items.extend(items)
                    logger.info(f"[{self.SOURCE_NAME}] Feed '{feed_key}' returned {len(items)} items")

                except Exception as e:
                    logger.warning(f"[{self.SOURCE_NAME}] Feed '{feed_key}' failed: {e}")
                    continue

        logger.info(f"[{self.SOURCE_NAME}] Total items fetched: {len(all_items)}")
        return {"items": all_items}

    def _parse_rss_feed(
        self,
        rss_content: str,
        feed_key: str,
        default_disease: Optional[str]
    ) -> List[Dict[str, Any]]:
        """Parse RSS feed content into item dictionaries."""
        items: List[Dict[str, Any]] = []

        try:
            root = ElementTree.fromstring(rss_content)
        except ElementTree.ParseError as e:
            logger.error(f"[{self.SOURCE_NAME}] Failed to parse RSS for {feed_key}: {e}")
            return []

        # Handle both RSS 2.0 and Atom formats
        channel = root.find("channel")
        if channel is not None:
            # RSS 2.0 format
            rss_items = channel.findall("item")
        else:
            # Try Atom format
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            rss_items = root.findall("atom:entry", ns)
            if not rss_items:
                rss_items = root.findall(".//{http://www.w3.org/2005/Atom}entry")

        for item in rss_items:
            parsed = self._parse_rss_item(item, feed_key, default_disease)
            if parsed:
                items.append(parsed)

        return items

    def _parse_rss_item(
        self,
        item: ElementTree.Element,
        feed_key: str,
        default_disease: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        """Parse a single RSS item."""
        # Get basic fields (handle both RSS 2.0 and Atom)
        title = self._get_element_text(item, "title")
        link = self._get_element_text(item, "link")
        description = self._get_element_text(item, "description")
        pub_date = self._get_element_text(item, "pubDate") or self._get_element_text(item, "published")
        guid = self._get_element_text(item, "guid") or self._get_element_text(item, "id")

        # Atom links are attributes
        if not link:
            link_elem = item.find("link")
            if link_elem is not None:
                link = link_elem.get("href")
            # Try Atom namespace
            if not link:
                ns = {"atom": "http://www.w3.org/2005/Atom"}
                link_elem = item.find("atom:link", ns)
                if link_elem is not None:
                    link = link_elem.get("href")

        if not title:
            return None

        # Parse disease and location from title
        disease, country, location = self._parse_title(title, default_disease)

        if not disease:
            # Use default disease from feed config or skip
            if default_disease:
                disease = default_disease
            else:
                disease = self._extract_disease_from_text(f"{title} {description or ''}")
                if not disease:
                    disease = "Unknown"

        # Default country to European Union for ECDC
        if not country:
            country = self._extract_country_from_text(f"{title} {description or ''}")
            if not country:
                country = "European Union"

        # Parse publication date
        date_reported = None
        if pub_date:
            date_reported = self._parse_rss_date(pub_date)

        # Generate unique ID
        source_event_id = None
        if guid:
            # Extract ID from GUID or use hash
            match = re.search(r"node/(\d+)", guid)
            if match:
                source_event_id = f"ecdc-rss-{match.group(1)}"
            else:
                source_event_id = f"ecdc-rss-{hashlib.md5(guid.encode()).hexdigest()[:12]}"
        elif link:
            source_event_id = f"ecdc-rss-{hashlib.md5(link.encode()).hexdigest()[:12]}"

        # Extract case/death counts from description
        cases, deaths = self._extract_numbers(description or "")

        return {
            "disease": disease,
            "country": country,
            "location": location,
            "description": self._clean_html(description) if description else title,
            "source_url": link,
            "source_event_id": source_event_id,
            "date_reported": date_reported,
            "cases": cases,
            "deaths": deaths,
            "native_id": guid or link,
            "feed_key": feed_key,
        }

    def _parse_events(self, raw_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Parse raw RSS data into event dictionaries."""
        if not raw_data:
            return []

        items = raw_data.get("items", [])
        logger.info(f"[{self.SOURCE_NAME}] Processing {len(items)} RSS items")
        return items

    def _parse_title(
        self,
        title: str,
        default_disease: Optional[str]
    ) -> tuple[Optional[str], Optional[str], Optional[str]]:
        """
        Parse disease and location from ECDC RSS item title.
        Returns (disease, country, location).
        """
        title = title.strip()

        # Common ECDC title patterns:
        # "Avian influenza overview December 2025 - January 2026"
        # "Weekly threats report, week 52"
        # "Mpox situation update, 15 January 2026"
        # "COVID-19 situation in the EU/EEA"

        # Pattern: "DISEASE in COUNTRY" or "DISEASE - COUNTRY"
        patterns = [
            r"^(.+?)\s+(?:in|:)\s+(?:the\s+)?([A-Z][A-Za-z/]+(?:\s+[A-Za-z/]+)*)(?:\s*[-–,]|$)",
            r"^(.+?)\s*[-–]\s*([A-Z][A-Za-z\s]+?)(?:\s*[-–,]|$)",
        ]

        for pattern in patterns:
            match = re.match(pattern, title, re.IGNORECASE)
            if match:
                disease = match.group(1).strip()
                country = match.group(2).strip()
                # Clean up disease name
                disease = re.sub(r"\s+(?:overview|update|situation|report).*$", "", disease, flags=re.IGNORECASE)
                return disease, country, None

        # If we have a default disease, try to find just location
        if default_disease:
            # Look for country mentions
            country = self._extract_country_from_text(title)
            return default_disease, country, None

        # Try to extract disease from title
        disease = self._extract_disease_from_text(title)
        if disease:
            return disease, None, None

        return None, None, None

    def _extract_disease_from_text(self, text: str) -> Optional[str]:
        """Extract disease name from text."""
        diseases = self._get_disease_list()
        text_lower = text.lower()

        for disease in diseases:
            if disease.lower() in text_lower:
                return disease

        return None

    def _extract_country_from_text(self, text: str) -> Optional[str]:
        """Extract country name from text."""
        # Common European countries and regions
        countries = [
            "European Union", "EU/EEA", "EU", "EEA",
            "Germany", "France", "Italy", "Spain", "Poland", "Romania",
            "Netherlands", "Belgium", "Greece", "Czech Republic", "Portugal",
            "Sweden", "Hungary", "Austria", "Bulgaria", "Denmark", "Finland",
            "Slovakia", "Ireland", "Croatia", "Lithuania", "Slovenia", "Latvia",
            "Estonia", "Cyprus", "Luxembourg", "Malta",
            # Non-EU but ECDC coverage
            "Norway", "Iceland", "Liechtenstein", "Switzerland",
            "United Kingdom", "UK",
        ]

        text_lower = text.lower()
        for country in countries:
            if country.lower() in text_lower:
                return country

        return None

    def _get_disease_list(self) -> List[str]:
        """Return list of diseases to look for."""
        return [
            # From feed names
            "Avian Influenza", "Avian flu", "H5N1", "H5N8",
            "COVID-19", "SARS-CoV-2", "Coronavirus",
            "Mpox", "Monkeypox",
            "West Nile Virus", "West Nile fever",
            # Other common ECDC diseases
            "Influenza", "Seasonal flu",
            "Measles", "Mumps", "Rubella",
            "Dengue", "Chikungunya", "Zika",
            "Legionella", "Legionnaires",
            "Salmonella", "Listeria", "E. coli",
            "Hepatitis A", "Hepatitis B", "Hepatitis C",
            "Tuberculosis", "TB",
            "HIV", "AIDS",
            "Rabies", "Anthrax",
            "Tick-borne encephalitis", "TBE",
            "Meningococcal disease",
        ]

    def _extract_numbers(self, text: str) -> tuple[int, int]:
        """Extract case and death counts from text."""
        cases = 0
        deaths = 0

        # Case patterns
        case_patterns = [
            r"(\d[\d,]*)\s*(?:cases?|confirmed|infections?|patients?)",
            r"(?:cases?|confirmed|infections?)\s*[:\s]*(\d[\d,]*)",
            r"total\s+of\s+(\d[\d,]*)",
        ]
        for pattern in case_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                cases = int(match.group(1).replace(",", ""))
                break

        # Death patterns
        death_patterns = [
            r"(\d[\d,]*)\s*(?:deaths?|fatalities|died|fatal)",
            r"(?:deaths?|fatalities)\s*[:\s]*(\d[\d,]*)",
        ]
        for pattern in death_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                deaths = int(match.group(1).replace(",", ""))
                break

        return cases, deaths

    def _parse_rss_date(self, date_str: str) -> Optional[str]:
        """Parse RSS date formats to ISO format."""
        import email.utils

        # Try RFC 822 format (standard RSS)
        try:
            parsed = email.utils.parsedate_to_datetime(date_str)
            return parsed.strftime("%Y-%m-%d")
        except Exception:
            pass

        # Try ISO format
        try:
            if "T" in date_str:
                dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
                return dt.strftime("%Y-%m-%d")
        except Exception:
            pass

        # Try common date formats
        formats = [
            "%Y-%m-%d",
            "%d %B %Y",
            "%d %b %Y",
            "%B %d, %Y",
            "%d/%m/%Y",
        ]
        for fmt in formats:
            try:
                dt = datetime.strptime(date_str.strip()[:20], fmt)
                return dt.strftime("%Y-%m-%d")
            except ValueError:
                continue

        return None

    def _clean_html(self, text: str) -> str:
        """Remove HTML tags from text."""
        clean = re.sub(r"<[^>]+>", "", text)
        clean = clean.replace("&nbsp;", " ")
        clean = clean.replace("&amp;", "&")
        clean = clean.replace("&lt;", "<")
        clean = clean.replace("&gt;", ">")
        clean = clean.replace("&quot;", '"')
        clean = clean.replace("&#39;", "'")
        clean = re.sub(r"\s+", " ", clean).strip()
        return clean[:1000]  # Limit description length

    def _get_element_text(self, element: ElementTree.Element, tag: str) -> Optional[str]:
        """Get text content of a child element."""
        # Try direct tag
        child = element.find(tag)
        if child is not None and child.text:
            return child.text.strip()

        # Try with Atom namespace
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        child = element.find(f"atom:{tag}", ns)
        if child is not None and child.text:
            return child.text.strip()

        # Try with default Atom namespace
        child = element.find(f"{{http://www.w3.org/2005/Atom}}{tag}")
        if child is not None and child.text:
            return child.text.strip()

        return None
