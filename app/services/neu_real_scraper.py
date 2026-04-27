import logging
import asyncio
import json
import re
import requests
import urllib3
from bs4 import BeautifulSoup
from datetime import datetime
from pathlib import Path

import app.services.viking_storage as vs

logger = logging.getLogger(__name__)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}
_SKIP_TITLES = {
    "tin tức mới nhất", "trang chủ", "liên hệ", "giới thiệu", "english",
    "đào tạo", "nghiên cứu khoa học", "hợp tác quốc tế", "sinh viên",
    "tuyển dụng", "thư viện", "cổng thông tin", "lms", "portal",
    "thông báo khoa học - công nghệ", "hướng dẫn - quy trình - biểu mẫu",
}


def _fetch_page_content(url: str, max_chars: int = 2000) -> str:
    """Fetch và trích nội dung văn bản từ một trang neu.edu.vn."""
    try:
        r = requests.get(url, headers=HEADERS, verify=False, timeout=12)
        r.encoding = r.apparent_encoding or "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")

        # Loại bỏ nav, footer, sidebar
        for tag in soup.select("nav, footer, header, .sidebar, script, style, .menu, .navigation"):
            tag.decompose()

        # Tìm body chính của bài viết
        content_el = (
            soup.select_one(".entry-content")
            or soup.select_one(".post-content")
            or soup.select_one("article")
            or soup.select_one(".content-area")
            or soup.select_one("#content")
            or soup.select_one("main")
        )
        if content_el:
            text = content_el.get_text(separator="\n", strip=True)
        else:
            text = soup.get_text(separator="\n", strip=True)

        # Loại bỏ dòng trống thừa
        lines = [l.strip() for l in text.splitlines() if len(l.strip()) > 10]
        return "\n".join(lines)[:max_chars]
    except Exception as ex:
        logger.debug(f"[Scraper] fetch {url}: {ex}")
        return ""


