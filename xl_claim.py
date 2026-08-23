import asyncio
import os
import re
from dataclasses import dataclass
from playwright.async_api import async_playwright

CLAIM_URL = os.getenv("CLAIM_URL", "https://www.xl.co.id/esim-trial/claim")
TIMEOUT = int(os.getenv("BROWSER_TIMEOUT_MS", "30000"))
HEADLESS = os.getenv("HEADLESS", "true").lower() not in {"0", "false", "no"}


@dataclass
class ClaimSession:
    pw: object
    browser: object
    context: object
    page: object
    state: str = "FORM"

    async def close(self):
        for obj, method in [
            (self.context, "close"),
            (self.browser, "close"),
            (self.pw, "stop"),
        ]:
            try:
                await getattr(obj, method)()
            except Exception:
                pass


async def fill_first(page, selectors, value):
    for selector in selectors:
        try:
            loc = page.locator(selector)
            for i in range(await loc.count()):
                el = loc.nth(i)
                if await el.is_visible() and await el.is_enabled():
                    await el.fill(value)
                    return True
        except Exception:
            pass
    return False


async def fill_by_label(page, label_text, value):
    # Playwright's label association is the preferred path.
    try:
        loc = page.get_by_label(label_text, exact=False)
        for i in range(await loc.count()):
            el = loc.nth(i)
            if await el.is_visible() and await el.is_enabled():
                await el.fill(value)
                return True
    except Exception:
        pass

    # Fallback for custom floating-label components.
    try:
        labels = page.locator("label")
        for i in range(await labels.count()):
            label = labels.nth(i)
            text = (await label.inner_text()).strip().lower()
            if label_text.lower() not in text:
                continue

            for_attr = await label.get_attribute("for")
            if for_attr:
                target = page.locator(f"#{for_attr}")
                if await target.count():
                    el = target.first
                    if await el.is_visible() and await el.is_enabled():
                        await el.fill(value)
                        return True

            parent = label.locator("xpath=..")
            inputs = parent.locator("input")
            for j in range(await inputs.count()):
                el = inputs.nth(j)
                if await el.is_visible() and await el.is_enabled():
                    await el.fill(value)
                    return True
    except Exception:
        pass

    return False


async def click_continue(page):
    candidates = [
        page.get_by_role("button", name=re.compile(r"lanjut|berikut|continue|next", re.I)),
        page.locator("button[type='submit']"),
        page.locator("input[type='submit']"),
    ]

    for loc in candidates:
        try:
            for i in range(await loc.count()):
                el = loc.nth(i)
                if await el.is_visible() and await el.is_enabled():
                    await el.click()
                    return True
        except Exception:
            pass

    return False


async def detect_otp(page):
    selectors = [
        "input[autocomplete='one-time-code']",
        "input[name*='otp' i]",
        "input[id*='otp' i]",
        "input[placeholder*='otp' i]",
        "input[placeholder*='kode' i]",
    ]

    for selector in selectors:
        try:
            loc = page.locator(selector)
            if await loc.count() and await loc.first.is_visible():
                return True
        except Exception:
            pass

    try:
        text = (await page.locator("body").inner_text()).lower()
        return any(
            marker in text
            for marker in (
                "kode konfirmasi",
                "kode verifikasi",
                "verification code",
                "masukkan 6 digit",
                "kirim ulang kode",
            )
        )
    except Exception:
        return False


