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
    """O'qituvchilar va adminlar uchun chiroyli va tushunarli namunaviy Excel shablon yaratadi"""
    if not output_path:
        output_path = TEMPLATE_FILE

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "O'quvchilar Ro'yxati"

    # Sarlavhalar
    headers = ["T/r", "O'quvchi F.I.SH (yoki Login)", "ID raqami", "Sinf", "Ota-ona telefoni / Izoh"]
    ws.append(headers)

    # Namunaviy ma'lumotlar
    samples = [
        [1, "Aliyev Vali Alisherovich", "1001", "10-A", "+998901234567"],
        [2, "Karimova Ziyoda Botirovna", "1002", "10-A", "+998912345678"],
        [3, "Tursunov Jamshid Akramovich", "1003", "10-A", "Ota-ona telegrami mavjud"]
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
            if idx == 0 or idx == 2 or idx == 3:
                cell.alignment = center_align
            else:
                cell.alignment = left_align

    # Ustunlar kengligi
    col_widths = {"A": 8, "B": 35, "C": 15, "D": 12, "E": 28}
    for col_letter, width in col_widths.items():
        ws.column_dimensions[col_letter].width = width

    wb.save(output_path)
    logger.info("Namuna shablon yaratildi: %s", output_path)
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


def import_students_from_excel(file_path: str, user_id: int, user_first_name: str = "Ustoz") -> dict:
    """
    Excel faylni o'qib, o'quvchilarni students.json va teachers.json ga avtomatik qo'shadi.
    """
    teachers = load_json_file(TEACHERS_FILE, default={})
    uid_str = str(user_id)

    # Ruxsat tekshiruvi: Super Admin yoki ro'yxatdan o'tgan ustoz
    is_super_admin = (uid_str == "6291811673")
    teacher_info = teachers.get(uid_str)

    if not is_super_admin and not teacher_info:
        return {
            "success": False,
            "error": "Siz tizimda ro'yxatdan o'tmagansiz. Faqat tasdiqlangan ustozlar yoki admin o'quvchi qo'sha oladi."
        }

    default_teacher_name = teacher_info.get("name", user_first_name) if teacher_info else "Super Admin"
    default_class = teacher_info.get("class", "") if teacher_info else ""

    # Fayldan sinf nomini taxmin qilish (masalan, 10-A_Royxati.xlsx bo'lsa)
    base_name = os.path.basename(file_path)
    match_class_in_filename = re.search(r'(\d+[\s\-_]?[A-Za-zА-Яа-я]+)', base_name)
    if match_class_in_filename and not default_class:
        default_class = match_class_in_filename.group(1).replace("_", "-").strip()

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
            "error": "Excel fayl bo'sh yoki unda o'quvchilar ro'yxati topilmadi."
        }

    # Sarlavhalarni aniqlash
    header = [str(c).strip().lower() if c is not None else "" for c in rows[0]]
    
    col_login = -1
    col_id = -1
    col_class = -1
    col_phone = -1

    for idx, col_name in enumerate(header):
        if any(k in col_name for k in ["login", "f.i.sh", "foydalanuvchi", "ism", "student", "familiya"]):
            if col_login == -1:
                col_login = idx
        elif any(k in col_name for k in ["id raqami", "id", "raqam"]):
            if col_id == -1:
                col_id = idx
        elif any(k in col_name for k in ["sinf", "class"]):
            if col_class == -1:
                col_class = idx
        elif any(k in col_name for k in ["telefon", "phone", "ota", "izoh"]):
            if col_phone == -1:
                col_phone = idx

    # Agar sarlavha topilmasa, standart ustunlar: 1=Ism/Login, 2=ID, 3=Sinf
    if col_login == -1:
        col_login = 1 if len(header) > 1 else 0
    if col_id == -1 and len(header) > 2:
        col_id = 2
    if col_class == -1 and len(header) > 3:
        col_class = 3

    students = load_json_file(STUDENTS_FILE, default=[])
    
    # Takrorlanishni tekshirish uchun mavjud login va ID lar to'plami
    existing_logins = {str(s.get("login", "")).strip().lower() for s in students if s.get("login")}
    
    new_added = []
    skipped = []
    target_class_set = set()

    today_str = datetime.now().strftime("%Y-%m-%d")

    for r_idx, r in enumerate(rows[1:], 2):
        if not r or not any(r):
            continue

        raw_name = r[col_login] if col_login < len(r) and r[col_login] is not None else ""
        student_name = str(raw_name).strip()
        if not student_name:
            continue

        student_id_val = str(r[col_id]).strip() if (col_id != -1 and col_id < len(r) and r[col_id] is not None) else ""
        
        # Sinf aniqlash
        row_class = str(r[col_class]).strip() if (col_class != -1 and col_class < len(r) and r[col_class] is not None) else ""
        final_class = row_class or default_class or "Noma'lum"
        target_class_set.add(final_class)

        # Takrorlanish tekshiruvi
        login_key = student_name.lower()
        if login_key in existing_logins:
            skipped.append(student_name)
            continue

        student_record = {
            "login": student_name,
            "student_id": student_id_val,
            "chat_id": user_id,
            "sinf": final_class,
            "teacher_name": default_teacher_name,
            "added_at": today_str
        }

        students.append(student_record)
        existing_logins.add(login_key)
        new_added.append(student_name)

    if not new_added and skipped:
        return {
            "success": True,
            "added_count": 0,
            "skipped_count": len(skipped),
            "class_name": ", ".join(target_class_set),
            "teacher_name": default_teacher_name,
            "message": "Fayldagi barcha o'quvchilar allaqachon tizimda mavjud edi."
        }

    if not new_added:
        return {
            "success": False,
            "error": "Fayldan birorta ham yaroqli o'quvchi ma'lumoti o'qib olinmadi."
        }

    # students.json ni saqlash
    save_json_file(STUDENTS_FILE, students)

    # teachers.json dagi o'quvchilar sonini yangilash
    class_name_str = ", ".join(target_class_set)
    total_class_students = sum(1 for s in students if s.get("sinf") in target_class_set)

    if uid_str in teachers:
        teachers[uid_str]["students_count"] = total_class_students
        if not teachers[uid_str].get("class") or teachers[uid_str]["class"] == "Noma'lum":
            teachers[uid_str]["class"] = class_name_str
        save_json_file(TEACHERS_FILE, teachers)

    logger.info("Excel orqali %d ta yangi o'quvchi qo'shildi (Sinf: %s, Ustoz: %s)", len(new_added), class_name_str, default_teacher_name)

    return {
        "success": True,
        "added_count": len(new_added),
        "skipped_count": len(skipped),
        "class_name": class_name_str,
        "teacher_name": default_teacher_name,
        "total_class_students": total_class_students,
        "preview": new_added[:5]
    }
