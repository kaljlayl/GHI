"""
AI Client Service for PandemIQ Integration

Provides async communication with the PandemIQ AI service for signal
triage and risk assessment. Implements circuit breaker pattern for
graceful degradation.
"""

import asyncio
import datetime
import logging
import os
import re
import threading
from typing import Any, Dict, Optional, Tuple

import httpx
from sqlalchemy.orm import Session

from app.models.schema import Signal

logger = logging.getLogger(__name__)


def extract_cases_deaths_from_text(text: str) -> Tuple[Optional[int], Optional[int]]:
    """
    Extract case and death counts from signal description text.
    
    Handles formats like:
    - "40,000 cases and 128 deaths"
    - "1500 confirmed cases"
    - "reported 250 deaths"
    - "cases: 1,234"
    - "death toll: 56"
    
    Args:
        text: Signal description or raw text
        
    Returns:
        Tuple of (cases, deaths) - either can be None if not found
    """
    if not text:
        return None, None
    
    text_lower = text.lower()
    cases = None
    deaths = None
    
    # Patterns for cases (order matters - more specific first)
    case_patterns = [
        r'(\d[\d,\.]*)\s*(?:confirmed\s+)?cases',
        r'cases[:\s]+(\d[\d,\.]*)',
        r'(\d[\d,\.]*)\s+(?:new\s+)?(?:confirmed\s+)?cases',
        r'(?:reported|recorded|detected)\s+(\d[\d,\.]*)\s+cases',
        r'(\d[\d,\.]*)\s+infections',
        r'infections[:\s]+(\d[\d,\.]*)',
    ]
    
    # Patterns for deaths
    death_patterns = [
        r'(\d[\d,\.]*)\s*(?:confirmed\s+)?deaths?',
        r'deaths?[:\s]+(\d[\d,\.]*)',
        r'(\d[\d,\.]*)\s+(?:have\s+)?died',
        r'death\s+toll[:\s]+(\d[\d,\.]*)',
        r'fatalities[:\s]+(\d[\d,\.]*)',
        r'(\d[\d,\.]*)\s+fatalities',
        r'killed\s+(\d[\d,\.]*)',
        r'(\d[\d,\.]*)\s+killed',
    ]
    
    def parse_number(num_str: str) -> int:
        """Parse number string, handling commas and periods as thousands separators."""
        # Remove common thousands separators
        cleaned = num_str.replace(',', '').replace(' ', '')
        # Handle European format (1.234 = 1234)
        if '.' in cleaned and len(cleaned.split('.')[-1]) == 3:
            cleaned = cleaned.replace('.', '')
        try:
            return int(float(cleaned))
        except ValueError:
            return 0
    
    # Extract cases
    for pattern in case_patterns:
        match = re.search(pattern, text_lower)
        if match:
            cases = parse_number(match.group(1))
            if cases > 0:
                break
    
    # Extract deaths
    for pattern in death_patterns:
        match = re.search(pattern, text_lower)
        if match:
            deaths = parse_number(match.group(1))
            if deaths > 0:
                break
    
    logger.debug(f"Extracted from text: cases={cases}, deaths={deaths}")
    return cases, deaths


class CircuitBreaker:
    """Thread-safe circuit breaker for AI service calls."""

    def __init__(self, failure_threshold: int = 5, recovery_timeout: int = 300):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout  # seconds
        self.failures = 0
        self.last_failure_time: Optional[datetime.datetime] = None
        self.state = "closed"  # closed, open, half-open
        self._lock = threading.Lock()

    def record_failure(self):
        with self._lock:
            self.failures += 1
            self.last_failure_time = datetime.datetime.utcnow()
            if self.failures >= self.failure_threshold:
                self.state = "open"
                logger.warning(f"Circuit breaker opened after {self.failures} failures")

    def record_success(self):
        with self._lock:
            self.failures = 0
            self.state = "closed"

    def can_execute(self) -> bool:
        with self._lock:
            if self.state == "closed":
                return True
            if self.state == "open":
                if self.last_failure_time:
                    elapsed = (datetime.datetime.utcnow() - self.last_failure_time).total_seconds()
                    if elapsed >= self.recovery_timeout:
                        self.state = "half-open"
                        return True
                return False
            return True  # half-open allows one attempt


