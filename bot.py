import os
import html
import json
import logging
import zoneinfo
from datetime import datetime
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    WebAppInfo,
    MenuButtonWebApp
)
from telegram.constants import ParseMode
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters
)

import config
from excel_importer import (
    import_students_from_excel,
    create_excel_template,
    parse_excel_file,
    save_students_to_database,
    load_json_file,
    TEACHERS_FILE
)

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

WEB_APP_URL = "https://avtoemaktab.vercel.app/"
OFERTA_URL = "https://avtoemaktab.vercel.app/oferta.html"
ADMIN_USERNAME = "Torabek_Abduvoitov"
ADMIN_PHONE = "+998 94 091 12 19"
ADMIN_PANEL_URL = "https://avtoemaktab.vercel.app/admin.html?key=ae_root_9940911219"


def get_main_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton(
                "Rasmiy Sayt (Web App)",
                web_app=WebAppInfo(url=WEB_APP_URL),
                icon_custom_emoji_id=config.TG_ICONS["GLOBE"]
            )
        ],
        [
            InlineKeyboardButton("Tariflar va Narxlar", callback_data="btn_tariffs", icon_custom_emoji_id=config.TG_ICONS["MONEY"]),
            InlineKeyboardButton("Anti-BAN Xavfsizligi", callback_data="btn_security", icon_custom_emoji_id=config.TG_ICONS["SHIELD"])
        ],
        [
            InlineKeyboardButton("26 Soat Tejamkorlik", callback_data="btn_timesaver", icon_custom_emoji_id=config.TG_ICONS["TIME"]),
            InlineKeyboardButton("Tizim Holati", callback_data="btn_status", icon_custom_emoji_id=config.TG_ICONS["CHART"])
        ],
        [
            InlineKeyboardButton("Excel Shablon", callback_data="btn_shablon", icon_custom_emoji_id=config.TG_ICONS["WRITE"]),
            InlineKeyboardButton("Ommaviy Oferta", url=OFERTA_URL, icon_custom_emoji_id=config.TG_ICONS["DOC"])
        ],
        [
            InlineKeyboardButton(
                "Adminga Yozish",
                url=f"https://t.me/{ADMIN_USERNAME}",
                icon_custom_emoji_id=config.TG_ICONS["DEV"]
            )
        ]
    ]
    return InlineKeyboardMarkup(keyboard)


def get_back_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton(
                "Rasmiy Sayt",
                web_app=WebAppInfo(url=WEB_APP_URL),
                icon_custom_emoji_id=config.TG_ICONS["GLOBE"]
            ),
            InlineKeyboardButton(
                "Oferta",
                url=OFERTA_URL,
                icon_custom_emoji_id=config.TG_ICONS["DOC"]
            ),
            InlineKeyboardButton(
                "Buyurtma",
                url=f"https://t.me/{ADMIN_USERNAME}?text=Assalomu%20alaykum!%20AvtoEmaktab%20xizmati%20bo'yicha%20buyurtma%20bermoqchiman.",
                icon_custom_emoji_id=config.TG_ICONS["WRITE"]
            )
        ],
        [
            InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=config.TG_ICONS["BACK"])
        ]
    ]
    return InlineKeyboardMarkup(keyboard)


