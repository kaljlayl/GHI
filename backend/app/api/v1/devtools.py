import asyncio
import logging
import os
from collections import deque
from datetime import datetime
from typing import AsyncGenerator, Dict, List

import httpx
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import text

from app.models.schema import User
from app.auth import get_current_user

router = APIRouter()

# In-memory log buffer (ring buffer for each service)
MAX_LOG_LINES = 500


class LogBuffer:
    """Thread-safe ring buffer for log storage."""
    _buffers: Dict[str, deque] = {
        "backend": deque(maxlen=MAX_LOG_LINES),
        "scraper": deque(maxlen=MAX_LOG_LINES),
    }
    _listeners: Dict[str, List[asyncio.Queue]] = {
        "backend": [],
        "scraper": [],
    }

    @classmethod
    def add_log(cls, service: str, message: str):
        if service in cls._buffers:
            entry = f"[{datetime.utcnow().strftime('%H:%M:%S')}] {message}"
            cls._buffers[service].append(entry)
            # Notify listeners
            for queue in cls._listeners.get(service, []):
                try:
                    queue.put_nowait(entry)
                except asyncio.QueueFull:
                    pass

    @classmethod
    def get_logs(cls, service: str) -> List[str]:
        return list(cls._buffers.get(service, []))

    @classmethod
    def subscribe(cls, service: str) -> asyncio.Queue:
        queue = asyncio.Queue(maxsize=100)
        if service not in cls._listeners:
            cls._listeners[service] = []
        cls._listeners[service].append(queue)
        return queue

    @classmethod
    def unsubscribe(cls, service: str, queue: asyncio.Queue):
        if service in cls._listeners and queue in cls._listeners[service]:
            cls._listeners[service].remove(queue)


class DevToolsLogHandler(logging.Handler):
    """Custom log handler that captures logs to in-memory buffer."""

    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def emit(self, record):
        try:
            msg = self.format(record)
            LogBuffer.add_log(self.service, msg)
        except Exception:
            pass


# Install log handlers on import (with idempotency check to avoid duplicates during autoreload)
_log_capture_initialized = False


def setup_log_capture():
    """Set up log capture handlers. Idempotent - safe to call multiple times."""
    global _log_capture_initialized
    if _log_capture_initialized:
        return
    _log_capture_initialized = True

    # Capture root logger for backend
    backend_handler = DevToolsLogHandler("backend")
    backend_handler.setFormatter(logging.Formatter('%(levelname)s: %(message)s'))
    logging.getLogger().addHandler(backend_handler)

    # Capture uvicorn access logs
    uvicorn_handler = DevToolsLogHandler("backend")
    uvicorn_handler.setFormatter(logging.Formatter('%(message)s'))
    logging.getLogger("uvicorn.access").addHandler(uvicorn_handler)

    # Capture beacon collector logs specifically for scraper
    scraper_handler = DevToolsLogHandler("scraper")
    scraper_handler.setFormatter(logging.Formatter('%(levelname)s: %(message)s'))
    logging.getLogger("app.services.epidemic_signal_harvester").addHandler(scraper_handler)


setup_log_capture()


async def stream_logs(service: str) -> AsyncGenerator[str, None]:
    """Stream logs from in-memory buffer."""
    queue = LogBuffer.subscribe(service)
    try:
        # First send existing logs
        for line in LogBuffer.get_logs(service):
            yield f"data: {line}\n\n"

        # Then stream new logs
        while True:
            try:
                line = await asyncio.wait_for(queue.get(), timeout=30)
                yield f"data: {line}\n\n"
            except asyncio.TimeoutError:
                # Send keepalive
                yield f"data: [keepalive]\n\n"
    except asyncio.CancelledError:
        raise
    finally:
        LogBuffer.unsubscribe(service, queue)


@router.get("/logs/{service}")
async def get_service_logs(
    service: str,
    current_user: User = Depends(get_current_user)
):
    """Stream logs from a service (SSE)."""
    valid_services = ["backend", "scraper", "ai"]
    if service not in valid_services:
        return {"error": f"Unknown service: {service}. Valid: {valid_services}"}

    if service == "ai":
        # AI logs need special handling - fetch from PandIQ service
        return {"error": "AI log streaming not yet implemented", "logs": []}

    return StreamingResponse(
        stream_logs(service),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )


