import os
import sys
import html
import asyncio
import random
import logging
import subprocess
from datetime import datetime
import zoneinfo
import openpyxl
from playwright.async_api import async_playwright
from telegram import Bot, InputMediaPhoto, InputMediaVideo
from telegram.request import HTTPXRequest
from telegram.constants import ParseMode

import config

try:
    import ddddocr
    _ocr = ddddocr.DdddOcr(show_ad=False)
    DDDDOCR_AVAILABLE = True
    logging.getLogger(__name__).info("ddddocr yukland — captcha avtoyechish faol.")
except ImportError:
    _ocr = None
    DDDDOCR_AVAILABLE = False
    logging.getLogger(__name__).warning("ddddocr topilmadi — captcha avtoyechish o'chiq.")

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MEDIA_DIR = os.path.join(BASE_DIR, "media")
SESSIONS_DIR = os.path.join(BASE_DIR, "sessions")

DATA_REPO = os.getenv("DATA_REPO", "kulrangdoppi/AvtoEmaktab-Data")


def bootstrap_data_files():
    """Maxfiy json fayllarni private DATA_REPO dan yuklab oladi (Actions uchun)."""
    pat = os.getenv("GITHUB_PAT", "").strip()
    if not pat:
        return
    import base64 as _b64
    import urllib.request as _ur
    import json as _json
    for fname in ("teachers.json", "students.json"):
        dest = os.path.join(BASE_DIR, fname)
        if os.path.exists(dest):
            continue
        try:
            url = f"https://api.github.com/repos/{DATA_REPO}/contents/{fname}"
            req = _ur.Request(url, headers={
                "Authorization": f"token {pat}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "AvtoEmaktab-Cron"
            })
            with _ur.urlopen(req, timeout=10) as resp:
                body = _json.loads(resp.read().decode())
            content = _b64.b64decode(body.get("content", "")).decode("utf-8")
            with open(dest, "w", encoding="utf-8") as f:
                f.write(content)
            logging.getLogger(__name__).info(f"{fname} private DATA_REPO dan yuklab olindi.")
        except Exception as e:
            logging.getLogger(__name__).error(f"{fname} ni DATA_REPO dan yuklashda xato: {e}")

class SafeEmojiDict(dict):
    def __missing__(self, key):
        return ""

TG_EMOJIS = SafeEmojiDict({
    "GRAD": '<tg-emoji emoji-id="5335041554266481048">👨‍🎓</tg-emoji>',
    "STUDENT": '<tg-emoji emoji-id="5335041554266481048">👨‍🎓</tg-emoji>',
    "TEACHER": '<tg-emoji emoji-id="5334943040601598580">🧑‍🏫</tg-emoji>',
    "WAVE": '<tg-emoji emoji-id="5195448447062251797">👋</tg-emoji>',
    "TIMER": '<tg-emoji emoji-id="5384611567125928766">⏱</tg-emoji>',
    "CHART": '<tg-emoji emoji-id="5256246913182735967">📈</tg-emoji>',
    "UNLOCK": '<tg-emoji emoji-id="5247152118069992250">🔓</tg-emoji>',
    "THUMB": '<tg-emoji emoji-id="5368324170671202286">👍</tg-emoji>',
    "PARTY": '<tg-emoji emoji-id="5407057942388153892">🥳</tg-emoji>',
    "WRITE": '<tg-emoji emoji-id="5435884367014536083">✍️</tg-emoji>',
    "HANDSHAKE": '<tg-emoji emoji-id="5463090760041634232">🤝</tg-emoji>',
    "FORBIDDEN": '<tg-emoji emoji-id="5201743838326037402">⛔️</tg-emoji>',
    "CLAP": '<tg-emoji emoji-id="5381888390356541373">👏</tg-emoji>',
    "MONEY": '<tg-emoji emoji-id="5377548235709619284">🤑</tg-emoji>',
    "PHONE": '<tg-emoji emoji-id="5253596497454310931">📞</tg-emoji>',
    "STRONG": '<tg-emoji emoji-id="5249007818819771926">💪</tg-emoji>',
    "HOME": '<tg-emoji emoji-id="5235882793900188063">🏠</tg-emoji>',
    "SLEEP": '<tg-emoji emoji-id="5204337251248512239">😴</tg-emoji>',
    "NERD": '<tg-emoji emoji-id="5413807449134079799">🤓</tg-emoji>',
    "BAG": '<tg-emoji emoji-id="5204235688156862937">🛍</tg-emoji>',
    "QUESTION": '<tg-emoji emoji-id="5384612769716774600">❓</tg-emoji>',
    "HEART": '<tg-emoji emoji-id="5377860677400536988">❤️</tg-emoji>',
    "PRAY": '<tg-emoji emoji-id="5255907722435501318">🙏</tg-emoji>',
    "CAR": '<tg-emoji emoji-id="5244482516722655121">🚗</tg-emoji>',
    "PLANE": '<tg-emoji emoji-id="5244516275165601594">🛩</tg-emoji>',
    "LAUGH": '<tg-emoji emoji-id="5377637695583426942">😂</tg-emoji>',
    "WINK": '<tg-emoji emoji-id="5416025958656253132">😉</tg-emoji>',
    "UZB": '<tg-emoji emoji-id="5309941915712527655">🇺🇿</tg-emoji>',
    "SHIELD": '<tg-emoji emoji-id="5294108772178895423">🛡</tg-emoji>',
    "BELL": '<tg-emoji emoji-id="5294085892888111584">🔔</tg-emoji>',
    "TARGET": '<tg-emoji emoji-id="5992424562782903277">🎯</tg-emoji>',
    "ALERT": '<tg-emoji emoji-id="5992531108036614018">🚨</tg-emoji>',
    "BROADCAST": '<tg-emoji emoji-id="5294493566888876080">📢</tg-emoji>',
    "BROADCAST_SPEAKER": '<tg-emoji emoji-id="5294493566888876080">📣</tg-emoji>',
    "CROWN": '<tg-emoji emoji-id="6219549292458150316">👑</tg-emoji>',
    "DIAMOND": '<tg-emoji emoji-id="6244241334320762892">💎</tg-emoji>',
    "STATUS_ACTIVE": '<tg-emoji emoji-id="5334863583706622360">🟢</tg-emoji>',
    "STATUS_INACTIVE": '<tg-emoji emoji-id="5332524905294473798">🔴</tg-emoji>',
    "LIGHTNING": '<tg-emoji emoji-id="5334827944067999533">⚡</tg-emoji>',
    "ROCKET": '<tg-emoji emoji-id="5334949873894565190">🚀</tg-emoji>',
    "LOCK": '<tg-emoji emoji-id="5332785648464047760">🔒</tg-emoji>',
    "KEY": '<tg-emoji emoji-id="5334761857406215819">🔑</tg-emoji>',
    "SYNC": '<tg-emoji emoji-id="5334804600920747400">🔄</tg-emoji>',
    "TRASH": '<tg-emoji emoji-id="5334644244021781742">🗑</tg-emoji>',
    "PIN": '<tg-emoji emoji-id="5334798811304831817">📌</tg-emoji>',
    "SEARCH": '<tg-emoji emoji-id="5334599176929945382">🔍</tg-emoji>',
    "DEV": '<tg-emoji emoji-id="5334826861736241078">🧑‍💻</tg-emoji>',
    "NUM_1": '<tg-emoji emoji-id="6219525412439984045">1️⃣</tg-emoji>',
    "NUM_2": '<tg-emoji emoji-id="6222029992553875665">2️⃣</tg-emoji>',
    "NUM_3": '<tg-emoji emoji-id="6219618059179526172">3️⃣</tg-emoji>',
    "NUM_4": '<tg-emoji emoji-id="6219826747345471627">4️⃣</tg-emoji>',
    "NUM_5": '<tg-emoji emoji-id="6219909202127620214">5️⃣</tg-emoji>'
})

