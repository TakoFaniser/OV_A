import os
import asyncio
import logging
import random
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

load_dotenv()
logger = logging.getLogger(__name__)

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

# Danh sách model chia thành 2 nhóm — rotate để tránh limit cùng 1 model
MODEL_FALLBACK_LIST = [
    # Nhóm 1 — dùng trước
    "google/gemma-4-26b-a4b-it:free",
    "nvidia/nemotron-3-nano-30b-a3b:free",
    "microsoft/phi-4-reasoning-plus:free",
    "qwen/qwen3-8b:free",
    "meta-llama/llama-4-scout:free",
    # Nhóm 2 — fallback
    "nvidia/nemotron-3-super-120b-a12b:free",
    "qwen/qwen3-14b:free",
    "mistralai/mistral-small-3.2-24b-instruct:free",
    "meta-llama/llama-4-maverick:free",
    "inclusionai/ling-2.6-flash:free",
    "minimax/minimax-m2.5:free",
    "google/gemma-3-4b-it:free",
    "google/gemma-3-27b-it:free",
]

# Track models bị 429 trong session này (reset khi restart)
_rate_limited: set = set()


def make_llm(model: str, max_tokens: int = 800) -> ChatOpenAI:
    return ChatOpenAI(
        model=model,
        openai_api_key=OPENROUTER_API_KEY,
        openai_api_base=OPENROUTER_BASE_URL,
        temperature=0.1,
        max_tokens=max_tokens,
    )


async def invoke_with_fallback(prompt_value, max_tokens: int = 800) -> str:
    """
    Thử lần lượt từng model, bỏ qua 429/404/402.
    Các model bị 429 sẽ được bỏ qua cho đến khi reset.
    """
    # Shuffle nhẹ để phân tán load
    primary = [m for m in MODEL_FALLBACK_LIST[:5] if m not in _rate_limited]
    fallback = [m for m in MODEL_FALLBACK_LIST[5:] if m not in _rate_limited]
    order = primary + fallback

    if not order:
        # Tất cả bị limit → thử lại tất cả
        _rate_limited.clear()
        order = MODEL_FALLBACK_LIST[:]
        logger.warning("[AIService] All models rate-limited, clearing cache and retrying")

    for model in order:
        try:
            llm = make_llm(model, max_tokens)
            result = await llm.ainvoke(prompt_value)
            logger.info("[AIService] OK: %s", model)
            return result.content
        except Exception as e:
            err = str(e)
            is_rate_limit = any(c in err for c in ["429", "rate", "Rate limit"])
            is_skip = any(c in err for c in ["404", "402", "not a valid", "No endpoints", "spend limit"])

            if is_rate_limit:
                _rate_limited.add(model)
                logger.warning("[AIService] 429 %s — added to skip list", model)
                continue
            elif is_skip:
                logger.warning("[AIService] skip %s (%s)", model, err[:60])
                continue
            else:
                logger.error("[AIService] fatal %s: %s", model, err[:120])
                raise

    return "He thong AI dang qua tai (rate limit). Vui long thu lai sau 1-2 phut."


class AIService:
    pass


ai_service = AIService()
