# Benchmark & Observability Report — Day 14

> Mọi con số lấy từ report JSON / CSV / screenshot thật. Mục 1–3: CP7 (develop, chạy local). Mục 4–6: CP8 (stack production).

**Họ tên:** Lý Hà Trân Trân (2A202603968)
**Ngày chạy:** 26/11/2026
**Môi trường:** Laptop Windows 11, AMD Ryzen AI 7 350 (16 luồng), 16 GB RAM, Python 3.15.2. Phần develop chạy local, không qua Docker; mỗi agent là 1 process uvicorn.

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | < 500 ms | LLM mock mất khoảng 120–180 ms, cộng retrieval 20 ms. 500 ms chừa đủ chỗ cho jitter và hàng đợi khi tải vừa, mà người dùng vẫn thấy phản hồi nhanh. Đây cũng là ngưỡng mặc định của `load_test.py`. Đặt theo p95 thay vì trung bình để không bỏ sót tail latency. |
| Error rate `/ask` | < 2 % | Mock tự sinh lỗi upstream khoảng 1% (`MOCK_ERROR_RATE=0.01`), nên 2% vẫn còn error budget cho lỗi thật mà không báo động giả. |
| Accuracy trên golden dataset | ≥ 85 % | Khớp với job CI (`--min-accuracy 0.85`). Ngưỡng này đủ cao để chặn regression lớn nhưng không bắt buộc 100%, vì golden dataset có thể chứa câu khó hoặc mơ hồ. Bản phát hành cuối vẫn đạt 100%. |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2)

Mỗi mức chạy 300 request. Số liệu lấy từ `reports/load_v2_c{1,10,50,100}.json`.

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|
| 1 | 3.66 | 204.3 | 248.7 | 1719.8 | 2.67% (8×503) | ❌ FAIL (error rate) |
| 10 | 36.19 | 206.0 | 475.0 | 1703.8 | 0.33% | ✅ PASS |
| 50 | 99.43 | 228.3 | 564.6 | 1715.3 | 0.33% | ❌ FAIL (p95) |
| 100 | 37.85 | 1230.4 | 5407.0 | 5783.5 | 0.33% | ❌ FAIL (p95) |

**Nhận xét:**
- **Từ 1 lên 10, RPS tăng gần tuyến tính** (3.66 → 36.19, gần đúng 10 lần) và p50 gần như không đổi (khoảng 205 ms). Lý do là handler `/ask` dùng `asyncio.sleep` để mô phỏng LLM, nên event loop chờ song song nhiều request mà không tốn CPU. Throughput lúc này chỉ bị giới hạn bởi số request đang chạy cùng lúc.
- **Từ 10 lên 50, RPS chỉ tăng khoảng 2.7 lần** (lên 99.43) và p95 vượt SLO (564.6 ms). Khi đó một process Python bắt đầu bị nghẽn CPU: phải parse JSON, cập nhật Prometheus metrics và ghi log JSON cho mỗi request, cộng thêm load tester cũng chạy trên cùng máy.
- **Ở mức 100, hệ thống quá tải:** RPS tụt còn 37.85, p50 tăng lên 1.2 s, p95 lên 5.4 s. Request phải xếp hàng trong event loop và backlog kết nối, nên latency tăng theo độ dài hàng đợi. Đây là điểm bão hoà của 1 instance.
- **Error rate ở mức 1 cao hơn các mức khác (2.67%)** chỉ do ngẫu nhiên: 8 lỗi 503 do mock sinh ra, trên mẫu nhỏ. Lỗi không phụ thuộc vào tải.
- **Kết luận:** 1 instance chỉ đáp ứng SLO tới khoảng 10–20 request đồng thời. Muốn chịu tải cao hơn thì phải scale ngang (nhiều worker hoặc instance sau load balancer, xem mục 5) chứ không chỉ tăng concurrency.

### 2.2 Tail latency

