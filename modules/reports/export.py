import re
from tempfile import SpooledTemporaryFile

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill


def safe_text(value):
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value))[:32760]
    if text.lstrip().startswith(("=", "+", "-", "@")):
        text = "'" + text
    return text


def append(sheet, values, header=False):
    cells = []
    for value in values:
        cell = WriteOnlyCell(sheet, value=value)
        if isinstance(value, str):
            cell.value = safe_text(value)
            cell.data_type = "s"
        if header:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="0B2433")
        cells.append(cell)
    sheet.append(cells)


def worksheet(workbook, title, headers):
    sheet = workbook.create_sheet(title)
    sheet.sheet_view.rightToLeft = True
    sheet.freeze_panes = "A2"
    for letter in "ABCDEFGHIJKLMN":
        sheet.column_dimensions[letter].width = 24
    append(sheet, headers, header=True)
    return sheet


def build_workbook(report):
    workbook = Workbook(write_only=True)
    meta = worksheet(workbook, "راهنما", ["عنوان", "مقدار"])
    for values in [
        ("دوره", report.course.title),
        ("شناسه دوره", str(report.course.pk)),
        ("زمان گزارش UTC", report.as_of.isoformat()),
        ("تعداد ثبت‌نام منطبق", report.total),
        ("تعداد ردیف فراگیر", len(report.rows)),
        ("واحد مدت", "ثانیه؛ اتصال‌های هم‌زمان یک بار شمرده می‌شوند"),
        ("غیبت", "بدون حضور ثبت‌شده، نه اثبات قطعی غیبت در صورت اختلال webhook"),
        ("موقت", "جلسه باز تا زمان گزارش؛ نبود رویداد خروج با پایان جلسه بسته می‌شود"),
        ("نمره خالی", "شرکت نکرده/نوبت فعال/در انتظار نهایی‌سازی؛ به معنی صفر نیست"),
        ("فیلتر جلسات", ", ".join(str(s.pk) for s in report.sessions) or "بدون جلسه"),
        ("فیلتر آزمون‌ها", ", ".join(str(e.pk) for e in report.exams) or "بدون آزمون"),
    ]:
        append(meta, values)
    learners = worksheet(
        workbook,
        "فراگیران",
        [
            "نام",
            "شماره",
            "شناسه ثبت‌نام",
            "ثبت‌نام فعال",
            "حساب فعال",
            "مدت کل ثانیه",
            "موقت",
        ],
    )
    attendance = worksheet(
        workbook,
        "حضور جلسات",
        [
            "نام",
            "شماره",
            "شناسه جلسه",
            "شناسه اتاق",
            "وضعیت",
            "مدت ثانیه",
            "موقت",
            "هشدار داده",
        ],
    )
    scores = worksheet(
        workbook,
        "نمرات آزمون",
        [
            "نام",
            "شماره",
            "نام در آزمون",
            "عنوان آزمون",
            "شناسه آزمون",
            "شناسه نوبت",
            "وضعیت",
            "امتیاز",
            "کل امتیاز",
            "درصد",
            "قبولی",
            "شروع UTC",
            "پایان UTC",
        ],
    )
    for row in report.rows:
        enrollment = row["enrollment"]
        identity = [row["name"], enrollment.user.phone]
        append(
            learners,
            identity
            + [
                str(enrollment.pk),
                enrollment.is_active,
                enrollment.user.is_active,
                row["seconds"],
                row["provisional"],
            ],
        )
        for item in row["attendance"]:
            result, session = item["result"], item["session"]
            append(
                attendance,
                identity
                + [
                    str(session.pk),
                    session.room_id,
                    item["label"],
                    result.seconds,
                    result.provisional,
                    "؛ ".join(result.warnings),
                ],
            )
        for item in row["exams"]:
            attempt, exam = item["attempt"], item["exam"]
            final = attempt and attempt.status != "active"
            append(
                scores,
                identity
                + [
                    attempt.display_name if attempt else "",
                    exam.title,
                    str(exam.pk),
                    str(attempt.pk) if attempt else "",
                    item["label"],
                    attempt.score if final else None,
                    attempt.total_points if final else None,
                    attempt.percent if final else None,
                    attempt.passed if final else None,
                    attempt.started_at.isoformat() if attempt else "",
                    attempt.finished_at.isoformat() if final else "",
                ],
            )
    file = SpooledTemporaryFile(max_size=8 * 1024 * 1024, mode="w+b")
    try:
        workbook.save(file)
        file.seek(0)
        return file
    except Exception:
        file.close()
        raise
    finally:
        workbook.close()
