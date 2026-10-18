import os
import re
import json
import logging
from datetime import datetime
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STUDENTS_FILE = os.path.join(BASE_DIR, "students.json")
TEACHERS_FILE = os.path.join(BASE_DIR, "teachers.json")
TEMPLATE_FILE = os.path.join(BASE_DIR, "shablon_sinf.xlsx")


def create_excel_template(output_path: str = None) -> str:
    """O'qituvchilar va adminlar uchun sodda va qulay Excel shablon (Faqat Login va Parol)"""
    if not output_path:
        output_path = TEMPLATE_FILE

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "O'quvchilar Ro'yxati"

    # Sarlavhalar: Faqat T/r, Login, Parol
    headers = ["T/r", "Foydalanuvchi nomi (Login)", "Parol"]
    ws.append(headers)

    # Namunaviy ma'lumotlar
    samples = [
        [1, "ali.valiyev", "12345678"],
        [2, "ziyoda.karimova", "87654321"],
        [3, "jamshid.tursunov", "pass2026"]
    ]
    for row in samples:
        ws.append(row)

    # Stil va bezak
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")
    center_align = Alignment(horizontal="center", vertical="center")
    left_align = Alignment(horizontal="left", vertical="center")
    thin_border = Border(
        left=Side(style="thin", color="D9D9D9"),
        right=Side(style="thin", color="D9D9D9"),
        top=Side(style="thin", color="D9D9D9"),
        bottom=Side(style="thin", color="D9D9D9")
    )

    for col_num, cell in enumerate(ws[1], 1):
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = center_align

    for row in ws.iter_rows(min_row=2, max_row=len(samples) + 1):
        for idx, cell in enumerate(row):
            cell.border = thin_border
            if idx in (0, 2):  # T/r va Parol markazda
                cell.alignment = center_align
            else:  # Login chapda
                cell.alignment = left_align

    # Ustunlar kengligi
    col_widths = {"A": 8, "B": 32, "C": 20}
    for col_letter, width in col_widths.items():
        ws.column_dimensions[col_letter].width = width

    wb.save(output_path)
    logger.info("Sodda namuna shablon yaratildi: %s", output_path)
    return output_path


def load_json_file(file_path: str, default=None):
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.warning("Fayl o'qishda xato (%s): %s", file_path, e)
    return default if default is not None else []


def save_json_file(file_path: str, data):
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def parse_excel_file(file_path: str) -> dict:
    """
    Excel faylni ochib, tekshiradi va o'quvchilar ro'yxatini (Login, Parol) ajratib oladi.
    Keraksiz ustunlar (ID, Sinf, Telefon) bo'lsa ham e'tibor bermay, kerakli Login va Parolni topadi.
    """
    try:
        wb = openpyxl.load_workbook(file_path, data_only=True)
    except Exception as e:
        return {
            "success": False,
            "error": f"Excel faylini ochishda xatolik yuz berdi: {e}"
        }

    sheet = wb.active
    rows = list(sheet.iter_rows(values_only=True))
    if not rows or len(rows) < 2:
        return {
            "success": False,
            "error": "Excel fayl bo'sh yoki unda yetarli ma'lumot topilmadi."
        }

    # Sarlavhalar qatorini topish (odatda 0 yoki 1-qatorda)
    header_row_idx = 0
    for idx, r in enumerate(rows[:5]):
        cell_strs = [str(c).strip().lower() for c in r if c is not None]
        if any(any(k in c for k in ["login", "parol", "password", "f.i.sh", "foydalanuvchi"]) for c in cell_strs):
            header_row_idx = idx
            break

    header = [str(c).strip().lower() if c is not None else "" for c in rows[header_row_idx]]

    col_login = -1
    col_password = -1

    for idx, col_name in enumerate(header):
        if any(k in col_name for k in ["parol", "password", "kod", "pin"]):
            if col_password == -1:
                col_password = idx
        elif any(k in col_name for k in ["login", "foydalanuvchi nomi", "foydalanuvchi"]):
            if col_login == -1:
                col_login = idx

    # Agar alohida 'login' topilmasa, f.i.sh yoki ism ustunini login deb olamiz
    if col_login == -1:
        for idx, col_name in enumerate(header):
            if any(k in col_name for k in ["f.i.sh", "f.i.o", "ism", "student", "familiya"]):
                col_login = idx
                break

    # Standart pozitsiyalar: 0=T/r, 1=Login, 2=Parol
    if col_login == -1:
        col_login = 1 if len(header) > 1 else 0
    if col_password == -1 and len(header) > 2:
        col_password = 2

    parsed_students = []
    seen_in_file = set()

    for r_idx, r in enumerate(rows[header_row_idx + 1:], header_row_idx + 2):
        if not r or not any(r):
            continue

        raw_name = r[col_login] if col_login < len(r) and r[col_login] is not None else ""
        login_str = str(raw_name).strip()
        if not login_str:
            continue

        pwd_val = str(r[col_password]).strip() if (col_password != -1 and col_password < len(r) and r[col_password] is not None) else ""

        login_key = login_str.lower()
        if login_key in seen_in_file:
            continue
        seen_in_file.add(login_key)

        parsed_students.append({
            "login": login_str,
            "password": pwd_val
        })

    if not parsed_students:
        return {
            "success": False,
            "error": "Fayldan birorta ham yaroqli foydalanuvchi (Login) topilmadi."
        }

    return {
        "success": True,
        "students": parsed_students,
        "total_found": len(parsed_students),
        "preview": [s["login"] for s in parsed_students[:5]]
    }


