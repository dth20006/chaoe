"""Chạy một vòng quét duy nhất (dùng cho GitHub Actions / cron / test)."""
import asyncio
import os
from datetime import datetime, timezone

from app.store import Store
from app.worker import Worker

SETTING_ENV = {
    "TA_USERNAME": "threads_username",
    "TA_PASSWORD": "threads_password",
    "TA_TAGS": "tags",
    "TA_MIN_DELAY": "min_delay",
    "TA_MAX_DELAY": "max_delay",
    "TA_MAX_PER_SCAN": "max_per_scan",
    "TA_MAX_PER_HOUR": "max_per_hour",
}


def apply_env(store: Store):
    for env_name, key in SETTING_ENV.items():
        val = os.environ.get(env_name, "").strip()
        if val:
            store.set(key, val)
    comments = os.environ.get("TA_COMMENTS", "").strip()
    if comments:
        store.set_comments(comments.replace("\\n", "\n"))
    store.set("enabled", "1")
    store.set("headless", "1")


def write_summary(store: Store):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    try:
        stats = store.stats()
        logs = store.logs(limit=25)
        now = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        lines = [
            f"## Threads Auto — {now}",
            "",
            f"- Tổng bài đã thấy: **{stats['posts_seen']}**",
            f"- Tổng đã bình luận: **{stats['commented']}**",
            f"- Tổng lỗi: **{stats['errors']}**",
            "",
            "### Log 25 dòng gần nhất",
            "",
            "```",
        ]
        for row in logs:
            lines.append(f"{row['ts']} [{row['level']}] {row['message']}")
        lines.append("```")
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except Exception:
        pass


async def main():
    store = Store()
    apply_env(store)
    worker = Worker(store)
    try:
        await worker.run_cycle()
    finally:
        if worker.bot is not None:
            await worker.bot.save_state()
            await worker.bot.stop()

    if worker.status == "need_login":
        print(
            "[ERROR] Chưa đăng nhập được Threads. "
            "Kiểm tra lại secret TA_SESSION_ID (cookie) hoặc TA_USERNAME + TA_PASSWORD."
        )
        store.log(
            "error",
            "Chưa đăng nhập được Threads — kiểm tra TA_SESSION_ID / TA_COOKIE hoặc tài khoản trong Secrets.",
        )

    write_summary(store)


if __name__ == "__main__":
    asyncio.run(main())
