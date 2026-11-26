"""
API Key authentication (tiêu chí 6).
Header X-API-Key phải trùng AGENT_API_KEY; thiếu/sai → 401.
"""
from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

from app.config import settings

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_api_key(api_key: str = Security(_api_key_header)) -> str:
    """Dependency cho FastAPI — dùng trong /ask: Depends(verify_api_key)."""
    if not api_key or api_key != settings.agent_api_key:
        raise HTTPException(status_code=401, detail="Missing or invalid API key. Include header: X-API-Key: <key>")
    return api_key