def get_welcome_text(user_first_name: str, user_id: int = 0) -> str:
    teachers_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "teachers.json")
    if os.path.exists(teachers_file) and user_id:
        try:
            import json
            with open(teachers_file, "r", encoding="utf-8") as f:
                teachers = json.load(f)
            uid_str = str(user_id)
            if uid_str in teachers and uid_str != str(config.SUPER_ADMIN_ID):
                t = teachers[uid_str]
                t_name = html.escape(str(t.get("name", user_first_name)))
                t_cls = html.escape(str(t.get("class", "")))
                cnt = t.get("students_count", 0)
                exp = t.get("expires_at", "—")
                return (
                    f"{config.TG_EMOJIS['SPARKLES']} <b>Assalomu alaykum, {t_name} ustoz!</b> {config.TG_EMOJIS['WAVE']}\n"
                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Siz <b>AvtoEmaktab</b> tizimida muvaffaqiyatli tanildingiz! {config.TG_EMOJIS['LIGHTNING']}\n\n"
                    f"{config.TG_EMOJIS['SCHOOL']} <b>Sizning sinfingiz:</b> <b>{t_cls}</b>\n"
                    f"{config.TG_EMOJIS['GRAD']} <b>Biriktirilgan o'quvchilar:</b> <b>{cnt} nafar</b>\n"
                    f"{config.TG_EMOJIS['TIME']} <b>Monitoring faollik muddati:</b> <b>{exp} gacha</b>\n\n"
                    f"{config.TG_EMOJIS['DOC']} <b>O'quvchi qo'shish:</b> Excel (.xlsx) faylingizni to'g'ridan-to'g'ri botga yuborsangiz, bot o'quvchilarni sinfingizga avtomatik qo'shadi! Namunaviy fayl: /shablon"
                )
        except Exception:
            pass
    safe_name = html.escape(str(user_first_name or "Hurmatli Ustoz"))
    return (
        f"{config.TG_EMOJIS['GRAD']} <b>Assalomu alaykum, {safe_name}!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>AvtoEmaktab</b> — eMaktab.uz tizimi uchun aqlli avtomatlashtirish va monitoring rasmiy botiga xush kelibsiz!\n\n"
        f"{config.TG_EMOJIS['LIGHTNING']} <b>Xizmatimiz nima qiladi?</b>\n"
        f"Har kuni dars jadvalingiz tugashi bilanoq o'quvchilar profilingizga insoniy usulda kirilib, jurnallar tekshiriladi hamda shaxsiy Telegramingizga <b>1080p HD video va foto hisoboti</b> yetkaziladi.\n\n"
        f"{config.TG_EMOJIS['SHIELD']} <b>Ishonchli Anti-BAN Himoyasi</b> (Tungi taqiq xavfsizligi)\n"
        f"{config.TG_EMOJIS['TIME']} <b>Har oyda 26 soat</b> qimmatli vaqtingizni va asabingizni tejang!\n\n"
        f"<i>Quyidagi tugmalar orqali xizmat bilan to'liq tanishing yoki buyurtma bering:</i> {config.TG_EMOJIS['POINT_R']}"
    )


def get_tariffs_text() -> str:
    return (
        f"{config.TG_EMOJIS['MONEY']} <b>AvtoEmaktab Shaffof Tariflari:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"{config.TG_EMOJIS['STAR']} <b>1. SINF RAHBAR (Eng Ommabop):</b>\n"
        f"• Narxi: <b>1 000 so'm / 1 o'quvchiga</b>\n"
        f"• O'quvchilar soni 50 tadan oshmasligi kerak\n"
        f"• Masalan: 30 ta o'quvchi = <b>30 000 so'm / oyiga</b>\n"
        f"• Kunlik 1080p HD Video + Rasm hisoboti\n"
        f"• Ishonchli Anti-BAN va Tungi Taqiq himoyasi\n"
        f"• <i>26 soat qimmatli vaqtingiz tejaladi!</i>\n\n"
        f"{config.TG_EMOJIS['SCHOOL']} <b>2. KATTA PAKET (2 - 5 ta sinf):</b>\n"
        f"• Narxi: Kelishilgan narxda (Chegirma bilan)\n"
        f"• Har bir ustozga faqat o'z sinfi hisoboti\n"
        f"• Alohida guruhlangan Telegram albom\n\n"
        f"{config.TG_EMOJIS['CHECK']} <b>3. BUTUN MAKTAB:</b>\n"
        f"• Narxi: <b>$240 / oyiga</b> (To'lov O'zR MB kursi bo'yicha so'mda)\n"
        f"• 30 tagacha sinflar va ulardagi barcha ota-onalar\n"
        f"• To'liq maktab monitoringi va nazorati"
    )


