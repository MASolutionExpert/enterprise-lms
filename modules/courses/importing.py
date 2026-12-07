import io
import math
import re
import zipfile
from dataclasses import dataclass, field
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import iterparse
from django.core.exceptions import ValidationError
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from modules.identity.phones import normalize_phone

MAX_ROWS = 5000
MAX_UPLOAD = 2 * 1024 * 1024
MAX_UNPACKED = 8 * 1024 * 1024


@dataclass
class ImportResult:
    phones: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    duplicates: int = 0

    def add(self, row, value, seen):
        try:
            phone = normalize_phone(value)
        except ValidationError:
            self.errors.append((row, "شماره تماس معتبر نیست؛ شماره را به صورت متن وارد کنید"))
            return
        if phone in seen:
            self.duplicates += 1
        else:
            seen.add(phone)
            self.phones.append(phone)


def parse_phones(single="", multiple="", uploaded=None):
    result, seen = ImportResult(), set()
    rows = []
    if single.strip():
        rows.append(("تکی", single))
    if multiple.strip():
        rows.extend(
            (f"متن {i}", value.strip())
            for i, value in enumerate(re.split(r"[,،\n\r]+", multiple), 1)
            if value.strip()
        )
    if len(rows) > MAX_ROWS:
        raise ValidationError("حداکثر ۵۰۰۰ شماره در هر درخواست مجاز است")
    if uploaded:
        rows.extend(excel_rows(uploaded))
    if len(rows) > MAX_ROWS:
        raise ValidationError("حداکثر ۵۰۰۰ شماره در هر درخواست مجاز است")
    for row, value in rows:
        if value is None:
            result.errors.append(
                (row, "سلول باید متن شماره باشد؛ فرمول، تاریخ یا نوع ناشناخته مجاز نیست")
            )
        else:
            result.add(row, value, seen)
    if not rows:
        raise ValidationError("حداقل یک شماره یا فایل Excel وارد کنید")
    return result


def excel_rows(uploaded):
    if not uploaded.name.lower().endswith(".xlsx") or uploaded.size > MAX_UPLOAD:
        raise ValidationError("فقط فایل xlsx تا ۲ مگابایت مجاز است")
    data = uploaded.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise ValidationError("فایل بیش از حد بزرگ است")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > 200 or sum(e.file_size for e in entries) > MAX_UNPACKED:
                raise ValidationError("محتوای فشرده فایل بیش از حد بزرگ است")
            if any(
                e.flag_bits & 1
                or e.file_size > MAX_UNPACKED
                or e.file_size > max(e.compress_size, 1) * 200
                for e in entries
            ):
                raise ValidationError("فایل فشرده مشکوک یا رمزدار است")
            if len({e.filename for e in entries}) != len(entries):
                raise ValidationError("فایل شامل مدخل تکراری است")
            if any(
                "vbaproject" in e.filename.lower() or e.filename.startswith("xl/externalLinks/")
                for e in entries
            ):
                raise ValidationError("ماکرو و ارتباط خارجی در فایل مجاز نیست")
            for entry in entries:
                if entry.filename == "xl/sharedStrings.xml":
                    strings = 0
                    with archive.open(entry) as xml:
                        for _, element in iterparse(xml, events=("end",)):
                            if element.tag.rsplit("}", 1)[-1] == "si":
                                strings += 1
                                if strings > MAX_ROWS + 1:
                                    raise ValidationError("تعداد متن‌های Excel بیش از حد مجاز است")
                                element.clear()
                if entry.filename.startswith("xl/worksheets/") and entry.filename.endswith(".xml"):
                    cells = 0
                    with archive.open(entry) as xml:
                        for _, element in iterparse(xml, events=("end",)):
                            tag = element.tag.rsplit("}", 1)[-1]
                            if tag == "c":
                                cells += 1
                                ref = element.get("r", "")
                                if (
                                    not re.fullmatch(r"A[1-9][0-9]{0,3}", ref)
                                    or cells > MAX_ROWS + 1
                                ):
                                    raise ValidationError(
                                        "فایل باید تنها ستون A و حداکثر ۵۰۰۰ شماره داشته باشد"
                                    )
                                if int(ref[1:]) > MAX_ROWS + 1:
                                    raise ValidationError("شماره ردیف Excel خارج از محدوده است")
                            if tag in ("row", "c"):
                                element.clear()
        workbook = load_workbook(
            io.BytesIO(data), read_only=True, data_only=False, keep_links=False
        )
        try:
            if len(workbook.sheetnames) != 1:
                raise ValidationError("فایل باید دقیقاً یک شیت و یک ستون شماره داشته باشد")
            sheet = workbook.active
            sheet.reset_dimensions()
            output = []
            for index, cells in enumerate(sheet.iter_rows(), 1):
                if index > MAX_ROWS + 1:
                    raise ValidationError("حداکثر ۵۰۰۰ ردیف شماره مجاز است")
                if any(c.value is not None for c in cells[1:]):
                    raise ValidationError(f"ردیف {index}: فقط ستون اول مجاز است")
                cell = cells[0]
                value = cell.value
                if value is None:
                    continue
                if (
                    index == 1
                    and isinstance(value, str)
                    and value.strip().lower()
                    in ("phone", "mobile", "شماره", "شماره تماس", "شماره موبایل")
                ):
                    continue
                if cell.data_type in ("f", "e", "b", "d") or cell.is_date:
                    value = None
                elif isinstance(value, (int, float)) and not isinstance(value, bool):
                    value = (
                        str(int(value))
                        if math.isfinite(value) and value == int(value) and 0 <= value < 10**15
                        else None
                    )
                elif not isinstance(value, str):
                    value = None
                output.append((f"اکسل {index}", value))
            if len(output) > MAX_ROWS:
                raise ValidationError("حداکثر ۵۰۰۰ شماره مجاز است")
            return output
        finally:
            workbook.close()
    except ValidationError:
        raise
    except (
        zipfile.BadZipFile,
        ParseError,
        InvalidFileException,
        DefusedXmlException,
        ValueError,
        KeyError,
        OSError,
        TypeError,
        IndexError,
    ) as exc:
        raise ValidationError("فایل Excel معتبر و قابل خواندن نیست") from exc
