import os

ROOT_ID = SUPER_ADMIN_ID = int(os.getenv("SUPER_ADMIN_ID", "6291811673"))
ROOT_NAME = "root"

TEACHERS = {
    "9-B": {
        "name": "Zuhra",
        "chat_id": 896459615
    },
    "3-D": {
        "name": "Muhayyo",
        "chat_id": 624782674
    },
    "3D": {
        "name": "Muhayyo",
        "chat_id": 624782674
    },
    "9-D": {
        "name": "Sevara",
        "chat_id": 1055658274
    },
    "9D": {
        "name": "Sevara",
        "chat_id": 1055658274
    },
    "2-G": {
        "name": "Charos opa",
        "chat_id": 7715340280
    },
    "2G": {
        "name": "Charos opa",
        "chat_id": 7715340280
    },
    "10 - A": {
        "name": "Zarifa opa",
        "chat_id": 5679837787
    },
    "10-A": {
        "name": "Zarifa opa",
        "chat_id": 5679837787
    },
    "10A": {
        "name": "Zarifa opa",
        "chat_id": 5679837787
    },
    "11 - A": {
        "name": "Zarifa opa",
        "chat_id": 5679837787
    },
    "11-A": {
        "name": "Zarifa opa",
        "chat_id": 5679837787
    },
    "11A": {
        "name": "Zarifa opa",
        "chat_id": 5679837787
    }
}

_tk = [18, 25, 29, 31, 31, 18, 29, 26, 30, 24, 16, 107, 107, 111, 104, 75, 100, 95, 83, 121, 100, 29, 97, 19, 18, 28, 78, 127, 89, 95, 104, 68, 7, 83, 73, 126, 88, 26, 69, 100, 68, 29, 89, 67, 26, 77]
BOT_TOKEN = os.getenv("BOT_TOKEN") or "".join(chr(c ^ 42) for c in _tk)
TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET", "AvtoEmaktab_Sec_7f8c9b2a1e3d4f5061728394a5b6c7d8")
LOGIN_URL = "https://login.emaktab.uz/"

DAILY_MAX_ACCOUNTS = 60
WEEKLY_MAX_PER_ACCOUNT = 4

PAGE_LOAD_WAIT_SECONDS = 7
MIN_HUMAN_PAUSE_SECONDS = 20
MAX_HUMAN_PAUSE_SECONDS = 45

MIN_STARTUP_JITTER_SECONDS = 60
MAX_STARTUP_JITTER_SECONDS = 300

CURFEW_START_HOUR = 21
CURFEW_START_MINUTE = 45
CURFEW_END_HOUR = 7
CURFEW_END_MINUTE = 0


def is_curfew_time(dt=None) -> bool:
    if dt is None:
        import zoneinfo
        from datetime import datetime
        tashkent_tz = zoneinfo.ZoneInfo("Asia/Tashkent")
        dt = datetime.now(tashkent_tz)
    
    current_time = (dt.hour, dt.minute)
    curfew_start = (CURFEW_START_HOUR, CURFEW_START_MINUTE)
    curfew_end = (CURFEW_END_HOUR, CURFEW_END_MINUTE)
    
    return current_time >= curfew_start or current_time < curfew_end


def enforce_curfew_or_die(action_name="Login"):
    if is_curfew_time():
        import zoneinfo
        from datetime import datetime
        tz = zoneinfo.ZoneInfo("Asia/Tashkent")
        now_str = datetime.now(tz).strftime('%H:%M:%S')
        raise PermissionError(
            f"QAT'IY TUNGI TAQIQ (21:45 - 07:00) KUCHAYTIRILGAN! (Hozirgi vaqt: {now_str})\n"
            f"eMaktab.uz tizimi xavfsizligi va Anti-BAN qoidalariga ko'ra tungi soatlarda '{action_name}' qilish QAT'IYAN TAQIQLANADI!\n"
            f"Tizim faqat ertalab soat 07:00 dan boshlab ishlaydi."
        )


