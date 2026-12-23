"""Telegram bot: barcha buyruqlar va tasdiqlash oqimi."""
import asyncio
import logging
import os
import secrets
import tempfile

from google.auth.exceptions import RefreshError
from telegram import (BotCommand, InlineKeyboardButton, InlineKeyboardMarkup,
                      LinkPreviewOptions, Update)
from telegram.ext import (Application, ApplicationHandlerStop, CallbackQueryHandler,
                          CommandHandler, ContextTypes, MessageHandler, TypeHandler, filters)

from . import ai, google_auth, trends, youtube
from .config import get_settings
from .db import aget_json, aset_json

log = logging.getLogger(__name__)
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)
MAX_BOT_FILE = 20 * 1024 * 1024  # Telegram Bot API yuklab olish limiti

HELP = (
    "🎬 YouTube Shorts + Trend Music menejeri\n\n"
    "/ideas — 10 ta Shorts g'oyasi\n"
    "/trends — trend musiqalar\n"
    "/audio — audio litsenziya qo'llanmasi\n"
    "/stats — kanal statistikasi\n"
    "/connect — Google/YouTube ulash\n"
    "/status — ulanish holati\n"
    "/disconnect — Google ulanishini uzish\n\n"
    "Oqim: /ideas → raqamni bosing (ssenariy + montaj + metadata) → videoni tayyorlab menga yuboring → "
    "oldindan ko'rib «Tasdiqlash» bosing → YouTube'ga yuklanadi."
)

AUDIO_GUIDE = (
    "🎵 Audio qoidalari (Shorts uchun):\n\n"
    "✅ Original: o'zingiz yozgan/ijro etgan yoki ovoz yozgan musiqa.\n"
    "✅ YouTube Audio Library (Studio → Audio library) — bepul, kanal uchun xavfsiz.\n"
    "✅ Litsenziyalangan kutubxona (Epidemic, Artlist va h.k.) — faol obuna bilan.\n"
    "✅ CC-BY musiqa — muallifni tavsifda ko'rsatib, litsenziya shartlarini tekshirib.\n"
    "✅ Shorts ilovasidagi rasmiy «Tovush/Sounds» — trend tovushlarni qo'shishning xavfsiz yo'li.\n\n"
    "❌ Qo'shiqni YouTube/Spotify'dan yuklab olib videoga qo'yish — Content ID/da'vo xavfi.\n"
    "❌ «Mualliflik huquqisiz» deb yozilgan, lekin manbasi noma'lum treklar.\n\n"
    "Har bir videoda litsenziya manbasi va shartini saqlab qo'ying. Bot yuklashdan oldin audio "
    "litsenziyasini tasdiqlashingizni so'raydi."
)


# ---------- yordamchilar ----------
async def send_long(bot, chat_id, text, reply_markup=None):
    chunks = [text[i:i + 3900] for i in range(0, len(text), 3900)] or [""]
    for n, ch in enumerate(chunks):
        await bot.send_message(chat_id, ch, link_preview_options=NO_PREVIEW,
                               reply_markup=reply_markup if n == len(chunks) - 1 else None)


def full_description(meta: dict) -> str:
    return (meta["description"].strip() + "\n\n" + " ".join(meta["hashtags"])).strip()


def format_ideas(ideas: list) -> str:
    lines = ["🗓 Bugungi 10 ta Shorts g'oyasi:\n"]
    for i, d in enumerate(ideas, 1):
        lines.append(f"{i}. {d['title']}\n   🪝 {d['hook']}\n   💡 {d['concept']}\n   🎵 {d['audio']} [{d['audio_type']}]")
    lines.append("\nSsenariy va montaj rejasi uchun raqamni bosing 👇")
    return "\n".join(lines)


def ideas_keyboard(n: int) -> InlineKeyboardMarkup:
    btns = [InlineKeyboardButton(f"🎬 {i + 1}", callback_data=f"plan:{i}") for i in range(n)]
    return InlineKeyboardMarkup([btns[i:i + 5] for i in range(0, len(btns), 5)])


