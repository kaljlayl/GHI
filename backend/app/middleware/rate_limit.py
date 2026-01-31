"""
API Rate Limiting middleware using slowapi.
Protects endpoints from abuse and DoS attacks.
"""
import logging
from typing import Callable, Optional

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.config import settings

logger = logging.getLogger(__name__)


def get_client_identifier(request: Request) -> str:
    """
    Get unique identifier for rate limiting.
    Uses authenticated user ID if available, otherwise IP address.

    Args:
        request: FastAPI request object

    Returns:
        Unique identifier string
    """
    # Try to get user ID from request state (set by auth middleware)
    user_id = getattr(request.state, "user_id", None)
    if user_id:
        return f"user:{user_id}"

    # Fall back to IP address
    return get_remote_address(request)


# Create limiter instance
limiter = Limiter(
    key_func=get_client_identifier,
    default_limits=[settings.rate_limit_default] if settings.rate_limit_enabled else [],
    enabled=settings.rate_limit_enabled,
    storage_uri=settings.redis_url if settings.redis_url else None,
)


def custom_rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> Response:
    """
    Custom handler for rate limit exceeded errors.
    Returns a structured JSON response with retry information.
    """
    logger.warning(
        f"Rate limit exceeded for {get_client_identifier(request)}: {exc.detail}"
    )

    return JSONResponse(
        status_code=429,
        content={
            "detail": "Rate limit exceeded",
            "error": "too_many_requests",
            "message": str(exc.detail),
            "retry_after": getattr(exc, "retry_after", 60),
        },
        headers={
            "Retry-After": str(getattr(exc, "retry_after", 60)),
            "X-RateLimit-Limit": request.headers.get("X-RateLimit-Limit", ""),
            "X-RateLimit-Remaining": "0",
        }
    )


def setup_rate_limiting(app: FastAPI) -> None:
    """
    Configure rate limiting for the FastAPI application.

    Args:
        app: FastAPI application instance
    """
    if not settings.rate_limit_enabled:
        logger.info("Rate limiting is disabled")
        return

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, custom_rate_limit_exceeded_handler)

    logger.info(f"Rate limiting enabled: {settings.rate_limit_default}")


# Pre-configured rate limit decorators for common use cases
def rate_limit_auth(limit: str = "10/minute"):
    """Rate limit for authentication endpoints (stricter)."""
    return limiter.limit(limit)


def rate_limit_api(limit: str = "100/minute"):
    """Rate limit for standard API endpoints."""
    return limiter.limit(limit)


def rate_limit_heavy(limit: str = "10/minute"):
    """Rate limit for resource-intensive endpoints."""
    return limiter.limit(limit)


def rate_limit_export(limit: str = "5/minute"):
    """Rate limit for data export endpoints."""
    return limiter.limit(limit)
