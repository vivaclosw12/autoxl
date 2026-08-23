import asyncio, os, re
from dataclasses import dataclass
from typing import Optional
from playwright.async_api import async_playwright

CLAIM_URL=os.getenv("CLAIM_URL","https://www.xl.co.id/esim-trial/claim")
TIMEOUT=int(os.getenv("BROWSER_TIMEOUT_MS","30000"))
HEADLESS=os.getenv("HEADLESS","true").lower() not in {"0","false","no"}

@dataclass
class ClaimSession:
    pw: object
    browser: object
    context: object
    page: object
    state: str="FORM"
    async def close(self):
        for obj,method in [(self.context,"close"),(self.browser,"close"),(self.pw,"stop")]:
            try: await getattr(obj,method)()
            except: pass

async def fill_first(page, selectors, value):
    for sel in selectors:
        try:
            loc=page.locator(sel)
            for i in range(await loc.count()):
                el=loc.nth(i)
                if await el.is_visible():
                    await el.fill(value); return True
        except: pass
    return False

async def click_first(page, selectors):
    for sel in selectors:
        try:
            loc=page.locator(sel)
            for i in range(await loc.count()):
                el=loc.nth(i)
                if await el.is_visible() and await el.is_enabled():
                    await el.click(); return True
        except: pass
    return False

async def detect_otp(page):
    for sel in ["input[autocomplete='one-time-code']","input[name*='otp' i]","input[id*='otp' i]","input[placeholder*='OTP' i]","input[placeholder*='kode' i]"]:
        try:
            loc=page.locator(sel)
            if await loc.count() and await loc.first.is_visible(): return True
        except: pass
    try:
        t=(await page.locator("body").inner_text()).lower()
        return any(x in t for x in ["otp","kode verifikasi","verification code"])
    except: return False

async def start_claim(name,email,wa):
    pw=await async_playwright().start()
    browser=await pw.chromium.launch(headless=HEADLESS)
    context=await browser.new_context(locale="id-ID", viewport={"width":1280,"height":900})
    page=await context.new_page(); page.set_default_timeout(TIMEOUT)
    s=ClaimSession(pw,browser,context,page)
    try:
        await page.goto(CLAIM_URL,wait_until="domcontentloaded")
        a=await fill_first(page,["input[name*='name' i]","input[placeholder*='Nama' i]"],name)
        b=await fill_first(page,["input[type='email']","input[name*='email' i]","input[placeholder*='Email' i]"],email)
        c=await fill_first(page,["input[type='tel']","input[name*='whatsapp' i]","input[name*='phone' i]","input[placeholder*='WhatsApp' i]","input[placeholder*='Nomor' i]"],wa)
        if not all([a,b,c]): raise RuntimeError("Field form XL tidak ditemukan lengkap.")
        if not await click_first(page,["button:has-text('Lanjut')","button[type='submit']","text=Lanjut"]):
            raise RuntimeError("Tombol Lanjut tidak ditemukan.")
        end=asyncio.get_running_loop().time()+25
        while asyncio.get_running_loop().time()<end:
            if await detect_otp(page):
                s.state="WAITING_OTP"; return s
            await asyncio.sleep(.8)
        raise RuntimeError("Tahap OTP belum terdeteksi; mungkin ada validasi/CAPTCHA/eligibility.")
    except:
        await s.close(); raise

async def submit_otp(s,otp):
    otp=re.sub(r"\D","",otp)
    if not re.fullmatch(r"\d{4,8}",otp): raise ValueError("OTP harus 4-8 digit.")
    p=s.page
    target=None
    for sel in ["input[autocomplete='one-time-code']","input[name*='otp' i]","input[id*='otp' i]","input[placeholder*='OTP' i]","input[placeholder*='kode' i]"]:
        try:
            loc=p.locator(sel)
            if await loc.count() and await loc.first.is_visible():
                target=loc.first; break
        except: pass
    if target: await target.fill(otp)
    else:
        boxes=p.locator("input[inputmode='numeric']")
        visible=[]
        for i in range(await boxes.count()):
            el=boxes.nth(i)
            try:
                if await el.is_visible(): visible.append(el)
            except: pass
        if len(visible)<len(otp): raise RuntimeError("Field OTP tidak ditemukan.")
        for el,d in zip(visible,otp): await el.fill(d)
    await click_first(p,["button:has-text('Verifikasi')","button:has-text('Konfirmasi')","button:has-text('Lanjut')","button[type='submit']"])
    await asyncio.sleep(3)
    txt=(await p.locator("body").inner_text()).lower()
    if any(x in txt for x in ["otp salah","kode salah","tidak valid","invalid","expired","kedaluwarsa"]):
        s.state="WAITING_OTP"; return "OTP ditolak. Coba kode yang benar."
    s.state="DONE"
    return "OTP sudah dikirim dan proses klaim dilanjutkan."
