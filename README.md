# NEU Viking Agent 🎓

Trợ lý AI hỗ trợ sinh viên **Đại học Kinh tế Quốc dân (NEU)** qua Discord Bot.  
Tích hợp: **RAG + OpenViking Vector DB + Scraper neu.edu.vn + LMS Moodle**.

---

## Cài đặt & Chạy (3 bước)

### Bước 1 — Cài thư viện
```bash
pip install -r requirements.txt
```

### Bước 2 — Cấu hình `.env`
File `.env` đã có sẵn với token demo. Nếu cần bot riêng, sửa:
```env
DISCORD_BOT_TOKEN=<token_discord_bot>
OPENROUTER_API_KEY=<api_key_openrouter>
JINA_API_KEY=<api_key_jina>
```

### Bước 3 — Khởi chạy
```bash
python app/main.py
```

---

## Lệnh Discord

| Lệnh | Mô tả |
|------|-------|
| `!ask <câu hỏi>` | Hỏi bất kỳ điều gì: lịch, deadline, tin tức, học bổng... |
| `!news` | Xem tin tức mới nhất từ neu.edu.vn |
| `!login` | Kết nối LMS để đồng bộ bài tập & deadline cá nhân (qua DM) |
| `!sync` | Cập nhật lại dữ liệu LMS thủ công |
| `!add_event <giờ> <hoạt động>` | Thêm lịch cá nhân. VD: `!add_event 19:00 Họp nhóm` |
| `!schedule` | Xem danh sách lịch trình đã lưu |
| `!del_event <số thứ tự>` | Xóa lịch theo thứ tự. VD: `!del_event 1` |
| `!help_neu` | Xem toàn bộ hướng dẫn sử dụng |

### Ví dụ
```
!ask Kỳ hè 2026 bắt đầu từ ngày nào?
!ask Tôi có deadline nào tuần này không?
!ask Trường có thông báo học bổng gì không?
!news
!add_event 14:00 Nộp báo cáo thực tập
!schedule
```

---

## Kiến trúc

```
python app/main.py
    │
    ├── FastAPI (port 8000) — /api/lms-login, /docs
    │
    ├── OpenViking Vector DB (./viking_data/)
    │     ├── viking://agent/resources/news_latest.json   ← Tin tức NEU (auto-indexed)
    │     └── viking://user/{discord_id}/memories/        ← Dữ liệu riêng tư mỗi user
    │           ├── credentials.json   (đăng nhập LMS)
    │           ├── lms_data.json      (deadline, bài tập)
    │           ├── schedule.json      (lịch cá nhân)
    │           └── chat_history.json  (lịch sử hội thoại — Viking tự học)
    │
    └── Discord Bot
          ├── !ask  → RAG: Viking Search + LMS + Lịch + Web Search
          └── Background: cào neu.edu.vn mỗi 2 giờ
```

---

## Cấu trúc thư mục

```
OV_A/
├── app/
│   ├── main.py                    ← Entry point
│   ├── api/routes.py              ← FastAPI endpoints
│   ├── graph/rag_workflow.py      ← RAG pipeline (LangGraph)
│   └── services/
│       ├── viking_storage.py      ← OpenViking SDK wrapper
│       ├── neu_real_scraper.py    ← Scraper NEU + LMS
│       ├── discord_service.py     ← Discord Bot & commands
│       └── ai_service.py          ← OpenRouter LLM (Gemma 2 9B)
├── viking_data/                   ← Vector DB (tự sinh ra khi chạy)
├── ov.conf                        ← Cấu hình OpenViking
├── .env                           ← API keys (không commit lên Git)
└── requirements.txt
```
