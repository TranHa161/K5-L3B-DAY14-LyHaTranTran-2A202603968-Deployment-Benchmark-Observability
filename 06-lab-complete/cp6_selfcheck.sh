#!/usr/bin/env bash
# CP6 self-check: chỉ in mã HTTP, không in key.
# Dùng: BASE=https://xxx.onrender.com AGENT_API_KEY=... bash cp6_selfcheck.sh
set -u
: "${BASE:?Đặt BASE=URL public}"
: "${AGENT_API_KEY:?Đặt AGENT_API_KEY}"
BASE="${BASE%/}"
echo "GET  /health           -> $(curl -sS -o /dev/null -w '%{http_code}' "$BASE/health")   (mong đợi 200)"
echo "GET  /ready            -> $(curl -sS -o /dev/null -w '%{http_code}' "$BASE/ready")   (mong đợi 200)"
echo "POST /ask (no key)     -> $(curl -sS -o /dev/null -w '%{http_code}' -X POST "$BASE/ask" -H 'Content-Type: application/json' -d '{"question":"Hello"}')   (mong đợi 401)"
echo "POST /ask (with key)   -> $(curl -sS -o /dev/null -w '%{http_code}' -X POST "$BASE/ask" -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" -d '{"question":"Hello"}')   (mong đợi 200)"