def get_security_text() -> str:
    return (
        f"{config.TG_EMOJIS['SHIELD']} <b>Anti-BAN va Tungi Taqiq Xavfsizlik Tizimi:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"{config.TG_EMOJIS['NUM_1']} <b>21:45 - 07:00 Tungi Taqiq Himoyasi:</b>\n"
        f"eMaktab.uz tizimi o'qituvchi va o'quvchilar tungi soatlarda kirmasligini nazorat qiladi. Shu sababli botimiz soat 21:45 dan 07:00 gacha har qanday kirishni avtomatik to'xtatadi.\n\n"
        f"{config.TG_EMOJIS['NUM_2']} <b>Insoniy Klaviatura Simulyatsiyasi (Playwright):</b>\n"
        f"Tizim harflarni robotdek bir zumda emas, inson barmoqlari tezligida (60-110ms tasodifiy kechikish bilan) kiritadi.\n\n"
        f"{config.TG_EMOJIS['NUM_3']} <b>Maxfiylik va Shifrlash:</b>\n"
        f"Sizning hisobingiz faqat o'zingizga tegishli bo'lib, uchinchi shaxslarga berilmaydi va faqat server lokal xotirasida xavfsiz ishlatiladi."
    )


def get_timesaver_text() -> str:
    return (
        f"{config.TG_EMOJIS['TIME']} <b>Har oyda 26 soat qanday tejaladi?</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"Har bir sinf rahbari kuniga o'rtacha <b>50 daqiqa</b> vaqtini:\n"
        f"• eMaktab saytiga kirish va yuklanishini kutishga;\n"
        f"• 30+ o'quvchining baholari qo'yilganini tekshirishga;\n"
        f"• Qolib ketgan darslarni qidirishga sarflaydi.\n\n"
        f"{config.TG_EMOJIS['CHART']} <b>Bir oyda:</b> 26 ish kuni × 1 soat = <b>26 soat!</b>\n"
        f"Bu 3 dan ortiq to'liq ish kuni degani!\n\n"
        f"{config.TG_EMOJIS['IDEA']} <b>AvtoEmaktab bilan:</b>\n"
        f"Dars tugashi bilanoq shaxsiy Telegramingizga tayyor hisobot keladi. Siz bu vaqtni dam olishga, o'zingizga va oilangizga bag'ishlaysiz!"
    )


def get_status_text() -> str:
    tashkent_tz = zoneinfo.ZoneInfo("Asia/Tashkent")
    now = datetime.now(tashkent_tz)
    is_curfew = config.is_curfew_time(now)

    if is_curfew:
        status_badge = f"{config.TG_EMOJIS['STOP']} <b>TUNGI TAQIQ FAOL</b> (Dam olish rejimi)"
        status_desc = "21:45 - 07:00 oralig'ida login qilish xavfsizlik yuzasidan to'xtatilgan."
    else:
        status_badge = f"{config.TG_EMOJIS['STATUS_ACTIVE']} <b>KUNDUZGI MONITORING FAOL</b>"
        status_desc = "Jadvallar bo'yicha hisobotlar qabul qilinmoqda."

    return (
        f"{config.TG_EMOJIS['CHART']} <b>AvtoEmaktab Tizim Monitoringi:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"{config.TG_EMOJIS['TIME']} Hozirgi Toshkent vaqti: <b>{now.strftime('%H:%M:%S')}</b>\n"
        f"{config.TG_EMOJIS['TIME']} Sana: <b>{now.strftime('%Y-%m-%d')}</b>\n"
        f"{config.TG_EMOJIS['LIGHTNING']} Holat: {status_badge}\n\n"
        f"{config.TG_EMOJIS['PIN']} {status_desc}\n\n"
        f"<i>Xizmat serverlari 24/7 rejimida uzluksiz ishlamoqda.</i>"
    )


def get_admin_text() -> str:
    return (
        f"{config.TG_EMOJIS['DEV']} <b>Bog'lanish va Qo'llab-quvvatlash:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"Savollaringiz, takliflaringiz yoki yangi sinfni ulash bo'yicha to'g'ridan-to'g'ri administratorga murojaat qiling:\n\n"
        f"{config.TG_EMOJIS['CHAT']} <b>Telegram:</b> @{ADMIN_USERNAME}\n"
        f"{config.TG_EMOJIS['PHONE']} <b>Telefon:</b> {ADMIN_PHONE}\n"
        f"{config.TG_EMOJIS['GLOBE']} <b>Sayt:</b> {WEB_APP_URL}\n"
        f"{config.TG_EMOJIS['DOC']} <b>Ommaviy Oferta:</b> {OFERTA_URL}\n\n"
        f"<i>Ish vaqti: 08:00 dan 21:00 gacha har kuni.</i>"
    )


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user and user.id:
        try:
            await context.bot.set_chat_menu_button(
                chat_id=user.id,
                menu_button=MenuButtonWebApp(text="AvtoEmaktab", web_app=WebAppInfo(url=WEB_APP_URL))
            )
        except Exception:
            pass
    name = user.first_name if user else "Hurmatli Ustoz"
    user_id = user.id if user else 0
    await update.message.reply_text(
        text=get_welcome_text(name, user_id),
        reply_markup=get_main_keyboard(),
        parse_mode=ParseMode.HTML
    )


