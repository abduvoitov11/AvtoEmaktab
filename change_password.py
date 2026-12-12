"""
eMaktab paroli almashtirgich (worker).

Vazifasi:
  1. Maxfiy DATA_REPO dan `password_change_queue.json` va `students.json` ni o'qiydi.
  2. Har bir "pending" so'rov uchun: eMaktabga JORIY parol bilan kiradi,
     "Parolni o'zgartirish" sahifasiga o'tadi, yangi parolni o'rnatadi.
  3. Muvaffaqiyat bo'lsa: `students.json` dagi parolni yangilaydi, so'rovni
     navbatdan olib tashlaydi, admin'ga Telegram orqali xabar beradi.
  4. Xatolik bo'lsa: so'rovni "failed" deb belgilaydi, skrinshot bilan xabar beradi.

Faqat GitHub Actions ichida ishlaydi (Playwright + ddddocr kerak).
Maxfiy ma'lumotlar OCHIQ repoga/log'ga tushmaydi.

================  DIQQAT  ================
eMaktab "parolni o'zgartirish" sahifasining aniq tuzilishi (URL va input
selektorlar) TASDIQLANMAGAN. Quyidagi PWD_PAGE_URLS va *_SELECTORS ro'yxatlari
eng ehtimoliy variantlarni sinab ko'radi. Haqiqiy sahifaga qarab ularni
moslashtirish kerak bo'lishi mumkin. Skrinshot admin'ga yuboriladi.
=========================================
"""

import os
import sys
import json
import base64
import asyncio
import random
import urllib.request
import zoneinfo
from datetime import datetime

LOGIN_URL = "https://login.emaktab.uz/"

# Parol sahifasi (eMaktab /v2 SPA). Tartib bilan sinaladi.
PWD_PAGE_URLS = [
    "https://emaktab.uz/v2/user/settings?view=password",
    "https://emaktab.uz/v2/user/settings",
    "https://emaktab.uz/user/settings",
]

# Parol tabi/sahifasiga olib boradigan havola matnlari
PWD_LINK_TEXTS = ["login va parol", "parol", "пароль", "password", "sozlama", "настрой"]

# Maydonlar LABEL (yorliq) matni bo'yicha aniqlanadi — /v2 SPA da input name/id
# bo'lmasligi mumkin, shuning uchun yorliq matniga tayanamiz.
LABEL_NEW = "yangi parol"      # "Yangi parol"
LABEL_CONFIRM = "yana yangi"   # "Yana yangi parol"
LABEL_CURRENT = "joriy parol"  # "Joriy parol"

SUBMIT_SELECTORS = [
    'button:has-text("Saqlash")', 'button:has-text("Сохранить")',
    'button[type="submit"]', 'input[type="submit"]',
    'button:has-text("O\'zgartirish")', 'button:has-text("Изменить")',
]

DATA_REPO = os.getenv("DATA_REPO", "kulrangdoppi/AvtoEmaktab-Data")
GITHUB_PAT = os.getenv("GITHUB_PAT", "").strip()
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
SUPER_ADMIN_ID = int(os.getenv("SUPER_ADMIN_ID", "6291811673"))

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MEDIA_DIR = os.path.join(BASE_DIR, "media")


# --------------------------- GitHub (maxfiy repo) ---------------------------

def gh_get_file(filename: str):
    """DATA_REPO dan faylni o'qiydi -> (parsed_json, sha) yoki (None, None)."""
    if not GITHUB_PAT:
        return None, None
    url = f"https://api.github.com/repos/{DATA_REPO}/contents/{filename}"
    req = urllib.request.Request(url, headers={
        "Authorization": f"token {GITHUB_PAT}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "AvtoEmaktab-PwdWorker",
    })
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode())
        content = base64.b64decode(body.get("content", "")).decode("utf-8")
        return json.loads(content), body.get("sha")
    except Exception as e:
        print(f"[GH] {filename} o'qishda xato: {e}")
        return None, None


