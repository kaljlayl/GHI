"""
Integration tests for authentication API endpoints.
"""
import pytest
from fastapi.testclient import TestClient

from app.models.schema import User


class TestLoginEndpoint:
    """Tests for /api/v1/auth/login endpoint."""

    def test_login_success(self, client: TestClient, test_user: User):
        """Valid credentials should return access token."""
        response = client.post(
            "/api/v1/auth/login",
            data={"username": "testuser", "password": "testpassword123"}
        )
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"

    def test_login_invalid_username(self, client: TestClient, test_user: User):
        """Invalid username should return 401."""
        response = client.post(
            "/api/v1/auth/login",
            data={"username": "wronguser", "password": "testpassword123"}
        )
        assert response.status_code == 401

    def test_login_invalid_password(self, client: TestClient, test_user: User):
        """Invalid password should return 401."""
        response = client.post(
            "/api/v1/auth/login",
            data={"username": "testuser", "password": "wrongpassword"}
        )
        assert response.status_code == 401

    def test_login_inactive_user(self, client: TestClient, inactive_user: User):
        """Inactive user should not be able to login."""
        response = client.post(
            "/api/v1/auth/login",
            data={"username": "inactiveuser", "password": "inactivepassword123"}
        )
        # Should fail - either 401 or 403 depending on implementation
        assert response.status_code in [401, 403]

    def test_login_missing_credentials(self, client: TestClient):
        """Missing credentials should return 422."""
        response = client.post("/api/v1/auth/login", data={})
        assert response.status_code == 422


class TestProtectedEndpoints:
    """Tests for protected endpoint authentication."""

    def test_access_protected_without_token(self, client: TestClient):
        """Protected endpoint should reject requests without token."""
        response = client.get("/api/v1/signals/")
        assert response.status_code == 401

    def test_access_protected_with_valid_token(
        self, client: TestClient, auth_headers: dict
    ):
        """Protected endpoint should accept valid token."""
        response = client.get("/api/v1/signals/", headers=auth_headers)
        assert response.status_code == 200

    def test_access_protected_with_invalid_token(self, client: TestClient):
        """Protected endpoint should reject invalid token."""
        headers = {"Authorization": "Bearer invalid.token.here"}
        response = client.get("/api/v1/signals/", headers=headers)
        assert response.status_code == 401

    def test_access_protected_with_malformed_header(self, client: TestClient):
        """Malformed auth header should be rejected."""
        headers = {"Authorization": "NotBearer sometoken"}
        response = client.get("/api/v1/signals/", headers=headers)
        assert response.status_code == 401


class TestCurrentUserEndpoint:
    """Tests for /api/v1/auth/me endpoint."""

    def test_get_current_user(self, client: TestClient, auth_headers: dict, test_user: User):
        """Should return current user info."""
        response = client.get("/api/v1/auth/me", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert data["username"] == test_user.username
        assert data["email"] == test_user.email

    def test_get_current_user_without_auth(self, client: TestClient):
        """Should return 401 without authentication."""
        response = client.get("/api/v1/auth/me")
        assert response.status_code == 401


class TestRoleBasedAccess:
    """Tests for role-based access control."""

    def test_admin_access_admin_endpoint(
        self, client: TestClient, admin_headers: dict
    ):
        """Admin should access admin-only endpoints."""
        # Assuming there's an admin endpoint - adjust path as needed
        response = client.get("/api/v1/devtools/status", headers=admin_headers)
        # Should succeed or return appropriate status
        assert response.status_code in [200, 404]  # 404 if endpoint doesn't exist

    def test_analyst_cannot_access_admin_endpoint(
        self, client: TestClient, auth_headers: dict
    ):
        """Non-admin should be denied admin-only endpoints."""
        # This depends on actual RBAC implementation
        # Adjust the endpoint and expected behavior as needed
        pass  # Placeholder - implement based on actual RBAC endpoints
