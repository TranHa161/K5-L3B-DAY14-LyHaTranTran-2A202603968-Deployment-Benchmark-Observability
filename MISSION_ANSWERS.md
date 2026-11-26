# Day 14 Lab - Mission Answers

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns found
Trong `01-localhost-vs-production/develop/app.py` có các anti-pattern sau:

1. **Hardcode secrets trong source code**: `OPENAI_API_KEY = "sk-hardcoded-fake-key-never-do-this"` và `DATABASE_URL = "postgresql://admin:password123@localhost:5432/mydb"` được ghi trực tiếp trong code; nếu push lên GitHub sẽ bị lộ ngay lập tức.
2. **Không có config management linh hoạt**: `DEBUG = True` và `MAX_TOKENS = 500` bị gán cứng trong code thay vì đọc từ environment variables (`.env` / `settings`), không tách được cấu hình giữa môi trường dev và production.
3. **Dùng `print()` thay vì structured logging và in ra secret**: Dùng `print(f"[DEBUG] ...")` khó thu thập/phân tích trên cloud log aggregator, đặc biệt dòng `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")` làm lộ API key ra log.
4. **Không có health check / readiness endpoint**: Thiếu `/health` và `/ready`, nên cloud platform hoặc load balancer không biết container còn sống hay đã sẵn sàng nhận traffic để tự restart hoặc điều hướng.
5. **Hardcode `host="localhost"` và `port=8000`**: Bind vào `localhost` khiến container không nhận được kết nối từ bên ngoài, còn cứng `port=8000` sẽ lỗi trên các nền tảng như Railway/Render vốn inject cổng động qua biến môi trường `PORT`.
6. **Bật `reload=True` và không xử lý graceful shutdown**: `reload=True` tiêu tốn tài nguyên và không an toàn cho production; đồng thời không có `lifespan` hay handler cho `SIGTERM` để hoàn thành các request đang chạy trước khi tắt.

### Exercise 1.2: Kết quả chạy bản develop
Chạy `01-localhost-vs-production/develop/app.py` và gọi endpoint `/ask` với query parameter `question=Hello`:

```powershell
curl.exe -i -X POST "http://localhost:8000/ask?question=Hello"
```

Kết quả trả về:

```http
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 07:10:39 GMT
server: uvicorn
content-length: 103
content-type: application/json

{"answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

*(Lưu ý: Bản `develop` nhận `question` qua query param `?question=...`; nếu gửi JSON body sẽ bị lỗi `422 Unprocessable Content`.)*

### Exercise 1.3: Comparison table (`develop/app.py` vs `production/app.py`)

| Feature | Develop (`develop/app.py`) | Production (`production/app.py`) | Why Important? |
|---------|----------------------------|----------------------------------|----------------|
| **Config & Secrets** | Hardcode `OPENAI_API_KEY`, `DATABASE_URL`, `DEBUG = True`, `MAX_TOKENS = 500` trong code | Đọc từ environment variables thông qua `config.settings` | Tránh lộ secrets trên Git và cho phép đổi cấu hình theo từng môi trường (dev/staging/prod) mà không cần sửa code. |
| **Health check & Readiness** | Không có | Có `/health` (liveness), `/ready` (readiness, trả 503 khi chưa sẵn sàng), và `/metrics` | Giúp platform (Docker/Cloud Run/Railway) biết khi nào cần restart container và load balancer biết khi nào có thể route traffic vào. |
| **Logging** | Dùng `print()` text thuần và in cả `OPENAI_API_KEY` | Structured JSON logging qua `logging`, chỉ log metadata (`event`, `question_length`, `client_ip`), không log secret | Log JSON dễ parse và tìm kiếm trên Datadog/Loki; không ghi secret vào log để đảm bảo bảo mật. |
| **Shutdown** | Tắt đột ngột, không có lifecycle hook | Có `lifespan` (startup/shutdown) và `signal.signal(signal.SIGTERM, handle_sigterm)` | Cho phép đóng kết nối và xử lý nốt các in-flight requests trước khi container dừng, tránh rớt request của người dùng. |
| **Host & Port binding** | Cứng `host="localhost"`, `port=8000` | Dùng `settings.host` (`0.0.0.0`) và `settings.port` (từ env `PORT`) | `0.0.0.0` cần thiết để container nhận traffic từ bên ngoài; `PORT` động là bắt buộc trên các PaaS như Railway/Render. |
| **Debug & Reload** | Cứng `reload=True` | `reload=settings.debug` (chỉ bật khi `DEBUG=true`) | `reload=True` gây tốn CPU/RAM và có thể restart ngoài ý muốn trong production. |
| **CORS** | Không cấu hình | Cấu hình `CORSMiddleware` với `settings.allowed_origins` | Kiểm soát domain nào được phép gọi API từ trình duyệt, giảm rủi ro bảo mật. |

---

## Part 2: Docker

### Exercise 2.1: Dockerfile questions (`02-docker/develop/Dockerfile`)
1. **Base image**: `python:3.11` (bản full Python distribution, dung lượng lớn ~1 GB).
2. **Working directory**: `/app` (`WORKDIR /app`).
3. **Tại sao `COPY requirements.txt` trước `COPY . .` / `COPY app.py`?**: Để tận dụng **Docker layer cache**. `requirements.txt` ít thay đổi hơn source code (`app.py`), nên khi chỉ sửa code mà không đổi dependencies, Docker sẽ dùng lại layer đã `pip install` từ cache thay vì cài lại toàn bộ thư viện.
4. **Sự khác nhau giữa `CMD` và `ENTRYPOINT`**:
   - `CMD` định nghĩa lệnh mặc định (hoặc tham số mặc định) khi container chạy và **dễ bị ghi đè** khi truyền thêm command lúc `docker run` (vd: `docker run <image> bash`).
   - `ENTRYPOINT` định nghĩa executable cố định của container (khó bị ghi đè hơn, các tham số truyền vào `docker run` sẽ được nối thêm vào sau `ENTRYPOINT`).

### Exercise 2.2: Build và run bản develop
Chạy từ thư mục gốc repository:

```powershell
docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
docker run -d --rm --name my-agent-develop -p 8000:8000 my-agent:develop
curl.exe -i -X POST "http://localhost:8000/ask?question=What+is+Docker%3F"
```

Kết quả gọi container:

```http
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 07:38:55 GMT
server: uvicorn
content-length: 103
content-type: application/json

{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}
```

### Exercise 2.3: Multi-stage build & Image size comparison (`02-docker/production/Dockerfile`)
- **Stage 1 (`builder`, từ `python:3.11-slim`)**: Cài đặt build tools (`gcc`, `libpq-dev`) và chạy `pip install --no-cache-dir --user -r requirements.txt` để cài các Python packages vào `/root/.local`. Image của stage này không dùng để deploy.
- **Stage 2 (`runtime`, từ `python:3.11-slim`)**: Tạo non-root user `appuser`, chỉ copy phần packages đã cài từ stage `builder` (`/root/.local` → `/home/appuser/.local`), copy `main.py` và `utils/mock_llm.py`, cấu hình `HEALTHCHECK` và chạy `uvicorn` dưới quyền `appuser`.
- **Tại sao image nhỏ hơn?**: Vì stage `runtime` dùng base `python:3.11-slim` thay vì `python:3.11` full, và **loại bỏ hoàn toàn** `gcc`, `libpq-dev`, `apt` cache và các công cụ biên dịch ở stage `builder`.

Kết quả đo thực tế bằng `docker images my-agent`:

| Image | Tag | Disk Usage | Content Size |
|-------|-----|------------|--------------|
| `my-agent` | `develop` | `1.67 GB` (1,670 MB) | `426 MB` |
| `my-agent` | `advanced` | `240 MB` | `57.4 MB` |

- **Chênh lệch**: `my-agent:advanced` nhỏ hơn **85.6%** theo Disk Usage (`(1670 - 240) / 1670`) và nhỏ hơn **86.5%** theo Content Size (`(426 - 57.4) / 426`).

### Exercise 2.4: Docker Compose stack (`02-docker/production/docker-compose.yml`)
- **Các service được start**:
  1. `nginx` (`nginx:alpine`): Reverse proxy & load balancer, mở cổng `80:80` và `443:443` ra ngoài, rate limit `10r/s` (`burst=20`), thêm security headers.
  2. `agent` (build từ `02-docker/production/Dockerfile` target `runtime`): FastAPI AI agent chạy nội bộ ở cổng `8000` (không expose port trực tiếp ra host), `depends_on` `redis` và `qdrant` ở trạng thái `service_healthy`.
  3. `redis` (`redis:7-alpine`): Cache cho session và rate limiting (`redis://redis:6379/0`), lưu dữ liệu qua volume `redis_data`.
  4. `qdrant` (`qdrant/qdrant:v1.9.0`): Vector database cho RAG (`http://qdrant:6333`), lưu dữ liệu qua volume `qdrant_data`.