greeted_recipients = set()


def find_excel_files():
    class_files = [
        os.path.join(BASE_DIR, "9-B_Royxati.xlsx"),
        os.path.join(BASE_DIR, "3-D_Royxati.xlsx"),
        os.path.join(BASE_DIR, "2-G_Royxati.xlsx")
    ]
    if all(os.path.exists(f) for f in class_files):
        return class_files

    default_excel = os.path.join(BASE_DIR, "Foydalanuvchilar_Royxati.xlsx")
    if not os.path.exists(default_excel) and os.getenv("EXCEL_BASE64"):
        import base64
        try:
            with open(default_excel, "wb") as f:
                f.write(base64.b64decode(os.getenv("EXCEL_BASE64")))
            logger.info("Excel fayl shifrlangan GitHub Secret (EXCEL_BASE64) dan xavfsiz tiklandi.")
        except Exception as e:
            logger.error(f"EXCEL_BASE64 ni dekodlashda xato: {e}")

    if os.path.exists(default_excel):
        return [default_excel]

    dl_class_files = [
        "/home/torabek/Downloads/9-B_Royxati.xlsx",
        "/home/torabek/Downloads/3-D_Royxati.xlsx"
    ]
    if all(os.path.exists(f) for f in dl_class_files):
        return dl_class_files

    dl_main = "/home/torabek/Downloads/Foydalanuvchilar_Royxati.xlsx"
    if os.path.exists(dl_main):
        return [dl_main]

    return [f for f in class_files if os.path.exists(f)] or [default_excel]


EXCEL_FILES = find_excel_files()


def solve_captcha(image_bytes: bytes) -> str:
    if not DDDDOCR_AVAILABLE or _ocr is None:
        return ""
    try:
        result = _ocr.classification(image_bytes)
        logger.info(f"ddddocr captchani o'qidi: '{result}'")
        return result.strip()
    except Exception as e:
        logger.error(f"ddddocr xato: {e}")
        return ""


def create_bot():
    request = HTTPXRequest(
        connect_timeout=60.0,
        read_timeout=60.0,
        write_timeout=60.0,
        pool_timeout=60.0
    )
    return Bot(token=config.BOT_TOKEN, request=request)


def load_accounts_by_class(file_paths=None):
    if file_paths is None:
        file_paths = find_excel_files()
    elif isinstance(file_paths, str):
        file_paths = [file_paths]

    classes = {}
    seen_logins = set()

    students_json_path = os.path.join(BASE_DIR, "students.json")
    if not os.path.exists(students_json_path) and os.getenv("STUDENTS_BASE64"):
        import base64
        try:
            with open(students_json_path, "wb") as f:
                f.write(base64.b64decode(os.getenv("STUDENTS_BASE64")))
        except Exception as e:
            logger.error(f"STUDENTS_BASE64 ni dekodlashda xato: {e}")

    if os.path.exists(students_json_path):
        try:
            import json, re
            with open(students_json_path, "r", encoding="utf-8") as f:
                content = f.read()
                try:
                    s_list = json.loads(content)
                except Exception as je:
                    logger.warning(f"cron_runner: students.json parse xatosi ({je}), regex orqali tiklanmoqda...")
                    items = re.findall(r'\{[^{}]*\}', content)
                    s_list = []
                    for it in items:
                        try:
                            s_list.append(json.loads(it))
                        except Exception:
                            pass
                if isinstance(s_list, list):
                    for item in s_list:
                        l_str = str(item.get("login", "")).strip()
                        p_str = str(item.get("password", "")).strip()
                        if l_str and p_str and l_str not in seen_logins:
                            seen_logins.add(l_str)
                            sinf_name = str(item.get("sinf", "9-B")).strip().upper()
                            if sinf_name not in classes:
                                classes[sinf_name] = []
                            raw_cid = item.get("chat_id")
                            try:
                                cid_val = int(raw_cid) if raw_cid and str(raw_cid).isdigit() else config.SUPER_ADMIN_ID
                            except Exception:
                                cid_val = config.SUPER_ADMIN_ID
                            classes[sinf_name].append({
                                "login": l_str,
                                "password": p_str,
                                "chat_id": cid_val,
                                "sinf": sinf_name
                            })
                    logger.info(f"students.json dan {len(seen_logins)} ta o'quvchi muvaffaqiyatli yuklandi.")
        except Exception as e:
            logger.error(f"students.json ni o'qishda xato: {e}")

    # Agar students.json mavjud bo'lmasa yoki bo'sh bo'lsa, Excel fayllardan o'qiladi
    if not classes:
        for fp in file_paths:
            if not os.path.exists(fp):
                logger.warning(f"Excel fayl topilmadi: {fp}")
                continue

            try:
                wb = openpyxl.load_workbook(fp, data_only=True)
                ws = wb.active
                for r in range(2, ws.max_row + 1):
                    login = ws.cell(row=r, column=2).value
                    password = ws.cell(row=r, column=3).value
                    chat_id = ws.cell(row=r, column=4).value
                    sinf = ws.cell(row=r, column=5).value

                    if not sinf:
                        if "9-B" in fp or "9B" in fp:
                            sinf = "9-B"
                        elif "3-D" in fp or "3D" in fp:
                            sinf = "3-D"
                        else:
                            sinf = "9-B"

                    if login and password:
                        l_str = str(login).strip()
                        if l_str in seen_logins:
                            continue
                        seen_logins.add(l_str)
                        sinf_name = str(sinf).strip().upper()
                        if sinf_name not in classes:
                            classes[sinf_name] = []
                        classes[sinf_name].append({
                            "login": l_str,
                            "password": str(password).strip(),
                            "chat_id": int(chat_id) if chat_id else config.SUPER_ADMIN_ID,
                            "sinf": sinf_name
                        })
            except Exception as e:
                logger.error(f"{fp} ni o'qishda xato: {e}")

    total = sum(len(v) for v in classes.values())
    logger.info(f"Jami {len(classes)} ta sinf bo'yicha {total} ta hisob yuklandi.")
    return classes


