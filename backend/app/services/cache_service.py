"""
Cache Service for AI Analysis Results.

Provides Redis-based caching for AI analysis results to enable
request deduplication and reduce redundant AI service calls.
"""

import hashlib
import json
import logging
import os
from typing import Any, Dict, Optional

import redis.asyncio as redis

logger = logging.getLogger(__name__)

# Cache configuration
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
CACHE_TTL_SECONDS = int(os.getenv("AI_CACHE_TTL", "86400"))  # 24 hours default
CACHE_KEY_PREFIX = "ai_analysis:"


class CacheService:
    """
    Redis-based caching for AI analysis results.
    
    Features:
    - Content-based deduplication using MD5 hash
    - Configurable TTL (time-to-live)
    - Automatic JSON serialization/deserialization
    - Graceful degradation when Redis is unavailable
    """
    
    _instance: Optional["CacheService"] = None
    _redis: Optional[redis.Redis] = None
    _enabled: bool = True
    
    def __init__(self):
        self._redis = None
        self._enabled = os.getenv("ENABLE_AI_CACHE", "true").lower() == "true"
    
    @classmethod
    async def get_instance(cls) -> "CacheService":
        """Get or create singleton instance."""
        if cls._instance is None:
            cls._instance = CacheService()
            if cls._instance._enabled:
                await cls._instance._connect()
        return cls._instance
    
    async def _connect(self) -> None:
        """Connect to Redis."""
        try:
            self._redis = redis.from_url(
                REDIS_URL,
                encoding="utf-8",
                decode_responses=True
            )
            # Test connection
            await self._redis.ping()
            logger.info(f"Connected to Redis cache at {REDIS_URL}")
        except Exception as e:
            logger.warning(f"Redis connection failed: {e}. Caching disabled.")
            self._redis = None
            self._enabled = False
    
    @staticmethod
    def _generate_cache_key(text: str, task: str, context: Optional[Dict] = None) -> str:
        """
        Generate a unique cache key based on input content.
        
        Uses MD5 hash of the normalized input to create a consistent key.
        """
        # Normalize inputs
        normalized = {
            "text": text.strip().lower(),
            "task": task.lower(),
            "context": json.dumps(context, sort_keys=True) if context else ""
        }
        
        # Create hash
        content = json.dumps(normalized, sort_keys=True)
        content_hash = hashlib.md5(content.encode()).hexdigest()
        
        return f"{CACHE_KEY_PREFIX}{content_hash}"
    
    async def get(
        self,
        text: str,
        task: str,
        context: Optional[Dict] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Get cached analysis result.
        
        Returns None if not cached or on any error.
        """
        if not self._enabled or not self._redis:
            return None
        
        try:
            key = self._generate_cache_key(text, task, context)
            cached = await self._redis.get(key)
            
            if cached:
                logger.debug(f"Cache hit for key {key[:16]}...")
                return json.loads(cached)
            
            logger.debug(f"Cache miss for key {key[:16]}...")
            return None
            
        except Exception as e:
            logger.warning(f"Cache get failed: {e}")
            return None
    
    async def set(
        self,
        text: str,
        task: str,
        result: Dict[str, Any],
        context: Optional[Dict] = None,
        ttl: Optional[int] = None
    ) -> bool:
        """
        Cache an analysis result.
        
        Returns True on success, False on failure.
        """
        if not self._enabled or not self._redis:
            return False
        
        try:
            key = self._generate_cache_key(text, task, context)
            value = json.dumps(result)
            
            await self._redis.setex(
                key,
                ttl or CACHE_TTL_SECONDS,
                value
            )
            
            logger.debug(f"Cached result for key {key[:16]}...")
            return True
            
        except Exception as e:
            logger.warning(f"Cache set failed: {e}")
            return False
    
    async def invalidate(
        self,
        text: str,
        task: str,
        context: Optional[Dict] = None
    ) -> bool:
        """
        Invalidate a cached result.
        
        Returns True if key was deleted, False otherwise.
        """
        if not self._enabled or not self._redis:
            return False
        
        try:
            key = self._generate_cache_key(text, task, context)
            deleted = await self._redis.delete(key)
            return deleted > 0
            
        except Exception as e:
            logger.warning(f"Cache invalidate failed: {e}")
            return False
    
    async def clear_all(self) -> int:
        """
        Clear all AI analysis cache entries.
        
        Returns number of keys deleted.
        """
        if not self._enabled or not self._redis:
            return 0
        
        try:
            pattern = f"{CACHE_KEY_PREFIX}*"
            cursor = 0
            deleted = 0
            
            while True:
                cursor, keys = await self._redis.scan(cursor, match=pattern, count=100)
                if keys:
                    deleted += await self._redis.delete(*keys)
                if cursor == 0:
                    break
            
            logger.info(f"Cleared {deleted} cache entries")
            return deleted
            
        except Exception as e:
            logger.warning(f"Cache clear failed: {e}")
            return 0
    
    async def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics."""
        if not self._enabled or not self._redis:
            return {"enabled": False, "status": "disconnected"}
        
        try:
            info = await self._redis.info("memory")
            pattern = f"{CACHE_KEY_PREFIX}*"
            
            # Count keys (sample-based for large datasets)
            cursor = 0
            count = 0
            while True:
                cursor, keys = await self._redis.scan(cursor, match=pattern, count=100)
                count += len(keys)
                if cursor == 0:
                    break
            
            return {
                "enabled": True,
                "status": "connected",
                "cached_entries": count,
                "memory_used": info.get("used_memory_human", "unknown"),
                "ttl_seconds": CACHE_TTL_SECONDS
            }
            
        except Exception as e:
            logger.warning(f"Failed to get cache stats: {e}")
            return {"enabled": True, "status": "error", "error": str(e)}
    
    async def close(self) -> None:
        """Close Redis connection."""
        if self._redis:
            await self._redis.close()
            self._redis = None
            logger.info("Redis connection closed")


# Convenience function for use without instance management
async def get_cached_analysis(
    text: str,
    task: str,
    context: Optional[Dict] = None
) -> Optional[Dict[str, Any]]:
    """Get cached analysis result."""
    cache = await CacheService.get_instance()
    return await cache.get(text, task, context)


async def cache_analysis(
    text: str,
    task: str,
    result: Dict[str, Any],
    context: Optional[Dict] = None
) -> bool:
    """Cache an analysis result."""
    cache = await CacheService.get_instance()
    return await cache.set(text, task, result, context)
