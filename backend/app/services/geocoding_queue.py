"""
Background Geocoding Queue Service

Decouples geocoding from signal collection to prevent blocking.
Signals are saved immediately and geocoded asynchronously.
"""

import asyncio
import logging
import os
from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.schema import Signal
from app.services.geocoding_service import geocode_signal_location
from app.services.data_standards import GeocodeSource

logger = logging.getLogger(__name__)

# Global queue for geocoding tasks
_geocoding_queue: Optional[asyncio.Queue] = None
_geocoding_processor_task: Optional[asyncio.Task] = None
_enabled = True


async def queue_signal_for_geocoding(signal_id: UUID, country: str, location: Optional[str] = None) -> bool:
    """
    Queue a signal for background geocoding.

    Args:
        signal_id: UUID of the signal to geocode
        country: Country name
        location: Optional specific location

    Returns:
        True if queued successfully
    """
    global _geocoding_queue

    if not _enabled or not _geocoding_queue:
        logger.debug(f"Geocoding queue disabled, skipping signal {signal_id}")
        return False

    try:
        await _geocoding_queue.put((signal_id, country, location))
        logger.debug(f"Queued signal {signal_id} for geocoding")
        return True
    except Exception as e:
        logger.error(f"Failed to queue signal {signal_id} for geocoding: {e}")
        return False


async def _process_geocoding_queue():
    """Background task that processes geocoding queue."""
    global _geocoding_queue

    logger.info("Geocoding queue processor started")

    while True:
        try:
            # Wait for next signal
            signal_id, country, location = await _geocoding_queue.get()

            logger.debug(f"Geocoding signal {signal_id}: {country}, {location}")

            # Create new DB session
            db = SessionLocal()
            try:
                signal = db.query(Signal).filter(Signal.id == signal_id).first()

                if not signal:
                    logger.warning(f"Signal {signal_id} not found for geocoding")
                    continue

                # Skip if already geocoded
                if signal.latitude and signal.longitude:
                    logger.debug(f"Signal {signal_id} already geocoded, skipping")
                    continue

                # Geocode location
                geocode_result = await geocode_signal_location(country, location, db=db)

                # Update signal with geocoding results
                signal.latitude = geocode_result.get("latitude")
                signal.longitude = geocode_result.get("longitude")
                signal.geocoded_at = geocode_result.get("geocoded_at")
                signal.geocode_source = geocode_result.get("geocode_source") or GeocodeSource.PENDING.value
                signal.location_hash = geocode_result.get("location_hash")

                db.commit()
                logger.debug(f"Successfully geocoded signal {signal_id}")

            except Exception as e:
                logger.error(f"Error geocoding signal {signal_id}: {e}")
                db.rollback()
            finally:
                db.close()
                _geocoding_queue.task_done()

        except asyncio.CancelledError:
            logger.info("Geocoding queue processor shutting down")
            break
        except Exception as e:
            logger.error(f"Unexpected error in geocoding queue processor: {e}")
            await asyncio.sleep(1)  # Brief pause before retrying


async def start_geocoding_processor():
    """Start the geocoding queue processor."""
    global _geocoding_queue, _geocoding_processor_task, _enabled

    if not _enabled:
        logger.info("Geocoding queue disabled")
        return

    # Create queue with max size
    max_queue_size = int(os.getenv("GEOCODING_QUEUE_MAX_SIZE", "10000"))
    _geocoding_queue = asyncio.Queue(maxsize=max_queue_size)

    # Start background processor
    _geocoding_processor_task = asyncio.create_task(_process_geocoding_queue())

    logger.info(f"Geocoding queue started (max_size={max_queue_size})")


async def stop_geocoding_processor():
    """Stop the geocoding queue processor."""
    global _geocoding_processor_task, _geocoding_queue

    if not _geocoding_processor_task:
        return

    logger.info("Stopping geocoding queue processor...")

    # Cancel the processor task
    _geocoding_processor_task.cancel()

    try:
        await _geocoding_processor_task
    except asyncio.CancelledError:
        pass

    # Wait for remaining tasks (with timeout)
    if _geocoding_queue:
        try:
            await asyncio.wait_for(_geocoding_queue.join(), timeout=30.0)
            logger.info("Geocoding queue drained successfully")
        except asyncio.TimeoutError:
            logger.warning("Timeout waiting for geocoding queue to drain")

    _geocoding_processor_task = None
    _geocoding_queue = None

    logger.info("Geocoding queue stopped")


def get_queue_status() -> dict:
    """Get current geocoding queue status."""
    global _geocoding_queue, _enabled

    if not _enabled:
        return {
            "enabled": False,
            "queue_size": 0,
            "max_size": 0,
            "status": "disabled"
        }

    if not _geocoding_queue:
        return {
            "enabled": True,
            "queue_size": 0,
            "max_size": 0,
            "status": "not_started"
        }

    return {
        "enabled": True,
        "queue_size": _geocoding_queue.qsize(),
        "max_size": _geocoding_queue.maxsize,
        "status": "running"
    }