class AIClient:
    """Client for PandIQ AI service."""

    _circuit_breaker = CircuitBreaker()
    _enabled = True

    def __init__(self, db: Session):
        self.db = db
        self.base_url = os.getenv("PANDIQ_SERVICE_URL", "http://pandiq-ai:8001")
        self.timeout = float(os.getenv("PANDIQ_TIMEOUT", "30.0"))

    @classmethod
    def is_available(cls) -> bool:
        """Check if AI service is available (enabled and circuit not open)."""
        return cls._enabled and cls._circuit_breaker.can_execute()

    @classmethod
    def disable(cls):
        """Disable AI analysis globally."""
        cls._enabled = False
        logger.info("AI analysis disabled")

    @classmethod
    def enable(cls):
        """Enable AI analysis globally."""
        cls._enabled = True
        logger.info("AI analysis enabled")

    async def analyze_signal(
        self,
        signal: Signal,
        task: str = "triage"
    ) -> Optional[Dict[str, Any]]:
        """
        Analyze a signal using PandemIQ AI service.

        Args:
            signal: The Signal object to analyze
            task: "triage" for priority scoring, "assessment" for full RRA

        Returns:
            Analysis result dict or None if unavailable/failed
        """
        if not self.is_available():
            logger.debug("AI service unavailable, skipping analysis")
            return None

        try:
            # Build request payload
            payload = {
                "text": self._build_signal_text(signal),
                "task": task,
                "context": {
                    "disease": signal.disease,
                    "country": signal.country,
                    "cases": signal.cases,
                    "deaths": signal.deaths,
                    "date_reported": str(signal.date_reported) if signal.date_reported else None
                }
            }

            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/analyze",
                    json=payload
                )
                response.raise_for_status()
                result = response.json()

            # Record success
            self._circuit_breaker.record_success()

            # Update signal with AI results
            self._update_signal_with_ai_results(signal, result)

            return result

        except httpx.TimeoutException:
            logger.warning(f"AI analysis timeout for signal {signal.id}")
            self._circuit_breaker.record_failure()
            self._record_error(signal, "Timeout waiting for AI response")
            return None

        except httpx.HTTPStatusError as e:
            logger.error(f"AI service error: {e.response.status_code}")
            self._circuit_breaker.record_failure()
            self._record_error(signal, f"HTTP {e.response.status_code}")
            return None

        except Exception as e:
            logger.error(f"AI analysis failed: {e}")
            self._circuit_breaker.record_failure()
            self._record_error(signal, str(e))
            return None

    def _build_signal_text(self, signal: Signal) -> str:
        """Build analysis text from signal data."""
        parts = []
        if signal.disease:
            parts.append(f"Disease: {signal.disease}")
        if signal.country:
            parts.append(f"Location: {signal.country}")
            if signal.location:
                parts[-1] += f", {signal.location}"
        if signal.cases:
            parts.append(f"Cases: {signal.cases}")
        if signal.deaths:
            parts.append(f"Deaths: {signal.deaths}")
        if signal.description:
            parts.append(f"Description: {signal.description}")
        return "\n".join(parts)

    def _update_signal_with_ai_results(
        self,
        signal: Signal,
        result: Dict[str, Any]
    ):
        """Update signal with AI analysis results and extract missing data."""
        signal.ai_summary = result.get("summary")
        signal.ai_risk_score = result.get("priority_score")
        signal.ai_confidence = result.get("confidence")
        signal.ai_classification = result.get("classification")
        signal.ai_suggested_actions = result.get("suggested_actions")
        signal.ai_disease_progression = result.get("disease_progression")
        signal.ai_recommendations = result.get("recommendations")
        signal.ai_risk_factors = result.get("risk_factors")
        signal.ai_last_processed_at = datetime.datetime.utcnow()
        signal.ai_processing_error = None
        
        # Extract cases/deaths from description if not already set
        if signal.description and (not signal.cases or not signal.deaths):
            extracted_cases, extracted_deaths = extract_cases_deaths_from_text(signal.description)
            if not signal.cases and extracted_cases:
                signal.cases = extracted_cases
                logger.info(f"Extracted cases={extracted_cases} from signal {signal.id}")
            if not signal.deaths and extracted_deaths:
                signal.deaths = extracted_deaths
                logger.info(f"Extracted deaths={extracted_deaths} from signal {signal.id}")
        
        self.db.add(signal)

    def _record_error(self, signal: Signal, error: str):
        """Record AI processing error on signal."""
        signal.ai_processing_error = error
        signal.ai_last_processed_at = datetime.datetime.utcnow()
        self.db.add(signal)

    async def health_check(self) -> Dict[str, Any]:
        """Check AI service health."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(f"{self.base_url}/health")
                response.raise_for_status()
                return {
                    "status": "healthy",
                    "circuit_breaker": self._circuit_breaker.state,
                    "enabled": self._enabled,
                    **response.json()
                }
        except Exception as e:
            return {
                "status": "unhealthy",
                "circuit_breaker": self._circuit_breaker.state,
                "enabled": self._enabled,
                "error": str(e)
            }

    async def train_on_feedback(
        self,
        signal_id,
        human_verdict: str,
        notes: Optional[str] = None
    ) -> bool:
        """
        Log human feedback for AI model fine-tuning.

        Args:
            signal_id: The signal that was verified/rejected
            human_verdict: "verified" (AI correct) or "rejected" (AI wrong)
            notes: Optional human justification

        Returns:
            True if feedback logged successfully
        """
        if not self.is_available():
            logger.debug("AI service unavailable, skipping feedback")
            return False

        try:
            payload = {
                "signal_id": str(signal_id),
                "human_verdict": human_verdict,
                "notes": notes,
                "timestamp": datetime.datetime.utcnow().isoformat()
            }

            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/feedback",
                    json=payload
                )
                response.raise_for_status()

            self._circuit_breaker.record_success()
            logger.info("Feedback logged for signal %s: %s", signal_id, human_verdict)
            return True

        except Exception as e:
            logger.warning("Failed to log feedback for signal %s: %s", signal_id, e)
            self._circuit_breaker.record_failure()
            return False


# DEPRECATED: Use BackgroundTasks in FastAPI instead
# This function has known issues with event loop handling
def trigger_ai_analysis(db: Session, signal: Signal, task: str = "triage"):
    """
    DEPRECATED: Do not use this function directly.

    For background analysis, use FastAPI's BackgroundTasks:

        @router.post("/signals/{id}/analyze-background")
        async def analyze_background(
            id: UUID,
            background_tasks: BackgroundTasks,
            db: Session = Depends(get_db)
        ):
            signal = db.query(Signal).filter(Signal.id == id).first()
            background_tasks.add_task(_run_analysis, db, signal, "triage")
            return {"status": "queued"}

    The original implementation had event loop issues that could cause
    blocking or failures in async contexts.
    """
    logger.warning(
        "trigger_ai_analysis is deprecated. Use FastAPI BackgroundTasks instead."
    )
    # No-op to prevent issues - callers should use BackgroundTasks
    return None
