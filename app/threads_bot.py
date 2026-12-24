import asyncio
import json
import os
import re
import urllib.parse
from pathlib import Path

from .store import Store


class ThreadsBot:
    """Điều khiển Threads web bằng Chromium (Playwright)."""

    def __init__(self, store, data_dir):
        self.store = store
        self.data_dir = Path(data_dir)
        profile_env = os.environ.get("TA_PROFILE_DIR", "").strip()
        self.user_data_dir = Path(profile_env) if profile_env else (self.data_dir / "browser-profile")
        self.state_file = self.data_dir / "state.json"
        self.user_data_dir.mkdir(parents=True, exist_ok=True)
        self._pw = None
        self.context = None
        self.headless = None

    def log(self, level, message):
        self.store.log(level, message)

    # ---------- vòng đời trình duyệt ----------
    async def start(self):
        if self.context is not None:
            return
        from playwright.async_api import async_playwright

        s = self.store.get_all()
        self.headless = s.get("headless", "1") == "1"
        self._pw = await async_playwright().start()
        self.context = await self._pw.chromium.launch_persistent_context(
            user_data_dir=str(self.user_data_dir),
            headless=self.headless,
            viewport={"width": 1366, "height": 900},
            locale="vi-VN",
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-blink-features=AutomationControlled",
            ],
        )
        await self.context.add_init_script(
            "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});"
        )
        await self._load_state()
        await self._apply_env_cookies()

    async def stop(self):
        try:
            if self.context is not None:
                await self.context.close()
        except Exception:
            pass
        self.context = None
        try:
            if self._pw is not None:
                await self._pw.stop()
        except Exception:
            pass
        self._pw = None

    # ---------- cookie / trạng thái phiên (dùng cho GitHub Actions) ----------
    async def _load_state(self):
        try:
            if not self.state_file.exists():
                return
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            cookies = data.get("cookies") or []
            if cookies:
                await self.context.add_cookies(cookies)
                self.log("info", f"Đã nạp {len(cookies)} cookie phiên từ lần chạy trước.")
        except Exception as e:
            self.log("warn", f"Không nạp được cookie cũ: {str(e)[:120]}")

    async def save_state(self):
        # Khi đã truyền cookie qua biến môi trường (TA_COOKIE / TA_SESSION_ID) thì không ghi ra file
        if os.environ.get("TA_COOKIE") or os.environ.get("TA_SESSION_ID"):
            return
        try:
            cookies = await self.context.cookies()
            self.state_file.write_text(json.dumps({"cookies": cookies}), encoding="utf-8")
            self.log("info", f"Đã lưu {len(cookies)} cookie phiên.")
        except Exception as e:
            self.log("warn", f"Không lưu được cookie: {str(e)[:120]}")

    async def _apply_env_cookies(self):
        raw = os.environ.get("TA_COOKIE", "").strip()
        session = os.environ.get("TA_SESSION_ID", "").strip()
        cookies = []
        if raw.startswith("["):
            try:
                cookies = json.loads(raw)
            except Exception:
                self.log("warn", "TA_COOKIE không đúng định dạng JSON — bỏ qua.")
        elif raw:
            for part in raw.split(";"):
                if "=" not in part:
                    continue
                k, v = part.split("=", 1)
                k, v = k.strip(), v.strip()
                if not k or not v:
                    continue
                for dom in (".threads.com", ".instagram.com"):
                    cookies.append(
                        {
                            "name": k,
                            "value": v,
                            "domain": dom,
                            "path": "/",
                            "secure": True,
                            "httpOnly": False,
                            "sameSite": "Lax",
                        }
                    )
        elif session:
            for dom in (".threads.com", ".instagram.com"):
                cookies.append(
                    {
                        "name": "sessionid",
                        "value": session,
                        "domain": dom,
                        "path": "/",
                        "secure": True,
                        "httpOnly": True,
                        "sameSite": "Lax",
                    }
                )
        if cookies:
            try:
                await self.context.add_cookies(cookies)
                self.log("info", f"Đã nạp {len(cookies)} cookie từ secrets.")
            except Exception as e:
                self.log("warn", f"Lỗi nạp cookie: {str(e)[:150]}")

    async def is_logged_in(self) -> bool:
        try:
            cookies = await self.context.cookies("https://www.threads.com")
        except Exception:
            cookies = []
        return any(
            c.get("name") == "sessionid"
            and c.get("value")
            and len(str(c.get("value"))) > 20
            for c in cookies
        )

    async def verify_session(self):
        """Mở trang chủ Threads để xem phiên còn sống không.
        Trả về True = còn đăng nhập, False = bị đẩy ra trang login, None = không kiểm tra được."""
        page = None
        try:
            page = await self.context.new_page()
            await page.goto(
                "https://www.threads.com/", wait_until="domcontentloaded", timeout=60000
            )
            await page.wait_for_timeout(2500)
            if "/login" in (page.url or "").lower():
                return False
            try:
                if (
                    await page.locator(
                        'input[name="username"], input[name="password"]'
                    ).count()
                    > 0
                ):
                    return False
            except Exception:
                pass
            return True
        except Exception:
            return None
        finally:
            try:
                if page is not None:
                    await page.close()
            except Exception:
                pass

    # ---------- đăng nhập ----------
    async def ensure_login(self) -> bool:
        if await self.is_logged_in():
            alive = await self.verify_session()
            if alive is not False:
                return True
            self.log("warn", "Cookie phiên đã hết hạn — cần đăng nhập lại.")

        s = self.store.get_all()
        username = s.get("threads_username", "").strip().lstrip("@")
        password = s.get("threads_password", "")
        if not username or not password:
            self.log("warn", "Chưa nhập tài khoản Threads (username / password) trong dashboard.")
            return False

        page = await self.context.new_page()
        try:
            self.log("info", "Đang đăng nhập Threads...")
            await page.goto(
                "https://www.threads.com/login",
                wait_until="domcontentloaded",
                timeout=60000,
            )
            await page.wait_for_timeout(2500)

            user_box = page.locator(
                'input[name="username"], input[autocomplete="username"], input[type="text"]'
            ).first
            await user_box.wait_for(timeout=30000)
            await user_box.fill(username)

            pw_box = page.locator('input[name="password"], input[type="password"]').first
            await pw_box.wait_for(timeout=20000)
            await pw_box.fill(password)
            await pw_box.press("Enter")
            await page.wait_for_timeout(6000)

            await self._dismiss_dialogs(page)

            if await self.is_logged_in():
                self.log("info", "Đăng nhập Threads thành công.")
                return True

            if await self._needs_2fa(page):
                self.log("warn", "Threads yêu cầu mã xác minh 2FA — nhập mã trong dashboard (ô 2FA).")
                self.store.set("pending_otp", "")
                code = await self._wait_for_otp(timeout=900)
                if code:
                    await self._submit_otp(page, code)
                    await page.wait_for_timeout(5000)
                    await self._dismiss_dialogs(page)
                    if await self.is_logged_in():
                        self.log("info", "Đăng nhập 2FA thành công.")
                        return True

            await self._log_login_diagnostic(page)
            self.log(
                "error",
                "Đăng nhập Threads thất bại. Kiểm tra tài khoản/mật khẩu, hoặc tắt headless để xem màn hình.",
            )
            return False
        except Exception as e:
            self.log("error", f"Lỗi đăng nhập: {str(e)[:200]}")
            return False
        finally:
            try:
                await page.close()
            except Exception:
                pass

    async def _log_login_diagnostic(self, page):
        """Log only a fixed category, never page text, credentials, or session values."""
        try:
            body = (await page.inner_text("body", timeout=3000))[:10000].casefold()
            if any(word in body for word in (
                "incorrect password", "wrong password", "password you entered is incorrect",
                "mật khẩu không đúng", "mật khẩu không chính xác",
            )):
                category = "Trang đăng nhập có thông báo mật khẩu không đúng."
            elif any(word in body for word in (
                "captcha", "verify you're human", "confirm you're human",
                "access denied", "unusual activity", "suspicious activity",
                "verify your identity", "confirm your identity", "xác minh danh tính",
                "hoạt động đáng ngờ", "kiểm tra bảo mật",
            )):
                category = "Trang hiển thị yêu cầu kiểm tra bảo mật hoặc hạn chế truy cập."
            elif any(word in body for word in (
                "try again later", "too many attempts", "rate limit", "thử lại sau",
                "quá nhiều lần thử",
            )):
                category = "Trang yêu cầu thử lại sau hoặc giới hạn số lần thử."
            elif any(word in body for word in (
                "two-factor authentication", "security code", "verification code",
                "xác thực hai yếu tố", "mã bảo mật", "mã xác minh",
            )):
                category = "Trang hiển thị bước xác minh; chưa xác nhận được đăng nhập."
            elif await page.locator('input[type="password"]').first.is_visible():
                category = "Trang vẫn hiển thị biểu mẫu đăng nhập; chưa xác nhận được phiên."
            else:
                category = "Không nhận diện được thông báo lỗi; chưa xác nhận được phiên."
        except Exception:
            category = "Không đọc được trạng thái trang đăng nhập."
        self.log("warn", "Chẩn đoán đăng nhập: " + category)

    async def _dismiss_dialogs(self, page):
        for txt in ("Not now", "Not Now", "Không phải bây giờ", "Để sau", "Skip"):
            loc = page.locator(
                f'div[role="button"]:has-text("{txt}"), button:has-text("{txt}")'
            )
            try:
                if await loc.count() > 0:
                    await loc.first.click(timeout=2500)
                    await page.wait_for_timeout(800)
            except Exception:
                pass

    async def _needs_2fa(self, page) -> bool:
        sels = (
            'input[name="verificationCode"]',
            'input[autocomplete="one-time-code"]',
            'input[name="code"]',
            'input[type="tel"]',
        )
        for sel in sels:
            try:
                if await page.locator(sel).count() > 0:
                    return True
            except Exception:
                pass
        try:
            txt = (await page.inner_text("body"))[:5000].lower()
            for kw in ("two-factor", "xác minh", "verification", "security code", "mã bảo mật"):
                if kw in txt:
                    return True
        except Exception:
            pass
        return False

    async def _wait_for_otp(self, timeout=900) -> str:
        totp_secret = os.environ.get("TA_TOTP_SECRET", "").strip().replace(" ", "")
        waited = 0
        while waited < timeout:
            code = (self.store.get("pending_otp", "") or "").strip()
            if code:
                return code
            if totp_secret:
                try:
                    import pyotp

                    code = pyotp.TOTP(totp_secret).now()
                    if code:
                        self.log("info", "Đã tạo mã 2FA từ TA_TOTP_SECRET.")
                        return code
                except Exception as e:
                    self.log("warn", f"Không tạo được mã TOTP: {str(e)[:120]}")
                    totp_secret = ""
            await asyncio.sleep(3)
            waited += 3
        return ""

    async def _submit_otp(self, page, code: str):
        for sel in (
            'input[name="verificationCode"]',
            'input[autocomplete="one-time-code"]',
            'input[name="code"]',
            'input[type="tel"]',
        ):
            loc = page.locator(sel)
            try:
                if await loc.count() > 0:
                    await loc.first.fill(code)
                    await loc.first.press("Enter")
                    return
            except Exception:
                pass

    # ---------- quét theo thẻ ----------
    @staticmethod
    def build_search_url(tag: str):
        t = (tag or "").strip()
        if not t:
            return None
        if " " in t:
            q = t.lstrip("#").strip()
        elif t.startswith("#"):
            q = t
        else:
            q = "#" + t
        return (
            "https://www.threads.com/search?q="
            + urllib.parse.quote(q)
            + "&serp_type=default"
        )

    async def scan_tag(self, tag: str):
        url = self.build_search_url(tag)
        if not url:
            return []
        page = await self.context.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(4000)
            for _ in range(3):
                await page.mouse.wheel(0, 2400)
                await page.wait_for_timeout(1500)
            links = await page.eval_on_selector_all(
                'a[href*="/post/"]', "els => els.map(e => e.href)"
            )
        finally:
            try:
                await page.close()
            except Exception:
                pass

        out, seen = [], set()
        for link in links:
            key = Store.normalize_post_url(link)
            if "/post/" not in key or key in seen:
                continue
            seen.add(key)
            out.append(key)
        return out

    # ---------- bình luận ----------
    async def comment(self, url: str, text: str):
        page = await self.context.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(3500)

            box = page.locator('div[role="textbox"][contenteditable="true"]').first
            if await box.count() == 0:
                reply_clicked = False
                for sel in (
                    'div[role="button"]:has-text("Reply")',
                    'div[role="button"]:has-text("Trả lời")',
                    'button:has-text("Reply")',
                    'button:has-text("Trả lời")',
                ):
                    loc = page.locator(sel)
                    n = await loc.count()
                    for i in range(n):
                        b = loc.nth(i)
                        try:
                            if await b.is_visible():
                                await b.click(timeout=4000)
                                reply_clicked = True
                                break
                        except Exception:
                            continue
                    if reply_clicked:
                        break
                if not reply_clicked:
                    try:
                        await page.get_by_role(
                            "button", name=re.compile("Reply|Trả lời", re.I)
                        ).first.click(timeout=4000)
                    except Exception:
                        pass
                await page.wait_for_timeout(1500)
                box = page.locator('div[role="textbox"][contenteditable="true"]').first

            await box.wait_for(timeout=15000)
            await box.click()
            await page.wait_for_timeout(400)
            await page.keyboard.type(text, delay=22)
            await page.wait_for_timeout(900)

            posted = False
            for sel in (
                'div[role="button"]:has-text("Post")',
                'button:has-text("Post")',
                'div[role="button"]:has-text("Đăng")',
                'button:has-text("Đăng")',
            ):
                loc = page.locator(sel)
                n = await loc.count()
                for i in range(n):
                    b = loc.nth(i)
                    try:
                        if await b.is_visible():
                            await b.click(timeout=4000)
                            posted = True
                            break
                    except Exception:
                        continue
                if posted:
                    break
            if not posted:
                await page.keyboard.press("Control+Enter")

            await page.wait_for_timeout(4500)

            ok = False
            try:
                ok = await page.get_by_text(text[:40], exact=False).count() > 0
            except Exception:
                pass
            return ok, None
        except Exception as e:
            return False, str(e)[:300]
        finally:
            try:
                await page.close()
            except Exception:
                pass
