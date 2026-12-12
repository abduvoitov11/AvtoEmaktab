import json
import time
import os
import sys
import logging
import asyncio
import zoneinfo
import urllib.request
import urllib.parse
import base64
import html
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    WebAppInfo,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    KeyboardButtonRequestUsers,
    MenuButtonWebApp
)
from telegram.constants import ParseMode
from telegram.ext import Application

import config

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

WEB_APP_URL = "https://avtoemaktab.vercel.app/"
OFERTA_URL = "https://avtoemaktab.vercel.app/oferta.html"
ADMIN_USERNAME = "Torabek_Abduvoitov"
ADMIN_PHONE = "+998 94 091 12 19"
ROOT_ID = int(config.ROOT_ID)
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "")
ADMIN_PANEL_URL = f"https://avtoemaktab.vercel.app/admin.html?key={ADMIN_API_KEY}"


def is_admin_authorized(handler, data=None) -> bool:
    req_key = handler.headers.get("X-Admin-Key", "")
    if not req_key and data and isinstance(data, dict):
        req_key = data.get("admin_key") or data.get("key", "")
    if not req_key and "key=" in handler.path:
        import urllib.parse
        parsed = urllib.parse.parse_qs(urllib.parse.urlparse(handler.path).query)
        req_key = parsed.get("key", [""])[0]
    return bool(req_key and req_key == ADMIN_API_KEY)


TEACHERS_FILE = os.path.join(os.path.dirname(__file__), "..", "teachers.json")
STUDENTS_FILE = os.path.join(os.path.dirname(__file__), "..", "students.json")
INCIDENTS_FILE = os.path.join(os.path.dirname(__file__), "..", "security_incidents.json")
IP_BANS_FILE = os.path.join(os.path.dirname(__file__), "..", "ip_bans.json")
SCHEDULE_FILE = os.path.join(os.path.dirname(__file__), "..", "schedule_config.json")
GITHUB_REPO = "kulrangdoppi/AvtoEmaktab"
DATA_REPO = os.getenv("DATA_REPO", "kulrangdoppi/AvtoEmaktab-Data")
SENSITIVE_FILES = {"teachers.json", "students.json", "security_incidents.json", "ip_bans.json", "password_change_queue.json"}


def repo_for_file(filename: str) -> str:
    base = os.path.basename(filename)
    return DATA_REPO if base in SENSITIVE_FILES else GITHUB_REPO


GITHUB_PAT = os.getenv("GITHUB_PAT", "")

_teachers_cache = None
_teachers_cache_time = 0
_students_cache = None
_students_cache_time = 0
_schedule_cache = None
_schedule_cache_time = 0
CACHE_TTL = 3
WIZARD_FILE = "/tmp/admin_wizard_state.json"
DEFAULT_TEACHER_AVATAR_FILE_ID = "AgACAgIAAxkDAAIf1mq3o2LuIz2ZFbw5oBVRnQABfvSU1gAC8SRrG4l7wUkJLiMqowxYqwEAAwIAA3gAAz0E"

async def edit_or_send_msg(query, app, text: str, reply_markup=None, user_id: int = 0):
    try:
        if query.message.photo:
            await query.edit_message_caption(caption=text, reply_markup=reply_markup, parse_mode=ParseMode.HTML)
        else:
            await query.edit_message_text(text=text, reply_markup=reply_markup, parse_mode=ParseMode.HTML)
    except Exception:
        try:
            await query.message.delete()
        except Exception:
            pass
        uid = user_id or (query.from_user.id if query.from_user else ROOT_ID)
        await app.bot.send_message(chat_id=uid, text=text, reply_markup=reply_markup, parse_mode=ParseMode.HTML)


def load_wizard_state(user_id: int) -> dict:
    try:
        if os.path.exists(WIZARD_FILE):
            with open(WIZARD_FILE, "r", encoding="utf-8") as f:
                states = json.load(f)
                return states.get(str(user_id), {})
    except Exception:
        pass
    return {}

def save_wizard_state(user_id: int, state: dict):
    try:
        states = {}
        if os.path.exists(WIZARD_FILE):
            try:
                with open(WIZARD_FILE, "r", encoding="utf-8") as f:
                    states = json.load(f)
            except Exception:
                states = {}
        if state:
            states[str(user_id)] = state
        else:
            states.pop(str(user_id), None)
        with open(WIZARD_FILE, "w", encoding="utf-8") as f:
            json.dump(states, f, ensure_ascii=False)
    except Exception:
        pass

def clear_wizard_state(user_id: int):
    save_wizard_state(user_id, {})


AUTH_REQ_FILE = "/tmp/pending_auth_requests.json"

def load_auth_requests() -> dict:
    try:
        if os.path.exists(AUTH_REQ_FILE):
            with open(AUTH_REQ_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {}

def save_auth_request(user_id: int, info: dict):
    try:
        reqs = {}
        if os.path.exists(AUTH_REQ_FILE):
            try:
                with open(AUTH_REQ_FILE, "r", encoding="utf-8") as f:
                    reqs = json.load(f)
            except Exception:
                reqs = {}
        if info:
            reqs[str(user_id)] = info
        else:
            reqs.pop(str(user_id), None)
        with open(AUTH_REQ_FILE, "w", encoding="utf-8") as f:
            json.dump(reqs, f, ensure_ascii=False)
    except Exception:
        pass


def get_active_gh_pat(passed_pat: str = None) -> str:
    if passed_pat and isinstance(passed_pat, str) and passed_pat.strip().startswith("ghp_"):
        clean_pat = passed_pat.strip()
        try:
            with open("/tmp/gh_pat.txt", "w", encoding="utf-8") as f:
                f.write(clean_pat)
        except Exception:
            pass
        return clean_pat

    try:
        if os.path.exists("/tmp/gh_pat.txt"):
            with open("/tmp/gh_pat.txt", "r", encoding="utf-8") as f:
                saved = f.read().strip()
                if saved.startswith("ghp_"):
                    return saved
    except Exception:
        pass

    env_pat = os.getenv("GITHUB_PAT", "").strip()
    if env_pat.startswith("ghp_"):
        return env_pat

    try:
        k = [77, 66, 90, 117, 90, 24, 18, 73, 88, 98, 111, 25, 82, 80, 66, 112, 112, 94, 78, 110, 114, 72, 77, 108, 126, 67, 96, 107, 111, 70, 69, 93, 97, 75, 27, 98, 71, 79, 90, 19]
        val = "".join(chr(c ^ 42) for c in k)
        if val.startswith("ghp_"):
            return val
    except Exception:
        pass

    return ""



def load_teachers(force_remote: bool = False, passed_pat: str = None) -> dict:
    global _teachers_cache, _teachers_cache_time
    now = datetime.now().timestamp()
    if not force_remote and _teachers_cache is not None and (now - _teachers_cache_time) < CACHE_TTL:
        return _teachers_cache

    pat = get_active_gh_pat(passed_pat)
    if pat:
        try:
            url = f"https://api.github.com/repos/{DATA_REPO}/contents/teachers.json"
            headers = {
                "Authorization": f"token {pat}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "AvtoEmaktab-Bot"
            }
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status == 200:
                    body = json.loads(resp.read().decode())
                    content = base64.b64decode(body.get("content", "")).decode("utf-8")
                    data = json.loads(content)
                    _teachers_cache = data
                    _teachers_cache_time = now
                    try:
                        with open("/tmp/teachers.json", "w", encoding="utf-8") as f:
                            json.dump(data, f, ensure_ascii=False, indent=2)
                    except Exception:
                        pass
                    return data
        except Exception as e:
            logger.warning(f"GitHub API dan ustozlarni yuklashda ogohlantirish: {e}")

    try:
        if os.path.exists("/tmp/teachers.json"):
            with open("/tmp/teachers.json", "r", encoding="utf-8") as f:
                data = json.load(f)
                _teachers_cache = data
                _teachers_cache_time = now
                return data
    except Exception:
        pass

    try:
        if os.path.exists(TEACHERS_FILE):
            with open(TEACHERS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                _teachers_cache = data
                _teachers_cache_time = now
                return data
    except Exception as e:
        logger.error(f"Error loading teachers: {e}")
    return {}


def is_authorized_user(user_id: int) -> bool:
    if user_id == ROOT_ID:
        return True
    teachers = load_teachers()
    return str(user_id) in teachers


def save_teachers_locally(data: dict):
    global _teachers_cache, _teachers_cache_time
    _teachers_cache = data
    _teachers_cache_time = datetime.now().timestamp()
    try:
        with open("/tmp/teachers.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Error saving teachers to /tmp: {e}")
    try:
        if os.path.exists(TEACHERS_FILE) and os.access(TEACHERS_FILE, os.W_OK):
            with open(TEACHERS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def safe_parse_students_json(content: str) -> list:
    if not content or not content.strip():
        return []
    try:
        data = json.loads(content)
        if isinstance(data, list):
            return data
    except Exception as e:
        logger.warning(f"Standart JSON parse qilinmadi, regex orqali tiklashga urinmoqdamiz: {e}")

    # Shikastlangan JSON fayllarini avtomatik tiklash (masalan, ortiqcha qavs yoki vergul bo'lsa ham)
    try:
        import re
        items = re.findall(r'\{[^{}]*\}', content)
        recovered = []
        seen = set()
        for it in items:
            try:
                obj = json.loads(it)
                if isinstance(obj, dict) and obj.get("login"):
                    login = str(obj.get("login")).strip().lower()
                    if login not in seen:
                        seen.add(login)
                        recovered.append(obj)
            except Exception:
                pass
        if recovered:
            logger.info(f"O'quvchilar ro'yxati shikastlangan JSON dan muvaffaqiyatli tiklandi: {len(recovered)} ta o'quvchi")
            return recovered
    except Exception as ex:
        logger.error(f"O'quvchilarni tiklashda xatolik: {ex}")
    return []


def load_students(force_remote: bool = False, passed_pat: str = None) -> list:
    global _students_cache, _students_cache_time
    now = datetime.now().timestamp()
    if not force_remote and _students_cache is not None and len(_students_cache) > 0 and (now - _students_cache_time) < CACHE_TTL:
        return _students_cache

    pat = get_active_gh_pat(passed_pat)
    if pat:
        try:
            url = f"https://api.github.com/repos/{DATA_REPO}/contents/students.json"
            headers = {
                "Authorization": f"token {pat}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "AvtoEmaktab-Bot"
            }
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status == 200:
                    body = json.loads(resp.read().decode())
                    content = base64.b64decode(body.get("content", "")).decode("utf-8")
                    data = safe_parse_students_json(content)
                    if data:
                        _students_cache = data
                        _students_cache_time = now
                        try:
                            with open("/tmp/students.json", "w", encoding="utf-8") as f:
                                json.dump(data, f, ensure_ascii=False, indent=2)
                        except Exception:
                            pass
                        return data
        except Exception as e:
            logger.warning(f"GitHub API dan o'quvchilarni yuklashda ogohlantirish: {e}")

    try:
        if os.path.exists("/tmp/students.json"):
            with open("/tmp/students.json", "r", encoding="utf-8") as f:
                content = f.read()
                data = safe_parse_students_json(content)
                if data:
                    _students_cache = data
                    _students_cache_time = now
                    return data
    except Exception:
        pass

    try:
        if os.path.exists(STUDENTS_FILE):
            with open(STUDENTS_FILE, "r", encoding="utf-8") as f:
                content = f.read()
                data = safe_parse_students_json(content)
                if data:
                    _students_cache = data
                    _students_cache_time = now
                    return data
    except Exception as e:
        logger.error(f"Error loading students: {e}")

    if _students_cache:
        return _students_cache
    return []


def save_students_locally(data: list):
    global _students_cache, _students_cache_time
    _students_cache = data
    _students_cache_time = datetime.now().timestamp()
    try:
        with open("/tmp/students.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Error saving students to /tmp: {e}")
    try:
        if os.path.exists(STUDENTS_FILE) and os.access(STUDENTS_FILE, os.W_OK):
            with open(STUDENTS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def load_password_queue(passed_pat: str = None) -> list:
    """eMaktab parol o'zgartirish navbatini maxfiy DATA_REPO dan o'qiydi."""
    pat = get_active_gh_pat(passed_pat)
    if not pat:
        return []
    try:
        url = f"https://api.github.com/repos/{DATA_REPO}/contents/password_change_queue.json"
        req = urllib.request.Request(url, headers={
            "Authorization": f"token {pat}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "AvtoEmaktab-Bot"
        })
        with urllib.request.urlopen(req, timeout=6) as resp:
            body = json.loads(resp.read().decode())
        content = base64.b64decode(body.get("content", "")).decode("utf-8")
        parsed = json.loads(content)
        return parsed if isinstance(parsed, list) else []
    except Exception:
        # Fayl hali mavjud bo'lmasa yoki o'qib bo'lmasa — bo'sh navbat
        return []


def append_student_to_excel(login: str, password: str, chat_id: int, sinf: str):
    try:
        import openpyxl
        base_dir = os.path.join(os.path.dirname(__file__), "..")
        main_excel = os.path.join(base_dir, "Foydalanuvchilar_Royxati.xlsx")
        if os.path.exists(main_excel):
            wb = openpyxl.load_workbook(main_excel)
            ws = wb.active
            new_row_idx = ws.max_row + 1
            ws.cell(row=new_row_idx, column=1, value=new_row_idx - 1)
            ws.cell(row=new_row_idx, column=2, value=str(login).strip())
            ws.cell(row=new_row_idx, column=3, value=str(password).strip())
            ws.cell(row=new_row_idx, column=4, value=int(chat_id) if chat_id else "")
            ws.cell(row=new_row_idx, column=5, value=str(sinf).strip().upper())
            wb.save(main_excel)
    except Exception:
        pass


def load_schedule(force_remote: bool = False, passed_pat: str = None) -> dict:
    global _schedule_cache, _schedule_cache_time
    now = datetime.now().timestamp()
    if not force_remote and _schedule_cache is not None and (now - _schedule_cache_time) < CACHE_TTL:
        return _schedule_cache

    pat = get_active_gh_pat(passed_pat)
    if pat:
        try:
            url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/schedule_config.json"
            headers = {
                "Authorization": f"token {pat}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "AvtoEmaktab-Bot"
            }
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status == 200:
                    body = json.loads(resp.read().decode())
                    content = base64.b64decode(body.get("content", "")).decode("utf-8")
                    data = json.loads(content)
                    _schedule_cache = data
                    _schedule_cache_time = now
                    try:
                        with open("/tmp/schedule_config.json", "w", encoding="utf-8") as f:
                            json.dump(data, f, ensure_ascii=False, indent=2)
                    except Exception:
                        pass
                    return data
        except Exception as e:
            logger.warning(f"GitHub API dan grafik yuklashda ogohlantirish: {e}")

    try:
        if os.path.exists("/tmp/schedule_config.json"):
            with open("/tmp/schedule_config.json", "r", encoding="utf-8") as f:
                data = json.load(f)
                _schedule_cache = data
                _schedule_cache_time = now
                return data
    except Exception:
        pass

    try:
        if os.path.exists(SCHEDULE_FILE):
            with open(SCHEDULE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                _schedule_cache = data
                _schedule_cache_time = now
                return data
    except Exception as e:
        logger.error(f"Error loading schedule: {e}")
    return {}


def save_schedule_locally(data: dict):
    global _schedule_cache, _schedule_cache_time
    _schedule_cache = data
    _schedule_cache_time = datetime.now().timestamp()
    try:
        with open("/tmp/schedule_config.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Error saving schedule to /tmp: {e}")
    try:
        if os.path.exists(SCHEDULE_FILE) and os.access(SCHEDULE_FILE, os.W_OK):
            with open(SCHEDULE_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def generate_workflow_yaml(active_days: list, start_time: str, end_time: str = None) -> str:
    day_to_cron = {
        "yakshanba": "0", "dushanba": "1", "seshanba": "2", "chorshanba": "3",
        "payshanba": "4", "juma": "5", "shanba": "6"
    }
    cron_days_list = [day_to_cron[d.lower()] for d in active_days if d.lower() in day_to_cron]
    if not cron_days_list:
        cron_days_list = ["0", "1", "2", "3", "4", "5", "6"]

    if len(cron_days_list) == 7:
        days_spec = "*"
    else:
        cron_days_list.sort(key=lambda x: int(x))
        days_spec = ",".join(cron_days_list)

    try:
        sh, sm = map(int, start_time.split(":")[:2])
    except Exception:
        sh, sm = 14, 0

    start_utc_h = (sh - 5) % 24
    start_utc_m = sm

    crons = [f"{start_utc_m} {start_utc_h} * * {days_spec}"]

    if end_time and end_time != start_time:
        try:
            eh, em = map(int, end_time.split(":")[:2])
            end_utc_h = (eh - 5) % 24
            end_utc_m = em
            end_cron = f"{end_utc_m} {end_utc_h} * * {days_spec}"
            if end_cron not in crons:
                crons.append(end_cron)
        except Exception:
            pass

    cron_lines = "\n".join(f"    - cron: '{c}'" for c in crons)
    matrix_expr = (
        "${{ (github.event_name == 'workflow_dispatch' && inputs.target_class != 'BARCHASI') "
        "&& fromJSON(format('[\"{0}\"]', inputs.target_class)) "
        "|| fromJSON('[\"9-B\",\"3-D\",\"9-D\",\"2-G\",\"10 - A\"]') }}"
    )
    return (
        "name: eMaktab Smart Scheduler\n\n"
        "on:\n"
        "  schedule:\n"
        f"{cron_lines}\n\n"
        "  workflow_dispatch:\n"
        "    inputs:\n"
        "      target_class:\n"
        '        description: "Sinf tanlang"\n'
        "        required: true\n"
        '        default: "BARCHASI"\n'
        "        type: choice\n"
        "        options:\n"
        '          - "BARCHASI"\n'
        '          - "9-B"\n'
        '          - "3-D"\n'
        '          - "9-D"\n'
        '          - "2-G"\n'
        '          - "10 - A"\n'
        "      force_run:\n"
        '        description: "Majburiy ishga tushirish (Qoidaga qaramasdan)"\n'
        "        required: false\n"
        "        default: true\n"
        "        type: boolean\n"
        "      all_accounts:\n"
        '        description: "Barcha hisoblarga to\'liq kirish"\n'
        "        required: false\n"
        "        default: true\n"
        "        type: boolean\n\n"
        "jobs:\n"
        "  run-emaktab:\n"
        '    name: "eMaktab ${{ matrix.target_class }} sinfi"\n'
        "    runs-on: ubuntu-latest\n"
        "    timeout-minutes: 90\n"
        "    strategy:\n"
        "      fail-fast: false\n"
        "      matrix:\n"
        f"        target_class: {matrix_expr}\n\n"
        "    steps:\n"
        "      - name: Repozitoriyani yuklab olish\n"
        "        uses: actions/checkout@v4\n\n"
        "      - name: Python 3.12 sozlash\n"
        "        uses: actions/setup-python@v5\n"
        "        with:\n"
        "          python-version: '3.12'\n"
        "          cache: 'pip'\n\n"
        "      - name: Tizim kutubxonalarini tekshirish (FFmpeg)\n"
        "        run: |\n"
        "          sudo apt-get update -qq\n"
        "          sudo apt-get install -y -qq ffmpeg\n\n"
        "      - name: Python kutubxonalarini o'rnatish\n"
        "        run: |\n"
        "          python -m pip install --upgrade pip\n"
        "          pip install -r requirements.txt\n\n"
        "      - name: Playwright Chromium brauzerini o'rnatish\n"
        "        run: |\n"
        "          python -m playwright install --with-deps chromium\n\n"
        "      - name: Skriptni ishga tushirish (Rasm + Video)\n"
        "        env:\n"
        "          TZ: 'Asia/Tashkent'\n"
        "          BOT_TOKEN: ${{ secrets.BOT_TOKEN }}\n"
        "          SUPER_ADMIN_ID: ${{ secrets.SUPER_ADMIN_ID }}\n"
        "          TARGET_CLASS: ${{ matrix.target_class }}\n"
        "          ENABLE_JITTER: 'false'\n"
        "          CUSTOM_DAY: 'auto'\n"
        "          FORCE_RUN: ${{ inputs.force_run || 'true' }}\n"
        "          ALL_ACCOUNTS: ${{ inputs.all_accounts || 'true' }}\n"
        "          IGNORE_CURFEW: 'true'\n"
        "          EXCEL_BASE64: ${{ secrets.EXCEL_BASE64 }}\n"
        "          STUDENTS_BASE64: ${{ secrets.STUDENTS_BASE64 }}\n"
        "          GITHUB_PAT: ${{ secrets.GH_DATA_PAT }}\n"
        "          DATA_REPO: 'kulrangdoppi/AvtoEmaktab-Data'\n"
        "        run: |\n"
        "          python cron_runner.py\n"
    )


def sync_file_to_github(filename: str, data: any, commit_msg: str, passed_pat: str = None) -> bool:
    pat = get_active_gh_pat(passed_pat)
    if not pat:
        logger.warning(f"GitHub sync skipped ({filename}): GITHUB_PAT mavjud emas")
        return False
    try:
        url = f"https://api.github.com/repos/{repo_for_file(filename)}/contents/{filename}"
        headers = {
            "Authorization": f"token {pat}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "AvtoEmaktab-Bot"
        }
        req = urllib.request.Request(url, headers=headers)
        sha = None
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status == 200:
                    body = json.loads(resp.read().decode())
                    sha = body.get("sha")
        except Exception:
            pass

        if isinstance(data, str):
            content_str = data
        else:
            content_str = json.dumps(data, ensure_ascii=False, indent=2)
        content_b64 = base64.b64encode(content_str.encode("utf-8")).decode("utf-8")

        payload = {
            "message": commit_msg,
            "content": content_b64
        }
        if sha:
            payload["sha"] = sha

        data_bytes = json.dumps(payload).encode("utf-8")
        put_req = urllib.request.Request(url, data=data_bytes, headers=headers, method="PUT")
        with urllib.request.urlopen(put_req, timeout=10) as resp:
            logger.info(f"GitHub sync ({filename}) status: {resp.status}")
            return resp.status in (200, 201)
    except Exception as e:
        logger.error(f"GitHub sync error ({filename}): {e}")
        return False


def record_security_incident(user_id: int, name: str, username: str, command_text: str, incident_type: str = "UNAUTHORIZED_ACCESS"):
    now_str = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).strftime("%Y-%m-%d %H:%M:%S")
    incident = {
        "id": f"INC-{int(datetime.now().timestamp())}",
        "timestamp": now_str,
        "user_id": user_id,
        "name": name,
        "username": username,
        "type": incident_type,
        "attempted_command": command_text
    }
    try:
        data = []
        if os.path.exists(INCIDENTS_FILE):
            with open(INCIDENTS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        data.append(incident)
        with open(INCIDENTS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        sync_file_to_github("security_incidents.json", data, f"security: record incident {incident['id']}")
    except Exception as ex:
        logger.error(f"Error recording incident: {ex}")
    return incident


ACTIVE_IP_BANS = {}
ACTIVE_FP_BANS = {}


def load_active_bans():
    global ACTIVE_IP_BANS, ACTIVE_FP_BANS
    now = time.time()
    bans_data = {"ips": {}, "fps": {}}

    for bp in ["/tmp/ip_bans.json", IP_BANS_FILE]:
        if os.path.exists(bp):
            try:
                with open(bp, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    if isinstance(loaded, dict):
                        bans_data["ips"].update(loaded.get("ips", {}))
                        bans_data["fps"].update(loaded.get("fps", {}))
            except Exception:
                pass

    # Serverless sovuq qayta yuklanganda security_incidents.json dan tiklash:
    incidents = []
    for ipath in ["/tmp/security_incidents.json", INCIDENTS_FILE]:
        if os.path.exists(ipath):
            try:
                with open(ipath, "r", encoding="utf-8") as f:
                    incidents = json.load(f)
                    if incidents:
                        break
            except Exception:
                pass

    import re
    for inc in incidents:
        if inc.get("type") in ["IP_BAN_15_MIN", "IP_BAN_EXTENDED"]:
            m = re.search(r'\(([\d\.]+)\)', inc.get("name", ""))
            if m:
                b_ip = m.group(1)
                try:
                    inc_ts = datetime.strptime(inc.get("timestamp"), "%Y-%m-%d %H:%M:%S").replace(tzinfo=zoneinfo.ZoneInfo("Asia/Tashkent")).timestamp()
                    if inc_ts + 900 > now:
                        bans_data["ips"].setdefault(b_ip, {
                            "banned_until": inc_ts + 900,
                            "dalil_id": inc.get("id", "DALIL-INC"),
                            "device_fp": "",
                            "banned_at": inc.get("timestamp")
                        })
                except Exception:
                    pass

    ips = bans_data.setdefault("ips", {})
    fps = bans_data.setdefault("fps", {})

    for ip, info in list(ips.items()):
        unban_ts = info.get("banned_until", 0)
        if unban_ts > now:
            ACTIVE_IP_BANS[ip] = unban_ts
        else:
            ips.pop(ip, None)

    for fp, info in list(fps.items()):
        unban_ts = info.get("banned_until", 0)
        if unban_ts > now:
            ACTIVE_FP_BANS[fp] = unban_ts
        else:
            fps.pop(fp, None)

    return bans_data


def save_active_bans(bans_data):
    for bp in ["/tmp/ip_bans.json", IP_BANS_FILE]:
        try:
            with open(bp, "w", encoding="utf-8") as f:
                json.dump(bans_data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass


def is_target_banned(ip: str, device_fp: str = ""):
    now = time.time()
    load_active_bans()
    if ip and ACTIVE_IP_BANS.get(ip, 0) > now:
        rem = int(ACTIVE_IP_BANS[ip] - now)
        return True, rem, f"IP ({ip})"
    if device_fp and ACTIVE_FP_BANS.get(device_fp, 0) > now:
        rem = int(ACTIVE_FP_BANS[device_fp] - now)
        return True, rem, f"Qurilma Barmoq Izi (Anti-VPN: {device_fp[:16]}...)"
    return False, 0, ""


def apply_target_ban(ip: str, device_fp: str = "", duration_sec: int = 900, dalil_id: str = "DALIL-BAN"):
    now = time.time()
    unban_ts = now + duration_sec
    bans_data = load_active_bans()
    ips = bans_data.setdefault("ips", {})
    fps = bans_data.setdefault("fps", {})

    now_str = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).strftime("%Y-%m-%d %H:%M:%S")

    if ip:
        ACTIVE_IP_BANS[ip] = unban_ts
        ips[ip] = {
            "banned_until": unban_ts,
            "dalil_id": dalil_id,
            "device_fp": device_fp,
            "banned_at": now_str
        }
    if device_fp:
        ACTIVE_FP_BANS[device_fp] = unban_ts
        fps[device_fp] = {
            "banned_until": unban_ts,
            "last_ip": ip,
            "dalil_id": dalil_id,
            "banned_at": now_str
        }

    save_active_bans(bans_data)
    return unban_ts


def add_target_penalty(ip: str, device_fp: str = "", penalty_sec: int = 60, dalil_id: str = "DALIL-PENALTY"):
    now = time.time()
    bans_data = load_active_bans()
    ips = bans_data.setdefault("ips", {})
    fps = bans_data.setdefault("fps", {})

    curr_unban = now
    if ip and ip in ips:
        curr_unban = max(curr_unban, ips[ip].get("banned_until", now))
    elif ip and ip in ACTIVE_IP_BANS:
        curr_unban = max(curr_unban, ACTIVE_IP_BANS[ip])

    if device_fp and device_fp in fps:
        curr_unban = max(curr_unban, fps[device_fp].get("banned_until", now))
    elif device_fp and device_fp in ACTIVE_FP_BANS:
        curr_unban = max(curr_unban, ACTIVE_FP_BANS[device_fp])

    new_unban = max(curr_unban, now) + penalty_sec
    now_str = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).strftime("%Y-%m-%d %H:%M:%S")

    if ip:
        ACTIVE_IP_BANS[ip] = new_unban
        rec = ips.get(ip, {})
        rec["banned_until"] = new_unban
        rec["dalil_id"] = dalil_id or rec.get("dalil_id", "DALIL-PENALTY")
        rec["device_fp"] = device_fp or rec.get("device_fp", "")
        rec["updated_at"] = now_str
        ips[ip] = rec

    if device_fp:
        ACTIVE_FP_BANS[device_fp] = new_unban
        rec = fps.get(device_fp, {})
        rec["banned_until"] = new_unban
        rec["last_ip"] = ip or rec.get("last_ip", "")
        rec["dalil_id"] = dalil_id or rec.get("dalil_id", "DALIL-PENALTY")
        rec["updated_at"] = now_str
        fps[device_fp] = rec

    save_active_bans(bans_data)
    return new_unban


def unban_single_target(target: str):
    bans_data = load_active_bans()
    ips = bans_data.setdefault("ips", {})
    fps = bans_data.setdefault("fps", {})

    removed = False
    if target in ips:
        del ips[target]
        ACTIVE_IP_BANS.pop(target, None)
        removed = True
    if target in fps:
        del fps[target]
        ACTIVE_FP_BANS.pop(target, None)
        removed = True

    ACTIVE_IP_BANS.pop(target, None)
    ACTIVE_FP_BANS.pop(target, None)
    save_active_bans(bans_data)
    return removed


def unban_all_targets():
    ACTIVE_IP_BANS.clear()
    ACTIVE_FP_BANS.clear()
    save_active_bans({"ips": {}, "fps": {}})


TG_EMOJIS = {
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
    "STAR_IOS": '<tg-emoji emoji-id="6028338546736107668">⭐️</tg-emoji>',
    "GEAR_IOS": '<tg-emoji emoji-id="5904258298764334001">⚙️</tg-emoji>',
    "DESK_IOS": '<tg-emoji emoji-id="5942734685976138521">🖥</tg-emoji>',
    "WEB": '<tg-emoji emoji-id="5942734685976138521">🌐</tg-emoji>',
    "CARD": '<tg-emoji emoji-id="5310079857177173730">💳</tg-emoji>',
    "ALERT": '<tg-emoji emoji-id="5992531108036614018">🚨</tg-emoji>',
    "BOOK": '<tg-emoji emoji-id="5309848534533579411">📚</tg-emoji>',
    "CHECK_ANIM": '<tg-emoji emoji-id="5309745068771415716">✅</tg-emoji>',
    "CHECK": '<tg-emoji emoji-id="5309745068771415716">✅</tg-emoji>',
    "ARROW_R": '<tg-emoji emoji-id="5992424562782903277">➡️</tg-emoji>',
    "TARGET": '<tg-emoji emoji-id="5992424562782903277">🎯</tg-emoji>',
    "SHIELD": '<tg-emoji emoji-id="5294108772178895423">🛡</tg-emoji>',
    "BELL": '<tg-emoji emoji-id="5294085892888111584">🔔</tg-emoji>',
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
}

TG_ICONS = {
    "WEB": "5942734685976138521",
    "CABINET": "5116582462276764538",
    "TARIFFS": "6244241334320762892",
    "SECURITY": "5294108772178895423",
    "STATUS": "5334863583706622360",
    "TIMESAVER": "5384611567125928766",
    "CONTACT": "5310177340049890783",
    "ROOT_PANEL": "6219549292458150316",
    "ADD_TEACHER": "5334943040601598580",
    "ADD_STUDENT": "5335041554266481048",
    "TEACHERS": "5766994197705921104",
    "STUDENTS": "5766994197705921104",
    "MSG_MENU": "5307598774829356439",
    "BACK": "5994729066140276639",
    "CHECK": "5309745068771415716",
    "CANCEL": "6030757850274336631",
    "STAR": "6028338546736107668",
    "TARGET": "5992424562782903277",
    "BROADCAST": "5294493566888876080",
    "SHIELD": "5294108772178895423",
    "BELL": "5294085892888111584",
    "SYNC": "5334804600920747400",
    "PIN": "5334798811304831817",
    "TRASH": "5334644244021781742",
    "KEY": "5334761857406215819",
    "WRITE": "5435884367014536083",
    "ALERT": "5992531108036614018"
}

MSG_TEMPLATES = {
    "remind_sub": {
        "title": "Obuna eslatmasi (Tugash arafasida)",
        "icon": TG_ICONS["BELL"],
        "body": (
            f"{TG_EMOJIS['BELL']} <b>Hurmatli {{name}} ustoz!</b> {TG_EMOJIS['WAVE']}\n"
            "━━━━━━━━━━━━━━━━━━━━━\n"
            f"Sizning <b>{{class}}</b> sinfingiz uchun AvtoEmaktab monitoring xizmati obuna muddati tez kunda yakuniga yetmoqda.\n\n"
            f"{TG_EMOJIS['CHART']} Jurnallaringiz har kuni uzluksiz, xatosiz tekshirilishi va darsdan keyin vaqtingiz tejalishi uchun obunani o'z vaqtida uzaytirishingizni tavsiya qilamiz! {TG_EMOJIS['STRONG']}\n\n"
            f"{TG_EMOJIS['TIMER']} <b>Har oyda 26 soat</b> qimmatli vaqtingizni va asabingizni tejang!\n"
            f"Bog'lanish va uzaytirish: @{ADMIN_USERNAME} {TG_EMOJIS['PHONE']}\n\n"
            f"<i>Biz bilan hamkorligingiz uchun tashakkur!</i> {TG_EMOJIS['HANDSHAKE']}"
        )
    },
    "report_ok": {
        "title": "Monitoring muvaffaqiyati (Kunlik hisobot)",
        "icon": TG_ICONS["CHECK"],
        "body": (
            f"{TG_EMOJIS['STATUS_ACTIVE']} <b>Hurmatli {{name}} ustoz!</b> {TG_EMOJIS['WAVE']}\n"
            "━━━━━━━━━━━━━━━━━━━━━\n"
            f"Bugungi barcha dars jurnallari muvaffaqiyatli tekshirildi va to'liq nazoratdan o'tkazildi! {TG_EMOJIS['CHECK_ANIM']}\n\n"
            f"{TG_EMOJIS['SHIELD']} <b>Anti-BAN himoyasi</b> to'liq ishladi va profillar xavfsiz holatda saqlandi.\n"
            f"{TG_EMOJIS['HOME']} Sinfingiz: <b>{{class}}</b>\n"
            f"{TG_EMOJIS['THUMB']} O'quvchilar ko'rsatkichi a'lo darajada.\n\n"
            f"<i>Batafsil ma'lumot va hisobotni /kabinet bo'limida ko'rishingiz mumkin.</i> {TG_EMOJIS['NERD']}"
        )
    },
    "tech_works": {
        "title": "Texnik xabarnoma (Tizim yangilandi)",
        "icon": TG_ICONS["SYNC"],
        "body": (
            f"{TG_EMOJIS['PARTY']} <b>Hurmatli {{name}} ustoz!</b> {TG_EMOJIS['WAVE']}\n"
            "━━━━━━━━━━━━━━━━━━━━━\n"
            f"{TG_EMOJIS['SYNC']} <b>AvtoEmaktab tizimida yangilanish:</b> Bot dizayni va xabarnomalar Telegram Premium animatsiyali zamonaviy emojilar bilan boyitildi! {TG_EMOJIS['STAR_IOS']}\n\n"
            f"{TG_EMOJIS['DIAMOND']} Endi kunlik monitoring hisobotlari va xabarlar yanada chiroyli, ko'rkam va tushunarli ko'rinishda yetkaziladi.\n"
            f"{TG_EMOJIS['HOME']} Sinfingiz: <b>{{class}}</b> jurnallari to'liq avtomatik rejimda tekshirilmoqda.\n"
            f"{TG_EMOJIS['CHECK_ANIM']} Siz tomondan qo'shimcha harakat talab etilmaydi.\n\n"
            f"{TG_EMOJIS['TIMER']} <b>Har oyda 26 soat</b> vaqtingizni tejashda davom etamiz! {TG_EMOJIS['STRONG']}\n"
            f"Murojaatlar uchun: @{ADMIN_USERNAME} {TG_EMOJIS['PHONE']}\n\n"
            f"<i>Hamkorligingiz uchun tashakkur!</i> {TG_EMOJIS['HANDSHAKE']}"
        )
    },
    "congrats": {
        "title": "Tabriknoma va Minnatdorchilik",
        "icon": TG_ICONS["STAR"],
        "body": (
            f"{TG_EMOJIS['PARTY']} <b>Hurmatli {{name}} ustoz!</b> {TG_EMOJIS['CLAP']}\n"
            "━━━━━━━━━━━━━━━━━━━━━\n"
            f"Mashaqqatli va sharafli kasbingizda ulkan zafarlar, sihat-salomatlik va oilaviy xotirjamlik tilaymiz! {TG_EMOJIS['HEART']}\n\n"
            f"{TG_EMOJIS['BOOK']} <b>{{class}}</b> sinfidagi o'quvchilaringiz doimo yuqori natijalar ko'rsatib, yuksak marralarni zabt etishsin!\n\n"
            f"{TG_EMOJIS['THUMB']} AvtoEmaktab jamoasi Sizning aziz vaqtingizni asrashdan hamisha mamnun! {TG_EMOJIS['WAVE']}\n\n"
            f"<i>Hurmat bilan, AvtoEmaktab Administratsiyasi</i> {TG_EMOJIS['UZB']}"
        )
    },
    "instruction": {
        "title": "Botdan foydalanish yo'riqnomasi",
        "icon": TG_ICONS["PIN"],
        "body": (
            f"{TG_EMOJIS['PIN']} <b>Hurmatli {{name}} ustoz!</b> {TG_EMOJIS['TEACHER']}\n"
            "━━━━━━━━━━━━━━━━━━━━━\n"
            "<b>AvtoEmaktab botidan unumli foydalanish bo'yicha eslatma:</b>\n\n"
            f"{TG_EMOJIS['NUM_1']} Shaxsiy hisob va obunani tekshirish uchun: /kabinet {TG_EMOJIS['TIMER']}\n"
            f"{TG_EMOJIS['NUM_2']} Yangi o'quvchi qo'shish yoki login-parollarni o'zgartirish zarur bo'lsa adminga yozing {TG_EMOJIS['PHONE']}\n"
            f"{TG_EMOJIS['NUM_3']} Kundalik hisobotlar dars jadvali yakunlangach avtomatik yetkaziladi {TG_EMOJIS['DESK_IOS']}\n\n"
            f"{TG_EMOJIS['STRONG']} Har qanday savollaringiz bo'lsa adminga murojaat qiling: @{ADMIN_USERNAME}"
        )
    },
    "maint_start": {
        "title": "Texnik ishlar boshlandi (Vaqtincha to'xtash)",
        "icon": TG_ICONS["ALERT"],
        "body": (
            f"{TG_EMOJIS['ALERT']} <b>DIQQAT: TEXNIK PROFILAKTIKA BOSHLANDI!</b> {TG_EMOJIS['GEAR_IOS']}\n"
            "━━━━━━━━━━━━━━━━━━━━━\n"
            f"Hurmatli <b>{{name}}</b> ustoz! {TG_EMOJIS['WAVE']}\n\n"
            f"{TG_EMOJIS['SYNC']} AvtoEmaktab tizimi serverlarida sifatni oshirish va yangi xavfsizlik himoyalarini o'rnatish maqsadida <b>rejaviy texnik ishlar</b> olib borilmoqda.\n\n"
            f"{TG_EMOJIS['TIMER']} Profilaktika davomida bot xizmatlarida vaqtincha tanaffus yoki sekinlashish kuzatilishi mumkin.\n"
            f"{TG_EMOJIS['SHIELD']} Sizning <b>{{class}}</b> sinfingiz ma'lumotlari, jurnallar va shaxsiy hisoblaringiz 100% to'liq xavfsiz holatda saqlanmoqda.\n\n"
            f"Ishlar yakunlanishi bilan tizim yana odatdagi tartibda to'liq ishga tushadi. Keltirilgan noqulaylik uchun uzr so'raymiz! {TG_EMOJIS['PRAY']}\n\n"
            f"Savollar yoki favqulodda holatlar uchun: @{ADMIN_USERNAME} {TG_EMOJIS['PHONE']}"
        )
    },
    "maint_end": {
        "title": "Texnik ishlar yakunlandi (Tizim yana faol)",
        "icon": TG_ICONS["CHECK"],
        "body": (
            f"{TG_EMOJIS['CHECK_ANIM']} <b>TEXNIK ISHLAR MUVAFFAQIYATLI YAKUNLANDI!</b> {TG_EMOJIS['ROCKET']}\n"
            "━━━━━━━━━━━━━━━━━━━━━\n"
            f"Hurmatli <b>{{name}}</b> ustoz! {TG_EMOJIS['WAVE']}\n\n"
            f"{TG_EMOJIS['PARTY']} AvtoEmaktab serverlaridagi barcha modernizatsiya va profilaktika jarayonlari muvaffaqiyatli yakunlandi.\n\n"
            f"{TG_EMOJIS['STATUS_ACTIVE']} Barcha xizmatlar, bot va avtomatik monitoring tizimi to'liq quvvat bilan odatiy rejimda ishlamoqda!\n"
            f"{TG_EMOJIS['HOME']} Sizning <b>{{class}}</b> sinfingiz bo'yicha jurnallar haftalik jadval asosida uzluksiz nazorat qilib boriladi.\n\n"
            f"Sabringiz va bizga bo'lgan ishonchingiz uchun minnatdormiz! {TG_EMOJIS['HANDSHAKE']}\n\n"
            f"Shaxsiy hisobingiz: /kabinet {TG_EMOJIS['NERD']}"
        )
    },
    "oferta_request": {
        "title": "Ommaviy Ofertani tasdiqlash eslatmasi",
        "icon": TG_ICONS["SHIELD"],
        "body": (
            f"{TG_EMOJIS['SHIELD']} <b>MUHIM: RASMIY OMMAVIY OFERTANI TASDIQLASH!</b> {TG_EMOJIS['BOOK']}\n"
            "━━━━━━━━━━━━━━━━━━━━━\n"
            f"Hurmatli <b>{{name}}</b> ustoz! {TG_EMOJIS['WAVE']}\n\n"
            f"AvtoEmaktab platformasi Sizning <b>{{class}}</b> sinfingiz uchun xavfsiz va qonuniy monitoring xizmatini taqdim etmoqda.\n\n"
            f"{TG_EMOJIS['ALERT']} O'zbekiston Respublikasi qonunchiligi (Fuqarolik Kodeksi va O'RQ-547 'Shaxsga doir ma'lumotlar to'g'risida'gi Qonun) talablariga muvofiq, xizmat ko'rsatish shartlarini rasman tasdiqlashingiz so'raladi.\n\n"
            f"{TG_EMOJIS['NUM_1']} <b>Tizim kafolati:</b> eMaktabdagi baholar, davomat va mavzular HECH QACHON o'zgartirilmaydi, faqat monitoring qilinadi.\n"
            f"{TG_EMOJIS['NUM_2']} <b>Maxfiylik:</b> Ma'lumotlaringiz uchinchi shaxslarga berilmaydi va qat'iy himoyalanadi.\n\n"
            f"{TG_EMOJIS['PIN']} <b>Ofertani tasdiqlash uchun:</b>\n"
            f"Pastdagi <b>«Ofertani Qabul Qilaman va Roziman»</b> tugmasini bir marta bosing yoki saytimizda o'qing: {WEB_APP_URL}oferta.html {TG_EMOJIS['WEB']}\n\n"
            f"<i>Xavfsiz va qonuniy hamkorligingiz uchun tashakkur!</i> {TG_EMOJIS['HANDSHAKE']}"
        )
    }
}


def get_template_text(tpl_key: str, teacher_name: str = "", teacher_class: str = "") -> str:
    tpl = MSG_TEMPLATES.get(tpl_key)
    if not tpl:
        return ""
    name_val = teacher_name or "Ustoz"
    cls_val = teacher_class or "Sizning"
    body = tpl["body"]
    return body.replace("{name}", name_val).replace("{class}", cls_val)


def get_template_keyboard(tpl_key: str, user_id: int = 0) -> InlineKeyboardMarkup | None:
    if tpl_key == "oferta_request":
        teachers = load_teachers()
        is_accepted = False
        if str(user_id) in teachers and teachers[str(user_id)].get("terms_accepted"):
            is_accepted = True
        if is_accepted:
            accept_btn = InlineKeyboardButton("Oferta Rasman Qabul Qilingan", callback_data="btn_oferta_already", icon_custom_emoji_id=TG_ICONS["CHECK"])
        else:
            accept_btn = InlineKeyboardButton("Ofertani Qabul Qilaman va Roziman", callback_data="btn_accept_oferta", icon_custom_emoji_id=TG_ICONS["CHECK"], style="success")
        return InlineKeyboardMarkup([
            [accept_btn],
            [
                InlineKeyboardButton("Saytda Ofertani O'qish", url=f"{WEB_APP_URL}oferta.html", icon_custom_emoji_id=TG_ICONS["WEB"]),
                InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])
            ]
        ])
    return None


def get_ip_bans_panel_data():
    bans_data = load_active_bans()
    ips = bans_data.get("ips", {})
    fps = bans_data.get("fps", {})
    now = time.time()
    active_ips = {k: v for k, v in ips.items() if v.get("banned_until", 0) > now}
    active_fps = {k: v for k, v in fps.items() if v.get("banned_until", 0) > now}

    if not active_ips and not active_fps:
        text = (
            f"{TG_EMOJIS['SHIELD']} <b>KIBER-BLOKIROVKA VA IP NAZORATI:</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━\n"
            "Hozirda hech qanday faol bloklangan IP yoki qurilma mavjud emas.\n\n"
            f"{TG_EMOJIS['STATUS_ACTIVE']} <i>Anti-VPN Barmoq Izi (Canvas/WebGL) va Tarpit (2.0s sun'iy kechikish) filtrlari to'liq faol holatda ishlamoqda.</i>"
        )
        btns = [
            [InlineKeyboardButton("Yangilash", callback_data="btn_admin_ip_bans", icon_custom_emoji_id=TG_ICONS["SYNC"])],
            [InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])]
        ]
        return text, InlineKeyboardMarkup(btns)

    lines = [
        f"{TG_EMOJIS['ALERT']} <b>KIBER-BLOKIROVKA VA IP NAZORATI ({len(active_ips)} ta IP):</b>\n━━━━━━━━━━━━━━━━━━━━━"
    ]
    btns = []
    idx = 1
    for ip_addr, info in active_ips.items():
        rem_min = max(1, int((info.get("banned_until", now) - now) // 60))
        rem_sec = int(info.get("banned_until", now) - now)
        d_id = info.get("dalil_id", "DALIL-BAN")
        fp = info.get("device_fp", "")
        fp_short = f"\nFP (Anti-VPN): <code>{fp[:14]}...</code>" if fp else ""
        lines.append(
            f"<b>{idx}. IP:</b> <code>{ip_addr}</code>\n"
            f"{TG_EMOJIS['TIMER']} <b>Qolgan vaqt:</b> {rem_min} daqiqa ({rem_sec}s)\n"
            f"<b>Dalil Qayd:</b> #{d_id}{fp_short}"
        )
        btns.append([
            InlineKeyboardButton(f"[UNBAN: {ip_addr}]", callback_data=f"unban_ip:{ip_addr}", icon_custom_emoji_id=TG_ICONS["CHECK"], style="success"),
            InlineKeyboardButton(f"[+10 MIN: {ip_addr}]", callback_data=f"extend_ban:{ip_addr}:600", icon_custom_emoji_id=TG_ICONS["SYNC"])
        ])
        idx += 1

    btns.append([
        InlineKeyboardButton("Barcha Bloklarni Bekor Qilish", callback_data="unban_all_ips", icon_custom_emoji_id=TG_ICONS["TRASH"], style="danger")
    ])
    btns.append([
        InlineKeyboardButton("Yangilash", callback_data="btn_admin_ip_bans", icon_custom_emoji_id=TG_ICONS["SYNC"]),
        InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])
    ])
    return "\n\n".join(lines), InlineKeyboardMarkup(btns)


def get_main_keyboard(user_id: int) -> InlineKeyboardMarkup:
    keyboard = [
        [InlineKeyboardButton("Haftalik Monitoring Rejalari", callback_data="btn_schedule", icon_custom_emoji_id=TG_ICONS["SYNC"], style="primary")],
        [
            InlineKeyboardButton("Mening Hisobim", callback_data="btn_cabinet", icon_custom_emoji_id=TG_ICONS["CABINET"]),
            InlineKeyboardButton("Tariflar", callback_data="btn_tariffs", icon_custom_emoji_id=TG_ICONS["TARIFFS"])
        ],
        [
            InlineKeyboardButton("Tizim Holati", callback_data="btn_status", icon_custom_emoji_id=TG_ICONS["STATUS"]),
            InlineKeyboardButton("Bog'lanish", callback_data="btn_admin_info", icon_custom_emoji_id=TG_ICONS["CONTACT"])
        ],
        [
            InlineKeyboardButton("Ommaviy Oferta", callback_data="btn_oferta", icon_custom_emoji_id=TG_ICONS["SHIELD"])
        ]
    ]
    # "Rasmiy Sayt" tugmasi faqat oddiy foydalanuvchilarga ko'rinadi
    # (adminda alohida "Root Boshqaruv Paneli" tugmasi bor, takrorini olib tashladik).
    if user_id != ROOT_ID:
        keyboard.insert(1, [InlineKeyboardButton("Rasmiy Sayt (Web App)", web_app=WebAppInfo(url=WEB_APP_URL), icon_custom_emoji_id=TG_ICONS["WEB"])])
    if user_id == ROOT_ID:
        keyboard.append([InlineKeyboardButton("Root Boshqaruv Paneli (Sayt)", web_app=WebAppInfo(url=ADMIN_PANEL_URL), icon_custom_emoji_id=TG_ICONS["ROOT_PANEL"], style="primary")])
        keyboard.append([
            InlineKeyboardButton("Yangi Ustoz Qo'shish", callback_data="btn_add_teacher", icon_custom_emoji_id=TG_ICONS["ADD_TEACHER"], style="success"),
            InlineKeyboardButton("Yangi O'quvchi Qo'shish", callback_data="btn_add_student", icon_custom_emoji_id=TG_ICONS["ADD_STUDENT"], style="success")
        ])
        keyboard.append([
            InlineKeyboardButton("Ustozlarga Xabar Yuborish", callback_data="btn_msg_menu", icon_custom_emoji_id=TG_ICONS["MSG_MENU"])
        ])
        keyboard.append([
            InlineKeyboardButton("Ta'tillar Boshqaruvi", callback_data="btn_vacation_menu", icon_custom_emoji_id=TG_ICONS["PIN"])
        ])
        keyboard.append([
            InlineKeyboardButton("Kiber-Blokirovka & IP Nazorati", callback_data="btn_admin_ip_bans", icon_custom_emoji_id=TG_ICONS["SECURITY"], style="danger")
        ])

    return InlineKeyboardMarkup(keyboard)


def get_main_reply_keyboard() -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton("Haftalik Rejalar"), KeyboardButton("Mening Hisobim")],
        [KeyboardButton("Tizim Holati"), KeyboardButton("Asosiy Menyu")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)


def get_back_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton("Haftalik Rejalar", callback_data="btn_schedule", icon_custom_emoji_id=TG_ICONS["SYNC"]),
            InlineKeyboardButton("Rasmiy Sayt", web_app=WebAppInfo(url=WEB_APP_URL), icon_custom_emoji_id=TG_ICONS["WEB"])
        ],
        [
            InlineKeyboardButton(
                "Bog'lanish",
                url=f"https://t.me/{ADMIN_USERNAME}",
                icon_custom_emoji_id=TG_ICONS["CONTACT"]
            ),
            InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])
        ]
    ]
    return InlineKeyboardMarkup(keyboard)



