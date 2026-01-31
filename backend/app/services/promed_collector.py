"""
ProMED-mail collector for disease outbreak surveillance.
Fetches outbreak reports from ProMED-mail website using Playwright for JavaScript rendering.

Updated: Uses Playwright to scrape the Next.js-based ProMED website which requires
client-side JavaScript rendering. Falls back to RSS if Playwright is unavailable.
"""

import hashlib
import logging
import os
import re
from typing import Any, Dict, List, Optional
from xml.etree import ElementTree

import httpx
from sqlalchemy.orm import Session

from app.services.base_collector import BaseCollector

logger = logging.getLogger(__name__)

# Try to import Playwright - it may not be available in all environments
try:
    from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False
    logger.warning("Playwright not available - ProMED collector will use fallback RSS method")


class ProMEDCollector(BaseCollector):
    """
    Collector for ProMED-mail disease outbreak reports.

    ProMED-mail is the Program for Monitoring Emerging Diseases,
    operated by the International Society for Infectious Diseases (ISID).

    The website uses Next.js with client-side rendering, so we use Playwright
    to render the JavaScript and extract alert data from the DOM.
    """

    SOURCE_NAME = "ProMED-mail"

    def __init__(self, db: Session):
        min_interval = int(os.getenv("PROMED_MIN_INTERVAL_MINUTES", "30"))
        super().__init__(db, min_interval_minutes=min_interval)

        self.base_url = os.getenv(
            "PROMED_BASE_URL",
            "https://promedmail.org/"
        )
        self.feed_url = os.getenv(
            "PROMED_FEED_URL",
            "https://promedmail.org/feed/"
        )
        self.timeout = int(os.getenv("PROMED_TIMEOUT_SECONDS", "45"))
        self.use_playwright = os.getenv("PROMED_USE_PLAYWRIGHT", "true").lower() == "true"

    async def _fetch_raw_data(self) -> Dict[str, Any]:
        """
        Fetch alerts from ProMED-mail.
        Uses Playwright for DOM scraping (preferred) or falls back to RSS.
        """
        if PLAYWRIGHT_AVAILABLE and self.use_playwright:
            try:
                return await self._fetch_with_playwright()
            except Exception as e:
                logger.warning(f"[{self.SOURCE_NAME}] Playwright fetch failed: {e}, trying RSS fallback")
                return await self._fetch_rss_fallback()
        else:
            return await self._fetch_rss_fallback()

    async def _fetch_with_playwright(self) -> Dict[str, Any]:
        """Fetch alerts using Playwright to render the JavaScript-heavy page."""
        logger.info(f"[{self.SOURCE_NAME}] Fetching with Playwright from {self.base_url}")

        alerts = []

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080}
            )

            page = await context.new_page()

            try:
                # Navigate to ProMED homepage
                await page.goto(self.base_url, wait_until="networkidle", timeout=self.timeout * 1000)

                # Wait for content to load (Next.js hydration)
                await page.wait_for_timeout(5000)

                # Get all text content from the page
                all_text = await page.evaluate("document.body.innerText")

                # Parse the text for alert titles
                # ProMED alerts follow pattern: "DISEASE - LOCATION" (uppercase with separator)
                lines = all_text.split('\n')

                for line in lines:
                    line = line.strip()

                    # Filter for alert titles:
                    # - Length > 20 chars
                    # - Contains " - " separator (ProMED format)
                    # - Starts with uppercase
                    # - Not a navigation/header item
                    if (len(line) > 20 and
                        ' - ' in line and
                        line[0].isupper() and
                        any(c.isupper() for c in line[:15])):

                        # Skip navigation and date items
                        skip_words = [
                            'HOME', 'ABOUT', 'TEAM', 'NEWS', 'SUBMIT', 'PARTNERS', 'SEARCH',
                            'SAT ', 'SUN ', 'MON ', 'TUE ', 'WED ', 'THU ', 'FRI ',
                            'JAN ', 'FEB ', 'MAR ', 'APR ', 'MAY ', 'JUN ',
                            'JUL ', 'AUG ', 'SEP ', 'OCT ', 'NOV ', 'DEC ',
                            'PROMED', 'DONATE', 'SUBSCRIBE', 'LOGIN',
                        ]
                        if not any(line.upper().startswith(w) for w in skip_words):
                            alerts.append({
                                "title": line,
                                "source": "dom_scrape"
                            })

                # Try to get links for the alerts (optional enhancement)
                try:
                    links = await page.query_selector_all("a[href*='promed-post'], a[href*='post']")
                    link_map = {}
                    for link in links:
                        try:
                            text = await link.inner_text()
                            href = await link.get_attribute("href")
                            if text and href and len(text.strip()) > 10:
                                link_map[text.strip()[:50]] = href
                        except Exception:
                            continue

                    # Match alerts with their URLs
                    for alert in alerts:
                        title_key = alert["title"][:50]
                        if title_key in link_map:
                            alert["url"] = link_map[title_key]
                except Exception as e:
                    logger.debug(f"[{self.SOURCE_NAME}] Could not extract links: {e}")

            except PlaywrightTimeout:
                logger.error(f"[{self.SOURCE_NAME}] Playwright timeout")
                raise
            finally:
                await context.close()
                await browser.close()

        # Deduplicate by title
        seen = set()
        unique_alerts = []
        for alert in alerts:
            title_key = alert["title"][:100]
            if title_key not in seen:
                seen.add(title_key)
                unique_alerts.append(alert)

        logger.info(f"[{self.SOURCE_NAME}] Playwright scraped {len(unique_alerts)} unique alerts")
        return {"alerts": unique_alerts, "method": "playwright"}

    async def _fetch_rss_fallback(self) -> Dict[str, Any]:
        """Fallback: fetch from RSS feed (may not work if feed is disabled)."""
        logger.info(f"[{self.SOURCE_NAME}] Trying RSS fallback from {self.feed_url}")

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout,
                follow_redirects=True,
                max_redirects=5
            ) as client:
                response = await client.get(
                    self.feed_url,
                    headers={
                        "User-Agent": "GHI-PHA Disease Surveillance System/1.0",
                        "Accept": "application/rss+xml, application/xml, text/xml",
                    }
                )
                response.raise_for_status()
                return {"rss_content": response.text, "method": "rss"}
        except Exception as e:
            logger.error(f"[{self.SOURCE_NAME}] RSS fallback also failed: {e}")
            return {"alerts": [], "method": "failed"}

    def _parse_events(self, raw_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Parse raw data into event dictionaries."""
        if not raw_data:
            return []

        method = raw_data.get("method", "unknown")

        if method == "playwright":
            return self._parse_playwright_data(raw_data)
        elif method == "rss":
            return self._parse_rss_data(raw_data)
        else:
            return []

    def _parse_playwright_data(self, raw_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Parse Playwright-scraped alert data."""
        events = []
        alerts = raw_data.get("alerts", [])

        for alert in alerts:
            title = alert.get("title", "")
            url = alert.get("url")

            if not title:
                continue

            # Parse disease and location from title
            disease, country, location = self._parse_title(title)

            if not disease or not country:
                logger.debug(f"[{self.SOURCE_NAME}] Could not parse: {title}")
                continue

            # Generate event ID from title hash
            title_hash = hashlib.md5(title.encode()).hexdigest()[:12]
            source_event_id = f"promed-{title_hash}"

            # Build source URL
            if url:
                if not url.startswith("http"):
                    source_url = f"https://promedmail.org{url}"
                else:
                    source_url = url
            else:
                source_url = self.base_url

            events.append({
                "disease": disease,
                "country": country,
                "location": location,
                "description": title,
                "source_url": source_url,
                "source_event_id": source_event_id,
                "date_reported": None,  # Not available from DOM scrape
                "cases": 0,
                "deaths": 0,
                "native_id": source_event_id,
            })

        logger.info(f"[{self.SOURCE_NAME}] Parsed {len(events)} events from Playwright data")
        return events

    def _parse_rss_data(self, raw_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Parse RSS feed data (fallback method)."""
        events = []
        rss_content = raw_data.get("rss_content", "")

        if not rss_content:
            return []

        try:
            root = ElementTree.fromstring(rss_content)
        except ElementTree.ParseError as e:
            logger.error(f"[{self.SOURCE_NAME}] Failed to parse RSS: {e}")
            return []

        # Handle RSS 2.0 format
        channel = root.find("channel")
        if channel is None:
            items = root.findall(".//{http://www.w3.org/2005/Atom}entry")
        else:
            items = channel.findall("item")

        for item in items:
            event = self._parse_rss_item(item)
            if event:
                events.append(event)

        logger.info(f"[{self.SOURCE_NAME}] Parsed {len(events)} events from RSS")
        return events

    def _parse_rss_item(self, item: ElementTree.Element) -> Optional[Dict[str, Any]]:
        """Parse a single RSS item."""
        title = self._get_element_text(item, "title")
        link = self._get_element_text(item, "link")
        description = self._get_element_text(item, "description")
        pub_date = self._get_element_text(item, "pubDate")
        guid = self._get_element_text(item, "guid")

        if not title:
            return None

        disease, country, location = self._parse_title(title)

        if not disease or not country:
            return None

        cases, deaths = self._extract_numbers(description or "")

        date_reported = None
        if pub_date:
            date_reported = self._parse_rss_date(pub_date)

        source_event_id = None
        if guid:
            match = re.search(r"(\d{8}\.\d+)", guid)
            if match:
                source_event_id = match.group(1)

        return {
            "disease": disease,
            "country": country,
            "location": location,
            "description": self._clean_html(description),
            "source_url": link,
            "source_event_id": source_event_id or guid,
            "date_reported": date_reported,
            "cases": cases,
            "deaths": deaths,
            "native_id": guid,
        }

    def _parse_title(self, title: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
        """
        Parse disease and location from ProMED title.
        Returns (disease, country, location).
        """
        # Common patterns in ProMED titles:
        # "AVIAN INFLUENZA (H5N1) - USA: POULTRY"
        # "MEASLES - PHILIPPINES (MINDANAO)"
        # "DENGUE - BRAZIL: SAO PAULO"
        # "COVID-19 UPDATE (123): GLOBAL"
        # "RABIES - TUNISIA: (KASSERINE) INCIDENCE IN ANIMALS"

        title = title.strip()

        # Remove language translations (text after " / ")
        if " / " in title:
            title = title.split(" / ")[0].strip()

        # Try pattern: "DISEASE - COUNTRY: DETAILS" or "DISEASE - COUNTRY (LOCATION)"
        match = re.match(
            r"^(.+?)\s*[-–]\s*([A-Z][A-Z\s,]+?)(?:\s*[:\(](.+?)[\)]?)?$",
            title,
            re.IGNORECASE
        )
        if match:
            disease = match.group(1).strip()
            country = match.group(2).strip()
            location = match.group(3).strip() if match.group(3) else None

            # Clean up disease name
            disease = re.sub(r"\s*\(?\d+\)?$", "", disease).strip()
            disease = re.sub(r"\s+update\s*$", "", disease, flags=re.IGNORECASE).strip()

            # Clean up country (remove trailing numbers/parens)
            country = re.sub(r"\s*\(\d+\)\s*$", "", country).strip()

            return disease, country, location

        # Try pattern: "DISEASE, COUNTRY"
        match = re.match(r"^(.+?)\s*,\s*([A-Z][A-Za-z\s]+)$", title)
        if match:
            return match.group(1).strip(), match.group(2).strip(), None

        # If no pattern matches, try to extract from first part
        parts = re.split(r"\s*[-–:,]\s*", title, maxsplit=1)
        if len(parts) >= 2:
            disease = parts[0].strip()
            rest = parts[1].strip()

            # Try to identify country from rest
            # Look for known country patterns
            country_match = re.match(r"^([A-Z][A-Z\s]+?)(?:\s*[:\(]|$)", rest)
            if country_match:
                country = country_match.group(1).strip()
                return disease, country, None

        return None, None, None

    def _extract_numbers(self, text: str) -> tuple[int, int]:
        """Extract case and death counts from description text."""
        cases = 0
        deaths = 0

        case_patterns = [
            r"(\d+)\s*(?:cases?|confirmed|infections?|patients?)",
            r"(?:cases?|confirmed|infections?)\s*[:\s]*(\d+)",
        ]
        for pattern in case_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                cases = int(match.group(1).replace(",", ""))
                break

        death_patterns = [
            r"(\d+)\s*(?:deaths?|fatalities|died|deceased)",
            r"(?:deaths?|fatalities)\s*[:\s]*(\d+)",
        ]
        for pattern in death_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                deaths = int(match.group(1).replace(",", ""))
                break

        return cases, deaths

    def _parse_rss_date(self, date_str: str) -> Optional[str]:
        """Parse RSS date format (RFC 822) to ISO format."""
        import email.utils
        try:
            parsed = email.utils.parsedate_to_datetime(date_str)
            return parsed.strftime("%Y-%m-%d")
        except Exception:
            return None

    def _clean_html(self, text: Optional[str]) -> Optional[str]:
        """Remove HTML tags from text."""
        if not text:
            return None
        clean = re.sub(r"<[^>]+>", "", text)
        clean = clean.replace("&nbsp;", " ")
        clean = clean.replace("&amp;", "&")
        clean = clean.replace("&lt;", "<")
        clean = clean.replace("&gt;", ">")
        clean = clean.replace("&quot;", '"')
        clean = re.sub(r"\s+", " ", clean).strip()
        return clean

    def _get_element_text(self, element: ElementTree.Element, tag: str) -> Optional[str]:
        """Get text content of a child element."""
        child = element.find(tag)
        if child is not None and child.text:
            return child.text.strip()
        return None
