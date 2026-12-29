"""Access check and file content shared by the IRD register Excel downloads."""

import base64
import re
from io import BytesIO

from frappe.desk.query_report import get_report_doc

# openpyxl refuses the control characters, and the last two make the file's XML invalid
NOT_ALLOWED_IN_EXCEL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def check_report_access(report_name):
    """Throw unless the user may open this report."""
    get_report_doc(report_name)


def write_cell(ws, row, column, value):
    """Write value, keeping text as text: no formulas, and no characters Excel files can't hold."""
    if not isinstance(value, str):
        return ws.cell(row=row, column=column, value=value)
    cell = ws.cell(row=row, column=column, value=NOT_ALLOWED_IN_EXCEL.sub("", value))
    cell.data_type = "s"
    return cell


def excel_download(wb, filename):
    """The workbook as base64 for the browser to save; a copy in /files/ would be open to anyone."""
    output = BytesIO()
    wb.save(output)
    return {"filename": filename, "content": base64.b64encode(output.getvalue()).decode()}