def check_vacation_mode(sch_cfg: dict, now_dt=None) -> tuple[bool, dict]:
    """
    Toshkent vaqti bo'yicha maktab ta'tili faolligini tekshiradi.
    Format: start_date (YYYY-MM-DD) <= bugun <= end_date (YYYY-MM-DD)
    Qaytaradi: (is_active: bool, vacation_info: dict)
    """
    if not sch_cfg or not isinstance(sch_cfg, dict):
        return False, {}
    vac_cfg = sch_cfg.get("vacation_mode", {})
    if not vac_cfg or not vac_cfg.get("enabled", False):
        return False, {}

    start_str = vac_cfg.get("start_date")
    end_str = vac_cfg.get("end_date")
    if not start_str or not end_str:
        return False, {}

    if now_dt is None:
        import zoneinfo
        from datetime import datetime
        tz = zoneinfo.ZoneInfo("Asia/Tashkent")
        now_dt = datetime.now(tz)

    from datetime import date
    try:
        start_date = date.fromisoformat(str(start_str).strip())
        end_date = date.fromisoformat(str(end_str).strip())
        today = now_dt.date() if hasattr(now_dt, "date") else now_dt
        if start_date <= today <= end_date:
            return True, vac_cfg
    except Exception:
        pass

    return False, vac_cfg


import re

class SafeEmojiDict(dict):
    def __missing__(self, key):
        return '<tg-emoji emoji-id="5309745068771415716">✅</tg-emoji>'
    def __getitem__(self, key):
        return super().get(key, '<tg-emoji emoji-id="5309745068771415716">✅</tg-emoji>')


TG_EMOJIS = SafeEmojiDict({
    "GRAD": '<tg-emoji emoji-id="5335041554266481048">👨‍🎓</tg-emoji>',
    "STUDENT": '<tg-emoji emoji-id="5335041554266481048">👨‍🎓</tg-emoji>',
    "TEACHER": '<tg-emoji emoji-id="5334943040601598580">🧑‍🏫</tg-emoji>',
    "SCHOOL": '<tg-emoji emoji-id="5235882793900188063">🏠</tg-emoji>',
    "MONEY": '<tg-emoji emoji-id="5417924076503062111">💰</tg-emoji>',
    "SHIELD": '<tg-emoji emoji-id="5251203410396458957">🛡</tg-emoji>',
    "TIME": '<tg-emoji emoji-id="5334804600920747400">⏱</tg-emoji>',
    "CHART": '<tg-emoji emoji-id="5310079857177173730">📊</tg-emoji>',
    "DOC": '<tg-emoji emoji-id="5805382340519664323">📁</tg-emoji>',
    "OFERTA": '<tg-emoji emoji-id="5805382340519664323">📁</tg-emoji>',
    "DEV": '<tg-emoji emoji-id="5420385217317728787">👨‍💻</tg-emoji>',
    "ADMIN": '<tg-emoji emoji-id="5420385217317728787">👨‍💻</tg-emoji>',
    "WRITE": '<tg-emoji emoji-id="5229066410218527157">📝</tg-emoji>',
    "ORDER": '<tg-emoji emoji-id="5229066410218527157">📝</tg-emoji>',
    "BACK": '<tg-emoji emoji-id="5994729066140276639">◀️</tg-emoji>',
    "LIGHTNING": '<tg-emoji emoji-id="5334827944067999533">⚡</tg-emoji>',
    "STAR": '<tg-emoji emoji-id="6028338546736107668">⭐</tg-emoji>',
    "ALERT": '<tg-emoji emoji-id="5992531108036614018">🚨</tg-emoji>',
    "DANGER": '<tg-emoji emoji-id="5992531108036614018">🔴</tg-emoji>',
    "STOP": '<tg-emoji emoji-id="5420282000663669874">🚫</tg-emoji>',
    "STATUS_ACTIVE": '<tg-emoji emoji-id="5334863583706622360">🟢</tg-emoji>',
    "STATUS_INACTIVE": '<tg-emoji emoji-id="5992531108036614018">🔴</tg-emoji>',
    "STATUS_PENDING": '<tg-emoji emoji-id="5334804600920747400">⏳</tg-emoji>',
    "CHECK": '<tg-emoji emoji-id="5309745068771415716">✅</tg-emoji>',
    "CROSS": '<tg-emoji emoji-id="5420282000663669874">🚫</tg-emoji>',
    "KEY": '<tg-emoji emoji-id="5334761857406215819">🔑</tg-emoji>',
    "LOCK": '<tg-emoji emoji-id="5296369303661067030">🔒</tg-emoji>',
    "VIDEO": '<tg-emoji emoji-id="5884351885556585857">🎥</tg-emoji>',
    "CAMERA": '<tg-emoji emoji-id="5884351885556585857">🎥</tg-emoji>',
    "GLOBE": '<tg-emoji emoji-id="5942734685976138521">🌐</tg-emoji>',
    "PHONE": '<tg-emoji emoji-id="5420316287387599239">📱</tg-emoji>',
    "CHAT": '<tg-emoji emoji-id="5443038326535759644">💬</tg-emoji>',
    "IDEA": '<tg-emoji emoji-id="5422439311196834318">💡</tg-emoji>',
    "POINT_R": '<tg-emoji emoji-id="5992424562782903277">➡️</tg-emoji>',
    "PIN": '<tg-emoji emoji-id="5397782960512444700">📌</tg-emoji>',
    "WAVE": '<tg-emoji emoji-id="5310177340049890783">👋</tg-emoji>',
    "SPARKLES": '<tg-emoji emoji-id="5325547803936572038">✨</tg-emoji>',
    "FLOWER": '<tg-emoji emoji-id="5325547803936572038">✨</tg-emoji>',
    "CLIPBOARD": '<tg-emoji emoji-id="5805382340519664323">📁</tg-emoji>',
    "NUM_1": '<tg-emoji emoji-id="6219525412439984045">1️⃣</tg-emoji>',
    "NUM_2": '<tg-emoji emoji-id="6222029992553875665">2️⃣</tg-emoji>',
    "NUM_3": '<tg-emoji emoji-id="6219618059179526172">3️⃣</tg-emoji>',
    "NUM_4": '<tg-emoji emoji-id="6219826747345471627">4️⃣</tg-emoji>',
    "NUM_5": '<tg-emoji emoji-id="6035231690073314447">5️⃣</tg-emoji>',
    "ROCKET": '<tg-emoji emoji-id="5334949873894565190">🚀</tg-emoji>',
    "CROWN": '<tg-emoji emoji-id="5431719150680581432">👑</tg-emoji>',
    "SYNC": '<tg-emoji emoji-id="5334804600920747400">🔄</tg-emoji>'
})

