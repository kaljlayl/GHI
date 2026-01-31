"""
Integration tests for health check endpoints.
"""
import pytest
from fastapi.testclient import TestClient


class TestHealthEndpoints:
    """Tests for health check endpoints."""

    def test_root_endpoint(self, client: TestClient):
        """Root endpoint should return API status."""
        response = client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert "status" in data

    def test_health_endpoint(self, client: TestClient):
        """Health endpoint should return healthy status."""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"

    def test_async_health_endpoint(self, client: TestClient):
        """Async health endpoint should return responsive status."""
        response = client.get("/test-async-health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "responsive"
        assert "timestamp" in data
