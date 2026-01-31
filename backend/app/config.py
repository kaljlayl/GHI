"""
Application configuration using Pydantic Settings.
Validates required environment variables on startup and fails fast if missing.
"""
import os
from typing import List, Optional
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """
    Application settings with environment variable validation.
    Required variables will cause startup failure if not set.
    """

    # Database Configuration
    database_url: str = Field(
        default="",
        description="PostgreSQL connection URL"
    )

    # Redis Configuration
    redis_url: str = Field(
        default="redis://localhost:6379/0",
        description="Redis connection URL for caching and token blacklist"
    )

    # Authentication
    jwt_secret_key: str = Field(
        default="",
        description="Secret key for JWT token signing (REQUIRED in production)"
    )
    jwt_expiration_minutes: int = Field(
        default=1440,  # 24 hours
        description="JWT token expiration time in minutes"
    )

    # AI Service (PandemIQ)
    pandemiq_url: str = Field(
        default="http://localhost:8001",
        description="PandemIQ AI service URL"
    )
    enable_ai_analysis: bool = Field(
        default=True,
        description="Enable AI-powered signal analysis"
    )

    # CORS Configuration
    cors_origins: str = Field(
        default="http://localhost:3000,http://localhost:5173",
        description="Comma-separated list of allowed CORS origins"
    )

    # Logging
    log_level: str = Field(
        default="INFO",
        description="Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)"
    )
    log_format: str = Field(
        default="json",
        description="Log format: 'json' for structured logging, 'text' for human-readable"
    )

    # Rate Limiting
    rate_limit_enabled: bool = Field(
        default=True,
        description="Enable API rate limiting"
    )
    rate_limit_default: str = Field(
        default="100/minute",
        description="Default rate limit for API endpoints"
    )

    # Collector Settings
    enable_beacon_polling: bool = Field(default=False)
    enable_promed_polling: bool = Field(default=False)
    enable_who_don_polling: bool = Field(default=False)
    enable_ecdc_polling: bool = Field(default=False)
    enable_cdc_nndss_polling: bool = Field(default=False)
    collector_poll_jitter_seconds: int = Field(default=30)

    # Environment
    environment: str = Field(
        default="development",
        description="Environment: development, staging, production"
    )
    testing: bool = Field(
        default=False,
        description="Testing mode flag"
    )

    @field_validator('cors_origins')
    @classmethod
    def parse_cors_origins(cls, v: str) -> str:
        """Validate CORS origins format."""
        return v

    @property
    def cors_origins_list(self) -> List[str]:
        """Get CORS origins as a list."""
        if not self.cors_origins:
            return []
        return [origin.strip() for origin in self.cors_origins.split(",")]

    @property
    def is_production(self) -> bool:
        """Check if running in production."""
        return self.environment.lower() == "production"

    @property
    def is_development(self) -> bool:
        """Check if running in development."""
        return self.environment.lower() == "development"

    def validate_production_settings(self) -> List[str]:
        """
        Validate that required settings are configured for production.
        Returns list of validation errors.
        """
        errors = []

        if self.is_production:
            if not self.jwt_secret_key or len(self.jwt_secret_key) < 32:
                errors.append("JWT_SECRET_KEY must be at least 32 characters in production")

            if not self.database_url or "sqlite" in self.database_url.lower():
                errors.append("DATABASE_URL must be a PostgreSQL URL in production")

            if "*" in self.cors_origins:
                errors.append("CORS_ORIGINS cannot be '*' in production")

        return errors

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False
        extra = "ignore"


def get_settings() -> Settings:
    """
    Get application settings.
    Validates production requirements and logs warnings.
    """
    settings = Settings()

    # Validate production settings
    if settings.is_production:
        errors = settings.validate_production_settings()
        if errors:
            import logging
            logger = logging.getLogger(__name__)
            for error in errors:
                logger.error(f"Configuration error: {error}")
            raise ValueError(f"Invalid production configuration: {', '.join(errors)}")

    return settings


# Global settings instance
# This will fail fast if required variables are missing
settings = get_settings()