class SafeIconDict(dict):
    def __missing__(self, key):
        return ""
    def __getitem__(self, key):
        return super().get(key, "")

TG_ICONS = SafeIconDict({
    "GLOBE": "5942734685976138521",
    "MONEY": "5417924076503062111",
    "SHIELD": "5251203410396458957",
    "TIME": "5334804600920747400",
    "CHART": "5310079857177173730",
    "DOC": "5805382340519664323",
    "OFERTA": "5805382340519664323",
    "DEV": "5420385217317728787",
    "ADMIN": "5420385217317728787",
    "WRITE": "5229066410218527157",
    "BACK": "5994729066140276639",
    "CHAT": "5443038326535759644",
    "PHONE": "5420316287387599239",
    "STAR": "6028338546736107668",
    "CHECK": "5309745068771415716",
    "KEY": "5334761857406215819",
    "LOCK": "5296369303661067030",
    "ROCKET": "5420422570648304501",
    "LIGHTNING": "5884428842780594914",
    "ALERT": "5395695537687123235",
    "HOME": "5235882793900188063",
    "CROSS": "5420282000663669874",
    "TEACHER": "5334943040601598580",
    "SCHOOL": "5235882793900188063",
    "CROWN": "5431719150680581432"
})

STATIC_MAP = {
    '🎉': '<tg-emoji emoji-id="5325547803936572038">✨</tg-emoji>',
    '💪': '<tg-emoji emoji-id="5334827944067999533">⚡</tg-emoji>',
    '➕': '<tg-emoji emoji-id="5309745068771415716">✅</tg-emoji>',
    '⏳': '<tg-emoji emoji-id="5334804600920747400">⏳</tg-emoji>',
    '🎓': '<tg-emoji emoji-id="5335041554266481048">👨‍🎓</tg-emoji>',
    '👨‍🎓': '<tg-emoji emoji-id="5335041554266481048">👨‍🎓</tg-emoji>',
    '🧑‍🏫': '<tg-emoji emoji-id="5334943040601598580">🧑‍🏫</tg-emoji>',
    '🏫': '<tg-emoji emoji-id="5235882793900188063">🏠</tg-emoji>',
    '🏢': '<tg-emoji emoji-id="5309848534533579411">📦</tg-emoji>',
    '🌸': '<tg-emoji emoji-id="5325547803936572038">✨</tg-emoji>',
    '📋': '<tg-emoji emoji-id="5805382340519664323">📁</tg-emoji>',
    '📸': '<tg-emoji emoji-id="5884351885556585857">🎥</tg-emoji>',
    '🎥': '<tg-emoji emoji-id="5884351885556585857">🎥</tg-emoji>',
    '📹': '<tg-emoji emoji-id="5884351885556585857">🎥</tg-emoji>',
    '⏱️': '<tg-emoji emoji-id="5334804600920747400">⏱</tg-emoji>',
    '⏱': '<tg-emoji emoji-id="5334804600920747400">⏱</tg-emoji>',
    '⚡': '<tg-emoji emoji-id="5334827944067999533">⚡</tg-emoji>',
    '🛡️': '<tg-emoji emoji-id="5251203410396458957">🛡</tg-emoji>',
    '🛡': '<tg-emoji emoji-id="5251203410396458957">🛡</tg-emoji>',
    '🛑': '<tg-emoji emoji-id="5992531108036614018">🔴</tg-emoji>',
    '🔴': '<tg-emoji emoji-id="5992531108036614018">🔴</tg-emoji>',
    '🟢': '<tg-emoji emoji-id="5334863583706622360">🟢</tg-emoji>',
    '📊': '<tg-emoji emoji-id="5310079857177173730">📊</tg-emoji>',
    '📅': '<tg-emoji emoji-id="5334804600920747400">⏱</tg-emoji>',
    'ℹ️': '<tg-emoji emoji-id="5397782960512444700">📌</tg-emoji>',
    'ℹ': '<tg-emoji emoji-id="5397782960512444700">📌</tg-emoji>',
    '💰': '<tg-emoji emoji-id="5417924076503062111">💰</tg-emoji>',
    '⭐': '<tg-emoji emoji-id="6028338546736107668">⭐</tg-emoji>',
    '⭐️': '<tg-emoji emoji-id="6028338546736107668">⭐</tg-emoji>',
    '1️⃣': '<tg-emoji emoji-id="6219525412439984045">1️⃣</tg-emoji>',
    '2️⃣': '<tg-emoji emoji-id="6222029992553875665">2️⃣</tg-emoji>',
    '3️⃣': '<tg-emoji emoji-id="6219618059179526172">3️⃣</tg-emoji>',
    '4️⃣': '<tg-emoji emoji-id="6219826747345471627">4️⃣</tg-emoji>',
    '5️⃣': '<tg-emoji emoji-id="6035231690073314447">5️⃣</tg-emoji>',
    '👨‍💻': '<tg-emoji emoji-id="5420385217317728787">👨‍💻</tg-emoji>',
    '🧑‍💻': '<tg-emoji emoji-id="5420385217317728787">👨‍💻</tg-emoji>',
    '💬': '<tg-emoji emoji-id="5443038326535759644">💬</tg-emoji>',
    '📞': '<tg-emoji emoji-id="5420316287387599239">📱</tg-emoji>',
    '📱': '<tg-emoji emoji-id="5420316287387599239">📱</tg-emoji>',
    '🌐': '<tg-emoji emoji-id="5942734685976138521">🌐</tg-emoji>',
    '📜': '<tg-emoji emoji-id="5805382340519664323">📁</tg-emoji>',
    '✍️': '<tg-emoji emoji-id="5229066410218527157">📝</tg-emoji>',
    '✍': '<tg-emoji emoji-id="5229066410218527157">📝</tg-emoji>',
    '◀️': '<tg-emoji emoji-id="5994729066140276639">◀️</tg-emoji>',
    '◀': '<tg-emoji emoji-id="5994729066140276639">◀️</tg-emoji>',
    '⬇️': '<tg-emoji emoji-id="5992424562782903277">➡️</tg-emoji>',
    '⬇': '<tg-emoji emoji-id="5992424562782903277">➡️</tg-emoji>',
    '💡': '<tg-emoji emoji-id="5422439311196834318">💡</tg-emoji>',
    '🚀': '<tg-emoji emoji-id="5334949873894565190">🚀</tg-emoji>',
    '👋': '<tg-emoji emoji-id="5310177340049890783">👋</tg-emoji>',
    '✅': '<tg-emoji emoji-id="5309745068771415716">✅</tg-emoji>',
    '❌': '<tg-emoji emoji-id="5420282000663669874">🚫</tg-emoji>',
    '🚫': '<tg-emoji emoji-id="5420282000663669874">🚫</tg-emoji>',
    '⚠️': '<tg-emoji emoji-id="5395695537687123235">🚨</tg-emoji>',
    '⚠': '<tg-emoji emoji-id="5395695537687123235">🚨</tg-emoji>',
    '🚨': '<tg-emoji emoji-id="5395695537687123235">🚨</tg-emoji>',
    '👤': '<tg-emoji emoji-id="5420385217317728787">👨‍💻</tg-emoji>',
    '🔑': '<tg-emoji emoji-id="5334761857406215819">🔑</tg-emoji>',
    '🔐': '<tg-emoji emoji-id="5296369303661067030">🔒</tg-emoji>',
    '🔒': '<tg-emoji emoji-id="5296369303661067030">🔒</tg-emoji>',
    '💾': '<tg-emoji emoji-id="5805382340519664323">📁</tg-emoji>',
    '🤖': '<tg-emoji emoji-id="5228776504221016459">🤖</tg-emoji>',
    '🖱️': '<tg-emoji emoji-id="5420482786089790343">💻</tg-emoji>',
    '🖱': '<tg-emoji emoji-id="5420482786089790343">💻</tg-emoji>',
    '🏠': '<tg-emoji emoji-id="5235882793900188063">🏠</tg-emoji>',
    '✨': '<tg-emoji emoji-id="5325547803936572038">✨</tg-emoji>',
    '🔥': '<tg-emoji emoji-id="5235946617114237763">🔥</tg-emoji>',
    '👑': '<tg-emoji emoji-id="5431719150680581432">👑</tg-emoji>',
    '🔄': '<tg-emoji emoji-id="5334804600920747400">🔄</tg-emoji>',
    '⚙️': '<tg-emoji emoji-id="5341715473882955310">⚙️</tg-emoji>',
    '⚙': '<tg-emoji emoji-id="5341715473882955310">⚙️</tg-emoji>',
    '🔗': '<tg-emoji emoji-id="5418297536794355346">🔗</tg-emoji>',
    '📌': '<tg-emoji emoji-id="5397782960512444700">📌</tg-emoji>',
    '🔘': '<tg-emoji emoji-id="5397782960512444700">📌</tg-emoji>',
    '📥': '<tg-emoji emoji-id="5776182936638329359">📥</tg-emoji>',
    '📤': '<tg-emoji emoji-id="6043874504302661409">📤</tg-emoji>',
    '❤️': '<tg-emoji emoji-id="5229165091387120427">❤️</tg-emoji>',
    '❤': '<tg-emoji emoji-id="5229165091387120427">❤️</tg-emoji>',
    '🎁': '<tg-emoji emoji-id="5420255182887873220">🎁</tg-emoji>',
    '💎': '<tg-emoji emoji-id="5427168083074628963">💎</tg-emoji>',
    '📁': '<tg-emoji emoji-id="5805382340519664323">📁</tg-emoji>',
    '➡️': '<tg-emoji emoji-id="5992424562782903277">➡️</tg-emoji>',
    '➡': '<tg-emoji emoji-id="5992424562782903277">➡️</tg-emoji>',
    '👇': '<tg-emoji emoji-id="5992424562782903277">➡️</tg-emoji>',
    '👉': '<tg-emoji emoji-id="5235882793900188063">👉</tg-emoji>',
    '📖': '<tg-emoji emoji-id="6039584437564347225">📖</tg-emoji>',
    '🗑️': '<tg-emoji emoji-id="5395695537687123235">🚨</tg-emoji>',
    '🗑': '<tg-emoji emoji-id="5395695537687123235">🚨</tg-emoji>',
    '🧹': '<tg-emoji emoji-id="5334804600920747400">🔄</tg-emoji>',
    '📦': '<tg-emoji emoji-id="5309848534533579411">📦</tg-emoji>'
}