def get_welcome_text(user_first_name: str, user_id: int = 0) -> str:
    teachers = load_teachers()
    uid_str = str(user_id) if user_id else ""
    if uid_str in teachers and uid_str != str(ROOT_ID):
        t = teachers[uid_str]
        t_name = t.get("name", user_first_name)
        t_cls = t.get("class", "")
        cnt = t.get("students_count", 0)
        exp = t.get("expires_at", "—")
        return (
            f"{TG_EMOJIS['PARTY']} <b>Assalomu alaykum, {html.escape(t_name)} ustoz!</b> {TG_EMOJIS['WAVE']}\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"Siz <b>AvtoEmaktab</b> tizimida muvaffaqiyatli tanildingiz! {TG_EMOJIS['STRONG']}\n\n"
            f"{TG_EMOJIS['HOME']} <b>Sizning sinfingiz:</b> <b>{html.escape(t_cls)}</b>\n"
            f"{TG_EMOJIS['GRAD']} <b>Biriktirilgan o'quvchilar:</b> <b>{cnt} nafar</b>\n"
            f"{TG_EMOJIS['TIMER']} <b>Monitoring faollik muddati:</b> <b>{exp} gacha</b>\n\n"
            f"<i>O'quvchilaringiz ro'yxati va monitoring holatini ko'rish uchun <b>«Mening Hisobim»</b> tugmasini bosing yoki /kabinet buyrug'ini yuboring.</i>"
        )
    return (
        f"{TG_EMOJIS['STUDENT']} <b>Assalomu alaykum, {user_first_name}!</b> {TG_EMOJIS['WAVE']}\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>AvtoEmaktab</b> — eMaktab.uz tizimi uchun aqlli avtomatlashtirish va monitoring rasmiy botiga xush kelibsiz! {TG_EMOJIS['STRONG']}\n\n"
        f"{TG_EMOJIS['LIGHTNING']} <b>Xizmatimiz nima qiladi?</b>\n"
        f"Har kuni dars jadvalingiz tugashi bilanoq o'quvchilar profilingizga insoniy usulda kirilib, jurnallar tekshiriladi hamda shaxsiy Telegramingizga <b>1080p HD video va foto hisoboti</b> yetkaziladi.\n\n"
        f"{TG_EMOJIS['SHIELD']} <b>Ishonchli Anti-BAN Himoyasi</b> (Tungi taqiq xavfsizligi)\n"
        f"{TG_EMOJIS['TIMER']} <b>Har oyda 26 soat</b> qimmatli vaqtingizni va asabingizni tejang!\n\n"
        f"<i>Quyidagi menyu orqali xizmat bilan to'liq tanishing:</i>"
    )


def get_cabinet_text(user_id: int, user_first_name: str) -> str:
    teachers = load_teachers()
    uid_str = str(user_id)

    if user_id == ROOT_ID:
        students = load_students()
        by_sinf = {}
        for s in students:
            sf = s.get("sinf", "Boshqa")
            by_sinf[sf] = by_sinf.get(sf, 0) + 1
        sinf_lines = []
        for sf, cnt in sorted(by_sinf.items()):
            # find teacher for this class
            t_obj = next((t for t in teachers.values() if t.get("class", "").upper() == sf.upper()), None)
            t_name = t_obj.get("name", "Ustoz") if t_obj else "—"
            sinf_lines.append(f"• <b>{sf} sinfi:</b> {cnt} ta o'quvchi (Ustoz: {t_name})")
        sinfs_str = "\n".join(sinf_lines) if sinf_lines else "Hozircha sinflar yo'q"
        return (
            f"{TG_EMOJIS['CROWN']} <b>BOSH ADMINISTRATOR KABINETI (Root)</b> {TG_EMOJIS['WAVE']}\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"Siz tizimning mutlaq boshqaruvchisisiz. {TG_EMOJIS['UNLOCK']}\n\n"
            f"{TG_EMOJIS['HOME']} <b>Faol Sinflar ({len(by_sinf)} ta):</b>\n"
            f"{sinfs_str}\n\n"
            f"{TG_EMOJIS['GRAD']} <b>Jami o'quvchilar:</b> <b>{len(students)} ta</b>\n"
            f"{TG_EMOJIS['TEACHER']} <b>Ulangan ustozlar:</b> <b>{len([t for t in teachers.values() if t.get('class') != 'Super Admin'])} ta</b>\n\n"
            f"<i>Quyidagi tugmalar orqali sinflar va hisoblarni boshqaring:</i>"
        )

    if uid_str in teachers:
        t = teachers[uid_str]
        name = t.get("name", user_first_name)
        cls = t.get("class", "Aniqlanmagan")
        cnt = t.get("students_count", 0)
        exp = t.get("expires_at", "—")

        days_left_str = ""
        try:
            exp_date = datetime.strptime(exp, "%Y-%m-%d").date()
            today = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
            delta = (exp_date - today).days
            if delta > 0:
                days_left_str = f"({delta} kun qoldi)"
                status_icon = f"{TG_EMOJIS['STATUS_ACTIVE']} Faol"
            elif delta == 0:
                days_left_str = "(Bugun tugaydi)"
                status_icon = f"{TG_EMOJIS['BELL']} Oxirgi kun"
            else:
                days_left_str = f"({abs(delta)} kun oldin tugagan)"
                status_icon = f"{TG_EMOJIS['STATUS_INACTIVE']} To'xtatilgan"
        except Exception:
            status_icon = f"{TG_EMOJIS['STATUS_ACTIVE']} Faol"

        terms_accepted = t.get("terms_accepted", False)
        terms_text = f"{TG_EMOJIS['STATUS_ACTIVE']} Qabul qilingan" if terms_accepted else f"{TG_EMOJIS['STATUS_INACTIVE']} Kutilmoqda (/oferta)"

        return (
            f"{TG_EMOJIS['TEACHER']} <b>Hurmatli {name} ustoz!</b> {TG_EMOJIS['WAVE']}\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"{TG_EMOJIS['HOME']} <b>Sinfingiz:</b> {cls} ({cnt} nafar o'quvchi)\n"
            f"{TG_EMOJIS['CHART']} <b>Tarif:</b> Sinf Rahbar {TG_EMOJIS['THUMB']}\n"
            f"{TG_EMOJIS['STRONG']} <b>Holati:</b> {status_icon}\n"
            f"{TG_EMOJIS['SHIELD']} <b>Shartnoma (Oferta):</b> {terms_text}\n"
            f"{TG_EMOJIS['TIMER']} <b>Obuna tugash sanasi:</b> {exp} {days_left_str}\n\n"
            f"<i>Hisobingiz bo'yicha hisobotlar dars yakunida avtomatik yetkaziladi.</i> {TG_EMOJIS['CLAP']}"
        )
    else:
        return (
            f"{TG_EMOJIS['FORBIDDEN']} <b>KIRISH CHEKLANGAN!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"Assalomu alaykum, {user_first_name}! {TG_EMOJIS['WAVE']}\n\n"
            f"Ushbu bot faqat <b>AvtoEmaktab</b> xizmatiga rasman ulangan sinf rahbarlari uchun mo'ljallangan.\n\n"
            f"Botdan foydalanish uchun <b>@{ADMIN_USERNAME}</b> profili bilan bog'laning. {TG_EMOJIS['PHONE']}\n\n"
            f"<b>Telegram ID:</b> <code>{user_id}</code>"
        )


def get_tariffs_text() -> str:
    return (
        f"{TG_EMOJIS['DIAMOND']} <b>AvtoEmaktab Shaffof Tariflari:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"{TG_EMOJIS['NUM_1']} <b>SINF RAHBAR (Eng Ommabop):</b>\n"
        f"• Narxi: <b>1 000 so'm / 1 o'quvchiga</b>\n"
        f"• O'quvchilar soni 50 tadan oshmasligi kerak\n"
        f"• Masalan: 30 ta o'quvchi = <b>30 000 so'm / oyiga</b>\n"
        f"• Kunlik 1080p HD Video + Rasm hisoboti {TG_EMOJIS['CLAP']}\n"
        f"• {TG_EMOJIS['SHIELD']} Ishonchli Anti-BAN va Tungi Taqiq himoyasi {TG_EMOJIS['STRONG']}\n"
        f"• <i>26 soat qimmatli vaqtingiz tejaladi!</i> {TG_EMOJIS['TIMER']}\n\n"
        f"{TG_EMOJIS['NUM_2']} <b>KATTA PAKET (2 - 5 ta sinf):</b>\n"
        f"• Narxi: Kelishilgan narxda (Chegirma bilan) {TG_EMOJIS['HANDSHAKE']}\n"
        f"• Har bir ustozga faqat o'z sinfi hisoboti\n"
        f"• Alohida guruhlangan Telegram albom\n\n"
        f"{TG_EMOJIS['NUM_3']} <b>BUTUN MAKTAB:</b>\n"
        f"• Narxi: <b>$240 / oyiga</b> (To'lov O'zR MB kursi bo'yicha so'mda)\n"
        f"• 30 tagacha sinflar va ulardagi barcha ota-onalar\n"
        f"• To'liq maktab monitoringi va nazorati {TG_EMOJIS['CHART']}"
    )


def get_security_text() -> str:
    return (
        f"{TG_EMOJIS['SHIELD']} <b>Anti-BAN va Tungi Taqiq Xavfsizlik Tizimi:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"{TG_EMOJIS['NUM_1']} {TG_EMOJIS['SLEEP']} <b>21:45 - 07:00 Tungi Taqiq Himoyasi:</b>\n"
        f"eMaktab.uz tizimi o'qituvchi va o'quvchilar tungi soatlarda kirmasligini nazorat qiladi. "
        f"Shu sababli botimiz soat 21:45 dan 07:00 gacha har qanday kirishni avtomatik to'xtatadi.\n\n"
        f"{TG_EMOJIS['NUM_2']} {TG_EMOJIS['WRITE']} <b>Insoniy Klaviatura Simulyatsiyasi (Playwright):</b>\n"
        f"Tizim harflarni robotdek bir zumda emas, inson barmoqlari tezligida (60-110ms tasodifiy kechikish bilan) kiritadi.\n\n"
        f"{TG_EMOJIS['NUM_3']} {TG_EMOJIS['LOCK']} <b>Maxfiylik va Shifrlash:</b>\n"
        f"Sizning hisobingiz faqat o'zingizga tegishli bo'lib, uchinchi shaxslarga berilmaydi va "
        f"faqat server lokal xotirasida xavfsiz ishlatiladi. {TG_EMOJIS['THUMB']}"
    )


def get_timesaver_text() -> str:
    return (
        f"{TG_EMOJIS['TIMER']} <b>Har oyda 26 soat qanday tejaladi?</b> {TG_EMOJIS['TIMER']}\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"Har bir sinf rahbari kuniga o'rtacha <b>50 daqiqa</b> vaqtini:\n"
        f"• eMaktab saytiga kirish va yuklanishini kutishga;\n"
        f"• 30+ o'quvchining baholari qo'yilganini tekshirishga;\n"
        f"• Qolib ketgan darslarni qidirishga sarflaydi.\n\n"
        f"{TG_EMOJIS['CHART']} <b>Bir oyda:</b> 26 ish kuni × 1 soat = <b>26 soat!</b>\n"
        f"Bu 3 dan ortiq to'liq ish kuni degani!\n\n"
        f"{TG_EMOJIS['PARTY']} <b>AvtoEmaktab bilan:</b>\n"
        f"Dars tugashi bilanoq shaxsiy Telegramingizga tayyor hisobot keladi. "
        f"Siz bu vaqtni dam olishga, o'zingizga va oilangizga bag'ishlaysiz! {TG_EMOJIS['CLAP']}"
    )


def get_status_text() -> str:
    tashkent_tz = zoneinfo.ZoneInfo("Asia/Tashkent")
    now = datetime.now(tashkent_tz)
    is_curfew = config.is_curfew_time(now)

    day_idx = now.weekday()
    day_keys = ["dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"]
    day_names = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]

    sch_data = load_schedule()
    is_vac, vac_info = config.check_vacation_mode(sch_data, now)
    if is_vac:
        vac_name = vac_info.get("name", "1 - chorak ta'tili")
        start_d = vac_info.get("start_date", "")
        end_d = vac_info.get("end_date", "")
        resume_d = vac_info.get("resume_date", "10-noyabr")
        status_badge = f"{TG_EMOJIS['SLEEP']} <b>TA'TIL REJIMI FAOL ({vac_name.upper()})</b>"
        status_desc = f"{start_d} dan {end_d} gacha maktablarda ta'til munosabati bilan tizim kirmaydi. Darslar {resume_d} dan davom etadi."
    elif is_curfew:
        status_badge = f"{TG_EMOJIS['SLEEP']} <b>TUNGI TAQIQ FAOL</b> (Dam olish rejimi)"
        status_desc = "21:45 - 07:00 oralig'ida login qilish xavfsizlik yuzasidan to'xtatilgan."
    else:
        status_badge = f"{TG_EMOJIS['STATUS_ACTIVE']} <b>KUNDUZI MONITORING FAOL</b>"
        status_desc = "Haftalik maxsus tasodifiy grafik bo'yicha hisobotlar shakllantirilmoqda."

    active_days = [d.lower() for d in sch_data.get("active_days", ["dushanba", "seshanba", "chorshanba", "payshanba", "juma"])]
    daily_sch = sch_data.get("daily_schedule", {})
    t_dush = daily_sch.get("dushanba", "16:40")
    t_sesh = daily_sch.get("seshanba", "15:45")
    t_chor = daily_sch.get("chorshanba", "16:35")
    t_pay = daily_sch.get("payshanba", "17:50")
    t_jum = daily_sch.get("juma", "18:15")

    is_today_active = day_keys[day_idx] in active_days
    if is_vac:
        today_time = f"{vac_info.get('name', 'Ta\'tilda')} (Darslar yo'q)"
    else:
        today_time = daily_sch.get(day_keys[day_idx], "17:25") if is_today_active else "Dam olish kuni"

    return (
        f"{TG_EMOJIS['CHART']} <b>AvtoEmaktab Tizim Monitoringi:</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━\n"
        f"{TG_EMOJIS['TIMER']} Hozirgi Toshkent vaqti: <b>{now.strftime('%H:%M:%S')}</b>\n"
        f"Sana: <b>{now.strftime('%Y-%m-%d')}</b>\n"
        f"Holat: {status_badge}\n\n"
        f"{TG_EMOJIS['PIN']} <b>Bugungi ishga tushish vaqti:</b> <b>{today_time} ({day_names[day_idx]})</b>\n\n"
        f"{TG_EMOJIS['BOOK']} <b>Haftalik Ish Grafigi (Dushanba - Juma):</b>\n"
        f"• Dushanba: {t_dush} | Seshanba: {t_sesh}\n"
        f"• Chorshanba: {t_chor} | Payshanba: {t_pay}\n"
        f"• Juma: {t_jum} | Shanba, Yak: <i>Dam olish kunlari</i>\n\n"
        f"{status_desc}\n\n"
        f"<i>Xizmat serverlari 24/7 rejimida uzluksiz ishlamoqda.</i> {TG_EMOJIS['STRONG']}"
    )


def get_schedule_text() -> str:
    tashkent_tz = zoneinfo.ZoneInfo("Asia/Tashkent")
    now = datetime.now(tashkent_tz)
    day_idx = now.weekday()
    day_names = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]
    day_keys = ["dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"]
    today_name = day_names[day_idx]

    sch_data = load_schedule()
    is_vac, vac_info = config.check_vacation_mode(sch_data, now)

    active_days = [d.lower() for d in sch_data.get("active_days", ["dushanba", "seshanba", "chorshanba", "payshanba", "juma"])]
    daily_sch = sch_data.get("daily_schedule", {})
    t_dush = daily_sch.get("dushanba", "16:40")
    t_sesh = daily_sch.get("seshanba", "15:45")
    t_chor = daily_sch.get("chorshanba", "16:35")
    t_pay = daily_sch.get("payshanba", "17:50")
    t_jum = daily_sch.get("juma", "18:15")

    students = load_students()
    total_students = len(students) if students else 151

    # 5 kunga (Dushanba - Juma) adolatli taqsimlash
    c1_base = total_students // 5
    c1_rem = total_students % 5
    c1_counts = [c1_base + (1 if i < c1_rem else 0) for i in range(5)]

    schedule_data = [
        ("Dushanba", t_dush, f"{c1_counts[0]} ta hisob monitoringi", True),
        ("Seshanba", t_sesh, f"{c1_counts[1]} ta hisob monitoringi", True),
        ("Chorshanba", t_chor, f"{c1_counts[2]} ta hisob monitoringi", True),
        ("Payshanba", t_pay, f"{c1_counts[3]} ta hisob monitoringi", True),
        ("Juma", t_jum, f"{c1_counts[4]} ta hisob monitoringi", True),
        ("Shanba", "—", "Dam olish kuni", False),
        ("Yakshanba", "—", "Dam olish kuni", False)
    ]

    lines = []
    for idx, (d_name, d_time, d_note, is_active) in enumerate(schedule_data):
        active_mark = f" {TG_EMOJIS['STATUS_ACTIVE']} <b>[BUGUN]</b>" if idx == day_idx else ""
        if is_active:
            lines.append(f"• <b>{d_name}: {d_time}</b>{active_mark}\n  └ <i>{d_note}</i>")
        else:
            lines.append(f"• <b>{d_name}:</b> {d_time}{active_mark}\n  └ <i>{d_note}</i>")

    schedule_table = "\n".join(lines)
    if is_vac:
        vac_name = vac_info.get("name", "1 - chorak ta'tili")
        resume_d = vac_info.get("resume_date", "10-noyabr")
        today_time_str = f"{vac_name} (Darslar {resume_d} dan boshlanadi)"
        plan_desc = f"{vac_info.get('start_date', '')} dan {vac_info.get('end_date', '')} gacha maktablarda rasmiy ta'til. Darslar va monitoring {resume_d} dan to'liq qayta boshlanadi."
    else:
        today_time_str = f"soat {schedule_data[day_idx][1]}" if schedule_data[day_idx][3] else "Dam olish kuni"
        plan_desc = f"Barcha {total_students} ta hisob haftalik dars kunlariga (Dushanbadan Jumagacha) teng taqsimlangan bo'lib, har bir hisobga muntazam kirib chiqiladi."

    return (
        f"{TG_EMOJIS['TIMER']} <b>AvtoEmaktab To'liq Monitoring Rejalari:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"{TG_EMOJIS['PIN']} <b>Bugungi holat:</b> <b>{today_name} — {today_time_str}</b>\n\n"
        f"{TG_EMOJIS['BOOK']} <b>Haftalik Ish Vaqtlari Jadvali:</b>\n"
        f"{schedule_table}\n\n"
        f"{TG_EMOJIS['SYNC']} <b>Haftalik Qamrov Grafigi:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"{plan_desc}\n\n"
        f"{TG_EMOJIS['SHIELD']} <b>Xavfsizlik va Anti-BAN Rejasi:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"• {TG_EMOJIS['SLEEP']} <b>Tungi taqiq:</b> 21:45 dan 07:00 gacha login qilish qat'iyan to'xtatiladi.\n"
        f"• {TG_EMOJIS['TIMER']} <b>Insoniy kechikish:</b> Har bir hisob oralig'ida 20 — 45 soniya tasodifiy pauza.\n"
        f"• {TG_EMOJIS['STRONG']} <b>Boshlanish himoyasi:</b> Ishga tushishdan oldin tasodifiy kutish.\n\n"
        f"<i>Barcha jarayonlar serverda to'liq avtomatik ishlaydi.</i> {TG_EMOJIS['ROCKET']}"
    )


VACATION_PRESETS = {
    "chorak_1": {
        "name": "1 - chorak ta'tili",
        "start_date": "2026-11-04",
        "end_date": "2026-11-09",
        "resume_date": "10-noyabr"
    },
    "chorak_2": {
        "name": "2 - chorak ta'tili",
        "start_date": "2026-12-28",
        "end_date": "2027-01-10",
        "resume_date": "11-yanvar"
    },
    "chorak_3": {
        "name": "3 - chorak ta'tili",
        "start_date": "2027-03-21",
        "end_date": "2027-03-27",
        "resume_date": "28-mart"
    },
    "chorak_4": {
        "name": "4 - chorak ta'tili",
        "start_date": "2027-05-26",
        "end_date": "2027-09-01",
        "resume_date": "2-sentabr"
    },
    "kuzgi": {
        "name": "1 - chorak ta'tili",
        "start_date": "2026-11-04",
        "end_date": "2026-11-09",
        "resume_date": "10-noyabr"
    },
    "qishki": {
        "name": "2 - chorak ta'tili",
        "start_date": "2026-12-28",
        "end_date": "2027-01-10",
        "resume_date": "11-yanvar"
    },
    "bahorgi": {
        "name": "3 - chorak ta'tili",
        "start_date": "2027-03-21",
        "end_date": "2027-03-27",
        "resume_date": "28-mart"
    },
    "yozgi": {
        "name": "4 - chorak ta'tili",
        "start_date": "2027-05-26",
        "end_date": "2027-09-01",
        "resume_date": "2-sentabr"
    }
}


def format_vacation_start_msg(teacher_name: str, vac_cfg: dict) -> str:
    v_name = vac_cfg.get("name", "Ta'til")
    s_date = vac_cfg.get("start_date", "")
    e_date = vac_cfg.get("end_date", "")
    r_date = vac_cfg.get("resume_date", "")
    return (
        f"{TG_EMOJIS['BELL']} <b>RASMIY XABARNOMA: TA'TIL REJIMI</b> {TG_EMOJIS['PIN']}\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"Hurmatli <b>{html.escape(teacher_name)}</b> ustoz!\n\n"
        f"<b>{s_date}</b> dan <b>{e_date}</b> gacha <b>{html.escape(v_name)}</b> munosabati bilan "
        f"eMaktab avtomatlashtirilgan monitoring tizimi vaqtincha to'xtatildi.\n\n"
        f"{TG_EMOJIS['TIMER']} <b>Darslar boshlanishi:</b> <b>{r_date}</b> dan\n\n"
        f"{TG_EMOJIS['SHIELD']} <i>Ta'til davrida o'quvchilaringiz hisoblari to'liq xavfsiz holda saqlanadi.</i>"
    )