def gh_put_file(filename: str, data, sha: str, message: str) -> bool:
    """DATA_REPO ga faylni yozadi."""
    if not GITHUB_PAT:
        return False
    url = f"https://api.github.com/repos/{DATA_REPO}/contents/{filename}"
    content_str = json.dumps(data, ensure_ascii=False, indent=2)
    payload = {
        "message": message,
        "content": base64.b64encode(content_str.encode("utf-8")).decode("utf-8"),
    }
    if sha:
        payload["sha"] = sha
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"token {GITHUB_PAT}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "AvtoEmaktab-PwdWorker",
        }, method="PUT")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status in (200, 201)
    except Exception as e:
        print(f"[GH] {filename} yozishda xato: {e}")
        return False


# --------------------------- Telegram xabar ---------------------------

async def notify(bot, text: str, photo_path: str = None):
    try:
        from telegram.constants import ParseMode
        if photo_path and os.path.exists(photo_path):
            with open(photo_path, "rb") as ph:
                await bot.send_photo(chat_id=SUPER_ADMIN_ID, photo=ph, caption=text, parse_mode=ParseMode.HTML)
        else:
            await bot.send_message(chat_id=SUPER_ADMIN_ID, text=text, parse_mode=ParseMode.HTML)
    except Exception as e:
        print(f"[TG] Xabar yuborishda xato: {e}")


# --------------------------- Captcha ---------------------------

def solve_captcha(image_bytes: bytes) -> str:
    try:
        import ddddocr
        ocr = ddddocr.DdddOcr(show_ad=False)
        return (ocr.classification(image_bytes) or "").strip()
    except Exception as e:
        print(f"[CAPTCHA] xato: {e}")
        return ""


# --------------------------- eMaktab oqimi ---------------------------

async def login_emaktab(page, login: str, password: str) -> bool:
    """Berilgan parol bilan eMaktabga kiradi. True = muvaffaqiyat."""
    for attempt in range(1, 4):
        try:
            await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_selector('input[name="login"]', timeout=15000)
            await asyncio.sleep(random.uniform(0.8, 1.4))

            await page.fill('input[name="login"]', "")
            await page.fill('input[name="password"]', "")
            for ch in login:
                await page.type('input[name="login"]', ch, delay=random.randint(60, 110))
            await asyncio.sleep(random.uniform(0.3, 0.7))
            for ch in password:
                await page.type('input[name="password"]', ch, delay=random.randint(60, 110))
            await asyncio.sleep(random.uniform(0.5, 1.0))

            captcha_visible = await page.evaluate(
                "() => { const el = document.querySelector('.login__body__captcha');"
                " return el ? !el.classList.contains('login__body__captcha_hidden') : false; }")
            if captcha_visible:
                cap = await page.evaluate(
                    "async () => { const img = document.querySelector('.login__body__captcha img');"
                    " if (!img) return null; const r = await fetch(img.src);"
                    " const b = await r.arrayBuffer(); return Array.from(new Uint8Array(b)); }")
                if cap:
                    txt = solve_captcha(bytes(cap))
                    if txt:
                        await page.fill('input[name="Captcha.Input"]', txt)
                        await asyncio.sleep(random.uniform(0.3, 0.6))

            await page.click('button[type="submit"], input[type="submit"]')
            await asyncio.sleep(5.0)
            if "login.emaktab.uz" not in page.url:
                return True
            print(f"[LOGIN] {login} — {attempt}-urinish muvaffaqiyatsiz")
            await asyncio.sleep(random.uniform(2, 4))
        except Exception as e:
            print(f"[LOGIN] {login} — {attempt}-urinishda xato: {e}")
            await asyncio.sleep(random.uniform(2, 4))
    return False


async def map_password_fields(page):
    """Har bir password input uchun unga tegishli yorliq matnini qaytaradi (indeks bo'yicha)."""
    try:
        return await page.evaluate(
            "() => {"
            "  const inputs = Array.from(document.querySelectorAll('input[type=\"password\"]'));"
            "  const out = [];"
            "  for (let i = 0; i < inputs.length; i++) {"
            "    let c = inputs[i], label = '';"
            "    for (let up = 0; up < 6 && c; up++) {"
            "      c = c.parentElement; if (!c) break;"
            "      const t = (c.innerText || '').replace(/\\s+/g, ' ').trim();"
            "      if (t && t.length <= 45) { label = t.toLowerCase(); break; }"
            "    }"
            "    out.push(label);"
            "  }"
            "  return out;"
            "}")
    except Exception:
        return []


