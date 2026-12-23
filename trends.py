import asyncio
import logging

from . import google_auth, youtube
from .config import get_settings

log = logging.getLogger(__name__)


async def fetch_trends(limit: int = 15) -> list:
    s = get_settings()
    key = s.youtube_api_key or None
    creds = None
    if not key:
        creds = await asyncio.to_thread(google_auth.get_credentials)
        if creds is None:
            return []
    return await asyncio.to_thread(youtube.trending_music, s.region, limit, creds, key)


def format_trends(items: list) -> str:
    if not items:
        return "Trend ma'lumot topilmadi (YOUTUBE_API_KEY bering yoki /connect qiling)."
    lines = [f"🔥 {get_settings().region} bo'yicha trend musiqalar:\n"]
    for i, t in enumerate(items, 1):
        lines.append(f"{i}. {t['title'][:70]} — {t['channel']} ({t['views']:,} ko'rish)\n   https://youtu.be/{t['id']}")
    lines.append(
        "\n⚠️ Bu qo'shiqlar mualliflik huquqi bilan himoyalangan. Ularni yuklab olib ishlatmang. "
        "Shorts'da trend tovushni faqat YouTube ilovasidagi rasmiy «Tovush/Sounds» orqali qo'shing, "
        "yoki original / litsenziyalangan audio ishlating (/audio)."
    )
    return "\n".join(lines)
