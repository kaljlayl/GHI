"""
Structured logging configuration for GHI System.
Supports JSON format for production and text format for development.
"""
import logging
import sys
from datetime import datetime
from typing import Optional

from pythonjsonlogger import jsonlogger


class CustomJsonFormatter(jsonlogger.JsonFormatter):
    """
    Custom JSON formatter with additional fields.
    """

    def add_fields(self, log_record, record, message_dict):
        super().add_fields(log_record, record, message_dict)

        # Add timestamp in ISO format
        log_record['timestamp'] = datetime.utcnow().isoformat() + 'Z'

        # Add log level
        log_record['level'] = record.levelname

        # Add logger name
        log_record['logger'] = record.name

        # Add source location
        log_record['source'] = {
            'file': record.pathname,
            'line': record.lineno,
            'function': record.funcName,
        }

        # Add exception info if present
        if record.exc_info:
            log_record['exception'] = self.formatException(record.exc_info)


def setup_logging(
    log_level: str = "INFO",
    log_format: str = "json",
    service_name: str = "ghi-backend"
) -> None:
    """
    Configure application-wide logging.

    Args:
        log_level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_format: Format type ('json' or 'text')
        service_name: Name of the service for log identification
    """
    # Get the root logger
    root_logger = logging.getLogger()

    # Clear any existing handlers
    root_logger.handlers.clear()

    # Create handler for stdout
    handler = logging.StreamHandler(sys.stdout)

    if log_format.lower() == "json":
        # JSON format for production
        formatter = CustomJsonFormatter(
            '%(timestamp)s %(level)s %(name)s %(message)s',
            timestamp=True
        )
        # Add service name to all log records
        old_factory = logging.getLogRecordFactory()

        def record_factory(*args, **kwargs):
            record = old_factory(*args, **kwargs)
            record.service = service_name
            return record

        logging.setLogRecordFactory(record_factory)
    else:
        # Text format for development
        formatter = logging.Formatter(
            '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )

    handler.setFormatter(formatter)
    root_logger.addHandler(handler)
    root_logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))

    # Suppress noisy third-party loggers
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """
    Get a logger with the given name.

    Args:
        name: Logger name (usually __name__)

    Returns:
        Configured logger instance
    """
    return logging.getLogger(name)


class RequestLogger:
    """
    Context manager for logging request lifecycle.
    """

    def __init__(
        self,
        logger: logging.Logger,
        request_id: str,
        method: str,
        path: str,
        user_id: Optional[str] = None
    ):
        self.logger = logger
        self.request_id = request_id
        self.method = method
        self.path = path
        self.user_id = user_id
        self.start_time: Optional[datetime] = None

    def __enter__(self):
        self.start_time = datetime.utcnow()
        self.logger.info(
            "Request started",
            extra={
                "request_id": self.request_id,
                "method": self.method,
                "path": self.path,
                "user_id": self.user_id,
            }
        )
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        duration_ms = (datetime.utcnow() - self.start_time).total_seconds() * 1000

        if exc_type is None:
            self.logger.info(
                "Request completed",
                extra={
                    "request_id": self.request_id,
                    "method": self.method,
                    "path": self.path,
                    "user_id": self.user_id,
                    "duration_ms": round(duration_ms, 2),
                }
            )
        else:
            self.logger.error(
                "Request failed",
                extra={
                    "request_id": self.request_id,
                    "method": self.method,
                    "path": self.path,
                    "user_id": self.user_id,
                    "duration_ms": round(duration_ms, 2),
                    "error": str(exc_val),
                },
                exc_info=True
            )

        return False  # Don't suppress exceptions
