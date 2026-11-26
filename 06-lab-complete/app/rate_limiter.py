"""
Rate limiting (tiêu chí 7).
Sliding window via Redis sorted set. State tồn tại qua restart.
"""
import time

from fastapi import HTTPException

from app.config import settings
from app.redis_client import r


def check_rate_limit(key: str) -> None:
    """Sliding window counter dùng Redis sorted set. 429 khi vượt giới hạn."""
    if r is None:
        return  # Redis không có → bỏ qua rate limit

    now = time.time()
    window_start = now - 60
    redis_key = f"rate:{key}"

    pipe = r.pipeline()
    pipe.zremrangebyscore(redis_key, "-inf", window_start)
    pipe.zcard(redis_key)
    pipe.zadd(redis_key, {str(now): now})
    pipe.expire(redis_key, 120)
    results = pipe.execute()

    count = results[1]  # count BEFORE adding current request
    limit = settings.rate_limit_per_minute

    if count >= limit:
        # Remove the zadd we just did since we're rejecting
        r.zrem(redis_key, str(now))
        raise HTTPException(
            status_code=429,
            detail={"error": "Rate limit exceeded", "limit": limit, "window_seconds": 60},
            headers={"Retry-After": "60"},
        )