def save_students_to_database(students_data: list, target_class: str, teacher_name: str, teacher_chat_id: int) -> dict:
    """
    O'quvchilar ro'yxatini berilgan Sinf va Ustoz ma'lumotlari bilan students.json va teachers.json ga saqlaydi.
    """
    students = load_json_file(STUDENTS_FILE, default=[])
    teachers = load_json_file(TEACHERS_FILE, default={})

    existing_logins = {str(s.get("login", "")).strip().lower() for s in students if s.get("login")}
    
    new_added = []
    skipped = []
    updated_passwords = 0
    today_str = datetime.now().strftime("%Y-%m-%d")

    for item in students_data:
        login_str = str(item.get("login", "")).strip()
        pwd_val = str(item.get("password", "")).strip()
        if not login_str:
            continue

        login_key = login_str.lower()
        if login_key in existing_logins:
            # Agar parol berilgan bo'lsa va mavjud paroldan farq qilsa, yangilaymiz
            if pwd_val:
                for s in students:
                    if str(s.get("login", "")).strip().lower() == login_key:
                        if s.get("password") != pwd_val:
                            s["password"] = pwd_val
                            updated_passwords += 1
            skipped.append(login_str)
            continue

        student_record = {
            "login": login_str,
            "password": pwd_val,
            "chat_id": int(teacher_chat_id),
            "sinf": str(target_class).strip(),
            "teacher_name": str(teacher_name).strip(),
            "added_at": today_str
        }

        students.append(student_record)
        existing_logins.add(login_key)
        new_added.append(login_str)

    if not new_added and skipped:
        msg = "Fayldagi barcha o'quvchilar allaqachon tizimda mavjud edi."
        if updated_passwords > 0:
            save_json_file(STUDENTS_FILE, students)
            msg += f" ({updated_passwords} ta o'quvchining paroli yangilandi)."
        return {
            "success": True,
            "added_count": 0,
            "skipped_count": len(skipped),
            "updated_passwords": updated_passwords,
            "class_name": target_class,
            "teacher_name": teacher_name,
            "total_class_students": sum(1 for s in students if s.get("sinf") == target_class),
            "preview": [],
            "message": msg
        }

    # students.json ni saqlash
    save_json_file(STUDENTS_FILE, students)

    # teachers.json dagi o'quvchilar sonini yangilash
    total_class_students = sum(1 for s in students if s.get("sinf") == target_class)
    cid_str = str(teacher_chat_id)
    if cid_str in teachers:
        teachers[cid_str]["students_count"] = total_class_students
        if not teachers[cid_str].get("class") or teachers[cid_str]["class"] in ("Noma'lum", "Super Admin"):
            teachers[cid_str]["class"] = target_class
        save_json_file(TEACHERS_FILE, teachers)

    logger.info("Tizimga %d ta yangi o'quvchi qo'shildi (Sinf: %s, Ustoz: %s, Chat ID: %s)", len(new_added), target_class, teacher_name, teacher_chat_id)

    return {
        "success": True,
        "added_count": len(new_added),
        "skipped_count": len(skipped),
        "updated_passwords": updated_passwords,
        "class_name": target_class,
        "teacher_name": teacher_name,
        "total_class_students": total_class_students,
        "preview": new_added[:5]
    }


def import_students_from_excel(file_path: str, user_id: int, user_first_name: str = "Ustoz", target_class: str = None, teacher_name: str = None, teacher_chat_id: int = None) -> dict:
    """
    Ustoz yoki Admin uchun to'liq avtomatik import wrapper funksiyasi.
    """
    teachers = load_json_file(TEACHERS_FILE, default={})
    uid_str = str(user_id)
    is_super_admin = (uid_str == "6291811673")
    teacher_info = teachers.get(uid_str)

    if not is_super_admin and not teacher_info:
        return {
            "success": False,
            "error": "Siz tizimda ro'yxatdan o'tmagansiz. Faqat tasdiqlangan ustozlar yoki admin o'quvchi qo'sha oladi."
        }

    # Faylni tekshirish va o'quvchilarni ajratish
    parsed = parse_excel_file(file_path)
    if not parsed.get("success"):
        return parsed

    # Sinf va ustozni aniqlash
    final_class = target_class or (teacher_info.get("class") if teacher_info else "") or "Noma'lum"
    final_teacher = teacher_name or (teacher_info.get("name") if teacher_info else user_first_name)
    final_cid = teacher_chat_id if teacher_chat_id is not None else user_id

    return save_students_to_database(
        students_data=parsed["students"],
        target_class=final_class,
        teacher_name=final_teacher,
        teacher_chat_id=final_cid
    )
