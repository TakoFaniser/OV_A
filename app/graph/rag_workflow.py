import json
import logging
import time
from pathlib import Path
from typing import TypedDict, List, Dict

from langgraph.graph import StateGraph, END
from langchain_community.tools import DuckDuckGoSearchRun
from langchain_core.prompts import ChatPromptTemplate

import app.services.viking_storage as vs
from app.services.ai_service import invoke_with_fallback

logger = logging.getLogger(__name__)

# ── Phân loại câu hỏi ────────────────────────────────────────────
_DEADLINE_KW  = {"deadline", "hạn nộp", "hạn", "bài tập", "assignment", "nộp bài",
                 "submit", "lịch thi", "kiểm tra", "môn học", "nộp", "bài"}
_SCHEDULE_KW  = {"lịch", "schedule", "lịch trình", "lịch học", "hôm nay", "tuần",
                 "ngày mai", "sắp tới", "kế hoạch", "thời khóa biểu"}
_NEWS_KW      = {"tin tức", "thông báo", "tin mới", "sự kiện", "học bổng", "scholarship",
                 "tuyển sinh", "hội thảo", "hội nghị", "danh sách", "gần đây",
                 "mới nhất", "thông tin", "chương trình", "quy chế", "quy định"}


def _classify(question: str) -> str:
    """Phân loại câu hỏi: 'deadline' | 'schedule' | 'news' | 'general'"""
    q = question.lower()
    if any(k in q for k in _DEADLINE_KW):
        return "deadline"
    if any(k in q for k in _SCHEDULE_KW):
        return "schedule"
    if any(k in q for k in _NEWS_KW):
        return "news"
    return "general"


class RAGState(TypedDict):
    question: str
    student_id: str
    context_docs: str
    source_links: List[Dict]  # Chỉ links thực sự liên quan đến câu hỏi
    answer: str


async def retrieve_docs(state: RAGState):
    question = state["question"]
    discord_id = state.get("student_id", "")
    q_type = _classify(question)
    logger.info(f"[RAG] [{q_type}] {question[:60]}")

    parts = []
    source_links: List[Dict] = []

    # ── 1. Dữ liệu cá nhân sinh viên ──────────────────────────────
    if discord_id:
        user_dir = vs._user_dir(discord_id)
        has_credentials = (user_dir / "credentials.json").exists()
        lms_file = user_dir / "lms_data.json"
        lms_synced = lms_file.exists()  # Đã login ít nhất 1 lần
        lms = vs.read_user_json(discord_id, "lms_data.json") or []

        # ── Deadline LMS ─────────────────────────────────────────
        if lms_synced:
            # Đã đồng bộ — dù 0 hay nhiều deadline
            now_ts = time.time()
            upcoming = [i for i in lms if i.get("due_ts", 0) > now_ts]
            upcoming.sort(key=lambda x: x.get("due_ts", 0))

            if upcoming:
                dl_lines = ["**Deadline LMS sap toi:**"]
                for item in upcoming:
                    due_ts = item.get("due_ts", 0)
                    diff_h = (due_ts - now_ts) / 3600
                    if diff_h < 24:
                        tag = f" 🔥 Con {diff_h:.0f}h!"
                    elif diff_h < 72:
                        tag = f" ⚠️ Con {diff_h/24:.1f} ngay"
                    else:
                        tag = f" (con {diff_h/24:.0f} ngay)"
                    dl_lines.append(
                        f"- **{item.get('title','')}** | {item.get('course','')}"
                        f" | Han: {item.get('due','?')}{tag}"
                    )
                    if item.get("url") and q_type == "deadline":
                        source_links.append({
                            "title": item.get("title", ""),
                            "url": item.get("url")
                        })
                parts.append("\n".join(dl_lines))
            else:
                parts.append("**TRANG THAI LMS: DA DONG BO THANH CONG.**\nHien tai khong co deadline nao sap toi tren he thong LMS.")
        else:
            # Chưa login lần nào
            parts.append(
                "**TRANG THAI LMS: CHUA KET NOI LMS.** "
                "Yeu cau sinh vien dung lenh `!login` de dang nhap va xem deadline."
            )

        # ── Lịch cá nhân ─────────────────────────────────────────
        schedule = vs.read_user_json(discord_id, "schedule.json") or []
        if schedule:
            sch_lines = ["**Lich trinh ca nhan:**"]
            for e in schedule:
                sch_lines.append(f"- `{e.get('time','?')}` {e.get('activity','')}")
            parts.append("\n".join(sch_lines))
        elif q_type == "schedule":
            parts.append("**Lich ca nhan:** Chua co lich. Dung `!add_event` de them.")

    # ── 2. Viking Vector Search (Tận dụng cấu trúc L0/L1/L2) ──────
    if q_type in ("news", "general"):
        session = vs.get_session(discord_id) if discord_id else None
        
        # Xác định độ chi tiết của câu hỏi để truy xuất L0 (chi tiết) hoặc L1/L2 (tổng quan)
        q_lower = question.lower()
        search_filter = None
        if any(w in q_lower for w in ["chi tiết", "cụ thể", "thời gian nào", "khi nào", "địa điểm", "ai", "bao nhiêu", "rõ hơn"]):
            search_filter = {"level": "L0"}  # Base chunks for specific details
        elif any(w in q_lower for w in ["tổng quan", "tóm tắt", "cho biết", "có tin gì", "danh sách", "thế nào"]):
            search_filter = {"level": "L1"}  # Summary for overview
            
        hits = await vs.search(query=question, session=session, limit=4, filter=search_filter)
        if hits:
            v_lines = ["**Thong tin tu Viking DB:**"]
            for r in hits:
                abstract = r.get("abstract", "") if isinstance(r, dict) else getattr(r, "abstract", "")
                if abstract:
                    v_lines.append(f"- {abstract.strip()[:250]}")
            parts.append("\n".join(v_lines))

        # Tin tức local — chỉ làm context text, KHÔNG làm source_links
        try:
            p = Path(vs.NEWS_JSON_PATH)
            if p.exists():
                news_raw = json.loads(p.read_bytes().decode("utf-8"))
                q_words = [w for w in question.lower().split() if len(w) > 2]
                matched = [
                    item for item in news_raw
                    if any(w in item.get("title", "").lower() for w in q_words)
                ]
                if matched and not hits:
                    news_lines = ["**Tin tuc lien quan tu NEU:**"]
                    for item in matched[:4]:
                        news_lines.append(f"- {item.get('title', '')}")
                    parts.append("\n".join(news_lines))
                # KHÔNG thêm link từ news — tránh gắn link không liên quan
        except Exception as ex:
            logger.debug(f"[RAG] news match: {ex}")

    # ── 3. Tìm kiếm trực tiếp trên neu.edu.vn + fetch nội dung ────
    if q_type in ("news", "general"):
        try:
            from app.services.neu_real_scraper import fetch_neu_url, HEADERS
            import requests as _req

            q_encoded = "+".join(question.split())
            search_url = f"https://neu.edu.vn/?s={q_encoded}"
            sr = _req.get(search_url, headers=HEADERS, verify=False, timeout=10)
            sr.encoding = sr.apparent_encoding or "utf-8"

            from bs4 import BeautifulSoup as _BS
            soup = _BS(sr.text, "html.parser")
            result_links = []
            for sel in ["h2 a", "h3 a", ".entry-title a", ".item-title a"]:
                for a in soup.select(sel):
                    href = a.get("href", "")
                    title = a.get_text(strip=True)
                    if href and "neu.edu.vn" in href and len(title) > 10:
                        if (title, href) not in result_links:
                            result_links.append((title, href))

            if result_links:
                # Chỉ fetch 1 bài đầu tiên — tránh chậm
                title, url = result_links[0]
                content = await fetch_neu_url(url, max_chars=1000)
                if content:
                    parts.append(f"**{title}**\nLink: {url}\n{content}")
                    source_links.append({"title": title[:70], "url": url})
                # Đưa thêm tiêu đề các bài khác vào context (không fetch)
                if len(result_links) > 1:
                    more = "\n".join(f"- {t} ({u})" for t, u in result_links[1:4])
                    parts.append(f"**Bai viet lien quan khac:**\n{more}")
            else:
                # Fallback DuckDuckGo
                web_result = DuckDuckGoSearchRun().run(f"site:neu.edu.vn {question}")
                if web_result and len(web_result) > 60:
                    parts.append(f"**Ket qua web:**\n{web_result[:400]}")

        except Exception as ex:
            logger.debug(f"[RAG] neu search: {ex}")

    # ── 4. OpenViking Long-term Memory (Chat History) ───────────────
    if discord_id:
        viking_history = await vs.get_session_history(discord_id, limit=5)
        if viking_history:
            parts.append(f"**Lịch sử hội thoại gần đây (OpenViking Memory):**\n{viking_history}")

    context = "\n\n".join(parts) if parts else "Khong co du lieu."
    return {"context_docs": context, "source_links": source_links}



