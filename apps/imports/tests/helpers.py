import io
from datetime import date

from openpyxl import Workbook


def workbook_bytes(rows: list[list[object]]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


REGISTER: list[list[object]] = [
    ["Sr #", "Name of Student", "F/Name", "Contact No.", "Class", "Sec", "DOB"],
    [1, "Ayesha Khan", "Imran Khan", "0300-1234567", "Class 5", "A", date(2015, 3, 9)],
    [2, "Bilal Ahmed", "Ahmed Raza", 3211234567, "Class 3", "B", None],
]