def _fetch_news_list() -> list:
    """Cào danh sách bài viết từ homepage + các trang chuyên mục."""
    seen_links = set()
    news = []

    pages_to_scrape = [
        "https://neu.edu.vn/",
        "https://neu.edu.vn/tin-tuc/",
        "https://neu.edu.vn/thong-bao/",
        "https://neu.edu.vn/su-kien/",
        "https://neu.edu.vn/dao-tao/",
    ]

    for page_url in pages_to_scrape:
        try:
            r = requests.get(page_url, headers=HEADERS, verify=False, timeout=15)
            r.encoding = r.apparent_encoding or "utf-8"
            soup = BeautifulSoup(r.text, "html.parser")

            for sel in ["h2 a", "h3 a", "h4 a", ".item-title a", ".news-title a",
                        ".post-title a", ".article-title a", ".entry-title a",
                        "a[href*='/thong-bao']", "a[href*='/su-kien']", "a[href*='/tin-tuc']",
                        "a[href*='/dao-tao']", "a[href*='/hoc-bong']"]:
                for a in soup.select(sel):
                    title = a.get_text(strip=True).replace('\xa0', ' ').strip()
                    href = a.get("href", "").strip()

                    if not title or len(title) < 15 or title.lower() in _SKIP_TITLES:
                        continue
                    if not href or href in seen_links:
                        continue
                    if href.startswith("#") or "javascript:" in href:
                        continue

                    if not href.startswith("http"):
                        href = "https://neu.edu.vn" + href
                    if "neu.edu.vn" not in href:
                        continue

                    seen_links.add(href)
                    news.append({
                        "title": title,
                        "link": href,
                        "content": "",  # Sẽ fetch sau
                        "scraped_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    })
        except Exception as ex:
            logger.debug(f"[Scraper] page {page_url}: {ex}")

    logger.info(f"[News] neu.edu.vn total: {len(news)} unique items from {len(pages_to_scrape)} pages")
    return news[:40]


def _enrich_with_content(news: list, max_articles: int = 15) -> list:
    """Fetch nội dung cho N bài đầu tiên (tránh quá nhiều request)."""
    enriched = 0
    for item in news:
        if enriched >= max_articles:
            break
        if not item.get("link"):
            continue
        content = _fetch_page_content(item["link"], max_chars=1500)
        if content:
            item["content"] = content
            enriched += 1
    logger.info(f"[News] Fetched content for {enriched} articles")
    return news


class NEURealScraper:

    # ── LMS ───────────────────────────────────────────────────────

    async def scrape_lms_real(self, discord_id: str, username: str, password: str) -> bool:
        """
        Đăng nhập LMS Moodle, lấy calendar events qua API.
        Lưu vào file vật lý của user (không index vào Vector DB).
        """
        def _fetch():
            session = requests.Session()
            session.headers.update(HEADERS)

            r = session.get("https://lms.neu.edu.vn/login/index.php", timeout=15, verify=False)
            soup = BeautifulSoup(r.text, "html.parser")
            token_input = soup.find("input", {"name": "logintoken"})
            logintoken = token_input["value"] if token_input else ""

            resp = session.post(
                "https://lms.neu.edu.vn/login/index.php",
                data={"username": username, "password": password, "logintoken": logintoken},
                timeout=15, verify=False, allow_redirects=True
            )

            if "login/index.php" in resp.url:
                logger.warning(f"[LMS] Login failed for {username}")
                return None

            # Calendar API (Moodle AJAX)
            payload = [{"index": 0, "methodname": "core_calendar_get_action_events_by_timesort",
                        "args": {"limitnum": 30, "limittononsuspendedevents": True}}]
            api_resp = session.post(
                "https://lms.neu.edu.vn/lib/ajax/service.php",
                json=payload, timeout=15, verify=False
            )

            deadlines = []
            api_ok = False
            try:
                data = api_resp.json()
                events = data[0].get("data", {}).get("events", []) if data else []
                if events:
                    api_ok = True
                    for ev in events:
                        ts = ev.get("timesort", 0)
                        due = datetime.fromtimestamp(ts).strftime("%d/%m/%Y %H:%M") if ts else "Khong ro"
                        deadlines.append({
                            "title": ev.get("name", ""),
                            "course": ev.get("course", {}).get("fullname", ""),
                            "due": due,
                            "due_ts": ts,
                            "url": ev.get("url", ""),
                        })
            except Exception:
                pass

            if not api_ok:
                dash = session.get("https://lms.neu.edu.vn/my/", timeout=15, verify=False)
                soup2 = BeautifulSoup(dash.text, "html.parser")
                for item in soup2.select(".event-list-item, .calendarwrapper .event"):
                    title_el = item.select_one(".name, .event-name-container")
                    date_el = item.select_one(".date, .col-md-5")
                    if title_el:
                        deadlines.append({
                            "title": title_el.get_text(strip=True),
                            "course": "",
                            "due": date_el.get_text(strip=True) if date_el else "Khong ro",
                            "due_ts": 0,
                            "url": "",
                        })
            return deadlines

        try:
            result = await asyncio.to_thread(_fetch)
        except Exception as ex:
            logger.error(f"[LMS] Error: {ex}")
            return False

        if result is None:
            return False

        vs.write_user_json(discord_id, "lms_data.json", result)
        await vs.sync_context_to_session(discord_id)
        logger.info(f"[LMS] Synced {len(result)} events for {discord_id}")
        return True

    # ── NEWS ──────────────────────────────────────────────────────

    async def scrape_public_news(self):
        """
        Cào tin tức từ neu.edu.vn:
          1. Scrape danh sách bài từ homepage + các chuyên mục
          2. Fetch nội dung bài viết (15 bài gần nhất)
          3. Index vào Viking Vector DB
        """
        try:
            news = await asyncio.to_thread(_fetch_news_list)
            news = await asyncio.to_thread(_enrich_with_content, news, 15)
        except Exception as ex:
            logger.warning(f"[News] Fetch failed: {ex}")
            return

        if not news:
            logger.warning("[News] No news retrieved.")
            return

        # Ghi JSON (bao gồm content)
        json_path = Path(vs.NEWS_JSON_PATH)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_bytes(
            json.dumps(news, ensure_ascii=False, indent=2).encode("utf-8")
        )

        # Ghi Markdown — gộp tiêu đề + nội dung để index tốt hơn
        ts = datetime.now().strftime("%d/%m/%Y %H:%M")
        md_lines = [f"# Tin tuc NEU cap nhat {ts}\n"]
        for item in news:
            md_lines.append(f"## {item['title']}")
            md_lines.append(f"Link: {item['link']}")
            if item.get("content"):
                md_lines.append(item["content"][:800])
            md_lines.append("")
        md_path = Path(vs.NEWS_MD_PATH)
        md_path.write_bytes("\n".join(md_lines).encode("utf-8"))

        # Index vào Viking (Tận dụng cấu trúc L0/L1/L2)
        await vs.index_file(
            file_path=vs.NEWS_MD_PATH,
            reason="Tin tuc, su kien, thong bao chinh thuc tu Dai hoc Kinh te Quoc dan NEU. "
                   "Bao gom hoc bong, lich su kien, chuong trinh dao tao, E-learning.",
            wait=False,
            summarize=True,  # Bật VLM summarization để OpenViking tạo L0/L1/L2 chunks
        )
        await vs.index_file(
            file_path=vs.NEWS_JSON_PATH,
            reason="Danh sach bai viet NEU voi tieu de, link va noi dung tom tat.",
            wait=False,
            summarize=True,
        )

        logger.info(f"[News] Indexed {len(news)} items (with content) into Viking Vector DB.")


# Hàm tiện ích: fetch nội dung 1 URL bất kỳ từ neu.edu.vn (dùng cho RAG web search)
async def fetch_neu_url(url: str, max_chars: int = 2000) -> str:
    """Async wrapper cho _fetch_page_content."""
    return await asyncio.to_thread(_fetch_page_content, url, max_chars)


neu_real_scraper = NEURealScraper()
