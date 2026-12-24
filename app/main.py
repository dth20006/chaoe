import hashlib
import hmac
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from . import config
from .store import Store
from .worker import Worker

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"

store = Store()
worker = Worker(store)


def _admin_password() -> str:
    pw = (config.ADMIN_PASSWORD or "").strip()
    if pw:
        return pw
    p = config.DATA_DIR / "admin_password.txt"
    if p.exists():
        val = p.read_text(encoding="utf-8").strip()
        if val:
            return val
    pw = secrets.token_urlsafe(9)
    p.write_text(pw, encoding="utf-8")
    return pw


ADMIN_PASSWORD = _admin_password()
TOKEN = hmac.new(ADMIN_PASSWORD.encode(), b"zaka-threads-admin", hashlib.sha256).hexdigest()

ALLOWED_SETTINGS = {
    "threads_username",
    "threads_password",
    "tags",
    "min_delay",
    "max_delay",
    "scan_interval",
    "max_per_hour",
    "max_per_scan",
    "enabled",
    "headless",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.log("info", "Dashboard đã khởi động.")
    worker.start()
    try:
        yield
    finally:
        await worker.stop()


app = FastAPI(title="Threads Auto", lifespan=lifespan)


def require_auth(request: Request):
    tok = request.cookies.get("tadmin") or ""
    if not tok or not secrets.compare_digest(tok, TOKEN):
        raise HTTPException(status_code=401, detail="Chưa đăng nhập")


@app.get("/", response_class=HTMLResponse)
async def index():
    html = (TEMPLATE_DIR / "dashboard.html").read_text(encoding="utf-8")
    return HTMLResponse(html)


@app.post("/api/login")
async def api_login(request: Request):
    try:
        data = await request.json()
    except Exception:
        data = {}
    pw = str((data or {}).get("password", ""))
    if not secrets.compare_digest(pw, ADMIN_PASSWORD):
        raise HTTPException(status_code=401, detail="Sai mật khẩu")
    resp = JSONResponse({"ok": True})
    resp.set_cookie(
        "tadmin", TOKEN, httponly=True, samesite="lax", max_age=60 * 60 * 24 * 30
    )
    return resp


@app.post("/api/logout")
async def api_logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie("tadmin")
    return resp


@app.get("/api/state")
async def api_state(request: Request):
    require_auth(request)
    return {
        "settings": store.get_all(),
        "status": worker.status,
        "last_error": worker.last_error,
        "comments": store.comments_all(),
        "stats": store.stats(),
        "logs": store.logs(limit=150),
    }


@app.post("/api/settings")
async def api_settings(request: Request):
    require_auth(request)
    try:
        data = await request.json()
    except Exception:
        data = {}
    upd = {}
    for k, v in (data or {}).items():
        if k not in ALLOWED_SETTINGS:
            continue
        if k in ("enabled", "headless"):
            upd[k] = "1" if str(v).lower() in ("1", "true", "on", "yes") else "0"
        elif k in ("min_delay", "max_delay", "scan_interval", "max_per_hour", "max_per_scan"):
            try:
                upd[k] = str(max(1, int(float(v))))
            except Exception:
                continue
        else:
            upd[k] = str(v)
    store.set_many(upd)
    store.log("info", "Đã cập nhật cài đặt từ dashboard.")
    return {"ok": True, "settings": store.get_all()}


@app.post("/api/comments")
async def api_comments(request: Request):
    require_auth(request)
    try:
        data = await request.json()
    except Exception:
        data = {}
    text = str((data or {}).get("text", ""))
    n = store.set_comments(text, multiline=(data or {}).get("multiline") is True)
    return {"ok": True, "count": n, "comments": store.comments_all()}


@app.post("/api/otp")
async def api_otp(request: Request):
    require_auth(request)
    try:
        data = await request.json()
    except Exception:
        data = {}
    code = str((data or {}).get("code", "")).strip()
    store.set("pending_otp", code)
    store.log("info", "Đã ghi nhận mã 2FA từ dashboard.")
    return {"ok": True}


@app.get("/api/tail")
async def api_tail(request: Request, since: int = 0):
    require_auth(request)
    return {
        "status": worker.status,
        "last_error": worker.last_error,
        "stats": store.stats(),
        "logs": store.logs(limit=100, since_id=since),
    }
