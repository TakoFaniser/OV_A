# BÁO CÁO KỸ THUẬT — NEU Viking Agent

> **Phiên bản:** 2.0.0 | **Ngày tạo báo cáo:** 27/04/2026 | **Tác giả phân tích:** Antigravity AI

---

## 1. Tổng quan dự án (Project Overview)

**NEU Viking Agent** là một trợ lý AI thông minh, được xây dựng đặc biệt để hỗ trợ sinh viên **Đại học Kinh tế Quốc dân (NEU - National Economics University)** thông qua nền tảng **Discord**.

### Mục đích chính:
- Trả lời các câu hỏi của sinh viên về lịch học, deadline nộp bài, tin tức, học bổng và quy chế của trường.
- Kết nối với **LMS Moodle của NEU** (lms.neu.edu.vn) để đồng bộ deadline, bài tập cá nhân theo từng sinh viên.
- Tự động cào tin tức từ **neu.edu.vn** mỗi 2 giờ và index vào Vector Database để phục vụ tìm kiếm ngữ nghĩa.
- Gửi **cảnh báo deadline chủ động qua DM** khi còn dưới 24 giờ.
- Cho phép sinh viên quản lý **lịch trình cá nhân** ngay trên Discord.

### Điểm nổi bật về kiến trúc:
- Tách biệt hoàn toàn dữ liệu **công khai** (tin tức NEU → Vector DB) và **riêng tư** (LMS, lịch cá nhân → file vật lý per-user).
- Sử dụng **RAG (Retrieval-Augmented Generation)** để trả lời chính xác, có nguồn gốc, không hallucinate.
- Có cơ chế **fallback AI model** tự động — nếu model chính bị rate limit, hệ thống chuyển sang model dự phòng.

---

## 2. Công nghệ sử dụng (Tech Stack)

### Ngôn ngữ lập trình
| Ngôn ngữ | Vai trò |
|----------|---------|
| **Python 3.10+** | Toàn bộ backend, AI pipeline, bot Discord |

### Framework & Thư viện chính

| Thư viện | Phiên bản | Vai trò |
|----------|-----------|---------|
| `fastapi` | 0.115.12 | Web framework — cung cấp REST API và health check endpoint |
| `uvicorn` | 0.34.2 | ASGI server — chạy FastAPI |
| `discord.py` | latest | Discord Bot framework — xử lý lệnh và sự kiện |
| `langgraph` | latest | Xây dựng RAG pipeline dạng graph có trạng thái |
| `langchain` | latest | Orchestration layer cho LLM + prompts |
| `langchain-openai` | latest | Adapter giao tiếp với OpenRouter API (format OpenAI) |
| `langchain-community` | latest | Công cụ tìm kiếm web DuckDuckGoSearchRun |
| `openviking` | latest | Vector Database SDK — lưu trữ và tìm kiếm ngữ nghĩa |
| `beautifulsoup4` | latest | HTML parser — cào tin tức neu.edu.vn và LMS |
| `requests` | latest | HTTP client đồng bộ — gọi LMS Moodle API |
| `pydantic` | latest | Data validation |
| `python-dotenv` | latest | Quản lý biến môi trường từ file `.env` |

### AI Models (qua OpenRouter)
| Model | Vai trò |
|-------|---------|
| `google/gemma-4-26b-a4b-it:free` | **Primary LLM** — model chính để sinh câu trả lời |
| `nvidia/nemotron-3-nano-30b-a3b:free` | Fallback #1 |
| `nvidia/nemotron-3-super-120b-a12b:free` | Fallback #2 |
| `inclusionai/ling-2.6-flash:free` | Fallback #3 |
| `minimax/minimax-m2.5:free` | Fallback #4 |
| `google/gemma-3-4b-it:free` | Fallback #5 (cuối cùng) |

### Vector Database & Embedding
| Thành phần | Chi tiết |
|-----------|---------|
| **OpenViking SDK** | Vector DB engine (lưu tại `./viking_data/`) |
| **Jina Embeddings v3** | Model embedding ngữ nghĩa — dimension 1024 |
| **Provider** | Jina AI API |

### External Services
| Service | Mục đích |
|---------|---------|
| **Discord API** | Nền tảng giao tiếp với sinh viên |
| **OpenRouter API** | Gateway cho các LLM (Gemma, Nvidia, v.v.) |
| **Jina AI API** | Embedding API cho Vector Search |
| **lms.neu.edu.vn** | Moodle LMS — scrape deadline, bài tập |
| **neu.edu.vn** | Website chính NEU — cào tin tức, sự kiện |
| **DuckDuckGo Search** | Tìm kiếm web bổ sung qua LangChain |