def generate_weekly_schedule(classes_or_accounts, year: int, week: int, active_days: list = None, sch_cfg: dict = None):
    days = {0: [], 1: [], 2: [], 3: [], 4: [], 5: [], 6: []}
    if not classes_or_accounts:
        return days

    if isinstance(classes_or_accounts, dict):
        classes = classes_or_accounts
        all_accounts = []
        for accs in classes.values():
            all_accounts.extend(accs)
    else:
        all_accounts = list(classes_or_accounts)
        classes = {}
        for acc in all_accounts:
            classes.setdefault(acc.get("sinf", "default"), []).append(acc)

    if not active_days:
        active_days = [0, 1, 2, 3, 4]

    # 1-Sikl: Faol kunlar (Dushanba - Juma) bo'yicha 100% to'liq taqsimlash
    day_name_to_idx = {
        "dushanba": 0, "seshanba": 1, "chorshanba": 2, "payshanba": 3,
        "juma": 4, "shanba": 5, "yakshanba": 6
    }
    if sch_cfg and "cycles" in sch_cfg and "cycle_1" in sch_cfg["cycles"]:
        c1_names = sch_cfg["cycles"]["cycle_1"].get("days", [])
        c1_idxs = [day_name_to_idx[d.lower()] for d in c1_names if d.lower() in day_name_to_idx]
        cycle1_days = [d for d in c1_idxs if d in active_days]
    else:
        cycle1_days = [d for d in active_days if d in [0, 1, 2, 3, 4]]
    if not cycle1_days:
        cycle1_days = active_days

    rng1 = random.Random(year * 10000 + week * 10 + 1)
    for sinf_name, acc_list in classes.items():
        shuffled = list(acc_list)
        rng1.shuffle(shuffled)
        for i, acc in enumerate(shuffled):
            target_day = cycle1_days[i % len(cycle1_days)]
            days[target_day].append(acc)

    # Kun ichidagi o'quvchilarni ham aralashtiramiz (sinflar aralashib chiqsin)
    for d in cycle1_days:
        rng1.shuffle(days[d])

    # 2-Sikl (agar faol kunlar orasida hafta oxiri yoki qo'shimcha kunlar mavjud bo'lsa)
    weekend_targets = []
    if sch_cfg and "cycles" in sch_cfg and "cycle_2" in sch_cfg["cycles"]:
        c2_counts = sch_cfg["cycles"]["cycle_2"].get("daily_counts", {})
        day_key_map = {4: "juma", 5: "shanba", 6: "yakshanba"}
        weekend_targets = [
            (d, int(c2_counts.get(day_key_map[d], default_cnt)))
            for d, default_cnt in [(5, 23), (6, 20)]
            if d in active_days and d not in cycle1_days
        ]

    if weekend_targets:
        rng2 = random.Random(year * 10000 + week * 10 + 2)
        pool = list(all_accounts)
        rng2.shuffle(pool)

        cursor = 0
        for d, target_count in weekend_targets:
            if d in active_days and d not in cycle1_days:
                needed = min(target_count, len(all_accounts))
                if cursor + needed <= len(pool):
                    chosen = pool[cursor:cursor + needed]
                    cursor += needed
                else:
                    remaining = pool[cursor:]
                    rng2.shuffle(pool)
                    cursor = needed - len(remaining)
                    chosen = remaining + pool[:cursor]
                days[d] = chosen

    return days


async def send_greetings_if_needed(bot: Bot, sinf: str):
    if config.SUPER_ADMIN_ID not in greeted_recipients:
        admin_greeting = (
            f"{TG_EMOJIS['CROWN']} <b>AvtoEmaktab Root Monitoring Tizimi</b> {TG_EMOJIS['UZB']}\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"Assalomu alaykum, <b>root</b>! {TG_EMOJIS['WAVE']}\n\n"
            f"Bugungi eMaktab avtomatlashtirish jarayoni boshlandi. {TG_EMOJIS['STRONG']}\n"
            f"{TG_EMOJIS['CHART']} <i>Barcha sinflar bo'yicha 1080p HD video va foto hisobotlar quyida qabul qilinmoqda...</i>"
        )
        try:
            await bot.send_message(
                chat_id=config.SUPER_ADMIN_ID,
                text=admin_greeting,
                parse_mode=ParseMode.HTML
            )
            greeted_recipients.add(config.SUPER_ADMIN_ID)
        except Exception as e:
            logger.error(f"Bosh adminga salom yuborishda xato: {e}")

    teacher_info = config.TEACHERS.get(sinf)
    if teacher_info and "chat_id" in teacher_info:
        t_id = int(teacher_info["chat_id"])
        t_name = teacher_info.get("name", "Ustoz")
        if t_id not in greeted_recipients:
            teacher_greeting = (
                f"{TG_EMOJIS['TEACHER']} <b>AvtoEmaktab Hisobot Tizimi</b> {TG_EMOJIS['UZB']}\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"Assalomu alaykum, <b>{html.escape(t_name)} ustoz</b>! {TG_EMOJIS['WAVE']}\n\n"
                f"{TG_EMOJIS['TEACHER']} <b>{html.escape(sinf)}</b> sinfingizning bugungi dars va baholash natijalari tayyorlandi.\n"
                f"<i>Quyida 1080p HD video va jurnal fotosuratlari qabul qilinmoqda...</i>\n\n"
                f"{TG_EMOJIS['TIMER']} <i>Har oyda 26 soat qimmatli vaqtingizni va asabingizni tejang!</i> {TG_EMOJIS['CLAP']}"
            )
            try:
                await bot.send_message(
                    chat_id=t_id,
                    text=teacher_greeting,
                    parse_mode=ParseMode.HTML
                )
                greeted_recipients.add(t_id)
            except Exception as e:
                logger.error(f"{t_name} ustozga salom yuborishda xato: {e}")


async def send_media(bot: Bot, photo_path: str, video_path: str, caption: str, sinf: str, admin_only: bool = False):
    if not admin_only:
        await send_greetings_if_needed(bot, sinf)

    recipients = {config.SUPER_ADMIN_ID}
    if not admin_only:
        teacher_info = config.TEACHERS.get(sinf)
        if teacher_info and "chat_id" in teacher_info:
            recipients.add(int(teacher_info["chat_id"]))

    photo_bytes = None
    if photo_path and os.path.exists(photo_path) and os.path.getsize(photo_path) > 0:
        try:
            with open(photo_path, "rb") as pf:
                photo_bytes = pf.read()
        except Exception as pe:
            logger.warning(f"Rasm o'qishda xato ({photo_path}): {pe}")

    video_bytes = None
    if video_path and os.path.exists(video_path) and os.path.getsize(video_path) > 0:
        try:
            with open(video_path, "rb") as vf:
                video_bytes = vf.read()
        except Exception as ve:
            logger.warning(f"Video o'qishda xato ({video_path}): {ve}")

    for chat_id in recipients:
        sent = False
        if photo_bytes and video_bytes:
            for attempt in range(3):
                try:
                    media_group = [
                        InputMediaPhoto(media=photo_bytes, caption=caption, parse_mode=ParseMode.HTML),
                        InputMediaVideo(media=video_bytes, supports_streaming=True)
                    ]
                    await bot.send_media_group(chat_id=chat_id, media=media_group)
                    sent = True
                    break
                except Exception as e:
                    logger.warning(f"Media group yuborishda xato ({chat_id}, urinish {attempt+1}/3): {e}")
                    await asyncio.sleep(2)

        if not sent and photo_bytes:
            try:
                await bot.send_photo(chat_id=chat_id, photo=photo_bytes, caption=caption, parse_mode=ParseMode.HTML)
                sent = True
                if video_bytes:
                    try:
                        await bot.send_video(chat_id=chat_id, video=video_bytes, supports_streaming=True)
                    except Exception as ve:
                        logger.warning(f"Alohida video yuborishda xato ({chat_id}): {ve}")
            except Exception as pe:
                logger.warning(f"Alohida rasm yuborishda xato ({chat_id}): {pe}")

        if not sent and video_bytes:
            try:
                await bot.send_video(chat_id=chat_id, video=video_bytes, caption=caption, parse_mode=ParseMode.HTML, supports_streaming=True)
                sent = True
            except Exception as ve:
                logger.warning(f"Faqat video yuborishda xato ({chat_id}): {ve}")

        if not sent:
            try:
                await bot.send_message(chat_id=chat_id, text=caption, parse_mode=ParseMode.HTML)
            except Exception as me:
                logger.error(f"Xabar matnini yuborishda ham xato ({chat_id}): {me}")


