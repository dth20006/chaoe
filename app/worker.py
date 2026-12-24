import asyncio
import random
from datetime import datetime, timedelta, timezone

from . import config
from .store import Store
from .threads_bot import ThreadsBot


class Worker:
    def __init__(self, store, data_dir=None):
        self.store = store
        self.data_dir = data_dir or config.DATA_DIR
        self.bot = None
        self.status = "stopped"
        self.last_error = ""
        self._task = None

    def log(self, level, message):
        self.store.log(level, message)

    def start(self):
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.create_task(self._loop())

    async def stop(self):
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self.bot is not None:
            await self.bot.stop()
            self.bot = None
        self.status = "stopped"

    async def _ensure_bot(self):
        s = self.store.get_all()
        headless = s.get("headless", "1") == "1"
        if self.bot is None:
            self.bot = ThreadsBot(self.store, self.data_dir)
            await self.bot.start()
            self.log("info", "Đã khởi động trình duyệt.")
        elif self.bot.headless != headless:
            await self.bot.stop()
            self.bot = ThreadsBot(self.store, self.data_dir)
            await self.bot.start()
            self.log("info", "Đã khởi động lại trình duyệt theo chế độ hiển thị mới.")

    async def _loop(self):
        while True:
            try:
                if self.store.get("enabled") != "1":
                    self.status = "paused"
                    await asyncio.sleep(3)
                    continue
                self.status = "running"
                await self.run_cycle()
                if self.status == "running":
                    self.status = "idle"
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.status = "error"
                self.last_error = str(e)[:300]
                self.log("error", f"Lỗi vòng quét: {str(e)[:200]}")

            try:
                interval = max(30, int(float(self.store.get("scan_interval", "600") or 600)))
            except ValueError:
                interval = 600
            waited = 0
            while waited < interval:
                await asyncio.sleep(min(5, interval - waited))
                waited += 5
                if self.store.get("enabled") != "1":
                    break

    def _hour_count(self):
        since = (
            datetime.now(timezone.utc).astimezone() - timedelta(hours=1)
        ).isoformat(timespec="seconds")
        return self.store.count_commented_since(since)

    async def run_cycle(self):
        s = self.store.get_all()
        await self._ensure_bot()

        ok = await self.bot.ensure_login()
        if not ok:
            self.status = "need_login"
            return

        tags = [t.strip() for t in s.get("tags", "").splitlines() if t.strip()]
        if not tags:
            self.log("warn", "Chưa cấu hình thẻ / từ khoá nào.")
            return

        try:
            max_per_scan = max(1, int(float(s.get("max_per_scan", "3") or 3)))
        except ValueError:
            max_per_scan = 3
        try:
            max_per_hour = max(1, int(float(s.get("max_per_hour", "12") or 12)))
        except ValueError:
            max_per_hour = 12
        try:
            min_delay = max(5, int(float(s.get("min_delay", "60") or 60)))
            max_delay = max(min_delay, int(float(s.get("max_delay", "240") or 240)))
        except ValueError:
            min_delay, max_delay = 60, 240

        my_username = s.get("threads_username", "").strip().lstrip("@").lower()
        done = 0

        for tag in tags:
            if done >= max_per_scan:
                break
            if self._hour_count() >= max_per_hour:
                self.log(
                    "info",
                    f"Đã chạm giới hạn {max_per_hour} bình luận/giờ — tạm dừng tới vòng sau.",
                )
                break

            try:
                links = await self.bot.scan_tag(tag)
            except Exception as e:
                self.log("error", f"Lỗi quét thẻ '{tag}': {str(e)[:200]}")
                continue

            self.log("info", f"Thẻ '{tag}': thấy {len(links)} bài.")
            for url in links:
                if done >= max_per_scan:
                    break
                if self._hour_count() >= max_per_hour:
                    self.log(
                        "info",
                        f"Đã chạm giới hạn {max_per_hour} bình luận/giờ — tạm dừng.",
                    )
                    break

                key = url
                if self.store.post_exists(key):
                    continue

                author = Store.author_from_url(url)
                if my_username and author.lower() == my_username:
                    self.store.add_post(key, url, author, tag, status="skipped")
                    continue

                self.store.add_post(key, url, author, tag)
                comment_text = self.store.next_comment()
                if not comment_text:
                    self.log("warn", "Kho bình luận trống — thêm bình luận trong dashboard trước.")
                    return

                ok_comment, err = await self.bot.comment(url, comment_text)
                if ok_comment:
                    self.store.mark_post(key, "commented", comment_text)
                    self.log("info", f'Đã bình luận {url} -> "{comment_text[:50]}"')
                    done += 1
                else:
                    self.store.mark_post(key, "error", comment_text, err)
                    self.log("error", f"Bình luận thất bại {url}: {err}")

                if done < max_per_scan:
                    delay = random.uniform(min_delay, max_delay)
                    self.log("info", f"Nghỉ {int(delay)} giây trước bình luận tiếp theo...")
                    await asyncio.sleep(delay)