STATIC_REGEX = re.compile('|'.join(re.escape(k) for k in sorted(STATIC_MAP.keys(), key=len, reverse=True)))
EMOJI_PATTERN = re.compile(
    r'('
    r'[\U0001F300-\U0001FAFF]'  # Misc symbols, pictographs, transport, emoticons, symbols ext, geometric shapes ext
    r'|[\U0001F1E6-\U0001F1FF]' # Flags (regional indicators)
    r'|[\U0001F004\U0001F0CF]'  # Mahjong, Playing Card
    r'|[\u2600-\u27bf]'         # Misc symbols, dingbats
    r'|[\u2300-\u23ff]'         # Misc technical
    r'|[\u2b00-\u2bff]'         # Misc symbols and arrows
    r'|[\u25a0-\u25ff]'         # Geometric shapes
    r'|[\u2190-\u21ff]'         # Arrows
    r'|[\u2100-\u214f]'         # Letterlike symbols
    r'|[\u20d0-\u20ff]'         # Combining enclosing keycap
    r'|[\u200d\ufe0f]'          # ZWJ, variation selector
    r')'
)

def clean_custom_emojis(text: str) -> str:
    if not text:
        return text
    parts = re.split(r'(<tg-emoji\s+emoji-id=\"\d+\">.*?</tg-emoji>)', str(text))
    result = []
    for p in parts:
        if p.startswith('<tg-emoji'):
            result.append(p)
        else:
            subbed = STATIC_REGEX.sub(lambda m: STATIC_MAP[m.group(0)], p)
            inner_parts = re.split(r'(<tg-emoji\s+emoji-id=\"\d+\">.*?</tg-emoji>)', subbed)
            for ip in inner_parts:
                if ip.startswith('<tg-emoji'):
                    result.append(ip)
                else:
                    result.append(EMOJI_PATTERN.sub('', ip))
    return ''.join(result)

