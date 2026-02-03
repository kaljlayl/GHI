"""
GHI System - Global Health Intelligence Platform
Main FastAPI application with production hardening.
"""
import asyncio
import datetime
import logging
import os
import random
from typing import Dict, List, Tuple, Type

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Initialize configuration and logging FIRST
from app.config import settings
from app.logging_config import setup_logging

# Setup structured logging
setup_logging(
    log_level=settings.log_level,
    log_format=settings.log_format,
    service_name="ghi-backend"
)

logger = logging.getLogger(__name__)

# Import database components
from app.database import Base, SessionLocal, engine

# Import middleware and exception handlers
from app.middleware import setup_rate_limiting
from app.middleware.logging_middleware import LoggingMiddleware, setup_correlation_logging
from app.exceptions import setup_exception_handlers

# Import AI analysis queue
from app.services.ai_analysis_queue import start_queue_processor, stop_queue_processor

# Import geocoding queue
from app.services.geocoding_queue import start_geocoding_processor, stop_geocoding_processor

# Import all collectors
from app.services.epidemic_signal_harvester import EpidemicSignalHarvester
from app.services.promed_collector import ProMEDCollector
from app.services.who_don_collector import WHODONCollector
from app.services.ecdc_collector import ECDCCollector
from app.services.cdc_nndss_collector import CDCNNDSSCollector
from app.services.ecdc_rss_collector import ECDCRSSCollector
from app.services.healthmap_collector import HealthMapCollector

# Create tables (for development only - use Alembic in production)
if settings.is_development and not settings.testing:
    Base.metadata.create_all(bind=engine)
    logger.warning("Using create_all() for database - use Alembic migrations in production")

# Initialize FastAPI application
app = FastAPI(
    title="Global Health Intelligence (GHI) System",
    description="Health surveillance and threat detection platform",
    version="1.0.0",
    docs_url="/api/docs" if settings.is_development else None,
    redoc_url="/api/redoc" if settings.is_development else None,
)

# Setup exception handlers
setup_exception_handlers(app)

# Setup rate limiting
setup_rate_limiting(app)

# CORS Configuration - use settings
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list if settings.is_production else ["*"],
    allow_credentials=True if settings.is_production else False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "X-Correlation-ID"],
    expose_headers=["X-Correlation-ID"],
    max_age=3600,
)

# Add logging middleware for correlation IDs and request tracking
app.add_middleware(LoggingMiddleware)

# Setup correlation logging (adds correlation_id to all log records)
setup_correlation_logging()

# Collector registry: (CollectorClass, env_enabled_key, poll_interval_env_key, default_interval_minutes)
COLLECTOR_REGISTRY: List[Tuple[Type, str, str, int]] = [
    (EpidemicSignalHarvester, "ENABLE_BEACON_POLLING", "BEACON_POLL_INTERVAL_MINUTES", 15),
    (ProMEDCollector, "ENABLE_PROMED_POLLING", "PROMED_POLL_INTERVAL_MINUTES", 60),
    (WHODONCollector, "ENABLE_WHO_DON_POLLING", "WHO_DON_POLL_INTERVAL_MINUTES", 120),
    (ECDCCollector, "ENABLE_ECDC_POLLING", "ECDC_POLL_INTERVAL_MINUTES", 240),
    (CDCNNDSSCollector, "ENABLE_CDC_NNDSS_POLLING", "CDC_NNDSS_POLL_INTERVAL_MINUTES", 1440),
    (ECDCRSSCollector, "ENABLE_ECDC_RSS_POLLING", "ECDC_RSS_POLL_INTERVAL_MINUTES", 120),
    (HealthMapCollector, "ENABLE_HEALTHMAP_POLLING", "HEALTHMAP_POLL_INTERVAL_MINUTES", 30),
]


def get_enabled_collectors() -> List[Tuple[Type, int]]:
    """Get list of enabled collectors with their poll intervals."""
    enabled = []
    for collector_class, enabled_env, interval_env, default_interval in COLLECTOR_REGISTRY:
        if os.getenv(enabled_env, "0").lower() in {"1", "true", "yes"}:
            interval = int(os.getenv(interval_env, str(default_interval)))
            enabled.append((collector_class, interval))
            logger.info(f"Collector enabled: {collector_class.SOURCE_NAME} (interval: {interval}min)")
        else:
            logger.info(f"Collector disabled: {collector_class.SOURCE_NAME}")
    return enabled


async def collector_poll_loop(collector_class: Type, interval_minutes: int) -> None:
    """
    Background polling loop for a single collector.
    Each collector runs in its own async task with independent timing.
    """
    source_name = getattr(collector_class, 'SOURCE_NAME', collector_class.__name__)
    jitter_seconds = settings.collector_poll_jitter_seconds

    # Initial delay to stagger collector starts
    initial_delay = random.randint(5, 60)
    logger.info(f"[{source_name}] Starting poll loop in {initial_delay}s (interval: {interval_minutes}min)")
    await asyncio.sleep(initial_delay)

    while True:
        db = SessionLocal()
        try:
            collector = collector_class(db)
            await collector.fetch_and_process()
        except Exception as e:
            logger.error(f"[{source_name}] Poll failed: {e}")
            try:
                db.rollback()
            except Exception:
                pass
        finally:
            db.close()

        # Calculate next sleep with jitter
        sleep_seconds = interval_minutes * 60
        if jitter_seconds > 0:
            sleep_seconds += random.randint(0, jitter_seconds)

        logger.debug(f"[{source_name}] Sleeping {sleep_seconds}s until next poll")
        await asyncio.sleep(sleep_seconds)


