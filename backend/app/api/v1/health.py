"""
Comprehensive health check endpoints for GHI System.
Provides liveness, readiness, and detailed status checks.
"""
import logging
from datetime import datetime
from typing import Dict, Any

import httpx
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.services.token_blacklist import get_redis_client, get_blacklist_stats

logger = logging.getLogger(__name__)

router = APIRouter()


async def check_database(db: Session) -> Dict[str, Any]:
    """Check database connectivity."""
    try:
        db.execute(text("SELECT 1"))
        return {"status": "healthy", "latency_ms": 0}
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        return {"status": "unhealthy", "error": str(e)}


async def check_redis() -> Dict[str, Any]:
    """Check Redis connectivity."""
    try:
        client = get_redis_client()
        if client is None:
            return {"status": "unavailable", "error": "Not configured"}

        start = datetime.utcnow()
        client.ping()
        latency = (datetime.utcnow() - start).total_seconds() * 1000

        return {"status": "healthy", "latency_ms": round(latency, 2)}
    except Exception as e:
        logger.error(f"Redis health check failed: {e}")
        return {"status": "unhealthy", "error": str(e)}


async def check_pandemiq() -> Dict[str, Any]:
    """Check PandemIQ AI service connectivity."""
    if not settings.enable_ai_analysis:
        return {"status": "disabled", "reason": "AI analysis disabled"}

    try:
        async with httpx.AsyncClient() as client:
            start = datetime.utcnow()
            response = await client.get(
                f"{settings.pandemiq_url}/health",
                timeout=5.0
            )
            latency = (datetime.utcnow() - start).total_seconds() * 1000

            if response.status_code == 200:
                return {"status": "healthy", "latency_ms": round(latency, 2)}
            else:
                return {
                    "status": "unhealthy",
                    "error": f"HTTP {response.status_code}"
                }
    except httpx.TimeoutException:
        return {"status": "unhealthy", "error": "Timeout"}
    except Exception as e:
        logger.error(f"PandemIQ health check failed: {e}")
        return {"status": "unhealthy", "error": str(e)}


@router.get("/")
async def health_check():
    """
    Basic liveness check.
    Returns 200 if the service is running.
    Use this for Kubernetes liveness probes.
    """
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}


@router.get("/live")
async def liveness_check():
    """
    Liveness probe endpoint.
    Returns 200 if the service process is alive.
    """
    return {"status": "alive"}


@router.get("/ready")
async def readiness_check(db: Session = Depends(get_db)):
    """
    Readiness probe endpoint.
    Checks all critical dependencies before accepting traffic.
    Returns 503 if any critical dependency is unhealthy.
    """
    checks = {}

    # Check database (critical)
    checks["database"] = await check_database(db)

    # Check Redis (non-critical, degraded mode possible)
    checks["redis"] = await check_redis()

    # Check PandemIQ (non-critical if AI disabled)
    checks["pandemiq"] = await check_pandemiq()

    # Determine overall status
    critical_healthy = checks["database"]["status"] == "healthy"
    all_healthy = all(
        c.get("status") in ["healthy", "disabled", "unavailable"]
        for c in checks.values()
    )

    if critical_healthy:
        status = "ready" if all_healthy else "degraded"
        status_code = 200
    else:
        status = "not_ready"
        status_code = 503

    return JSONResponse(
        status_code=status_code,
        content={
            "status": status,
            "timestamp": datetime.utcnow().isoformat(),
            "checks": checks,
        }
    )


@router.get("/detailed")
async def detailed_health_check(db: Session = Depends(get_db)):
    """
    Detailed health check with system information.
    Includes version, uptime, and detailed component status.
    """
    checks = {}

    # Database check
    checks["database"] = await check_database(db)

    # Redis check with stats
    checks["redis"] = await check_redis()
    if checks["redis"]["status"] == "healthy":
        checks["redis"]["blacklist_stats"] = get_blacklist_stats()

    # PandemIQ check
    checks["pandemiq"] = await check_pandemiq()

    # Configuration status
    config_status = {
        "environment": settings.environment,
        "ai_enabled": settings.enable_ai_analysis,
        "rate_limiting": settings.rate_limit_enabled,
        "collectors": {
            "beacon": settings.enable_beacon_polling,
            "promed": settings.enable_promed_polling,
            "who_don": settings.enable_who_don_polling,
            "ecdc": settings.enable_ecdc_polling,
            "cdc_nndss": settings.enable_cdc_nndss_polling,
        }
    }

    # Determine overall status
    critical_healthy = checks["database"]["status"] == "healthy"

    return JSONResponse(
        status_code=200 if critical_healthy else 503,
        content={
            "status": "healthy" if critical_healthy else "unhealthy",
            "timestamp": datetime.utcnow().isoformat(),
            "version": "1.0.0",
            "service": "ghi-backend",
            "checks": checks,
            "config": config_status,
        }
    )