- **Cách giao tiếp**: Tất cả 4 service cùng nằm trong bridge network `internal` và gọi nhau qua **Docker DNS service name** (`nginx` → `http://agent:8000`, `agent` → `redis:6379` và `qdrant:6333`). Người dùng chỉ truy cập thông qua `nginx` ở cổng `80`.

```text
Client ──(HTTP :80)──▶ [ nginx ] ──(internal network :8000)──▶ [ agent ]
                                                                ├──▶ [ redis:6379 ]
                                                                └──▶ [ qdrant:6333 ]
```

- **Kết quả test qua Nginx (`docker compose -f 02-docker/production/docker-compose.yml up -d --wait`)**:

```powershell
curl.exe -i http://localhost/health
```
```http
HTTP/1.1 200 OK
Server: nginx
Content-Type: application/json
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block

{"status":"ok","uptime_seconds":180.2,"version":"2.0.0","timestamp":"2026-11-26T07:57:46.795919"}
```

```powershell
curl.exe -i -X POST http://localhost/ask -H "Content-Type: application/json" -d '{\"question\": \"Explain microservices\"}'
```
```http
HTTP/1.1 200 OK
Server: nginx
Content-Type: application/json

{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

---

## Part 3: Cloud Deployment

### Exercise 3.2: Render deployment & So sánh `railway.toml` với `render.yaml`
- **Public URL (agent Part 6)**: https://day14-agent-l6cg.onrender.com, deploy thư mục `06-lab-complete/` bằng Blueprint `06-lab-complete/render.yaml` (web Docker + Render Key Value làm Redis, `REDIS_URL` lấy qua `fromService`, `AGENT_API_KEY` dùng `generateValue: true`). Chi tiết và kết quả 4 lệnh tự kiểm: [DEPLOYMENT.md](DEPLOYMENT.md).
- (Bản thử trước đó của app mẫu `03-cloud-deployment`: https://ai-agent-ojru.onrender.com/)
- **Screenshot**: [screenshots/dashboard.png](screenshots/dashboard.png), [screenshots/running.png](screenshots/running.png), [screenshots/test.png](screenshots/test.png)

**So sánh `railway.toml` và `render.yaml`:**

| Tiêu chí | `railway.toml` (`03-cloud-deployment/railway/railway.toml`) | `render.yaml` (`03-cloud-deployment/render/render.yaml`) | Giải thích khác biệt |
|----------|-------------------------------------------------------------|----------------------------------------------------------|----------------------|
| **Định dạng & Phạm vi** | TOML, chỉ cấu hình cho **1 service** (`[build]`, `[deploy]`). | YAML (Blueprint / IaC), khai báo được **nhiều services** cùng lúc (`services:` gồm `web`, `redis`, disk...). | Render Blueprint quản lý cả hạ tầng (app + Redis + env) trong một file, còn Railway cấu hình mỗi service riêng và thêm DB/Redis qua UI/CLI. |
| **Build config** | `builder = "NIXPACKS"` (tự detect Python hoặc Dockerfile). | Chỉ định rõ `runtime: python` và `buildCommand: pip install -r requirements.txt`. | Railway thiên về zero-config (Nixpacks tự đoán lệnh build); Render yêu cầu khai báo tường minh hơn. |
| **Start & Health check** | `startCommand`, `healthcheckPath = "/health"`, `healthcheckTimeout = 30`, `restartPolicyType = "ON_FAILURE"`, `restartPolicyMaxRetries = 3`. | `startCommand`, `healthCheckPath: /health`, `autoDeploy: true`, `region: singapore`, `plan: free`. | Cả hai đều inject `$PORT` và dùng `/health`, nhưng Railway cho chỉnh retry policy chi tiết trong file còn Render cho chọn `region` và `plan` trực tiếp. |
| **Environment variables & Secrets** | Không khai báo trong `railway.toml`; đặt ngoài file qua CLI (`railway variables set ...`) hoặc Dashboard. | Khai báo trực tiếp danh sách `envVars:` trong `render.yaml` (dùng `sync: false` để nhập secret trên Dashboard, `generateValue: true` để tự sinh random key). | Render quản lý danh sách biến môi trường ngay trong Blueprint để đồng bộ GitOps nhưng vẫn giữ an toàn secret nhờ `sync: false`. |

### Exercise 3.3: GCP Cloud Run (`cloudbuild.yaml` & `service.yaml`)
Pipeline CI/CD trong `03-cloud-deployment/production-cloud-run/cloudbuild.yaml` chạy tự động qua **4 bước tuần tự (`waitFor`)**:
1. **`test` (`python:3.11-slim`)**: Cài `requirements.txt` và `pytest`, chạy `pytest tests/ -v --tb=short` — chỉ tiếp tục build nếu toàn bộ test pass.
2. **`build` (`gcr.io/cloud-builders/docker`)**: Build Docker image, gắn 2 tag (`:$COMMIT_SHA` và `:latest`) và tận dụng `--cache-from=...:latest`.
3. **`push` (`gcr.io/cloud-builders/docker`)**: Push tất cả tag image lên Google Container Registry (`gcr.io/$PROJECT_ID/ai-agent`).
4. **`deploy` (`gcr.io/cloud-builders/gcloud`)**: Deploy image vừa build (`:$COMMIT_SHA`) lên Cloud Run (`asia-southeast1`), cấu hình `min-instances=1` (tránh cold start), `max-instances=10`, `512Mi` RAM, `1` CPU và lấy `OPENAI_API_KEY` từ Secret Manager.

File `service.yaml` (Knative Service spec) mô tả cấu hình chạy production tương ứng dưới dạng IaC: giữ `minScale: 1` / `maxScale: 10`, concurrency `80` req/instance, lấy secrets qua `secretKeyRef`, và cấu hình cả `livenessProbe` (`/health`) lẫn `startupProbe` (`/ready`).

---

## Part 4: API Security

### Exercise 4.1: API Key authentication (`04-api-gateway/develop/app.py`)
1. **API key được check ở đâu?**: Trong dependency `verify_api_key(api_key: str = Security(api_key_header))` đọc header `X-API-Key` (`APIKeyHeader(name="X-API-Key", auto_error=False)`), rồi inject vào endpoint `@app.post("/ask")` qua `_key: str = Depends(verify_api_key)`.
2. **Điều gì xảy ra nếu thiếu hoặc sai key?**:
   - Thiếu header `X-API-Key`: trả về **`401 Unauthorized`** (`"Missing API key. Include header: X-API-Key: <your-key>"`).
   - Sai key (`api_key != API_KEY`): trả về **`403 Forbidden`** (`"Invalid API key."`).
3. **Làm sao rotate key?**: `API_KEY` được đọc từ biến môi trường `os.getenv("AGENT_API_KEY", ...)`, nên chỉ cần cập nhật `AGENT_API_KEY` trên platform/env rồi restart (hoặc hỗ trợ danh sách key cũ + mới trong giai đoạn chuyển tiếp để không làm gián đoạn client đang dùng key cũ).

### Exercise 4.2 & 4.3: JWT Authentication, Rate Limiting & Test Outputs (`04-api-gateway/production/`)
- **JWT Flow (`auth.py` & `app.py`)**:
  1. Client gửi `POST /auth/token` với `{"username": "student", "password": "demo123"}` → `authenticate_user()` kiểm tra và `create_token()` ký JWT bằng `HS256` (thời hạn 60 phút, payload gồm `sub`, `role`, `iat`, `exp`).
  2. Client gửi `POST /ask` kèm header `Authorization: Bearer <TOKEN_DA_CHE>`.
  3. Dependency `verify_token()` decode JWT bằng `SECRET_KEY`; thiếu token → `401`, token hết hạn → `401`, token sai chữ ký → `403`.
- **Rate Limiter (`rate_limiter.py`)**:
  - **Algorithm**: **Sliding Window Counter** (lưu `deque` các timestamp request của từng `user_id` trong cửa sổ `window_seconds = 60`, loại bỏ timestamp cũ hơn 60s trước khi đếm).
  - **Limit**: `10` requests/phút cho `user` (`rate_limiter_user`); `100` requests/phút cho `admin` (`rate_limiter_admin`).
  - **Cách phân quyền / nâng limit cho admin**: Trong `app.py`, kiểm tra `user["role"] == "admin"` để dùng `rate_limiter_admin` (hoặc bỏ qua bước `rate_limiter.check(...)` nếu muốn bypass hoàn toàn cho admin).

**Output `curl.exe -i` thực tế (đã che token):**

1. **Không có token (`401 Unauthorized`)**:
```powershell
curl.exe -i -X POST http://127.0.0.1:8014/ask -H "Content-Type: application/json" -d '{"question":"Hello"}'
```
```http
HTTP/1.1 401 Unauthorized
date: Thu, 26 Nov 2026 08:38:58 GMT
server: uvicorn
www-authenticate: Bearer
content-length: 76
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"detail":"Authentication required. Include: Authorization: Bearer <token>"}
```

2. **Có JWT hợp lệ (`200 OK`)**:
```powershell
curl.exe -i -X POST http://127.0.0.1:8014/ask -H "Authorization: Bearer <TOKEN_DA_CHE>" -H "Content-Type: application/json" -d '{"question":"Explain JWT"}'
```
```http
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 08:38:58 GMT
server: uvicorn
content-length: 192
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"question":"Explain JWT","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","usage":{"requests_remaining":9,"budget_remaining_usd":1.9e-05}}
```

3. **Vượt quá 10 requests/phút (`429 Too Many Requests` ở request thứ 11)**:
```http
HTTP/1.1 429 Too Many Requests
date: Thu, 26 Nov 2026 08:38:59 GMT
server: uvicorn
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
x-ratelimit-reset: 1795682400
retry-after: 59
content-length: 98
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}
```

### Exercise 4.4: Cost guard (`04-api-gateway/production/cost_guard.py`)
- **Cách hoạt động**:
  - Trước khi gọi LLM, gọi `cost_guard.check_budget(user_id)`: kiểm tra ngân sách tổng (`global_daily_budget_usd = $10/ngày`, vượt → trả `503`) và ngân sách từng user (`daily_budget_usd = $1/ngày`, vượt → trả `402 Payment Required`), đồng thời log cảnh báo khi đạt `80%`.
  - Sau khi LLM trả lời, gọi `cost_guard.record_usage(user_id, input_tokens, output_tokens)` để cộng dồn chi phí theo giá token (`$0.00015/1K` input, `$0.0006/1K` output).
  - Trong production (Part 6), state chi phí được lưu trong **Redis** theo key tháng (`budget:{user_id}:{YYYY-MM}`, đặt TTL ~32 ngày) để tự reset đầu tháng và dùng chung giữa nhiều replica.
- **Tại sao cần cả Rate Limit lẫn Cost Guard?**:
  - **Rate Limit** bảo vệ **tốc độ/tài nguyên hệ thống** (chống spam/DDoS theo số request/phút).
  - **Cost Guard** bảo vệ **ngân sách tiền API LLM** (vì một request prompt dài có thể tốn nhiều token và tiền hơn rất nhiều request ngắn; dù gọi chậm dưới rate limit vẫn có thể làm đội chi phí nếu không có trần ngân sách).

---

## Part 5: Scaling & Reliability

### Exercise 5.1: Health checks (`05-scaling-reliability/develop/app.py`)
- **`/health` — Liveness Probe**: Trả về `200 OK` với `status: "ok"`, `uptime_seconds`, `version`, `environment` và `checks` (kiểm tra memory qua `psutil`). Cloud platform gọi định kỳ — nếu trả `non-200` hoặc timeout, platform tự động **restart container**.
- **`/ready` — Readiness Probe**: Trả `200 OK` kèm `ready: true` chỉ khi flag `_is_ready = True` (được set trong `lifespan` startup). Trả `503 Service Unavailable` khi đang khởi động hoặc shutdown. Load balancer dùng endpoint này để **ngừng route traffic** vào instance chưa sẵn sàng, tránh request lỗi.

### Exercise 5.2: Graceful shutdown (`05-scaling-reliability/develop/app.py`)
- Dùng **`lifespan` context manager** của FastAPI: sau khi nhận tín hiệu tắt, `_is_ready = False` (ngừng nhận request mới), rồi vòng lặp chờ `_in_flight_requests == 0` (tối đa 30 giây) trước khi thực sự tắt.
- Đồng thời đăng ký `signal.signal(signal.SIGTERM, handle_sigterm)` để log khi nhận SIGTERM (signal mà Docker/cloud platform gửi khi muốn stop container). `uvicorn` được cấu hình `timeout_graceful_shutdown=30`.
- **Kết quả**: Mọi request đang xử lý được hoàn thành trước khi tắt; người dùng không bị rớt giữa chừng.

### Exercise 5.3: Stateless design (`05-scaling-reliability/production/app.py`)
- **Anti-pattern**: Lưu `conversation_history` trong memory (`dict` Python). Khi scale lên 3 instances, request của cùng 1 user có thể vào **instance khác nhau** mỗi lần → instance không có lịch sử → bug.
- **Cách đúng (Stateless)**: Mọi session/history lưu trong **Redis** (`session:{session_id}` với TTL 1h). Hàm `save_session()` / `load_session()` serialize JSON vào Redis, hàm `append_to_history()` đọc-sửa-ghi atomically. Bất kỳ instance nào cũng đọc được state của user qua Redis → scale thoải mái.

### Exercise 5.4: Load balancing (`05-scaling-reliability/production/docker-compose.yml`)
Stack được khởi động với 3 replicas agent + Redis + Nginx:
```powershell
docker compose -f 05-scaling-reliability/production/docker-compose.yml up -d --wait --scale agent=3
```
Kết quả: **3 container agent healthy** (`production-agent-1`, `production-agent-2`, `production-agent-3`), `production-redis-1`, `production-nginx-1` — tất cả `Healthy`.

Nginx (`nginx.conf`) load balance theo **round-robin** (mặc định) giữa các backend `agent:8000` trên internal network `agent_net`. Mỗi request từ client vào cổng `8080` sẽ được Nginx phân phối đến lần lượt các instance.

```text
Client ──(HTTP :8080)──▶ [ Nginx (round-robin) ]
                                 ├──▶ production-agent-1:8000
                                 ├──▶ production-agent-2:8000
                                 └──▶ production-agent-3:8000
                                           │ (shared state)
                                      [ Redis :6379 ]
