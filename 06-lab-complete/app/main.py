"""
Production AI Agent — Part 6 Final Project
"""
import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.auth import verify_api_key
from app.config import settings
from app.cost_guard import check_budget, record_cost
from app.rate_limiter import check_rate_limit
from app.redis_client import redis_healthy
from utils.mock_llm import ask as llm_ask


# ── Tiêu chí 10: Structured JSON logging ──────────────────────
class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        log = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "lvl": record.levelname,
            "event": record.getMessage(),
        }
        if record.exc_info:
            log["exc"] = self.formatException(record.exc_info)
        return json.dumps(log, ensure_ascii=False)


_handler = logging.StreamHandler()
_handler.setFormatter(_JsonFormatter())
logging.root.handlers = [_handler]
logging.root.setLevel(logging.INFO)
logger = logging.getLogger(__name__)

START_TIME = time.time()
_is_ready = False


# ── Tiêu chí 11: Graceful shutdown via lifespan ───────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    global _is_ready
    logger.info("Agent starting up")
    _is_ready = True
    logger.info("Agent ready")
    yield
    _is_ready = False
    logger.info("Agent shutting down gracefully")
    # Give in-flight requests time to finish
    await _sleep_async(1)
    logger.info("Shutdown complete")


async def _sleep_async(seconds: float):
    import asyncio
    await asyncio.sleep(seconds)


app = FastAPI(title="Production AI Agent", lifespan=lifespan)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    user_id: str = Field(default="anonymous")


# ── Tiêu chí 4: GET /health — liveness ───────────────────────
@app.get("/health")
def health():
    return {
        "status": "ok",
        "uptime_seconds": round(time.time() - START_TIME, 1),
        "environment": settings.environment,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# ── Tiêu chí 5: GET /ready — readiness ───────────────────────
@app.get("/ready")
def ready():
    if not redis_healthy():
        raise HTTPException(status_code=503, detail="Redis not reachable")
    return {"ready": True}


# ── Tiêu chí 6–8: POST /ask (auth + rate limit + cost guard) ──
@app.post("/ask")
def ask(body: AskRequest, api_key: str = Depends(verify_api_key)):
    # Tiêu chí 7: rate limiting per API key
    check_rate_limit(api_key)

    # Tiêu chí 8: cost guard before LLM call
    check_budget()

    # Log request (tiêu chí 10)
    logger.info(json.dumps({
        "ts": datetime.now(timezone.utc).isoformat(),
        "lvl": "INFO",
        "event": "request",
        "path": "/ask",
        "q_len": len(body.question),
    }))

    answer = llm_ask(body.question)

    # Estimate tokens (mock: 1 token ≈ 4 chars)
    input_tokens = max(1, len(body.question) // 4)
    output_tokens = max(1, len(answer) // 4)
    cost = record_cost(input_tokens, output_tokens)

    logger.info(json.dumps({
        "ts": datetime.now(timezone.utc).isoformat(),
        "lvl": "INFO",
        "event": "response",
        "path": "/ask",
        "status": 200,
        "cost_usd": round(cost, 8),
    }))

    return {"question": body.question, "answer": answer}
