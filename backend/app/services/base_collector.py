"""
Base collector class for disease surveillance data sources.
All source-specific collectors should inherit from this class.
"""

import asyncio
import datetime
import hashlib
import logging
import re
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.schema import Signal
from app.services import notification_service
from app.services.geocoding_service import geocode_signal_location
from app.services.data_standards import (
    StandardDefaults,
    TriageStatus,
    CurrentStatus,
    OutbreakStatus,
    GeocodeSource,
    standardize_signal_data,
)
from app.services.ai_analysis_queue import queue_signal_for_analysis
from app.services.geocoding_queue import queue_signal_for_geocoding
from app.services.disease_transmissibility import is_communicable

logger = logging.getLogger(__name__)

# Regex patterns for sensitive data redaction
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_RE = re.compile(r"\b(?:\+?\d[\d\s().-]{6,}\d)\b")
DROP_KEYWORDS = {"name", "email", "phone", "mobile", "contact", "address", "patient", "reporter"}


class BaseCollector(ABC):
    """
    Abstract base class for all disease surveillance collectors.

    Subclasses must implement:
    - SOURCE_NAME: str - identifier for the source (e.g., "ProMED-mail")
    - _fetch_raw_data() - fetch data from the source
    - _parse_events() - parse raw data into event dictionaries
    """

    SOURCE_NAME: str = "Unknown"

    # Class-level state tracking (per source)
    _status_registry: Dict[str, Dict[str, Any]] = {}

    def __init__(self, db: Session, min_interval_minutes: int = 15):
        self.db = db
        self.min_interval_minutes = min_interval_minutes

        # Initialize status for this source if not exists
        if self.SOURCE_NAME not in BaseCollector._status_registry:
            BaseCollector._status_registry[self.SOURCE_NAME] = {
                "last_sync_at": None,
                "sync_in_progress": False,
                "last_sync_error": None,
                "last_sync_count": 0,
            }

    @property
    def _status(self) -> Dict[str, Any]:
        """Get status dict for this source."""
        return BaseCollector._status_registry[self.SOURCE_NAME]

    @abstractmethod
    async def _fetch_raw_data(self) -> Any:
        """
        Fetch raw data from the source.
        Returns source-specific data format (HTML, JSON, RSS, etc.)
        """
        pass

    @abstractmethod
    def _parse_events(self, raw_data: Any) -> List[Dict[str, Any]]:
        """
        Parse raw data into a list of event dictionaries.
        Each event should have at minimum: disease, country
        Optional: location, cases, deaths, description, date_reported, source_url
        """
        pass

    async def fetch_and_process(self) -> int:
        """
        Main entry point: fetch, parse, normalize, and persist events.
        Returns count of new signals created.
        """
        if self._should_skip_poll():
            return 0

        self._status["sync_in_progress"] = True
        try:
            logger.info(f"[{self.SOURCE_NAME}] Starting data collection...")
            self._status["last_sync_at"] = datetime.datetime.now(datetime.timezone.utc)

            raw_data = await self._fetch_raw_data()
            events = self._parse_events(raw_data)
            logger.info(f"[{self.SOURCE_NAME}] Parsed {len(events)} events from source")

            normalized = await self._normalize_events(events)

            # Batch fetch existing IDs to avoid N+1 queries
            # Collect all beacon_event_ids and source_urls
            beacon_ids = [e.get("beacon_event_id") for e in normalized if e.get("beacon_event_id")]
            source_urls = [e.get("source_url") for e in normalized if e.get("source_url") and e.get("source_url") != StandardDefaults.NOT_AVAILABLE]

            # Single query for beacon_event_ids
            existing_beacon_ids = set()
            if beacon_ids:
                existing_beacon_ids = set(
                    r[0] for r in self.db.query(Signal.beacon_event_id)
                    .filter(Signal.beacon_event_id.in_(beacon_ids))
                    .all()
                    if r[0]
                )

            # Single query for source_urls
            existing_source_urls = set()
            if source_urls:
                existing_source_urls = set(
                    r[0] for r in self.db.query(Signal.source_url)
                    .filter(Signal.source_url.in_(source_urls))
                    .all()
                    if r[0]
                )

            new_count = 0
            for event in normalized:
                # Check duplicates using pre-fetched sets
                beacon_id = event.get("beacon_event_id")
                source_url = event.get("source_url")
                is_duplicate = (
                    (beacon_id and beacon_id in existing_beacon_ids) or
                    (source_url and source_url != StandardDefaults.NOT_AVAILABLE and source_url in existing_source_urls)
                )
                if not is_duplicate:
                    self._create_signal(event)
                    new_count += 1
                    # Add to sets to prevent duplicates within same batch
                    if beacon_id:
                        existing_beacon_ids.add(beacon_id)
                    if source_url and source_url != StandardDefaults.NOT_AVAILABLE:
                        existing_source_urls.add(source_url)

            self.db.commit()
            logger.info(f"[{self.SOURCE_NAME}] Complete. Created {new_count} new signals.")

            self._status["last_sync_count"] = new_count
            self._status["last_sync_error"] = None
            return new_count

        except Exception as e:
            self.db.rollback()  # Rollback failed transaction
            self._status["last_sync_error"] = str(e)
            logger.error(f"[{self.SOURCE_NAME}] Sync failed: {e}")
            raise
        finally:
            self._status["sync_in_progress"] = False

    async def _normalize_events(self, events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Normalize events to the Signal schema format."""
        normalized: List[Dict[str, Any]] = []

        for event in events:
            disease = self._clean_text(event.get("disease"))
            country = self._clean_text(event.get("country"))

            if not disease or not country:
                logger.warning(f"[{self.SOURCE_NAME}] Skipping event with missing disease/country: {event}")
                continue

            # Filter non-communicable diseases
            transmissibility = is_communicable(disease)
            if not transmissibility["should_include"]:
                logger.info(f"[{self.SOURCE_NAME}] Filtering out non-communicable: {disease} - {transmissibility['reason']}")
                continue

            # If needs AI review, log it for future implementation
            if transmissibility["needs_ai_review"]:
                logger.debug(f"[{self.SOURCE_NAME}] Disease needs AI classification: {disease}")

            location = self._clean_text(event.get("location"))
            description = self._redact_text(event.get("description"))
            cases = self._to_int(event.get("cases"))
            deaths = self._to_int(event.get("deaths"))
            date_reported = self._parse_date(event.get("date_reported")) or datetime.date.today()
            date_onset = self._parse_date(event.get("date_onset"))
            source_url = event.get("source_url")
            source_event_id = event.get("source_event_id") or self._derive_event_id(event, source_url, disease, date_reported)

            # Calculate case fatality rate
            # Capped at 999.99 to fit Numeric(5, 2) column constraint
            case_fatality_rate = None
            if cases > 0 and deaths >= 0:
                cfr = round((deaths / cases) * 100, 2)
                # Cap at 999.99 to prevent Numeric(5,2) overflow (max is 999.99)
                # CFR > 100% can happen with data quality issues (more deaths than cases)
                case_fatality_rate = min(cfr, 999.99)

            # Skip geocoding for now - will be done asynchronously
            geocode_result = {
                "latitude": None,
                "longitude": None,
                "geocode_source": GeocodeSource.PENDING.value,
                "geocoded_at": None,
                "location_hash": None
            }

            # Build normalized event with standardized defaults
            normalized_event = {
                "beacon_event_id": source_event_id,  # Using existing field for backward compat
                "source": self.SOURCE_NAME,
                "source_url": source_url or StandardDefaults.NOT_AVAILABLE,
                "raw_data": self._build_raw_data(event),
                "disease": disease,
                "country": country,
                "location": location or StandardDefaults.LOCATION_NOT_SPECIFIED,
                "date_reported": date_reported,
                "date_onset": date_onset,
                "cases": cases,
                "deaths": deaths,
                "case_fatality_rate": case_fatality_rate,
                "description": description or StandardDefaults.NOT_AVAILABLE,
                "outbreak_status": self._clean_text(event.get("outbreak_status")) or OutbreakStatus.UNKNOWN.value,
                "priority_score": self._calculate_priority(cases, case_fatality_rate) or StandardDefaults.PRIORITY_SCORE_DEFAULT,
                "triage_status": TriageStatus.PENDING.value,
                "current_status": CurrentStatus.NEW.value,
                "last_beacon_sync": datetime.datetime.now(datetime.timezone.utc),
                # Geocoding fields
                "latitude": geocode_result.get("latitude"),
                "longitude": geocode_result.get("longitude"),
                "geocoded_at": geocode_result.get("geocoded_at"),
                "geocode_source": geocode_result.get("geocode_source") or GeocodeSource.PENDING.value,
                "location_hash": geocode_result.get("location_hash"),
            }

            # Apply final standardization
            normalized_event = standardize_signal_data(normalized_event)
            normalized.append(normalized_event)

        return normalized

    async def _geocode_location(self, country: str, location: Optional[str]) -> Dict[str, Any]:
        """Geocode a location with fallback to country-level."""
        try:
            return await geocode_signal_location(country, location, db=self.db)
        except Exception as e:
            logger.error(f"[{self.SOURCE_NAME}] Geocoding failed for {country}, {location}: {e}")
            try:
                result = await geocode_signal_location(country, None, db=self.db)
                logger.info(f"[{self.SOURCE_NAME}] Using country-level fallback for {country}")
                return result
            except Exception as fallback_err:
                logger.error(f"[{self.SOURCE_NAME}] Country-level geocoding also failed: {fallback_err}")
                return {
                    "latitude": None,
                    "longitude": None,
                    "geocode_source": GeocodeSource.FAILED.value,
                }

    def _build_raw_data(self, event: Dict[str, Any]) -> Dict[str, Any]:
        """Build the raw_data JSON field with sanitized original data."""
        sanitized = self._strip_sensitive_keys(event)
        return {
            "source": self.SOURCE_NAME,
            "scraped_at": datetime.datetime.utcnow().isoformat(),
            "event": sanitized,
        }

    def _is_duplicate(self, event: Dict[str, Any]) -> bool:
        """Check if this event already exists in the database."""
        beacon_event_id = event.get("beacon_event_id")
        if beacon_event_id:
            existing = (
                self.db.query(Signal)
                .filter(Signal.beacon_event_id == beacon_event_id)
                .first()
            )
            if existing:
                return True

        source_url = event.get("source_url")
        if source_url:
            existing = self.db.query(Signal).filter(Signal.source_url == source_url).first()
            if existing:
                return True

        return False

    def _create_signal(self, event_data: Dict[str, Any]) -> None:
        """Create a new Signal in the database."""
        signal = Signal(**event_data)
        self.db.add(signal)
        self.db.flush()

        # Queue for AI analysis (async, non-blocking)
        try:
            # Determine priority: critical signals get higher priority
            priority = 1 if (signal.priority_score and signal.priority_score >= 85) else 0
            asyncio.create_task(queue_signal_for_analysis(signal.id, priority=priority))
            logger.debug(f"[{self.SOURCE_NAME}] Queued signal {signal.id} for AI analysis")
        except Exception as e:
            logger.warning(f"[{self.SOURCE_NAME}] Failed to queue signal {signal.id} for AI: {e}")

        # Queue for geocoding (async, non-blocking)
        try:
            location = signal.location if signal.location != StandardDefaults.LOCATION_NOT_SPECIFIED else None
            asyncio.create_task(queue_signal_for_geocoding(signal.id, signal.country, location))
            logger.debug(f"[{self.SOURCE_NAME}] Queued signal {signal.id} for geocoding")
        except Exception as e:
            logger.warning(f"[{self.SOURCE_NAME}] Failed to queue signal {signal.id} for geocoding: {e}")

        # Notify analysts of critical signals
        if signal.priority_score and signal.priority_score >= 85:
            notification_service.notify_new_critical_signal(signal, self.db)

    def get_status(self) -> Dict[str, Any]:
        """Get current collector status."""
        last_sync = self._get_last_sync_at()
        next_allowed = None
        if last_sync:
            min_interval = datetime.timedelta(minutes=self.min_interval_minutes)
            next_allowed = last_sync + min_interval

        return {
            "source": self.SOURCE_NAME,
            "is_active": self._status["sync_in_progress"],
            "last_sync_at": last_sync,
            "last_sync_error": self._status["last_sync_error"],
            "last_sync_count": self._status["last_sync_count"],
            "next_allowed_sync_at": next_allowed,
            "can_sync_now": not self._should_skip_poll(),
        }

    def _should_skip_poll(self) -> bool:
        """Check if we should skip this poll due to rate limiting."""
        if self._status["sync_in_progress"]:
            logger.info(f"[{self.SOURCE_NAME}] Skipping: sync already in progress")
            return True

        last_sync = self._get_last_sync_at()
        if not last_sync:
            return False

        # Ensure naive datetime for comparison
        if last_sync.tzinfo is not None:
            last_sync = last_sync.replace(tzinfo=None)

        min_interval = datetime.timedelta(minutes=self.min_interval_minutes)
        elapsed = datetime.datetime.utcnow() - last_sync
        if elapsed < min_interval:
            remaining = min_interval - elapsed
            logger.info(
                f"[{self.SOURCE_NAME}] Skipping poll to respect rate limits. "
                f"Next allowed in {int(remaining.total_seconds())} seconds."
            )
            return True

        return False

    def _get_last_sync_at(self) -> Optional[datetime.datetime]:
        """Get the last sync time from memory or database."""
        # Check database for this source
        last_db = self.db.query(func.max(Signal.last_beacon_sync)).filter(
            Signal.source == self.SOURCE_NAME
        ).scalar()
        last_mem = self._status["last_sync_at"]

        if last_db and last_mem:
            return max(last_db, last_mem)
        return last_db or last_mem

    # ==================== Utility Methods ====================

    def _derive_event_id(
        self, event: Dict[str, Any], source_url: Optional[str], disease: str, date_reported: datetime.date
    ) -> str:
        """Derive a unique event ID from event data."""
        raw_id = event.get("source_event_id") or event.get("id") or event.get("native_id")
        if raw_id:
            return f"{self.SOURCE_NAME.lower().replace(' ', '-')}-{raw_id}"

        base = source_url or f"{disease}-{date_reported.isoformat()}"
        digest = hashlib.sha256(base.encode("utf-8")).hexdigest()[:16]
        return f"{self.SOURCE_NAME.lower().replace(' ', '-')}-{digest}"

    def _clean_text(self, value: Any) -> Optional[str]:
        """Clean and normalize text."""
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    def _to_int(self, value: Any) -> int:
        """Convert value to integer, defaulting to 0."""
        if value is None:
            return 0
        try:
            return int(str(value).replace(",", "").strip())
        except (ValueError, TypeError):
            return 0

    def _parse_date(self, value: Any) -> Optional[datetime.date]:
        """Parse a date from various formats."""
        if isinstance(value, datetime.date) and not isinstance(value, datetime.datetime):
            return value
        if isinstance(value, datetime.datetime):
            return value.date()
        if isinstance(value, str):
            try:
                return datetime.date.fromisoformat(value.split("T")[0])
            except ValueError:
                pass
            # Try other common formats
            for fmt in ["%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d"]:
                try:
                    return datetime.datetime.strptime(value.strip(), fmt).date()
                except ValueError:
                    continue
        return None

    def _redact_text(self, text: Optional[str]) -> Optional[str]:
        """Redact sensitive information from text."""
        if not text:
            return text
        text = EMAIL_RE.sub("[REDACTED_EMAIL]", text)
        text = PHONE_RE.sub("[REDACTED_PHONE]", text)
        return text

    def _strip_sensitive_keys(self, value: Any) -> Any:
        """Recursively strip sensitive keys from data."""
        if isinstance(value, dict):
            cleaned: Dict[str, Any] = {}
            for key, item in value.items():
                if self._should_drop_key(key):
                    continue
                cleaned[key] = self._strip_sensitive_keys(item)
            return cleaned
        if isinstance(value, list):
            return [self._strip_sensitive_keys(item) for item in value]
        if isinstance(value, str):
            return self._redact_text(value)
        return value

    def _should_drop_key(self, key: str) -> bool:
        """Check if a key should be dropped due to sensitivity."""
        key_lower = key.lower()
        return any(word in key_lower for word in DROP_KEYWORDS)

    def _calculate_priority(self, cases: int, cfr: Optional[float]) -> Optional[float]:
        """
        Calculate priority score based on cases and case fatality rate.

        Priority score range: 0-100 (capped at 100 for Numeric(5,2) column).

        Formula weights:
        - 70% weight on severity (CFR)
        - 30% weight on volume (cases, capped at 100)
        """
        if cases == 0 and cfr is None:
            return None

        # Cap CFR at 100% for calculation to prevent runaway scores
        # (CFR > 100% indicates data quality issues)
        severity = min(cfr or 0.0, 100.0)
        volume = min(cases, 100)
        score = (severity * 0.7) + (volume * 0.3)

        # Cap final score at 100 (Numeric(5,2) can hold up to 999.99 but 100 is logical max)
        return round(min(100.0, score), 2)