# eMaktab /v2 sozlamalar sahifasida parol inputlari KO'RINMAS bo'ladi (offset 0),
# shuning uchun Playwright .fill()/.type() ishlamaydi. Qiymatni JS orqali beramiz:
# native value setter + input/change/blur hodisalari (SPA holatini yangilaydi).
_JS_SET_BY_SELECTOR = (
    "([sel, val]) => {"
    "  const el = document.querySelector(sel);"
    "  if (!el) return false;"
    "  const d = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value');"
    "  d.set.call(el, val);"
    "  el.dispatchEvent(new Event('input', {bubbles: true}));"
    "  el.dispatchEvent(new Event('change', {bubbles: true}));"
    "  el.dispatchEvent(new Event('blur', {bubbles: true}));"
    "  return el.value === val;"
    "}"
)
_JS_SET_BY_INDEX = (
    "([idx, val]) => {"
    "  const els = document.querySelectorAll('input[type=\"password\"]');"
    "  const el = els[idx];"
    "  if (!el) return false;"
    "  const d = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value');"
    "  d.set.call(el, val);"
    "  el.dispatchEvent(new Event('input', {bubbles: true}));"
    "  el.dispatchEvent(new Event('change', {bubbles: true}));"
    "  el.dispatchEvent(new Event('blur', {bubbles: true}));"
    "  return el.value === val;"
    "}"
)


async def fill_password_form(page, current_password, new_password):
    """Parol maydonlarini JS orqali to'ldiradi (ko'rinmas inputlar uchun). (ok, usul)."""
    inputs = await page.query_selector_all('input[type="password"]')
    if not inputs:
        return False, "parol maydonlari topilmadi"

    # 1-usul: aniq id lar (#password yangi, #passwordRepeat tasdiq, #oldpassword joriy)
    ok_new = await page.evaluate(_JS_SET_BY_SELECTOR, ["#password", new_password])
    await asyncio.sleep(0.3)
    await page.evaluate(_JS_SET_BY_SELECTOR, ["#passwordRepeat", new_password])
    await asyncio.sleep(0.3)
    ok_old = await page.evaluate(_JS_SET_BY_SELECTOR, ["#oldpassword", current_password])
    await asyncio.sleep(0.3)
    if ok_new and ok_old:
        return True, "id (JS)"

    # 2-usul (zaxira): yorliq bo'yicha indeks aniqlab, JS bilan berish
    labels = await map_password_fields(page)

    def find_idx(key, exclude=None):
        for i, lab in enumerate(labels):
            if key in lab and (exclude is None or exclude not in lab):
                return i
        return -1

    i_new = find_idx(LABEL_NEW, exclude="yana")
    i_confirm = find_idx(LABEL_CONFIRM)
    i_current = find_idx(LABEL_CURRENT)
    if i_new < 0 or i_current < 0:
        # 3-usul (oxirgi zaxira): ekran tartibi [Yangi, Yana yangi, Joriy]
        i_new, i_confirm, i_current = 0, 1, 2

    r_new = await page.evaluate(_JS_SET_BY_INDEX, [i_new, new_password])
    await asyncio.sleep(0.3)
    if 0 <= i_confirm < len(inputs):
        await page.evaluate(_JS_SET_BY_INDEX, [i_confirm, new_password])
        await asyncio.sleep(0.3)
    r_old = await page.evaluate(_JS_SET_BY_INDEX, [i_current, current_password])
    if r_new and r_old:
        return True, f"index JS (new={i_new}, confirm={i_confirm}, current={i_current})"
    return False, f"maydonlarni to'ldirib bo'lmadi (labels={labels})"


_JS_CLICK_SAVE = (
    "() => {"
    "  const bs = Array.from(document.querySelectorAll('button, input[type=submit]'));"
    "  const b = bs.find(x => /saqlash|сохранить|o'zgartir|изменить/i.test((x.innerText || x.value || '')));"
    "  if (!b) return false;"
    "  b.click();"
    "  return true;"
    "}"
)


