# 🎬 AI YouTube Manager Bot (Shorts + Trend Music)

Telegram orqali boshqariladigan bot: kunlik 10 ta Shorts g'oyasi, trend musiqalar, ssenariy + montaj rejasi,
metadata (nom/tavsif/hashtag), **tasdiqdan keyin** YouTube'ga yuklash va statistika.

**Texnologiyalar:** Python 3.12 · FastAPI · python-telegram-bot (webhook) · Google Gemini (bepul) · YouTube Data API v3 · Google OAuth 2.0 · Neon Postgres (bepul) · Render Free · GitHub Actions (cron)

## Arxitektura

```
Telegram ──webhook──► Render Free (FastAPI + bot)
GitHub Actions cron ─► /cron/daily (09:00) va /cron/stats (20:00) Toshkent vaqti
Bot ─► Gemini API (g'oya/ssenariy) · YouTube API (trend, yuklash, statistika)
Bot ─► Neon Postgres (shifrlangan refresh token, draftlar)
```

Nega bunday? Render Free'da **cron job yo'q**, disk **vaqtinchalik**, servis 15 daqiqa bo'sh tursa **uxlaydi**.
Shuning uchun: kunlik vazifalar GitHub Actions orqali chaqiriladi, ma'lumotlar tashqi bepul Postgres'da saqlanadi,
Telegram webhook uxlayotgan servisni uyg'otadi.

## Xavfsizlik

- Hech qanday kalit kodda yo'q — hammasi muhit o'zgaruvchilarida (`.env.example` ga qarang).
- Bot **faqat sizning** Telegram ID'ingizga javob beradi (`OWNER_TELEGRAM_ID`), boshqalar e'tiborsiz qoldiriladi.
- Webhook `secret_token` bilan, cron endpointlari `X-Cron-Secret` bilan himoyalangan.
- Google OAuth: Web flow + PKCE + bir martalik `state` (10 daqiqa). Faqat 2 ta minimal scope:
  `youtube.upload`, `youtube.readonly`. Refresh token bazada **Fernet bilan shifrlangan**.
- Loglarda token chiqmasligi uchun `httpx` logi o'chirilgan.
- Yuklash faqat **sizning tugma bosishingiz** bilan; sukut bo'yicha video `private` yuklanadi.

---

## 1-qadam. Kerakli akkauntlar va kalitlar

### 1.1 Telegram
1. Telegram'da **@BotFather** → `/newbot` → token oling → `TELEGRAM_BOT_TOKEN`.
2. **@userinfobot** ga yozing → ID'ingizni oling → `OWNER_TELEGRAM_ID`.

### 1.2 Gemini (bepul AI)
https://aistudio.google.com/apikey → **Create API key** → `GEMINI_API_KEY`.

### 1.3 Bepul Postgres (Neon)
1. https://neon.tech → loyiha yarating → **Connection string** ni nusxalang (`postgresql://...sslmode=require`) → `DATABASE_URL`.
2. (Supabase ham bo'ladi.) Render'ning bepul Postgres'i 30 kundan keyin o'chadi, shuning uchun Neon tavsiya etiladi.

### 1.4 Shifrlash va maxfiy qatorlar (kompyuteringizda)
```bash
pip install cryptography
python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"   # TOKEN_ENCRYPTION_KEY
python -c "import secrets;print(secrets.token_urlsafe(32))"                                 # TELEGRAM_WEBHOOK_SECRET / CRON_SECRET
```
> `TOKEN_ENCRYPTION_KEY` ni yo'qotmang: o'zgarsa, saqlangan Google ulanishi o'qilmaydi (qayta `/connect` kerak bo'ladi).

### 1.5 Google Cloud + OAuth
1. https://console.cloud.google.com → yangi **Project**.
2. **APIs & Services → Library** → **YouTube Data API v3** → **Enable**.
3. **OAuth consent screen** (Google Auth platform):
   - User type: **External**; ilova nomi, email to'ldiring.
   - **Scopes**: `.../auth/youtube.upload` va `.../auth/youtube.readonly` ni qo'shing.
   - **Test users** ga o'z Gmail'ingizni qo'shing.
   - ⚠️ **Publishing status ni «In production» ga o'tkazing.** «Testing» rejimida refresh token **7 kundan keyin
     o'ladi** va bot ulanishi uziladi. Shaxsiy foydalanish uchun «unverified app» ogohlantirishi chiqadi —
     **Advanced → Go to ... (unsafe)** orqali o'z ilovangizga ruxsat berasiz (bu normal).