---

## 3. Cấu trúc thư mục (Folder Structure)

```
OV_A/                                   ← Thư mục gốc dự án
│
├── app/                                ← Toàn bộ source code ứng dụng
│   ├── main.py                         ← Entry point — khởi tạo FastAPI + Discord Bot
│   │
│   ├── api/
│   │   └── routes.py                   ← FastAPI router — health check endpoint GET /
│   │
│   ├── graph/
│   │   └── rag_workflow.py             ← RAG pipeline (LangGraph StateGraph)
│   │                                       Node: retrieve_docs → generate_answer
│   │
│   └── services/
│       ├── ai_service.py               ← LLM client — gọi OpenRouter với fallback list
│       ├── discord_service.py          ← Discord Bot + 8 lệnh + 2 background tasks
│       ├── neu_real_scraper.py         ← Web scraper: cào neu.edu.vn + đăng nhập LMS
│       └── viking_storage.py           ← OpenViking SDK wrapper — search, index, session
│
├── viking_data/                        ← Vector DB và dữ liệu runtime (tự sinh khi chạy)
│   ├── news_latest.json                ← Cache tin tức NEU (cập nhật mỗi 2 giờ)
│   ├── news_summary.md                 ← Bản Markdown của tin tức (dùng để index)
│   ├── _system/queue/                  ← Hàng đợi index nội bộ của OpenViking
│   ├── vectordb/context/               ← Vector store cho semantic search
│   ├── users/                          ← Dữ liệu riêng tư từng sinh viên
│   │   └── {discord_id}/
│   │       ├── credentials.json        ← Tài khoản LMS (username, password)
│   │       ├── lms_data.json           ← Danh sách deadline từ LMS Moodle
│   │       ├── lms_summary.json        ← Tóm tắt deadline dạng Markdown
│   │       ├── schedule.json           ← Lịch trình cá nhân (thêm bởi !add_event)
│   │       └── chat_history.json       ← Lịch sử hội thoại (Viking tự quản lý)
│   └── neu/                            ← Dữ liệu NEU công khai phân theo loại
│       ├── public/                     ← Tài liệu công khai đã index
│       └── users/                      ← Session memories per-user
│
├── data/                               ← Thư mục dữ liệu bổ sung (hiện rỗng)
│
├── .env                                ← Biến môi trường (API keys — KHÔNG commit Git)
├── ov.conf                             ← Cấu hình OpenViking SDK (embedding provider)
├── requirements.txt                    ← Danh sách dependencies Python
└── README.md                           ← Hướng dẫn sử dụng nhanh
```

### Giải thích các file/thư mục quan trọng:

| File/Thư mục | Chức năng |
|---|---|
| `app/main.py` | Entry point: khởi tạo FastAPI app, lifespan context quản lý startup/shutdown, xóa RocksDB LOCK file cũ |
| `app/graph/rag_workflow.py` | Trái tim của hệ thống AI: định nghĩa `RAGState`, 2 node `retrieve` và `generate`, compile thành `rag_app` |
| `app/services/discord_service.py` | Toàn bộ Discord Bot logic: 8 lệnh (`!ask`, `!news`, `!deadline`, `!login`, `!sync`, `!add_event`, `!schedule`, `!del_event`), 2 background task |
| `app/services/viking_storage.py` | Wrapper OpenViking: khởi tạo `AsyncOpenViking`, quản lý `add_resource()`, `search()`, `session()`, đọc/ghi JSON vật lý |
| `app/services/neu_real_scraper.py` | Scraper BeautifulSoup: cào tin tức `neu.edu.vn` + đăng nhập Moodle LMS qua HTTP session |
| `app/services/ai_service.py` | LLM service: tạo `ChatOpenAI` kết nối OpenRouter, hàm `invoke_with_fallback()` thử 6 models |
| `viking_data/` | Runtime data store: tất cả file JSON user và Vector DB đều nằm đây |
| `ov.conf` | Config JSON cho OpenViking: khai báo Jina v3 làm embedding provider, dimension 1024 |
| `.env` | Chứa `DISCORD_BOT_TOKEN`, `OPENROUTER_API_KEY`, `JINA_API_KEY` |

---

## 4. Kiến trúc và Luồng hoạt động (Architecture & Data Flow)

### 4.1 Sơ đồ kiến trúc tổng thể