async def get_current_user_id(page):
    """Joriy foydalanuvchi ID sini oladi (havola yoki localStorage dan). Havola render
    bo'lguncha ~12s kutadi — login tugashi bilan sahifa hali to'liq yuklanmagan bo'lishi mumkin."""
    try:
        if "emaktab.uz/userfeed" not in page.url:
            await page.goto("https://emaktab.uz/userfeed", wait_until="domcontentloaded", timeout=20000)
        for _ in range(12):
            uid = await page.evaluate(
                "() => {"
                "  const pat = /user[=/](\\d{6,})/;"
                "  for (const a of document.querySelectorAll('a[href]')) { const m = (a.getAttribute('href')||'').match(pat); if (m) return m[1]; }"
                "  try { for (let i=0;i<localStorage.length;i++){ const m=(localStorage.key(i)||'').match(/(\\d{10,})/); if (m) return m[1]; } } catch(e){}"
                "  return null;"
                "}")
            if uid:
                return uid
            await asyncio.sleep(1.0)
    except Exception:
        pass
    return None


# Parol formasi dastlab yig'ilgan (collapsed) bo'lishi mumkin: "O'zgartirish" tugmasi
# bosilganda #password/#passwordRepeat/#oldpassword maydonlari ochiladi.
_JS_CLICK_REVEAL = (
    "() => {"
    "  const xs = Array.from(document.querySelectorAll('a, button, span, div'));"
    "  const b = xs.find(x => /^\\s*(o.?zgartir|изменить|сменить|change)/i.test((x.innerText||'').trim())"
    "              && (x.offsetParent || x.getClientRects().length));"
    "  if (!b) return false; b.click(); return true;"
    "}"
)


async def _has_pwd_inputs(page) -> bool:
    try:
        return len(await page.query_selector_all('input[type="password"]')) >= 3
    except Exception:
        return False


async def password_block_reason(page) -> str:
    """eMaktab parol formasini bloklagan bo'lsa sababini qaytaradi (masalan limit)."""
    try:
        txt = await page.evaluate(
            "() => (document.body ? document.body.innerText : '')")
        low = (txt or "").lower()
        if "urinishlar soni oshib" in low or "попыток" in low or "превыш" in low:
            return ("eMaktab parol o'zgartirish urinishlari sonini cheklab qo'ydi "
                    "(limit oshib ketdi) — birozdan so'ng qayta urinib ko'ring.")
    except Exception:
        pass
    return ""


async def open_password_page(page) -> bool:
    """Parolni o'zgartirish sahifasini ochadi va parol maydonlarini ko'rinadigan qiladi."""
    # 0) Joriy foydalanuvchi ID si bilan aniq URL (eng ishonchli)
    uid = await get_current_user_id(page)
    urls = []
    if uid:
        urls.append(f"https://emaktab.uz/v2/user/settings?user={uid}&view=password")
    urls += PWD_PAGE_URLS

    # 1) URL'larni sinab ko'ramiz. Inputlar KO'RINMAS yoki forma yig'ilgan bo'lishi mumkin,
    #    shuning uchun avval poll qilamiz, keyin "O'zgartirish" tugmasini bosib ochamiz.
    for url in urls:
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=25000)
            # 1a) To'g'ridan-to'g'ri forma ochilgan bo'lsa
            for _ in range(8):
                await asyncio.sleep(1.0)
                if await _has_pwd_inputs(page):
                    return True
            # 1b) Forma "O'zgartirish" tugmasi ortida yig'ilgan bo'lsa — ochamiz
            try:
                if await page.evaluate(_JS_CLICK_REVEAL):
                    for _ in range(8):
                        await asyncio.sleep(1.0)
                        if await _has_pwd_inputs(page):
                            return True
            except Exception:
                pass
            # 1c) "Login va parol" tabini bosib ko'ramiz
            for kw in ["Login va parol", "Логин и пароль", "parol"]:
                try:
                    tab = page.get_by_text(kw, exact=False).first
                    if await tab.is_visible():
                        await tab.click(timeout=4000)
                        await asyncio.sleep(1.5)
                        try:
                            await page.evaluate(_JS_CLICK_REVEAL)
                        except Exception:
                            pass
                        for _ in range(6):
                            await asyncio.sleep(1.0)
                            if await _has_pwd_inputs(page):
                                return True
                except Exception:
                    continue
        except Exception:
            continue
    # 1d) eMaktab urinish limitini aniqlagan bo'lsa — zaxira navigatsiyaga o'tmaymiz,
    #     sahifani shu holatda qoldiramiz (change_one aniq sabab xabarini oladi).
    if await password_block_reason(page):
        return False
    # 2) Sahifadagi havolalar orqali qidirish (zaxira)
    try:
        await page.goto("https://emaktab.uz/userfeed", wait_until="domcontentloaded", timeout=20000)
        await asyncio.sleep(1.0)
        for kw in PWD_LINK_TEXTS:
            try:
                link = page.get_by_text(kw, exact=False).first
                if await link.is_visible():
                    await link.click(timeout=5000)
                    await asyncio.sleep(random.uniform(1.0, 2.0))
                    try:
                        await page.evaluate(_JS_CLICK_REVEAL)
                    except Exception:
                        pass
                    await asyncio.sleep(1.0)
                    if await _has_pwd_inputs(page):
                        return True
            except Exception:
                continue
    except Exception:
        pass
    return False


