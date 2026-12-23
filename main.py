import asyncio
import hmac
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from telegram import Update

from . import google_auth
from .bot import COMMANDS, build_application, send_ideas, send_stats
from .config import get_settings
from .db import adel, aget, aset, init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# MUHIM: httpx URL'ni (ichida bot tokeni bor) loglamasligi uchun
for noisy in ("httpx", "httpcore"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    await asyncio.to_thread(init_db)
    ptb = build_application()
    await ptb.initialize()
    await ptb.start()
    if s.base_url:
        await ptb.bot.set_webhook(
            url=f"{s.base_url}/telegram/webhook",
            secret_token=s.webhook_secret,
            allowed_updates=["message", "callback_query"],
        )
        await ptb.bot.set_my_commands(COMMANDS)
    else:
        log.warning("BASE_URL yo'q — webhook o'rnatilmadi")
    app.state.ptb = ptb
    yield
    await ptb.stop()
    await ptb.shutdown()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def _eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


@app.get("/")
@app.get("/healthz")
async def health():
    return PlainTextResponse("ok")


@app.post("/telegram/webhook")
async def telegram_webhook(request: Request, x_telegram_bot_api_secret_token: str = Header(default="")):
    if not _eq(x_telegram_bot_api_secret_token, get_settings().webhook_secret):
        raise HTTPException(status_code=403)
    ptb = request.app.state.ptb
    update = Update.de_json(await request.json(), ptb.bot)
    await ptb.update_queue.put(update)  # tez javob, ishlov fonda
    return {"ok": True}


@app.get("/oauth/callback", response_class=HTMLResponse)
async def oauth_callback(request: Request, state: str = "", code: str = "", error: str = ""):
    ptb = request.app.state.ptb
    owner = get_settings().owner_id
    if error or not code:
        await ptb.bot.send_message(owner, f"❌ Google ulanishi bekor qilindi ({error or 'kod yo‘q'}).")
        return HTMLResponse("<h3>Bekor qilindi</h3>", status_code=400)
    try:
        await asyncio.to_thread(google_auth.finish_auth, state, code)
    except Exception as e:
        log.exception("OAuth xato")
        await ptb.bot.send_message(owner, f"❌ Ulanish xatosi: {str(e)[:300]}")
        return HTMLResponse("<h3>Xato. Telegram'ga qayting va /connect ni qayta bajaring.</h3>", status_code=400)
    await ptb.bot.send_message(owner, "✅ Google akkaunt ulandi! /status bilan tekshiring.")
    return HTMLResponse("<h3>✅ Ulandi! Telegram'ga qaytishingiz mumkin.</h3>")


async def _daily(ptb):
    s = get_settings()
    today = datetime.now(ZoneInfo(s.timezone)).strftime("%Y-%m-%d")
    key = f"daily:{today}"
    if await aget(key):
        return
    await aset(key, "1")
    try:
        await send_ideas(ptb.bot, s.owner_id)
    except Exception as e:
        await adel(key)
        log.exception("daily xato")
        await ptb.bot.send_message(s.owner_id, f"❌ Kunlik g'oyalar xatosi: {str(e)[:300]}")


@app.post("/cron/daily", status_code=202)
async def cron_daily(request: Request, bg: BackgroundTasks, x_cron_secret: str = Header(default="")):
    if not _eq(x_cron_secret, get_settings().cron_secret):
        raise HTTPException(status_code=403)
    bg.add_task(_daily, request.app.state.ptb)
    return {"accepted": True}


@app.post("/cron/stats", status_code=202)
async def cron_stats(request: Request, bg: BackgroundTasks, x_cron_secret: str = Header(default="")):
    if not _eq(x_cron_secret, get_settings().cron_secret):
        raise HTTPException(status_code=403)
    ptb = request.app.state.ptb
    bg.add_task(send_stats, ptb.bot, get_settings().owner_id)
    return {"accepted": True}
