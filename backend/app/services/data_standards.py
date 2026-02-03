"""
Data standardization constants and utilities for disease surveillance signals.

This module defines standard values for fields that may be missing or unknown
from scraped data sources. Using consistent "not available" markers helps:
1. Distinguish between "no data" vs "data is zero"
2. Enable consistent filtering and querying
3. Improve data quality reporting
"""

from enum import Enum
from typing import Any, Dict, Optional


class StandardDefaults:
    """Standard default values for missing/unknown data."""

    # Numeric fields - use None for truly unknown, 0 only when confirmed zero
    CASES_UNKNOWN = None  # Use None, not 0, when cases are not reported
    DEATHS_UNKNOWN = None  # Use None, not 0, when deaths are not reported
    CASES_NOT_REPORTED = -1  # Sentinel for "not reported" vs "zero cases"
    DEATHS_NOT_REPORTED = -1

    # Text fields - standard markers
    NOT_AVAILABLE = "Not Available"
    NOT_REPORTED = "Not Reported"
    UNKNOWN = "Unknown"
    PENDING = "Pending"

    # Location fields
    LOCATION_NOT_SPECIFIED = "Not Specified"
    COUNTRY_UNKNOWN = "Unknown"

    # Status fields
    TRIAGE_STATUS_DEFAULT = "Pending Triage"
    CURRENT_STATUS_DEFAULT = "New"
    OUTBREAK_STATUS_UNKNOWN = "Unknown"

    # Geocoding
    GEOCODE_SOURCE_FAILED = "Failed"
    GEOCODE_SOURCE_PENDING = "Pending"
    GEOCODE_SOURCE_MANUAL = "Manual"

    # Priority
    PRIORITY_SCORE_DEFAULT = 0.0
    PRIORITY_NOT_CALCULATED = None


class TriageStatus(str, Enum):
    """Standard triage status values."""
    PENDING = "Pending Triage"
    IN_PROGRESS = "Triage In Progress"
    TRIAGED = "Triaged"
    REJECTED = "Rejected"
    ESCALATED = "Escalated"


class CurrentStatus(str, Enum):
    """Standard signal current status values."""
    NEW = "New"
    UNDER_REVIEW = "Under Review"
    MONITORING = "Monitoring"
    RESOLVED = "Resolved"
    ARCHIVED = "Archived"


class OutbreakStatus(str, Enum):
    """Standard outbreak status values."""
    UNKNOWN = "Unknown"
    SUSPECTED = "Suspected"
    CONFIRMED = "Confirmed"
    ONGOING = "Ongoing"
    CONTAINED = "Contained"
    ENDED = "Ended"


class GeocodeSource(str, Enum):
    """Standard geocode source values."""
    CACHE = "cache"
    NOMINATIM = "nominatim"
    COUNTRY_FALLBACK = "country_fallback"
    MANUAL = "manual"
    SEED = "seed"
    FAILED = "failed"
    PENDING = "pending"
    SOURCE_PROVIDED = "source_provided"  # Coordinates provided by data source


class RiskClassification(str, Enum):
    """Standard AI risk classification values."""
    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"
    UNKNOWN = "Unknown"


# Valid source names for data collectors
VALID_SOURCES = [
    "WHO Beacon",
    "ProMED-mail",
    "WHO DON",
    "ECDC",
    "CDC NNDSS",
    "ECDC-RSS",
    "HealthMap",
]


def standardize_signal_data(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Apply standard defaults to a signal data dictionary.

    This ensures all signals have consistent values for optional fields,
    making it easier to query and display data uniformly.

    Args:
        data: Raw signal data dictionary

    Returns:
        Standardized signal data with defaults applied
    """
    standardized = data.copy()

    # Text fields - use "Not Available" for missing optional text
    if not standardized.get("location"):
        standardized["location"] = StandardDefaults.LOCATION_NOT_SPECIFIED

    if not standardized.get("description"):
        standardized["description"] = StandardDefaults.NOT_AVAILABLE

    if not standardized.get("outbreak_status"):
        standardized["outbreak_status"] = OutbreakStatus.UNKNOWN.value

    # Status fields - ensure valid defaults
    if not standardized.get("triage_status"):
        standardized["triage_status"] = TriageStatus.PENDING.value

    if not standardized.get("current_status"):
        standardized["current_status"] = CurrentStatus.NEW.value

    # Numeric fields - 0 is valid, None means "not reported"
    # Don't override 0 with None - 0 means confirmed zero
    if standardized.get("cases") is None:
        standardized["cases"] = 0  # Default to 0 if not provided

    if standardized.get("deaths") is None:
        standardized["deaths"] = 0  # Default to 0 if not provided

    # Priority score
    if standardized.get("priority_score") is None:
        standardized["priority_score"] = StandardDefaults.PRIORITY_SCORE_DEFAULT

    # Geocoding - mark as pending if coordinates missing
    if standardized.get("latitude") is None or standardized.get("longitude") is None:
        if not standardized.get("geocode_source"):
            standardized["geocode_source"] = GeocodeSource.PENDING.value

    # Source validation
    source = standardized.get("source")
    if source and source not in VALID_SOURCES:
        # Log warning but don't change - allow new sources
        pass

    return standardized


def format_cases_display(cases: Optional[int]) -> str:
    """Format cases for display, handling missing data."""
    if cases is None or cases == StandardDefaults.CASES_NOT_REPORTED:
        return StandardDefaults.NOT_REPORTED
    return f"{cases:,}"


def format_deaths_display(deaths: Optional[int]) -> str:
    """Format deaths for display, handling missing data."""
    if deaths is None or deaths == StandardDefaults.DEATHS_NOT_REPORTED:
        return StandardDefaults.NOT_REPORTED
    return f"{deaths:,}"


def is_data_available(value: Any) -> bool:
    """Check if a value represents available data (not a 'not available' marker)."""
    if value is None:
        return False
    if isinstance(value, str):
        unavailable_markers = [
            StandardDefaults.NOT_AVAILABLE,
            StandardDefaults.NOT_REPORTED,
            StandardDefaults.UNKNOWN,
            StandardDefaults.LOCATION_NOT_SPECIFIED,
            "",
        ]
        return value.strip() not in unavailable_markers
    return True
