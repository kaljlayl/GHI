"""
JWT Token Blacklist Service using Redis.
Enables token revocation for logout and security purposes.
"""
import logging
from datetime import timedelta
from typing import Optional

import redis
from redis.exceptions import RedisError

from app.config import settings

logger = logging.getLogger(__name__)

# Redis client singleton
_redis_client: Optional[redis.Redis] = None


def get_redis_client() -> redis.Redis:
    """
    Get or create Redis client singleton.

    Returns:
        Redis client instance
    """
    global _redis_client

    if _redis_client is None:
        try:
            _redis_client = redis.Redis.from_url(
                settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=5,
            )
            # Test connection
            _redis_client.ping()
            logger.info("Redis connection established for token blacklist")
        except RedisError as e:
            logger.warning(f"Redis connection failed: {e}. Token blacklist disabled.")
            _redis_client = None

    return _redis_client


def blacklist_token(token: str, expires_in_seconds: int) -> bool:
    """
    Add a token to the blacklist.

    Args:
        token: JWT token to blacklist
        expires_in_seconds: TTL matching the token's remaining lifetime

    Returns:
        True if successfully blacklisted, False otherwise
    """
    client = get_redis_client()
    if client is None:
        logger.warning("Token blacklist unavailable - Redis not connected")
        return False

    try:
        key = f"blacklist:{token}"
        client.setex(key, timedelta(seconds=expires_in_seconds), "1")
        logger.info(f"Token blacklisted (expires in {expires_in_seconds}s)")
        return True
    except RedisError as e:
        logger.error(f"Failed to blacklist token: {e}")
        return False


def is_token_blacklisted(token: str) -> bool:
    """
    Check if a token is blacklisted.

    Args:
        token: JWT token to check

    Returns:
        True if blacklisted, False otherwise
    """
    client = get_redis_client()
    if client is None:
        # If Redis is unavailable, allow the token (fail open)
        # In production, you might want to fail closed instead
        return False

    try:
        key = f"blacklist:{token}"
        return client.exists(key) > 0
    except RedisError as e:
        logger.error(f"Failed to check token blacklist: {e}")
        return False


def blacklist_all_user_tokens(user_id: str, expires_in_seconds: int = 86400) -> bool:
    """
    Blacklist all tokens for a specific user (force logout everywhere).

    Args:
        user_id: User ID to blacklist tokens for
        expires_in_seconds: TTL for the blacklist entry

    Returns:
        True if successful, False otherwise
    """
    client = get_redis_client()
    if client is None:
        return False

    try:
        key = f"user_blacklist:{user_id}"
        client.setex(key, timedelta(seconds=expires_in_seconds), "1")
        logger.info(f"All tokens blacklisted for user {user_id}")
        return True
    except RedisError as e:
        logger.error(f"Failed to blacklist user tokens: {e}")
        return False


def is_user_blacklisted(user_id: str) -> bool:
    """
    Check if all tokens for a user are blacklisted.

    Args:
        user_id: User ID to check

    Returns:
        True if user's tokens are blacklisted, False otherwise
    """
    client = get_redis_client()
    if client is None:
        return False

    try:
        key = f"user_blacklist:{user_id}"
        return client.exists(key) > 0
    except RedisError as e:
        logger.error(f"Failed to check user blacklist: {e}")
        return False


def get_blacklist_stats() -> dict:
    """
    Get statistics about the token blacklist.

    Returns:
        Dictionary with blacklist statistics
    """
    client = get_redis_client()
    if client is None:
        return {"status": "unavailable", "reason": "Redis not connected"}

    try:
        # Count blacklisted tokens
        token_keys = client.keys("blacklist:*")
        user_keys = client.keys("user_blacklist:*")

        return {
            "status": "available",
            "blacklisted_tokens": len(token_keys),
            "blacklisted_users": len(user_keys),
            "redis_connected": True,
        }
    except RedisError as e:
        return {"status": "error", "reason": str(e)}