async def change_one(browser, bot, item: dict, students: list) -> dict:
    """Bitta parol o'zgartirish so'rovini bajaradi. item ni yangilab qaytaradi."""
    login = item.get("login", "")
    new_password = item.get("new_password", "")

    stu = next((s for s in students if s.get("login") == login), None)
    # Joriy parol: avval navbat elementidan (test rejimi), bo'lmasa students.json dan.
    current_password = str(item.get("current_password") or (stu.get("password") if stu else "") or "")
    if not current_password:
        item["status"] = "failed"
        item["error"] = "Joriy parol topilmadi (students.json da yo'q va navbatda ko'rsatilmagan)"
        await notify(bot, f"🔴 <b>Parol o'zgartirish xatosi</b>\nLogin: <code>{login}</code>\nSabab: joriy parol topilmadi")
        return item
    os.makedirs(MEDIA_DIR, exist_ok=True)
    shot = os.path.join(MEDIA_DIR, f"pwd_{login}.png")

    context = await browser.new_context(
        viewport={"width": 1280, "height": 720},
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    )
    page = await context.new_page()
    try:
        if not await login_emaktab(page, login, current_password):
            item["status"] = "failed"
            item["error"] = "Joriy parol bilan kira olmadi"
            try:
                await page.screenshot(path=shot, full_page=False)
            except Exception:
                shot = None
            await notify(
                bot,
                f"🔴 <b>Parol o'zgartirish xatosi</b>\n"
                f"Login: <code>{login}</code>\n"
                f"Sabab: JORIY parol noto'g'ri — avval to'g'ri joriy parolni kiriting.",
                shot)
            return item

        if not await open_password_page(page):
            blocked = await password_block_reason(page)
            item["status"] = "failed"
            item["error"] = blocked or "Parol sahifasi topilmadi"
            try:
                await page.screenshot(path=shot, full_page=False)
            except Exception:
                shot = None
            if blocked:
                await notify(
                    bot,
                    f"🟠 <b>Parolni hozir o'zgartirib bo'lmaydi</b>\n"
                    f"Login: <code>{login}</code>\n"
                    f"{blocked}",
                    shot)
            else:
                await notify(
                    bot,
                    f"🟠 <b>Parol sahifasi topilmadi</b>\n"
                    f"Login: <code>{login}</code>\n"
                    f"eMaktab sahifa tuzilishi o'zgargan bo'lishi mumkin — selektorlarni tekshirish kerak.",
                    shot)
            return item

        ok_fill, fill_method = await fill_password_form(page, current_password, new_password)
        await asyncio.sleep(random.uniform(0.4, 0.8))
        if not ok_fill:
            item["status"] = "failed"
            item["error"] = "Parol maydonlari topilmadi"
            try:
                await page.screenshot(path=shot, full_page=False)
            except Exception:
                shot = None
            await notify(bot,
                         f"🟠 <b>Parol maydonlari topilmadi</b>\nLogin: <code>{login}</code>\n"
                         f"<i>Sahifa tuzilishi o'zgargan bo'lishi mumkin — skrinshotni tekshiring.</i>", shot)
            return item
        print(f"[FILL] {login}: {fill_method}")

        # "Saqlash" tugmasi ham ko'rinmas bo'lishi mumkin -> JS orqali bosamiz
        clicked = False
        try:
            clicked = await page.evaluate(_JS_CLICK_SAVE)
        except Exception:
            clicked = False
        if not clicked:
            # Zaxira: oddiy Playwright click
            for sel in SUBMIT_SELECTORS:
                try:
                    btn = await page.query_selector(sel)
                    if btn:
                        await btn.click(timeout=6000, force=True)
                        clicked = True
                        break
                except Exception:
                    continue
        await asyncio.sleep(5.0)

        # eMaktab muvaffaqiyat belgisi: URL da ?...message=passwordsaved
        saved_marker = "passwordsaved" in (page.url or "")

        try:
            await page.screenshot(path=shot, full_page=False)
        except Exception:
            shot = None

        # Xatolik matni (agar bo'lsa)
        err_text = ""
        try:
            err_text = await page.evaluate(
                "() => { const e = document.querySelector('.error, .validation-summary-errors,"
                " .field-validation-error, [class*=\"error\"]');"
                " return e ? (e.innerText||'').trim() : ''; }")
        except Exception:
            pass

        if (clicked or saved_marker) and not err_text:
            # Yangi parol bilan qayta kirishni tekshiramiz
            await context.close()
            context = await browser.new_context()
            page = await context.new_page()
            relogin_ok = await login_emaktab(page, login, new_password)
            if relogin_ok:
                item["status"] = "done"
                item.pop("error", None)
                # students.json dagi parolni yangilaymiz (agar bu o'quvchi bo'lsa)
                if stu is not None:
                    stu["password"] = new_password
                await notify(
                    bot,
                    f"🟢 <b>Parol muvaffaqiyatli o'zgartirildi!</b>\n"
                    f"Login: <code>{login}</code>\n"
                    f"Yangi parol bilan kirish tasdiqlandi ✅\n"
                    f"<i>students.json yangilandi.</i>")
                return item
            else:
                item["status"] = "failed"
                item["error"] = "O'zgartirgandan keyin yangi parol bilan kira olmadi"
                await notify(
                    bot,
                    f"🟠 <b>Noaniq natija</b>\nLogin: <code>{login}</code>\n"
                    f"Forma yuborildi, ammo yangi parol bilan kirib bo'lmadi. Qo'lda tekshiring.",
                    shot)
                return item
        else:
            item["status"] = "failed"
            item["error"] = err_text or "Forma yuborilmadi"
            await notify(
                bot,
                f"🔴 <b>Parol o'zgartirilmadi</b>\nLogin: <code>{login}</code>\n"
                f"eMaktab xabari: <code>{(err_text or 'nomaʼlum')[:120]}</code>",
                shot)
            return item
    except Exception as e:
        item["status"] = "failed"
        item["error"] = str(e)[:200]
        await notify(bot, f"🔴 <b>Kutilmagan xato</b>\nLogin: <code>{login}</code>\n<code>{str(e)[:150]}</code>")
        return item
    finally:
        try:
            await context.close()
        except Exception:
            pass


