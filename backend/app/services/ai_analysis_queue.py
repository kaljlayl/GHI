"""
AI Analysis Queue Service

Provides async background processing for AI analysis of newly collected signals.
Uses asyncio queues to prevent blocking collectors during signal creation.
"""

import asyncio
import logging
import os
from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.schema import Signal
from app.services.ai_client import AIClient

logger = logging.getLogger(__name__)

# Global queue for AI analysis tasks
_analysis_queue: Optional[asyncio.Queue] = None
_queue_processor_task: Optional[asyncio.Task] = None
_enabled = False


def is_enabled() -> bool:
    """Check if auto-analysis is enabled."""
    return os.getenv("AUTO_ANALYZE_NEW_SIGNALS", "false").lower() in {"1", "true", "yes"}


async def queue_signal_for_analysis(signal_id: UUID, priority: int = 0) -> bool:
    """
    Queue a signal for AI analysis.

    Args:
        signal_id: UUID of the signal to analyze
        priority: Priority level (higher = more urgent, 0 = normal)

    Returns:
        True if queued successfully, False if queue is disabled
    """
    global _analysis_queue

    if not _enabled or not _analysis_queue:
        logger.debug(f"AI analysis queue disabled, skipping signal {signal_id}")
        return False

    try:
        await _analysis_queue.put((priority, signal_id))
        logger.debug(f"Queued signal {signal_id} for AI analysis (priority={priority})")
        return True
    except Exception as e:
        logger.error(f"Failed to queue signal {signal_id}: {e}")
        return False


async def _process_analysis_queue():
    """
    Background task that processes the AI analysis queue.
    Runs continuously until shutdown.
    """
    global _analysis_queue

    logger.info("AI analysis queue processor started")

    while True:
        try:
            # Wait for next signal (blocks until available)
            priority, signal_id = await _analysis_queue.get()

            logger.info(f"Processing AI analysis for signal {signal_id} (priority={priority})")

            # Create new DB session for this task
            db = SessionLocal()
            try:
                signal = db.query(Signal).filter(Signal.id == signal_id).first()

                if not signal:
                    logger.warning(f"Signal {signal_id} not found, skipping analysis")
                    continue

                # Skip if already analyzed
                if signal.ai_last_processed_at:
                    logger.debug(f"Signal {signal_id} already analyzed, skipping")
                    continue

                # Run AI analysis
                ai_client = AIClient(db)
                result = await ai_client.pipeline_signal(signal)

                if result:
                    db.commit()
                    logger.info(f"Successfully analyzed signal {signal_id}")
                else:
                    logger.warning(f"AI analysis returned None for signal {signal_id}")

            except Exception as e:
                logger.error(f"Error analyzing signal {signal_id}: {e}")
                db.rollback()
            finally:
                db.close()
                _analysis_queue.task_done()

        except asyncio.CancelledError:
            logger.info("AI analysis queue processor shutting down")
            break
        except Exception as e:
            logger.error(f"Unexpected error in analysis queue processor: {e}")
            await asyncio.sleep(5)  # Brief pause before retrying


async def start_queue_processor():
    """
    Start the AI analysis queue processor.
    Called during application startup.
    """
    global _analysis_queue, _queue_processor_task, _enabled

    _enabled = is_enabled()

    if not _enabled:
        logger.info("Auto-analysis disabled (AUTO_ANALYZE_NEW_SIGNALS not set)")
        return

    # Create queue with max size to prevent memory issues
    max_queue_size = int(os.getenv("AI_QUEUE_MAX_SIZE", "1000"))
    _analysis_queue = asyncio.Queue(maxsize=max_queue_size)

    # Start background processor
    _queue_processor_task = asyncio.create_task(_process_analysis_queue())

    logger.info(f"AI analysis queue started (max_size={max_queue_size})")


async def stop_queue_processor():
    """
    Stop the AI analysis queue processor.
    Called during application shutdown.
    """
    global _queue_processor_task, _analysis_queue

    if not _queue_processor_task:
        return

    logger.info("Stopping AI analysis queue processor...")

    # Cancel the processor task
    _queue_processor_task.cancel()

    try:
        await _queue_processor_task
    except asyncio.CancelledError:
        pass

    # Wait for remaining tasks to complete (with timeout)
    if _analysis_queue:
        try:
            await asyncio.wait_for(_analysis_queue.join(), timeout=30.0)
            logger.info("AI analysis queue drained successfully")
        except asyncio.TimeoutError:
            logger.warning("Timeout waiting for queue to drain")

    _queue_processor_task = None
    _analysis_queue = None

    logger.info("AI analysis queue stopped")


def get_queue_status() -> dict:
    """Get current queue status for monitoring."""
    global _analysis_queue, _enabled

    if not _enabled:
        return {
            "enabled": False,
            "queue_size": 0,
            "max_size": 0,
            "status": "disabled"
        }

    if not _analysis_queue:
        return {
            "enabled": True,
            "queue_size": 0,
            "max_size": 0,
            "status": "not_started"
        }

    return {
        "enabled": True,
        "queue_size": _analysis_queue.qsize(),
        "max_size": _analysis_queue.maxsize,
        "status": "running"
    }