Mỗi lần bật lại v2 với giá trị `MOCK_SLOW_RATE` khác nhau, chạy 300 request ở concurrency 20. Số liệu lấy từ `reports/load_v2_slow_*.json`.

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 226.7 | 530.3 | 554.1 |
| 0.03 (mặc định) | 281.1 | 516.8 | 1705.4 |
| 0.1 | 358.0 | 1702.0 | 1729.3 |

**Nhận xét:**
- **Trung bình (avg) chỉ tăng khoảng 58%** (226.7 → 358.0 ms), trong khi **p99 tăng hơn 3 lần** (554 → 1705 ms) ngay khi chỉ 3% request bị chậm. Khi tỉ lệ chậm lên 10%, **p95 cũng nhảy lên khoảng 1.7 s**. Nói cách khác, một percentile sẽ "bắt" được request chậm ngay khi tỉ lệ request chậm vượt quá phần đuôi mà percentile đó đại diện: p99 nhạy với tỉ lệ ≥ 1%, p95 nhạy với tỉ lệ ≥ 5%.
- **Average che giấu tail latency.** 3% request chậm thêm 1.5 s chỉ làm trung bình tăng khoảng 45 ms (0.03 × 1500), nhìn gần như bình thường. Nhưng trong thực tế, cứ 33 người dùng thì có 1 người phải chờ gần 2 s. SLO đặt theo trung bình sẽ không phát hiện được những người dùng bị ảnh hưởng này, nên nên đặt SLO theo p95/p99.
- **Ngay cả khi `MOCK_SLOW_RATE=0`, p95 vẫn khoảng 530 ms.** Ở concurrency 20, phần đuôi đến từ việc request phải xếp hàng chờ event loop, không phải do LLM chậm.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

Số liệu lấy từ `reports/eval_v1.json`, `reports/eval_v2.json` và `reports/eval_v2_fixed.json`. Golden dataset có 23 câu.

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | 4.3% (1/23) | 91.3% (21/23) | 100% (23/23) |
| Avg tokens / câu | 57.0 | 108.8 | 113.7 |
| Tổng cost (USD) | 0.000403 | 0.000758 | 0.000790 |
| Cost / câu đúng (USD) | 0.00040335 | 0.00003607 | 0.00003436 |
| Quality gate | FAIL (ngưỡng 80%) | PASS (ngưỡng 80%, 0 regression so với v1) | PASS (ngưỡng 100%, 0 regression so với v2) |

**Những câu v2 trả lời sai ban đầu và cách bạn sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
|---|---|---|
| `security-02` ("JWT khác gì API key trong xác thực?") | `token`, `hết hạn`, `chữ ký` | Thêm tài liệu với từ khoá `["jwt"]` vào `KNOWLEDGE_BASE`: so sánh API key (chuỗi cố định, không tự hết hạn) với JWT (token có chữ ký số, chứa thời điểm hết hạn, server xác minh chữ ký mà không cần tra DB). |
| `scaling-03` ("Kubernetes HPA scale dựa trên những chỉ số nào?") | `cpu`, `memory`, `custom metrics` | Thêm tài liệu với từ khoá `["hpa", "kubernetes", "autoscal"]`: HPA scale số pod theo CPU, memory hoặc custom metrics (RPS, độ dài hàng đợi). Trước khi thêm, mình đã kiểm tra các từ khoá này không xuất hiện trong câu nào khác của dataset, nên retrieval của câu khác không bị ảnh hưởng. Eval cuối báo 0 regression. |

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**
- **Chất lượng:** v2 có retrieval (RAG) nên accuracy tăng từ 4.3% lên 91.3%, sau khi sửa KB thì lên 100%. v1 không có kiến thức về domain, gần như chỉ trả lời chung chung.
- **Chi phí:** v2 đưa tài liệu vào prompt nên số token mỗi câu tăng gần gấp đôi (57 → 109) và tổng cost tăng khoảng 88%. Tuy vậy **cost / câu đúng giảm khoảng 11 lần** (0.000403 → 0.000036 USD), vì v1 tốn tiền cho những câu trả lời sai và vô dụng. Đây là lý do nên so hai phiên bản bằng "cost / câu đúng" chứ không phải "cost / câu".
- **Latency:** v2 thêm bước retrieval khoảng 20 ms, và prompt dài hơn làm LLM chậm thêm khoảng 0.2 ms/token. p50 chỉ tăng nhẹ (186 → 209 ms). p95 của lần eval v2 đầu tiên (1576.7 ms) cao do trúng request chậm ngẫu nhiên của mock (`MOCK_SLOW_RATE`), không phải do retrieval; lần chạy sau đó chỉ còn 264.7 ms. Mẫu 23 câu quá nhỏ để rút ra kết luận về p95.
- **Quality gate trong CI:** file [`.github/workflows/eval.yml`](.github/workflows/eval.yml) chạy agent v2 với `MOCK_ERROR_RATE=0`, rồi chạy `run_eval.py --min-accuracy 0.85`. Nếu accuracy dưới ngưỡng hoặc có regression, `run_eval.py` trả exit code 1, job fail, và PR không merge được khi bật *Require status checks to pass* cho branch `main`.

