from core.cache import redis_client

REQUESTS_PER_MINUTE = 20


def check_rate_limit(user_id: str) -> bool:
    if redis_client is None:
        return True

    key = f"rate:{user_id}"

    current = redis_client.get(key)

    if current is None:
        redis_client.set(key, 1, ex=60)
        return True

    if not isinstance(current, (str, bytes, bytearray, int)):
        return True

    current_count = int(current)

    if current_count >= REQUESTS_PER_MINUTE:
        return False

    redis_client.incr(key)
    return True