```

Khi 1 instance die (health check fail), Nginx **tự loại instance đó** khỏi pool và traffic chuyển sang 2 instance còn lại — không rớt request.

Kiểm tra `GET /health` qua Nginx:
```json
{"status":"ok","uptime_seconds":112.3,"version":"2.0.0","timestamp":"2026-11-26T08:45:12.183597"}
```

### Exercise 5.5: Test stateless
- **Kết quả test**: `test_stateless.py` gọi `/chat` endpoint (gửi `session_id` và `question`) và xác minh `served_by` field trong response — mỗi request có thể được phục vụ bởi instance khác nhau nhưng `conversation history` vẫn liên tục nhờ Redis.
- **Tại sao stateless quan trọng?**: Cho phép scale ngang (thêm replicas) mà không cần sticky session, không lo state mất khi container restart, và hỗ trợ rolling update (tắt từng instance cũ, bật instance mới) mà không gián đoạn session người dùng.

---

## Part 6: Final Project (`06-lab-complete/`)

Chạy `python check_production_ready.py` bản đầy đủ, có Docker. Windows không gửi được SIGTERM nên không test được phần graceful shutdown chạy local, vì vậy script được chạy trong một container Linux (`python:3.11-slim` có Docker CLI, dùng Docker của máy qua `/var/run/docker.sock` và `--network host`) trên chính thư mục `06-lab-complete/` của repo. Kết quả:

```
  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ✅ Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 12/12 tiêu chí đạt · 43/43 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
