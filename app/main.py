import logging
import os
import sys
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI
from app.api.routes import router
import app.services.viking_storage as vs
from app.services.discord_service import discord_service, DISCORD_BOT_TOKEN

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(
            stream=open(sys.stdout.fileno(), mode='w', encoding='utf-8', buffering=1)
        )
    ]
)
logger = logging.getLogger(__name__)


def _remove_stale_locks():
    """Xóa RocksDB LOCK file còn sót từ lần chạy trước. Chỉ xóa file, không kill tiến trình."""
    patterns = [
        root_dir / "viking_data" / "vectordb" / "context" / "store" / "LOCK",
        root_dir / "viking_data" / "vectordb" / "chunk" / "store" / "LOCK",
    ]
    for lock in patterns:
        if lock.exists():
            try:
                lock.unlink()
                logger.info(f"Removed stale LOCK: {lock.name}")
            except Exception as e:
                logger.warning(f"Could not remove LOCK: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── STARTUP ──────────────────────────────────────────────────
    # 1. Khởi tạo OpenViking (AsyncOpenViking — đúng chuẩn)
    ok = await vs.initialize()
    if ok:
        logger.info("✅ OpenViking AsyncOpenViking ready.")
    else:
        logger.warning("⚠️  OpenViking init failed — running without Vector Search.")

    # 2. Khởi động Discord Bot
    if DISCORD_BOT_TOKEN:
        asyncio.create_task(discord_service.bot.start(DISCORD_BOT_TOKEN))
        logger.info("✅ Discord Bot started.")
    else:
        logger.warning("⚠️  DISCORD_BOT_TOKEN not set.")

    yield

    # ── SHUTDOWN ─────────────────────────────────────────────────
    logger.info("NEU Viking Agent shutting down.")
    if vs.client:
        try:
            await vs.client.close()
        except Exception:
            pass


app = FastAPI(
    title="NEU Viking Agent",
    description="AI Agent hỗ trợ sinh viên NEU — RAG + OpenViking + Discord Bot",
    version="2.0.0",
    lifespan=lifespan
)

app.include_router(router)


if __name__ == "__main__":
    import uvicorn
    _remove_stale_locks()
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")
