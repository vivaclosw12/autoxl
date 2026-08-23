# XL eSIM Trial — Telegram Assistant

Dashboard Telegram untuk membantu satu klaim eSIM XL dengan OTP manual.

## Flow
`/start` → Klaim Baru → Nama → Email → WhatsApp → bot isi form XL → OTP diminta → kamu kirim OTP → bot submit → hasil dikirim.

Bot tidak membypass CAPTCHA/eligibility dan tidak ditujukan untuk mass claim.

## Lokal
1. `pip install -r requirements.txt`
2. `playwright install chromium`
3. Salin `.env.example` menjadi `.env`
4. Isi token Telegram.
5. `python bot.py`

## Railway
Project sudah memakai Dockerfile Playwright. Isi environment:
- TELEGRAM_BOT_TOKEN
- TELEGRAM_ALLOWED_USER_ID (disarankan)
- HEADLESS=true
- BROWSER_TIMEOUT_MS=30000
- CLAIM_URL=https://www.xl.co.id/esim-trial/claim
