"""Access check and file content shared by the IRD register Excel downloads."""

import base64
from io import BytesIO

from frappe.desk.query_report import get_report_doc
from frappe.utils.xlsxutils import ILLEGAL_CHARACTERS_RE


def check_report_access(report_name):
    """Throw unless the user may open this report."""
    get_report_doc(report_name)


def write_cell(ws, row, column, value):
    """Write value, keeping text as text: no formulas, and no control characters, which openpyxl refuses."""
    if not isinstance(value, str):
        return ws.cell(row=row, column=column, value=value)
    cell = ws.cell(row=row, column=column, value=ILLEGAL_CHARACTERS_RE.sub("", value))
    cell.data_type = "s"
    return cell


def excel_download(wb, filename):
    """The workbook as base64 for the browser to save; a copy in /files/ would be open to anyone."""
    output = BytesIO()
    wb.save(output)
    return {"filename": filename, "content": base64.b64encode(output.getvalue()).decode()}
