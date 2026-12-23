import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()


def _req(name: str) -> str:
    v = os.getenv(name, "").strip()
    if not v:
        raise RuntimeError(f"Muhit o'zgaruvchisi topilmadi: {name}")
    return v


def _opt(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip() or default


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    webhook_secret: str
    owner_id: int
    base_url: str
    google_client_id: str
    google_client_secret: str
    gemini_api_key: str
    gemini_model: str
    youtube_api_key: str
    database_url: str
    encryption_key: str
    cron_secret: str
    niche: str
    language: str
    region: str
    privacy: str
    category_id: str
    timezone: str


@lru_cache
def get_settings() -> Settings:
    privacy = _opt("DEFAULT_PRIVACY", "private").lower()
    if privacy not in {"private", "unlisted", "public"}:
        privacy = "private"
    return Settings(
        telegram_bot_token=_req("TELEGRAM_BOT_TOKEN"),
        webhook_secret=_req("TELEGRAM_WEBHOOK_SECRET"),
        owner_id=int(_req("OWNER_TELEGRAM_ID")),
        base_url=(_opt("BASE_URL") or _opt("RENDER_EXTERNAL_URL")).rstrip("/"),
        google_client_id=_req("GOOGLE_CLIENT_ID"),
        google_client_secret=_req("GOOGLE_CLIENT_SECRET"),
        gemini_api_key=_req("GEMINI_API_KEY"),
        gemini_model=_opt("GEMINI_MODEL", "gemini-2.5-flash"),
        youtube_api_key=_opt("YOUTUBE_API_KEY"),
        database_url=_opt("DATABASE_URL", "sqlite:///local.db"),
        encryption_key=_req("TOKEN_ENCRYPTION_KEY"),
        cron_secret=_req("CRON_SECRET"),
        niche=_opt("CHANNEL_NICHE", "trend musiqa va YouTube Shorts"),
        language=_opt("CONTENT_LANGUAGE", "o'zbek"),
        region=_opt("TREND_REGION", "UZ").upper(),
        privacy=privacy,
        category_id=_opt("YT_CATEGORY_ID", "10"),
        timezone=_opt("TIMEZONE", "Asia/Tashkent"),
    )