def format_plan(idea: dict, plan: dict) -> str:
    L = [f"🎬 {idea['title']}", f"🪝 Hook: {plan.get('hook', '')}", "\n📝 SSENARIY:"]
    for i, sc in enumerate(plan.get("scenes", []), 1):
        L.append(f"{i}. [{sc.get('time', '')}] 🎥 {sc.get('visual', '')}\n   🔤 {sc.get('on_screen_text', '')}\n   🎙 {sc.get('voiceover', '')}")
    L.append("\n✂️ MONTAJ REJASI:")
    L += [f"• {e}" for e in plan.get("editing", [])]
    a = plan.get("audio", {})
    L.append(f"\n🎵 AUDIO: {a.get('suggestion', '')} [{a.get('type', '')}]\n   📄 {a.get('license_note', '')}")
    L.append(f"\n📣 CTA: {plan.get('cta', '')}")
    m = plan["metadata"]
    L.append(f"\n🏷 NOMI: {m['title']}\n📄 TAVSIF: {m['description']}\n#️⃣ {' '.join(m['hashtags'])}")
    L.append("\n✅ Video tayyor bo'lgach, shu yerga yuboring — yuklashdan oldin tasdiq so'rayman.")
    return "\n".join(L)


def draft_preview(d: dict) -> str:
    m = d["meta"]
    warn = "\n".join(d.get("warnings", []))
    return (
        "👀 YUKLASHDAN OLDIN KO'RIB CHIQING\n\n"
        f"🏷 Nomi: {m['title']}\n\n📄 Tavsif:\n{full_description(m)}\n\n"
        f"🔑 Teglar: {', '.join(m['tags'][:10])}\n"
        f"🔒 Ko'rinish: {get_settings().privacy}\n" + (f"\n{warn}\n" if warn else "") +
        "\n«Yuklash» tugmasini bosib, audio original yoki litsenziyalangan ekanini tasdiqlaysiz."
    )


def draft_keyboard(did: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Audio litsenziyali — Yuklash", callback_data=f"ok:{did}")],
        [InlineKeyboardButton("🔄 Metadata'ni qayta yozish", callback_data=f"re:{did}"),
         InlineKeyboardButton("❌ Bekor", callback_data=f"no:{did}")],
    ])


# ---------- umumiy amallar (cron ham ishlatadi) ----------
async def send_ideas(bot, chat_id: int):
    items = []
    try:
        items = await trends.fetch_trends(12)
    except Exception:
        log.exception("Trendlarni olishda xato")
    ideas = await ai.generate_ideas(items)
    await aset_json("ideas:latest", ideas)
    await send_long(bot, chat_id, format_ideas(ideas), ideas_keyboard(len(ideas)))


async def send_stats(bot, chat_id: int):
    try:
        creds = await asyncio.to_thread(google_auth.get_credentials)
        if creds is None:
            await bot.send_message(chat_id, "Avval /connect orqali YouTube'ni ulang.")
            return
        d = await asyncio.to_thread(youtube.channel_stats, creds)
        await send_long(bot, chat_id, youtube.format_stats(d) if d else "Kanal topilmadi.")
    except RefreshError:
        await bot.send_message(chat_id, "Google ruxsati eskirgan. /connect ni qayta bajaring.")
    except Exception as e:
        log.exception("stats xato")
        await bot.send_message(chat_id, f"Statistika xatosi: {str(e)[:300]}")


