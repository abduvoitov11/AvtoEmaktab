import os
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
    ContextTypes
)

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
            InlineKeyboardButton("Ommaviy Oferta", url=OFERTA_URL, icon_custom_emoji_id=config.TG_ICONS["DOC"]),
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
                t_name = t.get("name", user_first_name)
                t_cls = t.get("class", "")
                cnt = t.get("students_count", 0)
                exp = t.get("expires_at", "—")
                return (
                    f"🎉 <b>Assalomu alaykum, {t_name} ustoz!</b> 👋\n"
                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Siz <b>AvtoEmaktab</b> tizimida muvaffaqiyatli tanildingiz! 💪\n\n"
                    f"🏠 <b>Sizning sinfingiz:</b> <b>{t_cls}</b>\n"
                    f"🎓 <b>Biriktirilgan o'quvchilar:</b> <b>{cnt} nafar</b>\n"
                    f"⏱ <b>Monitoring faollik muddati:</b> <b>{exp} gacha</b>\n\n"
                    f"<i>Sinfingiz bo'yicha ma'lumotlar to'liq biriktirilgan. Xizmatimizdan foydalanishingiz mumkin!</i>"
                )
        except Exception:
            pass
    return (
        f"{config.TG_EMOJIS['GRAD']} <b>Assalomu alaykum, {user_first_name}!</b>\n"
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


def main():
    logger.info("AvtoEmaktab Telegram boti ishga tushirilmoqda...")
    app = ApplicationBuilder().token(config.BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("tariflar", tariflar_command))
    app.add_handler(CommandHandler("xavfsizlik", xavfsizlik_command))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("sayt", start_command))
    app.add_handler(CallbackQueryHandler(button_handler))

    logger.info("Bot tayyor! Polling boshlanmoqda...")
    app.run_polling()


if __name__ == "__main__":
    main()