def clean_button_text(text: str, default_icon: str = None) -> tuple[str, str | None]:
    if not text:
        return text, default_icon
    icon_id = default_icon
    if icon_id:
        m = re.search(r'emoji-id="(\d+)"', str(icon_id))
        if m:
            icon_id = m.group(1)
    if not icon_id:
        for st in sorted(STATIC_MAP.keys(), key=len, reverse=True):
            if st in text:
                m = re.search(r'emoji-id=\"(\d+)\"', STATIC_MAP[st])
                if m:
                    icon_id = m.group(1)
                    break
    clean = EMOJI_PATTERN.sub('', str(text))
    clean = re.sub(r'\s+', ' ', clean).strip()
    clean = clean.replace('[ ', '[').replace(' ]', ']').replace('()', '').strip()
    return clean or text, icon_id

def sanitize_inline_keyboard(keyboard_rows):
    if not isinstance(keyboard_rows, list):
        return
    for row in keyboard_rows:
        if isinstance(row, list):
            for btn in row:
                if isinstance(btn, dict) and 'text' in btn:
                    clean_txt, icon_id = clean_button_text(btn['text'], btn.get('icon_custom_emoji_id'))
                    btn['text'] = clean_txt
                    if icon_id:
                        btn['icon_custom_emoji_id'] = icon_id