---

## 4. Observability stack (production)

Stack chạy bằng `docker compose -p k5-day14-observability` trong `06-lab-complete/benchmark-observability/production/`. Mỗi agent giới hạn 0.5 CPU và 256 MB RAM. Tải nền: Locust headless 30 user, tạo khoảng 18 req/s.

**Lỗi trong image production và cách sửa:** container agent khởi động lỗi `ModuleNotFoundError: No module named 'uvicorn'`. Nguyên nhân là user `agent` được tạo với home là `/app` (`useradd -d /app`), nên Python tìm user site trong `/app/.local`, trong khi các package lại được copy vào `/home/agent/.local`. Mình thêm `ENV PYTHONUSERBASE=/home/agent/.local` vào `production/Dockerfile` để sửa. Ngoài ra, phần `KNOWLEDGE_BASE` đã sửa ở CP7 cũng được chép sang `production/utils/mock_llm.py`.

**Unit test alert rules:** `promtool test rules /p/alert_rules_test.yml` cho kết quả `SUCCESS`.

### 4.1 Screenshot

- [x] Dashboard Grafana khi đang có tải (thấy rõ Golden Signals): [screenshots/grafana-dashboard.png](screenshots/grafana-dashboard.png)
- [x] Một trace chậm trong Jaeger (thấy span nào chiếm thời gian): [screenshots/jaeger-slow-trace.png](screenshots/jaeger-slow-trace.png)
- [x] Một trace lỗi trong Jaeger (có event `exception`): [screenshots/jaeger-error-trace.png](screenshots/jaeger-error-trace.png)
- [x] Trang Alerts của Prometheus với ít nhất 1 alert đang **firing**: [screenshots/prometheus-alert-firing.png](screenshots/prometheus-alert-firing.png). Ảnh chụp lúc 2 alert cùng firing: `AgentHighErrorRate` và `AgentHighLatencyP95` (thí nghiệm A+B). Lúc chụp, `LLMCostBurnRateHigh` đã về INACTIVE.

**Số đo ở trạng thái bình thường** (Exercise 7.4, 2 instance, 30 user, query PromQL trên cửa sổ 1 phút):
- **p95 so với avg:** p95 khoảng **296 ms**, avg khoảng **241 ms**. Hai số gần nhau nghĩa là phần lớn request có latency đồng đều. Khoảng cách giữa chúng cho biết tail dài tới đâu: p99 vẫn lên khoảng 1.7 s do 3% request chậm (`MOCK_SLOW_RATE=0.03`), điều mà avg không thể hiện được.
- **Requests/s theo instance:** 9.05 và 9.42 req/s. Nginx dùng round-robin nên chia gần đều traffic cho 2 instance.
- **Input tokens/s so với output tokens/s:** khoảng **1429** so với **748**. Input lớn hơn vì prompt gồm system prompt, tài liệu retrieve được và câu hỏi, trong khi output chỉ là một câu trả lời ngắn.
- **`curl http://localhost:8080/metrics` trả 404.** `nginx.conf` có `location = /metrics { return 404; }`, nên metrics nội bộ (số request, cost, version) không lộ ra Internet. Prometheus vẫn scrape thẳng từng agent qua mạng Docker nội bộ (`dns_sd_configs`).

