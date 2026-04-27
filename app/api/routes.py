from fastapi import APIRouter
import logging

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/")
def health_check():
    return {
        "status": "NEU Viking Agent is running",
        "docs": "/docs",
        "note": "Đăng nhập LMS qua Discord DM: !login"
    }
