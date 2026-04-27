import os
import json
import discord
import logging
from datetime import datetime
from discord.ext import commands, tasks

import app.services.viking_storage as vs
from app.graph.rag_workflow import rag_app

logger = logging.getLogger(__name__)

DISCORD_BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN")


class DiscordService:
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        self.bot = commands.Bot(command_prefix="!", intents=intents)
        self._setup_events()

    def _setup_events(self):

        @self.bot.event
        async def on_ready():
            logger.info(f"Discord Bot logged in as {self.bot.user}")
            if not self.refresh_news_task.is_running():
                self.refresh_news_task.start()
            if not self.deadline_alert_task.is_running():
                self.deadline_alert_task.start()

        # ── !ask ─────────────────────────────────────────────────
        @self.bot.command(name="ask")
        async def ask_neu(ctx, *, question: str):
            """Hoi ve lich, deadline, tin tuc, hoc bong, quy che..."""
            logger.info(f"!ask [{ctx.author}]: {question}")
            await ctx.typing()

            discord_id = str(ctx.author.id)
            await vs.add_message_to_session(discord_id, "user", question)

            result = await rag_app.ainvoke({
                "question": question,
                "student_id": discord_id,
                "context_docs": "",
                "source_links": [],
                "answer": ""
            })

            answer = result["answer"]
            links = result.get("source_links", [])

            # Nhúng link trực tiếp vào cuối câu trả lời nếu có link thực sự liên quan
            # (chỉ link từ web search khớp chủ đề — không phải random news)
            if links:
                link_lines = []
                for item in links[:4]:
                    title = item.get("title", "")[:70]
                    url = item.get("url", "")
                    if url:
                        link_lines.append(f"[{title}]({url})")
                if link_lines:
                    answer = answer.rstrip() + "\n\n📎 " + " · ".join(link_lines)

            embed = discord.Embed(
                description=answer,
                color=discord.Color.blue(),
            )
            embed.set_author(name="NEU Viking Agent", icon_url="https://neu.edu.vn/favicon.ico")
            
            from app.graph.rag_workflow import _classify
            if _classify(question) == "news":
                embed.set_footer(text=f"neu.edu.vn • {datetime.now().strftime('%H:%M %d/%m/%Y')}")

            await ctx.reply(embed=embed)


        # ── !news ────────────────────────────────────────────────
        @self.bot.command(name="news")
        async def show_news(ctx):
            """Xem tin tức mới nhất từ neu.edu.vn"""
            from pathlib import Path
            news = []
            p = Path(vs.NEWS_JSON_PATH)
            if p.exists():
                try:
                    news = json.loads(p.read_bytes().decode("utf-8"))
                except Exception:
                    pass

            if not news:
                return await ctx.send("📭 Chưa có tin tức. Bot tự cập nhật mỗi 2 giờ.")

            embed = discord.Embed(
                title="📰 Tin tức mới nhất — NEU",
                color=discord.Color.blue(),
                timestamp=datetime.now()
            )
            for item in news[:8]:
                title = item.get("title", "")[:100]
                link = item.get("link", "")
                embed.add_field(
                    name=f"• {title}",
                    value=f"[Xem →]({link})" if link else "Không có link",
                    inline=False
                )
            embed.set_footer(text=f"Nguồn: neu.edu.vn")
            await ctx.send(embed=embed)

        # ── !deadline ────────────────────────────────────────────
        @self.bot.command(name="deadline")
        async def show_deadline(ctx):
            """Xem toàn bộ deadline LMS với thời gian còn lại"""
            discord_id = str(ctx.author.id)
            lms = vs.read_user_json(discord_id, "lms_data.json") or []

            if not lms:
                return await ctx.send("📭 Chưa có dữ liệu LMS. Dùng `!login` trước nhé!")

            embed = discord.Embed(
                title="🚨 Deadline LMS của bạn",
                color=discord.Color.red(),
                timestamp=datetime.now()
            )
            now_ts = datetime.now().timestamp()
            for item in lms[:10]:
                title = item.get("title", "")[:80]
                course = item.get("course", "")
                due = item.get("due", "?")
                due_ts = item.get("due_ts", 0)

                if due_ts:
                    diff = due_ts - now_ts
                    if diff < 0:
                        label = "⛔ Đã hết hạn"
                    elif diff < 3600:
                        label = f"🔥 Còn {int(diff/60)} phút!"
                    elif diff < 86400:
                        label = f"⚠️ Còn {int(diff/3600)} giờ"
                    else:
                        label = f"✅ Còn {int(diff/86400)} ngày"
                else:
                    label = ""

                embed.add_field(
                    name=f"📌 {title}",
                    value=f"Môn: {course}\nHạn: {due} {label}",
                    inline=False
                )
            await ctx.send(embed=embed)

        # ── !add_event ───────────────────────────────────────────
        @self.bot.command(name="add_event")
        async def add_event(ctx, time: str, *, activity: str):
            """Thêm lịch cá nhân. VD: !add_event 19:00 Họp nhóm"""
            discord_id = str(ctx.author.id)
            schedule = vs.read_user_json(discord_id, "schedule.json") or []
            schedule.append({
                "time": time,
                "activity": activity,
                "added": datetime.now().strftime("%d/%m/%Y")
            })
            vs.write_user_json(discord_id, "schedule.json", schedule)
            await vs.sync_context_to_session(discord_id)
            await ctx.send(f"✅ Đã thêm: **{activity}** lúc `{time}`")

        # ── !schedule ────────────────────────────────────────────
        @self.bot.command(name="schedule")
        async def show_schedule(ctx):
            """Xem lịch trình cá nhân"""
            discord_id = str(ctx.author.id)
            data = vs.read_user_json(discord_id, "schedule.json") or []
            if not data:
                return await ctx.send("📭 Chưa có lịch. Dùng `!add_event` để thêm!")
            embed = discord.Embed(title="📅 Lịch trình cá nhân", color=discord.Color.green())
            for i, ev in enumerate(data, 1):
                embed.add_field(
                    name=f"{i}. `{ev.get('time','?')}`",
                    value=ev.get("activity", ""),
                    inline=False
                )
            await ctx.send(embed=embed)

        # ── !del_event ───────────────────────────────────────────
        @self.bot.command(name="del_event")
        async def del_event(ctx, index: int):
            """Xóa lịch theo số thứ tự. VD: !del_event 1"""
            discord_id = str(ctx.author.id)
            data = vs.read_user_json(discord_id, "schedule.json") or []
            if not data:
                return await ctx.send("📭 Bạn chưa có lịch nào.")
            if index < 1 or index > len(data):
                return await ctx.send(f"❌ Số thứ tự từ 1 đến {len(data)}.")
            removed = data.pop(index - 1)
            vs.write_user_json(discord_id, "schedule.json", data)
            await vs.sync_context_to_session(discord_id)
            await ctx.send(f"🗑️ Đã xóa: **{removed.get('activity')}** lúc `{removed.get('time')}`")

        # ── !login ───────────────────────────────────────────────
        @self.bot.command(name="login")
        async def login_lms(ctx):
            """Đăng nhập LMS để đồng bộ bài tập & deadline"""
            if isinstance(ctx.channel, discord.DMChannel):
                await ctx.reply(
                    "🔐 Nhập tài khoản LMS theo cú pháp:\n"
                    "`user:[mã sinh viên] pass:[mật khẩu]`"
                )
            else:
                try:
                    await ctx.author.send(
                        "🔐 Nhập tài khoản LMS:\n"
                        "`user:[mã sinh viên] pass:[mật khẩu]`\n\n"
                        "⚠️ Không nhắn mật khẩu trên kênh công khai!"
                    )
                    await ctx.message.delete()
                except discord.Forbidden:
                    await ctx.reply("❌ Không gửi được DM. Bật nhận tin nhắn riêng từ server này!")

        # ── !sync ────────────────────────────────────────────────
        @self.bot.command(name="sync")
        async def sync_lms(ctx):
            """Cập nhật lại dữ liệu LMS thủ công"""
            discord_id = str(ctx.author.id)
            creds = vs.read_user_json(discord_id, "credentials.json")
            if not creds or "user" not in creds:
                return await ctx.reply("❌ Chưa đăng nhập LMS. Dùng `!login` trước!")
            await ctx.reply("🔄 Đang đồng bộ...")
            from app.services.neu_real_scraper import neu_real_scraper
            success = await neu_real_scraper.scrape_lms_real(discord_id, creds["user"], creds["pass"])
            if success:
                lms = vs.read_user_json(discord_id, "lms_data.json") or []
                await ctx.reply(f"✅ Xong! Tìm thấy **{len(lms)}** deadline. Dùng `!deadline` để xem.")
            else:
                await ctx.reply("❌ Kết nối LMS thất bại. Kiểm tra tài khoản.")

        # ── !help_neu ────────────────────────────────────────────
        @self.bot.command(name="help_neu")
        async def help_neu(ctx):
            """Xem tất cả lệnh"""
            embed = discord.Embed(
                title="🤖 NEU Viking Agent — Hướng dẫn",
                description="Trợ lý AI cho sinh viên Đại học Kinh tế Quốc dân",
                color=discord.Color.blue()
            )
            cmds = [
                ("`!ask <câu hỏi>`", "Hỏi về lịch, deadline, tin tức, học bổng, quy chế..."),
                ("`!news`", "Tin tức mới nhất từ neu.edu.vn"),
                ("`!deadline`", "Xem deadline LMS (màu cảnh báo theo thời gian còn lại)"),
                ("`!login`", "Kết nối LMS qua DM để đồng bộ bài tập"),
                ("`!sync`", "Cập nhật lại dữ liệu LMS"),
                ("`!add_event <giờ> <hoạt động>`", "Thêm lịch. VD: `!add_event 19:00 Họp nhóm`"),
                ("`!schedule`", "Xem lịch cá nhân"),
                ("`!del_event <số>`", "Xóa lịch theo thứ tự"),
            ]
            for name, desc in cmds:
                embed.add_field(name=name, value=desc, inline=False)
            embed.set_footer(text="Powered by OpenViking • RAG • LMS NEU")
            await ctx.send(embed=embed)

        # ── on_message (DM: nhận credentials) ────────────────────
        @self.bot.event
        async def on_message(message):
            if isinstance(message.channel, discord.DMChannel) and not message.author.bot:
                content = message.content
                if "user:" in content.lower() and "pass:" in content.lower():
                    import re
                    match = re.search(r'user:(\S+)\s+pass:(\S+)', content, re.IGNORECASE)
                    if match:
                        username, password = match.group(1), match.group(2)
                        discord_id = str(message.author.id)

                        await message.channel.send("🚀 Đang kết nối LMS... (10-30 giây)")

                        from app.services.neu_real_scraper import neu_real_scraper
                        success = await neu_real_scraper.scrape_lms_real(discord_id, username, password)

                        if success:
                            vs.write_user_json(discord_id, "credentials.json",
                                               {"user": username, "pass": password})
                            lms = vs.read_user_json(discord_id, "lms_data.json") or []
                            await message.channel.send(
                                f"✅ **Đăng nhập thành công!** Tìm thấy **{len(lms)}** deadline.\n"
                                f"Dùng `!deadline` để xem, hoặc `!ask deadline tuần này` để hỏi AI."
                            )
                        else:
                            await message.channel.send(
                                "❌ **Đăng nhập thất bại.** Kiểm tra tài khoản hoặc LMS bảo trì.\n"
                                "https://lms.neu.edu.vn"
                            )
                        return
                    else:
                        await message.channel.send("❌ Sai cú pháp. Gõ: `user:11201234 pass:MatKhau`")
                        return

            await self.bot.process_commands(message)

    # ── Background Tasks ──────────────────────────────────────────

    async def _send_dm(self, discord_id: str, text: str):
        """Gửi DM đến sinh viên."""
        try:
            user = await self.bot.fetch_user(int(discord_id))
            if user:
                embed = discord.Embed(
                    title="🔔 NEU Viking Agent",
                    description=text,
                    color=discord.Color.orange()
                )
                await user.send(embed=embed)
        except Exception as e:
            logger.warning(f"DM failed for {discord_id}: {e}")

    @tasks.loop(hours=2)
    async def refresh_news_task(self):
        """Cào tin tức NEU và index vào Viking mỗi 2 giờ"""
        logger.info("[Task] Refreshing news from neu.edu.vn...")
        from app.services.neu_real_scraper import neu_real_scraper
        await neu_real_scraper.scrape_public_news()

    @refresh_news_task.before_loop
    async def before_refresh_news(self):
        await self.bot.wait_until_ready()
        from app.services.neu_real_scraper import neu_real_scraper
        await neu_real_scraper.scrape_public_news()

    @tasks.loop(hours=6)
    async def deadline_alert_task(self):
        """Kiểm tra deadline của tất cả user đã login, gửi DM cảnh báo nếu còn < 24h"""
        import glob
        import os
        users_dir = vs.VIKING_DATA_DIR / "users"
        if not users_dir.exists():
            return

        now_ts = datetime.now().timestamp()
        for discord_id in [d.name for d in users_dir.iterdir() if d.is_dir()]:
            creds = vs.read_user_json(discord_id, "credentials.json")
            if not creds:
                continue

            # Auto re-sync LMS
            from app.services.neu_real_scraper import neu_real_scraper
            await neu_real_scraper.scrape_lms_real(discord_id, creds["user"], creds["pass"])

            lms = vs.read_user_json(discord_id, "lms_data.json") or []
            alerts = []
            for item in lms:
                due_ts = item.get("due_ts", 0)
                if not due_ts:
                    continue
                diff_h = (due_ts - now_ts) / 3600
                if 0 < diff_h <= 24:
                    alerts.append(
                        f"⚠️ **{item.get('title')}** ({item.get('course')})\n"
                        f"   Hạn: {item.get('due')} — còn **{diff_h:.0f} giờ**"
                    )

            if alerts:
                msg = f"🚨 **{len(alerts)} deadline sắp đến hạn:**\n\n" + "\n\n".join(alerts)
                await self._send_dm(discord_id, msg)
                logger.info(f"[Alert] Sent {len(alerts)} alerts → {discord_id}")


discord_service = DiscordService()
