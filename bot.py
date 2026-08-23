import os,re,logging
from dataclasses import dataclass
from typing import Optional
from dotenv import load_dotenv
from telegram import InlineKeyboardButton,InlineKeyboardMarkup,Update
from telegram.constants import ParseMode
from telegram.ext import Application,CallbackQueryHandler,CommandHandler,ContextTypes,ConversationHandler,MessageHandler,filters
from xl_claim import start_claim,submit_otp

load_dotenv()
TOKEN=os.getenv("TELEGRAM_BOT_TOKEN","").strip()
ALLOWED_RAW=os.getenv("TELEGRAM_ALLOWED_USER_ID","").strip()
ALLOWED=int(ALLOWED_RAW) if ALLOWED_RAW.isdigit() else None
logging.basicConfig(level=logging.INFO)
NAME,EMAIL,WA,OTP=range(4)

@dataclass
class Draft:
    name:str=""; email:str=""; wa:str=""; browser:Optional[object]=None
drafts={}

def ok(update): return ALLOWED is None or (update.effective_user and update.effective_user.id==ALLOWED)
def menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚡ Klaim Baru",callback_data="new")],
        [InlineKeyboardButton("📊 Status",callback_data="status"),InlineKeyboardButton("🧹 Batalkan",callback_data="cancel")],
        [InlineKeyboardButton("ℹ️ Bantuan",callback_data="help")]
    ])

async def start(update:Update,context:ContextTypes.DEFAULT_TYPE):
    if not ok(update): return await update.effective_message.reply_text("Akses bot dibatasi.")
    await update.effective_message.reply_text(
        "<b>XL eSIM Trial Assistant</b>\n\nDashboard klaim pribadi dengan OTP manual.\n\n"
        "• Isi data via Telegram\n• Browser mengisi form XL\n• OTP kamu masukkan sendiri\n"
        "• Tidak ada bypass CAPTCHA/eligibility",parse_mode=ParseMode.HTML,reply_markup=menu())

async def buttons(update:Update,context:ContextTypes.DEFAULT_TYPE):
    q=update.callback_query; await q.answer()
    if not ok(update): return ConversationHandler.END
    uid=update.effective_user.id
    if q.data=="new":
        old=drafts.pop(uid,None)
        if old and old.browser: await old.browser.close()
        drafts[uid]=Draft()
        await q.message.reply_text("<b>Klaim Baru</b>\n\nKirim Nama Lengkap.",parse_mode=ParseMode.HTML); return NAME
    if q.data=="status":
        d=drafts.get(uid)
        txt="Tidak ada klaim aktif." if not d else ("Menunggu OTP." if d.browser else "Sedang mengisi data.")
        await q.message.reply_text(txt,reply_markup=menu()); return ConversationHandler.END
    if q.data=="cancel":
        d=drafts.pop(uid,None)
        if d and d.browser: await d.browser.close()
        await q.message.reply_text("Proses dibatalkan.",reply_markup=menu()); return ConversationHandler.END
    if q.data=="help":
        await q.message.reply_text("Klaim Baru → isi Nama, Email, WhatsApp → tunggu OTP → kirim OTP ke bot.",reply_markup=menu())
        return ConversationHandler.END

async def got_name(update,context):
    d=drafts[update.effective_user.id]; d.name=update.effective_message.text.strip()
    await update.effective_message.reply_text("Kirim Email."); return EMAIL

async def got_email(update,context):
    v=update.effective_message.text.strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",v):
        await update.effective_message.reply_text("Email tidak valid."); return EMAIL
    drafts[update.effective_user.id].email=v
    await update.effective_message.reply_text("Kirim Nomor WhatsApp. Contoh: 081234567890"); return WA

async def got_wa(update,context):
    uid=update.effective_user.id; d=drafts[uid]
    wa=re.sub(r"[^\d+]","",update.effective_message.text)
    if not re.fullmatch(r"(?:\+62|62|0)8\d{7,12}",wa):
        await update.effective_message.reply_text("Nomor WhatsApp tidak valid."); return WA
    d.wa=wa
    await update.effective_message.reply_text("⏳ Membuka halaman XL dan mengisi form...")
    try:
        d.browser=await start_claim(d.name,d.email,d.wa)
        await update.effective_message.reply_text(
            f"📩 <b>OTP diperlukan</b>\n\nCek email <code>{d.email}</code>, lalu kirim OTP di sini.",
            parse_mode=ParseMode.HTML); return OTP
    except Exception as e:
        drafts.pop(uid,None)
        await update.effective_message.reply_text(f"❌ Belum bisa lanjut:\n<code>{str(e)[:700]}</code>",parse_mode=ParseMode.HTML,reply_markup=menu())
        return ConversationHandler.END

async def got_otp(update,context):
    uid=update.effective_user.id; d=drafts.get(uid)
    if not d or not d.browser:
        await update.effective_message.reply_text("Sesi tidak tersedia.",reply_markup=menu()); return ConversationHandler.END
    code=re.sub(r"\D","",update.effective_message.text)
    if not re.fullmatch(r"\d{4,8}",code):
        await update.effective_message.reply_text("OTP harus 4–8 digit."); return OTP
    try:
        result=await submit_otp(d.browser,code)
        if d.browser.state=="WAITING_OTP":
            await update.effective_message.reply_text("❌ "+result); return OTP
        await update.effective_message.reply_text("✅ "+result,reply_markup=menu())
    except Exception as e:
        await update.effective_message.reply_text(f"❌ Error OTP: {str(e)[:500]}",reply_markup=menu())
    try: await d.browser.close()
    except: pass
    drafts.pop(uid,None); return ConversationHandler.END

async def cancel(update,context):
    uid=update.effective_user.id; d=drafts.pop(uid,None)
    if d and d.browser: await d.browser.close()
    await update.effective_message.reply_text("Proses dibatalkan.",reply_markup=menu())
    return ConversationHandler.END

def main():
    if not TOKEN: raise RuntimeError("Isi TELEGRAM_BOT_TOKEN di .env")
    app=Application.builder().token(TOKEN).build()
    conv=ConversationHandler(
        entry_points=[CallbackQueryHandler(buttons,pattern="^(new|status|cancel|help)$")],
        states={NAME:[MessageHandler(filters.TEXT & ~filters.COMMAND,got_name)],
                EMAIL:[MessageHandler(filters.TEXT & ~filters.COMMAND,got_email)],
                WA:[MessageHandler(filters.TEXT & ~filters.COMMAND,got_wa)],
                OTP:[MessageHandler(filters.TEXT & ~filters.COMMAND,got_otp)]},
        fallbacks=[CommandHandler("cancel",cancel)],allow_reentry=True)
    app.add_handler(CommandHandler("start",start))
    app.add_handler(CommandHandler("dashboard",start))
    app.add_handler(conv)
    print("Bot running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__=="__main__": main()
