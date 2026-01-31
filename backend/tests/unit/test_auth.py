"""
Unit tests for authentication utilities.
"""
import pytest
from datetime import timedelta
from uuid import uuid4

from app.auth import (
    verify_password,
    get_password_hash,
    create_access_token,
    decode_access_token,
)


class TestPasswordHashing:
    """Tests for password hashing utilities."""

    def test_hash_password_returns_different_hash(self):
        """Password hash should be different from plain password."""
        password = "mysecretpassword"
        hashed = get_password_hash(password)
        assert hashed != password
        assert len(hashed) > 0

    def test_verify_password_correct(self):
        """Correct password should verify successfully."""
        password = "mysecretpassword"
        hashed = get_password_hash(password)
        assert verify_password(password, hashed) is True

    def test_verify_password_incorrect(self):
        """Incorrect password should fail verification."""
        password = "mysecretpassword"
        hashed = get_password_hash(password)
        assert verify_password("wrongpassword", hashed) is False

    def test_hash_is_unique_per_call(self):
        """Each hash should be unique due to salt."""
        password = "mysecretpassword"
        hash1 = get_password_hash(password)
        hash2 = get_password_hash(password)
        assert hash1 != hash2  # Different salts

    def test_empty_password(self):
        """Empty password should still hash."""
        hashed = get_password_hash("")
        assert verify_password("", hashed) is True


class TestJWTTokens:
    """Tests for JWT token creation and validation."""

    def test_create_access_token(self):
        """Should create a valid JWT token."""
        user_id = str(uuid4())
        token = create_access_token(data={"sub": user_id})
        assert token is not None
        assert len(token) > 0

    def test_decode_access_token(self):
        """Should decode a valid JWT token."""
        user_id = str(uuid4())
        token = create_access_token(data={"sub": user_id})
        payload = decode_access_token(token)
        assert payload["sub"] == user_id

    def test_token_with_custom_expiration(self):
        """Token should respect custom expiration."""
        user_id = str(uuid4())
        token = create_access_token(
            data={"sub": user_id},
            expires_delta=timedelta(hours=1)
        )
        payload = decode_access_token(token)
        assert payload["sub"] == user_id
        assert "exp" in payload

    def test_decode_invalid_token(self):
        """Should raise exception for invalid token."""
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc_info:
            decode_access_token("invalid.token.here")
        assert exc_info.value.status_code == 401

    def test_token_contains_expiration(self):
        """Token payload should contain expiration claim."""
        user_id = str(uuid4())
        token = create_access_token(data={"sub": user_id})
        payload = decode_access_token(token)
        assert "exp" in payload

    def test_token_with_additional_claims(self):
        """Token should preserve additional claims."""
        user_id = str(uuid4())
        token = create_access_token(data={
            "sub": user_id,
            "role": "Admin",
            "custom": "value"
        })
        payload = decode_access_token(token)
        assert payload["sub"] == user_id
        assert payload["role"] == "Admin"
        assert payload["custom"] == "value"