async def generate_answer(state: RAGState):
    q_type = _classify(state["question"])

    prompt = ChatPromptTemplate.from_template("""
Bạn là trợ lý ảo NEU Viking Agent, hỗ trợ sinh viên Đại học Kinh tế Quốc dân (NEU).

NGUYÊN TẮC:
1. CHỈ trả lời dựa trên ngữ cảnh bên dưới. TUYỆT ĐỐI không bịa thông tin.
2. Câu hỏi về DEADLINE/LỊCH → dùng dữ liệu LMS/lịch cá nhân trong ngữ cảnh.
   - Nếu ngữ cảnh ghi "CHUA KET NOI LMS" → nhắc sinh viên dùng `!login`.
   - Nếu ngữ cảnh ghi "DA DONG BO THANH CONG" → TUYỆT ĐỐI KHÔNG yêu cầu sinh viên login nữa, kể cả khi lịch sử chat cũ có nói là chưa login.
   - Nếu "Không có deadline sắp tới" → thông báo rõ ràng là bạn đã tìm nhưng không có bài tập nào, không bịa thêm.
3. Câu hỏi về TIN TỨC/THÔNG BÁO → dùng tin tức Viking DB/web trong ngữ cảnh.
4. Trả lời thẳng vào câu hỏi, ngắn gọn, tiếng Việt, thân thiện.
5. Dùng **bold** cho thông tin quan trọng (tên môn, hạn nộp, ngày tháng).
6. KHÔNG liệt kê lại link trong phần trả lời — link đã có ở phần Nguồn riêng.
7. Tham khảo **Lịch sử hội thoại (OpenViking Memory)** để hiểu ngữ cảnh các câu hỏi tiếp nối (ví dụ: "thế còn môn kia thì sao").

Loại câu hỏi: {q_type}
Ngữ cảnh:
{context}

Câu hỏi: {question}

Trả lời:""")

    messages = prompt.format_messages(
        q_type=q_type,
        context=state["context_docs"],
        question=state["question"]
    )

    answer = await invoke_with_fallback(messages)

    discord_id = state.get("student_id", "")
    if discord_id:
        await vs.add_message_to_session(discord_id, "assistant", answer)

    return {"answer": answer}


workflow = StateGraph(RAGState)
workflow.add_node("retrieve", retrieve_docs)
workflow.add_node("generate", generate_answer)
workflow.set_entry_point("retrieve")
workflow.add_edge("retrieve", "generate")
workflow.add_edge("generate", END)

rag_app = workflow.compile()
