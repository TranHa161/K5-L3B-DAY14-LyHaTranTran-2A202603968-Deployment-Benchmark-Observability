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

### 4.1 Screenshot

- [ ] Dashboard Grafana khi đang có tải (thấy rõ Golden Signals)
- [ ] Một trace chậm trong Jaeger (thấy span nào chiếm thời gian)
- [ ] Một trace lỗi trong Jaeger (có event `exception`)
- [ ] Trang Alerts của Prometheus với ít nhất 1 alert đang **firing**

### 4.2 Thí nghiệm "phá hệ thống"

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` | | | |
| B | `MOCK_SLOW_RATE=0.3` | | | |
| C | `LLM_MODEL=mock-llm-large` | | | |
| D | `docker pause` 1 instance | | | |
| E | `AGENT_VERSION=v1` | | | |

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

...

### 4.3 Debug bằng trace

Chọn 1 trace chậm nhất bạn tìm được:

- `trace_id`: ...
- Tổng thời gian: ... ms
- Span chiếm nhiều thời gian nhất: ... (... ms, ...%)
- Dòng log tương ứng (grep theo `trace_id`):

```json

```

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | | | | | |
| 3 | | | | | |

**Giải thích kết quả:** Scale có cải thiện p95 không? Nút thắt nằm ở đâu?

...

---

## 6. Kết luận

- 3 điều bạn học được về benchmark & observability:
  1. ...
  2. ...
  3. ...
- Nếu đưa agent này lên production thật, bạn sẽ thêm metric / alert nào nữa?

...
