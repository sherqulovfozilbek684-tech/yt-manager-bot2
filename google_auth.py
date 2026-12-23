"""Xavfiy Google OAuth 2.0 (Web flow + PKCE + state). Faqat refresh token saqlanadi, shifrlangan holda."""
import json
import os
import secrets
import time
from typing import Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow

from .config import get_settings
from .crypto import decrypt, encrypt
from .db import kv_delete, kv_get, kv_set

# Google qo'shimcha scope qaytarsa oauthlib xato bermasligi uchun
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")

# Minimal ruxsatlar: video yuklash + statistikani o'qish
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
REDIRECT_PATH = "/oauth/callback"
TOKEN_KEY = "google_refresh_token"
STATE_TTL = 600  # 10 daqiqa


def _client_config() -> dict:
    s = get_settings()
    return {
        "web": {
            "client_id": s.google_client_id,
            "client_secret": s.google_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [s.base_url + REDIRECT_PATH],
        }
    }


def _flow(state: str, verifier: str) -> Flow:
    flow = Flow.from_client_config(
        _client_config(),
        scopes=SCOPES,
        state=state,
        code_verifier=verifier,
        autogenerate_code_verifier=False,
    )
    flow.redirect_uri = get_settings().base_url + REDIRECT_PATH
    return flow


def create_auth_url() -> str:
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    flow = _flow(state, verifier)
    url, _ = flow.authorization_url(access_type="offline", prompt="consent")
    kv_set(f"oauth:{state}", json.dumps({"verifier": verifier, "exp": time.time() + STATE_TTL}))
    return url


def finish_auth(state: str, code: str) -> None:
    raw = kv_get(f"oauth:{state}") if state else None
    if not raw:
        raise ValueError("Noma'lum yoki ishlatilgan state")
    kv_delete(f"oauth:{state}")
    data = json.loads(raw)
    if time.time() > data["exp"]:
        raise ValueError("Ulanish havolasi eskirgan, /connect ni qayta yuboring")
    flow = _flow(state, data["verifier"])
    flow.fetch_token(code=code)
    refresh = flow.credentials.refresh_token
    if not refresh:
        raise ValueError("Refresh token berilmadi. Google akkaunt ruxsatlarini olib tashlab, qayta ulang")
    kv_set(TOKEN_KEY, encrypt(refresh))


def is_connected() -> bool:
    return kv_get(TOKEN_KEY) is not None


def disconnect() -> None:
    kv_delete(TOKEN_KEY)


def get_credentials() -> Optional[Credentials]:
    enc = kv_get(TOKEN_KEY)
    if not enc:
        return None
    s = get_settings()
    creds = Credentials(
        token=None,
        refresh_token=decrypt(enc),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=s.google_client_id,
        client_secret=s.google_client_secret,
        scopes=SCOPES,
    )
    creds.refresh(Request())
    return creds
