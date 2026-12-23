"""Google Gemini (bepul tarif) orqali g'oya, ssenariy va metadata generatsiyasi."""
import asyncio
import json
import re

import httpx

from .config import get_settings

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

SYSTEM = (
    "Sen YouTube Shorts va trend musiqa yo'nalishidagi tajribali kontent strateg va montajchisan. "
    "Kanal yo'nalishi: {niche}.\n"
    "QOIDALAR:\n"
    "- Matnlar {lang} tilida bo'lsin (hashtag va teglar bundan mustasno).\n"
    "- Faqat to'g'ri JSON qaytar, boshqa matn yoki markdown yo'q.\n"
    "- AUDIO: faqat (a) original, o'zi yaratgan; (b) litsenziyalangan (YouTube Audio Library, "
    "pullik/bepul litsenziyali kutubxona, CC-BY — muallifni ko'rsatib); (c) YouTube Shorts ilovasidagi "
    "rasmiy Tovush kutubxonasi. Mualliflik huquqi bilan himoyalangan qo'shiqni yuklab olib "
    "ishlatishni HECH QACHON tavsiya qilma.\n"
    "- Clickbait, yolg'on va'da, boshqalar kontentini ko'chirish, nafrat yoki zararli mavzular yo'q.\n"
    "- Shorts: vertikal 9:16, 60 soniyagacha, birinchi 2-3 soniyada kuchli hook."
)


def _system() -> str:
    s = get_settings()
    return SYSTEM.replace("{niche}", s.niche).replace("{lang}", s.language)


def _parse(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    return json.loads(text)


async def _gen(prompt: str, temperature: float = 0.9):
    s = get_settings()
    body = {
        "systemInstruction": {"parts": [{"text": _system()}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature, "responseMimeType": "application/json"},
    }
    url = URL.format(model=s.gemini_model)
    last = None
    for attempt in range(4):
        try:
            async with httpx.AsyncClient(timeout=90) as c:
                r = await c.post(url, headers={"x-goog-api-key": s.gemini_api_key}, json=body)
            if r.status_code in (429, 500, 502, 503, 504):
                last = f"HTTP {r.status_code}"
                await asyncio.sleep(2 ** attempt * 2)
                continue
            r.raise_for_status()
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            return _parse(text)
        except (json.JSONDecodeError, KeyError, IndexError) as e:
            last = repr(e)
            await asyncio.sleep(1)
    raise RuntimeError(f"AI javob bera olmadi ({last}). Birozdan so'ng qayta urining.")


async def generate_ideas(trends: list) -> list:
    t = "\n".join(f"- {x['title']} ({x['channel']})" for x in trends[:12]) or "(trend ma'lumoti yo'q)"
    prompt = (
        "Bugun uchun AYNAN 10 ta turli xil, originaldagi YouTube Shorts g'oyasi ber.\n"
        "Hozirgi trend musiqalar (faqat ilhom uchun, ularni ko'chirma):\n" + t + "\n\n"
        "JSON format: {\"ideas\":[{\"title\":str,\"hook\":str (birinchi 3 soniya),\"concept\":str (1-2 gap),"
        "\"format\":str (masalan: reaksiya, vizualizer, lyric-edit, tutorial, trend-challenge),"
        "\"audio\":str (qaysi audio turi/uslubi tavsiya),"
        "\"audio_type\":\"original\"|\"licensed\"|\"in-app-sound\"}]}"
    )
    data = await _gen(prompt)
    ideas = data.get("ideas", data) if isinstance(data, dict) else data
    out = []
    for i in ideas[:10]:
        out.append({
            "title": str(i.get("title", ""))[:120],
            "hook": str(i.get("hook", "")),
            "concept": str(i.get("concept", "")),
            "format": str(i.get("format", "")),
            "audio": str(i.get("audio", "")),
            "audio_type": i.get("audio_type", "original"),
        })
    return out


async def generate_plan(idea: dict) -> dict:
    prompt = (
        "Quyidagi g'oya uchun to'liq Shorts ssenariysi, montaj rejasi va metadata tayyorla.\n"
        "G'oya: " + json.dumps(idea, ensure_ascii=False) + "\n\n"
        "JSON format: {\"hook\":str,\"scenes\":[{\"time\":\"0-3s\",\"visual\":str,\"on_screen_text\":str,\"voiceover\":str}],"
        "\"editing\":[str] (kesish ritmi, effektlar, o'tishlar, subtitr, bit bilan sinxron),"
        "\"audio\":{\"suggestion\":str,\"type\":\"original\"|\"licensed\"|\"in-app-sound\",\"license_note\":str},"
        "\"cta\":str,"
        "\"metadata\":{\"title\":str (<=70 belgi),\"description\":str,\"hashtags\":[str],\"tags\":[str]}}\n"
        "Umumiy davomiylik 15-45 soniya."
    )
    plan = await _gen(prompt, 0.8)
    plan["metadata"] = _norm_meta(plan.get("metadata", {}), idea.get("title", ""))
    return plan


async def generate_metadata(topic: str) -> dict:
    prompt = (
        "Shu video mavzusi uchun YouTube Shorts metadata yoz: " + topic + "\n"
        "JSON format: {\"title\":str (<=70 belgi, qiziqarli, clickbait emas),"
        "\"description\":str (2-3 gap + CTA),\"hashtags\":[str] (3-5 ta),\"tags\":[str] (8-15 ta)}"
    )
    return _norm_meta(await _gen(prompt, 0.7), topic)


def _norm_meta(m: dict, fallback_title: str) -> dict:
    title = str(m.get("title") or fallback_title or "Shorts")[:100]
    desc = str(m.get("description", ""))[:4000]
    tags = [("#" + str(h).lstrip("#").replace(" ", "")) for h in m.get("hashtags", []) if str(h).strip()]
    if "#shorts" not in [h.lower() for h in tags]:
        tags.insert(0, "#Shorts")
    kw = [str(t).lstrip("#")[:50] for t in m.get("tags", []) if str(t).strip()]
    kw = (kw + [h.lstrip("#") for h in tags])[:25]
    return {"title": title, "description": desc, "hashtags": tags[:6], "tags": kw}