@router.get("/logs-snapshot/{service}")
async def get_logs_snapshot(
    service: str,
    lines: int = Query(default=50, ge=10, le=500),
    current_user: User = Depends(get_current_user)
):
    """Get a snapshot of recent logs."""
    valid_services = ["backend", "scraper", "ai"]
    if service not in valid_services:
        return {"error": f"Unknown service: {service}", "logs": []}

    if service == "ai":
        # Try to fetch AI logs from PandIQ health endpoint
        pandiq_url = os.getenv("PANDIQ_URL", "http://pandiq-ai:8001")
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(f"{pandiq_url}/health")
                if resp.status_code == 200:
                    return {
                        "service": "ai",
                        "logs": [
                            f"[INFO] PandIQ service is healthy",
                            f"[INFO] Health response: {resp.json()}",
                        ]
                    }
                else:
                    return {
                        "service": "ai",
                        "logs": [f"[WARNING] PandIQ returned status {resp.status_code}"]
                    }
        except Exception as e:
            return {"service": "ai", "logs": [f"[ERROR] Cannot reach PandIQ: {str(e)}"]}

    logs = LogBuffer.get_logs(service)
    return {"service": service, "logs": logs[-lines:]}


@router.get("/status")
async def get_services_status(current_user: User = Depends(get_current_user)):
    """Get status of all services via health checks."""
    services = [
        {"name": "backend", "url": None, "description": "API Server"},
        {"name": "ai", "url": os.getenv("PANDIQ_URL", "http://pandiq-ai:8001") + "/health", "description": "PandIQ AI"},
        {"name": "postgres", "url": None, "description": "Database"},
        {"name": "redis", "url": None, "description": "Cache"},
    ]

    results = []

    async with httpx.AsyncClient(timeout=3) as client:
        for svc in services:
            status = "running"  # Default for services without health endpoints

            if svc["url"]:
                try:
                    resp = await client.get(svc["url"])
                    status = "running" if resp.status_code == 200 else "unhealthy"
                except Exception:
                    status = "offline"
            elif svc["name"] == "backend":
                status = "running"  # We're running if this code executes
            elif svc["name"] == "postgres":
                # Check DB connection
                from app.database import SessionLocal
                try:
                    db = SessionLocal()
                    db.execute(text("SELECT 1"))
                    db.close()
                    status = "running"
                except Exception:
                    status = "offline"
            elif svc["name"] == "redis":
                redis_url = os.getenv("REDIS_URL", "redis://redis:6379")
                try:
                    import redis
                    r = redis.from_url(redis_url)
                    r.ping()
                    status = "running"
                except Exception:
                    status = "offline"

            results.append({
                "name": svc["name"],
                "description": svc["description"],
                "status": status
            })

    return {"services": results}


# Add a manual log entry endpoint for testing
@router.post("/log/{service}")
async def add_log_entry(
    service: str,
    message: str,
    current_user: User = Depends(get_current_user)
):
    """Manually add a log entry (for testing)."""
    if service not in ["backend", "scraper"]:
        return {"error": "Invalid service"}
    LogBuffer.add_log(service, message)
    return {"status": "ok", "message": message}


# AI Analysis Queue Control
@router.get("/queue/status")
async def get_queue_status(current_user: User = Depends(get_current_user)):
    """Get AI analysis queue status."""
    from app.services import ai_analysis_queue
    status = ai_analysis_queue.get_queue_status()
    return status


@router.post("/queue/pause")
async def pause_queue(current_user: User = Depends(get_current_user)):
    """Pause the AI analysis queue."""
    # Check role permissions
    if current_user.role not in ["Senior Analyst", "Director", "Admin"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    from app.services import ai_analysis_queue
    await ai_analysis_queue.stop_queue_processor()
    return {"status": "paused", "message": "AI analysis queue paused successfully"}


@router.post("/queue/resume")
async def resume_queue(current_user: User = Depends(get_current_user)):
    """Resume the AI analysis queue."""
    # Check role permissions
    if current_user.role not in ["Senior Analyst", "Director", "Admin"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    from app.services import ai_analysis_queue
    await ai_analysis_queue.start_queue_processor()
    return {"status": "running", "message": "AI analysis queue resumed successfully"}