### 4.2 Thí nghiệm "phá hệ thống"

Thời gian được đo bằng cách poll `GET /api/v1/alerts` của Prometheus (scrape và evaluation mỗi 5 giây), tính từ lúc lệnh đổi cấu hình hoàn tất tới lúc alert chuyển sang `firing`.

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` (chạy cùng B) | `AgentHighErrorRate` (giá trị 0.187, ngưỡng 0.05) | pending sau 28 s, **firing sau 89 s** (rule có `for: 1m`) | Error rate (khoảng 19% lỗi 5xx) |
| B | `MOCK_SLOW_RATE=0.3` (chạy cùng A) | `AgentHighLatencyP95` (p95 = 1.897 s, ngưỡng 1 s) | pending sau 22 s, **firing sau 144 s** (rule có `for: 2m`) | Latency p50/p95/p99: p95 1.90 s, p99 1.98 s, trong khi avg chỉ 0.59 s |
| C | `LLM_MODEL=mock-llm-large` | `LLMCostBurnRateHigh`. Alert này **đã firing từ trước** (lúc 10:16:27, trong lần chạy Locust 100 user) nên không đo được thời gian tới firing. Giá trị trong alert tăng từ khoảng 4 lên 9.8 USD/h (trung bình 5 phút) | Không đo được, alert đã firing sẵn | Cost USD/giờ: 2.15 → **33.99 USD/h** (khoảng 15.8 lần, theo `rate[1m]`); p95 324 → 705 ms |
| D | `docker pause k5-day14-observability-agent-1` | `AgentInstanceDown` | pending sau 14 s, **firing sau 45 s** (rule có `for: 30s`) | Instances up (từ 2 xuống 1). Error rate của agent vẫn xanh (0.4%), nhưng log Nginx ghi **27 lỗi 504** |
| E | `AGENT_VERSION=v1` | Không có alert nào | Không firing | Bảng version (`agent_info{version="v1"}`); input tokens/s giảm từ 1429 xuống 687 do không còn retrieval; error rate (1.3%) và p95 (214 ms) vẫn bình thường |

**Ghi chú về `LLMCostBurnRateHigh`:** ngưỡng 2 USD/h quá thấp so với tải lab. Với model nhỏ ở 30 user, chi phí đã khoảng 2.15 USD/h, sát ngưỡng; còn trong lúc chạy Locust 100 user thì vượt hẳn. Trong production, nên đặt ngưỡng theo ngân sách thật (ví dụ ngân sách tháng chia 720 giờ, nhân hệ số burn rate) và so với baseline lưu lượng, không dùng một số cố định.

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

Lỗi chất lượng không làm metric hạ tầng (latency, lỗi, số instance) đổi màu, nên phải đo chất lượng trực tiếp:
1. **Eval trong CI/CD làm quality gate trước khi deploy.** Job `.github/workflows/eval.yml` chạy `run_eval.py --min-accuracy 0.85`; v1 chỉ đạt 4.3% nên sẽ bị chặn ngay, không lên tới production.
2. **Canary hoặc eval định kỳ trên production:** cứ vài phút chạy một phần golden dataset vào endpoint thật, xuất accuracy thành metric (ví dụ `agent_eval_accuracy`), rồi alert khi giá trị dưới ngưỡng.
3. **Metric gián tiếp về chất lượng:** tỉ lệ retrieval hit (`agent_retrieval_total`) giảm về 0, tokens/câu giảm đột ngột, hoặc `agent_info{version}` thay đổi ngoài lịch deploy. Có thể alert trên những thay đổi này.
4. **Tín hiệu từ người dùng:** tỉ lệ thumbs-down, câu hỏi lặp lại, hoặc dùng LLM-as-judge chấm một mẫu ngẫu nhiên các câu trả lời.

### 4.3 Debug bằng trace

Chọn 1 trace chậm nhất bạn tìm được (lấy qua Jaeger API, tìm trong 581 trace có duration ≥ 1 s):

- `trace_id`: `b3686d0cc91fe78493dcfb3cb1798dda` (instance `7cce0fa97ea8`)
- Tổng thời gian: **2874.1 ms** (span `POST /ask`)
- Span chiếm nhiều thời gian nhất: `chat mock-llm-small` (**1681.4 ms, 58.5%**). Đây là request trúng "slow path" của LLM mock. `agent.run` mất 1792.5 ms (62.4%), `agent.retrieve_context` mất 110.5 ms (3.8%). Khoảng **1080 ms (37.6%) còn lại nằm ngoài `agent.run`**: request phải chờ trong hàng đợi của uvicorn khi instance bị giới hạn 0.5 CPU, vì trace này rơi vào lúc chạy Locust 100 user.
- Dòng log tương ứng (grep theo `trace_id`):

```json
{"ts": "2026-11-26T10:15:27.410823+00:00", "level": "INFO", "service": "observable-agent", "instance": "7cce0fa97ea8", "event": "llm_call", "trace_id": "b3686d0cc91fe78493dcfb3cb1798dda", "span_id": "7ffaf14ba7cc0b70", "request_id": "ccfdca71b505", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 74, "output_tokens": 37, "cost_usd": 3.3e-05, "llm_ms": 1681.2}
{"ts": "2026-11-26T10:15:27.411624+00:00", "level": "INFO", "service": "observable-agent", "instance": "7cce0fa97ea8", "event": "http_request", "trace_id": "b3686d0cc91fe78493dcfb3cb1798dda", "span_id": "7ffaf14ba7cc0b70", "request_id": "ccfdca71b505", "method": "POST", "route": "/ask", "status": 200, "ms": 2872.9}
```

Trace lỗi (tìm bằng tag `error=true`, đúng trace trong ảnh `screenshots/jaeger-error-trace.png`):

- `trace_id`: `0f91377bfe56ed26d5fca5f893e73deb` (instance `3a818e605321`). Tổng 199 ms, trả 503.
- Span `chat mock-llm-small` (69.6 ms) có status ERROR, attribute `error.type=upstream_unavailable`, và event `exception` gồm `exception.type=utils.mock_llm.LLMError`, `exception.message=Upstream LLM error: 503 Service Unavailable (mock)`, kèm stacktrace đi từ `app/main.py` dòng 153 (`run_agent`) tới `utils/mock_llm.py` dòng 206 (`generate`).
- Trace này được tạo lại sau khi Docker Desktop khởi động lại, vì Jaeger lưu trace trong RAM nên các trace cũ đã mất. Một trace lỗi trước đó (`cbe4531e3f33de86bad338110ec0361e`, 122.5 ms) có cấu trúc span và event giống hệt.

```json
{"ts": "2026-11-26T14:39:24.967634+00:00", "level": "INFO", "service": "observable-agent", "instance": "3a818e605321", "event": "llm_error", "trace_id": "0f91377bfe56ed26d5fca5f893e73deb", "span_id": "804980ccc95e9b63", "request_id": "76f703b1bf23", "error": "Upstream LLM error: 503 Service Unavailable (mock)"}
{"ts": "2026-11-26T14:39:24.969659+00:00", "level": "INFO", "service": "observable-agent", "instance": "3a818e605321", "event": "http_request", "trace_id": "0f91377bfe56ed26d5fca5f893e73deb", "span_id": "804980ccc95e9b63", "request_id": "76f703b1bf23", "method": "POST", "route": "/ask", "status": 503, "ms": 196.6}
```

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

Số liệu là dòng `POST /ask` trong `benchmark-results/scale_{1,3}_stats.csv`.

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | 56.19 | 210 | 1300 | 1900 | 64 / 6681 (0.96%, toàn bộ là 503 do mock) |
| 3 | 58.25 | 210 | 470 | 1700 | 75 / 6912 (1.09%, toàn bộ là 503 do mock) |

**Giải thích kết quả:**
- **Scale cải thiện p95 rõ rệt (1300 → 470 ms, khoảng 2.8 lần)**, nhưng RPS gần như không đổi. Locust mô phỏng người dùng thật, nghỉ 0.5–2 s giữa các request, nên 100 user chỉ tạo được khoảng 60 req/s. Đây là giới hạn của tải đầu vào, không phải của hệ thống. Với 1 instance (0.5 CPU), 60 req/s đã làm instance gần bão hoà: request phải xếp hàng, nên p95 bị đẩy lên. Với 3 instance, mỗi instance chỉ nhận khoảng 20 req/s, hàng đợi biến mất và p95 trở về gần latency của bản thân LLM.
- **p50 không đổi (210 ms) và p99 vẫn khoảng 1.7 s dù có 3 instance.** p50 là latency của LLM khi không phải chờ; p99 là tail do `MOCK_SLOW_RATE=0.03` cộng thêm 1500 ms ở phía LLM. **Nút thắt còn lại là LLM upstream** (panel LLM latency). Thêm instance chỉ giảm thời gian xếp hàng, không làm LLM nhanh hơn. Muốn giảm tail thì cần timeout kèm retry/hedging, cache câu trả lời, hoặc đổi sang model hay provider nhanh hơn.
- **Failures không đổi theo số instance** (khoảng 1%), vì lỗi đến từ upstream LLM (`MOCK_ERROR_RATE=0.01`), không phải do quá tải.

---

## 6. Kết luận

- 3 điều bạn học được về benchmark & observability:
  1. **Average nói dối, percentile nói thật.** 3% request chậm làm p99 tăng hơn 3 lần, trong khi avg chỉ tăng khoảng 24%. SLO và alert latency phải đặt theo p95/p99, và phải đo bằng Histogram để tính được percentile trên nhiều instance.
  2. **Mỗi tầng chỉ thấy những gì đi qua nó.** Khi pause 1 instance, Nginx trả 27 lỗi 504 nhưng metric của agent vẫn xanh. Đổi sang v1 làm chất lượng sụp mà không alert hạ tầng nào kêu. Vì vậy cần giám sát nhiều lớp: metric của service, tầng load balancer hoặc synthetic check, và eval chất lượng.
  3. **Metrics, traces và logs phải nối được với nhau qua `trace_id`.** Metric cho biết *có* vấn đề (p95 tăng); trace cho biết *ở đâu* (58.5% thời gian nằm trong span LLM, 37.6% là thời gian chờ hàng đợi); log JSON cùng `trace_id` cho biết *chi tiết* (token, cost, thông báo lỗi). Thiếu một trong ba thì debug rất chậm.
- Nếu đưa agent này lên production thật, bạn sẽ thêm metric / alert nào nữa?
  - **Metric chất lượng:** chạy eval/canary định kỳ và xuất `agent_eval_accuracy`, alert khi dưới 85%. Kèm theo alert khi tỉ lệ retrieval hit giảm mạnh so với baseline.
  - **Alert theo SLO burn rate** (multi-window, ví dụ 5 phút và 1 giờ) thay cho ngưỡng cố định, để vừa bắt được sự cố nhanh vừa tránh báo động giả.
  - **Giám sát ở tầng load balancer và từ bên ngoài:** tỉ lệ 5xx/504 của Nginx và synthetic check gọi `/ask` từ ngoài vào, để bắt những lỗi mà agent không tự thấy (như thí nghiệm D).
  - **Ngưỡng chi phí theo ngân sách thật,** kèm cost/user hoặc cost/tenant và alert dự báo vượt budget ngày. Đồng thời sửa ngưỡng `LLMCostBurnRateHigh` 2 USD/h hiện quá thấp so với tải.
  - **Saturation:** CPU/RAM của container, `agent_in_flight_requests` và thời gian chờ hàng đợi. Thí nghiệm scaling cho thấy hàng đợi chiếm tới 37.6% latency của trace chậm, nên cần theo dõi để biết khi nào phải scale (HPA theo in-flight hoặc RPS).
