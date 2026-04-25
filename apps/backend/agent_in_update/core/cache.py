import json
import os
from typing import Any

import redis
from dotenv import load_dotenv

from core.logging import get_logger

load_dotenv()

logger = get_logger(__name__)

REDIS_URL = os.getenv("REDIS_URL", "")
CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "1800"))

redis_client = None

if REDIS_URL:
    try:
        redis_client = redis.Redis.from_url(
            REDIS_URL,
            decode_responses=True,
            socket_timeout=2,
            socket_connect_timeout=2,
        )
        redis_client.ping()
        logger.info("Redis cache connected")
    except Exception as e:
        logger.warning(f"Redis cache disabled: {e}")
        redis_client = None
else:
    logger.warning("REDIS_URL not set. Redis cache disabled.")


def cache_get(key: str) -> Any | None:
    if redis_client is None:
        return None

    try:
        raw = redis_client.get(key)

        if not raw:
            return None

        if not isinstance(raw, (str, bytes, bytearray)):
            return None

        logger.info(f"[CACHE HIT] {key}")
        return json.loads(raw)
    except Exception as e:
        logger.warning(f"Cache get failed for {key}: {e}")
        return None


def cache_set(key: str, value: Any, ttl: int = CACHE_TTL_SECONDS) -> None:
    if redis_client is None:
        return

    try:
        redis_client.setex(key, ttl, json.dumps(value, default=str))
        logger.info(f"[CACHE SET] {key} ttl={ttl}s")
    except Exception as e:
        logger.warning(f"Cache set failed for {key}: {e}")