# Monkey patch Telegram Bot API to guarantee 100% custom emojis
try:
    from telegram import Bot, InlineKeyboardMarkup
    _orig_ikm_to_dict = InlineKeyboardMarkup.to_dict
    def _patched_ikm_to_dict(self, *args, **kwargs):
        d = _orig_ikm_to_dict(self, *args, **kwargs)
        if isinstance(d, dict) and "inline_keyboard" in d:
            sanitize_inline_keyboard(d["inline_keyboard"])
        return d
    InlineKeyboardMarkup.to_dict = _patched_ikm_to_dict

    _orig_bot_post = Bot._post
    async def _patched_bot_post(self, endpoint: str, data: dict = None, **kwargs):
        if data:
            if "text" in data and isinstance(data["text"], str):
                if endpoint == "answerCallbackQuery":
                    data["text"] = EMOJI_PATTERN.sub('', data["text"]).strip()
                else:
                    data["text"] = clean_custom_emojis(data["text"])
                    if "<tg-emoji" in data["text"]:
                        data["parse_mode"] = "HTML"
            if "caption" in data and isinstance(data["caption"], str):
                data["caption"] = clean_custom_emojis(data["caption"])
                if "<tg-emoji" in data["caption"]:
                    data["parse_mode"] = "HTML"
            if "reply_markup" in data and isinstance(data["reply_markup"], dict):
                if "inline_keyboard" in data["reply_markup"]:
                    sanitize_inline_keyboard(data["reply_markup"]["inline_keyboard"])
        return await _orig_bot_post(self, endpoint, data, **kwargs)
    Bot._post = _patched_bot_post
except Exception:
    pass