================================================================
```

---

## Part 7: Benchmark & Observability (Bước 1, develop)

Số liệu chi tiết và nhận xét nằm trong [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md), mục 1–3. File bằng chứng nằm trong `06-lab-complete/benchmark-observability/develop/reports/`.

### Exercise 7.1: Đọc metrics
- **Counter:** `http_requests_total{method="POST",route="/ask",status="200"} 1.0`. Giá trị chỉ tăng; dùng `rate()` để tính RPS.
- **Gauge:** `agent_in_flight_requests 0.0`. Giá trị lên xuống được (số request đang xử lý).
- **Histogram:** `llm_request_duration_seconds_bucket{le="0.2",model="mock-llm-small"} 1.0`, kèm theo `_sum` và `_count`. Prometheus dùng các bucket này để tính p95/p99 bằng `histogram_quantile`.
- **Nếu dùng `request.url.path` làm label:** mỗi URL lạ (`/wp-admin`, `/.env`, `/a1b2c3`...) tạo thêm một time series mới cho counter, và cho cả histogram, nhân với 12 bucket. Bot quét hàng nghìn URL sẽ làm cardinality bùng nổ: Prometheus tốn RAM và chậm dần, query trên dashboard bị chậm, và có thể làm sập hệ thống giám sát. Đây là một kiểu tấn công DoS vào monitoring. Dùng route template (`/ask`) hoặc `unmatched` thì số series luôn cố định.
- **Nhiệm vụ:** đã thêm Histogram `agent_question_length_chars` (buckets 20/50/100/200/500/1000/2000) vào `develop/app.py`, gọi `observe(len(body.question))` trong `/ask`. Kiểm tra bằng `/metrics`: `agent_question_length_chars_count 1.0`, `_sum 40.0` cho câu hỏi 40 ký tự. Không dùng label `length=...`, vì độ dài có vô số giá trị nên cũng sẽ làm cardinality bùng nổ.

### Exercise 7.2: Load test & SLO
- **Kết quả concurrency 1/10/50/100 và `MOCK_SLOW_RATE` 0/0.03/0.1:** xem bảng 2.1 và 2.2 trong `BENCHMARK_REPORT.md`.
- **Vì sao avg chỉ tăng nhẹ mà p99 tăng vọt?** Average tính trên toàn bộ request, nên 3% request chậm thêm 1500 ms chỉ đẩy trung bình lên khoảng 45 ms. Trong khi đó, p99 chính là phần đuôi chứa những request chậm này. Số đo thực tế: avg 226.7 → 281.1 ms, còn p99 554.1 → 1705.4 ms.
- **SLO nên đặt theo chỉ số nào?** Theo percentile (p95/p99), vì đó là trải nghiệm của nhóm người dùng tệ nhất. Average che giấu tail latency.

### Exercise 7.3: Eval & quality gate
- **Kết quả:** v1 đạt 4.3%. v2 đạt 91.3%, sai `security-02` và `scaling-03`. Sau khi thêm 2 tài liệu (HPA, JWT) vào `KNOWLEDGE_BASE` trong `develop/utils/mock_llm.py`, v2 đạt **100% (23/23), 0 regression**. Lệnh eval cuối in `Quality gate ... ✅ PASS`.
- **Job CI:** [.github/workflows/eval.yml](.github/workflows/eval.yml). Job bật agent v2 (`MOCK_ERROR_RATE=0`), chờ `/health`, rồi chạy `run_eval.py --min-accuracy 0.85`. Nếu accuracy dưới 85% hoặc có regression, script trả exit code 1, job fail, và PR bị chặn merge khi bật branch protection *Require status checks to pass*.

---

## AI Log
- **Part 1**: Hỏi AI hỗ trợ kiểm tra `curl` tới `localhost:8000/ask` và tổng hợp câu trả lời Part 1 từ `01-localhost-vs-production/develop/app.py` và `01-localhost-vs-production/production/app.py`; đã đối chiếu trực tiếp với code nguồn và kết quả `curl.exe` thực tế trên máy.
- **Part 2**: Nhờ AI build `my-agent:develop`, `my-agent:advanced`, chạy Docker Compose stack qua Nginx, đo dung lượng bằng `docker images my-agent` và ghi lại kết quả vào `MISSION_ANSWERS.md`.
- **Part 3**: Nhờ AI sửa `03-cloud-deployment/render/render.yaml` (`rootDir`, `ipAllowList: []`) để deploy Render Blueprint, và tổng hợp phần so sánh `railway.toml` vs `render.yaml` cùng mô tả pipeline Cloud Run (`cloudbuild.yaml`, `service.yaml`).
- **Part 4**: Nhờ AI cài `pyjwt`, chạy `04-api-gateway/production/app.py`, kiểm tra thực tế các response `401`, `200`, `429` và tổng hợp phần trả lời Exercise 4.1–4.4 vào `MISSION_ANSWERS.md`.
- **Part 5**: Nhờ AI khởi động Docker Compose stack `05-scaling-reliability/production/` với 3 replicas, test `/health` qua Nginx, đọc code `develop/app.py` và `production/app.py` để tổng hợp trả lời Exercise 5.1–5.5 vào `MISSION_ANSWERS.md`.
- **Part 7 (Bước 1)**: Nhờ AI chạy agent v1/v2, load test 4 mức concurrency và 3 mức `MOCK_SLOW_RATE`, eval v1/v2, thêm metric `agent_question_length_chars`, bổ sung `KNOWLEDGE_BASE` (HPA, JWT), viết job CI `.github/workflows/eval.yml` và điền mục 1–3 của `BENCHMARK_REPORT.md`. Mọi con số lấy từ file JSON trong `develop/reports/`.
- **Part 7 (Bước 2)**: Nhờ AI bật stack `k5-day14-observability`, sửa lỗi `PYTHONUSERBASE` trong `production/Dockerfile`, chạy Locust headless 1 và 3 instance, làm thí nghiệm A–E, đo thời gian tới firing qua Prometheus API, lấy trace chậm và trace lỗi qua Jaeger API kèm log JSON cùng `trace_id`, rồi điền mục 4–6 của `BENCHMARK_REPORT.md`. Ảnh Grafana, Jaeger và Prometheus do mình tự chụp.
- **Part 6 (chấm)**: Nhờ AI chạy `check_production_ready.py` bản đầy đủ. Trên Windows, script báo ⚠️ graceful shutdown vì không gửi được SIGTERM, nên đã chạy lại trong container Linux để có kết quả `PASS 12/12`.