```
python app/main.py
        │
        ├─► FastAPI (port 8000)
        │     └── GET /  → Health check
        │     └── GET /docs → Swagger UI
        │
        ├─► OpenViking Vector DB & Core Memory (./viking_data/)
        │     ├── PUBLIC: news_summary.md, news_latest.json
        │     │         → add_resource() → auto-indexed
        │     └── PRIVATE per-user (Core Memory Session):
        │           Đồng bộ 100% dữ liệu từ lms_data.json và schedule.json
        │           vào Session Context để Agent ghi nhớ dài hạn (Long-term memory).
        │
        └─► Discord Bot
              ├── Commands: !ask, !news, !deadline, !login ...
              └── Background Tasks:
                    ├── refresh_news_task (mỗi 2 giờ)
                    └── deadline_alert_task (mỗi 6 giờ)
```

### 4.2 Entry Point

File khởi chạy: **`app/main.py`**

**Trình tự startup:**
1. Load biến môi trường từ `.env`
2. Xóa RocksDB LOCK file cũ (tránh lỗi khi restart)
3. FastAPI `lifespan()` chạy:
   - Gọi `vs.initialize()` → khởi tạo OpenViking AsyncClient
   - Tạo task `discord_service.bot.start()` chạy song song (asyncio)
4. Server uvicorn lắng nghe port 8000

### 4.3 Luồng xử lý lệnh `!ask` (RAG Pipeline)

```
Sinh viên gõ: !ask <câu hỏi>
        │
        ▼
[discord_service.py] ask_neu()
  - Lưu tin nhắn user vào session Viking
  - Gọi rag_app.ainvoke({question, student_id, ...})
        │
        ▼
[rag_workflow.py] Node: retrieve_docs()
  ├── _classify(question) → Phân loại: deadline | schedule | news | general
  │
  ├── [Dữ liệu cá nhân từ Viking Core Memory]
  │     ├── Đọc lms_data.json + schedule.json
  │     └── Lịch sử hội thoại (Chat History) trích xuất trực tiếp từ OpenViking Session
  │
  ├── [Vector Search] (chỉ với news/general)
  │     └── vs.search(query) → tìm kiếm ngữ nghĩa trong Viking DB
  │
  └── [Web Search] (chỉ với news/general)
        └── DuckDuckGoSearchRun("site:neu.edu.vn " + question)
              → Trích xuất URL khớp từ khóa làm source_links
        │
        ▼
[rag_workflow.py] Node: generate_answer()
  - Tạo ChatPromptTemplate với ngữ cảnh + câu hỏi
  - Gọi invoke_with_fallback(messages) → thử từng LLM
        │
        ▼
[ai_service.py] invoke_with_fallback()
  - Thử Gemma 4 26B → nếu 429/404 → thử Nemotron → ... → Gemma 3 4B
  - Trả về content text
        │
        ▼
[discord_service.py] ask_neu() (tiếp)
  - Lưu câu trả lời vào session Viking
  - Tạo Discord Embed đẹp với answer + source_links
  - Gửi reply cho sinh viên
```

### 4.4 Luồng đăng nhập LMS (`!login` → DM → xác thực)

```
Sinh viên gõ !login trên channel
        │
        ▼
Bot gửi DM riêng tư, yêu cầu nhập:
  "user:[mã sinh viên] pass:[mật khẩu]"
        │
        ▼
on_message() bắt DM, parse credentials bằng regex
        │
        ▼
[neu_real_scraper.py] scrape_lms_real()
  1. GET lms.neu.edu.vn/login → lấy logintoken
  2. POST đăng nhập với username + password + logintoken
  3. Gọi Moodle Calendar AJAX API (core_calendar_get_action_events_by_timesort)
  4. Parse danh sách deadline từ JSON response
  5. Fallback: parse HTML dashboard nếu API thất bại
        │
        ▼
Lưu vào file vật lý (KHÔNG index vào Vector DB):
  viking_data/users/{discord_id}/lms_data.json
  viking_data/users/{discord_id}/credentials.json
```

### 4.5 Luồng cập nhật tin tức (Background Task)

```
Mỗi 2 giờ: refresh_news_task()
        │
        ▼
[neu_real_scraper.py] scrape_public_news()
  - GET neu.edu.vn → BeautifulSoup parse h2/h3/h4 + các selector tin tức
  - Lọc bỏ navigation links, tiêu đề trùng
  - Lấy tối đa 25 tin
        │
        ▼
Ghi file:
  viking_data/news_latest.json  (cache JSON)
  viking_data/news_summary.md   (Markdown để index tốt hơn)
        │
        ▼
[viking_storage.py] index_file()
  - add_resource(news_summary.md) → OpenViking index nền (wait=False)
  - add_resource(news_latest.json) → OpenViking index nền
```