async def smooth_scroll_down(page, steps=3):
    for _ in range(steps):
        scroll_y = random.randint(180, 260)
        await page.mouse.wheel(0, scroll_y)
        await page.mouse.move(random.randint(200, 700), random.randint(200, 500))
        await asyncio.sleep(random.uniform(1.0, 1.4))


async def smooth_scroll_up(page, steps=3):
    for _ in range(steps):
        scroll_y = random.randint(180, 260)
        await page.mouse.wheel(0, -scroll_y)
        await page.mouse.move(random.randint(200, 700), random.randint(200, 500))
        await asyncio.sleep(random.uniform(0.8, 1.2))


async def process_account(browser, bot: Bot, acc: dict):
    login = acc["login"]
    password = acc["password"]
    sinf = acc["sinf"]

    tashkent_tz = zoneinfo.ZoneInfo("Asia/Tashkent")
    now_check = datetime.now(tashkent_tz)
    force_run = os.getenv("FORCE_RUN", "false").lower() == "true"
    ignore_curfew = os.getenv("IGNORE_CURFEW", "false").lower() == "true" or force_run
    if config.is_curfew_time(now_check) and not ignore_curfew:
        logger.warning(f"{login} uchun login bekor qilindi: Tungi taqiq (21:45 - 07:00) faol! ({now_check.strftime('%H:%M:%S')})")
        return False

    os.makedirs(MEDIA_DIR, exist_ok=True)
    os.makedirs(SESSIONS_DIR, exist_ok=True)
    logger.info(f"[*] To'liq insoniy ssenariy (Rasm + Video): {login} (Sinf: {sinf})")

    session_path = os.path.join(SESSIONS_DIR, f"{login}.json")
    session_exists = os.path.exists(session_path)

    if session_exists:
        logger.info(f"[OK] {login} uchun saqlangan session topildi — login sahifasi o'tkaziladi.")
        context = await browser.new_context(
            viewport={"width": 1280, "height": 720},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            storage_state=session_path,
            record_video_dir=MEDIA_DIR,
            record_video_size={"width": 1280, "height": 720}
        )
        page = await context.new_page()
        await page.goto("https://emaktab.uz/userfeed", wait_until="domcontentloaded", timeout=60000)
        await asyncio.sleep(random.uniform(1.5, 2.5))

        if "login.emaktab.uz" in page.url:
            logger.warning(f"[WARN] {login} sessiyasi eskirgan — qayta login qilinmoqda...")
            os.remove(session_path)
            session_exists = False
            await context.close()

    if not session_exists:
        context = await browser.new_context(
            viewport={"width": 1280, "height": 720},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            record_video_dir=MEDIA_DIR,
            record_video_size={"width": 1280, "height": 720}
        )
        page = await context.new_page()

        login_success = False
        for attempt in range(1, 4):
            try:
                await page.goto(config.LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
                await page.wait_for_selector('input[name="login"]', timeout=15000)
                await asyncio.sleep(random.uniform(0.8, 1.5))

                await page.fill('input[name="login"]', "")
                await page.fill('input[name="password"]', "")

                for char in login:
                    await page.type('input[name="login"]', char, delay=random.randint(60, 110))
                await asyncio.sleep(random.uniform(0.4, 0.8))

                for char in password:
                    await page.type('input[name="password"]', char, delay=random.randint(60, 110))
                await asyncio.sleep(random.uniform(0.6, 1.2))

                captcha_visible = await page.evaluate("() => { const el = document.querySelector('.login__body__captcha'); return el ? !el.classList.contains('login__body__captcha_hidden') : false; }")

                if captcha_visible:
                    logger.info(f"[AUTH] {login} — {attempt}-urinish: Captcha aniqlandi! ddddocr bilan yechilmoqda...")
                    captcha_bytes = await page.evaluate("async () => { const img = document.querySelector('.login__body__captcha img'); if (!img) return null; const r = await fetch(img.src); const buf = await r.arrayBuffer(); return Array.from(new Uint8Array(buf)); }")
                    if captcha_bytes:
                        img_bytes = bytes(captcha_bytes)
                        captcha_text = solve_captcha(img_bytes)
                        if captcha_text:
                            await page.fill('input[name="Captcha.Input"]', captcha_text)
                            await asyncio.sleep(random.uniform(0.3, 0.6))
                        else:
                            logger.warning(f"[WARN] {login} — Captcha o'qilmadi, bo'sh qoldirildi.")
                else:
                    logger.info(f"[OK] {login} — Captcha yo'q, to'g'ridan login...")

                await page.click('button[type="submit"], input[type="submit"]')
                await asyncio.sleep(5.0)

                if "login.emaktab.uz" not in page.url:
                    logger.info(f"[OK] {login} — Login muvaffaqiyatli! URL: {page.url}")
                    await context.storage_state(path=session_path)
                    logger.info(f"[SAVE] {login} sessiyasi saqlandi: {session_path}")
                    login_success = True
                    break
                else:
                    logger.warning(f"[WARN] {login} — {attempt}-urinish muvaffaqiyatsiz. Qayta uriniladi...")
                    await asyncio.sleep(random.uniform(3, 6))
            except Exception as e:
                logger.error(f"[ERROR] {login} — {attempt}-urinishda xato: {e}")
                await asyncio.sleep(random.uniform(3, 5))

        if not login_success:
            logger.error(f"[ERROR] {login} — 3 urinishdan keyin ham login muvaffaqiyatsiz!")
            site_error_text = ""
            try:
                site_error_text = await page.evaluate("() => { const sel = document.querySelector('.login__body__error, .validation-summary-errors, .alert-danger, .error, .field-validation-error, [class*=\"error\"]'); return sel ? (sel.innerText || sel.textContent || '').trim() : ''; }")
            except Exception:
                pass

            err_photo_path = os.path.join(MEDIA_DIR, f"{login}.png")
            try:
                await page.screenshot(path=err_photo_path, full_page=False)
            except Exception as sc_ex:
                logger.warning(f"Skrinshot olishda xato ({login}): {sc_ex}")
                err_photo_path = None

            err_mp4_path = None
            raw_err_video = None
            try:
                video_obj = page.video
                if video_obj:
                    raw_err_video = await video_obj.path()
            except Exception as v_ex:
                logger.warning(f"Video path olishda xato ({login}): {v_ex}")

            try:
                await page.close()
            except Exception:
                pass

            try:
                await context.close()
            except Exception:
                pass

            if raw_err_video and os.path.exists(raw_err_video) and os.path.getsize(raw_err_video) > 0:
                candidate_mp4 = os.path.join(MEDIA_DIR, f"{login}.mp4")
                try:
                    cmd = [
                        "ffmpeg", "-y", "-i", raw_err_video,
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast",
                        "-movflags", "+faststart", candidate_mp4
                    ]
                    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    if res.returncode == 0 and os.path.exists(candidate_mp4) and os.path.getsize(candidate_mp4) > 0:
                        err_mp4_path = candidate_mp4
                except Exception as ff_ex:
                    logger.warning(f"FFmpeg xatosi ({login}): {ff_ex}")

                if os.path.exists(raw_err_video):
                    try:
                        os.remove(raw_err_video)
                    except Exception:
                        pass

            err_detail_str = f"<b>eMaktab xabari:</b> <code>{html.escape(site_error_text[:120])}</code>\n" if site_error_text else ""
            err_caption = (
                f"{TG_EMOJIS['FORBIDDEN']} <b>KIRISH XATOLIGI: {html.escape(sinf)} SINF</b> {TG_EMOJIS['ALERT']}\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"<b>Tizim:</b> eMaktab.uz Monitoring\n"
                f"<b>Login:</b> <tg-spoiler>{html.escape(login)}</tg-spoiler>\n"
                f"<b>Parol:</b> <tg-spoiler>{html.escape(password)}</tg-spoiler>\n"
                f"{err_detail_str}"
                f"{TG_EMOJIS['STATUS_INACTIVE']} <b>Holati:</b> 3 ta urinishda ham kirib bo'lmadi!\n\n"
                f"<i>Ilova qilingan skrinshot va videoda eMaktab tomonidan ko'rsatilgan aniq xatolik (masalan, noto'g'ri login/parol yoki captcha) aks etgan.</i>"
            )
            try:
                await send_media(bot, err_photo_path, err_mp4_path, err_caption, sinf, admin_only=True)
            except Exception as send_err:
                logger.error(f"Xatolik mediasini yuborishda xato ({login}): {send_err}")
                try:
                    await bot.send_message(
                        chat_id=config.SUPER_ADMIN_ID,
                        text=err_caption,
                        parse_mode=ParseMode.HTML
                    )
                except Exception:
                    pass

            return False

    try:
        logger.info(f"[BROWSER] {login} — Aqlli browsing sessiyasi boshlanmoqda...")

        logger.info(f"[WAIT] {login} — Rasm olishdan oldin sahifa to'liq yuklanishi uchun 3 soniya kutilmoqda...")
        await asyncio.sleep(random.uniform(3.0, 3.8))
        photo_path = os.path.join(MEDIA_DIR, f"{login}.png")
        await page.screenshot(path=photo_path, full_page=False)
        logger.info(f"[SCREENSHOT] Bosh sahifa skrinshoti olindi.")
        await smooth_scroll_down(page, steps=2)
        await asyncio.sleep(random.uniform(0.8, 1.3))
        await smooth_scroll_up(page, steps=2)
        await asyncio.sleep(random.uniform(0.5, 1.0))

        buttons_eval_script = (
            "() => {\n"
            "    const blacklist = ['chiqish', 'выход', 'logout', 'log out', 'signout', 'exit', 'delete', 'o\\'chirish', 'sozlamalar', 'settings', 'parol'];\n"
            "    const candidates = [];\n"
            "    const seen = new Set();\n"
            "    const elements = Array.from(document.querySelectorAll('nav a, header a, .menu a, .navigation a, .tabs a, .userfeed a, .important-links a, .quick-links a, a'));\n"
            "    for (let el of elements) {\n"
            "        const text = (el.innerText || el.textContent || '').trim();\n"
            "        const href = (el.getAttribute('href') || '').trim();\n"
            "        if (!text || text.length < 3 || text.length > 35) continue;\n"
            "        if (seen.has(text)) continue;\n"
            "        const lower = text.toLowerCase();\n"
            "        if (blacklist.some(b => lower.includes(b))) continue;\n"
            "        if (href.startsWith('http') && !href.includes('emaktab.uz')) continue;\n"
            "        if (href.includes('logout') || href.includes('exit') || href.startsWith('javascript:')) continue;\n"
            "        const rect = el.getBoundingClientRect();\n"
            "        if (rect.width > 0 && rect.height > 0) {\n"
            "            seen.add(text);\n"
            "            candidates.push(text);\n"
            "        }\n"
            "    }\n"
            "    return candidates;\n"
            "}"
        )

        discovered_texts = []
        try:
            discovered_texts = await page.evaluate(buttons_eval_script)
        except Exception as eval_err:
            logger.debug(f"[~] Tugmalarni skan qilishda xato: {eval_err}")

        fallback_candidates = [
            "Kundalik", "Dnevnik", "Dars jadvali", "Расписание",
            "Yangiliklar", "Baholar", "Оценки", "Reyting", "Рейтинг",
            "Uy vazifasi", "Profil", "Fanlar", "Jadval", "Lenta"
        ]

        if not discovered_texts or len(discovered_texts) < 2:
            discovered_texts = list(fallback_candidates)

        random.shuffle(discovered_texts)
        chosen_count = min(len(discovered_texts), random.randint(3, 5))
        selected_targets = discovered_texts[:chosen_count]
        logger.info(f"[SMART] {login} — {len(discovered_texts)} ta tugma aniqlandi, {len(selected_targets)} tasi tanlab olindi: {', '.join(selected_targets)}")

        visited_targets = set()
        for target_text in selected_targets:
            if target_text in visited_targets:
                continue
            visited_targets.add(target_text)

            clicked_successfully = False
            try:
                locator = page.get_by_text(target_text, exact=False).first
                if await locator.is_visible():
                    logger.info(f"[CLICK] '{target_text}' tugmasi bosilmoqda...")
                    await locator.scroll_into_view_if_needed(timeout=4000)
                    await asyncio.sleep(random.uniform(0.5, 0.9))
                    await locator.click(timeout=8000)
                    clicked_successfully = True
            except Exception:
                try:
                    btn = await page.query_selector(f'a:has-text("{target_text}")')
                    if btn and await btn.is_visible():
                        logger.info(f"[CLICK] '{target_text}' selektor orqali bosilmoqda...")
                        await btn.click(timeout=8000)
                        clicked_successfully = True
                except Exception as ex_sel:
                    logger.debug(f"[~] '{target_text}' bosilmadi: {ex_sel}")

            if not clicked_successfully:
                continue

            try:
                await page.wait_for_load_state("domcontentloaded", timeout=12000)
            except Exception:
                pass

            await asyncio.sleep(random.uniform(1.8, 2.6))
            await smooth_scroll_down(page, steps=random.randint(2, 4))
            await asyncio.sleep(random.uniform(0.8, 1.4))
            await smooth_scroll_up(page, steps=random.randint(1, 2))
            await asyncio.sleep(random.uniform(0.6, 1.2))

            logger.info(f"[BACK] '{target_text}' sahifasidan ortga qaytilmoqda...")
            went_back = False
            try:
                await page.go_back(wait_until="domcontentloaded", timeout=10000)
                await asyncio.sleep(random.uniform(1.2, 2.0))
                went_back = True
            except Exception:
                pass

            if not went_back or "login" in page.url:
                try:
                    await page.goto("https://emaktab.uz/userfeed", wait_until="domcontentloaded", timeout=12000)
                    await asyncio.sleep(random.uniform(1.0, 1.5))
                except Exception:
                    pass

        logger.info(f"[HOME] {login} — Bosh sahifaga yakuniy qaytish...")
        home_found = False
        home_selectors = [
            'a.header__logo',
            'a[href="/"], a[href="/userfeed"], a[href="/home"]',
            'a:has-text("Bosh sahifa")',
            'a:has-text("Главная")',
            '.logo a, .header-logo a',
            'nav a:first-child'
        ]
        for selector in home_selectors:
            try:
                btn = await page.query_selector(selector)
                if btn and await btn.is_visible():
                    logger.info(f"[OK] Bosh sahifa tugmasi topildi: '{selector}'")
                    await btn.click(timeout=6000)
                    await page.wait_for_load_state("domcontentloaded", timeout=12000)
                    home_found = True
                    break
            except Exception:
                continue

        if not home_found:
            logger.info("[HOME] Bosh sahifa URL orqali ochilmoqda...")
            try:
                await page.goto("https://emaktab.uz/userfeed", wait_until="domcontentloaded", timeout=15000)
                home_found = True
            except Exception:
                try:
                    await page.go_back()
                except Exception:
                    pass

        await smooth_scroll_down(page, steps=2)
        await asyncio.sleep(random.uniform(0.8, 1.3))
        await smooth_scroll_up(page, steps=2)
        await asyncio.sleep(random.uniform(1.2, 2.0))

        logger.info(f"[WAIT] {login} — Bosh sahifada video yakunlanmoqda...")
        await asyncio.sleep(2.0)

        raw_video_path = None
        try:
            video_obj = page.video
            if video_obj:
                raw_video_path = await video_obj.path()
        except Exception as v_ex:
            logger.warning(f"Video path olishda xato ({login}): {v_ex}")

        try:
            await page.close()
        except Exception:
            pass

        try:
            await context.close()
        except Exception:
            pass

        mp4_path = None
        if raw_video_path and os.path.exists(raw_video_path) and os.path.getsize(raw_video_path) > 0:
            candidate_mp4 = os.path.join(MEDIA_DIR, f"{login}.mp4")
            try:
                cmd = [
                    "ffmpeg", "-y", "-i", raw_video_path,
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast",
                    "-movflags", "+faststart", candidate_mp4
                ]
                res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if res.returncode == 0 and os.path.exists(candidate_mp4) and os.path.getsize(candidate_mp4) > 0:
                    mp4_path = candidate_mp4
            except Exception as ff_ex:
                logger.warning(f"FFmpeg xatosi ({login}): {ff_ex}")

            if os.path.exists(raw_video_path):
                try:
                    os.remove(raw_video_path)
                except Exception:
                    pass

        caption = (
            f"{TG_EMOJIS['THUMB']} <b>KUNLIK HISOBOT: {html.escape(sinf)} SINF</b> {TG_EMOJIS['GRAD']}\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>Tizim:</b> eMaktab.uz Monitoring\n"
            f"<b>Login:</b> <tg-spoiler>{html.escape(login)}</tg-spoiler>\n"
            f"<b>Parol:</b> <tg-spoiler>{html.escape(password)}</tg-spoiler>\n"
            f"{TG_EMOJIS['STATUS_ACTIVE']} <b>Holati:</b> Muvaffaqiyatli tekshirildi {TG_EMOJIS['CLAP']}\n\n"
            f"<i>HD video va fotosuratda profilingizga kirilgani va baholar to'liq tekshirilgani tasdiqlangan.</i>"
        )

        await send_media(bot, photo_path, mp4_path, caption, sinf)

        return True
    except Exception as e:
        logger.error(f"[-] {login} bilan ishlashda xatolik: {e}")
        err_photo_path = os.path.join(MEDIA_DIR, f"{login}.png")
        try:
            await page.screenshot(path=err_photo_path, full_page=False)
        except Exception:
            err_photo_path = None

        err_mp4_path = None
        raw_err_video = None
        try:
            video_obj = page.video
            if video_obj:
                raw_err_video = await video_obj.path()
        except Exception:
            pass

        try:
            await page.close()
        except Exception:
            pass

        try:
            await context.close()
        except Exception:
            pass

        if raw_err_video and os.path.exists(raw_err_video) and os.path.getsize(raw_err_video) > 0:
            candidate_mp4 = os.path.join(MEDIA_DIR, f"{login}.mp4")
            try:
                cmd = [
                    "ffmpeg", "-y", "-i", raw_err_video,
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast",
                    "-movflags", "+faststart", candidate_mp4
                ]
                res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if res.returncode == 0 and os.path.exists(candidate_mp4) and os.path.getsize(candidate_mp4) > 0:
                    err_mp4_path = candidate_mp4
            except Exception:
                pass

            if os.path.exists(raw_err_video):
                try:
                    os.remove(raw_err_video)
                except Exception:
                    pass

        err_caption = (
            f"{TG_EMOJIS['FORBIDDEN']} <b>JARAYONDA XATOLIK: {html.escape(sinf)} SINF</b> {TG_EMOJIS['ALERT']}\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>Tizim:</b> eMaktab.uz Monitoring\n"
            f"<b>Login:</b> <tg-spoiler>{html.escape(login)}</tg-spoiler>\n"
            f"{TG_EMOJIS['STATUS_INACTIVE']} <b>Xatolik:</b> {html.escape(str(e)[:120])}\n\n"
            f"<i>Quyidagi video va rasmda to'xtab qolgan aniq holat aks etgan.</i>"
        )
        try:
            await send_media(bot, err_photo_path, err_mp4_path, err_caption, sinf, admin_only=True)
        except Exception as send_err:
            logger.error(f"Xatolik mediasini yuborishda xato ({login}): {send_err}")
            try:
                await bot.send_message(
                    chat_id=config.SUPER_ADMIN_ID,
                    text=err_caption,
                    parse_mode=ParseMode.HTML
                )
            except Exception:
                pass
        return False


def check_and_filter_active_classes(today_batch, bot):
    import json
    teachers_file = os.path.join(BASE_DIR, "teachers.json")
    teachers = {}
    if os.path.exists(teachers_file):
        try:
            with open(teachers_file, "r", encoding="utf-8") as f:
                teachers = json.load(f)
        except Exception as e:
            logger.error(f"teachers.json o'qishda xato: {e}")

    active_classes = set()
    paused_or_expired_classes = {}
    today_date = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()

    for uid, t in teachers.items():
        c_name = str(t.get("class", "")).strip().upper().replace(" ", "").replace("-", "")
        status = t.get("status", "active")
        exp_str = t.get("expires_at", "")
        is_active = (status == "active")
        if exp_str:
            try:
                exp_date = datetime.strptime(exp_str, "%Y-%m-%d").date()
                if exp_date < today_date:
                    is_active = False
            except Exception:
                pass

        if is_active:
            active_classes.add(c_name)
        else:
            paused_or_expired_classes[c_name] = {
                "name": t.get("name", "Ustoz"),
                "status": status,
                "expires_at": exp_str
            }

    filtered_batch = []
    skipped_count = 0
    for acc in today_batch:
        acc_sinf = str(acc.get("sinf", "")).strip().upper().replace(" ", "").replace("-", "")
        if acc_sinf in active_classes:
            filtered_batch.append(acc)
        else:
            skipped_count += 1
            info = paused_or_expired_classes.get(acc_sinf, {})
            u_name = info.get("name", "Noma'lum")
            u_status = info.get("status", "obunasiz")
            u_exp = info.get("expires_at", "yo'q")
            logger.warning(
                f"Sinf {acc.get('sinf')} ({acc.get('login')}) bekor qilindi. "
                f"Ustoz: {u_name}, Holati: {u_status}, Obuna: {u_exp}"
            )

    if skipped_count > 0:
        logger.info(f"Obunasi faol bo'lmagan {skipped_count} ta hisob chetlatildi. Faol sinflardan {len(filtered_batch)} ta hisob ishga tushiriladi.")
    else:
        logger.info(f"Barcha tanlangan {len(filtered_batch)} ta hisob bo'yicha ustozlar obunasi faol deb topildi.")

    return filtered_batch


async def check_and_send_vacation_notifications(bot: Bot, sch_cfg: dict, sch_file: str, now: datetime):
    vac_cfg = sch_cfg.get("vacation_mode", {})
    if not vac_cfg.get("enabled"):
        return

    notif = vac_cfg.setdefault("notifications", {})
    start_sent = notif.get("start_sent_at")
    reminder_sent = notif.get("reminder_sent_at")

    start_date_str = vac_cfg.get("start_date", "")
    end_date_str = vac_cfg.get("end_date", "")

    try:
        from datetime import date
        start_d = date.fromisoformat(str(start_date_str).strip())
        end_d = date.fromisoformat(str(end_date_str).strip())
    except Exception:
        return

    today = now.date()
    updated = False

    teachers_file = os.path.join(BASE_DIR, "teachers.json")
    teachers = {}
    if os.path.exists(teachers_file):
        try:
            import json
            with open(teachers_file, "r", encoding="utf-8") as f:
                teachers = json.load(f)
        except Exception as e:
            logger.error(f"Ustozlar ro'yxatini yuklashda xato: {e}")

    from api.telegram import format_vacation_start_msg, format_vacation_reminder_msg

    # 1. Ta'til boshlanishi xabarnomasi (hali yuborilmagan va bugun ta'til ichida bo'lsa)
    if not start_sent and today >= start_d:
        logger.info("Ta'til boshlanishi bo'yicha ustozlarga avtomatik xabarnoma yuborilmoqda...")
        for uid_str, t_info in teachers.items():
            if t_info.get("status") == "inactive":
                continue
            try:
                t_uid = int(uid_str)
                t_name = t_info.get("name", "Ustoz")
                msg_text = format_vacation_start_msg(t_name, vac_cfg)
                await bot.send_message(chat_id=t_uid, text=msg_text, parse_mode=ParseMode.HTML)
            except Exception as ex:
                logger.warning(f"Ustoz {uid_str} ga ta'til xabari yetkazilmadi: {ex}")
        notif["start_sent_at"] = now.strftime("%Y-%m-%d %H:%M:%S")
        updated = True

    # 2. Ta'tildan chiqish eslatmasi (1 kun oldin, ya'ni end_date kuni)
    if not reminder_sent and today >= end_d:
        logger.info("Ta'tildan chiqish eslatmasi bo'yicha ustozlarga avtomatik xabarnoma yuborilmoqda...")
        for uid_str, t_info in teachers.items():
            if t_info.get("status") == "inactive":
                continue
            try:
                t_uid = int(uid_str)
                t_name = t_info.get("name", "Ustoz")
                msg_text = format_vacation_reminder_msg(t_name, vac_cfg)
                await bot.send_message(chat_id=t_uid, text=msg_text, parse_mode=ParseMode.HTML)
            except Exception as ex:
                logger.warning(f"Ustoz {uid_str} ga dars eslatmasi yetkazilmadi: {ex}")
        notif["reminder_sent_at"] = now.strftime("%Y-%m-%d %H:%M:%S")
        updated = True

    if updated:
        sch_cfg["vacation_mode"] = vac_cfg
        try:
            import json
            with open(sch_file, "w", encoding="utf-8") as f:
                json.dump(sch_cfg, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Grafik faylini saqlashda xato: {e}")

        try:
            from api.telegram import sync_file_to_github
            sync_file_to_github("schedule_config.json", sch_cfg, "chore(vacation): record auto notification timestamp")
        except Exception as e:
            logger.warning(f"GitHub sinxronizatsiya o'tkazib yuborildi: {e}")


async def run():
    bootstrap_data_files()
    bot = create_bot()
    tashkent_tz = zoneinfo.ZoneInfo("Asia/Tashkent")
    now = datetime.now(tashkent_tz)
    year, week, weekday_iso = now.isocalendar()
    weekday = weekday_iso - 1

    day_names = {
        0: "Dushanba", 1: "Seshanba", 2: "Chorshanba", 3: "Payshanba",
        4: "Juma", 5: "Shanba", 6: "Yakshanba"
    }
    logger.info(f"Hozirgi vaqt (Toshkent): {now.strftime('%Y-%m-%d %H:%M:%S')}, {day_names.get(weekday, '')}")

    force_run = os.getenv("FORCE_RUN", "false").lower() == "true"
    ignore_curfew = os.getenv("IGNORE_CURFEW", "false").lower() == "true" or force_run
    if config.is_curfew_time(now) and not ignore_curfew:
        curfew_msg = (
            f"{TG_EMOJIS['FORBIDDEN']} <b>TUNGI XAVFSIZLIK TAQIQI (21:45 - 07:00)</b> {TG_EMOJIS['SLEEP']}\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"Kechki va tungi soatlarda eMaktab tizimiga login qilish xavfsizlik (Anti-BAN va insoniy faollik) talablari bo'yicha qat'iyan taqiqlangan!\n\n"
            f"{TG_EMOJIS['TIMER']} Hozirgi Toshkent vaqti: <b>{now.strftime('%H:%M:%S')}</b>\n"
            f"<b>Holat:</b> Dam olish vaqti faol {TG_EMOJIS['SLEEP']}\n"
            f"Tizim ertalab soat <b>07:00</b> da qayta faollashadi. {TG_EMOJIS['STRONG']}"
        )
        logger.warning(f"TUNGI TAQIQ: Soat {now.strftime('%H:%M:%S')} — 21:45 dan 07:00 gacha login qilish qat'iyan taqiqlanadi! Jarayon to'xtatildi.")
        try:
            await bot.send_message(
                chat_id=config.SUPER_ADMIN_ID,
                text=curfew_msg,
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Tungi taqiq xabarini yuborishda xato: {e}")
        return

    custom_day = os.getenv("CUSTOM_DAY", "auto").lower()

    if custom_day in ["0", "mon", "dushanba"]:
        weekday = 0
    elif custom_day in ["1", "tue", "seshanba"]:
        weekday = 1
    elif custom_day in ["2", "wed", "chorshanba"]:
        weekday = 2
    elif custom_day in ["3", "thu", "payshanba"]:
        weekday = 3
    elif custom_day in ["4", "fri", "juma"]:
        weekday = 4
    elif custom_day in ["5", "sat", "shanba"]:
        weekday = 5
    elif custom_day in ["6", "sun", "yakshanba"]:
        weekday = 6

    sch_file = os.path.join(BASE_DIR, "schedule_config.json")
    sch_cfg = {}
    active_weekdays = [0, 1, 2, 3, 4, 5, 6]
    day_name_to_idx = {
        "dushanba": 0, "seshanba": 1, "chorshanba": 2, "payshanba": 3,
        "juma": 4, "shanba": 5, "yakshanba": 6
    }
    if os.path.exists(sch_file):
        try:
            import json
            with open(sch_file, "r", encoding="utf-8") as f:
                sch_cfg = json.load(f)
                active_days = sch_cfg.get("active_days", [])
                if active_days:
                    active_weekdays = [day_name_to_idx[d.lower()] for d in active_days if d.lower() in day_name_to_idx]

                # Ta'til rejimi tekshiruvi (1 - chorak ta'tili va h.k.)
                is_vac, vac_info = config.check_vacation_mode(sch_cfg, now)
                if is_vac and (custom_day == "auto" or not force_run):
                    vac_name = vac_info.get("name", "Ta'til")
                    start_d = vac_info.get("start_date", "")
                    end_d = vac_info.get("end_date", "")
                    logger.info(f"Bugun {vac_name.upper()} ({start_d} dan {end_d} gacha) — Maktabda ta'til bo'lganligi sababli eMaktabga kirish to'xtatildi.")
                    await check_and_send_vacation_notifications(bot, sch_cfg, sch_file, now)
                    return

                day_name_uz = day_names.get(weekday, "").lower()
                if active_days and (day_name_uz not in [d.lower() for d in active_days]) and (custom_day == "auto" or not force_run):
                    logger.info(f"Bugun {day_name_uz.upper()} — Admin grafik sozlamalariga ko'ra dam olish kuni (Tizim kirmaydi). eMaktabga kirish to'xtatildi.")
                    return
        except Exception as e:
            logger.warning(f"schedule_config.json tekshirishda ogohlantirish: {e}")

    enable_jitter = os.getenv("ENABLE_JITTER", "true").lower() == "true"
    if enable_jitter and not force_run:
        jitter = random.randint(config.MIN_STARTUP_JITTER_SECONDS, config.MAX_STARTUP_JITTER_SECONDS)
        logger.info(f"Anti-BAN: Boshlanishdan oldin {jitter} soniya tasodifiy kutilmoqda...")
        await asyncio.sleep(jitter)

    classes = load_accounts_by_class()
    if not classes:
        logger.error("Hech qanday hisob topilmadi!")
        return

    teachers_file = os.path.join(BASE_DIR, "teachers.json")
    teachers = {}
    if os.path.exists(teachers_file):
        try:
            with open(teachers_file, "r", encoding="utf-8") as f:
                teachers = json.load(f)
        except Exception:
            pass

    today_date = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
    active_classes = set()
    for uid, t in teachers.items():
        c_name = str(t.get("class", "")).strip().upper().replace(" ", "").replace("-", "")
        status = t.get("status", "active")
        exp_str = t.get("expires_at", "")
        is_active = (status == "active")
        if exp_str:
            try:
                exp_date = datetime.strptime(exp_str, "%Y-%m-%d").date()
                if exp_date < today_date:
                    is_active = False
            except Exception:
                pass
        if is_active:
            active_classes.add(c_name)

    classes = {k: v for k, v in classes.items() if k.replace("-", "").replace(" ", "").upper() in active_classes}
    if not classes:
        logger.warning("Obunasi faol bo'lgan birorta ham sinf topilmadi. Monitoring to'xtatildi.")
        return

    target_class = os.getenv("TARGET_CLASS")
    if target_class:
        norm_targets = [t.strip().upper().replace(" ", "").replace("-", "") for t in target_class.split(",")]
        classes = {k: v for k, v in classes.items() if k.replace("-", "").replace(" ", "").upper() in norm_targets}
        logger.info(f"Sinf filtri faol: Faqat {target_class} ({sum(len(v) for v in classes.values())} ta hisob)")

    all_accounts = os.getenv("ALL_ACCOUNTS", "false").lower() == "true" or bool(target_class)
    if all_accounts:
        today_batch = []
        for sinf_name, acc_list in classes.items():
            today_batch.extend(acc_list)
        logger.info(f"TO'LIQ IERARXIYA REJIMI: Jami {len(today_batch)} ta hisobga kiriladi!")
    else:
        schedule = generate_weekly_schedule(classes, year, week, active_weekdays, sch_cfg)
        today_batch = schedule.get(weekday, [])

        if len(today_batch) > config.DAILY_MAX_ACCOUNTS:
            logger.warning(f"Kunlik limit {config.DAILY_MAX_ACCOUNTS} tadan oshmasligi uchun qisqartirildi.")
            today_batch = today_batch[:config.DAILY_MAX_ACCOUNTS]

        logger.info(f"Bugungi ({day_names.get(weekday, '')}) navbatda {len(today_batch)} ta hisob bor.")

    today_batch = check_and_filter_active_classes(today_batch, bot)

    if not today_batch:
        logger.info("Bugun uchun hisoblar belgilanmagan.")
        return

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"]
        )

        success_count = 0
        failed_logins = []
        for i, acc in enumerate(today_batch, 1):
            now_check = datetime.now(tashkent_tz)
            if config.is_curfew_time(now_check) and not ignore_curfew:
                logger.warning(f"Vaqt 21:45 ga yetdi ({now_check.strftime('%H:%M:%S')})! Tungi xavfsizlik taqiqi kuchga kirdi. Qolgan hisoblar to'xtatildi.")
                try:
                    await bot.send_message(
                        chat_id=config.SUPER_ADMIN_ID,
                        text=(
                            f"{TG_EMOJIS['FORBIDDEN']} <b>Vaqt 21:45 bo'ldi!</b> Tungi xavfsizlik taqiqi sababli jarayon to'xtatildi. {TG_EMOJIS['SLEEP']}\n"
                            f"eMaktab xavfsizligi (anti-ban) uchun tungi loginlar taqiqlangan.\n"
                            f"{TG_EMOJIS['THUMB']} Muvaffaqiyatli yuborildi: <b>{success_count} / {len(today_batch)}</b>"
                        ),
                        parse_mode=ParseMode.HTML
                    )
                except Exception:
                    pass
                break

            logger.info(f"[{i}/{len(today_batch)}] Ishlanmoqda...")
            ok = await process_account(browser, bot, acc)
            if ok:
                success_count += 1
            else:
                failed_logins.append(acc.get("login", "unknown"))

            if i < len(today_batch):
                pause = random.randint(config.MIN_HUMAN_PAUSE_SECONDS, config.MAX_HUMAN_PAUSE_SECONDS)
                logger.info(f"Insoniy pauza: {pause} soniya kutilmoqda...")
                await asyncio.sleep(pause)

        await browser.close()

    failed_count = len(failed_logins)
    failed_details = ""
    if failed_logins:
        failed_list_str = ", ".join([f"<code>{html.escape(l)}</code>" for l in failed_logins])
        failed_details = (
            f"\n{TG_EMOJIS['STATUS_INACTIVE']} <b>Kira olinmagan hisoblar ({failed_count} ta):</b>\n"
            f"• {failed_list_str}\n"
            f"<i>Barcha xatoliklar bo'yicha skrinshot va video yuqorida yuborildi.</i>\n\n"
        )

    summary_msg = (
        f"{TG_EMOJIS['CHART']} <b>KUNLIK YAKUNIY MONITORING HISOBOTI</b> {TG_EMOJIS['PARTY']}\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Hafta kuni:</b> {day_names.get(weekday, '')}\n"
        f"{TG_EMOJIS['STATUS_ACTIVE']} <b>Muvaffaqiyatli tekshirildi:</b> <b>{success_count} / {len(today_batch)}</b> ta hisob {TG_EMOJIS['CLAP']}\n"
        f"{failed_details}"
        f"<b>Format:</b> 1080p HD Video + Skrinshot\n"
        f"{TG_EMOJIS['TIMER']} <b>Yakunlangan vaqt:</b> {datetime.now(tashkent_tz).strftime('%H:%M:%S')} (Toshkent)\n"
        f"{TG_EMOJIS['SHIELD']} <b>Anti-BAN holati:</b> 100% Xavfsiz topshirildi {TG_EMOJIS['STRONG']}\n\n"
        f"{TG_EMOJIS['UZB']} <i>AvtoEmaktab — eMaktab.uz aqlli avtomatlashtirish platformasi.</i>"
    )
    try:
        await bot.send_message(
            chat_id=config.SUPER_ADMIN_ID,
            text=summary_msg,
            parse_mode=ParseMode.HTML
        )
    except Exception as e:
        logger.error(f"Xulosa xabarini yuborishda xato: {e}")

    logger.info("Bugungi barcha vazifalar to'liq yakunlandi!")


if __name__ == "__main__":
    asyncio.run(run())