async def tariflar_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        text=get_tariffs_text(),
        reply_markup=get_back_keyboard(),
        parse_mode=ParseMode.HTML
    )


async def xavfsizlik_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        text=get_security_text(),
        reply_markup=get_back_keyboard(),
        parse_mode=ParseMode.HTML
    )


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        text=get_status_text(),
        reply_markup=get_back_keyboard(),
        parse_mode=ParseMode.HTML
    )


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [
            InlineKeyboardButton("Adminga Yozish", url=f"https://t.me/{ADMIN_USERNAME}", icon_custom_emoji_id=config.TG_ICONS["DEV"]),
            InlineKeyboardButton("Oferta", url=OFERTA_URL, icon_custom_emoji_id=config.TG_ICONS["DOC"])
        ],
        [
            InlineKeyboardButton("Asosiy Menyu", callback_data="btn_main_menu", icon_custom_emoji_id=config.TG_ICONS["BACK"])
        ]
    ]
    await update.message.reply_text(
        text=get_admin_text(),
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.HTML
    )


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    data = query.data
    user = update.effective_user
    name = user.first_name if user else "Hurmatli Ustoz"
    user_id = user.id if user else 0

    if data == "btn_main_menu":
        await query.edit_message_text(
            text=get_welcome_text(name, user_id),
            reply_markup=get_main_keyboard(),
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
    elif data == "btn_shablon":
        template_path = create_excel_template()
        caption = (
            f"{config.TG_EMOJIS['DOC']} <b>O'quvchilar ro'yxati uchun namunaviy Excel shablon</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"Ushbu faylga o'quvchilar <b>Login</b> va <b>Parollarini</b> kiritib, botga qayta jo'natsangiz kifoya."
        )
        with open(template_path, "rb") as f:
            await query.message.reply_document(
                document=f,
                filename="shablon_sinf.xlsx",
                caption=caption,
                parse_mode=ParseMode.HTML
            )
    elif data.startswith("adm_cls:"):
        cls_name = data.split("adm_cls:", 1)[1]
        import_info = context.user_data.get("admin_import")
        if not import_info:
            return await query.edit_message_text(f"{config.TG_EMOJIS['ALERT']} Import muddati tugagan yoki bekor qilingan. Excel faylni qayta yuboring.")

        context.user_data["admin_import"]["selected_class"] = cls_name
        context.user_data["admin_import_step"] = "waiting_teacher"

        teachers = load_json_file(TEACHERS_FILE, default={})
        keyboard = get_admin_teacher_keyboard(teachers)

        await query.edit_message_text(
            f"{config.TG_EMOJIS['SCHOOL']} <b>Tanlangan sinf:</b> <b>{cls_name}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"{config.TG_EMOJIS['NUM_2']} <b>2-QADAM:</b> Ushbu sinfga <b>qaysi ustoz</b> mas'ul etib biriktirilsin?\n\n"
            f"<i>Quyidagi ustozlardan birini tanlang yoki yangi ism yozib yuboring:</i>",
            reply_markup=keyboard,
            parse_mode=ParseMode.HTML
        )
    elif data == "adm_cls_custom":
        context.user_data["admin_import_step"] = "waiting_class_text"
        await query.edit_message_text(
            f"{config.TG_EMOJIS['WRITE']} <b>Yangi sinf nomini kiriting:</b>\n\n"
            f"Masalan: <code>8-A</code> yoki <code>11-B</code> deb yozib yuboring.",
            parse_mode=ParseMode.HTML
        )
    elif data.startswith("adm_tch:"):
        tid = data.split("adm_tch:", 1)[1]
        import_info = context.user_data.get("admin_import")
        if not import_info:
            return await query.edit_message_text(f"{config.TG_EMOJIS['ALERT']} Import muddati tugagan. Excel faylni qayta yuboring.")

        teachers = load_json_file(TEACHERS_FILE, default={})
        t_info = teachers.get(tid, {})
        t_name = t_info.get("name", "Ustoz")
        t_cid = int(tid) if tid.isdigit() else config.SUPER_ADMIN_ID

        selected_class = import_info.get("selected_class", "Noma'lum")
        students_found = import_info.get("students", [])

        result = save_students_to_database(
            students_data=students_found,
            target_class=selected_class,
            teacher_name=t_name,
            teacher_chat_id=t_cid
        )

        context.user_data.pop("admin_import", None)
        context.user_data.pop("admin_import_step", None)

        added = result.get("added_count", 0)
        skipped = result.get("skipped_count", 0)
        upd_p = result.get("updated_passwords", 0)
        total_cls = result.get("total_class_students", 0)
        preview = result.get("preview", [])

        preview_text = ""
        if preview:
            preview_text = f"\n\n{config.TG_EMOJIS['DOC']} <b>Qo'shilganlardan namunalar:</b>\n" + "\n".join(f"• {html.escape(str(name))}" for name in preview)

        info_notes = []
        if skipped > 0:
            info_notes.append(f"{config.TG_EMOJIS['ALERT']} <b>Mavjud bo'lgani uchun o'tkazildi:</b> <b>{skipped} nafar</b>")
        if upd_p > 0:
            info_notes.append(f"{config.TG_EMOJIS['KEY']} <b>Paroli yangilandi:</b> <b>{upd_p} nafar</b>")
        extra_text = ("\n" + "\n".join(info_notes)) if info_notes else ""

        response_text = (
            f"{config.TG_EMOJIS['SPARKLES']} <b>ADMIN: O'QUVCHILAR MUVAFFAQIYATLI QO'SHILDI!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"{config.TG_EMOJIS['SCHOOL']} <b>Sinf:</b> <b>{selected_class}</b>\n"
            f"{config.TG_EMOJIS['TEACHER']} <b>Mas'ul ustoz:</b> <b>{t_name}</b>\n"
            f"{config.TG_EMOJIS['CHECK']} <b>Yangi qo'shildi:</b> <b>{added} nafar</b>"
            f"{extra_text}\n"
            f"{config.TG_EMOJIS['GRAD']} <b>Sinfdagi jami o'quvchilar:</b> <b>{total_cls} nafar</b>"
            f"{preview_text}\n\n"
            f"{config.TG_EMOJIS['CHECK']} <i>O'quvchilar tizimga kiritildi va monitoringga ulandi!</i>"
        )
        await query.edit_message_text(response_text, parse_mode=ParseMode.HTML)
    elif data == "adm_tch_custom":
        context.user_data["admin_import_step"] = "waiting_teacher_text"
        await query.edit_message_text(
            f"{config.TG_EMOJIS['WRITE']} <b>Ustoz ism-sharifini kiriting:</b>\n\n"
            f"Masalan: <code>Gulbahor opa</code> deb yozib yuboring.",
            parse_mode=ParseMode.HTML
        )
    elif data == "adm_cancel":
        context.user_data.pop("admin_import", None)
        context.user_data.pop("admin_import_step", None)
        await query.edit_message_text(f"{config.TG_EMOJIS['CROSS']} <b>O'quvchilarni yuklash bekor qilindi.</b>", parse_mode=ParseMode.HTML)


def get_admin_class_keyboard(teachers: dict) -> InlineKeyboardMarkup:
    classes = []
    for tid, t in teachers.items():
        cls_val = t.get("class", "").strip()
        if cls_val and cls_val != "Super Admin" and cls_val not in classes:
            classes.append(cls_val)

    buttons = []
    row = []
    for c in classes:
        row.append(InlineKeyboardButton(c, callback_data=f"adm_cls:{c}", icon_custom_emoji_id=config.TG_ICONS["SCHOOL"]))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)

    buttons.append([InlineKeyboardButton("Boshqa sinf yozish", callback_data="adm_cls_custom", icon_custom_emoji_id=config.TG_ICONS["WRITE"])])
    buttons.append([InlineKeyboardButton("Bekor qilish", callback_data="adm_cancel", icon_custom_emoji_id=config.TG_ICONS["CROSS"])])
    return InlineKeyboardMarkup(buttons)


