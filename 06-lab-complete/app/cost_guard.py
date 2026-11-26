"""
Cost guard (tiêu chí 8).
Cộng dồn chi phí LLM vào Redis. Vượt DAILY_BUDGET_USD → 402.
"""
import time

from fastapi import HTTPException

from app.config import settings
from app.redis_client import r

PRICE_INPUT_PER_1K = 0.00015
PRICE_OUTPUT_PER_1K = 0.0006

BUDGET_KEY = "cost:daily"


def _today_key() -> str:
    return f"cost:{time.strftime('%Y-%m-%d')}"


def check_budget() -> None:
    """Gọi TRƯỚC khi gọi LLM. Hết budget → 402."""
    if r is None:
        return  # Redis không có → bỏ qua

    key = _today_key()
    current = float(r.get(key) or 0)
    if current >= settings.daily_budget_usd:
        raise HTTPException(
            status_code=402,
            detail={
                "error": "Daily budget exceeded",
                "used_usd": round(current, 6),
                "budget_usd": settings.daily_budget_usd,
                "resets_at": "midnight UTC",
            },
        )


def record_cost(input_tokens: int, output_tokens: int) -> float:
    """Gọi SAU khi gọi LLM. Trả về chi phí của request."""
    cost = (input_tokens / 1000) * PRICE_INPUT_PER_1K + (output_tokens / 1000) * PRICE_OUTPUT_PER_1K
    if r is not None:
        key = _today_key()
        r.incrbyfloat(key, cost)
        r.expire(key, 2 * 24 * 3600)  # 2 days TTL
    return cost
