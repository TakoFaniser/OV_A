"""
viking_storage.py — OpenViking SDK wrapper đúng chuẩn.

Tham chiếu: https://github.com/volcengine/OpenViking

Kiến trúc lưu trữ:
  CÔNG KHAI (Vector Search):
    Tất cả tài liệu NEU được add_resource() vào /local/neu/
    → SDK tự index vào Vector DB, search() tìm được

  RIÊNG TƯ (User Memories qua Session):
    Mỗi sinh viên có session riêng (session_id = discord_id)
    → SDK lưu chat history, commit() trích xuất long-term memory tự động
    → Dữ liệu LMS/lịch lưu file vật lý, đọc trực tiếp khi cần
"""

import asyncio
import json
import logging
from pathlib import Path
from typing import Any, List, Dict, Optional

import openviking as ov

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
VIKING_DATA_DIR = ROOT_DIR / "viking_data"

# ── Client (AsyncOpenViking — đúng cho FastAPI/Discord async) ─────
try:
    client = ov.AsyncOpenViking(path=str(VIKING_DATA_DIR))
    logger.info("[Viking] AsyncOpenViking client created.")
except Exception as e:
    logger.error(f"[Viking] Failed to create client: {e}")
    client = None

_initialized = False

# ── Đường dẫn vật lý cho dữ liệu user private ────────────────────
def _user_dir(discord_id: str) -> Path:
    """Thư mục lưu dữ liệu riêng tư của mỗi sinh viên."""
    d = VIKING_DATA_DIR / "users" / discord_id
    d.mkdir(parents=True, exist_ok=True)
    return d

# ── Khởi tạo ─────────────────────────────────────────────────────

async def initialize():
    """Khởi tạo OpenViking SDK. Gọi một lần duy nhất khi startup."""
    global _initialized
    if not client:
        return False
    try:
        await client.initialize()
        _initialized = True
        logger.info("[Viking] ✅ Initialized. Vector search ready.")
        return True
    except Exception as e:
        logger.error(f"[Viking] ❌ init error: {e}")
        return False

# ── Resource Management (Dữ liệu công khai NEU) ──────────────────

async def index_news(news_items: List[Dict], file_path: str):
    """
    Index tin tức NEU vào Viking Vector DB.
    Dùng add_resource() đúng chuẩn với reason để LLM hiểu ngữ cảnh.
    """
    if not client or not _initialized:
        return
    try:
        result = await client.add_resource(
            path=file_path,
            reason="Tin tức và thông báo chính thức từ Đại học Kinh tế Quốc dân (NEU). "
                   "Dùng để trả lời câu hỏi về sự kiện, thông báo, học bổng của trường.",
            wait=False,   # Không block, index nền
            build_index=True,
            summarize=True,  # Tạo L1 overview để search tốt hơn
        )
        logger.info(f"[Viking] add_resource: {result}")
    except Exception as e:
        logger.warning(f"[Viking] add_resource error: {e}")

async def index_file(file_path: str, reason: str, wait: bool = False, summarize: bool = True):
    """Index bất kỳ file nào vào Viking Vector DB."""
    if not client or not _initialized:
        return
    try:
        await client.add_resource(
            path=file_path,
            reason=reason,
            wait=wait,
            build_index=True,
            summarize=summarize,  # Bật VLM summarization để tạo cấu trúc L0/L1/L2
        )
        logger.info(f"[Viking] Indexed: {file_path}")
    except Exception as e:
        logger.warning(f"[Viking] index_file error ({file_path}): {e}")

# ── Search (Tìm kiếm ngữ nghĩa) ──────────────────────────────────

async def search(query: str, session=None, limit: int = 5, filter: Optional[Dict] = None) -> List[Dict]:
    """
    Tìm kiếm ngữ nghĩa trong Viking Vector DB.
    Trả về list dict với keys: uri, abstract, score, match_reason.
    """
    if not client or not _initialized:
        return []
    try:
        result = await client.search(
            query=query,
            session=session,
            limit=limit,
            score_threshold=0.1,
            filter=filter,
        )
        resources = result.get("resources", []) if isinstance(result, dict) else []
        # Fallback: try attribute access
        if not resources and hasattr(result, "resources"):
            resources = result.resources or []
        logger.info(f"[Viking] Search '{query[:40]}': {len(resources)} hits")
        return resources
    except Exception as e:
        logger.warning(f"[Viking] search error: {e}")
        return []

# ── Session Management (Chat History + Long-term Memory) ─────────