def get_admin_teacher_keyboard(teachers: dict) -> InlineKeyboardMarkup:
    buttons = []
    for tid, t in teachers.items():
        tname = t.get("name", "Ustoz")
        tcls = t.get("class", "")
        if tcls == "Super Admin":
            label = f"{tname} (Admin)"
            icon = config.TG_ICONS["CROWN"]
        else:
            label = f"{tname} ({tcls})" if tcls else tname
            icon = config.TG_ICONS["TEACHER"]
        buttons.append([InlineKeyboardButton(label, callback_data=f"adm_tch:{tid}", icon_custom_emoji_id=icon)])

    buttons.append([InlineKeyboardButton("Boshqa ustoz yozish", callback_data="adm_tch_custom", icon_custom_emoji_id=config.TG_ICONS["WRITE"])])
    buttons.append([InlineKeyboardButton("Bekor qilish", callback_data="adm_cancel", icon_custom_emoji_id=config.TG_ICONS["CROSS"])])
    return InlineKeyboardMarkup(buttons)


async def shablon_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    template_path = create_excel_template()
    caption = (
        f"{config.TG_EMOJIS['DOC']} <b>O'quvchilar ro'yxati uchun namunaviy Excel shablon</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"{config.TG_EMOJIS['NUM_1']} Ushbu shablonni yuklab oling;\n"
        f"{config.TG_EMOJIS['NUM_2']} O'quvchilar <b>Login</b> va <b>Parollarini</b> kiriting;\n"
        f"{config.TG_EMOJIS['NUM_3']} To'ldirilgan faylni botga yuboring (fayl sifatida).\n\n"
        f"{config.TG_EMOJIS['CHECK']} Bot har bir o'quvchini avtomatik sinfingizga qo'shadi va hisobot beradi."
    )
    with open(template_path, "rb") as f:
        await update.message.reply_document(
            document=f,
            filename="shablon_sinf.xlsx",
            caption=caption,
            parse_mode=ParseMode.HTML
        )


