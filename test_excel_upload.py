import os
import json
import openpyxl
from excel_importer import create_excel_template, import_students_from_excel, STUDENTS_FILE, TEACHERS_FILE

def run_tests():
    print("=== 1. TESTING EXCEL TEMPLATE GENERATION ===")
    template_path = "/home/torabek/Desktop/Emaktab_Local/shablon_sinf.xlsx"
    created_path = create_excel_template(template_path)
    assert os.path.exists(created_path), "Template file was not created!"
    wb = openpyxl.load_workbook(created_path)
    ws = wb.active
    print(f"Template sheet name: '{ws.title}', Max row: {ws.max_row}, Max col: {ws.max_column}")
    headers = [cell.value for cell in ws[1]]
    print("Headers:", headers)
    assert "T/r" in headers[0], "First column must be T/r"
    print("✅ Template creation test PASSED!\n")

    print("=== 2. TESTING EXCEL IMPORT FOR TEACHER ===")
    # Create a temporary test Excel file
    test_excel_path = "/home/torabek/Desktop/Emaktab_Local/test_temp_sinf.xlsx"
    twb = openpyxl.Workbook()
    tws = twb.active
    tws.append(["T/r", "O'quvchi F.I.SH", "ID raqami", "Sinf"])
    tws.append([1, "Test O'quvchi 1", "99001", "10 - A"])
    tws.append([2, "Test O'quvchi 2", "99002", "10 - A"])
    twb.save(test_excel_path)

    # Initial count in students.json
    with open(STUDENTS_FILE, "r", encoding="utf-8") as f:
        initial_students = json.load(f)
    initial_count = len(initial_students)
    print(f"Initial students count: {initial_count}")

    # Import as Zarifa opa (ID: 5679837787)
    res = import_students_from_excel(test_excel_path, user_id=5679837787, user_first_name="Zarifa opa")
    print("Import result:", res)
    assert res["success"] is True, f"Import failed: {res.get('error')}"
    assert res["added_count"] == 2, f"Expected 2 added, got {res.get('added_count')}"
    print("✅ Import students test PASSED!\n")

    print("=== 3. TESTING DUPLICATE DETECTION ===")
    res_dup = import_students_from_excel(test_excel_path, user_id=5679837787, user_first_name="Zarifa opa")
    print("Duplicate import result:", res_dup)
    assert res_dup["added_count"] == 0, "Duplicate should not be added"
    assert res_dup["skipped_count"] == 2, "Expected 2 skipped duplicates"
    print("✅ Duplicate detection test PASSED!\n")

    print("=== 4. CLEANING UP TEST DATA ===")
    with open(STUDENTS_FILE, "r", encoding="utf-8") as f:
        curr_students = json.load(f)
    cleaned_students = [s for s in curr_students if not str(s.get("login", "")).startswith("Test O'quvchi")]
    with open(STUDENTS_FILE, "w", encoding="utf-8") as f:
        json.dump(cleaned_students, f, ensure_ascii=False, indent=2)

    with open(TEACHERS_FILE, "r", encoding="utf-8") as f:
        teachers = json.load(f)
    if "5679837787" in teachers:
        teachers["5679837787"]["students_count"] = 33
    with open(TEACHERS_FILE, "w", encoding="utf-8") as f:
        json.dump(teachers, f, ensure_ascii=False, indent=2)

    if os.path.exists(test_excel_path):
        os.remove(test_excel_path)

    print(f"Cleaned up! Total students restored to: {len(cleaned_students)}")
    assert len(cleaned_students) == initial_count, "Student count should be restored to initial"
    print("✅ Cleanup test PASSED!\n")
    print("ALL TESTS PASSED SUCCESSFULLY 100%!")

if __name__ == "__main__":
    run_tests()