---

## 5. Các tính năng cốt lõi (Core Features)

### 5.1 RAG Question Answering (`!ask`)
- **Phân loại câu hỏi tự động** theo 4 nhóm: `deadline`, `schedule`, `news`, `general` dựa trên keyword matching.
- **Strict source-based**: Prompt system buộc LLM chỉ dùng context được cung cấp, không được bịa thông tin.
- **Source links thông minh**: Chỉ gắn link khi URL khớp từ khóa trong câu hỏi, tránh link không liên quan.
- **Session memory (Bộ nhớ lõi):** Mỗi sinh viên có session riêng trên Viking. Lịch sử hội thoại được lưu giữ và truyền lại vào Prompt, giúp Agent "nhớ" được ngữ cảnh các câu hỏi trước đó (ví dụ: "thế còn môn kia thì sao").

### 5.2 LMS Integration & Context Sync (`!login`, `!sync`, `!deadline`)
- Đăng nhập LMS Moodle qua HTTP session (không dùng Playwright — dùng `requests` thuần).
- Gọi **Moodle Calendar AJAX API** để lấy deadline.
- **Tích hợp Core Memory:** Sau khi cào xong, toàn bộ deadline được đồng bộ thẳng vào **OpenViking Session** dưới dạng System Message. Nhờ đó, OpenViking thực sự làm chủ dữ liệu của Agent chứ không chỉ nằm trên file JSON vật lý.

### 5.3 Automatic Deadline Alerts
- Background task chạy **mỗi 6 giờ**: quét tất cả user đã login, tự động re-sync LMS.
- Gửi **DM cảnh báo** nếu có deadline còn dưới 24 giờ.
- Không cần sinh viên chủ động hỏi — hệ thống tự chủ động nhắc.

### 5.4 News Aggregation & Hierarchical Semantic Search (L0/L1/L2)
- Tự động cào tin mới nhất từ neu.edu.vn mỗi 2 giờ (lấy cả nội dung chi tiết).
- Index vào **OpenViking Vector DB** với tính năng `summarize=True`. Tính năng này "vắt kiệt" sức mạnh của OpenViking: tự động sinh ra cấu trúc dữ liệu phân tầng:
  - **L0:** Chunks văn bản thô (chứa chi tiết cụ thể: ngày tháng, tên người).
  - **L1/L2:** Các bản tóm tắt cấp độ cao (chứa nội dung bao quát).
- **Phân loại Intent khi tìm kiếm:** Nếu sinh viên hỏi "tổng quan/tóm tắt", hệ thống sẽ filter lấy `L1`. Nếu hỏi "chi tiết/cụ thể/khi nào", hệ thống sẽ filter lấy `L0` để trả lời chính xác nhất.

### 5.5 Personal Schedule Management (`!add_event`, `!schedule`, `!del_event`)
- Sinh viên tự thêm/xem/xóa lịch cá nhân qua lệnh Discord.
- Lịch được lưu vào `schedule.json` và tự động đưa vào context khi trả lời câu hỏi về lịch trình.

### 5.6 AI Fallback Chain
- `ai_service.py` duy trì danh sách 6 model (Gemma 4 26B → Gemma 3 4B).
- Khi model bị rate limit (429), hết quota (402), hoặc không tìm thấy (404) → tự động thử model tiếp theo.
- Đảm bảo bot luôn hoạt động dù model chính bị gián đoạn.

### 5.7 Vector Database & State Manager (OpenViking)
- **Kiến trúc dual-storage**:
  - *Công khai*: Tài liệu NEU (tin tức, thông báo) → `add_resource()` → Vector DB.
  - *Riêng tư (Agent Core Memory)*: Dữ liệu user (LMS, lịch, chat history) được đồng bộ vào Session của Viking. Điều này biến OpenViking thành một **State Manager** thực thụ cho AI Agent.
- Session API lưu **long-term memory** cho từng sinh viên qua `session.commit_async()`.
- Lỗi silent-fail khi lưu log đã được khắc phục bằng cơ chế gọi đồng bộ (sync call) trên Session API.

---

## 6. Hướng dẫn cài đặt & chạy dự án (Setup & Run)

