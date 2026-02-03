"""
Logging Middleware with Correlation ID Support.

Provides structured logging with correlation IDs for request tracing
across the GHI system. Each request receives a unique ID that propagates
to all downstream services.
"""

import logging
import time
import uuid
from contextvars import ContextVar
from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)

# Context variable for correlation ID - accessible throughout the request lifecycle
correlation_id_ctx: ContextVar[str] = ContextVar("correlation_id", default="")


def get_correlation_id() -> str:
    """Get the current correlation ID from context."""
    return correlation_id_ctx.get()


def generate_correlation_id() -> str:
    """Generate a new correlation ID."""
    return str(uuid.uuid4())[:8]  # Short form for readability


class LoggingMiddleware(BaseHTTPMiddleware):
    """
    Middleware that adds correlation IDs and request/response logging.
    
    Features:
    - Generates or extracts correlation ID from X-Correlation-ID header
    - Logs request start with method, path, and client info
    - Logs response with status code and duration
    - Adds correlation ID to response headers
    """
    
    # Paths to exclude from detailed logging (health checks, static files)
    EXCLUDED_PATHS = {"/health", "/", "/favicon.ico", "/docs", "/openapi.json"}
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Extract or generate correlation ID
        correlation_id = request.headers.get("X-Correlation-ID") or generate_correlation_id()
        correlation_id_ctx.set(correlation_id)
        
        # Start timing
        start_time = time.perf_counter()
        
        # Log request (skip for excluded paths)
        path = request.url.path
        should_log = path not in self.EXCLUDED_PATHS
        
        if should_log:
            client_ip = request.client.host if request.client else "unknown"
            logger.info(
                f"[{correlation_id}] → {request.method} {path} "
                f"(client={client_ip})"
            )
        
        # Process request
        try:
            response = await call_next(request)
        except Exception as e:
            # Log unhandled exceptions
            duration_ms = (time.perf_counter() - start_time) * 1000
            logger.error(
                f"[{correlation_id}] ✗ {request.method} {path} "
                f"ERROR: {type(e).__name__}: {str(e)[:100]} "
                f"({duration_ms:.1f}ms)"
            )
            raise
        
        # Calculate duration
        duration_ms = (time.perf_counter() - start_time) * 1000
        
        # Add correlation ID to response headers
        response.headers["X-Correlation-ID"] = correlation_id
        
        # Log response
        if should_log:
            status_emoji = "✓" if response.status_code < 400 else "✗"
            log_level = logging.INFO if response.status_code < 400 else logging.WARNING
            logger.log(
                log_level,
                f"[{correlation_id}] {status_emoji} {request.method} {path} "
                f"→ {response.status_code} ({duration_ms:.1f}ms)"
            )
        
        return response


class RequestContextMiddleware(BaseHTTPMiddleware):
    """
    Lightweight middleware that only sets correlation ID context.
    Use this if you want correlation IDs without full request logging.
    """
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        correlation_id = request.headers.get("X-Correlation-ID") or generate_correlation_id()
        correlation_id_ctx.set(correlation_id)
        
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = correlation_id
        
        return response


# Logging filter to add correlation ID to all log records
class CorrelationIdFilter(logging.Filter):
    """Adds correlation_id to log records for structured logging."""

    def filter(self, record: logging.LogRecord) -> bool:
        # Always set correlation_id - use "bg" (background) when not in request context
        cid = get_correlation_id()
        record.correlation_id = cid if cid else "bg"
        return True


def setup_correlation_logging():
    """
    Configure logging to include correlation IDs.

    Call this during application startup to ensure all loggers
    include correlation IDs in their output.

    Note: We only add the filter, NOT modify the formatter globally.
    The correlation ID is included in log messages by the middleware itself
    (e.g., "[abc123] → GET /path"). Modifying the global formatter would
    break background tasks that run outside HTTP context because the filter
    runs AFTER the format string is validated.
    """
    # Add filter to root logger - this makes correlation_id available via record.correlation_id
    # for any code that wants to access it, but we don't require it in format strings
    root_logger = logging.getLogger()
    root_logger.addFilter(CorrelationIdFilter())

    logger.info("Correlation logging configured")