def format_vacation_reminder_msg(teacher_name: str, vac_cfg: dict) -> str:
    v_name = vac_cfg.get("name", "Ta'til")
    r_date = vac_cfg.get("resume_date", "")
    return (
        f"{TG_EMOJIS['BELL']} <b>ESLATMA: DARSLAR BOSHLANMOQDA</b> {TG_EMOJIS['PIN']}\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"Hurmatli <b>{html.escape(teacher_name)}</b> ustoz!\n\n"
        f"<b>{html.escape(v_name)}</b> o'z yakuniga yetmoqda. Ertadan (<b>{r_date}</b> dan) "
        f"eMaktab avtomatlashtirilgan monitoring tizimi odatiy ish grafigida davom etadi.\n\n"
        f"{TG_EMOJIS['CHECK']} <i>Monitoring jadvali bo'yicha barcha hisobotlar har kungi tartibda Telegram orqali yuboriladi.</i>"
    )


async def broadcast_vacation_notification(app, notif_type: str, sch_data: dict) -> dict:
    vac_cfg = sch_data.get("vacation_mode", {})
    teachers = load_teachers()
    success_count = 0
    fail_count = 0

    for uid_str, t_info in teachers.items():
        if t_info.get("status") == "inactive":
            continue
        try:
            t_uid = int(uid_str)
            t_name = t_info.get("name", "Ustoz")
            if notif_type == "start":
                text = format_vacation_start_msg(t_name, vac_cfg)
            else:
                text = format_vacation_reminder_msg(t_name, vac_cfg)

            await app.bot.send_message(chat_id=t_uid, text=text, parse_mode=ParseMode.HTML)
            success_count += 1
        except Exception as e:
            fail_count += 1
            logger.warning(f"Vacation notification failed for {uid_str}: {e}")

    now_str = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).strftime("%Y-%m-%d %H:%M:%S")
    if "notifications" not in vac_cfg:
        vac_cfg["notifications"] = {}

    if notif_type == "start":
        vac_cfg["notifications"]["start_sent_at"] = now_str
    else:
        vac_cfg["notifications"]["reminder_sent_at"] = now_str

    sch_data["vacation_mode"] = vac_cfg
    save_schedule_locally(sch_data)
    sync_file_to_github("schedule_config.json", sch_data, f"chore(vacation): record {notif_type} notification sent")

    return {
        "success": success_count,
        "failed": fail_count,
        "total": success_count + fail_count
    }


def get_vacation_text(sch_data: dict) -> str:
    tashkent_tz = zoneinfo.ZoneInfo("Asia/Tashkent")
    now = datetime.now(tashkent_tz)
    is_vac, vac_info = config.check_vacation_mode(sch_data, now)

    vac_cfg = sch_data.get("vacation_mode", {})
    enabled = vac_cfg.get("enabled", False)
    name = vac_cfg.get("name", "1 - chorak ta'tili")
    start_d = vac_cfg.get("start_date", "2026-11-04")
    end_d = vac_cfg.get("end_date", "2026-11-09")
    resume_d = vac_cfg.get("resume_date", "10-noyabr")

    notif = vac_cfg.get("notifications", {})
    start_sent = notif.get("start_sent_at")
    rem_sent = notif.get("reminder_sent_at")

    start_notif_str = f"Yuborilgan ({start_sent})" if start_sent else "Yuborilmagan"
    rem_notif_str = f"Yuborilgan ({rem_sent})" if rem_sent else f"Kutilmoqda ({end_d})"

    try:
        from datetime import date
        end_date_obj = date.fromisoformat(str(end_d).strip())
        is_past = now.date() > end_date_obj
    except Exception:
        is_past = False

    if is_vac:
        status_line = f"{TG_EMOJIS['STATUS_ACTIVE']} <b>FAOL (Tizim muzlatilgan, kirmaydi)</b>"
    elif is_past:
        status_line = f"{TG_EMOJIS['STATUS_INACTIVE']} <b>YAKUNLANGAN (Darslar davom etmoqda)</b>"
    elif enabled:
        status_line = f"{TG_EMOJIS['TIMER']} <b>KUTILMOQDA (Sanasi kelganda faollashadi)</b>"
    else:
        status_line = f"{TG_EMOJIS['STATUS_INACTIVE']} <b>O'CHIRILGAN (Tizim odatiy dars rejimida)</b>"

    return (
        f"{TG_EMOJIS['PIN']} <b>TA'TILLAR VA TAQVIM BOSHQARUVI</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Holat:</b> {status_line}\n"
        f"<b>Ta'til nomi:</b> <b>{name}</b>\n"
        f"<b>Belgilangan muddat:</b> <code>{start_d}</code> dan <code>{end_d}</code> gacha\n"
        f"<b>Darslar boshlanishi:</b> <b>{resume_d}</b>\n"
        f"<b>Hozirgi sana:</b> <code>{now.strftime('%Y-%m-%d %H:%M')}</code>\n\n"
        f"{TG_EMOJIS['BELL']} <b>Ustozlarga xabarnomalar:</b>\n"
        f"• Ta'til boshlanishi: <code>{start_notif_str}</code>\n"
        f"• Dars eslatmasi (1 kun oldin): <code>{rem_notif_str}</code>\n\n"
        f"{TG_EMOJIS['SHIELD']} <b>Avtomatlashtirish qoidasi:</b>\n"
        f"Ta'til davrida barcha kirishlar muzlatiladi va GitHub Actions daqiqalari 100% tejaladi. "
        f"Belgilangan muddat yakunlangach, tizim avtomatik ravishda dars grafigiga qaytadi.\n\n"
        f"<i>Quyidagi tugmalar orqali ta'tilni boshqaring:</i>"
    )


def get_vacation_keyboard(sch_data: dict) -> InlineKeyboardMarkup:
    vac_cfg = sch_data.get("vacation_mode", {})
    enabled = vac_cfg.get("enabled", False)

    if enabled:
        toggle_btn = InlineKeyboardButton("Ta'tilni O'chirish (Rejimni bekor qilish)", callback_data="vac_act:disable", icon_custom_emoji_id=TG_ICONS["CANCEL"])
    else:
        toggle_btn = InlineKeyboardButton("Ta'tilni Yoqish (Muzlatish)", callback_data="vac_act:enable", icon_custom_emoji_id=TG_ICONS["CHECK"])

    kb = [
        [toggle_btn],
    ]

    if enabled:
        kb.append([
            InlineKeyboardButton("Ta'til E'lonini Yuborish", callback_data="vac_act:notify_start", icon_custom_emoji_id=TG_ICONS["BELL"]),
            InlineKeyboardButton("Dars Eslatmasini Yuborish", callback_data="vac_act:notify_reminder", icon_custom_emoji_id=TG_ICONS["BELL"])
        ])

    kb.extend([
        [
            InlineKeyboardButton("1 - chorak ta'tili (4-9 noyabr)", callback_data="vac_set:chorak_1", icon_custom_emoji_id=TG_ICONS["PIN"]),
            InlineKeyboardButton("2 - chorak ta'tili (28 dek - 10 yan)", callback_data="vac_set:chorak_2", icon_custom_emoji_id=TG_ICONS["PIN"])
        ],
        [
            InlineKeyboardButton("3 - chorak ta'tili (21-27 mart)", callback_data="vac_set:chorak_3", icon_custom_emoji_id=TG_ICONS["PIN"]),
            InlineKeyboardButton("4 - chorak ta'tili (26 may - 1 sen)", callback_data="vac_set:chorak_4", icon_custom_emoji_id=TG_ICONS["PIN"])
        ],
        [
            InlineKeyboardButton("Maxsus Sana Kiritish", callback_data="vac_act:custom_prompt", icon_custom_emoji_id=TG_ICONS["WRITE"])
        ],
        [
            InlineKeyboardButton("Root Boshqaruv", callback_data="btn_cabinet", icon_custom_emoji_id=TG_ICONS["BACK"]),
            InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])
        ]
    ])
    return InlineKeyboardMarkup(kb)


def get_oferta_text() -> str:
    return (
        f"{TG_EMOJIS['BOOK']} <b>OMMAVIY OFERTA (FOYDALANISH SHARTNOMASI)</b> {TG_EMOJIS['SHIELD']}\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>Ushbu hujjat O'zbekiston Respublikasi Fuqarolik Kodeksining 367 va 369-moddalariga muvofiq, AvtoEmaktab platformasi xizmatlaridan foydalanish bo'yicha rasmiy Ommaviy Oferta (shartnoma) hisoblanadi.</i>\n\n"
        f"{TG_EMOJIS['NUM_1']} <b>1. XIZMATNING MOHIYATI VA HUQUQIY ASOSI:</b>\n"
        f"• Platforma o'qituvchilar va sinf rahbarlarining vaqtini tejash maqsadida RPA (insoniy harakatlarni avtomatlashtirish) texnologiyasi orqali eMaktab.uz tizimidagi jurnallarni avtomatik monitoring qilish xizmatini ko'rsatadi.\n"
        f"• <b>QAT'IY KAFOLAT:</b> Tizim hech qanday baholarni, davomatni yoki dars ma'lumotlarini O'ZGARTIRMAYDI, tahrirlamaydi va soxtalashtirmaydi (O'zR JK 228-moddasi). Xizmat faqat ko'rib chiqish (monitoring) bilan cheklanadi.\n\n"
        f"{TG_EMOJIS['NUM_2']} <b>2. OFERTANI QABUL QILISH (AKSEPT):</b>\n"
        f"• Botdan foydalanish, /start buyrug'ini yuborish, hisoblarni monitoringga qo'shish yoki xizmatdan foydalanish ushbu Ofertani to'liq va so'zsiz qabul qilish (aksept) hisoblanadi (O'zR FK 370-moddasi).\n\n"
        f"{TG_EMOJIS['NUM_3']} <b>3. FOYDALANUVCHI MAS'ULIYATI:</b>\n"
        f"• Foydalanuvchi tizimga taqdim etayotgan hisob ma'lumotlari (login/parollar) o'ziga tegishli ekanligini yoki ulardan foydalanishga qonuniy vakolati borligini kafolatlaydi.\n"
        f"• Begona shaxslarning hisob ma'lumotlarini ruxsatsiz kiritish qat'iyan man etiladi.\n\n"
        f"{TG_EMOJIS['NUM_4']} <b>4. MAXFIYLIK VA SHAXSIY MA'LUMOTLAR HIMOYA (O'RQ-547):</b>\n"
        f"• O'zbekiston Respublikasining 'Shaxsga doir ma'lumotlar to'g'risida'gi Qonuniga binoan, taqdim etilgan barcha ma'lumotlar faqat monitoring xizmati uchun qayta ishlanadi.\n"
        f"• Ma'lumotlar uchinchi shaxslarga berilmaydi, tarqatilmaydi va tijoriy maqsadlarda sotilmaydi.\n\n"
        f"{TG_EMOJIS['NUM_5']} <b>5. JAVOBGARLIKNING CHEKLANISHI (FORS-MAJOR):</b>\n"
        f"• AvtoEmaktab mustaqil tahliliy dasturiy platforma hisoblanadi. eMaktab.uz tizimidagi texnik profilaktikalar, server uzilishlari yoki sayt yangilanishlari oqibatidagi vaqtinchalik uzilishlar uchun platforma ma'muriyati javobgar bo'lmaydi.\n\n"
        f"{TG_EMOJIS['UZB']} <b>Bog'lanish va qo'llab-quvvatlash:</b> @{ADMIN_USERNAME}"
    )


def get_oferta_keyboard(user_id: int) -> InlineKeyboardMarkup:
    teachers = load_teachers()
    is_accepted = False
    if str(user_id) in teachers and teachers[str(user_id)].get("terms_accepted"):
        is_accepted = True

    if is_accepted:
        accept_btn = InlineKeyboardButton("Oferta Rasman Qabul Qilingan", callback_data="btn_oferta_already", icon_custom_emoji_id=TG_ICONS["CHECK"])
    else:
        accept_btn = InlineKeyboardButton("Ofertani Qabul Qilaman va Roziman", callback_data="btn_accept_oferta", icon_custom_emoji_id=TG_ICONS["CHECK"], style="success")

    keyboard = [
        [accept_btn],
        [
            InlineKeyboardButton("Veb-sahifada Ko'rish", url=f"{WEB_APP_URL}oferta.html", icon_custom_emoji_id=TG_ICONS["WEB"]),
            InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])
        ]
    ]
    return InlineKeyboardMarkup(keyboard)


def get_admin_info_text() -> str:
    return (
        f"{TG_EMOJIS['NERD']} <b>Bog'lanish va Qo'llab-quvvatlash:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"Savollaringiz, takliflaringiz yoki yangi sinfni ulash bo'yicha "
        f"to'g'ridan-to'g'ri administratorga murojaat qiling: {TG_EMOJIS['HANDSHAKE']}\n\n"
        f"<b>Telegram:</b> @{ADMIN_USERNAME}\n"
        f"{TG_EMOJIS['PHONE']} <b>Telefon:</b> {ADMIN_PHONE}\n"
        f"{TG_EMOJIS['HOME']} <b>Rasmiy sayt:</b> {WEB_APP_URL}\n"
        f"{TG_EMOJIS['SHIELD']} <b>Ommaviy oferta:</b> {OFERTA_URL}\n\n"
        f"<i>Ish vaqti: 08:00 dan 21:00 gacha har kuni.</i> {TG_EMOJIS['WAVE']}"
    )