4. **Credentials → Create credentials → OAuth client ID** → turi **Web application**.
   - **Authorized redirect URIs**: `https://<RENDER-SERVIS-NOMI>.onrender.com/oauth/callback`
     (Render URL'ini 4-qadamdan keyin bilasiz; hozircha client yarating, keyin qo'shasiz).
   - `GOOGLE_CLIENT_ID` va `GOOGLE_CLIENT_SECRET` ni saqlang.
5. (Ixtiyoriy) **API key** yarating va uni YouTube Data API'ga cheklang → `YOUTUBE_API_KEY`
   (trend musiqalar uchun; bo'lmasa OAuth ishlatiladi).

> ⚠️ **Muhim cheklov:** yangi, audit qilinmagan Google Cloud loyihalaridan `videos.insert` orqali yuklangan
> videolar YouTube tomonidan **private** qilib qo'yilishi mumkin. Bu holda YouTube API Services Compliance
> Audit so'rang yoki Studio'da videoni qo'lda public qiling. Kunlik kvota: 10 000 birlik, bitta yuklash ≈ 1 600
> (ya'ni kuniga ~6 video).

---

## 2-qadam. GitHub'ga joylash

```bash
cd yt-manager-bot
git init
git add .
git commit -m "AI YouTube Manager Bot"
git branch -M main
git remote add origin https://github.com/<USERNAME>/yt-manager-bot.git
git push -u origin main
```
Reponi **Private** qilib yaratish tavsiya etiladi. Tekshiring: `git status` da `.env` ko'rinmasligi kerak.

## 3-qadam. Lokal sinov (ixtiyoriy)

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # va to'ldiring
# Webhook uchun ommaviy HTTPS kerak: ngrok http 8000  → BASE_URL=https://xxxx.ngrok-free.app
uvicorn app.main:app --port 8000
```

## 4-qadam. Render'da ishga tushirish

**A) Blueprint orqali (oson):**
1. https://render.com → GitHub bilan kiring → **New → Blueprint** → repoingizni tanlang.
2. `render.yaml` o'qiladi. So'ralgan maxfiy qiymatlarni kiriting:
   `TELEGRAM_BOT_TOKEN`, `OWNER_TELEGRAM_ID`, `TOKEN_ENCRYPTION_KEY`, `GOOGLE_CLIENT_ID`,
   `GOOGLE_CLIENT_SECRET`, `GEMINI_API_KEY`, `DATABASE_URL` (va ixtiyoriy `YOUTUBE_API_KEY`).
   `TELEGRAM_WEBHOOK_SECRET` va `CRON_SECRET` avtomatik yaratiladi.
3. **Apply** → deploy tugashini kuting.

**B) Qo'lda:** **New → Web Service** → repo → Runtime **Python**, Build `pip install -r requirements.txt`,
Start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, Plan **Free**, Health Check Path `/healthz`,
Environment'ga `.env.example` dagi o'zgaruvchilarni qo'shing (`BASE_URL` shart emas — Render `RENDER_EXTERNAL_URL` beradi).

Deploydan keyin:
1. Servis URL'ini oling (masalan `https://youtube-manager-bot.onrender.com`).
2. Google Cloud → OAuth client → **Redirect URI** ga `https://<URL>/oauth/callback` qo'shing (aynan shu ko'rinishda).
3. Render → **Environment** dan `CRON_SECRET` qiymatini nusxalang (GitHub uchun kerak).
4. Brauzerda `https://<URL>/healthz` → `ok` chiqsa, bot tirik.

## 5-qadam. GitHub Actions (kunlik g'oyalar, statistika, uyg'oq tutish)

Repo → **Settings → Secrets and variables → Actions → New repository secret**:

| Nomi | Qiymati |
|---|---|
| `APP_URL` | `https://<servis>.onrender.com` (oxirida `/` siz) |
| `CRON_SECRET` | Render'dagi `CRON_SECRET` bilan bir xil |

- `daily.yml`: har kuni 09:00 (Toshkent) — 10 ta g'oya; 20:00 — statistika. **Actions → Kunlik vazifalar → Run workflow** bilan qo'lda sinang.
- `keepalive.yml` (ixtiyoriy): har 10 daqiqada servisni uyg'otadi. Bir servis uchun Render'ning oyiga 750 bepul soati yetadi.
  Kerak bo'lmasa faylni o'chiring — Telegram xabari kelganda servis o'zi uyg'onadi (1 daqiqagacha kechikish bilan).
- GitHub 60 kun faolliksiz **public** repo'larda cron'ni o'chirishi mumkin; private repoda ham vaqti-vaqti bilan commit/Run workflow qiling.

## 6-qadam. Botdan foydalanish

1. Telegram'da botingizni oching → `/start`.
2. `/connect` → «Google bilan ulash» → YouTube kanalingiz bor akkauntni tanlang → ruxsat bering.
   `/status` kanal nomini ko'rsatadi.
3. `/ideas` (yoki ertalab avtomatik) → 10 ta g'oya. **🎬 raqam** tugmasi → ssenariy, montaj rejasi, audio tavsiyasi, nom/tavsif/hashtag.
4. Videoni (vertikal, ≤60 s, **≤20 MB**) CapCut/boshqa dasturda tayyorlab botga yuboring. Caption yozsangiz, metadata shu mavzu bo'yicha qayta generatsiya qilinadi; yozmasangiz tanlangan g'oya metadata'si ishlatiladi.
5. Bot **oldindan ko'rish** yuboradi → **✅ Audio litsenziyali — Yuklash** (yoki 🔄 qayta yozish / ❌ bekor).
6. Yuklangach havola keladi. `/stats` — kanal va so'nggi 10 video statistikasi.

## Audio va litsenziya haqida

Bot trend musiqalarni **faqat metadata sifatida** (nomi, ko'rishlar) ko'rsatadi, hech qanday audioni yuklab olmaydi.
Himoyalangan qo'shiqlar uchun xavfsiz yo'l: Shorts ilovasidagi rasmiy «Tovush» kutubxonasi. Qo'shimcha:
original musiqa, YouTube Audio Library, litsenziyali kutubxonalar. Batafsil: botda `/audio`.

## Muammolarni hal qilish

| Muammo | Yechim |
|---|---|
| `redirect_uri_mismatch` | Google'dagi Redirect URI Render URL + `/oauth/callback` bilan harfma-harf bir xil bo'lsin |
| 7 kundan keyin `/connect` talab qiladi | OAuth consent screen «Testing» da — «In production» ga o'tkazing |
| Bot javob bermaydi | Render Logs'ni ko'ring; `OWNER_TELEGRAM_ID` to'g'rimi; `/healthz` ochiladimi |
| Birinchi javob sekin | Free servis uxlagan edi; keepalive'ni yoqing |
| `quotaExceeded` | Kunlik YouTube kvotasi tugadi, ertaga urinib ko'ring |
| Video private bo'lib qoldi | Audit qilinmagan API loyihasi cheklovi (yuqoriga qarang) |
| Gemini 429 | Bepul tarif limiti; bot avtomatik qayta urinadi, kerak bo'lsa birozdan keyin |
| Fayl katta | Telegram bot orqali 20 MB gacha |

## Loyiha tuzilmasi

```
app/main.py          FastAPI: webhook, OAuth callback, cron endpointlari
app/bot.py           Telegram buyruqlari va tasdiqlash oqimi
app/ai.py            Gemini: g'oya, ssenariy, metadata
app/youtube.py       Yuklash, statistika, trendlar
app/trends.py        Trend musiqa yordamchisi
app/google_auth.py   Xavfsiz OAuth (PKCE + state)
app/crypto.py        Fernet shifrlash
app/db.py            Postgres/SQLite kalit-qiymat ombori
render.yaml          Render Blueprint
.github/workflows/   daily.yml, keepalive.yml
```