async def run():
    if not GITHUB_PAT:
        print("GITHUB_PAT yo'q — to'xtatildi.")
        return
    from telegram import Bot
    bot = Bot(token=BOT_TOKEN) if BOT_TOKEN else None

    queue, q_sha = gh_get_file("password_change_queue.json")
    if queue is None:
        queue, q_sha = [], None
    students, s_sha = gh_get_file("students.json")
    if students is None:
        print("students.json o'qib bo'lmadi — to'xtatildi.")
        return

    pending = [q for q in queue if q.get("status") == "pending"]
    if not pending:
        print("Navbatda bajariladigan so'rov yo'q.")
        return

    print(f"{len(pending)} ta parol o'zgartirish so'rovi topildi.")
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=["--no-sandbox"])
        for item in pending:
            await change_one(browser, bot, item, students)
            await asyncio.sleep(random.uniform(3, 6))
        await browser.close()

    # students.json ni yangilaymiz (muvaffaqiyatli o'zgarishlar bilan)
    _, s_sha_now = gh_get_file("students.json")
    gh_put_file("students.json", students, s_sha_now, "fix(student): sync passwords after emaktab change")

    # Bajarilgan so'rovlarni navbatdan olib tashlaymiz, "failed" larni qoldiramiz
    remaining = [q for q in queue if q.get("status") != "done"]
    _, q_sha_now = gh_get_file("password_change_queue.json")
    gh_put_file("password_change_queue.json", remaining, q_sha_now, "chore(pwd): clear processed password changes")
    print("Tugadi.")


if __name__ == "__main__":
    asyncio.run(run())