async def document_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    doc = update.message.document
    if not doc or not doc.file_name:
        return

    fname = doc.file_name.lower()
    if not (fname.endswith(".xlsx") or fname.endswith(".xls")):
        return await update.message.reply_text(
            f"{config.TG_EMOJIS['ALERT']} <b>Noto'g'ri fayl formati!</b>\nIltimos, faqat Excel (.xlsx yoki .xls) formatidagi fayllarni yuboring.",
            parse_mode=ParseMode.HTML
        )

    uid_str = str(user.id)
    is_super_admin = (uid_str == str(config.SUPER_ADMIN_ID))
    teachers = load_json_file(TEACHERS_FILE, default={})
    teacher_info = teachers.get(uid_str)

    if not is_super_admin and not teacher_info:
        return await update.message.reply_text(
            f"{config.TG_EMOJIS['ALERT']} <b>Ruxsat etilmadi!</b>\nSiz tizimda ro'yxatdan o'tmagansiz. Faqat tasdiqlangan ustozlar yoki admin o'quvchi qo'sha oladi.",
            parse_mode=ParseMode.HTML
        )

    status_msg = await update.message.reply_text(
        f"{config.TG_EMOJIS['STATUS_PENDING']} <i>Fayl qabul qilindi, tekshirilmoqda...</i>",
        parse_mode=ParseMode.HTML
    )

    base_dir = os.path.dirname(os.path.abspath(__file__))
    temp_dir = os.path.join(base_dir, "temp_uploads")
    os.makedirs(temp_dir, exist_ok=True)
    temp_file = os.path.join(temp_dir, f"{user.id}_{int(datetime.now().timestamp())}_{doc.file_name}")

    try:
        tg_file = await context.bot.get_file(doc.file_id)
        await tg_file.download_to_drive(temp_file)

        # Faylni tekshirish va o'quvchilar ma'lumotlarini ajratib olish
        parse_res = parse_excel_file(temp_file)
        if not parse_res.get("success"):
            err_msg = parse_res.get("error", "Fayldan o'quvchilar ro'yxatini o'qib bo'lmadi.")
            return await status_msg.edit_text(
                f"{config.TG_EMOJIS['CROSS']} <b>Xatolik:</b>\n{err_msg}",
                parse_mode=ParseMode.HTML
            )

        students_found = parse_res["students"]
        total_found = len(students_found)

        # 1-HOLAT: RO'YXATDAN O'TGAN USTOZ YUKLADI
        # Agar oddiy ustoz yuborgan bo'lsa -> hech qanday savolsiz avtomatik o'zining sinfiga qo'shiladi!
        if not is_super_admin:
            target_class = teacher_info.get("class", "Noma'lum")
            teacher_name = teacher_info.get("name", user.first_name or "Ustoz")
            teacher_chat_id = user.id

            result = save_students_to_database(
                students_data=students_found,
                target_class=target_class,
                teacher_name=teacher_name,
                teacher_chat_id=teacher_chat_id
            )

            added = result.get("added_count", 0)
            skipped = result.get("skipped_count", 0)
            upd_p = result.get("updated_passwords", 0)
            total_cls = result.get("total_class_students", 0)
            preview = result.get("preview", [])

            preview_text = ""
            if preview:
                preview_text = f"\n\n{config.TG_EMOJIS['DOC']} <b>Qo'shilganlardan namunalar:</b>\n" + "\n".join(f"• {html.escape(str(name))}" for name in preview)

            info_notes = []
            if skipped > 0:
                info_notes.append(f"{config.TG_EMOJIS['ALERT']} <b>Mavjud bo'lgani uchun o'tkazildi:</b> <b>{skipped} nafar</b>")
            if upd_p > 0:
                info_notes.append(f"{config.TG_EMOJIS['KEY']} <b>Paroli yangilandi:</b> <b>{upd_p} nafar</b>")
            extra_text = ("\n" + "\n".join(info_notes)) if info_notes else ""

            response_text = (
                f"{config.TG_EMOJIS['SPARKLES']} <b>O'QUVCHILAR RO'YXATI MUVAFFAQIYATLI QABUL QILINDI!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"{config.TG_EMOJIS['SCHOOL']} <b>Sizning sinfingiz:</b> <b>{target_class}</b>\n"
                f"{config.TG_EMOJIS['TEACHER']} <b>Mas'ul:</b> <b>{teacher_name}</b>\n"
                f"{config.TG_EMOJIS['CHECK']} <b>Yangi qo'shildi:</b> <b>{added} nafar</b>"
                f"{extra_text}\n"
                f"{config.TG_EMOJIS['GRAD']} <b>Sinfdagi jami o'quvchilar:</b> <b>{total_cls} nafar</b>"
                f"{preview_text}\n\n"
                f"{config.TG_EMOJIS['CHECK']} <i>Tizim bazasi va o'quvchilar monitoringi yangilandi!</i>"
            )
            return await status_msg.edit_text(response_text, parse_mode=ParseMode.HTML)

        # 2-HOLAT: SUPER ADMIN YUKLADI
        # Admin yuklagan bo'lsa: undan avval Sinf, keyin Ustoz so'raladi
        context.user_data["admin_import"] = {
            "students": students_found,
            "file_name": doc.file_name
        }
        context.user_data["admin_import_step"] = "waiting_class"

        keyboard = get_admin_class_keyboard(teachers)
        admin_prompt = (
            f"{config.TG_EMOJIS['CHECK']} <b>Fayl tekshirildi:</b> <b>{total_found} nafar</b> o'quvchi ma'lumoti topildi!\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"{config.TG_EMOJIS['NUM_1']} <b>1-QADAM:</b> Ushbu o'quvchilar <b>qaysi sinfga</b> qo'shilsin?\n\n"
            f"<i>Quyidagi sinflardan birini tanlang yoki yangi sinf nomini yozib yuboring (Masalan: 8-A):</i>"
        )
        await status_msg.edit_text(admin_prompt, reply_markup=keyboard, parse_mode=ParseMode.HTML)

    except Exception as ex:
        logger.exception("Excel yuklashda xatolik: %s", ex)
        await status_msg.edit_text(f"{config.TG_EMOJIS['CROSS']} Faylni qayta ishlashda kutilmagan xatolik: {ex}")
    finally:
        if os.path.exists(temp_file):
            try:
                os.remove(temp_file)
            except Exception:
                pass


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    text = (update.message.text or "").strip()
    if not text:
        return

    step = context.user_data.get("admin_import_step")
    import_info = context.user_data.get("admin_import")

    if not step or not import_info:
        return

    teachers = load_json_file(TEACHERS_FILE, default={})

    if step in ("waiting_class", "waiting_class_text"):
        # Sinf kiritildi
        context.user_data["admin_import"]["selected_class"] = text
        context.user_data["admin_import_step"] = "waiting_teacher"

        keyboard = get_admin_teacher_keyboard(teachers)
        await update.message.reply_text(
            f"{config.TG_EMOJIS['SCHOOL']} <b>Tanlangan sinf:</b> <b>{text}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"{config.TG_EMOJIS['NUM_2']} <b>2-QADAM:</b> Ushbu sinfga <b>qaysi ustoz</b> mas'ul etib biriktirilsin?\n\n"
            f"<i>Quyidagi ustozlardan birini tanlang yoki yangi ism yozib yuboring:</i>",
            reply_markup=keyboard,
            parse_mode=ParseMode.HTML
        )

    elif step in ("waiting_teacher", "waiting_teacher_text"):
        # Ustoz ismi kiritildi
        selected_class = import_info.get("selected_class", "Noma'lum")
        students_found = import_info.get("students", [])

        # Agar kiritilgan ism mavjud ustozlar orasida bo'lsa, uning chat_id sini olamiz
        t_cid = config.SUPER_ADMIN_ID
        for tid, t in teachers.items():
            if t.get("name", "").strip().lower() == text.lower():
                if tid.isdigit():
                    t_cid = int(tid)
                break

        result = save_students_to_database(
            students_data=students_found,
            target_class=selected_class,
            teacher_name=text,
            teacher_chat_id=t_cid
        )

        context.user_data.pop("admin_import", None)
        context.user_data.pop("admin_import_step", None)

        added = result.get("added_count", 0)
        skipped = result.get("skipped_count", 0)
        upd_p = result.get("updated_passwords", 0)
        total_cls = result.get("total_class_students", 0)
        preview = result.get("preview", [])

        preview_text = ""
        if preview:
            preview_text = f"\n\n{config.TG_EMOJIS['DOC']} <b>Qo'shilganlardan namunalar:</b>\n" + "\n".join(f"• {html.escape(str(name))}" for name in preview)

        info_notes = []
        if skipped > 0:
            info_notes.append(f"{config.TG_EMOJIS['ALERT']} <b>Mavjud bo'lgani uchun o'tkazildi:</b> <b>{skipped} nafar</b>")
        if upd_p > 0:
            info_notes.append(f"{config.TG_EMOJIS['KEY']} <b>Paroli yangilandi:</b> <b>{upd_p} nafar</b>")
        extra_text = ("\n" + "\n".join(info_notes)) if info_notes else ""

        response_text = (
            f"{config.TG_EMOJIS['SPARKLES']} <b>ADMIN: O'QUVCHILAR MUVAFFAQIYATLI QO'SHILDI!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"{config.TG_EMOJIS['SCHOOL']} <b>Sinf:</b> <b>{selected_class}</b>\n"
            f"{config.TG_EMOJIS['TEACHER']} <b>Mas'ul ustoz:</b> <b>{text}</b>\n"
            f"{config.TG_EMOJIS['CHECK']} <b>Yangi qo'shildi:</b> <b>{added} nafar</b>"
            f"{extra_text}\n"
            f"{config.TG_EMOJIS['GRAD']} <b>Sinfdagi jami o'quvchilar:</b> <b>{total_cls} nafar</b>"
            f"{preview_text}\n\n"
            f"{config.TG_EMOJIS['CHECK']} <i>O'quvchilar tizimga kiritildi va monitoringga ulandi!</i>"
        )
        await update.message.reply_text(response_text, parse_mode=ParseMode.HTML)


def main():
    logger.info("AvtoEmaktab Telegram boti ishga tushirilmoqda...")
    app = ApplicationBuilder().token(config.BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("tariflar", tariflar_command))
    app.add_handler(CommandHandler("xavfsizlik", xavfsizlik_command))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("sayt", start_command))
    app.add_handler(CommandHandler("shablon", shablon_command))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.Document.ALL, document_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))

    logger.info("Bot tayyor! Polling boshlanmoqda...")
    app.run_polling()


if __name__ == "__main__":
    main()
