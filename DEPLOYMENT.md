# Deployment Information

## Public URL
https://day14-agent-l6cg.onrender.com

## Platform
Render (Blueprint `06-lab-complete/render.yaml`): web service `day14-agent` (Docker, build từ `06-lab-complete/Dockerfile`) và Render Key Value (Redis) `day14-agent-redis`, region Singapore, plan free.

## Test Commands

Đặt biến trước khi chạy (key lấy ở Render Dashboard → `day14-agent` → Environment, không ghi vào file):

```bash
export BASE=https://day14-agent-l6cg.onrender.com
export AGENT_API_KEY=<key-tren-render>
```

### Health Check
```bash
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"     # 200
```

### Readiness (Redis đã kết nối)
```bash
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"      # 200
```

### API Test (không có key → 401)
```bash
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' -d '{"question":"Hello"}'   # 401
```

### API Test (có key → 200)
```bash
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" \
  -d '{"question":"Hello"}'   # 200
```

### Kết quả thực tế
```
GET  /health           -> 200   {"status":"ok","environment":"production",...}
GET  /ready            -> 200   {"ready":true}
POST /ask (no key)     -> 401
POST /ask (with key)   -> 200
```

## Environment Variables Set
Tất cả đặt trên Render (khai báo trong `render.yaml`), không ghi giá trị secret trong code:

| Biến | Nguồn |
| --- | --- |
| `PORT` | Render tự cấp; Dockerfile chạy `uvicorn ... --port ${PORT:-8000}` |
| `REDIS_URL` | `fromService` → connection string của Key Value `day14-agent-redis` |
| `AGENT_API_KEY` | `generateValue: true`, Render tự sinh giá trị ngẫu nhiên |
| `ENVIRONMENT` | `production` |
| `RATE_LIMIT_PER_MINUTE` | `10` |
| `DAILY_BUDGET_USD` | `1.0` |

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)