def get_session(discord_id: str):
    """
    Lấy session của sinh viên theo discord_id.
    Session lưu context hội thoại và tự động trích xuất memory khi commit().
    """
    if not client or not _initialized:
        return None
    try:
        return client.session(session_id=discord_id)
    except Exception as e:
        logger.warning(f"[Viking] get_session error: {e}")
        return None

async def add_message_to_session(discord_id: str, role: str, content: str):
    """Thêm tin nhắn vào session của sinh viên (tự học hội thoại)."""
    session = get_session(discord_id)
    if not session:
        return
    try:
        from openviking.message.part import TextPart
        # NOTE: add_message is synchronous in openviking, do NOT await it!
        session.add_message(role=role, parts=[TextPart(text=content)])
    except Exception as e:
        logger.error(f"[Viking] add_message error: {e}")

async def commit_session(discord_id: str):
    """
    Commit session → OpenViking tự động trích xuất long-term memory.
    Gọi sau mỗi turn hội thoại hoàn chỉnh.
    """
    session = get_session(discord_id)
    if not session:
        return
    try:
        await session.commit_async()
        logger.info(f"[Viking] Session committed for {discord_id}")
    except Exception as e:
        logger.error(f"[Viking] commit_session error: {e}")

async def get_session_history(discord_id: str, limit: int = 5) -> str:
    """Retrieve recent chat history from OpenViking session."""
    session = get_session(discord_id)
    if not session:
        return ""
    try:
        msgs = session.messages
        if not msgs:
            return ""
        
        history = []
        # Get last N messages (skip system context if any, keep user/assistant)
        for msg in msgs[-limit:]:
            role = getattr(msg, "role", "unknown")
            if role == "system":
                continue
            
            # parts can be TextPart
            parts = getattr(msg, "parts", [])
            text_content = ""
            for p in parts:
                text_content += getattr(p, "text", str(p))
                
            history.append(f"{role}: {text_content}")
            
        return "\n".join(history)
    except Exception as e:
        logger.error(f"[Viking] get_session_history error: {e}")
        return ""

async def sync_context_to_session(discord_id: str):
    """
    Push LMS and Schedule JSON data into OpenViking session as a system message.
    This fulfills the goal of OpenViking being the core Memory engine.
    """
    session = get_session(discord_id)
    if not session:
        return
        
    lms = read_user_json(discord_id, "lms_data.json") or []
    schedule = read_user_json(discord_id, "schedule.json") or []
    
    context_lines = ["=== NGỮ CẢNH CÁ NHÂN (SYSTEM) ==="]
    
    import time
    now_ts = time.time()
    
    if lms:
        context_lines.append("Deadline LMS:")
        upcoming = [i for i in lms if i.get("due_ts", 0) > now_ts]
        upcoming.sort(key=lambda x: x.get("due_ts", 0))
        for item in upcoming[:5]:
            context_lines.append(f"- {item.get('title')} ({item.get('course')}): Hạn {item.get('due')}")
            
    if schedule:
        context_lines.append("Lịch cá nhân:")
        for ev in schedule:
            context_lines.append(f"- {ev.get('time')}: {ev.get('activity')}")
            
    context_str = "\n".join(context_lines)
    if len(context_lines) > 1:
        try:
            from openviking.message.part import TextPart
            # Inject context into memory
            session.add_message(role="system", parts=[TextPart(text=context_str)])
            logger.info(f"[Viking] Synced context to session for {discord_id}")
        except Exception as e:
            logger.error(f"[Viking] sync_context error: {e}")

# ── Private User Data (File vật lý, không index) ─────────────────

def read_user_json(discord_id: str, filename: str) -> Any:
    """Đọc dữ liệu riêng tư của sinh viên từ file vật lý."""
    path = _user_dir(discord_id) / filename
    if path.exists():
        try:
            return json.loads(path.read_bytes().decode("utf-8"))
        except Exception as e:
            logger.error(f"[Viking] read_user_json error ({filename}): {e}")
    return None

def write_user_json(discord_id: str, filename: str, data: Any):
    """Ghi dữ liệu riêng tư của sinh viên vào file vật lý."""
    path = _user_dir(discord_id) / filename
    try:
        path.write_bytes(json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
        logger.debug(f"[Viking] Saved {filename} for user {discord_id}")
    except Exception as e:
        logger.error(f"[Viking] write_user_json error ({filename}): {e}")

# ── News File Path ────────────────────────────────────────────────

NEWS_JSON_PATH = str(VIKING_DATA_DIR / "news_latest.json")
NEWS_MD_PATH   = str(VIKING_DATA_DIR / "news_summary.md")
