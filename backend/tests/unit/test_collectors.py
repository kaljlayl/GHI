"""
Unit tests for data collectors.
"""
import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from datetime import datetime


class TestBaseCollector:
    """Tests for base collector functionality."""

    def test_collector_has_source_name(self):
        """All collectors should have a SOURCE_NAME attribute."""
        from app.services.epidemic_signal_harvester import EpidemicSignalHarvester
        from app.services.promed_collector import ProMEDCollector
        from app.services.who_don_collector import WHODONCollector
        from app.services.ecdc_collector import ECDCCollector
        from app.services.cdc_nndss_collector import CDCNNDSSCollector

        collectors = [
            EpidemicSignalHarvester,
            ProMEDCollector,
            WHODONCollector,
            ECDCCollector,
            CDCNNDSSCollector,
        ]

        for collector_class in collectors:
            assert hasattr(collector_class, 'SOURCE_NAME')
            assert isinstance(collector_class.SOURCE_NAME, str)
            assert len(collector_class.SOURCE_NAME) > 0


class TestEpidemicSignalHarvester:
    """Tests for WHO Beacon collector."""

    @pytest.fixture
    def mock_db(self):
        """Create a mock database session."""
        return MagicMock()

    @pytest.fixture
    def collector(self, mock_db):
        """Create a BeaconCollector instance."""
        from app.services.epidemic_signal_harvester import EpidemicSignalHarvester
        return EpidemicSignalHarvester(mock_db)

    def test_collector_initialization(self, collector):
        """Collector should initialize correctly."""
        assert collector is not None
        assert collector.SOURCE_NAME == "WHO Beacon"

    def test_get_status_returns_dict(self, collector):
        """get_status should return a dictionary."""
        status = collector.get_status()
        assert isinstance(status, dict)
        assert "source" in status


class TestDataNormalization:
    """Tests for data normalization and standards."""

    def test_disease_name_normalization(self):
        """Disease names should be normalized consistently."""
        from app.services.data_standards import normalize_disease_name

        # Test case insensitivity
        assert normalize_disease_name("COVID-19") == normalize_disease_name("covid-19")

        # Test whitespace handling
        assert normalize_disease_name("  Measles  ") == normalize_disease_name("Measles")

    def test_location_normalization(self):
        """Location data should be normalized."""
        from app.services.data_standards import normalize_location

        # Test basic normalization
        result = normalize_location("United States of America")
        assert result is not None