async def start_claim(name, email, wa):
    pw = await async_playwright().start()
    browser = await pw.chromium.launch(headless=HEADLESS)
    context = await browser.new_context(
        locale="id-ID",
        viewport={"width": 1280, "height": 900},
    )
    page = await context.new_page()
    page.set_default_timeout(TIMEOUT)

    session = ClaimSession(pw, browser, context, page)

    try:
        await page.goto(CLAIM_URL, wait_until="domcontentloaded")
        await page.wait_for_timeout(1500)

        name_ok = await fill_by_label(page, "Nama Lengkap", name)
        if not name_ok:
            name_ok = await fill_first(
                page,
                [
                    "input[autocomplete='name']",
                    "input[name*='name' i]",
                    "input[placeholder*='nama' i]",
                ],
                name,
            )

        email_ok = await fill_by_label(page, "Email", email)
        if not email_ok:
            email_ok = await fill_first(
                page,
                [
                    "input[type='email']",
                    "input[autocomplete='email']",
                    "input[name*='email' i]",
                    "input[placeholder*='email' i]",
                ],
                email,
            )

        wa_ok = await fill_by_label(page, "Nomor WhatsApp", wa)
        if not wa_ok:
            wa_ok = await fill_first(
                page,
                [
                    "input[type='tel']",
                    "input[autocomplete='tel']",
                    "input[inputmode='tel']",
                    "input[name*='whatsapp' i]",
                    "input[name*='phone' i]",
                    "input[placeholder*='whatsapp' i]",
                    "input[placeholder*='nomor' i]",
                ],
                wa,
            )

        if not all([name_ok, email_ok, wa_ok]):
            raise RuntimeError(
                "Field form XL tidak ditemukan lengkap. "
                f"Nama={name_ok}, Email={email_ok}, WhatsApp={wa_ok}"
            )

        if not await click_continue(page):
            raise RuntimeError("Tombol Lanjut tidak ditemukan.")

        deadline = asyncio.get_running_loop().time() + 30
        while asyncio.get_running_loop().time() < deadline:
            if await detect_otp(page):
                session.state = "WAITING_OTP"
                return session
            await asyncio.sleep(0.8)

        raise RuntimeError(
            "Tahap OTP belum terdeteksi. "
            "Kemungkinan ada validasi, CAPTCHA, pemeriksaan eligibility, "
            "atau struktur halaman XL berubah."
        )

    except Exception:
        await session.close()
        raise


async def submit_otp(session, otp):
    otp = re.sub(r"\D", "", otp)
    if not re.fullmatch(r"\d{4,8}", otp):
        raise ValueError("OTP harus berupa 4-8 digit.")

    page = session.page

    # Single OTP input.
    for selector in [
        "input[autocomplete='one-time-code']",
        "input[name*='otp' i]",
        "input[id*='otp' i]",
        "input[placeholder*='otp' i]",
        "input[placeholder*='kode' i]",
    ]:
        try:
            loc = page.locator(selector)
            if await loc.count() and await loc.first.is_visible():
                await loc.first.fill(otp)
                break
        except Exception:
            continue
    else:
        # Six-box style OTP UI.
        boxes = page.locator(
            "input[inputmode='numeric'], input[inputmode='decimal'], input[type='tel']"
        )
        visible = []
        for i in range(await boxes.count()):
            el = boxes.nth(i)
            try:
                if await el.is_visible() and await el.is_enabled():
                    visible.append(el)
            except Exception:
                pass

        if len(visible) < len(otp):
            raise RuntimeError("Field OTP tidak ditemukan.")

        for el, digit in zip(visible[: len(otp)], otp):
            await el.fill(digit)

    # Some OTP pages auto-submit. If not, click an appropriate action.
    for loc in [
        page.get_by_role(
            "button",
            name=re.compile(r"verifikasi|konfirmasi|lanjut|submit", re.I),
        ),
        page.locator("button[type='submit']"),
    ]:
        try:
            for i in range(await loc.count()):
                el = loc.nth(i)
                if await el.is_visible() and await el.is_enabled():
                    await el.click()
                    break
            else:
                continue
            break
        except Exception:
            pass

    await page.wait_for_timeout(3000)

    try:
        text = (await page.locator("body").inner_text()).lower()
    except Exception:
        text = ""

    if any(
        marker in text
        for marker in (
            "otp salah",
            "kode salah",
            "kode tidak valid",
            "invalid code",
            "kode kedaluwarsa",
            "expired",
        )
    ):
        session.state = "WAITING_OTP"
        return "OTP ditolak. Periksa kode lalu coba lagi."

    session.state = "DONE"
    return "OTP sudah dikirim dan proses klaim dilanjutkan."
