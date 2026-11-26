"""
Kết nối Redis dùng chung cho rate limiter và cost guard.
App khởi động được khi Redis chưa sẵn sàng.
"""
from app.config import settings

try:
    import redis as _redis_lib
    r = _redis_lib.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2)
except Exception:
    r = None


def redis_healthy() -> bool:
    try:
        if r is None:
            return False
        r.ping()
        return True
    except Exception:
        return False