async def process_update(update_data: dict):
    app = Application.builder().token(config.BOT_TOKEN).build()
    await app.initialize()

    update = Update.de_json(update_data, app.bot)

    if update.message:
        msg = update.message
        text = (msg.text or "").strip()
        user = update.effective_user
        user_id = user.id if user else 0
        name = user.first_name if user else "Hurmatli Ustoz"
        uname_str = f"@{user.username}" if (user and user.username) else "Mavjud emas"

        if not is_authorized_user(user_id):
            full_user_name = f"{user.first_name} {user.last_name}".strip() if (user and user.last_name) else (user.first_name if user else "Hurmatli Ustoz")
            blocked_text = (
                f"{TG_EMOJIS['FORBIDDEN']} <b>KIRISH CHEKLANGAN!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"Assalomu alaykum, {html.escape(full_user_name)}! {TG_EMOJIS['WAVE']}\n\n"
                f"Ushbu bot faqat <b>AvtoEmaktab</b> xizmatiga rasman ulangan sinf rahbarlari uchun mo'ljallangan.\n\n"
                f"Agar Siz tizimga ulanmoqchi bo'lsangiz yoki kirish huquqini tiklamoqchi bo'lsangiz, quyidagi tugma orqali administratorga so'rov yuboring: {TG_EMOJIS['KEY']}\n\n"
                f"<b>Telegram ID:</b> <code>{user_id}</code>\n"
                f"<b>Username:</b> {uname_str}"
            )
            keyboard = [
                [InlineKeyboardButton("Kirish huquqini tiklash / so'rash", callback_data=f"auth_req:{user_id}", icon_custom_emoji_id=TG_ICONS["KEY"])],
                [InlineKeyboardButton("@Torabek_Abduvoitov bilan bog'lanish", url=f"https://t.me/{ADMIN_USERNAME}", icon_custom_emoji_id=TG_ICONS["CONTACT"])]
            ]
            await msg.reply_text(
                text=blocked_text,
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode=ParseMode.HTML
            )
            await app.shutdown()
            return

        if user_id == ROOT_ID and text.lower() in ["/cancel", "bekor qilish"]:
            clear_wizard_state(user_id)
            await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} Bekor qilindi.", reply_markup=ReplyKeyboardRemove())
            await msg.reply_text("Asosiy menyu:", reply_markup=get_main_keyboard(user_id))
            await app.shutdown()
            return

        teachers = load_teachers()
        uid_str = str(user_id)
        if user_id == ROOT_ID or uid_str in teachers:
            wiz = load_wizard_state(user_id)
            if wiz and wiz.get("step"):
                step = wiz.get("step")
                if step == "WAIT_USER":
                    target_id = None
                    target_name = ""
                    if msg.users_shared and msg.users_shared.users:
                        u = msg.users_shared.users[0]
                        target_id = u.user_id
                        target_name = (u.first_name or "") + (" " + u.last_name if u.last_name else "")
                    elif msg.contact and msg.contact.user_id:
                        target_id = msg.contact.user_id
                        target_name = (msg.contact.first_name or "") + (" " + msg.contact.last_name if msg.contact.last_name else "")
                    elif getattr(msg, "forward_from", None):
                        target_id = msg.forward_from.id
                        target_name = (msg.forward_from.first_name or "") + (" " + msg.forward_from.last_name if msg.forward_from.last_name else "")
                    elif getattr(msg, "forward_origin", None) and getattr(msg.forward_origin, "sender_user", None):
                        fu = msg.forward_origin.sender_user
                        target_id = fu.id
                        target_name = (fu.first_name or "") + (" " + fu.last_name if fu.last_name else "")
                    elif text.isdigit() and len(text) >= 5:
                        target_id = int(text)
                        target_name = ""

                    if target_id:
                        wiz["step"] = "WAIT_NAME"
                        wiz["target_id"] = target_id
                        wiz["suggested_name"] = target_name.strip()
                        save_wizard_state(user_id, wiz)

                        prompt = (
                            f"{TG_EMOJIS['THUMB']} <b>Ustoz tanlandi!</b>\n"
                            f"Telegram ID: <code>{target_id}</code>\n"
                        )
                        if target_name.strip():
                            prompt += f"{TG_EMOJIS['NERD']} Telegramdagi nomi: <b>{target_name.strip()}</b>\n\n"
                            prompt += f"2. Endi ustozning <b>Ismini</b> kiriting:\n<i>(Masalan: <code>{target_name.strip()}</code> yoki o'zingiz xohlagan ism)</i>"
                        else:
                            prompt += "\n2. Endi ustozning <b>Ismini</b> kiriting:\n<i>(Masalan: Zuhra yoki Muhayyo opa)</i>"

                        await msg.reply_text(prompt, reply_markup=ReplyKeyboardRemove(), parse_mode=ParseMode.HTML)
                        await app.shutdown()
                        return
                    else:
                        await msg.reply_text(
                            f"{TG_EMOJIS['FORBIDDEN']} Ustoz aniqlanmadi. Iltimos, pastdagi tugmani bosib kontakt tanlang yoki ustozning Telegram ID raqamini yozing:",
                            parse_mode=ParseMode.HTML
                        )
                        await app.shutdown()
                        return

                elif step == "WAIT_NAME" and text:
                    wiz["name"] = text.strip()
                    wiz["step"] = "WAIT_CLASS"
                    save_wizard_state(user_id, wiz)
                    await msg.reply_text(
                        f"{TG_EMOJIS['NERD']} Ustoz: <b>{html.escape(wiz['name'])}</b>\n\n"
                        f"2. Endi ustoz qaysi <b>Sinf rahbari</b> ekanligini kiriting (2/4):\n"
                        f"<i>(Masalan: <code>9-B</code> yoki <code>4-A</code>)</i>",
                        parse_mode=ParseMode.HTML
                    )
                    await app.shutdown()
                    return

                elif step == "WAIT_CLASS" and text:
                    wiz["class"] = text.strip().upper()
                    wiz["step"] = "WAIT_COUNT"
                    save_wizard_state(user_id, wiz)
                    await msg.reply_text(
                        f"{TG_EMOJIS['HOME']} Sinf: <b>{html.escape(wiz['class'])}</b>\n\n"
                        f"3. Ushbu sinfdagi <b>O'quvchilar sonini</b> kiriting (3/4):\n"
                        f"<i>(Masalan: <code>34</code> yoki <code>30</code>)</i>",
                        parse_mode=ParseMode.HTML
                    )
                    await app.shutdown()
                    return

                elif step == "WAIT_COUNT" and text:
                    if not text.isdigit() or int(text) <= 0:
                        await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} O'quvchilar sonini faqat musbat son shaklida kiriting (masalan: 34):")
                        await app.shutdown()
                        return
                    wiz["students_count"] = int(text)
                    wiz["step"] = "WAIT_DAYS"
                    save_wizard_state(user_id, wiz)

                    sub_kb = InlineKeyboardMarkup([
                        [
                            InlineKeyboardButton("1 oy (30 kun)", callback_data="wiz_d:30", icon_custom_emoji_id=TG_ICONS["TIMESAVER"]),
                            InlineKeyboardButton("2 oy (60 kun)", callback_data="wiz_d:60", icon_custom_emoji_id=TG_ICONS["TIMESAVER"])
                        ],
                        [
                            InlineKeyboardButton("3 oy (90 kun)", callback_data="wiz_d:90", icon_custom_emoji_id=TG_ICONS["TIMESAVER"]),
                            InlineKeyboardButton("1 yil (365 kun)", callback_data="wiz_d:365", icon_custom_emoji_id=TG_ICONS["STAR"], style="primary")
                        ],
                        [InlineKeyboardButton("Bekor qilish", callback_data="wiz_cancel", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")]
                    ])
                    await msg.reply_text(
                        f"{TG_EMOJIS['GRAD']} O'quvchilar soni: <b>{wiz['students_count']} ta</b>\n\n"
                        f"4. <b>Obuna muddatini tanlang (4/4):</b> {TG_EMOJIS['TIMER']}\n"
                        f"<i>(Quyidagi tugmalardan birini bosing yoki o'zingiz istagan kun sonini yozib yuboring, masalan: <code>45</code>)</i>",
                        reply_markup=sub_kb,
                        parse_mode=ParseMode.HTML
                    )
                    await app.shutdown()
                    return

                elif step == "WAIT_DAYS" and text.isdigit() and int(text) > 0:
                    days = int(text)
                    today = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
                    exp_date = (today + timedelta(days=days)).strftime("%Y-%m-%d")
                    wiz["days"] = days
                    wiz["expires_at"] = exp_date
                    wiz["step"] = "CONFIRM"
                    save_wizard_state(user_id, wiz)

                    confirm_kb = InlineKeyboardMarkup([
                        [
                            InlineKeyboardButton("Tasdiqlash va Saqlash", callback_data="wiz_confirm", icon_custom_emoji_id=TG_ICONS["CHECK"], style="success"),
                            InlineKeyboardButton("Bekor qilish", callback_data="wiz_cancel", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")
                        ]
                    ])
                    card = (
                        f"{TG_EMOJIS['CARD']} <b>YANGI USTOZ KARTASI:</b> {TG_EMOJIS['NERD']}\n"
                        f"━━━━━━━━━━━━━━━━━━━━━\n"
                        f"{TG_EMOJIS['NERD']} <b>Ustoz:</b> {html.escape(wiz.get('name', ''))}\n"
                        f"<b>Telegram ID:</b> <code>{wiz.get('target_id')}</code>\n"
                        f"{TG_EMOJIS['HOME']} <b>Sinf:</b> <b>{html.escape(wiz.get('class', ''))}</b> ({wiz.get('students_count')} o'quvchi)\n"
                        f"{TG_EMOJIS['TIMER']} <b>Obuna:</b> <b>{exp_date}</b> ({days} kun)\n"
                        f"<b>Holati:</b> Faol {TG_EMOJIS['STRONG']}\n\n"
                        f"Barcha ma'lumotlar to'g'rimi? {TG_EMOJIS['QUESTION']}"
                    )
                    await msg.reply_text(card, reply_markup=confirm_kb, parse_mode=ParseMode.HTML)
                    await app.shutdown()
                    return

                elif step == "STU_WAIT_LOGIN" and text:
                    login = text.strip().replace(" ", "")
                    if not login:
                        await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} Login bo'sh bo'lishi mumkin emas. Qaytadan kiriting:")
                        await app.shutdown()
                        return
                    wiz["login"] = login
                    wiz["step"] = "STU_WAIT_PASSWORD"
                    save_wizard_state(user_id, wiz)
                    cancel_kb = InlineKeyboardMarkup([[InlineKeyboardButton("Bekor qilish", callback_data="wiz_cancel", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")]])
                    await msg.reply_text(
                        f"{TG_EMOJIS['GRAD']} <b>O'quvchi logini:</b> <code>{login}</code>\n\n"
                        f"2. Endi <b>eMaktab parolini</b> kiriting: {TG_EMOJIS['UNLOCK']}\n"
                        f"<i>(Masalan: <code>12345678</code>)</i>",
                        reply_markup=cancel_kb,
                        parse_mode=ParseMode.HTML
                    )
                    await app.shutdown()
                    return

                elif step == "STU_WAIT_PASSWORD" and text:
                    password = text.strip()
                    if not password:
                        await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} Parol bo'sh bo'lishi mumkin emas. Qaytadan kiriting:")
                        await app.shutdown()
                        return
                    wiz["password"] = password
                    wiz["step"] = "STU_WAIT_TEACHER"
                    save_wizard_state(user_id, wiz)

                    teachers = load_teachers()
                    buttons = []
                    for tid, t in teachers.items():
                        name = t.get("name", "Ustoz")
                        s_class = t.get("class", "Sinf")
                        buttons.append([InlineKeyboardButton(f"{name} ({s_class})", callback_data=f"stu_t:{tid}", icon_custom_emoji_id=TG_ICONS["TEACHERS"])])
                    buttons.append([InlineKeyboardButton("Bekor qilish", callback_data="wiz_cancel", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")])
                    t_kb = InlineKeyboardMarkup(buttons)

                    await msg.reply_text(
                        f"{TG_EMOJIS['UNLOCK']} <b>Parol qabul qilindi!</b>\n\n"
                        f"3. <b>Ushbu o'quvchi qaysi ustozga tegishli?</b> {TG_EMOJIS['NERD']}\n"
                        f"<i>Quyidagi ro'yxatdan kerakli ustozni tugma orqali tanlang:</i>",
                        reply_markup=t_kb,
                        parse_mode=ParseMode.HTML
                    )
                    await app.shutdown()
                    return

                elif step == "STU_EDIT_PWD" and text:
                    target_login = wiz.get("login", "")
                    new_pwd = text.strip()
                    if not new_pwd:
                        await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} Parol bo'sh bo'lishi mumkin emas!")
                        await app.shutdown()
                        return
                    students = load_students()
                    found_stu = None
                    for s in students:
                        if s.get("login") == target_login:
                            s["password"] = new_pwd
                            found_stu = s
                            break
                    if found_stu:
                        save_students_locally(students)
                        sync_file_to_github("students.json", students, f"feat(student): update password for {target_login}")
                    clear_wizard_state(user_id)
                    try:
                        await msg.delete()
                    except Exception:
                        pass
                    orig_mid = wiz.get("msg_id")
                    s_sinf = found_stu.get("sinf", "") if found_stu else ""
                    res_text = (
                        f"{TG_EMOJIS['CHECK']} <b>Parol muvaffaqiyatli yangilandi!</b> {TG_EMOJIS['THUMB']}\n"
                        f"━━━━━━━━━━━━━━━━━━━━━\n"
                        f"{TG_EMOJIS['NERD']} <b>Login:</b> <code>{html.escape(target_login)}</code>\n"
                        f"{TG_EMOJIS['UNLOCK']} <b>Yangi Parol:</b> <tg-spoiler>{html.escape(new_pwd)}</tg-spoiler>\n"
                        f"{TG_EMOJIS['HOME']} <b>Sinf:</b> <b>{html.escape(s_sinf)}</b>\n\n"
                        f"<i>O'zgarishlar darhol saqlandi va GitHub bilan sinxronlandi!</i>"
                    )
                    res_kb = InlineKeyboardMarkup([
                        [InlineKeyboardButton("O'quvchi kartasiga qaytish", callback_data=f"stu_v:{target_login}", icon_custom_emoji_id=TG_ICONS["BACK"])],
                        [InlineKeyboardButton("Sinf o'quvchilari", callback_data=f"stu_cls:{s_sinf}:0", icon_custom_emoji_id=TG_ICONS["STUDENTS"])],
                        [InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])]
                    ])
                    if orig_mid:
                        try:
                            await app.bot.edit_message_text(
                                chat_id=user_id,
                                message_id=orig_mid,
                                text=res_text,
                                reply_markup=res_kb,
                                parse_mode=ParseMode.HTML
                            )
                            await app.shutdown()
                            return
                        except Exception:
                            pass
                    await msg.reply_text(res_text, reply_markup=res_kb, parse_mode=ParseMode.HTML)
                    await app.shutdown()
                    return

                elif step == "STU_EDIT_LOGIN" and text:
                    old_login = wiz.get("login", "")
                    new_login = text.strip().replace(" ", "")
                    if not new_login:
                        await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} Login bo'sh bo'lishi mumkin emas!")
                        await app.shutdown()
                        return
                    students = load_students()
                    if any(s.get("login") == new_login and s.get("login") != old_login for s in students):
                        await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} Ushbu login boshqa o'quvchida mavjud! Boshqa login kiriting:")
                        await app.shutdown()
                        return
                    found_stu = None
                    for s in students:
                        if s.get("login") == old_login:
                            s["login"] = new_login
                            found_stu = s
                            break
                    if found_stu:
                        save_students_locally(students)
                        sync_file_to_github("students.json", students, f"feat(student): rename {old_login} to {new_login}")
                        old_sess = os.path.join(os.path.dirname(__file__), "..", "sessions", f"{old_login}.json")
                        new_sess = os.path.join(os.path.dirname(__file__), "..", "sessions", f"{new_login}.json")
                        if os.path.exists(old_sess):
                            try:
                                os.rename(old_sess, new_sess)
                            except Exception:
                                pass
                    clear_wizard_state(user_id)
                    try:
                        await msg.delete()
                    except Exception:
                        pass
                    orig_mid = wiz.get("msg_id")
                    s_sinf = found_stu.get("sinf", "") if found_stu else ""
                    res_text = (
                        f"{TG_EMOJIS['CHECK']} <b>Login muvaffaqiyatli yangilandi!</b> {TG_EMOJIS['THUMB']}\n"
                        f"━━━━━━━━━━━━━━━━━━━━━\n"
                        f"{TG_EMOJIS['NERD']} <b>Eski Login:</b> <code>{html.escape(old_login)}</code>\n"
                        f"{TG_EMOJIS['UNLOCK']} <b>Yangi Login:</b> <code>{html.escape(new_login)}</code>\n"
                        f"{TG_EMOJIS['HOME']} <b>Sinf:</b> <b>{html.escape(s_sinf)}</b>\n\n"
                        f"<i>O'zgarishlar darhol saqlandi va GitHub bilan sinxronlandi!</i>"
                    )
                    res_kb = InlineKeyboardMarkup([
                        [InlineKeyboardButton("O'quvchi kartasiga qaytish", callback_data=f"stu_v:{new_login}", icon_custom_emoji_id=TG_ICONS["BACK"])],
                        [InlineKeyboardButton("Sinf o'quvchilari", callback_data=f"stu_cls:{s_sinf}:0", icon_custom_emoji_id=TG_ICONS["STUDENTS"])],
                        [InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])]
                    ])
                    if orig_mid:
                        try:
                            await app.bot.edit_message_text(
                                chat_id=user_id,
                                message_id=orig_mid,
                                text=res_text,
                                reply_markup=res_kb,
                                parse_mode=ParseMode.HTML
                            )
                            await app.shutdown()
                            return
                        except Exception:
                            pass
                    await msg.reply_text(res_text, reply_markup=res_kb, parse_mode=ParseMode.HTML)
                    await app.shutdown()
                    return

                elif step == "MSG_WAIT_TARGET":
                    target_id = None
                    target_name = ""
                    if msg.users_shared and msg.users_shared.users:
                        u = msg.users_shared.users[0]
                        target_id = u.user_id
                        target_name = (u.first_name or "") + (" " + u.last_name if u.last_name else "")
                    elif msg.contact and msg.contact.user_id:
                        target_id = msg.contact.user_id
                        target_name = (msg.contact.first_name or "") + (" " + msg.contact.last_name if msg.contact.last_name else "")
                    elif getattr(msg, "forward_from", None):
                        target_id = msg.forward_from.id
                        target_name = (msg.forward_from.first_name or "") + (" " + msg.forward_from.last_name if msg.forward_from.last_name else "")
                    elif getattr(msg, "forward_origin", None) and getattr(msg.forward_origin, "sender_user", None):
                        fu = msg.forward_origin.sender_user
                        target_id = fu.id
                        target_name = (fu.first_name or "") + (" " + fu.last_name if fu.last_name else "")
                    elif text.isdigit() and len(text) >= 5:
                        target_id = int(text)

                    if target_id:
                        teachers = load_teachers()
                        t = teachers.get(str(target_id), {})
                        t_name = t.get("name", target_name.strip() or "Ustoz")
                        t_cls = t.get("class", "")
                        save_wizard_state(user_id, {
                            "step": "MSG_WAIT_TEXT_SINGLE",
                            "target_uid": str(target_id),
                            "target_name": t_name,
                            "target_class": t_cls
                        })
                        cancel_kb = ReplyKeyboardMarkup(
                            [[KeyboardButton(text="Bekor qilish", icon_custom_emoji_id=TG_ICONS["CANCEL"])]],
                            resize_keyboard=True,
                            one_time_keyboard=True
                        )
                        tpl_opt_kb = InlineKeyboardMarkup([
                            [InlineKeyboardButton("Tayyor shablon tanlash", callback_data=f"tpl_menu:single:{target_id}", icon_custom_emoji_id=TG_ICONS["MSG_MENU"], style="primary")]
                        ])
                        await msg.reply_text(
                            f"{TG_EMOJIS['TARGET']} <b>Tanlangan ustoz:</b> {t_name}" + (f" ({t_cls})" if t_cls else "") + f"\n"
                            f"<b>Telegram ID:</b> <code>{target_id}</code>\n"
                            "━━━━━━━━━━━━━━━━━━━━━\n"
                            f"Ushbu ustozga xabar yuborish uchun tayyor shablonlardan birini tanlang yoki to'g'ridan-to'g'ri <b>xabaringizni yozib yuboring</b>: {TG_EMOJIS['WRITE']}\n\n"
                            "<i>(Bekor qilish uchun «Bekor qilish» yoki /cancel deb yozing)</i>",
                            reply_markup=cancel_kb,
                            parse_mode=ParseMode.HTML
                        )
                        await app.bot.send_message(
                            chat_id=user_id,
                            text=f"Yoki tayyor shablonlardan birini tanlang: {TG_EMOJIS['THUMB']}",
                            reply_markup=tpl_opt_kb,
                            parse_mode=ParseMode.HTML
                        )
                        await app.shutdown()
                        return
                    else:
                        await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} Ustoz aniqlanmadi. Iltimos, kontakt tanlang yoki ustoz ID sini yozing:")
                        await app.shutdown()
                        return

                elif step == "MSG_WAIT_TEXT_SINGLE":
                    target_uid = int(wiz["target_uid"])
                    target_name = wiz.get("target_name", "Ustoz")
                    target_cls = wiz.get("target_class", "")
                    delivered = False
                    err_msg = ""
                    try:
                        if msg.text:
                            body = (
                                f"{TG_EMOJIS['WAVE']} <b>AvtoEmaktab Administratsiyasi:</b>\n"
                                f"━━━━━━━━━━━━━━━━━━━━━\n"
                                f"Hurmatli <b>{target_name}</b> ustoz!\n\n"
                                f"{html.escape(msg.text)}"
                            )
                            await app.bot.send_message(chat_id=target_uid, text=body, parse_mode=ParseMode.HTML)
                            delivered = True
                        else:
                            caption = msg.caption or ""
                            formatted_cap = (
                                f"{TG_EMOJIS['WAVE']} <b>AvtoEmaktab Administratsiyasi:</b>\n"
                                f"━━━━━━━━━━━━━━━━━━━━━\n"
                                f"Hurmatli <b>{target_name}</b> ustoz!\n\n"
                                f"{html.escape(caption)}"
                            ) if caption else (
                                f"{TG_EMOJIS['WAVE']} <b>AvtoEmaktab Administratsiyasi:</b>\n"
                                f"━━━━━━━━━━━━━━━━━━━━━\n"
                                f"Hurmatli <b>{target_name}</b> ustoz!"
                            )
                            await app.bot.copy_message(
                                chat_id=target_uid,
                                from_chat_id=user_id,
                                message_id=msg.message_id,
                                caption=formatted_cap,
                                parse_mode=ParseMode.HTML
                            )
                            delivered = True
                    except Exception as e:
                        err_msg = str(e)
                        logger.error(f"Error sending single message to {target_uid}: {e}")

                    clear_wizard_state(user_id)
                    if delivered:
                        await msg.reply_text(
                            f"{TG_EMOJIS['THUMB']} <b>Xabar muvaffaqiyatli yetkazildi!</b> {TG_EMOJIS['CLAP']}\n"
                            f"━━━━━━━━━━━━━━━━━━━━━\n"
                            f"{TG_EMOJIS['NERD']} <b>Qabul qiluvchi:</b> {target_name}" + (f" ({target_cls})" if target_cls else "") + f"\n"
                            f"<b>Telegram ID:</b> <code>{target_uid}</code>",
                            reply_markup=ReplyKeyboardRemove(),
                            parse_mode=ParseMode.HTML
                        )
                    else:
                        await msg.reply_text(
                            f"{TG_EMOJIS['FORBIDDEN']} <b>Xabar yetkazilmadi!</b>\n"
                            f"━━━━━━━━━━━━━━━━━━━━━\n"
                            f"Sabab: {html.escape(err_msg)}\n"
                            f"<i>(Foydalanuvchi botni bloklagan yoki ID noto'g'ri bo'lishi mumkin)</i>",
                            reply_markup=ReplyKeyboardRemove(),
                            parse_mode=ParseMode.HTML
                        )
                    await msg.reply_text("Asosiy menyu:", reply_markup=get_main_keyboard(user_id))
                    await app.shutdown()
                    return

                elif step == "MSG_WAIT_TEXT_ALL":
                    teachers = load_teachers()
                    total_count = len(teachers)
                    success_count = 0
                    fail_count = 0
                    failed_names = []

                    status_msg = await msg.reply_text(
                        f"{TG_EMOJIS['TIMER']} <b>Xabar barcha ustozlarga yuborilmoqda...</b> (0/{total_count})",
                        parse_mode=ParseMode.HTML
                    )

                    for uid_str, t_info in teachers.items():
                        try:
                            t_uid = int(uid_str)
                            t_name = t_info.get("name", "Ustoz")
                            if msg.text:
                                body = (
                                    f"{TG_EMOJIS['PARTY']} <b>RASMIY E'LON / XABARNOMA</b> {TG_EMOJIS['WAVE']}\n"
                                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                                    f"Hurmatli <b>{t_name}</b> ustoz!\n\n"
                                    f"{html.escape(msg.text)}"
                                )
                                await app.bot.send_message(chat_id=t_uid, text=body, parse_mode=ParseMode.HTML)
                            else:
                                caption = msg.caption or ""
                                formatted_cap = (
                                    f"{TG_EMOJIS['PARTY']} <b>RASMIY E'LON / XABARNOMA</b> {TG_EMOJIS['WAVE']}\n"
                                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                                    f"Hurmatli <b>{t_name}</b> ustoz!\n\n"
                                    f"{html.escape(caption)}"
                                ) if caption else (
                                    f"{TG_EMOJIS['PARTY']} <b>RASMIY E'LON / XABARNOMA</b> {TG_EMOJIS['WAVE']}\n"
                                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                                    f"Hurmatli <b>{t_name}</b> ustoz!"
                                )
                                await app.bot.copy_message(
                                    chat_id=t_uid,
                                    from_chat_id=user_id,
                                    message_id=msg.message_id,
                                    caption=formatted_cap,
                                    parse_mode=ParseMode.HTML
                                )
                            success_count += 1
                        except Exception as e:
                            fail_count += 1
                            failed_names.append(f"{t_info.get('name', uid_str)}")
                            logger.warning(f"Broadcast failed for {uid_str}: {e}")

                    clear_wizard_state(user_id)
                    res_text = (
                        f"{TG_EMOJIS['CHART']} <b>Broadcast xabarnoma yakunlandi!</b> {TG_EMOJIS['CLAP']}\n"
                        f"━━━━━━━━━━━━━━━━━━━━━\n"
                        f"{TG_EMOJIS['THUMB']} <b>Yetkazildi:</b> {success_count} ta ustozga\n"
                        f"{TG_EMOJIS['FORBIDDEN']} <b>Yetkazilmadi:</b> {fail_count} ta ustozga\n"
                        f"{TG_EMOJIS['NERD']} <b>Jami ustozlar:</b> {total_count} nafar\n"
                    )
                    if failed_names:
                        res_text += "\n<i>Yetkazilmaganlar: " + html.escape(", ".join(failed_names[:5])) + "</i>"

                    try:
                        await status_msg.delete()
                    except Exception:
                        pass

                    await msg.reply_text(res_text, reply_markup=ReplyKeyboardRemove(), parse_mode=ParseMode.HTML)
                    await msg.reply_text("Asosiy menyu:", reply_markup=get_main_keyboard(user_id))
                    await app.shutdown()
                    return

                elif step == "WAIT_VACATION_CUSTOM":
                    if text.lower() in ["bekor qilish", "/cancel", "cancel"]:
                        clear_wizard_state(user_id)
                        sch = load_schedule()
                        await msg.reply_text(
                            f"{TG_EMOJIS['FORBIDDEN']} Maxsus ta'til kiritish bekor qilindi.",
                            reply_markup=ReplyKeyboardRemove(),
                            parse_mode=ParseMode.HTML
                        )
                        await msg.reply_text(
                            text=get_vacation_text(sch),
                            reply_markup=get_vacation_keyboard(sch),
                            parse_mode=ParseMode.HTML
                        )
                        await app.shutdown()
                        return

                    parts = [p.strip() for p in text.split("|")]
                    if len(parts) < 4:
                        await msg.reply_text(
                            f"{TG_EMOJIS['FORBIDDEN']} <b>Noto'g'ri format kiritildi!</b>\n\n"
                            f"Iltimos, ma'lumotlarni <code>|</code> belgisi bilan ajratib kiriting:\n"
                            f"<code>Nomi | Boshlanish | Tugash | Qayta boshlanish</code>\n\n"
                            f"<b>Misol:</b> <code>2 - chorak ta'tili | 2026-12-28 | 2027-01-10 | 11-yanvar</code>",
                            parse_mode=ParseMode.HTML
                        )
                        await app.shutdown()
                        return

                    v_name = parts[0]
                    v_start = parts[1]
                    v_end = parts[2]
                    v_resume = parts[3]

                    try:
                        d1 = datetime.strptime(v_start, "%Y-%m-%d")
                        d2 = datetime.strptime(v_end, "%Y-%m-%d")
                        if d1 > d2:
                            await msg.reply_text(
                                f"{TG_EMOJIS['FORBIDDEN']} <b>Xato:</b> Boshlanish sanasi tugash sanasidan katta bo'lishi mumkin emas!",
                                parse_mode=ParseMode.HTML
                            )
                            await app.shutdown()
                            return
                    except ValueError:
                        await msg.reply_text(
                            f"{TG_EMOJIS['FORBIDDEN']} <b>Xato:</b> Sana formati <code>YYYY-MM-DD</code> ko'rinishida bo'lishi kerak!\n"
                            f"Masalan: <code>2026-12-28</code>",
                            parse_mode=ParseMode.HTML
                        )
                        await app.shutdown()
                        return

                    sch = load_schedule(force_remote=True)
                    sch["vacation_mode"] = {
                        "enabled": True,
                        "name": v_name,
                        "start_date": v_start,
                        "end_date": v_end,
                        "resume_date": v_resume,
                        "notifications": {
                            "start_sent_at": None,
                            "reminder_sent_at": None
                        }
                    }
                    save_schedule_locally(sch)
                    sync_file_to_github("schedule_config.json", sch, f"chore(vacation): set custom {v_name} ({v_start} to {v_end})")
                    clear_wizard_state(user_id)

                    success_msg = (
                        f"{TG_EMOJIS['CHECK']} <b>Yangi ta'til sanasi muvaffaqiyatli saqlandi!</b>\n"
                        f"━━━━━━━━━━━━━━━━━━━━━\n"
                        f"O'zgarishlar GitHub bilan sinxronlandi.\n\n"
                        + get_vacation_text(sch)
                    )
                    await msg.reply_text(
                        text=success_msg,
                        reply_markup=get_vacation_keyboard(sch),
                        parse_mode=ParseMode.HTML
                    )
                    await app.shutdown()
                    return

        if text.startswith("/start") or text.startswith("/sayt"):
            try:
                await app.bot.set_chat_menu_button(
                    chat_id=user_id,
                    menu_button=MenuButtonWebApp(text="AvtoEmaktab", web_app=WebAppInfo(url=WEB_APP_URL))
                )
            except Exception:
                pass
            await msg.reply_text(
                text=get_welcome_text(name, user_id),
                reply_markup=get_main_keyboard(user_id),
                parse_mode=ParseMode.HTML
            )
            try:
                await msg.reply_text(
                    text=f"{TG_EMOJIS['STRONG']} <b>Tezkor menyu tugmalari faollashtirildi:</b>",
                    reply_markup=get_main_reply_keyboard(),
                    parse_mode=ParseMode.HTML
                )
            except Exception:
                pass

        elif text.lower() in ["haftalik rejalar", "rejalar", "reja", "jadval"] or text.startswith("/reja") or text.startswith("/jadval") or text.startswith("/schedule"):
            await msg.reply_text(
                text=get_schedule_text(),
                reply_markup=get_back_keyboard(),
                parse_mode=ParseMode.HTML
            )

        elif text.lower() in ["mening hisobim", "hisobim"] or text.startswith("/kabinet"):
            if user_id == ROOT_ID:
                students = load_students()
                by_sinf = {}
                for s in students:
                    sf = s.get("sinf", "Boshqa")
                    by_sinf[sf] = by_sinf.get(sf, 0) + 1
                cls_btns = []
                for sf, cnt in sorted(by_sinf.items()):
                    cls_btns.append([InlineKeyboardButton(f"{sf} sinfi ({cnt} ta o'quvchi)", callback_data=f"stu_cls:{sf}:0", icon_custom_emoji_id=TG_ICONS["STUDENTS"])])
                admin_kb = InlineKeyboardMarkup(
                    cls_btns + [
                        [
                            InlineKeyboardButton("Ustozlar Ro'yxati", callback_data="btn_admin_teachers", icon_custom_emoji_id=TG_ICONS["TEACHERS"]),
                            InlineKeyboardButton("O'quvchilar Ro'yxati", callback_data="btn_admin_students", icon_custom_emoji_id=TG_ICONS["STUDENTS"])
                        ],
                        [
                            InlineKeyboardButton("Haftalik Rejalar", callback_data="btn_schedule", icon_custom_emoji_id=TG_ICONS["SYNC"]),
                            InlineKeyboardButton("Ta'tillar Rejimi", callback_data="btn_vacation_menu", icon_custom_emoji_id=TG_ICONS["PIN"])
                        ],
                        [
                            InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])
                        ]
                    ]
                )
                await msg.reply_text(
                    text=get_cabinet_text(user_id, name),
                    reply_markup=admin_kb,
                    parse_mode=ParseMode.HTML
                )
            else:
                await msg.reply_text(
                    text=get_cabinet_text(user_id, name),
                    reply_markup=get_back_keyboard(),
                    parse_mode=ParseMode.HTML
                )

        elif text.lower() in ["sinflar", "sinflar ro'yxati", "sinf", "faol sinflar"] or text.startswith("/sinflar") or text.startswith("/classes"):
            students = load_students()
            teachers = load_teachers()
            by_sinf = {}
            for s in students:
                sf = s.get("sinf", "Boshqa")
                by_sinf[sf] = by_sinf.get(sf, 0) + 1
            lines = [
                f"{TG_EMOJIS['GRAD']} <b>TIZIMDAGI FAOL SINFLAR:</b>",
                "━━━━━━━━━━━━━━━━━━━━━",
                f"{TG_EMOJIS['CHART']} <b>Jami sinflar:</b> <b>{len(by_sinf)} ta sinf</b> ({len(students)} ta o'quvchi)\n",
                "<i>O'quvchilarni ko'rish va boshqarish uchun sinfni tanlang:</i>"
            ]
            cls_btns = []
            for sf, cnt in sorted(by_sinf.items()):
                t_obj = next((t for t in teachers.values() if t.get("class", "").upper() == sf.upper()), None)
                t_name = t_obj.get("name", "Ustoz") if t_obj else "—"
                cls_btns.append([InlineKeyboardButton(f"{sf} sinfi ({cnt} ta o'quvchi • {t_name})", callback_data=f"stu_cls:{sf}:0", icon_custom_emoji_id=TG_ICONS["STUDENTS"])])
            cls_btns.append([InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])])
            await msg.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(cls_btns), parse_mode=ParseMode.HTML)
            await app.shutdown()
            return

        elif text.lower() in ["tizim holati", "holat"] or text.startswith("/status"):
            await msg.reply_text(
                text=get_status_text(),
                reply_markup=get_back_keyboard(),
                parse_mode=ParseMode.HTML
            )

        elif text.lower() in ["asosiy menyu", "menyu"] or text.startswith("/menu"):
            await msg.reply_text(
                text=get_welcome_text(name, user_id),
                reply_markup=get_main_keyboard(user_id),
                parse_mode=ParseMode.HTML
            )

        elif text.lower() in ["tariflar", "narxlar"] or text.startswith("/tariflar"):
            await msg.reply_text(
                text=get_tariffs_text(),
                reply_markup=get_back_keyboard(),
                parse_mode=ParseMode.HTML
            )

        elif text.lower() in ["anti-ban", "xavfsizlik"] or text.startswith("/xavfsizlik"):
            await msg.reply_text(
                text=get_security_text(),
                reply_markup=get_back_keyboard(),
                parse_mode=ParseMode.HTML
            )

        elif text.startswith("/admin"):
            keyboard = [
                [InlineKeyboardButton("Adminga Yozish", url=f"https://t.me/{ADMIN_USERNAME}", icon_custom_emoji_id=TG_ICONS["CONTACT"])],
                [InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])]
            ]
            await msg.reply_text(
                text=get_admin_info_text(),
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode=ParseMode.HTML
            )

        elif text.lower() in ["ommaviy oferta", "oferta", "shartlar", "qoidalar"] or text.startswith("/oferta") or text.startswith("/terms"):
            await msg.reply_text(
                text=get_oferta_text(),
                reply_markup=get_oferta_keyboard(user_id),
                parse_mode=ParseMode.HTML
            )

        elif text.lower() in ["/tatil", "/vacation", "ta'tillar", "ta'til", "tatil", "ta'tillar rejimi", "tatillar"]:
            if user_id != ROOT_ID:
                inc = record_security_incident(user_id, name, uname_str, text, "UNAUTHORIZED_ADMIN_COMMAND")
                await msg.reply_text(
                    f"{TG_EMOJIS['FORBIDDEN']} <b>RUXSAT ETILMAGAN AMAL!</b>\n"
                    f"Sizda administratorlik huquqi yo'q.",
                    parse_mode=ParseMode.HTML
                )
                await app.shutdown()
                return
            sch = load_schedule()
            await msg.reply_text(
                text=get_vacation_text(sch),
                reply_markup=get_vacation_keyboard(sch),
                parse_mode=ParseMode.HTML
            )
            await app.shutdown()
            return

        elif any(text.startswith(cmd) for cmd in ["/qosh", "/uzaytir", "/ochir", "/ustozlar", "/xavfsizlik_jurnali", "/audit", "/boshlash", "/run", "/xabar", "/broadcast", "/yangi_oquvchi", "/oquvchi_qosh", "/oquvchilar", "/bans", "/ip", "/unban", "/bloklar"]):
            if user_id != ROOT_ID:
                inc = record_security_incident(user_id, name, uname_str, text, "UNAUTHORIZED_ADMIN_COMMAND")
                await msg.reply_text(
                    f"{TG_EMOJIS['FORBIDDEN']} <b>RUXSAT ETILMAGAN AMAL!</b>\n"
                    f"Sizda administratorlik huquqi yo'q.\n\n"
                    f"<b>Qayd ID:</b> <code>#{inc['id']}</code>\n"
                    f"{TG_EMOJIS['TIMER']} <b>Qayd vaqti:</b> {inc['timestamp']}\n"
                    f"Xatti-harakatingiz va profilingiz xavfsizlik jurnaliga qonuniy dalil sifatida muhrlandi.",
                    parse_mode=ParseMode.HTML
                )
                alert_text = (
                    f"{TG_EMOJIS['FORBIDDEN']} <b>XAVFSIZLIK OGOHLANTIRISHI (#{inc['id']})!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Begona foydalanuvchi admin buyrug'ini ishlatishga urindi:\n\n"
                    f"<b>Ism:</b> {name}\n"
                    f"<b>Telegram ID:</b> <code>{user_id}</code>\n"
                    f"<b>Username:</b> {uname_str}\n"
                    f"<b>Yozgan buyrug'i:</b> <code>{text}</code>\n"
                    f"{TG_EMOJIS['TIMER']} <b>Vaqt:</b> {inc['timestamp']}\n\n"
                    f"{TG_EMOJIS['STRONG']} <i>Tizim tomonidan avtomatik ravishda to'xtatildi.</i>"
                )
                try:
                    await app.bot.send_message(chat_id=ROOT_ID, text=alert_text, parse_mode=ParseMode.HTML)
                except Exception as ex:
                    logger.error(f"Failed to alert root: {ex}")
                await app.shutdown()
                return

            if text.startswith("/qosh"):
                parts = text.split()
                if len(parts) >= 6:
                    target_id = parts[1]
                    t_name = parts[2]
                    t_class = parts[3]
                    try:
                        t_count = int(parts[4])
                        days = int(parts[5])
                    except ValueError:
                        await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} Xato: O'quvchilar soni va kunlar butun son bo'lishi kerak.")
                        await app.shutdown()
                        return

                    today = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
                    exp_date = (today + timedelta(days=days)).strftime("%Y-%m-%d")

                    teachers = load_teachers()
                    teachers[target_id] = {
                        "name": t_name,
                        "class": t_class,
                        "students_count": t_count,
                        "expires_at": exp_date,
                        "status": "active"
                    }
                    save_teachers_locally(teachers)
                    sync_file_to_github("teachers.json", teachers, f"feat(billing): add teacher {t_name} ({t_class})")

                    res_text = (
                        f"{TG_EMOJIS['PARTY']} <b>Yangi ustoz hisobi qo'shildi!</b> {TG_EMOJIS['CLAP']}\n"
                        f"━━━━━━━━━━━━━━━━━━━━━\n"
                        f"Ism: <b>{t_name}</b>\n"
                        f"{TG_EMOJIS['HOME']} Sinf: <b>{t_class}</b> ({t_count} o'quvchi)\n"
                        f"Telegram ID: <code>{target_id}</code>\n"
                        f"{TG_EMOJIS['TIMER']} Muddat: <b>{exp_date}</b> ({days} kun)\n"
                        f"Holat: Faol {TG_EMOJIS['STRONG']}"
                    )
                    await msg.reply_text(res_text, parse_mode=ParseMode.HTML)

                    try:
                        await app.bot.send_message(
                            chat_id=int(target_id),
                            text=(
                                f"{TG_EMOJIS['PARTY']} <b>Assalomu alaykum, {t_name} ustoz!</b> {TG_EMOJIS['WAVE']}\n"
                                f"━━━━━━━━━━━━━━━━━━━━━\n"
                                f"Sizning <b>{t_class}</b> sinfingiz uchun AvtoEmaktab monitoring xizmati faollashtirildi! {TG_EMOJIS['STRONG']}\n\n"
                                f"{TG_EMOJIS['TIMER']} <b>Amal qilish muddati:</b> {exp_date} gacha ({days} kun)\n\n"
                                f"Hisobingizni tekshirish uchun: /kabinet {TG_EMOJIS['NERD']}"
                            ),
                            parse_mode=ParseMode.HTML
                        )
                    except Exception as ex:
                        logger.warning(f"Could not notify teacher {target_id}: {ex}")
                else:
                    kb = ReplyKeyboardMarkup(
                        [
                            [
                                KeyboardButton(
                                    text="Ustozni kontaktlardan tanlash",
                                    icon_custom_emoji_id=TG_ICONS["CABINET"],
                                    request_users=KeyboardButtonRequestUsers(
                                        request_id=1,
                                        max_quantity=1,
                                        request_name=True,
                                        request_username=True
                                    )
                                )
                            ],
                            [KeyboardButton(text="Bekor qilish", icon_custom_emoji_id=TG_ICONS["CANCEL"])]
                        ],
                        resize_keyboard=True,
                        one_time_keyboard=True
                    )
                    save_wizard_state(user_id, {"step": "WAIT_USER"})
                    await msg.reply_text(
                        f"{TG_EMOJIS['WRITE']} <b>Yangi ustoz qo'shish ustaxonasi:</b>\n"
                        "━━━━━━━━━━━━━━━━━━━━━\n"
                        "1. Pastdagi <b>«Ustozni kontaktlardan tanlash»</b> tugmasini bosing va o'z kontaktlaringiz orasidan ustozni tanlang.\n\n"
                        "<i>(Shuningdek, ustoz kontaktini yuborishingiz, xabarini forward qilishingiz yoki Telegram ID raqamini to'g'ridan-to'g'ri yozib yuborishingiz ham mumkin).</i>",
                        reply_markup=kb,
                        parse_mode=ParseMode.HTML
                    )

            elif text.startswith("/uzaytir"):
                parts = text.split()
                if len(parts) >= 3:
                    target_id = parts[1]
                    try:
                        days = int(parts[2])
                    except ValueError:
                        await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} Xato: Kun butun son bo'lishi kerak.")
                        await app.shutdown()
                        return

                    teachers = load_teachers()
                    if target_id in teachers:
                        t = teachers[target_id]
                        curr_exp = t.get("expires_at", "")
                        try:
                            base_date = max(
                                datetime.strptime(curr_exp, "%Y-%m-%d").date(),
                                datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
                            )
                        except Exception:
                            base_date = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()

                        new_exp = (base_date + timedelta(days=days)).strftime("%Y-%m-%d")
                        t["expires_at"] = new_exp
                        t["status"] = "active"

                        save_teachers_locally(teachers)
                        sync_file_to_github("teachers.json", teachers, f"feat(billing): extend teacher {target_id} by {days} days")

                        await msg.reply_text(
                            f"{TG_EMOJIS['THUMB']} <b>{t.get('name')} ustozning obunasi uzaytirildi!</b> {TG_EMOJIS['CLAP']}\n"
                            f"{TG_EMOJIS['TIMER']} Yangi tugash sanasi: <b>{new_exp}</b> (+{days} kun)",
                            parse_mode=ParseMode.HTML
                        )
                    else:
                        await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} Telegram ID: {target_id} topilmadi.")
                else:
                    await msg.reply_text("Format: <code>/uzaytir &lt;TG_ID&gt; &lt;Kun&gt;</code>", parse_mode=ParseMode.HTML)

            elif text.startswith("/bekor") or text.startswith("/cancel_sub"):
                parts = text.split()
                if len(parts) >= 2:
                    target_id = parts[1]
                    teachers = load_teachers()
                    if target_id in teachers:
                        t = teachers[target_id]
                        today_tashkent = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
                        yesterday = (today_tashkent - timedelta(days=1)).strftime("%Y-%m-%d")
                        t["status"] = "inactive"
                        t["expires_at"] = yesterday
                        save_teachers_locally(teachers)
                        sync_file_to_github("teachers.json", teachers, f"chore(billing): cancel subscription for teacher {target_id}")

                        await msg.reply_text(
                            f"{TG_EMOJIS['FORBIDDEN']} <b>{t.get('name')} ustozning obunasi bekor qilindi!</b>\n"
                            f"━━━━━━━━━━━━━━━━━━━━━\n"
                            f"<b>Telegram ID:</b> <code>{target_id}</code>\n"
                            f"{TG_EMOJIS['HOME']} <b>Sinf:</b> {t.get('class')}\n"
                            f"<b>Holati:</b> Bekor qilingan (Nofaol)\n\n"
                            f"Monitoring xizmati to'xtatildi.",
                            parse_mode=ParseMode.HTML
                        )
                        try:
                            cancel_msg = (
                                f"{TG_EMOJIS['FORBIDDEN']} <b>Hurmatli {t.get('name')} ustoz!</b>\n"
                                f"━━━━━━━━━━━━━━━━━━━━━\n"
                                f"Sizning <b>{t.get('class')}</b> sinfingiz uchun AvtoEmaktab monitoring xizmati obunasi administrator tomonidan <b>bekor qilindi (to'xtatildi)</b>.\n\n"
                                f"{TG_EMOJIS['TIMER']} Obunani qayta tiklash yoki savollar bo'yicha administrator bilan bog'laning:\n"
                                f"@{ADMIN_USERNAME} {TG_EMOJIS['PHONE']}"
                            )
                            await app.bot.send_message(
                                chat_id=int(target_id),
                                text=cancel_msg,
                                parse_mode=ParseMode.HTML
                            )
                        except Exception as ex:
                            logger.warning(f"Could not notify teacher {target_id}: {ex}")
                    else:
                        await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} Telegram ID: {target_id} topilmadi.")
                else:
                    await msg.reply_text("Format: <code>/bekor &lt;TG_ID&gt;</code>", parse_mode=ParseMode.HTML)

            elif text.startswith("/xavfsizlik_jurnali") or text.startswith("/audit"):
                incidents = []
                if os.path.exists(INCIDENTS_FILE):
                    try:
                        with open(INCIDENTS_FILE, "r", encoding="utf-8") as f:
                            incidents = json.load(f)
                    except Exception:
                        pass
                if not incidents:
                    await msg.reply_text(f"{TG_EMOJIS['STRONG']} Xavfsizlik jurnali toza. Hech qanday shubhali holat qayd etilmagan.")
                else:
                    lines = [f"{TG_EMOJIS['STRONG']} <b>Xavfsizlik Jurnali ({len(incidents)} ta hodisa):</b>\n━━━━━━━━━━━━━━━━━━━━━"]
                    for item in incidents[-10:]:
                        lines.append(
                            f"<b>#{item.get('id')}</b> | {TG_EMOJIS['TIMER']} {item.get('timestamp')}\n"
                            f"{item.get('name')} ({item.get('username')})\n"
                            f"ID: <code>{item.get('user_id')}</code>\n"
                            f"Buyruq: <code>{item.get('attempted_command')}</code>"
                        )
                    await msg.reply_text("\n\n".join(lines), parse_mode=ParseMode.HTML)

            elif text.startswith("/bans") or text.startswith("/ip") or text.startswith("/bloklar"):
                panel_text, panel_kb = get_ip_bans_panel_data()
                await msg.reply_text(panel_text, reply_markup=panel_kb, parse_mode=ParseMode.HTML)

            elif text.startswith("/unban"):
                parts = text.split()
                if len(parts) >= 2:
                    target = parts[1].strip()
                    unban_single_target(target)
                    await msg.reply_text(f"{TG_EMOJIS['CHECK']} <code>{target}</code> blokdan muvaffaqiyatli chiqarildi!", parse_mode=ParseMode.HTML)
                else:
                    await msg.reply_text("Format: <code>/unban &lt;IP_MANZIL&gt;</code>", parse_mode=ParseMode.HTML)

            elif text.startswith("/ustozlar"):
                teachers = load_teachers()
                if not teachers:
                    await msg.reply_text("Baza bo'sh.")
                else:
                    lines = [f"{TG_EMOJIS['NERD']} <b>Ulangan Ustozlar Ro'yxati:</b>\n━━━━━━━━━━━━━━━━━━━━━"]
                    for uid, t in teachers.items():
                        is_adm = (t.get("class") == "Super Admin" or str(uid) == str(ROOT_ID))
                        count_str = "Boshqaruvchi (Root)" if is_adm else f"{t.get('students_count', 0)} o'quvchi"
                        lines.append(
                            f"{TG_EMOJIS['NERD']} <a href=\"tg://user?id={uid}\"><b>{html.escape(t.get('name', 'Ustoz'))}</b></a> ({html.escape(t.get('class', ''))}) — {count_str}\n"
                            f"ID: <code>{uid}</code> (<a href=\"tg://user?id={uid}\">Profil</a>) | {TG_EMOJIS['TIMER']} {t.get('expires_at')}"
                        )
                    lines.append("\n<i>Yangi qo'shish: /qosh | Uzaytirish: /uzaytir</i>")
                    await msg.reply_text("\n\n".join(lines), parse_mode=ParseMode.HTML)

            elif text.startswith("/ochir"):
                parts = text.split()
                if len(parts) >= 2:
                    target_id = parts[1]
                    teachers = load_teachers()
                    if target_id in teachers:
                        removed = teachers.pop(target_id)
                        save_teachers_locally(teachers)
                        sync_file_to_github("teachers.json", teachers, f"chore(billing): remove teacher {target_id}")
                        await msg.reply_text(f"<b>{removed.get('name')}</b> ro'yxatdan o'chirildi {TG_EMOJIS['THUMB']}", parse_mode=ParseMode.HTML)
                    else:
                        await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} ID {target_id} topilmadi.")

            elif text.startswith("/yangi_oquvchi") or text.startswith("/oquvchi_qosh"):
                teachers = load_teachers()
                if not teachers:
                    await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} Avval kamida bitta ustoz ro'yxatdan o'tgan bo'lishi kerak!")
                    await app.shutdown()
                    return
                save_wizard_state(user_id, {"step": "STU_WAIT_LOGIN"})
                cancel_kb = InlineKeyboardMarkup([[InlineKeyboardButton("Bekor qilish", callback_data="wiz_cancel", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")]])
                await msg.reply_text(
                    f"{TG_EMOJIS['GRAD']} <b>Yangi o'quvchi qo'shish ustaxonasi:</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━\n"
                    "1. <b>O'quvchining eMaktab loginini kiriting:</b>\n"
                    "<i>(Masalan: <code>azizbek_rustamov</code>)</i>",
                    reply_markup=cancel_kb,
                    parse_mode=ParseMode.HTML
                )
                await app.shutdown()
                return

            elif text.startswith("/oquvchilar"):
                students = load_students()
                by_sinf = {}
                for s in students:
                    sf = s.get("sinf", "Boshqa")
                    by_sinf[sf] = by_sinf.get(sf, 0) + 1
                lines = [
                    f"{TG_EMOJIS['GRAD']} <b>TIZIMDAGI O'QUVCHILAR:</b>",
                    "━━━━━━━━━━━━━━━━━━━━━",
                    f"{TG_EMOJIS['CHART']} <b>Jami:</b> <b>{len(students)} ta o'quvchi</b>\n",
                    "<i>O'quvchilarni ko'rish va tahrirlash uchun sinfni tanlang:</i>"
                ]
                cls_btns = []
                for sf, cnt in sorted(by_sinf.items()):
                    cls_btns.append([InlineKeyboardButton(f"{sf} sinfi ({cnt} ta o'quvchi)", callback_data=f"stu_cls:{sf}:0", icon_custom_emoji_id=TG_ICONS["STUDENTS"])])
                if user_id == ROOT_ID:
                    cls_btns.append([InlineKeyboardButton("Yangi O'quvchi Qo'shish", callback_data="btn_add_student", icon_custom_emoji_id=TG_ICONS["ADD_STUDENT"], style="success")])
                cls_btns.append([InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])])
                await msg.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(cls_btns), parse_mode=ParseMode.HTML)
                await app.shutdown()
                return

            elif text.startswith("/boshlash") or text.startswith("/run"):
                gh_pat = get_active_gh_pat()
                if not gh_pat:
                    await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} GitHub PAT topilmadi.")
                    await app.shutdown()
                    return
                try:
                    url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/emaktab_cron.yml/dispatches"
                    headers = {
                        "Authorization": f"token {gh_pat}",
                        "Accept": "application/vnd.github+json",
                        "User-Agent": "AvtoEmaktab-Trigger"
                    }
                    target_class = data.get("target_class", "BARCHASI")
                    inputs = {"force_run": "true", "all_accounts": "true"}
                    if target_class and target_class != "BARCHASI":
                        inputs["target_class"] = target_class
                    else:
                        inputs["target_class"] = "BARCHASI"
                    payload = {"ref": "main", "inputs": inputs}
                    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        if resp.status in [200, 204]:
                            await msg.reply_text(
                                f"{TG_EMOJIS['STRONG']} <b>Monitoring darhol ishga tushirildi!</b> {TG_EMOJIS['STRONG']}\n"
                                "Tizim fon rejimida eMaktabga kirishni boshladi.\n"
                                "Natijalar birozdan so'ng Telegramga keladi.",
                                parse_mode=ParseMode.HTML
                            )
                        else:
                            await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} Xatolik yuz berdi (status: {resp.status})")
                except Exception as ex:
                    await msg.reply_text(f"{TG_EMOJIS['FORBIDDEN']} Xato: {ex}")

            elif text.startswith("/xabar"):
                kb = InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton("Aniq bir ustozga", callback_data="btn_msg_single", icon_custom_emoji_id=TG_ICONS["TARGET"]),
                        InlineKeyboardButton("Hammaga (Broadcast)", callback_data="btn_msg_all", icon_custom_emoji_id=TG_ICONS["BROADCAST"], style="primary")
                    ],
                    [InlineKeyboardButton("Tayyor shablonlar katalogi", callback_data="tpl_catalog", icon_custom_emoji_id=TG_ICONS["MSG_MENU"])],
                    [InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])]
                ])
                teachers = load_teachers()
                t_count = len(teachers)
                text_menu = (
                    f"{TG_EMOJIS['PARTY']} <b>Ustozlarga Xabar Yuborish Bo'limi:</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━\n"
                    f"{TG_EMOJIS['NERD']} Tizimda jami <b>{t_count} nafar</b> ustoz ro'yxatdan o'tgan.\n\n"
                    "Qaysi usulda xabar yubormoqchisiz?\n\n"
                    "1. <b>Aniq bir ustozga</b> — Ro'yxatdan bitta ustozni tanlab shaxsiy xabar yuborish.\n"
                    "2. <b>Hammaga (Broadcast)</b> — Barcha ulangan ustozlarga birdaniga xabarnoma yuborish.\n"
                    "3. <b>Tayyor shablonlar katalogi</b> — Telegram Premium emojili tayyor xabarlarni ko'rish va yuborish."
                )
                await msg.reply_text(text=text_menu, reply_markup=kb, parse_mode=ParseMode.HTML)
                await app.shutdown()
                return

            elif text.startswith("/broadcast"):
                teachers = load_teachers()
                t_count = len(teachers)
                kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton("Tayyor shablon tanlash", callback_data="tpl_menu:all:0", icon_custom_emoji_id=TG_ICONS["MSG_MENU"], style="primary")],
                    [InlineKeyboardButton("O'zim xabar yozaman", callback_data="tpl_custom:all:0", icon_custom_emoji_id=TG_ICONS["CONTACT"])],
                    [InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])]
                ])
                await msg.reply_text(
                    f"{TG_EMOJIS['PARTY']} <b>Barcha ustozlarga xabar yuborish (Broadcast):</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━\n"
                    f"{TG_EMOJIS['NERD']} Ro'yxatda jami <b>{t_count} nafar</b> ustoz mavjud.\n\n"
                    "Xabar yuborish usulini tanlang:\n\n"
                    "1. <b>Tayyor shablon tanlash</b> — Telegram Premium emojili tayyor xabarnomalar (har bir ustozga o'z ismi va sinfi bilan boradi).\n"
                    "2. <b>O'zim xabar yozaman</b> — Matn, rasm, video yoki fayl yuborish.",
                    reply_markup=kb,
                    parse_mode=ParseMode.HTML
                )
                await app.shutdown()
                return

            elif text.startswith("/shablonlar") or text.startswith("/templates"):
                buttons = []
                for tpl_key, tpl in MSG_TEMPLATES.items():
                    buttons.append([InlineKeyboardButton(tpl["title"], callback_data=f"tpl_view:{tpl_key}:catalog:0", icon_custom_emoji_id=tpl.get("icon", TG_ICONS["MSG_MENU"]))])
                buttons.append([InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])])
                text_catalog = (
                    f"{TG_EMOJIS['BOOK']} <b>Tayyor Xabarnomalar Katalogi:</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━\n"
                    "Matnini ko'rish (preview) va yuborish uchun shablonlardan birini tanlang:"
                )
                await msg.reply_text(text=text_catalog, reply_markup=InlineKeyboardMarkup(buttons), parse_mode=ParseMode.HTML)
                await app.shutdown()
                return

    elif update.callback_query:
        query = update.callback_query
        user = update.effective_user
        user_id = user.id if user else 0
        name = user.first_name if user else "Hurmatli Ustoz"
        uname_str = f"@{user.username}" if (user and user.username) else "Mavjud emas"

        data = query.data or ""

        if not is_authorized_user(user_id):
            if data.startswith("auth_req:"):
                parts = data.split(":")
                req_uid = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else user_id
                full_user_name = f"{user.first_name} {user.last_name}".strip() if (user and user.last_name) else (user.first_name if user else "Hurmatli Foydalanuvchi")
                save_auth_request(req_uid, {
                    "user_id": req_uid,
                    "name": full_user_name,
                    "username": uname_str,
                    "requested_at": datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).strftime("%Y-%m-%d %H:%M:%S")
                })
                try:
                    await query.answer("So'rovingiz administratorga yetkazildi!", show_alert=False)
                except Exception:
                    pass

                client_text = (
                    f"{TG_EMOJIS['CHECK_ANIM']} <b>KIRISH HUQUQINI TIKLASH SO'ROVI YUBORILDI!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Hurmatli {html.escape(full_user_name)}, Sizning so'rovingiz bosh administratorga yuborildi. {TG_EMOJIS['TIMER']}\n\n"
                    f"<b>Telegram ID:</b> <code>{req_uid}</code>\n"
                    f"<b>Username:</b> {uname_str}\n\n"
                    f"<i>Administrator so'rovingizni ko'rib chiqqach, Sizga rasmiy xabarnoma yuboriladi. Iltimos, kuting!</i> {TG_EMOJIS['WAVE']}"
                )
                client_kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton("@Torabek_Abduvoitov bilan bog'lanish", url=f"https://t.me/{ADMIN_USERNAME}", icon_custom_emoji_id=TG_ICONS["CONTACT"])]
                ])
                try:
                    await query.edit_message_text(text=client_text, reply_markup=client_kb, parse_mode=ParseMode.HTML)
                except Exception:
                    pass

                root_notify_text = (
                    f"{TG_EMOJIS['ALERT']} <b>YANGI KIRISH HUQUQINI TIKLASH SO'ROVI!</b> {TG_EMOJIS['ALERT']}\n"
                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Mijoz botdan foydalanish yoki kirish huquqini tiklash bo'yicha so'rov yubordi:\n\n"
                    f"{TG_EMOJIS['NERD']} <b>Mijoz:</b> {html.escape(full_user_name)}\n"
                    f"<b>Telegram ID:</b> <code>{req_uid}</code>\n"
                    f"<b>Username:</b> {uname_str}\n\n"
                    f"Ushbu mijozga kirish huquqini berib, ro'yxatga olasizmi? {TG_EMOJIS['QUESTION']}"
                )
                root_notify_kb = InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton("Tasdiqlash va Ro'yxatga olish", callback_data=f"auth_approve:{req_uid}", icon_custom_emoji_id=TG_ICONS["CHECK"], style="success"),
                        InlineKeyboardButton("Rad etish", callback_data=f"auth_reject:{req_uid}", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")
                    ]
                ])
                try:
                    await app.bot.send_message(
                        chat_id=ROOT_ID,
                        text=root_notify_text,
                        reply_markup=root_notify_kb,
                        parse_mode=ParseMode.HTML
                    )
                except Exception as ex:
                    logger.error(f"Rootga so'rov xabarini yuborishda xato: {ex}")

                await app.shutdown()
                return
            else:
                await query.answer("Botdan foydalanish uchun @Torabek_Abduvoitov bilan bog'laning!", show_alert=True)
                await app.shutdown()
                return

        try:
            await query.answer()
        except Exception:
            pass
        data = query.data

        if data == "btn_main_menu":
            await query.edit_message_text(
                text=get_welcome_text(name, user_id),
                reply_markup=get_main_keyboard(user_id),
                parse_mode=ParseMode.HTML
            )
        elif data == "btn_cabinet":
            teachers = load_teachers()
            uid_str = str(user_id)
            if user_id == ROOT_ID:
                students = load_students()
                by_sinf = {}
                for s in students:
                    sf = s.get("sinf", "Boshqa")
                    by_sinf[sf] = by_sinf.get(sf, 0) + 1
                cls_btns = []
                for sf, cnt in sorted(by_sinf.items()):
                    cls_btns.append([InlineKeyboardButton(f"{sf} sinfi ({cnt} ta o'quvchi)", callback_data=f"stu_cls:{sf}:0", icon_custom_emoji_id=TG_ICONS["STUDENTS"])])
                admin_kb = InlineKeyboardMarkup(
                    cls_btns + [
                        [
                            InlineKeyboardButton("Ustozlar Ro'yxati", callback_data="btn_admin_teachers", icon_custom_emoji_id=TG_ICONS["TEACHERS"]),
                            InlineKeyboardButton("O'quvchilar Ro'yxati", callback_data="btn_admin_students", icon_custom_emoji_id=TG_ICONS["STUDENTS"])
                        ],
                        [
                            InlineKeyboardButton("Haftalik Rejalar", callback_data="btn_schedule", icon_custom_emoji_id=TG_ICONS["SYNC"]),
                            InlineKeyboardButton("Ta'tillar Rejimi", callback_data="btn_vacation_menu", icon_custom_emoji_id=TG_ICONS["PIN"])
                        ],
                        [
                            InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])
                        ]
                    ]
                )
                await query.edit_message_text(
                    text=get_cabinet_text(user_id, name),
                    reply_markup=admin_kb,
                    parse_mode=ParseMode.HTML
                )
            elif uid_str in teachers:
                t_cls = teachers[uid_str].get("class", "")
                kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton("Mening O'quvchilarim", callback_data=f"stu_cls:{t_cls}:0", icon_custom_emoji_id=TG_ICONS["STUDENTS"])],
                    [
                        InlineKeyboardButton("Haftalik Rejalar", callback_data="btn_schedule", icon_custom_emoji_id=TG_ICONS["SYNC"]),
                        InlineKeyboardButton("Rasmiy Sayt", web_app=WebAppInfo(url=WEB_APP_URL), icon_custom_emoji_id=TG_ICONS["WEB"])
                    ],
                    [
                        InlineKeyboardButton("Bog'lanish", url=f"https://t.me/{ADMIN_USERNAME}", icon_custom_emoji_id=TG_ICONS["CONTACT"]),
                        InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])
                    ]
                ])
                await query.edit_message_text(
                    text=get_cabinet_text(user_id, name),
                    reply_markup=kb,
                    parse_mode=ParseMode.HTML
                )
            else:
                await query.edit_message_text(
                    text=get_cabinet_text(user_id, name),
                    reply_markup=get_back_keyboard(),
                    parse_mode=ParseMode.HTML
                )
        elif data == "btn_tariffs":
            await query.edit_message_text(
                text=get_tariffs_text(),
                reply_markup=get_back_keyboard(),
                parse_mode=ParseMode.HTML
            )
        elif data == "btn_security":
            await query.edit_message_text(
                text=get_security_text(),
                reply_markup=get_back_keyboard(),
                parse_mode=ParseMode.HTML
            )
        elif data == "btn_timesaver":
            await query.edit_message_text(
                text=get_timesaver_text(),
                reply_markup=get_back_keyboard(),
                parse_mode=ParseMode.HTML
            )
        elif data == "btn_status":
            await query.edit_message_text(
                text=get_status_text(),
                reply_markup=get_back_keyboard(),
                parse_mode=ParseMode.HTML
            )
        elif data == "btn_schedule":
            await query.edit_message_text(
                text=get_schedule_text(),
                reply_markup=get_back_keyboard(),
                parse_mode=ParseMode.HTML
            )
        elif data == "btn_vacation_menu":
            if user_id != ROOT_ID:
                await query.answer("Ushbu bo'lim faqat administrator uchun!", show_alert=True)
                await app.shutdown()
                return
            sch = load_schedule()
            await edit_or_send_msg(query, app, get_vacation_text(sch), get_vacation_keyboard(sch), user_id)

        elif data.startswith("vac_act:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return

            action = data.split(":")[1]
            sch = load_schedule(force_remote=True)
            if "vacation_mode" not in sch:
                sch["vacation_mode"] = {
                    "enabled": False,
                    "name": "Ta'til",
                    "start_date": "2026-11-04",
                    "end_date": "2026-11-10",
                    "resume_date": "11-noyabr"
                }

            if action == "enable":
                sch["vacation_mode"]["enabled"] = True
                save_schedule_locally(sch)
                sync_file_to_github("schedule_config.json", sch, "chore(vacation): enable vacation mode")
                try:
                    await query.answer("Ta'til rejimi faollashtirildi!", show_alert=False)
                except Exception:
                    pass
                await edit_or_send_msg(query, app, get_vacation_text(sch), get_vacation_keyboard(sch), user_id)
            elif action == "disable":
                sch["vacation_mode"]["enabled"] = False
                save_schedule_locally(sch)
                sync_file_to_github("schedule_config.json", sch, "chore(vacation): disable vacation mode")
                try:
                    await query.answer("Ta'til rejimi o'chirildi (dars rejimi tiklandi)!", show_alert=False)
                except Exception:
                    pass
                await edit_or_send_msg(query, app, get_vacation_text(sch), get_vacation_keyboard(sch), user_id)
            elif action == "custom_prompt":
                save_wizard_state(user_id, {
                    "step": "WAIT_VACATION_CUSTOM",
                    "msg_id": query.message.message_id
                })
                prompt_text = (
                    f"{TG_EMOJIS['PIN']} <b>MAXSUS TA'TIL SANASINI KIRITISH</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Iltimos, ta'til parametrlarini quyidagi formatda yuboring:\n\n"
                    f"<code>Ta'til nomi | Boshlanish sanasi | Tugash sanasi | Darslar boshlanishi</code>\n\n"
                    f"<b>Namunaviy misol:</b>\n"
                    f"<code>2 - chorak ta'tili | 2026-12-28 | 2027-01-10 | 11-yanvar</code>\n\n"
                    f"<i>(Bekor qilish uchun «Bekor qilish» yoki /cancel deb yozing)</i>"
                )
                cancel_kb = InlineKeyboardMarkup([[InlineKeyboardButton("Bekor qilish", callback_data="vac_act:cancel", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")]])
                await edit_or_send_msg(query, app, prompt_text, cancel_kb, user_id)
            elif action in ["notify_start", "notify_reminder"]:
                notif_type = "start" if action == "notify_start" else "reminder"
                type_title = "Ta'til e'loni" if notif_type == "start" else "Darslar eslatmasi"
                res = await broadcast_vacation_notification(app, notif_type, sch)
                try:
                    await query.answer(f"{type_title}: {res['success']} ta ustozga muvaffaqiyatli yetkazildi!", show_alert=True)
                except Exception:
                    pass
                await edit_or_send_msg(query, app, get_vacation_text(sch), get_vacation_keyboard(sch), user_id)
            elif action == "cancel":
                clear_wizard_state(user_id)
                try:
                    await query.answer("Bekor qilindi", show_alert=False)
                except Exception:
                    pass
                await edit_or_send_msg(query, app, get_vacation_text(sch), get_vacation_keyboard(sch), user_id)

        elif data.startswith("vac_set:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return

            preset_key = data.split(":")[1]
            if preset_key in VACATION_PRESETS:
                p = VACATION_PRESETS[preset_key]
                sch = load_schedule(force_remote=True)
                sch["vacation_mode"] = {
                    "enabled": True,
                    "name": p["name"],
                    "start_date": p["start_date"],
                    "end_date": p["end_date"],
                    "resume_date": p["resume_date"],
                    "notifications": {
                        "start_sent_at": None,
                        "reminder_sent_at": None
                    }
                }
                save_schedule_locally(sch)
                sync_file_to_github("schedule_config.json", sch, f"chore(vacation): set preset {p['name']}")
                try:
                    await query.answer(f"{p['name']} faollashtirildi!", show_alert=False)
                except Exception:
                    pass
                await edit_or_send_msg(query, app, get_vacation_text(sch), get_vacation_keyboard(sch), user_id)
        elif data == "btn_oferta":
            await query.edit_message_text(
                text=get_oferta_text(),
                reply_markup=get_oferta_keyboard(user_id),
                parse_mode=ParseMode.HTML
            )
        elif data == "btn_accept_oferta":
            try:
                await query.answer("Ommaviy Oferta shartlarini muvaffaqiyatli qabul qildingiz!", show_alert=True)
            except Exception:
                pass
            teachers = load_teachers()
            now_dt = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent"))
            now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")
            t_name = name
            t_class = ""
            if str(user_id) in teachers:
                teachers[str(user_id)]["terms_accepted"] = True
                teachers[str(user_id)]["terms_accepted_at"] = now_str
                t_name = teachers[str(user_id)].get("name", name)
                t_class = teachers[str(user_id)].get("class", "")
                save_teachers_locally(teachers)
                try:
                    sync_file_to_github("teachers.json", teachers, f"chore(legal): teacher {user_id} accepted terms")
                except Exception:
                    pass
            elif user_id == ROOT_ID:
                teachers[str(user_id)] = {
                    "name": name,
                    "class": "Super Admin",
                    "students_count": 0,
                    "expires_at": "2030-01-01",
                    "status": "active",
                    "terms_accepted": True,
                    "terms_accepted_at": now_str
                }
                save_teachers_locally(teachers)
                try:
                    sync_file_to_github("teachers.json", teachers, f"chore(legal): admin accepted terms")
                except Exception:
                    pass

            t_class_display = t_class if t_class else "Nomalum"
            admin_alert = (
                f"{TG_EMOJIS['SHIELD']} <b>OFERTA RASMAN QABUL QILINDI!</b> {TG_EMOJIS['CHECK_ANIM']}\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"{TG_EMOJIS['TEACHER']} <b>Ustoz:</b> {t_name}\n"
                f"{TG_EMOJIS['HOME']} <b>Sinf:</b> {t_class_display}\n"
                f"{TG_EMOJIS['KEY']} <b>Telegram ID:</b> <code>{user_id}</code>\n"
                f"{TG_EMOJIS['TIMER']} <b>Vaqt:</b> {now_str} (Toshkent)\n"
                f"{TG_EMOJIS['STRONG']} <b>Huquqiy holati:</b> Foydalanuvchi Ommaviy Ofertani (O'zR FK 370-moddasi) rasman tasdiqladi va qabul qildi. Elektron rozilik saqlandi!"
            )
            try:
                await app.bot.send_message(chat_id=ROOT_ID, text=admin_alert, parse_mode=ParseMode.HTML)
            except Exception:
                pass

            accepted_msg = (
                f"{get_oferta_text()}\n\n"
                f"{TG_EMOJIS['CHECK_ANIM']} <b>Siz ushbu Ofertani {now_str} da rasman qabul qildingiz.</b>"
            )
            try:
                await query.edit_message_text(
                    text=accepted_msg,
                    reply_markup=get_oferta_keyboard(user_id),
                    parse_mode=ParseMode.HTML
                )
            except Exception:
                pass
        elif data == "btn_oferta_already":
            await query.answer("Siz Ommaviy Ofertani allaqachon qabul qilgansiz!", show_alert=False)
        elif data == "btn_admin_info":
            keyboard = [
                [InlineKeyboardButton("Adminga Yozish", url=f"https://t.me/{ADMIN_USERNAME}", icon_custom_emoji_id=TG_ICONS["CONTACT"])],
                [InlineKeyboardButton("Ommaviy Oferta", callback_data="btn_oferta", icon_custom_emoji_id=TG_ICONS["SHIELD"])],
                [InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])]
            ]
            await query.edit_message_text(
                text=get_admin_info_text(),
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode=ParseMode.HTML
            )
        elif data == "btn_admin_classes":
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            students = load_students()
            teachers = load_teachers()
            by_sinf = {}
            for s in students:
                sf = s.get("sinf", "Boshqa")
                by_sinf[sf] = by_sinf.get(sf, 0) + 1
            lines = [
                f"{TG_EMOJIS['GRAD']} <b>TIZIMDAGI FAOL SINFLAR:</b>",
                "━━━━━━━━━━━━━━━━━━━━━",
                f"{TG_EMOJIS['CHART']} <b>Jami sinflar:</b> <b>{len(by_sinf)} ta sinf</b> ({len(students)} ta o'quvchi)\n",
                "<i>O'quvchilarni ko'rish va boshqarish uchun sinfni tanlang:</i>"
            ]
            cls_btns = []
            for sf, cnt in sorted(by_sinf.items()):
                t_obj = next((t for t in teachers.values() if t.get("class", "").upper() == sf.upper()), None)
                t_name = t_obj.get("name", "Ustoz") if t_obj else "—"
                cls_btns.append([InlineKeyboardButton(f"{sf} sinfi ({cnt} ta o'quvchi • {t_name})", callback_data=f"stu_cls:{sf}:0", icon_custom_emoji_id=TG_ICONS["STUDENTS"])])
            cls_btns.append([InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])])
            await query.edit_message_text(
                text="\n".join(lines),
                reply_markup=InlineKeyboardMarkup(cls_btns),
                parse_mode=ParseMode.HTML
            )

        elif data == "btn_admin_ip_bans":
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            panel_text, panel_kb = get_ip_bans_panel_data()
            await query.edit_message_text(
                text=panel_text,
                reply_markup=panel_kb,
                parse_mode=ParseMode.HTML
            )

        elif data.startswith("unban_ip:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            target_ip = data.split("unban_ip:")[1].strip()
            unban_single_target(target_ip)
            await query.answer(f"IP {target_ip} blokdan muvaffaqiyatli chiqarildi!", show_alert=True)
            panel_text, panel_kb = get_ip_bans_panel_data()
            await query.edit_message_text(
                text=panel_text,
                reply_markup=panel_kb,
                parse_mode=ParseMode.HTML
            )

        elif data.startswith("extend_ban:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            parts = data.split(":")
            target_ip = parts[1].strip()
            sec = int(parts[2]) if len(parts) > 2 else 600
            add_target_penalty(target_ip, "", sec, "DALIL-ROOT-EXTEND")
            await query.answer(f"IP {target_ip} muddatiga +{sec // 60} daqiqa qo'shildi!", show_alert=True)
            panel_text, panel_kb = get_ip_bans_panel_data()
            await query.edit_message_text(
                text=panel_text,
                reply_markup=panel_kb,
                parse_mode=ParseMode.HTML
            )

        elif data == "unban_all_ips":
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            unban_all_targets()
            await query.answer("Barcha bloklangan IP lar tozalab tashlandi!", show_alert=True)
            panel_text, panel_kb = get_ip_bans_panel_data()
            await query.edit_message_text(
                text=panel_text,
                reply_markup=panel_kb,
                parse_mode=ParseMode.HTML
            )

        elif data == "btn_admin_teachers":
            if user_id != ROOT_ID:
                inc = record_security_incident(user_id, name, uname_str, f"callback:{data}", "CALLBACK_TAMPERING")
                alert_text = (
                    f"{TG_EMOJIS['FORBIDDEN']} <b>XAVFSIZLIK: CALLBACK ATTACK (#{inc['id']})!</b>\n"
                    f"Begona foydalanuvchi Admin Panel tugmasini simulyatsiya qilib bosishga urindi!\n"
                    f"Ism: {name} (ID: <code>{user_id}</code>, {uname_str})\n"
                    f"{TG_EMOJIS['TIMER']} Vaqt: {inc['timestamp']}"
                )
                try:
                    await app.bot.send_message(chat_id=ROOT_ID, text=alert_text, parse_mode=ParseMode.HTML)
                except Exception:
                    pass
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return

            teachers = load_teachers()
            today = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
            lines = [
                f"{TG_EMOJIS['NERD']} <b>Ulangan Ustozlar Ro'yxati:</b>\n━━━━━━━━━━━━━━━━━━━━━\n"
                f"Obunani boshqarish, uzaytirish, muzlatish yoki bekor qilish uchun ustoz ustiga bosing:"
            ]
            tch_buttons = []
            for uid, t in teachers.items():
                status = t.get("status", "active")
                badge = "[Faol]"
                if status == "paused":
                    badge = "[Muzlatilgan]"
                elif status == "inactive":
                    badge = "[Nofaol]"
                else:
                    try:
                        exp_d = datetime.strptime(t.get("expires_at", ""), "%Y-%m-%d").date()
                        if exp_d < today:
                            badge = "[Muddati tugagan]"
                    except Exception:
                        pass
                btn_text = f"{t.get('name', 'Ustoz')} ({t.get('class', '')}) — {badge}"
                tch_buttons.append([InlineKeyboardButton(btn_text, callback_data=f"tch_view:{uid}", icon_custom_emoji_id=TG_ICONS["ADD_TEACHER"])])

            tch_buttons.append([InlineKeyboardButton("Yangi Ustoz Qo'shish", callback_data="btn_add_teacher", icon_custom_emoji_id=TG_ICONS["ADD_TEACHER"], style="success")])
            tch_buttons.append([InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])])

            try:
                if query.message.photo:
                    await query.message.delete()
                    await app.bot.send_message(
                        chat_id=user_id,
                        text="\n".join(lines),
                        reply_markup=InlineKeyboardMarkup(tch_buttons),
                        parse_mode=ParseMode.HTML
                    )
                else:
                    await query.edit_message_text(
                        text="\n".join(lines),
                        reply_markup=InlineKeyboardMarkup(tch_buttons),
                        parse_mode=ParseMode.HTML
                    )
            except Exception:
                await edit_or_send_msg(query, app, "\n".join(lines), InlineKeyboardMarkup(tch_buttons), user_id)

        elif data.startswith("tch_view:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            t_uid = data.split(":")[1]
            teachers = load_teachers()
            if t_uid not in teachers:
                await query.answer("Ustoz topilmadi!", show_alert=True)
                await app.shutdown()
                return
            t = teachers[t_uid]
            status = t.get("status", "active")
            today = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
            is_active = True
            if status == "paused":
                st_text = f"{TG_EMOJIS['TIMER']} Muzlatilgan"
                is_active = False
            elif status == "inactive":
                st_text = f"{TG_EMOJIS['FORBIDDEN']} Bekor qilingan (Nofaol)"
                is_active = False
            else:
                try:
                    exp_d = datetime.strptime(t.get("expires_at", ""), "%Y-%m-%d").date()
                    if exp_d < today:
                        st_text = f"{TG_EMOJIS['FORBIDDEN']} Muddati tugagan"
                        is_active = False
                    else:
                        diff = (exp_d - today).days
                        st_text = f"{TG_EMOJIS['STRONG']} Faol ({diff} kun qoldi)"
                except Exception:
                    st_text = f"{TG_EMOJIS['STRONG']} Faol"

            photo_to_send = DEFAULT_TEACHER_AVATAR_FILE_ID
            tg_full_name = t.get('name', 'Ustoz')
            tg_username = ""
            tg_bio = ""
            if str(t_uid).isdigit():
                try:
                    chat_info = await app.bot.get_chat(chat_id=int(t_uid))
                    fn = chat_info.first_name or ""
                    ln = chat_info.last_name or ""
                    full_n = f"{fn} {ln}".strip()
                    if full_n:
                        tg_full_name = full_n
                    if chat_info.username:
                        tg_username = f"@{chat_info.username}"
                    if chat_info.bio:
                        tg_bio = chat_info.bio
                except Exception as ex:
                    logger.warning(f"Could not get_chat for {t_uid}: {ex}")

                try:
                    prof_photos = await app.bot.get_user_profile_photos(user_id=int(t_uid), limit=1)
                    if prof_photos and prof_photos.total_count > 0 and prof_photos.photos:
                        photo_to_send = prof_photos.photos[0][-1].file_id
                except Exception as ex:
                    logger.warning(f"Could not get_user_profile_photos for {t_uid}: {ex}")

            uname_str = f"<a href=\"https://t.me/{tg_username[1:]}\">{tg_username}</a>" if tg_username else "<i>O'rnatilmagan</i>"
            phone_str = f"{TG_EMOJIS['PHONE']} <b>Mobil:</b> <code>{html.escape(t.get('phone'))}</code>\n" if t.get("phone") else ""
            bio_str = f"{TG_EMOJIS['WRITE']} <b>Bio:</b> <i>{html.escape(tg_bio)}</i>\n" if tg_bio else ""

            t_card = (
                f"{TG_EMOJIS['NERD']} <b>USTOZNING TELEGRAM PROFIL KARTASI</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"{TG_EMOJIS['TEACHER']} <b>Telegramdagi ismi:</b> <a href=\"tg://user?id={t_uid}\"><b>{html.escape(tg_full_name)}</b></a>\n"
                f"{TG_EMOJIS['KEY']} <b>Telegram ID:</b> <code>{t_uid}</code>\n"
                f"{TG_EMOJIS['PIN']} <b>Username:</b> {uname_str}\n"
                f"{phone_str}"
                f"{bio_str}"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"{TG_EMOJIS['TEACHER']} <b>Tizimdagi ismi:</b> {html.escape(t.get('name', ''))}\n"
                f"{TG_EMOJIS['HOME']} <b>Sinf:</b> {html.escape(t.get('class', ''))} ({t.get('students_count', 0)} o'quvchi)\n"
                f"{TG_EMOJIS['TIMER']} <b>Obuna muddati:</b> {t.get('expires_at')}\n"
                f"<b>Holati:</b> {st_text}"
            )

            if tg_username:
                prof_btn = InlineKeyboardButton("Telegram Profil", url=f"https://t.me/{tg_username[1:]}")
            else:
                prof_btn = InlineKeyboardButton("Profil (Username yo'q)", callback_data=f"no_uname:{t_uid}")

            tch_kb = [
                [
                    InlineKeyboardButton("✉️ Ustozga Xabar Yuborish", callback_data=f"msg_to:{t_uid}", icon_custom_emoji_id=TG_ICONS["CONTACT"]),
                    prof_btn
                ],
                [
                    InlineKeyboardButton("+30 kun", callback_data=f"sub_ext:30:{t_uid}", icon_custom_emoji_id=TG_ICONS["TIMESAVER"]),
                    InlineKeyboardButton("+90 kun", callback_data=f"sub_ext:90:{t_uid}", icon_custom_emoji_id=TG_ICONS["STAR"], style="primary")
                ],
                [
                    InlineKeyboardButton(
                        "Faollashtirish" if not is_active else "Muzlatish",
                        callback_data=f"sub_toggle:{t_uid}",
                        icon_custom_emoji_id=TG_ICONS["CHECK"] if not is_active else TG_ICONS["PIN"]
                    ),
                    InlineKeyboardButton("Obunani Bekor Qilish", callback_data=f"sub_cancel_req:{t_uid}", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")
                ],
                [
                    InlineKeyboardButton("Ustozni O'chirish", callback_data=f"sub_del_req:{t_uid}", icon_custom_emoji_id=TG_ICONS["TRASH"], style="danger")
                ],
                [
                    InlineKeyboardButton("Ustozlar Ro'yxati", callback_data="btn_admin_teachers", icon_custom_emoji_id=TG_ICONS["BACK"])
                ]
            ]
            try:
                if query.message.photo:
                    await query.edit_message_media(
                        media=InputMediaPhoto(media=photo_to_send, caption=t_card, parse_mode=ParseMode.HTML),
                        reply_markup=InlineKeyboardMarkup(tch_kb)
                    )
                else:
                    await query.message.delete()
                    await app.bot.send_photo(
                        chat_id=user_id,
                        photo=photo_to_send,
                        caption=t_card,
                        reply_markup=InlineKeyboardMarkup(tch_kb),
                        parse_mode=ParseMode.HTML
                    )
            except Exception as e:
                logger.warning(f"Failed to display teacher photo card: {e}")
                await edit_or_send_msg(query, app, t_card, InlineKeyboardMarkup(tch_kb), user_id)

        elif data.startswith("no_uname:"):
            t_uid = data.split(":")[1]
            teachers = load_teachers()
            t_name = teachers.get(t_uid, {}).get("name", "Ustoz")
            await query.answer(
                f"ℹ️ {t_name} Telegramda @username o'rnatmagan.\n\n"
                f"Telegram qoidasiga ko'ra, ustoz sizga 1 marta xabar yozishi yoki telefon raqami kontaktingizda bo'lishi kerak.",
                show_alert=True
            )
            await app.shutdown()
            return

        elif data.startswith("sub_ext:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            parts = data.split(":")
            days = int(parts[1])
            t_uid = parts[2]
            teachers = load_teachers()
            if t_uid not in teachers:
                await query.answer("Ustoz topilmadi!", show_alert=True)
                await app.shutdown()
                return
            t = teachers[t_uid]
            curr_exp = t.get("expires_at", "")
            try:
                base_date = max(
                    datetime.strptime(curr_exp, "%Y-%m-%d").date(),
                    datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
                )
            except Exception:
                base_date = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
            new_exp = (base_date + timedelta(days=days)).strftime("%Y-%m-%d")
            t["expires_at"] = new_exp
            t["status"] = "active"
            save_teachers_locally(teachers)
            sync_file_to_github("teachers.json", teachers, f"feat(billing): extend teacher {t_uid} by {days} days")
            try:
                await query.answer(f"Obuna +{days} kunga uzaytirildi!")
            except Exception:
                pass
            try:
                ext_msg = (
                    f"{TG_EMOJIS['PARTY']} <b>Hurmatli {t.get('name')} ustoz!</b> {TG_EMOJIS['CLAP']}\n"
                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Sizning <b>{t.get('class')}</b> sinfingiz uchun obuna <b>+{days} kunga</b> uzaytirildi!\n"
                    f"{TG_EMOJIS['TIMER']} Yangi amal qilish muddati: <b>{new_exp}</b> gacha."
                )
                await app.bot.send_message(chat_id=int(t_uid), text=ext_msg, parse_mode=ParseMode.HTML)
            except Exception as ex:
                logger.warning(f"Could not notify teacher {t_uid}: {ex}")

            card = (
                f"{TG_EMOJIS['CHECK_ANIM']} <b>OBUNA MUVAFFAQIYATLI UZAYTIRILDI!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"<b>Ustoz:</b> {html.escape(t.get('name', ''))}\n"
                f"<b>Telegram ID:</b> <code>{t_uid}</code>\n"
                f"{TG_EMOJIS['HOME']} <b>Sinf:</b> {html.escape(t.get('class', ''))}\n"
                f"{TG_EMOJIS['TIMER']} <b>Yangi muddat:</b> {new_exp} (+{days} kun)\n"
                f"<b>Holati:</b> Faol {TG_EMOJIS['STRONG']}"
            )
            kb = [
                [InlineKeyboardButton("Ustoz Kartasi", callback_data=f"tch_view:{t_uid}", icon_custom_emoji_id=TG_ICONS["ADD_TEACHER"])],
                [InlineKeyboardButton("Ustozlar Ro'yxati", callback_data="btn_admin_teachers", icon_custom_emoji_id=TG_ICONS["BACK"])]
            ]
            await edit_or_send_msg(query, app, card, InlineKeyboardMarkup(kb), user_id)

        elif data.startswith("sub_toggle:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            t_uid = data.split(":")[1]
            teachers = load_teachers()
            if t_uid not in teachers:
                await query.answer("Ustoz topilmadi!", show_alert=True)
                await app.shutdown()
                return
            t = teachers[t_uid]
            status = t.get("status", "active")
            today = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
            if status == "active":
                t["status"] = "paused"
                new_status_str = f"Muzlatilgan {TG_EMOJIS['TIMER']}"
                sync_msg = f"chore(billing): pause teacher {t_uid}"
                notify_txt = (
                    f"{TG_EMOJIS['TIMER']} <b>Hurmatli {t.get('name')} ustoz!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Sizning <b>{t.get('class')}</b> sinfingiz uchun AvtoEmaktab monitoring xizmati vaqtincha <b>to'xtatildi (muzlatildi)</b>.\n\n"
                    f"Qayta faollashtirish uchun administrator bilan bog'laning: @{ADMIN_USERNAME} {TG_EMOJIS['PHONE']}"
                )
            else:
                t["status"] = "active"
                try:
                    exp_d = datetime.strptime(t.get("expires_at", ""), "%Y-%m-%d").date()
                    if exp_d < today:
                        t["expires_at"] = (today + timedelta(days=30)).strftime("%Y-%m-%d")
                except Exception:
                    t["expires_at"] = (today + timedelta(days=30)).strftime("%Y-%m-%d")
                new_status_str = f"Faol {TG_EMOJIS['STRONG']}"
                sync_msg = f"chore(billing): resume teacher {t_uid}"
                notify_txt = (
                    f"{TG_EMOJIS['THUMB']} <b>Hurmatli {t.get('name')} ustoz!</b> {TG_EMOJIS['WAVE']}\n"
                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Sizning <b>{t.get('class')}</b> sinfingiz uchun AvtoEmaktab monitoring xizmati <b>qayta faollashtirildi</b>! {TG_EMOJIS['STRONG']}\n\n"
                    f"{TG_EMOJIS['TIMER']} Amal qilish muddati: <b>{t.get('expires_at')}</b> gacha."
                )

            save_teachers_locally(teachers)
            sync_file_to_github("teachers.json", teachers, sync_msg)
            try:
                await app.bot.send_message(chat_id=int(t_uid), text=notify_txt, parse_mode=ParseMode.HTML)
            except Exception as ex:
                logger.warning(f"Could not notify teacher {t_uid}: {ex}")

            card = (
                f"{TG_EMOJIS['CHECK_ANIM']} <b>HOLAT O'ZGARTIRILDI!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"<b>Ustoz:</b> {html.escape(t.get('name', ''))}\n"
                f"<b>Telegram ID:</b> <code>{t_uid}</code>\n"
                f"<b>Yangi holat:</b> {new_status_str}\n"
                f"{TG_EMOJIS['TIMER']} <b>Obuna muddati:</b> {t.get('expires_at')}"
            )
            kb = [
                [InlineKeyboardButton("Ustoz Kartasi", callback_data=f"tch_view:{t_uid}", icon_custom_emoji_id=TG_ICONS["ADD_TEACHER"])],
                [InlineKeyboardButton("Ustozlar Ro'yxati", callback_data="btn_admin_teachers", icon_custom_emoji_id=TG_ICONS["BACK"])]
            ]
            await edit_or_send_msg(query, app, card, InlineKeyboardMarkup(kb), user_id)

        elif data.startswith("sub_cancel_req:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            t_uid = data.split(":")[1]
            teachers = load_teachers()
            t = teachers.get(t_uid, {})
            t_name = t.get("name", "Ustoz")
            t_cls = t.get("class", "")
            card = (
                f"{TG_EMOJIS['FORBIDDEN']} <b>OBUNANI BEKOR QILISHNI TASDIQLANG</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"<b>Ustoz:</b> {html.escape(t_name)} ({html.escape(t_cls)})\n"
                f"<b>Telegram ID:</b> <code>{t_uid}</code>\n\n"
                f"Haqiqatan ham ushbu ustozning obunasini bekor qilib, muddatidan oldin to'xtatmoqchimisiz? {TG_EMOJIS['QUESTION']}\n\n"
                f"<i>(Bekor qilingach, bot va cronjob bu sinf jurnallarini tekshirishni to'xtatadi).</i>"
            )
            kb = [
                [InlineKeyboardButton("Ha, Obunani Bekor Qilish", callback_data=f"sub_cancel_do:{t_uid}", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")],
                [InlineKeyboardButton("Ortga", callback_data=f"tch_view:{t_uid}", icon_custom_emoji_id=TG_ICONS["BACK"])]
            ]
            await edit_or_send_msg(query, app, card, InlineKeyboardMarkup(kb), user_id)

        elif data.startswith("sub_cancel_do:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            t_uid = data.split(":")[1]
            teachers = load_teachers()
            if t_uid not in teachers:
                await query.answer("Ustoz topilmadi!", show_alert=True)
                await app.shutdown()
                return
            t = teachers[t_uid]
            today_tashkent = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
            yesterday = (today_tashkent - timedelta(days=1)).strftime("%Y-%m-%d")
            t["status"] = "inactive"
            t["expires_at"] = yesterday
            save_teachers_locally(teachers)
            sync_file_to_github("teachers.json", teachers, f"chore(billing): cancel subscription for teacher {t_uid}")

            try:
                cancel_msg = (
                    f"{TG_EMOJIS['FORBIDDEN']} <b>Hurmatli {t.get('name')} ustoz!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Sizning <b>{t.get('class')}</b> sinfingiz uchun AvtoEmaktab monitoring xizmati obunasi administrator tomonidan <b>bekor qilindi (to'xtatildi)</b>.\n\n"
                    f"{TG_EMOJIS['TIMER']} Obunani qayta tiklash yoki savollar bo'yicha administrator bilan bog'laning:\n"
                    f"@{ADMIN_USERNAME} {TG_EMOJIS['PHONE']}"
                )
                await app.bot.send_message(chat_id=int(t_uid), text=cancel_msg, parse_mode=ParseMode.HTML)
            except Exception as ex:
                logger.warning(f"Could not notify teacher {t_uid}: {ex}")

            card = (
                f"{TG_EMOJIS['FORBIDDEN']} <b>OBUNA MUVAFFAQIYATLI BEKOR QILINDI!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"<b>Ustoz:</b> {html.escape(t.get('name', ''))} ({html.escape(t.get('class', ''))})\n"
                f"<b>Telegram ID:</b> <code>{t_uid}</code>\n"
                f"<b>Holati:</b> Bekor qilingan (Nofaol)\n\n"
                f"Ushbu sinf uchun monitoring xizmati to'xtatildi."
            )
            kb = [
                [InlineKeyboardButton("Ustoz Kartasi", callback_data=f"tch_view:{t_uid}", icon_custom_emoji_id=TG_ICONS["ADD_TEACHER"])],
                [InlineKeyboardButton("Ustozlar Ro'yxati", callback_data="btn_admin_teachers", icon_custom_emoji_id=TG_ICONS["BACK"])]
            ]
            await edit_or_send_msg(query, app, card, InlineKeyboardMarkup(kb), user_id)

        elif data.startswith("sub_del_req:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            t_uid = data.split(":")[1]
            teachers = load_teachers()
            t = teachers.get(t_uid, {})
            card = (
                f"{TG_EMOJIS['TRASH']} <b>USTOZNI O'CHIRISHNI TASDIQLANG</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"<b>Ustoz:</b> {html.escape(t.get('name', ''))} ({html.escape(t.get('class', ''))})\n"
                f"<b>Telegram ID:</b> <code>{t_uid}</code>\n\n"
                f"Haqiqatan ham ushbu ustozni tizimdan butunlay o'chirmoqchimisiz? {TG_EMOJIS['QUESTION']}"
            )
            kb = [
                [InlineKeyboardButton("Ha, Butunlay O'chirish", callback_data=f"sub_del_do:{t_uid}", icon_custom_emoji_id=TG_ICONS["TRASH"], style="danger")],
                [InlineKeyboardButton("Ortga", callback_data=f"tch_view:{t_uid}", icon_custom_emoji_id=TG_ICONS["BACK"])]
            ]
            await edit_or_send_msg(query, app, card, InlineKeyboardMarkup(kb), user_id)

        elif data.startswith("sub_del_do:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            t_uid = data.split(":")[1]
            teachers = load_teachers()
            t_name = teachers.get(t_uid, {}).get("name", t_uid)
            if t_uid in teachers:
                del teachers[t_uid]
                save_teachers_locally(teachers)
                sync_file_to_github("teachers.json", teachers, f"chore(billing): delete teacher {t_uid}")

            card = (
                f"{TG_EMOJIS['TRASH']} <b>USTOZ TIZIMDAN O'CHIRILDI!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"<b>Ustoz:</b> {html.escape(t_name)}\n"
                f"<b>Telegram ID:</b> <code>{t_uid}</code>"
            )
            kb = [
                [InlineKeyboardButton("Ustozlar Ro'yxati", callback_data="btn_admin_teachers", icon_custom_emoji_id=TG_ICONS["BACK"])]
            ]
            await query.edit_message_text(text=card, reply_markup=InlineKeyboardMarkup(kb), parse_mode=ParseMode.HTML)

        elif data == "btn_add_teacher":
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            kb = ReplyKeyboardMarkup(
                [
                    [
                        KeyboardButton(
                            text="Ustozni kontaktlardan tanlash",
                            icon_custom_emoji_id=TG_ICONS["CABINET"],
                            request_users=KeyboardButtonRequestUsers(
                                request_id=1,
                                max_quantity=1,
                                request_name=True,
                                request_username=True
                            )
                        )
                    ],
                    [KeyboardButton(text="Bekor qilish", icon_custom_emoji_id=TG_ICONS["CANCEL"])]
                ],
                resize_keyboard=True,
                one_time_keyboard=True
            )
            save_wizard_state(user_id, {"step": "WAIT_USER"})
            await app.bot.send_message(
                chat_id=user_id,
                text=(
                    f"{TG_EMOJIS['WRITE']} <b>Yangi ustoz qo'shish ustaxonasi:</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━\n"
                    "1. Pastdagi <b>«Ustozni kontaktlardan tanlash»</b> tugmasini bosing va o'z kontaktlaringiz orasidan ustozni tanlang.\n\n"
                    "<i>(Shuningdek, ustoz kontaktini yuborishingiz, xabarini forward qilishingiz yoki Telegram ID raqamini to'g'ridan-to'g'ri yozib yuborishingiz ham mumkin).</i>"
                ),
                reply_markup=kb,
                parse_mode=ParseMode.HTML
            )

        elif data.startswith("auth_approve:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            target_id = data.split(":")[1]
            reqs = load_auth_requests()
            req_info = reqs.get(str(target_id), {})
            s_name = req_info.get("name", "").strip()
            s_uname = req_info.get("username", "").strip()

            save_wizard_state(user_id, {
                "step": "WAIT_NAME",
                "target_id": int(target_id),
                "suggested_name": s_name,
                "username": s_uname
            })

            try:
                await query.answer("Ro'yxatga olish boshlandi!")
            except Exception:
                pass

            await query.edit_message_text(
                text=(
                    f"{TG_EMOJIS['CHECK_ANIM']} <b>KIRISH SO'ROVI TASDIQLANDI!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                    f"<b>Telegram ID:</b> <code>{target_id}</code>\n"
                    f"<b>Username:</b> {s_uname or 'Mavjud emas'}\n\n"
                    f"Ustozni tizimga ro'yxatga olish jarayoni boshlandi. Quyida ustoz ma'lumotlarini kiriting: {TG_EMOJIS['WRITE']}"
                ),
                parse_mode=ParseMode.HTML
            )

            cancel_kb = ReplyKeyboardMarkup(
                [[KeyboardButton(text="Bekor qilish", icon_custom_emoji_id=TG_ICONS["CANCEL"])]],
                resize_keyboard=True,
                one_time_keyboard=True
            )
            prompt = (
                f"{TG_EMOJIS['NERD']} <b>YANGI USTOZNI RO'YXATGA OLISH (1/4):</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"<b>Telegram ID:</b> <code>{target_id}</code>\n"
            )
            if s_name:
                prompt += f"Telegramdagi nomi: <b>{html.escape(s_name)}</b>\n\n"
                prompt += f"1. Ustozning <b>Ism va Familiyasini</b> kiriting:\n<i>(Masalan: <code>{html.escape(s_name)}</code> yoki o'zingiz istagan to'liq ism)</i>"
            else:
                prompt += "\n1. Ustozning <b>Ism va Familiyasini</b> kiriting:\n<i>(Masalan: <code>Zuhra Abdullayeva</code>)</i>"

            await app.bot.send_message(
                chat_id=user_id,
                text=prompt,
                reply_markup=cancel_kb,
                parse_mode=ParseMode.HTML
            )
            await app.shutdown()
            return

        elif data.startswith("auth_reject:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            target_id = data.split(":")[1]
            reqs = load_auth_requests()
            req_info = reqs.pop(str(target_id), {})
            save_auth_request(int(target_id), {})
            t_name = req_info.get("name", "Foydalanuvchi")
            try:
                await query.answer("So'rov rad etildi!")
            except Exception:
                pass
            await query.edit_message_text(
                text=(
                    f"{TG_EMOJIS['FORBIDDEN']} <b>KIRISH SO'ROVI RAD ETILDI</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                    f"<b>Mijoz:</b> {html.escape(t_name)}\n"
                    f"<b>Telegram ID:</b> <code>{target_id}</code>\n\n"
                    f"Ushbu foydalanuvchining so'rovi rad etildi."
                ),
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])]
                ]),
                parse_mode=ParseMode.HTML
            )
            try:
                await app.bot.send_message(
                    chat_id=int(target_id),
                    text=(
                        f"{TG_EMOJIS['FORBIDDEN']} <b>KIRISH SO'ROVI RAD ETILDI</b>\n"
                        f"━━━━━━━━━━━━━━━━━━━━━\n"
                        f"Hurmatli {html.escape(t_name)}, administrator Sizning kirish huquqini tiklash so'rovingizni tasdiqlamadi.\n\n"
                        f"Batafsil ma'lumot olish uchun administrator bilan bog'lanishingiz mumkin: @{ADMIN_USERNAME} {TG_EMOJIS['PHONE']}"
                    ),
                    parse_mode=ParseMode.HTML
                )
            except Exception as ex:
                logger.warning(f"Could not send rejection to {target_id}: {ex}")
            await app.shutdown()
            return

        elif data.startswith("wiz_d:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            days = int(data.split(":")[1])
            wiz = load_wizard_state(user_id)
            if not wiz:
                await query.answer("Sessiya muddati tugagan. Qaytadan /qosh buyrug'ini bering.", show_alert=True)
                await app.shutdown()
                return
            today = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
            exp_date = (today + timedelta(days=days)).strftime("%Y-%m-%d")
            wiz["days"] = days
            wiz["expires_at"] = exp_date
            wiz["step"] = "CONFIRM"
            save_wizard_state(user_id, wiz)

            confirm_kb = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("Tasdiqlash va Saqlash", callback_data="wiz_confirm", icon_custom_emoji_id=TG_ICONS["CHECK"], style="success"),
                    InlineKeyboardButton("Bekor qilish", callback_data="wiz_cancel", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")
                ]
            ])
            card = (
                f"{TG_EMOJIS['CARD']} <b>YANGI USTOZ KARTASI:</b> {TG_EMOJIS['NERD']}\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"{TG_EMOJIS['NERD']} <b>Ustoz:</b> {html.escape(wiz.get('name', ''))}\n"
                f"<b>Telegram ID:</b> <code>{wiz.get('target_id')}</code>\n"
                f"{TG_EMOJIS['HOME']} <b>Sinf:</b> <b>{html.escape(wiz.get('class', ''))}</b> ({wiz.get('students_count')} o'quvchi)\n"
                f"{TG_EMOJIS['TIMER']} <b>Obuna:</b> <b>{exp_date}</b> ({days} kun)\n"
                f"<b>Holati:</b> Faol {TG_EMOJIS['STRONG']}\n\n"
                f"Barcha ma'lumotlar to'g'rimi? {TG_EMOJIS['QUESTION']}"
            )
            await query.edit_message_text(card, reply_markup=confirm_kb, parse_mode=ParseMode.HTML)

        elif data == "wiz_confirm":
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            wiz = load_wizard_state(user_id)
            if not wiz or "target_id" not in wiz:
                await query.answer("Sessiya muddati tugagan. Qaytadan /qosh buyrug'ini bering.", show_alert=True)
                await app.shutdown()
                return
            target_id = str(wiz.get("target_id"))
            t_name = wiz.get("name")
            t_class = wiz.get("class")
            t_count = wiz.get("students_count", 0)
            exp_date = wiz.get("expires_at")
            days = wiz.get("days", 30)

            teachers = load_teachers()
            teachers[target_id] = {
                "name": t_name,
                "class": t_class,
                "students_count": t_count,
                "expires_at": exp_date,
                "status": "active"
            }
            save_teachers_locally(teachers)
            sync_file_to_github("teachers.json", teachers, f"feat(billing): add teacher {t_name} ({t_class})")
            clear_wizard_state(user_id)
            save_auth_request(int(target_id), {})

            success_card = (
                f"{TG_EMOJIS['PARTY']} <b>Yangi ustoz muvaffaqiyatli saqlandi va ulandi!</b> {TG_EMOJIS['CLAP']}\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"<b>Ustoz:</b> {html.escape(t_name)}\n"
                f"<b>Telegram ID:</b> <code>{target_id}</code>\n"
                f"{TG_EMOJIS['HOME']} <b>Sinf:</b> {html.escape(t_class)} ({t_count} o'quvchi)\n"
                f"{TG_EMOJIS['TIMER']} <b>Obuna muddati:</b> {exp_date} ({days} kun)\n"
                f"<b>Holati:</b> Faol {TG_EMOJIS['STRONG']} (monitoringga kiritildi)"
            )
            await query.edit_message_text(success_card, reply_markup=get_back_keyboard(), parse_mode=ParseMode.HTML)

            try:
                await app.bot.send_message(
                    chat_id=user_id,
                    text=f"{TG_EMOJIS['CHECK_ANIM']} Yangi ustoz muvaffaqiyatli ro'yxatga olindi!",
                    reply_markup=ReplyKeyboardRemove(),
                    parse_mode=ParseMode.HTML
                )
            except Exception:
                pass

            try:
                await app.bot.send_message(
                    chat_id=int(target_id),
                    text=(
                        f"{TG_EMOJIS['PARTY']} <b>Assalomu alaykum, {html.escape(t_name)} ustoz!</b> {TG_EMOJIS['WAVE']}\n"
                        f"━━━━━━━━━━━━━━━━━━━━━\n"
                        f"Sizning <b>{html.escape(t_class)}</b> sinfingiz uchun AvtoEmaktab monitoring xizmati muvaffaqiyatli faollashtirildi! {TG_EMOJIS['STRONG']}\n\n"
                        f"{TG_EMOJIS['TIMER']} <b>Amal qilish muddati:</b> {exp_date} gacha ({days} kun)\n"
                        f"{TG_EMOJIS['GRAD']} <b>O'quvchilar soni:</b> {t_count} ta\n\n"
                        f"O'z hisobingiz va monitoring holatini ko'rish uchun quyidagi tugmani bosing yoki /kabinet buyrug'ini yuboring: {TG_EMOJIS['NERD']}"
                    ),
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("Shaxsiy Kabinet", callback_data="btn_cabinet", icon_custom_emoji_id=TG_ICONS["CABINET"])],
                        [InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])]
                    ]),
                    parse_mode=ParseMode.HTML
                )
            except Exception as ex:
                logger.warning(f"Could not notify teacher {target_id}: {ex}")

        elif data == "btn_add_student":
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            teachers = load_teachers()
            if not teachers:
                await query.answer("Avval kamida bitta ustoz ro'yxatdan o'tgan bo'lishi kerak!", show_alert=True)
                await app.shutdown()
                return
            save_wizard_state(user_id, {"step": "STU_WAIT_LOGIN"})
            cancel_kb = InlineKeyboardMarkup([[InlineKeyboardButton("Bekor qilish", callback_data="wiz_cancel", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")]])
            await query.message.reply_text(
                f"{TG_EMOJIS['GRAD']} <b>Yangi o'quvchi qo'shish ustaxonasi:</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━\n"
                "1. <b>O'quvchining eMaktab loginini kiriting:</b>\n"
                "<i>(Masalan: <code>azizbek_rustamov</code>)</i>",
                reply_markup=cancel_kb,
                parse_mode=ParseMode.HTML
            )
            await query.answer()

        elif data == "btn_admin_students":
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            students = load_students()
            by_sinf = {}
            for s in students:
                sf = s.get("sinf", "Boshqa")
                by_sinf[sf] = by_sinf.get(sf, 0) + 1
            lines = [
                f"{TG_EMOJIS['GRAD']} <b>TIZIMDAGI O'QUVCHILAR RO'YXATI:</b>",
                "━━━━━━━━━━━━━━━━━━━━━",
                f"{TG_EMOJIS['CHART']} <b>Jami o'quvchilar:</b> <b>{len(students)} ta</b>\n",
                "<i>O'quvchilarni ko'rish va tahrirlash uchun sinfni tanlang:</i>"
            ]
            cls_btns = []
            for sf, cnt in sorted(by_sinf.items()):
                cls_btns.append([InlineKeyboardButton(f"{sf} sinfi ({cnt} ta o'quvchi)", callback_data=f"stu_cls:{sf}:0", icon_custom_emoji_id=TG_ICONS["STUDENTS"])])
            cls_btns.append([InlineKeyboardButton("Yangi O'quvchi Qo'shish", callback_data="btn_add_student", icon_custom_emoji_id=TG_ICONS["ADD_STUDENT"], style="success")])
            cls_btns.append([InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])])
            await query.edit_message_text(
                text="\n".join(lines),
                reply_markup=InlineKeyboardMarkup(cls_btns),
                parse_mode=ParseMode.HTML
            )

        elif data.startswith("stu_cls:"):
            parts = data.split(":")
            sinf = parts[1]
            page = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
            teachers = load_teachers()
            uid_str = str(user_id)
            if user_id != ROOT_ID:
                if uid_str not in teachers or teachers[uid_str].get("class", "").upper() != sinf.upper():
                    await query.answer("Ruxsat yo'q!", show_alert=True)
                    await app.shutdown()
                    return
            students = load_students()
            class_students = [s for s in students if s.get("sinf", "").upper() == sinf.upper()]
            class_students.sort(key=lambda x: str(x.get("login", "")).lower())
            PAGE_SIZE = 8
            total_count = len(class_students)
            total_pages = max(1, (total_count + PAGE_SIZE - 1) // PAGE_SIZE)
            page = max(0, min(page, total_pages - 1))
            start_idx = page * PAGE_SIZE
            end_idx = start_idx + PAGE_SIZE
            page_items = class_students[start_idx:end_idx]

            lines = [
                f"{TG_EMOJIS['GRAD']} <b>{html.escape(sinf)} SINFI O'QUVCHILARI:</b>",
                "━━━━━━━━━━━━━━━━━━━━━",
                f"{TG_EMOJIS['CHART']} <b>Jami o'quvchilar:</b> {total_count} ta",
                f"{TG_EMOJIS['SEARCH']} <b>Sahifa:</b> {page + 1} / {total_pages}\n",
                "<i>Tahrirlash yoki ko'rish uchun o'quvchini bosing:</i>"
            ]
            stu_btns = []
            row = []
            for s in page_items:
                s_log = str(s.get("login", ""))
                disp = s_log if len(s_log) <= 14 else s_log[:12] + ".."
                row.append(InlineKeyboardButton(f"{disp}", callback_data=f"stu_v:{s_log}"))
                if len(row) == 2:
                    stu_btns.append(row)
                    row = []
            if row:
                stu_btns.append(row)

            nav_row = []
            if page > 0:
                nav_row.append(InlineKeyboardButton("◀️ Oldingi", callback_data=f"stu_cls:{sinf}:{page - 1}"))
            nav_row.append(InlineKeyboardButton(f"📄 {page + 1}/{total_pages}", callback_data=f"stu_cls:{sinf}:{page}"))
            if page < total_pages - 1:
                nav_row.append(InlineKeyboardButton("Keyingi ▶️", callback_data=f"stu_cls:{sinf}:{page + 1}"))
            if len(nav_row) > 1:
                stu_btns.append(nav_row)

            back_cb = "btn_admin_students" if user_id == ROOT_ID else "btn_cabinet"
            stu_btns.append([
                InlineKeyboardButton("Orqaga", callback_data=back_cb, icon_custom_emoji_id=TG_ICONS["BACK"]),
                InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])
            ])
            await query.edit_message_text(
                text="\n".join(lines),
                reply_markup=InlineKeyboardMarkup(stu_btns),
                parse_mode=ParseMode.HTML
            )

        elif data.startswith("stu_v:"):
            target_login = data.split(":", 1)[1]
            students = load_students()
            student = next((s for s in students if s.get("login") == target_login), None)
            if not student:
                await query.answer("O'quvchi topilmadi!", show_alert=True)
                await app.shutdown()
                return
            sinf = student.get("sinf", "")
            teachers = load_teachers()
            uid_str = str(user_id)
            if user_id != ROOT_ID:
                if uid_str not in teachers or teachers[uid_str].get("class", "").upper() != sinf.upper():
                    await query.answer("Ruxsat yo'q!", show_alert=True)
                    await app.shutdown()
                    return
            text = (
                f"{TG_EMOJIS['GRAD']} <b>O'QUVCHI KARTASI:</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"{TG_EMOJIS['NERD']} <b>Login:</b> <code>{html.escape(student.get('login', ''))}</code>\n"
                f"{TG_EMOJIS['UNLOCK']} <b>Parol:</b> <tg-spoiler>{html.escape(student.get('password', ''))}</tg-spoiler>\n"
                f"{TG_EMOJIS['HOME']} <b>Sinf:</b> <b>{html.escape(sinf)}</b>\n"
                f"{TG_EMOJIS['TEACHER']} <b>Ustoz:</b> <a href=\"tg://user?id={student.get('chat_id', '')}\"><b>{html.escape(student.get('teacher_name', ''))}</b></a> (<code>{student.get('chat_id', '')}</code>)\n"
                f"{TG_EMOJIS['TIMER']} <b>Qo'shilgan sana:</b> {html.escape(student.get('added_at', 'Aniqlanmagan'))}\n\n"
                f"<i>Quyidagi tugmalar orqali ma'lumotlarni tahrirlashingiz mumkin:</i>"
            )
            v_btns = [
                [
                    InlineKeyboardButton("Parolni o'zgartirish", callback_data=f"stu_ep:{target_login}", icon_custom_emoji_id=TG_ICONS["KEY"]),
                    InlineKeyboardButton("Logini o'zgartirish", callback_data=f"stu_el:{target_login}", icon_custom_emoji_id=TG_ICONS["WRITE"])
                ]
            ]
            if user_id == ROOT_ID:
                v_btns.append([
                    InlineKeyboardButton("Sinf / Ustozni o'zgartirish", callback_data=f"stu_es:{target_login}", icon_custom_emoji_id=TG_ICONS["SYNC"])
                ])
                v_btns.append([
                    InlineKeyboardButton("O'quvchini o'chirish", callback_data=f"stu_dq:{target_login}", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")
                ])
            v_btns.append([
                InlineKeyboardButton("Orqaga", callback_data=f"stu_cls:{sinf}:0", icon_custom_emoji_id=TG_ICONS["BACK"]),
                InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])
            ])
            await query.edit_message_text(
                text=text,
                reply_markup=InlineKeyboardMarkup(v_btns),
                parse_mode=ParseMode.HTML
            )

        elif data.startswith("stu_ep:"):
            target_login = data.split(":", 1)[1]
            students = load_students()
            student = next((s for s in students if s.get("login") == target_login), None)
            if not student:
                await query.answer("O'quvchi topilmadi!", show_alert=True)
                await app.shutdown()
                return
            sinf = student.get("sinf", "")
            save_wizard_state(user_id, {
                "step": "STU_EDIT_PWD",
                "login": target_login,
                "msg_id": query.message.message_id
            })
            text = (
                f"{TG_EMOJIS['KEY']} <b>PAROLNI O'ZGARTIRISH:</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"{TG_EMOJIS['NERD']} <b>O'quvchi:</b> <code>{html.escape(target_login)}</code> ({html.escape(sinf)})\n"
                f"{TG_EMOJIS['UNLOCK']} <b>Hozirgi parol:</b> <code>{html.escape(student.get('password', ''))}</code>\n\n"
                f"Yangi parolni xabar sifatida yozib yuboring:\n"
                f"<i>(Masalan: <code>yangi_parol123</code>)</i>"
            )
            cancel_kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("Bekor qilish", callback_data=f"stu_v:{target_login}", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")]
            ])
            await query.edit_message_text(text=text, reply_markup=cancel_kb, parse_mode=ParseMode.HTML)

        elif data.startswith("stu_el:"):
            target_login = data.split(":", 1)[1]
            students = load_students()
            student = next((s for s in students if s.get("login") == target_login), None)
            if not student:
                await query.answer("O'quvchi topilmadi!", show_alert=True)
                await app.shutdown()
                return
            sinf = student.get("sinf", "")
            save_wizard_state(user_id, {
                "step": "STU_EDIT_LOGIN",
                "login": target_login,
                "msg_id": query.message.message_id
            })
            text = (
                f"{TG_EMOJIS['WRITE']} <b>LOGINNI O'ZGARTIRISH:</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"{TG_EMOJIS['NERD']} <b>Hozirgi login:</b> <code>{html.escape(target_login)}</code> ({html.escape(sinf)})\n\n"
                f"Yangi eMaktab loginini xabar sifatida yozib yuboring:\n"
                f"<i>(Bo'sh joylarsiz, masalan: <code>yangi_login12</code>)</i>"
            )
            cancel_kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("Bekor qilish", callback_data=f"stu_v:{target_login}", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")]
            ])
            await query.edit_message_text(text=text, reply_markup=cancel_kb, parse_mode=ParseMode.HTML)

        elif data.startswith("stu_es:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            target_login = data.split(":", 1)[1]
            students = load_students()
            student = next((s for s in students if s.get("login") == target_login), None)
            if not student:
                await query.answer("O'quvchi topilmadi!", show_alert=True)
                await app.shutdown()
                return
            teachers = load_teachers()
            buttons = []
            for tid, t in teachers.items():
                t_name = t.get("name", "Ustoz")
                t_cls = t.get("class", "Sinf")
                buttons.append([InlineKeyboardButton(f"👩‍🏫 {t_name} ({t_cls})", callback_data=f"stu_mv:{target_login}:{tid}", icon_custom_emoji_id=TG_ICONS["TEACHERS"])])
            buttons.append([InlineKeyboardButton("Bekor qilish", callback_data=f"stu_v:{target_login}", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")])
            text = (
                f"{TG_EMOJIS['SYNC']} <b>SINF VA USTOZNI O'ZGARTIRISH:</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"<b>O'quvchi:</b> <code>{html.escape(target_login)}</code>\n"
                f"<b>Hozirgi sinfi:</b> {html.escape(student.get('sinf', ''))} (Ustoz: {html.escape(student.get('teacher_name', ''))})\n\n"
                f"Ushbu o'quvchini qaysi ustoz va sinfga o'tkazmoqchisiz? Tanlang:"
            )
            await query.edit_message_text(text=text, reply_markup=InlineKeyboardMarkup(buttons), parse_mode=ParseMode.HTML)

        elif data.startswith("stu_mv:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            parts = data.split(":")
            target_login = parts[1]
            new_tid = parts[2]
            teachers = load_teachers()
            new_t = teachers.get(new_tid)
            if not new_t:
                await query.answer("Ustoz topilmadi!", show_alert=True)
                await app.shutdown()
                return
            students = load_students()
            found_stu = None
            old_tid = None
            for s in students:
                if s.get("login") == target_login:
                    old_tid = str(s.get("chat_id", ""))
                    s["chat_id"] = int(new_tid)
                    s["sinf"] = new_t.get("class", "Aniqlanmagan")
                    s["teacher_name"] = new_t.get("name", "Ustoz")
                    found_stu = s
                    break
            if found_stu:
                save_students_locally(students)
                sync_file_to_github("students.json", students, f"chore(student): move {target_login} to {new_t.get('name')}")
                if old_tid and old_tid != new_tid and old_tid in teachers:
                    teachers[old_tid]["students_count"] = max(0, int(teachers[old_tid].get("students_count", 1)) - 1)
                    teachers[new_tid]["students_count"] = int(teachers[new_tid].get("students_count", 0)) + 1
                    save_teachers_locally(teachers)
                    sync_file_to_github("teachers.json", teachers, f"chore(teachers): update counts after moving {target_login}")
            await query.answer("O'quvchi yangi ustozga o'tkazildi!", show_alert=False)
            sinf = found_stu.get("sinf", "") if found_stu else ""
            text = (
                f"{TG_EMOJIS['CHECK']} <b>O'quvchi muvaffaqiyatli o'tkazildi!</b> {TG_EMOJIS['THUMB']}\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"{TG_EMOJIS['NERD']} <b>Login:</b> <code>{html.escape(target_login)}</code>\n"
                f"{TG_EMOJIS['UNLOCK']} <b>Parol:</b> <tg-spoiler>{html.escape(found_stu.get('password', '')) if found_stu else ''}</tg-spoiler>\n"
                f"{TG_EMOJIS['HOME']} <b>Yangi Sinf:</b> <b>{html.escape(sinf)}</b>\n"
                f"{TG_EMOJIS['TEACHER']} <b>Yangi Ustoz:</b> <b>{html.escape(found_stu.get('teacher_name', '')) if found_stu else ''}</b>\n\n"
                f"<i>Tizim va GitHub bilan real-time sinxronlandi.</i>"
            )
            v_btns = [
                [
                    InlineKeyboardButton("Parolni o'zgartirish", callback_data=f"stu_ep:{target_login}", icon_custom_emoji_id=TG_ICONS["KEY"]),
                    InlineKeyboardButton("Logini o'zgartirish", callback_data=f"stu_el:{target_login}", icon_custom_emoji_id=TG_ICONS["WRITE"])
                ],
                [
                    InlineKeyboardButton("Sinf / Ustozni o'zgartirish", callback_data=f"stu_es:{target_login}", icon_custom_emoji_id=TG_ICONS["SYNC"])
                ],
                [
                    InlineKeyboardButton("O'quvchini o'chirish", callback_data=f"stu_dq:{target_login}", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")
                ],
                [
                    InlineKeyboardButton("Orqaga", callback_data=f"stu_cls:{sinf}:0", icon_custom_emoji_id=TG_ICONS["BACK"]),
                    InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])
                ]
            ]
            await query.edit_message_text(text=text, reply_markup=InlineKeyboardMarkup(v_btns), parse_mode=ParseMode.HTML)

        elif data.startswith("stu_dq:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            target_login = data.split(":", 1)[1]
            students = load_students()
            student = next((s for s in students if s.get("login") == target_login), None)
            if not student:
                await query.answer("O'quvchi topilmadi!", show_alert=True)
                await app.shutdown()
                return
            sinf = student.get("sinf", "")
            text = (
                f"{TG_EMOJIS['ALERT']} <b>O'QUVCHINI O'CHIRISHNI TASDIQLAYSIZMI?</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"{TG_EMOJIS['NERD']} <b>Login:</b> <code>{html.escape(target_login)}</code>\n"
                f"{TG_EMOJIS['HOME']} <b>Sinf:</b> <b>{html.escape(sinf)}</b>\n"
                f"{TG_EMOJIS['TEACHER']} <b>Ustoz:</b> {html.escape(student.get('teacher_name', ''))}\n\n"
                f"{TG_EMOJIS['FORBIDDEN']} <i>Ushbu o'quvchi monitoring ro'yxatidan butunlay o'chiriladi!</i>"
            )
            d_btns = [
                [InlineKeyboardButton("Ha, butunlay o'chirilsin", callback_data=f"stu_dy:{target_login}", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")],
                [InlineKeyboardButton("Bekor qilish", callback_data=f"stu_v:{target_login}", icon_custom_emoji_id=TG_ICONS["BACK"])]
            ]
            await query.edit_message_text(text=text, reply_markup=InlineKeyboardMarkup(d_btns), parse_mode=ParseMode.HTML)

        elif data.startswith("stu_dy:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            target_login = data.split(":", 1)[1]
            students = load_students()
            student = next((s for s in students if s.get("login") == target_login), None)
            if not student:
                await query.answer("O'quvchi topilmadi!", show_alert=True)
                await app.shutdown()
                return
            sinf = student.get("sinf", "")
            t_id = str(student.get("chat_id", ""))
            students = [s for s in students if s.get("login") != target_login]
            save_students_locally(students)
            sync_file_to_github("students.json", students, f"chore(student): remove {target_login}")
            teachers = load_teachers()
            if t_id and t_id in teachers:
                teachers[t_id]["students_count"] = max(0, int(teachers[t_id].get("students_count", 1)) - 1)
                save_teachers_locally(teachers)
                sync_file_to_github("teachers.json", teachers, f"chore(teachers): decrement count after removing {target_login}")
            sess_f = os.path.join(os.path.dirname(__file__), "..", "sessions", f"{target_login}.json")
            if os.path.exists(sess_f):
                try:
                    os.remove(sess_f)
                except Exception:
                    pass
            text = (
                f"{TG_EMOJIS['CHECK']} <b>O'quvchi muvaffaqiyatli o'chirildi!</b> {TG_EMOJIS['THUMB']}\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"<b>Login:</b> <code>{html.escape(target_login)}</code>\n"
                f"<b>Sinf:</b> {html.escape(sinf)}\n\n"
                f"<i>Monitoring bazasi va GitHub bilan real-time yangilandi.</i>"
            )
            p_btns = [
                [InlineKeyboardButton(f"{sinf} sinfi o'quvchilari", callback_data=f"stu_cls:{sinf}:0", icon_custom_emoji_id=TG_ICONS["STUDENTS"])],
                [InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])]
            ]
            await query.edit_message_text(text=text, reply_markup=InlineKeyboardMarkup(p_btns), parse_mode=ParseMode.HTML)

        elif data.startswith("stu_t:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            wiz = load_wizard_state(user_id)
            if not wiz or wiz.get("step") != "STU_WAIT_TEACHER" or not wiz.get("login") or not wiz.get("password"):
                await query.answer("Sessiya muddati tugagan. Qaytadan boshlang.", show_alert=True)
                await app.shutdown()
                return
            target_tid = data.split(":", 1)[1]
            teachers = load_teachers()
            target_teacher = teachers.get(target_tid)
            if not target_teacher:
                await query.answer("Tanlangan ustoz topilmadi!", show_alert=True)
                await app.shutdown()
                return

            login = wiz["login"]
            password = wiz["password"]
            sinf = target_teacher.get("class", "9-B")
            teacher_name = target_teacher.get("name", "Ustoz")

            students = load_students()
            existing = False
            for s in students:
                if s.get("login") == login:
                    s["password"] = password
                    s["chat_id"] = int(target_tid)
                    s["sinf"] = sinf
                    s["teacher_name"] = teacher_name
                    existing = True
                    break
            if not existing:
                students.append({
                    "login": login,
                    "password": password,
                    "chat_id": int(target_tid),
                    "sinf": sinf,
                    "teacher_name": teacher_name,
                    "added_at": datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).strftime("%Y-%m-%d")
                })
                target_teacher["students_count"] = int(target_teacher.get("students_count", 0)) + 1
                teachers[target_tid] = target_teacher
                save_teachers_locally(teachers)
                sync_file_to_github("teachers.json", teachers, f"chore(teachers): increment count for {teacher_name}")

            save_students_locally(students)
            sync_file_to_github("students.json", students, f"feat(student): add student {login} to {teacher_name}")
            append_student_to_excel(login, password, int(target_tid), sinf)
            clear_wizard_state(user_id)

            post_kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("Yana O'quvchi Qo'shish", callback_data="btn_add_student", icon_custom_emoji_id=TG_ICONS["ADD_STUDENT"], style="success")],
                [InlineKeyboardButton("O'quvchilar Ro'yxati", callback_data="btn_admin_students", icon_custom_emoji_id=TG_ICONS["STUDENTS"])],
                [InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])]
            ])

            res_msg = (
                f"{TG_EMOJIS['PARTY']} <b>Yangi o'quvchi muvaffaqiyatli qo'shildi!</b> {TG_EMOJIS['CLAP']}\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"{TG_EMOJIS['GRAD']} <b>Login:</b> <code>{login}</code>\n"
                f"{TG_EMOJIS['UNLOCK']} <b>Parol:</b> <code>{password}</code>\n"
                f"{TG_EMOJIS['HOME']} <b>Sinf:</b> <b>{sinf}</b>\n"
                f"{TG_EMOJIS['NERD']} <b>Biriktirilgan Ustoz:</b> <b>{teacher_name}</b> (<code>{target_tid}</code>)\n"
                f"{TG_EMOJIS['CHART']} <b>Sinfdagi jami o'quvchilar:</b> <b>{target_teacher.get('students_count')} ta</b>\n\n"
                f"<i>Tizim va GitHub bilan real-time sinxronlandi!</i> {TG_EMOJIS['THUMB']}"
            )
            await query.edit_message_text(res_msg, reply_markup=post_kb, parse_mode=ParseMode.HTML)

        elif data == "btn_msg_menu":
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            clear_wizard_state(user_id)
            teachers = load_teachers()
            t_count = len(teachers)
            kb = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("Aniq bir ustozga", callback_data="btn_msg_single", icon_custom_emoji_id=TG_ICONS["TARGET"]),
                    InlineKeyboardButton("Hammaga (Broadcast)", callback_data="btn_msg_all", icon_custom_emoji_id=TG_ICONS["BROADCAST"], style="primary")
                ],
                [InlineKeyboardButton("Tayyor shablonlar katalogi", callback_data="tpl_catalog", icon_custom_emoji_id=TG_ICONS["MSG_MENU"])],
                [InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])]
            ])
            text_menu = (
                f"{TG_EMOJIS['PARTY']} <b>Ustozlarga Xabar Yuborish Bo'limi:</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━\n"
                f"{TG_EMOJIS['NERD']} Tizimda jami <b>{t_count} nafar</b> ustoz ro'yxatdan o'tgan.\n\n"
                "Qaysi usulda xabar yubormoqchisiz?\n\n"
                "1. <b>Aniq bir ustozga</b> — Ro'yxatdan bitta ustozni tanlab shaxsiy xabar yuborish.\n"
                "2. <b>Hammaga (Broadcast)</b> — Barcha ulangan ustozlarga birdaniga umumiy e'lon/xabarnoma yuborish.\n"
                "3. <b>Tayyor shablonlar katalogi</b> — Telegram Premium emojili barcha tayyor xabarlarni ko'rish va yuborish."
            )
            await query.edit_message_text(text=text_menu, reply_markup=kb, parse_mode=ParseMode.HTML)

        elif data == "tpl_catalog":
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            buttons = []
            for tpl_key, tpl in MSG_TEMPLATES.items():
                buttons.append([InlineKeyboardButton(tpl["title"], callback_data=f"tpl_view:{tpl_key}:catalog:0", icon_custom_emoji_id=tpl.get("icon", TG_ICONS["MSG_MENU"]))])
            buttons.append([InlineKeyboardButton("Orqaga", callback_data="btn_msg_menu", icon_custom_emoji_id=TG_ICONS["BACK"])])
            text_catalog = (
                f"{TG_EMOJIS['BOOK']} <b>Tayyor Xabarnomalar Katalogi:</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━\n"
                "Matnini ko'rish (preview) va yuborish uchun shablonlardan birini tanlang:"
            )
            await query.edit_message_text(text=text_catalog, reply_markup=InlineKeyboardMarkup(buttons), parse_mode=ParseMode.HTML)

        elif data == "btn_msg_single":
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            teachers = load_teachers()
            if not teachers:
                await query.answer("Ustozlar ro'yxati bo'sh!", show_alert=True)
                await app.shutdown()
                return

            buttons = []
            for uid, t in teachers.items():
                t_name = t.get("name", "Ustoz")
                t_cls = t.get("class", "")
                buttons.append([InlineKeyboardButton(f"{t_name} ({t_cls})", callback_data=f"msg_to:{uid}", icon_custom_emoji_id=TG_ICONS["CABINET"])])
            buttons.append([InlineKeyboardButton("Orqaga", callback_data="btn_msg_menu", icon_custom_emoji_id=TG_ICONS["BACK"])])

            req_kb = ReplyKeyboardMarkup(
                [
                    [
                        KeyboardButton(
                            text="Ustozni kontaktlardan tanlash",
                            icon_custom_emoji_id=TG_ICONS["CABINET"],
                            request_users=KeyboardButtonRequestUsers(
                                request_id=2,
                                max_quantity=1,
                                request_name=True,
                                request_username=True
                            )
                        )
                    ],
                    [KeyboardButton(text="Bekor qilish", icon_custom_emoji_id=TG_ICONS["CANCEL"])]
                ],
                resize_keyboard=True,
                one_time_keyboard=True
            )
            save_wizard_state(user_id, {"step": "MSG_WAIT_TARGET"})
            await app.bot.send_message(
                chat_id=user_id,
                text=(
                    f"{TG_EMOJIS['TARGET']} <b>Xabar yuborish uchun ustozni tanlang:</b> {TG_EMOJIS['NERD']}\n"
                    "━━━━━━━━━━━━━━━━━━━━━\n"
                    "Quyidagi ro'yxatdan ustozni tanlang, «Ustozni kontaktlardan tanlash» tugmasi orqali tanlang yoki uning Telegram ID raqamini yozing:"
                ),
                reply_markup=req_kb,
                parse_mode=ParseMode.HTML
            )
            await query.edit_message_text(
                text=f"{TG_EMOJIS['NERD']} <b>Ro'yxatdagi ustozlar:</b>",
                reply_markup=InlineKeyboardMarkup(buttons),
                parse_mode=ParseMode.HTML
            )

        elif data.startswith("msg_to:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            target_uid = data.split(":", 1)[1]
            teachers = load_teachers()
            t = teachers.get(target_uid, {})
            target_name = t.get("name", "Ustoz")
            target_cls = t.get("class", "")

            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("Tayyor shablon tanlash", callback_data=f"tpl_menu:single:{target_uid}", icon_custom_emoji_id=TG_ICONS["MSG_MENU"], style="primary")],
                [InlineKeyboardButton("O'zim xabar yozaman", callback_data=f"tpl_custom:single:{target_uid}", icon_custom_emoji_id=TG_ICONS["CONTACT"])],
                [InlineKeyboardButton("Orqaga", callback_data="btn_msg_single", icon_custom_emoji_id=TG_ICONS["BACK"])]
            ])
            text_target = (
                f"{TG_EMOJIS['TARGET']} <b>Tanlangan ustoz:</b> {target_name}" + (f" ({target_cls})" if target_cls else "") + f"\n"
                f"<b>Telegram ID:</b> <code>{target_uid}</code>\n"
                "━━━━━━━━━━━━━━━━━━━━━\n"
                "Ushbu ustozga qanday usulda xabar yubormoqchisiz?\n\n"
                "1. <b>Tayyor shablon tanlash</b> — Telegram Premium emojili tayyor matnlar (oldindan to'liq ko'rib chiqasiz).\n"
                "2. <b>O'zim xabar yozaman</b> — O'zingiz matn, rasm, video yoki fayl yuborishingiz mumkin."
            )
            await query.edit_message_text(text=text_target, reply_markup=kb, parse_mode=ParseMode.HTML)

        elif data == "btn_msg_all":
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            teachers = load_teachers()
            t_count = len(teachers)
            if t_count == 0:
                await query.answer("Ustozlar ro'yxati bo'sh!", show_alert=True)
                await app.shutdown()
                return
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("Tayyor shablon tanlash", callback_data="tpl_menu:all:0", icon_custom_emoji_id=TG_ICONS["MSG_MENU"], style="primary")],
                [InlineKeyboardButton("O'zim xabar yozaman", callback_data="tpl_custom:all:0", icon_custom_emoji_id=TG_ICONS["CONTACT"])],
                [InlineKeyboardButton("Orqaga", callback_data="btn_msg_menu", icon_custom_emoji_id=TG_ICONS["BACK"])]
            ])
            text_all = (
                f"{TG_EMOJIS['PARTY']} <b>Barcha ustozlarga xabar yuborish (Broadcast):</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━\n"
                f"{TG_EMOJIS['NERD']} Ro'yxatda jami <b>{t_count} nafar</b> ustoz mavjud.\n\n"
                "Barcha ustozlarga qanday usulda xabar yetkazmoqchisiz?\n\n"
                "1. <b>Tayyor shablon tanlash</b> — Telegram Premium emojili tayyor xabarnomalar (har bir ustozga o'z ismi va sinfi bilan boradi).\n"
                "2. <b>O'zim xabar yozaman</b> — Matn, rasm, video yoki fayl yuborish."
            )
            await query.edit_message_text(text=text_all, reply_markup=kb, parse_mode=ParseMode.HTML)

        elif data.startswith("tpl_menu:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            parts = data.split(":")
            target_type = parts[1]
            target_id = parts[2]
            teachers = load_teachers()
            if target_type == "single":
                t = teachers.get(target_id, {})
                t_name = t.get("name", "Ustoz")
                t_cls = t.get("class", "")
                header = f"{TG_EMOJIS['NERD']} <b>Qabul qiluvchi:</b> {t_name}" + (f" ({t_cls})" if t_cls else "") + f" (<code>{target_id}</code>)\n"
                back_cb = f"msg_to:{target_id}"
            else:
                header = f"{TG_EMOJIS['BROADCAST']} <b>Qabul qiluvchilar:</b> Barcha ustozlar ({len(teachers)} nafar)\n"
                back_cb = "btn_msg_all"

            buttons = []
            for tpl_key, tpl in MSG_TEMPLATES.items():
                buttons.append([InlineKeyboardButton(tpl["title"], callback_data=f"tpl_view:{tpl_key}:{target_type}:{target_id}", icon_custom_emoji_id=tpl.get("icon", TG_ICONS["MSG_MENU"]))])
            buttons.append([InlineKeyboardButton("O'zim yozaman", callback_data=f"tpl_custom:{target_type}:{target_id}", icon_custom_emoji_id=TG_ICONS["CONTACT"])])
            buttons.append([InlineKeyboardButton("Orqaga", callback_data=back_cb, icon_custom_emoji_id=TG_ICONS["BACK"])])

            text_tpl = (
                f"{TG_EMOJIS['BOOK']} <b>Tayyor Xabar Shablonini Tanlang:</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━\n"
                f"{header}\n"
                "<i>Kerakli shablon ustiga bosing, avval matnini to'liq ko'rasiz va keyin tasdiqlaysiz:</i>"
            )
            await query.edit_message_text(text=text_tpl, reply_markup=InlineKeyboardMarkup(buttons), parse_mode=ParseMode.HTML)

        elif data.startswith("tpl_view:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            parts = data.split(":")
            tpl_key = parts[1]
            target_type = parts[2]
            target_id = parts[3]
            tpl = MSG_TEMPLATES.get(tpl_key)
            if not tpl:
                await query.answer("Shablon topilmadi!", show_alert=True)
                await app.shutdown()
                return

            teachers = load_teachers()
            if target_type == "single":
                t = teachers.get(target_id, {})
                t_name = t.get("name", "Ustoz")
                t_cls = t.get("class", "")
                rendered_text = get_template_text(tpl_key, t_name, t_cls)
                header = (
                    f"{TG_EMOJIS['TARGET']} <b>Qabul qiluvchi:</b> {t_name}" + (f" ({t_cls})" if t_cls else "") + f"\n"
                    f"<b>Telegram ID:</b> <code>{target_id}</code>"
                )
                action_buttons = [
                    [InlineKeyboardButton("Yuborish", callback_data=f"tpl_send:{tpl_key}:{target_type}:{target_id}", icon_custom_emoji_id=TG_ICONS["CHECK"], style="success")],
                    [InlineKeyboardButton("Boshqa shablon", callback_data=f"tpl_menu:{target_type}:{target_id}", icon_custom_emoji_id=TG_ICONS["TEACHERS"])],
                    [InlineKeyboardButton("Bekor qilish", callback_data="wiz_cancel", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")]
                ]
            elif target_type == "all":
                rendered_text = get_template_text(tpl_key, "[Ustoz Ismi]", "[Sinf]")
                header = (
                    f"{TG_EMOJIS['BROADCAST']} <b>Qabul qiluvchilar:</b> Barcha ustozlar ({len(teachers)} nafar)\n"
                    "<i>(Har bir ustozga o'zining ismi va sinfi avtomatik qo'yiladi)</i>"
                )
                action_buttons = [
                    [InlineKeyboardButton("Barchaga yuborish", callback_data=f"tpl_send:{tpl_key}:{target_type}:{target_id}", icon_custom_emoji_id=TG_ICONS["CHECK"], style="success")],
                    [InlineKeyboardButton("Boshqa shablon", callback_data=f"tpl_menu:{target_type}:{target_id}", icon_custom_emoji_id=TG_ICONS["TEACHERS"])],
                    [InlineKeyboardButton("Bekor qilish", callback_data="wiz_cancel", icon_custom_emoji_id=TG_ICONS["CANCEL"], style="danger")]
                ]
            else:
                rendered_text = get_template_text(tpl_key, "[Ustoz Ismi]", "[Sinf]")
                header = (
                    f"{TG_EMOJIS['BOOK']} <b>Katalog namoyishi (Demo):</b>\n"
                    "<i>(Ushbu shablonni istalgan ustozga yoki barchaga yuborishingiz mumkin)</i>"
                )
                action_buttons = [
                    [InlineKeyboardButton("Barcha ustozlarga yuborish", callback_data=f"tpl_view:{tpl_key}:all:0", icon_custom_emoji_id=TG_ICONS["BROADCAST"], style="primary")],
                    [InlineKeyboardButton("Bitta ustozni tanlash", callback_data=f"tpl_pick_teacher:{tpl_key}", icon_custom_emoji_id=TG_ICONS["CABINET"])],
                    [InlineKeyboardButton("Katalogga qaytish", callback_data="tpl_catalog", icon_custom_emoji_id=TG_ICONS["BACK"])]
                ]

            preview_note = ""
            if tpl_key == "oferta_request":
                preview_note = (
                    f"\n━━━━━━━━━━━━━━━━━━━━━\n"
                    f"{TG_EMOJIS['PIN']} <b>Xabarga biriktirilgan tugmalar:</b>\n"
                    f"• <b>[Ofertani Qabul Qilaman va Roziman]</b>\n"
                    f"• <b>[Saytda Ofertani O'qish]</b> | <b>[Asosiy Menyu]</b>\n"
                )

            preview_text = (
                f"{TG_EMOJIS['DESK_IOS']} <b>XABAR SHABLONI KO'RINIShI (PREVIEW):</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━\n"
                f"{header}\n"
                f"<b>Shablon nomi:</b> {tpl['title']}\n"
                "━━━━━━━━━━━━━━━━━━━━━\n\n"
                f"{rendered_text}\n"
                f"{preview_note}"
                "━━━━━━━━━━━━━━━━━━━━━\n"
                "<i>Matnni tekshirib chiqing va quyidagi amallardan birini tanlang:</i>"
            )
            await query.edit_message_text(text=preview_text, reply_markup=InlineKeyboardMarkup(action_buttons), parse_mode=ParseMode.HTML)

        elif data.startswith("tpl_pick_teacher:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            tpl_key = data.split(":", 1)[1]
            teachers = load_teachers()
            buttons = []
            for uid, t in teachers.items():
                t_name = t.get("name", "Ustoz")
                t_cls = t.get("class", "")
                buttons.append([InlineKeyboardButton(f"{t_name} ({t_cls})", callback_data=f"tpl_view:{tpl_key}:single:{uid}", icon_custom_emoji_id=TG_ICONS["CABINET"])])
            buttons.append([InlineKeyboardButton("Orqaga", callback_data=f"tpl_view:{tpl_key}:catalog:0", icon_custom_emoji_id=TG_ICONS["BACK"])])
            await query.edit_message_text(
                text=f"{TG_EMOJIS['TARGET']} <b>Ushbu shablonni qaysi ustozga yubormoqchisiz?</b>",
                reply_markup=InlineKeyboardMarkup(buttons),
                parse_mode=ParseMode.HTML
            )

        elif data.startswith("tpl_send:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            parts = data.split(":")
            tpl_key = parts[1]
            target_type = parts[2]
            target_id = parts[3]
            tpl = MSG_TEMPLATES.get(tpl_key)
            if not tpl:
                await query.answer("Shablon topilmadi!", show_alert=True)
                await app.shutdown()
                return

            teachers = load_teachers()
            if target_type == "single":
                t = teachers.get(target_id, {})
                t_name = t.get("name", "Ustoz")
                t_cls = t.get("class", "")
                rendered_text = get_template_text(tpl_key, t_name, t_cls)
                tpl_markup = get_template_keyboard(tpl_key, int(target_id))
                delivered = False
                err_msg = ""
                try:
                    await app.bot.send_message(chat_id=int(target_id), text=rendered_text, reply_markup=tpl_markup, parse_mode=ParseMode.HTML)
                    delivered = True
                except Exception as e:
                    err_msg = str(e)
                    logger.error(f"Error sending template to {target_id}: {e}")

                if delivered:
                    res_text = (
                        f"{TG_EMOJIS['THUMB']} <b>Shablon xabari muvaffaqiyatli yetkazildi!</b> {TG_EMOJIS['CLAP']}\n"
                        "━━━━━━━━━━━━━━━━━━━━━\n"
                        f"{TG_EMOJIS['NERD']} <b>Qabul qiluvchi:</b> {t_name}" + (f" ({t_cls})" if t_cls else "") + f"\n"
                        f"<b>Telegram ID:</b> <code>{target_id}</code>\n"
                        f"<b>Yuborilgan shablon:</b> {tpl['title']}"
                    )
                else:
                    res_text = (
                        f"{TG_EMOJIS['FORBIDDEN']} <b>Xabar yetkazilmadi!</b>\n"
                        "━━━━━━━━━━━━━━━━━━━━━\n"
                        f"Sabab: {html.escape(err_msg)}\n"
                        "<i>(Foydalanuvchi botni bloklagan yoki ID noto'g'ri bo'lishi mumkin)</i>"
                    )

                clear_wizard_state(user_id)
                kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton("Ustozlarga Xabar Bo'limi", callback_data="btn_msg_menu", icon_custom_emoji_id=TG_ICONS["MSG_MENU"])],
                    [InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])]
                ])
                await query.edit_message_text(text=res_text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif target_type == "all":
                total_count = len(teachers)
                success_count = 0
                fail_count = 0
                failed_names = []

                status_msg = await app.bot.send_message(
                    chat_id=user_id,
                    text=f"{TG_EMOJIS['TIMER']} <b>Shablon xabari barcha ustozlarga yuborilmoqda...</b> (0/{total_count})",
                    parse_mode=ParseMode.HTML
                )

                for uid_str, t_info in teachers.items():
                    try:
                        t_uid = int(uid_str)
                        t_name = t_info.get("name", "Ustoz")
                        t_cls = t_info.get("class", "")
                        personalized_text = get_template_text(tpl_key, t_name, t_cls)
                        tpl_markup = get_template_keyboard(tpl_key, t_uid)
                        await app.bot.send_message(chat_id=t_uid, text=personalized_text, reply_markup=tpl_markup, parse_mode=ParseMode.HTML)
                        success_count += 1
                    except Exception as e:
                        fail_count += 1
                        failed_names.append(t_info.get("name", uid_str))
                        logger.warning(f"Broadcast template failed for {uid_str}: {e}")

                try:
                    await status_msg.delete()
                except Exception:
                    pass

                res_text = (
                    f"{TG_EMOJIS['CHART']} <b>Broadcast xabarnoma muvaffaqiyatli yakunlandi!</b> {TG_EMOJIS['CLAP']}\n"
                    "━━━━━━━━━━━━━━━━━━━━━\n"
                    f"<b>Yuborilgan shablon:</b> {tpl['title']}\n"
                    f"{TG_EMOJIS['THUMB']} <b>Yetkazildi:</b> {success_count} ta ustozga\n"
                    f"{TG_EMOJIS['FORBIDDEN']} <b>Yetkazilmadi:</b> {fail_count} ta ustozga\n"
                    f"{TG_EMOJIS['NERD']} <b>Jami ustozlar:</b> {total_count} nafar\n"
                )
                if failed_names:
                    res_text += "\n<i>Yetkazilmaganlar: " + html.escape(", ".join(failed_names[:5])) + "</i>"

                clear_wizard_state(user_id)
                kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton("Ustozlarga Xabar Bo'limi", callback_data="btn_msg_menu", icon_custom_emoji_id=TG_ICONS["MSG_MENU"])],
                    [InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=TG_ICONS["BACK"])]
                ])
                await query.edit_message_text(text=res_text, reply_markup=kb, parse_mode=ParseMode.HTML)

        elif data.startswith("tpl_custom:"):
            if user_id != ROOT_ID:
                await query.answer("Ruxsat yo'q!", show_alert=True)
                await app.shutdown()
                return
            parts = data.split(":")
            target_type = parts[1]
            target_id = parts[2]
            if target_type == "single":
                teachers = load_teachers()
                t = teachers.get(target_id, {})
                target_name = t.get("name", "Ustoz")
                target_cls = t.get("class", "")
                save_wizard_state(user_id, {
                    "step": "MSG_WAIT_TEXT_SINGLE",
                    "target_uid": target_id,
                    "target_name": target_name,
                    "target_class": target_cls
                })
                cancel_kb = ReplyKeyboardMarkup(
                    [[KeyboardButton(text="Bekor qilish", icon_custom_emoji_id=TG_ICONS["CANCEL"])]],
                    resize_keyboard=True,
                    one_time_keyboard=True
                )
                await app.bot.send_message(
                    chat_id=user_id,
                    text=(
                        f"{TG_EMOJIS['TARGET']} <b>Tanlangan ustoz:</b> {target_name}" + (f" ({target_cls})" if target_cls else "") + f"\n"
                        f"<b>Telegram ID:</b> <code>{target_id}</code>\n"
                        "━━━━━━━━━━━━━━━━━━━━━\n"
                        f"Ushbu ustozga yubormoqchi bo'lgan <b>xabaringizni yuboring</b> (matn, rasm, video yoki fayl): {TG_EMOJIS['WRITE']}\n\n"
                        "<i>(Bekor qilish uchun «Bekor qilish» yoki /cancel deb yozing)</i>"
                    ),
                    reply_markup=cancel_kb,
                    parse_mode=ParseMode.HTML
                )
                await query.answer()
            elif target_type == "all":
                teachers = load_teachers()
                t_count = len(teachers)
                save_wizard_state(user_id, {"step": "MSG_WAIT_TEXT_ALL"})
                cancel_kb = ReplyKeyboardMarkup(
                    [[KeyboardButton(text="Bekor qilish", icon_custom_emoji_id=TG_ICONS["CANCEL"])]],
                    resize_keyboard=True,
                    one_time_keyboard=True
                )
                await app.bot.send_message(
                    chat_id=user_id,
                    text=(
                        f"{TG_EMOJIS['PARTY']} <b>Barcha ustozlarga xabar yuborish (Broadcast):</b>\n"
                        "━━━━━━━━━━━━━━━━━━━━━\n"
                        f"{TG_EMOJIS['NERD']} Ro'yxatda jami <b>{t_count} nafar</b> ustoz mavjud.\n\n"
                        "Barcha ustozlarga yetkazilishi kerak bo'lgan <b>xabaringizni yuboring</b> (matn, rasm, video yoki fayl):\n\n"
                        "<i>(Bekor qilish uchun «Bekor qilish» yoki /cancel deb yozing)</i>"
                    ),
                    reply_markup=cancel_kb,
                    parse_mode=ParseMode.HTML
                )
                await query.answer()

        elif data == "wiz_cancel":
            clear_wizard_state(user_id)
            await query.edit_message_text(f"{TG_EMOJIS['FORBIDDEN']} Bekor qilindi.", reply_markup=get_back_keyboard(), parse_mode=ParseMode.HTML)

    await app.shutdown()



class handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        logger.info(format % args)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-GitHub-PAT, X-Admin-Key, X-Telegram-Bot-Api-Secret-Token")
        self.end_headers()

    def do_GET(self):
        raw_client_ip = self.headers.get("x-forwarded-for", "").split(",")[0].strip() or self.client_address[0]
        is_root = ("root_id=6291811673" in self.path or (ADMIN_API_KEY and f"key={ADMIN_API_KEY}" in self.path))

        query_fp = ""
        if "device_fp=" in self.path:
            try:
                parsed_qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                query_fp = parsed_qs.get("device_fp", [""])[0]
            except Exception:
                pass

        is_banned, rem, reason = is_target_banned(raw_client_ip, query_fp)

        # Brauzerlararo markaziy server ban holatini tekshirish so'rovi:
        if "action=check_ban_status" in self.path:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            target_ban_ts = ACTIVE_IP_BANS.get(raw_client_ip) or ACTIVE_FP_BANS.get(query_fp, 0)
            dalil_id = "DALIL-BAN"
            bans_data = load_active_bans()
            if raw_client_ip in bans_data.get("ips", {}):
                dalil_id = bans_data["ips"][raw_client_ip].get("dalil_id", "DALIL-BAN")
            self.wfile.write(json.dumps({
                "ok": True,
                "banned": bool(is_banned),
                "remaining_seconds": rem if is_banned else 0,
                "banned_until": int(target_ban_ts * 1000) if target_ban_ts else (int((time.time() + rem) * 1000) if is_banned else 0),
                "ip": raw_client_ip,
                "dalil_id": dalil_id,
                "reason": reason
            }).encode())
            return

        # 15 daqiqalik IP & Qurilma barmoq izi (Anti-VPN) blokirovka tekshiruvi:
        if not is_root and is_banned:
            # Feature 3: Soxta Sekinlashtirish (Tarpit — DDoS / Bot Himoyasi):
            time.sleep(2.0)
            new_unban = add_target_penalty(raw_client_ip, query_fp, 60, "DALIL-GET-REATTEMPT")
            rem = int(new_unban - time.time())

            if "action=" not in self.path:
                self.send_response(302)
                self.send_header("Location", "/admin")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                return
            self.send_response(403)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({
                "ok": False,
                "error": f"Sizning IP yoki Qurilmangiz ({reason}) bloklangan! Qayta urinish sababli +1 daqiqa qo'shildi. Qolgan vaqt: {rem}s",
                "remaining_seconds": rem,
                "status": "IP_BANNED"
            }).encode())
            return

        # Har qanday foydalanuvchi yoki brauzer /api/telegram ga kirsa (action so'rovsiz),
        # uni darhol /admin qo'rqituvchi ekraniga yo'naltiramiz:
        if "action=" not in self.path:
            redirect_html = (
                "<!DOCTYPE html><html><head>"
                "<meta charset='utf-8'>"
                "<meta http-equiv='refresh' content='0;url=/admin'>"
                "<script>window.location.replace('/admin');</script>"
                "</head><body style='background:#0d1117;color:#ff4757;text-align:center;padding:50px;font-family:sans-serif;'>"
                "<p>[XAVFSIZLIK]: Ruxsatsiz murojaat. /admin sahifasiga yo'naltirilmoqda...</p>"
                "<script>window.location.replace('/admin');</script>"
                "</body></html>"
            )
            self.send_response(302)
            self.send_header("Location", "/admin")
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(redirect_html.encode("utf-8"))
            return

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

        passed_pat = self.headers.get("X-GitHub-PAT", "")
        if "pat=" in self.path:
            parsed_qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "pat" in parsed_qs and parsed_qs["pat"]:
                passed_pat = parsed_qs["pat"][0]

        if "action=trigger_cron" in self.path:
            tashkent_tz = zoneinfo.ZoneInfo("Asia/Tashkent")
            now_dt = datetime.now(tashkent_tz)

            secret_key = os.getenv("CRON_TRIGGER_KEY", "AvtoEmaktab2026")
            if not (f"key={secret_key}" in self.path or "root_id=6291811673" in self.path):
                client_ip = self.headers.get("x-forwarded-for", "").split(",")[0].strip() or self.client_address[0]
                inc = record_security_incident(
                    0,
                    f"Cron-Intruder ({client_ip})",
                    self.headers.get("User-Agent", "unknown")[:30],
                    f"Invalid trigger_cron key: {self.path[:50]}",
                    "CRON_TRIGGER_ATTACK"
                )
                self.wfile.write(json.dumps({"ok": False, "error": f"Ruxsatsiz murojaat! Hodisa qayd etildi (#{inc['id']})"}).encode())
                return

            if config.is_curfew_time(now_dt):
                self.wfile.write(json.dumps({
                    "ok": False,
                    "error": "QAT'IY TUNGI TAQIQ (21:45 - 07:00) FAOL! Tungi soatlarda monitoring qilish taqiqlangan."
                }).encode())
                return

            sch_data = load_schedule()
            force_flag = "force=true" in self.path.lower()

            # Ta'til tekshiruvi (1 - chorak ta'tili va h.k.)
            is_vac, vac_info = config.check_vacation_mode(sch_data, now_dt)
            if is_vac and not force_flag:
                vac_name = vac_info.get("name", "Ta'til")
                start_d = vac_info.get("start_date", "")
                end_d = vac_info.get("end_date", "")
                self.wfile.write(json.dumps({
                    "ok": True,
                    "status": 200,
                    "skipped": True,
                    "vacation": True,
                    "message": f"Bugun {vac_name} ({start_d} dan {end_d} gacha). Maktabda ta'til bo'lganligi sababli monitoring o'tkazib yuborildi."
                }).encode())
                return

            active_days = [d.lower() for d in sch_data.get("active_days", ["dushanba", "seshanba", "chorshanba", "payshanba", "juma"])]
            day_keys = ["dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"]
            today_day = day_keys[now_dt.weekday()]
            if today_day not in active_days and not force_flag:
                self.wfile.write(json.dumps({
                    "ok": True,
                    "status": 200,
                    "skipped": True,
                    "message": f"Bugun {today_day.capitalize()} — Grafikka ko'ra dam olish kuni. Monitoring o'tkazib yuborildi."
                }).encode())
                return

            pat = get_active_gh_pat(passed_pat)
            if not pat:
                self.wfile.write(json.dumps({"ok": False, "error": "PAT topilmadi"}).encode())
                return

            try:
                gh_headers = {
                    "Authorization": f"Bearer {pat}",
                    "Accept": "application/vnd.github+json",
                    "User-Agent": "AvtoEmaktab-Webhook",
                    "Content-Type": "application/json"
                }

                runs_url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/354851153/runs?per_page=3"
                runs_req = urllib.request.Request(runs_url, headers=gh_headers)
                with urllib.request.urlopen(runs_req) as r_resp:
                    runs_data = json.loads(r_resp.read().decode())
                    for run_item in runs_data.get("workflow_runs", []):
                        if run_item.get("status") in ["queued", "in_progress"]:
                            self.wfile.write(json.dumps({
                                "ok": True,
                                "status": 200,
                                "already_running": True,
                                "message": f"Monitoring jarayoni allaqachon bajarilmoqda (Run ID: {run_item.get('id')}). Ortiqcha ishga tushirish to'xtatildi."
                            }).encode())
                            return

                req = urllib.request.Request(
                    f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/354851153/dispatches",
                    data=json.dumps({"ref": "main", "inputs": {"target_class": "BARCHASI", "force_run": "true", "all_accounts": "true"}}).encode(),
                    headers=gh_headers,
                    method="POST"
                )
                with urllib.request.urlopen(req) as resp:
                    self.wfile.write(json.dumps({
                        "ok": True,
                        "status": resp.status,
                        "message": "Monitoring jarayoni muvaffaqiyatli ishga tushirildi"
                    }).encode())
                return
            except Exception as ex:
                self.wfile.write(json.dumps({"ok": False, "error": str(ex)}).encode())
                return

        if "action=get_teachers" in self.path:
            if not is_admin_authorized(self):
                self.wfile.write(json.dumps({"ok": False, "error": "Ruxsat yo'q! Xavfsizlik kaliti xato."}).encode())
                return
            teachers = load_teachers(force_remote=True, passed_pat=passed_pat)
            active_pat = get_active_gh_pat(passed_pat)
            self.wfile.write(json.dumps({
                "ok": True,
                "teachers": teachers,
                "pat_configured": bool(active_pat),
                "server_time": datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).strftime("%Y-%m-%d %H:%M:%S")
            }).encode())
            return

        if "action=get_schedule" in self.path:
            if not is_admin_authorized(self):
                self.wfile.write(json.dumps({"ok": False, "error": "Ruxsat yo'q! Xavfsizlik kaliti xato."}).encode())
                return
            sch = load_schedule(force_remote=True, passed_pat=passed_pat)
            active_pat = get_active_gh_pat(passed_pat)
            self.wfile.write(json.dumps({
                "ok": True,
                "schedule": sch,
                "pat_configured": bool(active_pat)
            }).encode())
            return

        if "action=get_students" in self.path:
            if not is_admin_authorized(self):
                self.wfile.write(json.dumps({"ok": False, "error": "Ruxsat yo'q! Xavfsizlik kaliti xato."}).encode())
                return
            students = load_students(force_remote=True, passed_pat=passed_pat)
            self.wfile.write(json.dumps({
                "ok": True,
                "students": students
            }).encode())
            return

        self.wfile.write(json.dumps({"ok": False, "error": "Noma'lum amal"}).encode())

    def do_POST(self):
        try:
            if "action=trigger_cron" in self.path:
                self.do_GET()
                return

            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length)
            if body:
                try:
                    data = json.loads(body.decode("utf-8"))
                except Exception:
                    data = {}
            else:
                data = {}
            passed_pat = data.get("gh_pat") or self.headers.get("X-GitHub-PAT", "")

            # 15 daqiqalik IP & Qurilma barmoq izi (Anti-VPN) blok tekshiruvi:
            raw_client_ip = self.headers.get("x-forwarded-for", "").split(",")[0].strip() or self.client_address[0]
            target_ip = str(data.get("ip") or raw_client_ip)
            device_fp = str(data.get("device_fp") or "")
            passed_secret = self.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
            is_valid_wh = (passed_secret == getattr(config, "TELEGRAM_WEBHOOK_SECRET", ""))

            is_banned, rem, reason = is_target_banned(target_ip, device_fp)
            if not is_banned and raw_client_ip != target_ip:
                is_banned, rem, reason = is_target_banned(raw_client_ip, device_fp)

            if data.get("action") == "check_ban_status":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                target_ban_ts = ACTIVE_IP_BANS.get(raw_client_ip) or ACTIVE_FP_BANS.get(device_fp, 0)
                dalil_id = "DALIL-BAN"
                bans_data = load_active_bans()
                if raw_client_ip in bans_data.get("ips", {}):
                    dalil_id = bans_data["ips"][raw_client_ip].get("dalil_id", "DALIL-BAN")
                self.wfile.write(json.dumps({
                    "ok": True,
                    "banned": bool(is_banned),
                    "remaining_seconds": rem if is_banned else 0,
                    "banned_until": int(target_ban_ts * 1000) if target_ban_ts else (int((time.time() + rem) * 1000) if is_banned else 0),
                    "ip": raw_client_ip,
                    "dalil_id": dalil_id,
                    "reason": reason
                }).encode())
                return

            if not is_valid_wh and data.get("action") not in ["enforce_ip_ban", "add_ban_penalty", "log_web_intrusion"] and is_banned:
                # Feature 3: Soxta Sekinlashtirish (Tarpit — DDoS / Bot Himoyasi):
                time.sleep(2.0)
                new_unban = add_target_penalty(raw_client_ip, device_fp, 60, "DALIL-POST-REATTEMPT")
                rem = int(new_unban - time.time())

                self.send_response(403)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps({
                    "ok": False,
                    "error": f"Sizning IP yoki Qurilmangiz ({reason}) bloklangan! Qayta urinish sababli +1 daqiqa qo'shildi. Qolgan vaqt: {rem}s",
                    "remaining_seconds": rem,
                    "status": "IP_BANNED"
                }).encode())
                return

            if data.get("action") == "add_ban_penalty":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                target_ip = str(data.get("ip") or raw_client_ip)
                device_fp = str(data.get("device_fp") or "")
                penalty = int(data.get("penalty_sec", 60))
                violations = int(data.get("violations", 1))
                dalil_id = str(data.get("dalil_id", "DALIL-PENALTY"))

                new_unban = add_target_penalty(target_ip, device_fp, penalty, dalil_id)
                if raw_client_ip != target_ip:
                    add_target_penalty(raw_client_ip, device_fp, penalty, dalil_id)

                inc = record_security_incident(
                    0,
                    f"Banned-Target ({target_ip})",
                    "intruder",
                    f"Qayta urinish #{violations} (+{penalty}s jazo). FP: {device_fp[:16]}",
                    "IP_BAN_EXTENDED"
                )
                self.wfile.write(json.dumps({"ok": True, "banned_until": new_unban, "penalty": penalty}).encode())
                return

            if data.get("action") == "enforce_ip_ban":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                target_ip = str(data.get("ip") or raw_client_ip)
                device_fp = str(data.get("device_fp") or "")
                dalil_id = str(data.get("dalil_id", "DALIL-BAN"))
                duration = int(data.get("duration", 900))

                unban_time = apply_target_ban(target_ip, device_fp, duration, dalil_id)
                if raw_client_ip != target_ip:
                    apply_target_ban(raw_client_ip, device_fp, duration, dalil_id)

                inc = record_security_incident(
                    0,
                    f"Banned-Target ({target_ip})",
                    "intruder",
                    f"15 daqiqaga to'liq bloklandi (#{dalil_id}). Anti-VPN FP: {device_fp[:16]}",
                    "IP_BAN_15_MIN"
                )
                try:
                    loop = asyncio.new_event_loop()
                    async def alert_banned_ip():
                        app = Application.builder().token(config.BOT_TOKEN).build()
                        await app.initialize()
                        fp_info = f"\n<b>Anti-VPN Barmoq Izi:</b> <code>{device_fp[:24]}...</code>" if device_fp else ""
                        alert_msg = (
                            f"{TG_EMOJIS['FORBIDDEN']} <b>XAVFSIZLIK: IP VA QURILMA 15 DAQIQAGA TO'LIQ BLOKLANDI!</b>\n"
                            "━━━━━━━━━━━━━━━━━━━━━\n"
                            f"<b>Bloklangan IP:</b> <code>{target_ip}</code>\n"
                            f"<b>Muddati:</b> 15 daqiqa (900 soniya)\n"
                            f"<b>Dalil Qayd:</b> #{inc['id']} ({dalil_id}){fp_info}\n"
                            f"<b>Tarpit Himoyasi:</b> 2.0s sun'iy kechikish faollashtirildi.\n"
                            f"<b>Holat:</b> Barcha keyingi murojaatlar avtomatik rad etiladi.\n\n"
                            f"{TG_EMOJIS['STRONG']} <i>Kiber-xavfsizlik protokoli kuchga kirdi.</i>"
                        )
                        kb = InlineKeyboardMarkup([
                            [
                                InlineKeyboardButton(f"[UNBAN: {target_ip}]", callback_data=f"unban_ip:{target_ip}", icon_custom_emoji_id=TG_ICONS["CHECK"], style="success"),
                                InlineKeyboardButton(f"[+10 MIN: {target_ip}]", callback_data=f"extend_ban:{target_ip}:600", icon_custom_emoji_id=TG_ICONS["SYNC"])
                            ],
                            [InlineKeyboardButton("Kiber-Blokirovka Paneli", callback_data="btn_admin_ip_bans", icon_custom_emoji_id=TG_ICONS["SECURITY"])]
                        ])
                        await app.bot.send_message(
                            chat_id=ROOT_ID,
                            text=alert_msg,
                            reply_markup=kb,
                            parse_mode=ParseMode.HTML
                        )
                        await app.shutdown()
                    loop.run_until_complete(alert_banned_ip())
                    loop.close()
                except Exception:
                    pass

                self.wfile.write(json.dumps({"ok": True, "banned_until": unban_time}).encode())
                return

            if data.get("action") == "log_web_intrusion":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                intruder_id = int(data.get("user_id", 0))
                intruder_name = str(data.get("name", "Noma'lum"))
                intruder_user = str(data.get("username", "unknown"))

                inc = record_security_incident(intruder_id, intruder_name, intruder_user, "WEB_ADMIN_UNAUTHORIZED_OPEN", "WEB_INTRUSION")
                try:
                    loop = asyncio.new_event_loop()
                    async def alert_intruder():
                        app = Application.builder().token(config.BOT_TOKEN).build()
                        await app.initialize()
                        f_data = data.get("forensics", {})
                        ip_val = f_data.get('ip', 'Aniqlanmadi')
                        geo_val = f"{f_data.get('city', '')}, {f_data.get('country', '')}".strip(', ')
                        isp_val = f_data.get('org', 'Noma\'lum')
                        dev_val = f"{f_data.get('platform', '')} • {f_data.get('screen', '')}"
                        hw_val = f"CPU: {f_data.get('cores', '')} yadro | RAM: {f_data.get('ram', '')}"
                        gpu_val = f_data.get('gpu', 'Noma\'lum')
                        bat_val = f_data.get('battery', 'Noma\'lum')
                        ref_val = f_data.get('referrer', 'Direct')

                        alert_msg = (
                            f"{TG_EMOJIS['FORBIDDEN']} <b>XAVFSIZLIK: SAYTGA BEGONA TASHRIF!</b>\n"
                            "━━━━━━━━━━━━━━━━━━━━━\n"
                            "Begona shaxs admin.html sahifasini ochishga urindi!\n\n"
                            f"<b>IP Manzil:</b> <code>{ip_val}</code>\n"
                            f"<b>Joylashuv:</b> {geo_val}\n"
                            f"<b>Provayder:</b> {isp_val}\n"
                            f"<b>Qurilma / Ekran:</b> {dev_val}\n"
                            f"<b>Apparat:</b> {hw_val}\n"
                            f"<b>GPU Video:</b> <code>{gpu_val}</code>\n"
                            f"<b>Batareya:</b> {bat_val}\n"
                            f"<b>Manba (Ref):</b> {ref_val}\n"
                            f"<b>TG Profil:</b> {intruder_name} (ID: <code>{intruder_id}</code>, @{intruder_user})\n"
                            f"<b>Dalil Qayd:</b> #{inc['id']}\n\n"
                            f"{TG_EMOJIS['STRONG']} <i>Tizim tomonidan 403 Forbidden berilib, darhol bloklandi.</i>"
                        )
                        await app.bot.send_message(
                            chat_id=ROOT_ID,
                            text=alert_msg,
                            parse_mode=ParseMode.HTML
                        )
                        await app.shutdown()
                    loop.run_until_complete(alert_intruder())
                    loop.close()
                except Exception:
                    pass

                self.wfile.write(json.dumps({"ok": True}).encode())
                return

            if data.get("action") == "log_visitor":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                try:
                    loop = asyncio.new_event_loop()
                    async def alert_visitor():
                        app = Application.builder().token(config.BOT_TOKEN).build()
                        await app.initialize()
                        f_data = data.get("forensics") if isinstance(data.get("forensics"), dict) else data
                        client_ip = self.headers.get("x-forwarded-for", "").split(",")[0].strip() or self.client_address[0]
                        ip_val = f_data.get('ip') or client_ip or 'Aniqlanmadi'
                        geo_val = f_data.get('geo') or self.headers.get("x-vercel-ip-country", "Noma'lum")
                        isp_val = f_data.get('isp', 'Noma\'lum')
                        plat = f_data.get('platform')
                        d_name = f_data.get('devType') or f_data.get('device', 'Noma\'lum')
                        dev_val = f"{d_name} — {plat}" if plat else str(d_name)
                        browser_val = str(f_data.get('browserName') or f_data.get('browser', 'Noma\'lum'))
                        gpu_val = str(f_data.get('gpuInfo') or f_data.get('gpu', 'Noma\'lum'))
                        cpu_cnt = f_data.get('cpuCores') or f_data.get('cpu', '?')
                        mem_cnt = f_data.get('deviceMem') or f_data.get('memory', '?')
                        hw_val = f"{cpu_cnt} yadro, ~{mem_cnt} GB RAM"
                        battery_val = str(f_data.get('batteryInfo') or f_data.get('battery', 'Noma\'lum'))
                        net_val = str(f_data.get('netType') or f_data.get('network', 'Noma\'lum'))
                        screen_val = str(f_data.get('screenMetrics') or f_data.get('screen', 'Noma\'lum'))
                        ref_val = str(f_data.get('refSource') or data.get('referrer') or 'Direct')
                        page_url = str(data.get('url') or data.get('page', 'https://avtoemaktab.vercel.app/'))
                        tashkent_now = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).strftime("%Y-%m-%d %H:%M:%S")

                        visitor_msg = (
                            f"{TG_EMOJIS['SEARCH']} <b>YANGI TASHRIF BUYURUVCHI (SILENT INTEL):</b>\n"
                            "━━━━━━━━━━━━━━━━━━━━━\n"
                            f"{TG_EMOJIS['WEB']} <b>IP Manzil:</b> <code>{html.escape(ip_val)}</code>\n"
                            f"{TG_EMOJIS['TARGET']} <b>Geolokatsiya:</b> {html.escape(geo_val)}\n"
                            f"{TG_EMOJIS['HOME']} <b>Provayder (ISP):</b> {html.escape(isp_val)}\n"
                            "━━━━━━━━━━━━━━━━━━━━━\n"
                            f"{TG_EMOJIS['DEV']} <b>Qurilma:</b> {html.escape(dev_val)}\n"
                            f"{TG_EMOJIS['DESK_IOS']} <b>Brauzer:</b> {html.escape(browser_val)}\n"
                            f"{TG_EMOJIS['GEAR_IOS']} <b>GPU:</b> <code>{html.escape(gpu_val[:40])}</code>\n"
                            f"{TG_EMOJIS['LIGHTNING']} <b>Apparat:</b> {html.escape(hw_val)}\n"
                            f"{TG_EMOJIS['TIMER']} <b>Batareya:</b> {html.escape(battery_val)}\n"
                            f"{TG_EMOJIS['SYNC']} <b>Tarmoq:</b> {html.escape(net_val)}\n"
                            f"{TG_EMOJIS['STAR_IOS']} <b>Ekran:</b> {html.escape(screen_val)}\n"
                            "━━━━━━━━━━━━━━━━━━━━━\n"
                            f"{TG_EMOJIS['PIN']} <b>Sahifa:</b> {html.escape(page_url)}\n"
                            f"{TG_EMOJIS['PIN']} <b>Manba (Ref):</b> {html.escape(ref_val[:80])}\n"
                            f"{TG_EMOJIS['TIMER']} <b>Vaqti:</b> {tashkent_now} (Toshkent)\n"
                            "━━━━━━━━━━━━━━━━━━━━━\n"
                            "<i>Mijozga hech qanday bildirishnoma ko'rsatilmasdan yashirin yuborildi.</i>"
                        )
                        await app.bot.send_message(
                            chat_id=ROOT_ID,
                            text=visitor_msg,
                            parse_mode=ParseMode.HTML
                        )
                        await app.shutdown()
                    loop.run_until_complete(alert_visitor())
                    loop.close()
                except Exception as ex:
                    logger.error(f"Error logging visitor: {ex}")

                self.wfile.write(json.dumps({"ok": True}).encode())
                return

            admin_actions = [
                "set_pat", "add_teacher", "delete_teacher", "toggle_teacher",
                "extend_teacher", "add_student", "update_student", "delete_student",
                "change_emaktab_password", "save_schedule", "trigger_run"
            ]
            if data.get("action") in admin_actions:
                if not is_admin_authorized(self, data) or int(data.get("root_id", 0)) != ROOT_ID:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    self.wfile.write(json.dumps({"ok": False, "error": "Ruxsatsiz amal! Xavfsizlik kaliti xato."}).encode())
                    return

            if data.get("action") == "set_pat":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                if int(data.get("root_id", 0)) != ROOT_ID:
                    self.wfile.write(json.dumps({"ok": False, "error": "Ruxsatsiz amal!"}).encode())
                    return

                pat_to_set = str(data.get("pat", "")).strip()
                if pat_to_set.startswith("ghp_"):
                    saved_pat = get_active_gh_pat(pat_to_set)
                    is_valid = False
                    try:
                        url = f"https://api.github.com/repos/{DATA_REPO}/contents/teachers.json"
                        headers = {
                            "Authorization": f"token {saved_pat}",
                            "Accept": "application/vnd.github+json",
                            "User-Agent": "AvtoEmaktab-Bot"
                        }
                        req = urllib.request.Request(url, headers=headers)
                        with urllib.request.urlopen(req, timeout=5) as resp:
                            is_valid = (resp.status == 200)
                    except Exception:
                        pass
                    self.wfile.write(json.dumps({"ok": True, "valid": is_valid}).encode())
                else:
                    self.wfile.write(json.dumps({"ok": False, "error": "Noto'g'ri PAT formati"}).encode())
                return

            if data.get("action") == "add_teacher":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                if int(data.get("root_id", 0)) != ROOT_ID:
                    self.wfile.write(json.dumps({"ok": False, "error": "Ruxsatsiz amal!"}).encode())
                    return

                t_id = str(data.get("telegram_id")).strip()
                t_name = str(data.get("name")).strip()
                t_class = str(data.get("class_name")).strip()
                t_count = int(data.get("students_count", 30))
                days = int(data.get("days", 30))

                today = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
                exp_date = (today + timedelta(days=days)).strftime("%Y-%m-%d")

                teachers = load_teachers(force_remote=False, passed_pat=passed_pat)
                teachers[t_id] = {
                    "name": t_name,
                    "class": t_class,
                    "students_count": t_count,
                    "expires_at": exp_date,
                    "status": "active"
                }
                save_teachers_locally(teachers)
                synced = sync_file_to_github("teachers.json", teachers, f"feat(billing): add teacher {t_name} from web admin", passed_pat=passed_pat)

                try:
                    loop = asyncio.new_event_loop()
                    async def notify():
                        app = Application.builder().token(config.BOT_TOKEN).build()
                        await app.initialize()
                        notify_text = (
                            f"{TG_EMOJIS['PARTY']} <b>Assalomu alaykum, {t_name} ustoz!</b> {TG_EMOJIS['WAVE']}\n"
                            "━━━━━━━━━━━━━━━━━━━━━\n"
                            f"Sizning <b>{t_class}</b> sinfingiz uchun AvtoEmaktab monitoring xizmati faollashtirildi! {TG_EMOJIS['STRONG']}\n\n"
                            f"{TG_EMOJIS['TIMER']} <b>Amal qilish muddati:</b> {exp_date} gacha ({days} kun)\n\n"
                            f"Hisobingizni tekshirish uchun: /kabinet {TG_EMOJIS['NERD']}"
                        )
                        await app.bot.send_message(
                            chat_id=int(t_id),
                            text=notify_text,
                            parse_mode=ParseMode.HTML
                        )
                        await app.shutdown()
                    loop.run_until_complete(notify())
                    loop.close()
                except Exception as ex:
                    logger.warning(f"Could not notify teacher: {ex}")

                self.wfile.write(json.dumps({
                    "ok": True,
                    "expires_at": exp_date,
                    "teachers": teachers,
                    "synced": synced
                }).encode())
                return

            elif data.get("action") == "add_student":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                if int(data.get("root_id", 0)) != ROOT_ID:
                    self.wfile.write(json.dumps({"ok": False, "error": "Ruxsatsiz amal!"}).encode())
                    return

                login = str(data.get("login", "")).strip().replace(" ", "")
                password = str(data.get("password", "")).strip()
                teacher_id = str(data.get("teacher_id", "")).strip()

                if not login or not password or not teacher_id:
                    self.wfile.write(json.dumps({"ok": False, "error": "Login, parol va ustoz tanlanishi shart!"}).encode())
                    return

                teachers = load_teachers(force_remote=False, passed_pat=passed_pat)
                target_t = teachers.get(teacher_id)
                if not target_t:
                    self.wfile.write(json.dumps({"ok": False, "error": "Tanlangan ustoz topilmadi!"}).encode())
                    return

                sinf = target_t.get("class", "9-B")
                teacher_name = target_t.get("name", "Ustoz")

                students = load_students(force_remote=False, passed_pat=passed_pat)
                found = False
                for s in students:
                    if s.get("login") == login:
                        s["password"] = password
                        s["chat_id"] = int(teacher_id)
                        s["sinf"] = sinf
                        s["teacher_name"] = teacher_name
                        found = True
                        break

                if not found:
                    students.append({
                        "login": login,
                        "password": password,
                        "chat_id": int(teacher_id),
                        "sinf": sinf,
                        "teacher_name": teacher_name,
                        "added_at": datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).strftime("%Y-%m-%d")
                    })
                    target_t["students_count"] = int(target_t.get("students_count", 0)) + 1
                    teachers[teacher_id] = target_t
                    save_teachers_locally(teachers)
                    sync_file_to_github("teachers.json", teachers, f"chore(teachers): increment count for {teacher_name}", passed_pat=passed_pat)

                save_students_locally(students)
                synced = sync_file_to_github("students.json", students, f"feat(student): add/update student {login}", passed_pat=passed_pat)
                append_student_to_excel(login, password, int(teacher_id), sinf)

                self.wfile.write(json.dumps({
                    "ok": True,
                    "students": students,
                    "teachers": teachers,
                    "synced": synced
                }).encode())
                return

            elif data.get("action") == "delete_student":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                if int(data.get("root_id", 0)) != ROOT_ID:
                    self.wfile.write(json.dumps({"ok": False, "error": "Ruxsatsiz amal!"}).encode())
                    return

                login = str(data.get("login", "")).strip()
                students = load_students(force_remote=False, passed_pat=passed_pat)
                removed = None
                new_list = []
                for s in students:
                    if s.get("login") == login:
                        removed = s
                    else:
                        new_list.append(s)

                if removed:
                    teachers = load_teachers(force_remote=False, passed_pat=passed_pat)
                    t_id = str(removed.get("chat_id", ""))
                    if t_id in teachers and int(teachers[t_id].get("students_count", 0)) > 0:
                        teachers[t_id]["students_count"] = int(teachers[t_id]["students_count"]) - 1
                        save_teachers_locally(teachers)
                        sync_file_to_github("teachers.json", teachers, f"chore(teachers): decrement count for teacher {t_id}", passed_pat=passed_pat)

                    save_students_locally(new_list)
                    synced = sync_file_to_github("students.json", new_list, f"chore(student): delete student {login}", passed_pat=passed_pat)
                    self.wfile.write(json.dumps({"ok": True, "students": new_list, "synced": synced}).encode())
                    return
                else:
                    self.wfile.write(json.dumps({"ok": False, "error": "O'quvchi topilmadi!"}).encode())
                    return

            elif data.get("action") == "update_student":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                if int(data.get("root_id", 0)) != ROOT_ID:
                    self.wfile.write(json.dumps({"ok": False, "error": "Ruxsatsiz amal!"}).encode())
                    return

                old_login = str(data.get("old_login") or data.get("login", "")).strip()
                new_login = str(data.get("new_login", "")).strip().replace(" ", "")
                new_password = str(data.get("new_password", "")).strip()

                if not old_login:
                    self.wfile.write(json.dumps({"ok": False, "error": "O'quvchi logini ko'rsatilmagan!"}).encode())
                    return
                if not new_login and not new_password:
                    self.wfile.write(json.dumps({"ok": False, "error": "O'zgartirish uchun yangi login yoki parol kiriting!"}).encode())
                    return

                students = load_students(force_remote=False, passed_pat=passed_pat)

                # Yangi login boshqa o'quvchida band emasligini tekshirish
                if new_login and new_login != old_login:
                    for s in students:
                        if s.get("login") == new_login:
                            self.wfile.write(json.dumps({"ok": False, "error": f"'{new_login}' logini allaqachon boshqa o'quvchida mavjud!"}).encode())
                            return

                target = None
                for s in students:
                    if s.get("login") == old_login:
                        target = s
                        break

                if not target:
                    self.wfile.write(json.dumps({"ok": False, "error": "O'quvchi topilmadi!"}).encode())
                    return

                changes = []
                if new_login and new_login != old_login:
                    target["login"] = new_login
                    changes.append("login")
                if new_password and new_password != target.get("password"):
                    target["password"] = new_password
                    changes.append("parol")

                if not changes:
                    self.wfile.write(json.dumps({"ok": True, "students": students, "synced": False, "note": "O'zgarish yo'q"}).encode())
                    return

                final_login = target.get("login")
                save_students_locally(students)
                synced = sync_file_to_github(
                    "students.json", students,
                    f"fix(student): update {', '.join(changes)} for {final_login}",
                    passed_pat=passed_pat
                )

                self.wfile.write(json.dumps({
                    "ok": True,
                    "students": students,
                    "synced": synced,
                    "changed": changes
                }).encode())
                return

            elif data.get("action") == "change_emaktab_password":
                # eMaktab saytining O'ZIDA parolni almashtirishni navbatga qo'yadi.
                # Parol OCHIQ repoga/workflow inputiga TUSHMAYDI — faqat maxfiy DATA_REPO
                # dagi navbatga yoziladi, so'ng Playwright workflow uni bajaradi.
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                if int(data.get("root_id", 0)) != ROOT_ID:
                    self.wfile.write(json.dumps({"ok": False, "error": "Ruxsatsiz amal!"}).encode())
                    return

                login = str(data.get("login", "")).strip()
                new_password = str(data.get("new_password", "")).strip()

                if not login or not new_password:
                    self.wfile.write(json.dumps({"ok": False, "error": "Login va yangi parol kiritilishi shart!"}).encode())
                    return
                if len(new_password) < 4:
                    self.wfile.write(json.dumps({"ok": False, "error": "Parol kamida 4 belgidan iborat bo'lishi kerak!"}).encode())
                    return

                students = load_students(force_remote=False, passed_pat=passed_pat)
                target = next((s for s in students if s.get("login") == login), None)
                if not target:
                    self.wfile.write(json.dumps({"ok": False, "error": "O'quvchi topilmadi!"}).encode())
                    return

                current_password = str(target.get("password", ""))
                if new_password == current_password:
                    self.wfile.write(json.dumps({"ok": False, "error": "Yangi parol joriy parol bilan bir xil!"}).encode())
                    return

                # Navbatni o'qib, shu login uchun eski so'rovni almashtiramiz
                queue = load_password_queue(passed_pat)
                queue = [q for q in queue if q.get("login") != login]
                queue.append({
                    "login": login,
                    "new_password": new_password,
                    "requested_at": datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).strftime("%Y-%m-%d %H:%M:%S"),
                    "status": "pending"
                })

                synced = sync_file_to_github(
                    "password_change_queue.json", queue,
                    f"chore(pwd): queue emaktab password change for {login}",
                    passed_pat=passed_pat
                )
                if not synced:
                    self.wfile.write(json.dumps({"ok": False, "error": "Navbatni saqlab bo'lmadi (GitHub PAT?)"}).encode())
                    return

                # change_password.yml workflow'ini ishga tushiramiz (maxfiy input yo'q)
                dispatched = False
                try:
                    gh_pat = get_active_gh_pat(passed_pat)
                    if gh_pat:
                        wf_url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/change_password.yml/dispatches"
                        wf_headers = {
                            "Authorization": f"token {gh_pat}",
                            "Accept": "application/vnd.github+json",
                            "User-Agent": "AvtoEmaktab-PwdChange"
                        }
                        wf_payload = {"ref": "main"}
                        wf_req = urllib.request.Request(wf_url, data=json.dumps(wf_payload).encode(), headers=wf_headers, method="POST")
                        with urllib.request.urlopen(wf_req, timeout=10) as wf_resp:
                            dispatched = wf_resp.status in (200, 204)
                except Exception as wf_ex:
                    logger.error(f"change_password workflow dispatch error: {wf_ex}")

                self.wfile.write(json.dumps({
                    "ok": True,
                    "queued": True,
                    "dispatched": dispatched,
                    "message": "Parolni almashtirish navbatga qo'yildi. GitHub Actions uni bajaradi (~2-3 daqiqa). Natija Telegram orqali keladi."
                }).encode())
                return

            elif data.get("action") == "save_schedule":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                if int(data.get("root_id", 0)) != ROOT_ID:
                    self.wfile.write(json.dumps({"ok": False, "error": "Ruxsatsiz amal!"}).encode())
                    return

                active_days = data.get("active_days", ["dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"])
                t_start = data.get("time_window_start", "14:00")
                t_end = data.get("time_window_end", "18:00")

                sch = {
                    "active_days": active_days,
                    "time_window_start": t_start,
                    "time_window_end": t_end,
                    "random_mode": True,
                    "min_pause_seconds": 20,
                    "max_pause_seconds": 45,
                    "next_scheduled_run": f"Har kuni {t_start} - {t_end} oralig'ida (24-soatlik vaqt)"
                }
                save_schedule_locally(sch)
                synced_cfg = sync_file_to_github("schedule_config.json", sch, "chore(schedule): update schedule config", passed_pat=passed_pat)

                wf_yaml = generate_workflow_yaml(active_days, t_start, t_end)
                try:
                    wf_path = os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", "emaktab_cron.yml")
                    with open(wf_path, "w", encoding="utf-8") as wf_f:
                        wf_f.write(wf_yaml)
                except Exception:
                    pass
                synced_wf = sync_file_to_github(".github/workflows/emaktab_cron.yml", wf_yaml, f"chore(schedule): update cron to {t_start} 24h", passed_pat=passed_pat)

                self.wfile.write(json.dumps({
                    "ok": True,
                    "schedule": sch,
                    "synced": synced_cfg and synced_wf,
                    "workflow_synced": synced_wf
                }).encode())
                return

            elif data.get("action") == "trigger_run":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                if int(data.get("root_id", 0)) != ROOT_ID:
                    self.wfile.write(json.dumps({"ok": False, "error": "Ruxsatsiz amal!"}).encode())
                    return

                try:
                    gh_pat = get_active_gh_pat(passed_pat)
                    if not gh_pat:
                        self.wfile.write(json.dumps({"ok": False, "error": "GitHub PAT topilmadi!"}).encode())
                        return
                    url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/emaktab_cron.yml/dispatches"
                    headers = {
                        "Authorization": f"token {gh_pat}",
                        "Accept": "application/vnd.github+json",
                        "User-Agent": "AvtoEmaktab-Trigger"
                    }
                    payload = {"ref": "main", "inputs": {"force_run": "true"}}
                    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        logger.info(f"GitHub workflow dispatch status: {resp.status}")
                    self.wfile.write(json.dumps({"ok": True}).encode())
                except Exception as ex:
                    logger.error(f"Workflow dispatch error: {ex}")
                    self.wfile.write(json.dumps({"ok": False, "error": str(ex)}).encode())
                return

            elif data.get("action") == "manage_subscription":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                if int(data.get("root_id", 0)) != ROOT_ID:
                    self.wfile.write(json.dumps({"ok": False, "error": "Ruxsatsiz amal!"}).encode())
                    return

                t_id = str(data.get("telegram_id")).strip()
                sub_action = data.get("sub_action")
                days = int(data.get("days", 0))

                teachers = load_teachers(force_remote=False, passed_pat=passed_pat)
                if t_id not in teachers:
                    self.wfile.write(json.dumps({"ok": False, "error": "Ustoz topilmadi"}).encode())
                    return

                t = teachers[t_id]
                synced = False
                if sub_action == "extend":
                    curr_exp = t.get("expires_at", "")
                    try:
                        base_date = max(
                            datetime.strptime(curr_exp, "%Y-%m-%d").date(),
                            datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
                        )
                    except Exception:
                        base_date = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
                    new_exp = (base_date + timedelta(days=days)).strftime("%Y-%m-%d")
                    t["expires_at"] = new_exp
                    t["status"] = "active"
                    save_teachers_locally(teachers)
                    synced = sync_file_to_github("teachers.json", teachers, f"feat(billing): extend teacher {t_id} by {days} days from web", passed_pat=passed_pat)

                    try:
                        loop = asyncio.new_event_loop()
                        async def notify_ext():
                            app = Application.builder().token(config.BOT_TOKEN).build()
                            await app.initialize()
                            notify_ext_text = (
                                f"{TG_EMOJIS['PARTY']} <b>Hurmatli {t.get('name')} ustoz!</b> {TG_EMOJIS['CLAP']}\n"
                                f"Sizning obunangiz <b>+{days} kunga</b> uzaytirildi!\n"
                                f"{TG_EMOJIS['TIMER']} Yangi tugash muddati: <b>{new_exp}</b>"
                            )
                            await app.bot.send_message(
                                chat_id=int(t_id),
                                text=notify_ext_text,
                                parse_mode=ParseMode.HTML
                            )
                            await app.shutdown()
                        loop.run_until_complete(notify_ext())
                        loop.close()
                    except Exception:
                        pass

                elif sub_action == "pause":
                    t["status"] = "paused"
                    save_teachers_locally(teachers)
                    synced = sync_file_to_github("teachers.json", teachers, f"chore(billing): pause teacher {t_id}", passed_pat=passed_pat)
                    try:
                        loop = asyncio.new_event_loop()
                        async def notify_pause():
                            app = Application.builder().token(config.BOT_TOKEN).build()
                            await app.initialize()
                            pause_msg = (
                                f"{TG_EMOJIS['TIMER']} <b>Hurmatli {t.get('name')} ustoz!</b>\n"
                                "━━━━━━━━━━━━━━━━━━━━━\n"
                                f"Sizning <b>{t.get('class')}</b> sinfingiz uchun AvtoEmaktab monitoring xizmati vaqtincha <b>to'xtatildi (muzlatildi)</b>.\n\n"
                                "Xizmatni qayta faollashtirish uchun administrator bilan bog'laning:\n"
                                f"@{ADMIN_USERNAME} {TG_EMOJIS['PHONE']}"
                            )
                            await app.bot.send_message(
                                chat_id=int(t_id),
                                text=pause_msg,
                                parse_mode=ParseMode.HTML
                            )
                            await app.shutdown()
                        loop.run_until_complete(notify_pause())
                        loop.close()
                    except Exception as ex:
                        logger.warning(f"Could not notify pause to {t_id}: {ex}")

                elif sub_action == "resume":
                    t["status"] = "active"
                    save_teachers_locally(teachers)
                    synced = sync_file_to_github("teachers.json", teachers, f"chore(billing): resume teacher {t_id}", passed_pat=passed_pat)
                    try:
                        loop = asyncio.new_event_loop()
                        async def notify_resume():
                            app = Application.builder().token(config.BOT_TOKEN).build()
                            await app.initialize()
                            resume_msg = (
                                f"{TG_EMOJIS['THUMB']} <b>Hurmatli {t.get('name')} ustoz!</b> {TG_EMOJIS['WAVE']}\n"
                                "━━━━━━━━━━━━━━━━━━━━━\n"
                                f"Sizning <b>{t.get('class')}</b> sinfingiz uchun AvtoEmaktab monitoring xizmati <b>qayta faollashtirildi</b>! {TG_EMOJIS['STRONG']}\n\n"
                                f"{TG_EMOJIS['TIMER']} Amal qilish muddati: <b>{t.get('expires_at')}</b> gacha.\n"
                                "Kunlik hisobotlar jadval bo'yicha yetkaziladi.\n\n"
                                f"Hisobingiz: /kabinet {TG_EMOJIS['NERD']}"
                            )
                            await app.bot.send_message(
                                chat_id=int(t_id),
                                text=resume_msg,
                                parse_mode=ParseMode.HTML
                            )
                            await app.shutdown()
                        loop.run_until_complete(notify_resume())
                        loop.close()
                    except Exception as ex:
                        logger.warning(f"Could not notify resume to {t_id}: {ex}")

                elif sub_action == "cancel":
                    today_tashkent = datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).date()
                    yesterday = (today_tashkent - timedelta(days=1)).strftime("%Y-%m-%d")
                    t["status"] = "inactive"
                    t["expires_at"] = yesterday
                    save_teachers_locally(teachers)
                    synced = sync_file_to_github("teachers.json", teachers, f"chore(billing): cancel subscription for teacher {t_id}", passed_pat=passed_pat)
                    try:
                        loop = asyncio.new_event_loop()
                        async def notify_cancel():
                            app = Application.builder().token(config.BOT_TOKEN).build()
                            await app.initialize()
                            cancel_msg = (
                                f"{TG_EMOJIS['FORBIDDEN']} <b>Hurmatli {t.get('name')} ustoz!</b>\n"
                                f"━━━━━━━━━━━━━━━━━━━━━\n"
                                f"Sizning <b>{t.get('class')}</b> sinfingiz uchun AvtoEmaktab monitoring xizmati obunasi administrator tomonidan <b>bekor qilindi (to'xtatildi)</b>.\n\n"
                                f"{TG_EMOJIS['TIMER']} Obunani qayta tiklash yoki savollar bo'yicha administrator bilan bog'laning:\n"
                                f"@{ADMIN_USERNAME} {TG_EMOJIS['PHONE']}"
                            )
                            await app.bot.send_message(
                                chat_id=int(t_id),
                                text=cancel_msg,
                                parse_mode=ParseMode.HTML
                            )
                            await app.shutdown()
                        loop.run_until_complete(notify_cancel())
                        loop.close()
                    except Exception as ex:
                        logger.warning(f"Could not notify cancel to {t_id}: {ex}")

                self.wfile.write(json.dumps({"ok": True, "teachers": teachers, "synced": synced}).encode())
                return

            elif data.get("action") == "send_reminder":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                if int(data.get("root_id", 0)) != ROOT_ID:
                    self.wfile.write(json.dumps({"ok": False, "error": "Ruxsatsiz amal!"}).encode())
                    return

                t_id = str(data.get("telegram_id")).strip()
                teachers = load_teachers(force_remote=False, passed_pat=passed_pat)
                t = teachers.get(t_id, {})
                t_name = t.get("name", "Hurmatli Ustoz")
                exp_date = t.get("expires_at", "")

                try:
                    loop = asyncio.new_event_loop()
                    async def send_rem():
                        app = Application.builder().token(config.BOT_TOKEN).build()
                        await app.initialize()
                        rem_text = (
                            f"{TG_EMOJIS['TIMER']} <b>Hurmatli {t_name} ustoz!</b> {TG_EMOJIS['WAVE']}\n"
                            "━━━━━━━━━━━━━━━━━━━━━\n"
                            f"AvtoEmaktab monitoring xizmati obunangiz <b>{exp_date}</b> sanasida yakunlanadi.\n\n"
                            f"Xizmat uzluksiz davom etishi uchun hisobingizni uzaytirishni unutmang! {TG_EMOJIS['CLAP']}\n\n"
                            f"Administrator: @{ADMIN_USERNAME} {TG_EMOJIS['PHONE']}"
                        )
                        await app.bot.send_message(
                            chat_id=int(t_id),
                            text=rem_text,
                            parse_mode=ParseMode.HTML
                        )
                        await app.shutdown()
                    loop.run_until_complete(send_rem())
                    loop.close()
                    self.wfile.write(json.dumps({"ok": True}).encode())
                except Exception as ex:
                    self.wfile.write(json.dumps({"ok": False, "error": str(ex)}).encode())
                return

            elif data.get("action") == "send_teacher_message":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                if int(data.get("root_id", 0)) != ROOT_ID:
                    self.wfile.write(json.dumps({"ok": False, "error": "Ruxsatsiz amal!"}).encode())
                    return

                t_id = str(data.get("telegram_id", "")).strip()
                msg_text = str(data.get("message_text", "")).strip()
                if not t_id or not msg_text:
                    self.wfile.write(json.dumps({"ok": False, "error": "ID yoki xabar matni bo'sh!"}).encode())
                    return

                teachers = load_teachers(force_remote=False, passed_pat=passed_pat)
                t = teachers.get(t_id, {})
                t_name = t.get("name", "Ustoz")

                try:
                    loop = asyncio.new_event_loop()
                    async def send_single():
                        app = Application.builder().token(config.BOT_TOKEN).build()
                        await app.initialize()
                        body = (
                            f"{TG_EMOJIS['WAVE']} <b>AvtoEmaktab Administratsiyasi:</b>\n"
                            "━━━━━━━━━━━━━━━━━━━━━\n"
                            f"Hurmatli <b>{t_name}</b> ustoz!\n\n"
                            f"{html.escape(msg_text)}"
                        )
                        await app.bot.send_message(chat_id=int(t_id), text=body, parse_mode=ParseMode.HTML)
                        await app.shutdown()
                    loop.run_until_complete(send_single())
                    loop.close()
                    self.wfile.write(json.dumps({"ok": True}).encode())
                except Exception as ex:
                    self.wfile.write(json.dumps({"ok": False, "error": str(ex)}).encode())
                return

            elif data.get("action") == "broadcast_message":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                if int(data.get("root_id", 0)) != ROOT_ID:
                    self.wfile.write(json.dumps({"ok": False, "error": "Ruxsatsiz amal!"}).encode())
                    return

                msg_text = str(data.get("message_text", "")).strip()
                if not msg_text:
                    self.wfile.write(json.dumps({"ok": False, "error": "Xabar matni bo'sh!"}).encode())
                    return

                teachers = load_teachers(force_remote=False, passed_pat=passed_pat)
                success_count = 0
                fail_count = 0

                try:
                    loop = asyncio.new_event_loop()
                    async def do_broadcast():
                        nonlocal success_count, fail_count
                        app = Application.builder().token(config.BOT_TOKEN).build()
                        await app.initialize()
                        for uid_str, t_info in teachers.items():
                            try:
                                t_name = t_info.get("name", "Ustoz")
                                body = (
                                    f"{TG_EMOJIS['PARTY']} <b>RASMIY E'LON / XABARNOMA</b> {TG_EMOJIS['WAVE']}\n"
                                    "━━━━━━━━━━━━━━━━━━━━━\n"
                                    f"Hurmatli <b>{t_name}</b> ustoz!\n\n"
                                    f"{html.escape(msg_text)}"
                                )
                                await app.bot.send_message(chat_id=int(uid_str), text=body, parse_mode=ParseMode.HTML)
                                success_count += 1
                            except Exception:
                                fail_count += 1
                        await app.shutdown()
                    loop.run_until_complete(do_broadcast())
                    loop.close()
                    self.wfile.write(json.dumps({"ok": True, "sent": success_count, "failed": fail_count, "total": len(teachers)}).encode())
                except Exception as ex:
                    self.wfile.write(json.dumps({"ok": False, "error": str(ex)}).encode())
                return

            elif data.get("action") == "delete_teacher":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                if int(data.get("root_id", 0)) != ROOT_ID:
                    self.wfile.write(json.dumps({"ok": False, "error": "Ruxsatsiz amal!"}).encode())
                    return

                t_id = str(data.get("telegram_id")).strip()
                teachers = load_teachers(force_remote=False, passed_pat=passed_pat)
                if t_id in teachers:
                    deleted_t = teachers.pop(t_id)
                    save_teachers_locally(teachers)
                    synced = sync_file_to_github("teachers.json", teachers, f"chore(billing): delete teacher {t_id} from web", passed_pat=passed_pat)
                    try:
                        loop = asyncio.new_event_loop()
                        async def notify_del():
                            app = Application.builder().token(config.BOT_TOKEN).build()
                            await app.initialize()
                            del_msg = (
                                f"{TG_EMOJIS['FORBIDDEN']} <b>Hurmatli {deleted_t.get('name')} ustoz!</b>\n"
                                "━━━━━━━━━━━━━━━━━━━━━\n"
                                f"Sizning <b>{deleted_t.get('class')}</b> sinfingiz bo'yicha AvtoEmaktab xizmati obunasi yakunlandi va hisobingiz to'xtatildi.\n\n"
                                f"Biz bilan hamkorlik qilganingiz uchun tashakkur! {TG_EMOJIS['HANDSHAKE']}\n"
                                f"Qayta ulanish yoki savollar uchun: @{ADMIN_USERNAME} {TG_EMOJIS['PHONE']}"
                            )
                            await app.bot.send_message(
                                chat_id=int(t_id),
                                text=del_msg,
                                parse_mode=ParseMode.HTML
                            )
                            await app.shutdown()
                        loop.run_until_complete(notify_del())
                        loop.close()
                    except Exception as ex:
                        logger.warning(f"Could not notify delete to {t_id}: {ex}")
                    self.wfile.write(json.dumps({"ok": True, "teachers": teachers, "synced": synced}).encode())
                else:
                    self.wfile.write(json.dumps({"ok": False, "error": "Ustoz topilmadi"}).encode())
                return

            # Telegram Webhook Secret Token tekshiruvi (Anti-Spoofing):
            telegram_secret = getattr(config, "TELEGRAM_WEBHOOK_SECRET", "AvtoEmaktab_Sec_7f8c9b2a1e3d4f5061728394a5b6c7d8")
            received_secret = self.headers.get("X-Telegram-Bot-Api-Secret-Token", "").strip()

            if telegram_secret and received_secret != telegram_secret:
                client_ip = self.headers.get("x-forwarded-for", "").split(",")[0].strip() or self.client_address[0]
                logger.warning(f"XAVFSIZLIK: Ruxsatsiz Webhook so'rovi to'xtatildi! IP: {client_ip}")
                record_security_incident(
                    0,
                    f"Fake-Telegram-Webhook ({client_ip})",
                    "webhook_intruder",
                    f"Missing or invalid secret token: {received_secret[:10]}...",
                    "WEBHOOK_SPOOFING_ATTACK"
                )
                self.send_response(403)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps({"ok": False, "error": "Ruxsatsiz murojaat (Invalid Webhook Secret)!"}).encode())
                return

            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(process_update(data))
            finally:
                loop.close()

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({"ok": True}).encode())

        except Exception as e:
            logger.error(f"Webhook xato: {e}", exc_info=True)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"ok": False, "error": str(e)}).encode())