# ---------- buyruqlar ----------
async def gate(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or u.id != get_settings().owner_id:
        raise ApplicationHandlerStop  # begonalarni butunlay e'tiborsiz qoldiramiz


async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(HELP)


async def cmd_ideas(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("⏳ G'oyalar tayyorlanmoqda...")
    try:
        await send_ideas(ctx.bot, update.effective_chat.id)
    except Exception as e:
        log.exception("ideas xato")
        await update.message.reply_text(f"Xato: {str(e)[:300]}")


async def cmd_trends(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        items = await trends.fetch_trends(15)
        await send_long(ctx.bot, update.effective_chat.id, trends.format_trends(items))
    except Exception as e:
        log.exception("trends xato")
        await update.message.reply_text(f"Trendlarni olib bo'lmadi: {str(e)[:300]}")


async def cmd_audio(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(AUDIO_GUIDE)


async def cmd_stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await send_stats(ctx.bot, update.effective_chat.id)


async def cmd_connect(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not get_settings().base_url:
        await update.message.reply_text("BASE_URL aniqlanmagan.")
        return
    url = await asyncio.to_thread(google_auth.create_auth_url)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔐 Google bilan ulash", url=url)]])
    await update.message.reply_text(
        "Havola 10 daqiqa amal qiladi. Faqat YouTube yuklash va statistika o'qish ruxsati so'raladi.",
        reply_markup=kb)


async def cmd_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        creds = await asyncio.to_thread(google_auth.get_credentials)
        if creds is None:
            await update.message.reply_text("❌ Ulanmagan. /connect")
            return
        title = await asyncio.to_thread(youtube.my_channel_title, creds)
        await update.message.reply_text(f"✅ Ulangan kanal: {title}")
    except RefreshError:
        await update.message.reply_text("⚠️ Ruxsat eskirgan. /connect ni qayta bajaring.")


async def cmd_disconnect(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await asyncio.to_thread(google_auth.disconnect)
    await update.message.reply_text("🔌 Google ulanishi uzildi. (To'liq bekor qilish: myaccount.google.com/permissions)")


# ---------- video qabul qilish ----------
async def on_video(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    media = msg.video or msg.document
    if media.file_size and media.file_size > MAX_BOT_FILE:
        await msg.reply_text("⚠️ Telegram bot orqali 20 MB gacha fayl qabul qilinadi. Videoni siqib (1080x1920, ~8-10 Mbit/s) qayta yuboring.")
        return
    if not await asyncio.to_thread(google_auth.is_connected):
        await msg.reply_text("Avval /connect orqali YouTube'ni ulang.")
        return

    plan_ctx = await aget_json("plan:current")
    topic = (msg.caption or "").strip()
    await msg.reply_text("⏳ Metadata tayyorlanmoqda...")
    try:
        if topic:
            meta = await ai.generate_metadata(topic)
        elif plan_ctx:
            meta, topic = plan_ctx["plan"]["metadata"], plan_ctx["idea"]["title"]
        else:
            await msg.reply_text("Videoga mavzu yozing (caption) yoki avval /ideas dan g'oya tanlang.")
            return
    except Exception as e:
        await msg.reply_text(f"AI xatosi: {str(e)[:300]}")
        return

    warnings = []
    if msg.video:
        if msg.video.duration and msg.video.duration > 180:
            warnings.append("⚠️ Video 3 daqiqadan uzun — Shorts bo'lmaydi.")
        if msg.video.width and msg.video.height and msg.video.width > msg.video.height:
            warnings.append("⚠️ Video gorizontal — Shorts uchun vertikal (9:16) tavsiya etiladi.")

    did = secrets.token_hex(4)
    d = {"file_id": media.file_id, "topic": topic, "meta": meta, "status": "pending", "warnings": warnings}
    await aset_json(f"draft:{did}", d)
    await msg.reply_text(draft_preview(d), reply_markup=draft_keyboard(did))


# ---------- tugmalar ----------
async def on_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    action, _, arg = q.data.partition(":")
    chat_id = q.message.chat_id

    if action == "plan":
        ideas = await aget_json("ideas:latest") or []
        i = int(arg)
        if i >= len(ideas):
            await q.answer("G'oya topilmadi, /ideas ni qayta bajaring", show_alert=True)
            return
        await q.answer("Tayyorlanmoqda...")
        try:
            plan = await ai.generate_plan(ideas[i])
        except Exception as e:
            await ctx.bot.send_message(chat_id, f"AI xatosi: {str(e)[:300]}")
            return
        await aset_json("plan:current", {"idea": ideas[i], "plan": plan})
        await send_long(ctx.bot, chat_id, format_plan(ideas[i], plan))
        return

    d = await aget_json(f"draft:{arg}")
    if not d:
        await q.answer("Draft topilmadi", show_alert=True)
        return

    if action == "no":
        d["status"] = "cancelled"
        await aset_json(f"draft:{arg}", d)
        await q.answer("Bekor qilindi")
        await q.edit_message_text("❌ Bekor qilindi. Hech narsa yuklanmadi.")
        return

    if d["status"] != "pending":
        await q.answer("Bu draft allaqachon ishlangan", show_alert=True)
        return

    if action == "re":
        await q.answer("Qayta yozilmoqda...")
        try:
            d["meta"] = await ai.generate_metadata(d["topic"])
        except Exception as e:
            await ctx.bot.send_message(chat_id, f"AI xatosi: {str(e)[:300]}")
            return
        await aset_json(f"draft:{arg}", d)
        await q.edit_message_text(draft_preview(d), reply_markup=draft_keyboard(arg))
        return

    if action == "ok":
        await q.answer("Yuklash boshlandi")
        d["status"] = "uploading"
        await aset_json(f"draft:{arg}", d)
        await q.edit_message_text("⏳ YouTube'ga yuklanmoqda, kuting...")
        path = os.path.join(tempfile.gettempdir(), f"{arg}.mp4")
        try:
            creds = await asyncio.to_thread(google_auth.get_credentials)
            if creds is None:
                raise RuntimeError("Google ulanmagan. /connect")
            f = await ctx.bot.get_file(d["file_id"])
            await f.download_to_drive(path)
            s = get_settings()
            m = d["meta"]
            vid = await asyncio.to_thread(
                youtube.upload_video, creds, path, m["title"], full_description(m),
                m["tags"], s.privacy, s.category_id)
            d["status"] = "done"
            await aset_json(f"draft:{arg}", d)
            await ctx.bot.send_message(
                chat_id, f"✅ Yuklandi ({s.privacy})!\nhttps://youtube.com/shorts/{vid}\n"
                         "Eslatma: YouTube Studio'da audio/da'vo holatini tekshiring.")
        except RefreshError:
            d["status"] = "pending"
            await aset_json(f"draft:{arg}", d)
            await ctx.bot.send_message(chat_id, "⚠️ Google ruxsati eskirgan. /connect qiling, so'ng videoni qayta yuboring.")
        except Exception as e:
            log.exception("upload xato")
            d["status"] = "pending"
            await aset_json(f"draft:{arg}", d)
            await ctx.bot.send_message(chat_id, f"❌ Yuklashda xato: {str(e)[:400]}", reply_markup=draft_keyboard(arg))
        finally:
            if os.path.exists(path):
                os.remove(path)


async def on_error(update, ctx: ContextTypes.DEFAULT_TYPE):
    log.error("Handler xatosi", exc_info=ctx.error)


def build_application() -> Application:
    s = get_settings()
    app = Application.builder().token(s.telegram_bot_token).updater(None).concurrent_updates(True).build()
    app.add_handler(TypeHandler(Update, gate), group=-1)
    for name, fn in [("start", cmd_start), ("help", cmd_start), ("ideas", cmd_ideas), ("trends", cmd_trends),
                     ("audio", cmd_audio), ("stats", cmd_stats), ("connect", cmd_connect),
                     ("status", cmd_status), ("disconnect", cmd_disconnect)]:
        app.add_handler(CommandHandler(name, fn))
    app.add_handler(MessageHandler(filters.VIDEO | filters.Document.VIDEO, on_video))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_error_handler(on_error)
    return app


COMMANDS = [
    BotCommand("ideas", "10 ta Shorts g'oyasi"),
    BotCommand("trends", "Trend musiqalar"),
    BotCommand("audio", "Audio litsenziya qo'llanmasi"),
    BotCommand("stats", "YouTube statistikasi"),
    BotCommand("connect", "Google/YouTube ulash"),
    BotCommand("status", "Ulanish holati"),
    BotCommand("disconnect", "Ulanishni uzish"),
]