async def poll_single_source(source_name: str) -> Dict:
    """
    Manually trigger a poll for a specific source.
    Returns status dict with results.
    """
    for collector_class, _, _, _ in COLLECTOR_REGISTRY:
        if getattr(collector_class, 'SOURCE_NAME', '').lower() == source_name.lower():
            db = SessionLocal()
            try:
                collector = collector_class(db)
                status = collector.get_status()
                if status.get('is_active'):
                    return {"error": "Sync already in progress", "source": source_name}

                count = await collector.fetch_and_process()
                return {"source": source_name, "new_signals": count, "status": "completed"}
            except Exception as e:
                try:
                    db.rollback()
                except Exception:
                    pass
                return {"error": str(e), "source": source_name}
            finally:
                db.close()

    return {"error": f"Unknown source: {source_name}"}


async def poll_all_sources() -> List[Dict]:
    """
    Manually trigger a poll for all enabled sources.
    Returns list of status dicts.
    """
    results = []
    enabled = get_enabled_collectors()

    for collector_class, _ in enabled:
        source_name = getattr(collector_class, 'SOURCE_NAME', collector_class.__name__)
        db = SessionLocal()
        try:
            collector = collector_class(db)
            status = collector.get_status()
            if status.get('is_active'):
                results.append({"source": source_name, "status": "skipped", "reason": "sync in progress"})
                continue

            count = await collector.fetch_and_process()
            results.append({"source": source_name, "new_signals": count, "status": "completed"})
        except Exception as e:
            try:
                db.rollback()
            except Exception:
                pass
            results.append({"source": source_name, "status": "error", "error": str(e)})
        finally:
            db.close()

    return results


def get_all_collector_statuses() -> Dict[str, Dict]:
    """Get status for all registered collectors, keyed by source name."""
    statuses = {}
    db = SessionLocal()
    try:
        for collector_class, enabled_env, _, _ in COLLECTOR_REGISTRY:
            enabled = os.getenv(enabled_env, "0").lower() in {"1", "true", "yes"}
            source_name = getattr(collector_class, 'SOURCE_NAME', collector_class.__name__)

            if enabled:
                collector = collector_class(db)
                status = collector.get_status()
            else:
                status = {
                    "source": source_name,
                    "is_active": False,
                    "enabled": False,
                }

            status["enabled"] = enabled
            statuses[source_name] = status
    finally:
        db.close()

    return statuses


@app.on_event("startup")
async def startup_event() -> None:
    """Application startup: initialize services and start background tasks."""
    logger.info(f"Starting GHI System (environment: {settings.environment})")

    # Start AI analysis queue processor
    await start_queue_processor()

    # Start geocoding queue processor
    await start_geocoding_processor()

    # Start background polling tasks for all enabled collectors
    enabled = get_enabled_collectors()

    if not enabled:
        logger.warning("No collectors enabled. Set ENABLE_*_POLLING=1 to enable data collection.")
    else:
        for collector_class, interval in enabled:
            asyncio.create_task(collector_poll_loop(collector_class, interval))
        logger.info(f"Started {len(enabled)} collector polling tasks")

    logger.info("GHI System startup complete")


@app.on_event("shutdown")
async def shutdown_event() -> None:
    """Application shutdown: cleanup resources."""
    logger.info("GHI System shutting down")

    # Stop AI analysis queue processor
    await stop_queue_processor()

    # Stop geocoding queue processor
    await stop_geocoding_processor()


# Legacy health endpoints (kept for backward compatibility)
@app.get("/")
def read_root():
    return {"status": "GHI System API is running"}


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.get("/test-async-health")
async def test_async_health():
    """Test endpoint to verify async behavior - should respond quickly even during scraping"""
    return {"status": "responsive", "timestamp": datetime.datetime.utcnow().isoformat()}


# API Routers
from app.api.v1 import signals, assessments, escalations, auth, notifications, devtools
from app.api.v1 import health

app.include_router(auth.router, prefix="/api/v1/auth", tags=["Authentication"])
app.include_router(signals.router, prefix="/api/v1/signals", tags=["Signals"])
app.include_router(assessments.router, prefix="/api/v1/assessments", tags=["Assessments"])
app.include_router(escalations.router, prefix="/api/v1/escalations", tags=["Escalations"])
app.include_router(notifications.router, prefix="/api/v1/notifications", tags=["Notifications"])
app.include_router(devtools.router, prefix="/api/v1/devtools", tags=["DevTools"])
app.include_router(health.router, prefix="/api/v1/health", tags=["Health"])