### Yêu cầu hệ thống
- Python **3.10** trở lên
- Kết nối internet (cần gọi API Discord, OpenRouter, Jina)
- Tài khoản Discord Developer (để tạo bot token)
- API key của OpenRouter và Jina AI

### Bước 1 — Clone dự án

```bash
git clone <repository-url>
cd OV_A
```

### Bước 2 — Tạo môi trường ảo (khuyến nghị)

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# Linux/macOS
source venv/bin/activate
```

### Bước 3 — Cài đặt dependencies

```bash
pip install -r requirements.txt
```

### Bước 4 — Cấu hình biến môi trường

Tạo file `.env` tại thư mục gốc (hoặc chỉnh sửa file `.env` có sẵn):

```env
DISCORD_BOT_TOKEN=<your_discord_bot_token>
OPENROUTER_API_KEY=<your_openrouter_api_key>
JINA_API_KEY=<your_jina_api_key>
```

| Biến | Cách lấy |
|------|---------|
| `DISCORD_BOT_TOKEN` | Tạo application tại [discord.com/developers](https://discord.com/developers/applications), vào Bot tab → Reset Token |
| `OPENROUTER_API_KEY` | Đăng ký tại [openrouter.ai](https://openrouter.ai), vào Keys → Create Key |
| `JINA_API_KEY` | Đăng ký tại [jina.ai](https://jina.ai), vào API Keys |

### Bước 5 — Kiểm tra cấu hình OpenViking

File `ov.conf` đã có sẵn cấu hình Jina embedding. Kiểm tra đảm bảo:

```json
{
  "embedding": {
    "dense": {
      "provider": "jina",
      "model": "jina-embeddings-v3",
      "dimension": 1024
    }
  }
}
```

> **Lưu ý:** API key trong `ov.conf` hiện là key demo. Trong môi trường production, nên đồng nhất với `JINA_API_KEY` trong `.env` hoặc giữ nguyên nếu dùng key riêng cho embedding.

### Bước 6 — Khởi chạy ứng dụng

```bash
python app/main.py
```

Ứng dụng sẽ khởi động:
- **FastAPI server** tại `http://0.0.0.0:8000`
- **Discord Bot** đăng nhập và bắt đầu lắng nghe lệnh
- **Background task** cào tin tức lần đầu ngay khi bot sẵn sàng

### Bước 7 — Mời Bot vào Discord Server

1. Vào [Discord Developer Portal](https://discord.com/developers/applications) → Chọn app → OAuth2 → URL Generator
2. Chọn scope: `bot`, permissions: `Send Messages`, `Read Message History`, `Embed Links`, `Add Reactions`
3. Copy URL → mở trình duyệt → mời bot vào server

### Bước 8 — Kiểm tra hoạt động

Trên Discord server, gõ:
```
!help_neu    ← Xem tất cả lệnh có sẵn
!news        ← Kiểm tra tin tức NEU đã cào được
!ask Trường NEU có thông báo tuyển sinh gì không?
```

Trên trình duyệt, mở: `http://localhost:8000/docs` để xem Swagger UI.

---

## 7. Ghi chú kỹ thuật bổ sung

### Vấn đề encoding trên Windows
- `main.py` mở stdout với `encoding='utf-8'` để tránh lỗi `cp1252` khi in ký tự tiếng Việt.
- `ai_service.py` log lỗi dùng ASCII (`%s` format) để tránh crash encoding trên Windows.

### RocksDB Lock File
- OpenViking dùng RocksDB làm storage backend, tạo file `LOCK` khi đang chạy.
- Hàm `_remove_stale_locks()` trong `main.py` xóa LOCK cũ tự động khi khởi động lại, tránh lỗi `"Resource temporarily unavailable"`.

### Bảo mật dữ liệu người dùng
- Mật khẩu LMS được lưu dạng plaintext trong `credentials.json`. Trong môi trường production, nên mã hóa trước khi lưu.
- Thư mục `viking_data/users/` được phân tách hoàn toàn theo `discord_id` — user này không thể đọc dữ liệu user kia.

### Scalability
- Hiện tại chạy single-process. Nếu cần scale, cần tách Discord Bot và FastAPI thành 2 service riêng, dùng message queue (Redis/RabbitMQ) để giao tiếp.
- OpenViking Vector DB hiện dùng local file storage — với lượng user lớn cần chuyển sang distributed storage.

---

*Tài liệu này được tạo tự động bằng phân tích mã nguồn tại: `c:\VSData\OV_A` — 27/04/2026*
