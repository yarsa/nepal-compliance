import hashlib

import frappe
import requests
from frappe import _
from frappe.core.doctype.user_permission.user_permission import get_user_permissions
from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification, get_title_html
from frappe.permissions import get_allowed_docs_for_doctype
from frappe.utils import cint, escape_html, format_date, get_fullname, getdate, nowdate
from frappe.utils.background_jobs import is_job_enqueued
from rq.timeouts import JobTimeoutException

from nepal_compliance.nepali_date_utils.nepali_date import ad_to_bs, bs_calendar_range

DOCTYPE = "Policy Document"
GOVERNMENT_NOTICE = "Government Notice"
MINIMUM_WAGE = "Minimum Wage"
HR_ROLES = {"HR User", "HR Manager", "System Manager"}

MAX_PDF_SIZE = 10 * 1024 * 1024

# HR fetches each PDF once; sha256 is of the copy we checked, so nothing else is ever saved
GOVERNMENT_NOTICES = [
    {
        "title": MINIMUM_WAGE,
        "applies_from": "2025-07-17",
        "source_url": "https://dop.gov.np/content/12572/relating-to-determination-of-minimum-wages-for/",
        "file_name": "minimum-wage-2082-04-05.pdf",
        "pdf_url": "https://giwmscdnone.gov.np/media/pdf_upload/%E0%A5%A8%E0%A5%A6-%E0%A5%A6%E0%A5%A8-%E0%A4%B6%E0%A5%8D%E0%A4%B0%E0%A4%AE%E0%A4%BF%E0%A4%95%E0%A4%95%E0%A4%BE%20%E0%A4%B2%E0%A4%BE%E0%A4%97%E0%A4%BF%20%E0%A4%A8%E0%A5%8D%E0%A4%AF%E0%A5%82%E0%A4%A8%E0%A4%A4%E0%A4%AE%20%E0%A4%AA%E0%A4%BE%E0%A4%B0%E0%A4%BF%E0%A4%B6%E0%A5%8D%E0%A4%B0%E0%A4%AE%E0%A4%BF%E0%A4%95%20%E0%A4%A8%E0%A4%BF%E0%A4%B0%E0%A5%8D%E0%A4%A7%E0%A4%BE%E0%A4%B0%E0%A4%A3%20%20%E0%A4%B8%E0%A4%AE%E0%A5%8D%E0%A4%AC%E0%A4%A8%E0%A5%8D%E0%A4%A7%E0%A5%80_4fxztue.pdf",
        "sha256": "9ee3abbe60710d5d83578682063650d9e4409a578252df261e4861e6501151b1",
    },
    {
        "title": "Labour Act 2074",
        "applies_from": "2017-09-04",
        "source_url": "https://lawcommission.gov.np/content/13309/labor-act-2017/",
        "file_name": "labour-act-2074-amended-2082-04-14.pdf",
        "pdf_url": "https://giwmscdnone.gov.np/media/pdf_upload/15.%20%20%E0%A4%B6%E0%A5%8D%E0%A4%B0%E0%A4%AE%20%E0%A4%90%E0%A4%A8%2C_oinkgks.pdf",
        "sha256": "c4df3f79b31c1cbf90717e5e4969d18bde43f67e2eeab71dfa405f9fadaf8e92",
    },
]


def add_government_notices():
    """Add the records only; HR fetches the PDFs."""
    for notice in GOVERNMENT_NOTICES:
        values = {key: notice[key] for key in ("title", "applies_from")}
        if frappe.db.exists(DOCTYPE, {"is_standard": 1, **values}):
            continue
        doc = frappe.get_doc({
            "doctype": DOCTYPE, "document_type": GOVERNMENT_NOTICE, "is_standard": 1,
            "source_url": notice["source_url"], **values,
        })
        doc.flags.from_app = True
        doc.insert(ignore_permissions=True)


def get_companies(user):
    """Return the companies whose documents the user may see, or None for every company."""
    if user == "Administrator":
        return None
    own = frappe.get_all("Employee", {"user_id": user, "status": "Active"}, pluck="company")
    if not HR_ROLES.intersection(frappe.get_roles(user)):
        return own
    allowed = get_allowed_docs_for_doctype(get_user_permissions(user).get("Company", []), DOCTYPE)
    return list({*allowed, *own}) if allowed else None


def has_permission(doc, ptype=None, user=None):
    companies = get_companies(user or frappe.session.user)
    if companies is None:
        return True
    if doc.document_type == GOVERNMENT_NOTICE:
        # a notice reaches every company, so someone limited to a few can only read it
        return ptype not in ("create", "write", "delete", "share")
    return not doc.company or doc.company in companies


def get_query_conditions(user=None):
    companies = get_companies(user or frappe.session.user)
    if companies is None:
        return ""
    conditions = [f"`tabPolicy Document`.`document_type` = {frappe.db.escape(GOVERNMENT_NOTICE)}"]
    if companies:
        names = ", ".join(frappe.db.escape(company) for company in companies)
        conditions.append(f"`tabPolicy Document`.`company` in ({names})")
    return f"({' or '.join(conditions)})"


def get_file_query_conditions(user=None):
    """Frappe lists every File of a readable DocType, so leave out other companies' policy files."""
    user = user or frappe.session.user
    conditions = get_query_conditions(user)
    if not conditions:
        return ""
    return f"""(
        ifnull(`tabFile`.`attached_to_doctype`, '') != {frappe.db.escape(DOCTYPE)}
        or `tabFile`.`owner` = {frappe.db.escape(user)}
        or `tabFile`.`attached_to_name` in (select `tabPolicy Document`.`name` from `tabPolicy Document` where {conditions})
    )"""


def require_private_policy(doc, method=None):
    """File before_validate: policy files must never be public."""
    if cint(doc.is_private):
        return
    # Frappe makes every File with the same content public along with this one
    if doc.attached_to_doctype == DOCTYPE or (
        not doc.is_new()
        and doc.content_hash
        and doc.has_value_changed("is_private")
        and frappe.db.exists("File", {"content_hash": doc.content_hash, "attached_to_doctype": DOCTYPE})
    ):
        frappe.throw(_("Please keep policy files private, so only your company's staff can open them."))


def take_file_ownership(filters):
    """Frappe always lets a file's owner open it, even after they leave the company."""
    names = frappe.get_all("File", {"owner": ["!=", "Administrator"], **filters}, pluck="name")
    if names:
        frappe.db.set_value("File", {"name": ["in", names]}, "owner", "Administrator", update_modified=False)


def on_file_added(doc, method=None):
    """File after_insert: a file added from the sidebar of a saved policy."""
    if doc.attached_to_doctype == DOCTYPE and frappe.db.exists(DOCTYPE, doc.attached_to_name):
        take_file_ownership({"name": doc.name})


def notify_staff(doc):
    """Tell the company's active staff once, when a version of their policy comes into force."""
    today = getdate(nowdate())
    if doc.staff_notified or doc.document_type == GOVERNMENT_NOTICE or getdate(doc.applies_from) > today:
        return
    # doc.db_set here would keep Frappe from attaching the PDF to this record
    frappe.db.set_value(DOCTYPE, doc.name, "staff_notified", 1, update_modified=False)
    doc.staff_notified = 1
    same_title = {"title": doc.title, "document_type": doc.document_type, "company": doc.company, "name": ["!=", doc.name]}
    started = frappe.get_all(DOCTYPE, {**same_title, "applies_from": ["<=", today]}, pluck="applies_from")
    # an older version added for the record is no news
    if any(date > getdate(doc.applies_from) for date in started):
        return
    staff = frappe.get_all(
        "Employee", {"company": doc.company, "status": "Active", "user_id": ["is", "set"]}, pluck="user_id"
    )
    users = [user for user in staff if user != doc.modified_by]
    if not users:
        return
    subject = _("{0} has a new version.") if started else _("{0} was added to Policies & Notices.")
    enqueue_create_notification(users, {
        "type": "Alert",
        "document_type": DOCTYPE,
        "document_name": doc.name,
        "from_user": doc.modified_by,
        "subject": subject.format(get_title_html(escape_html(doc.title))),
        "link": f"/policies?document={doc.name}",
    })


def notify_started_policies():
    """Daily: tell staff about the versions that were waiting for their date."""
    waiting = {"staff_notified": 0, "document_type": ["!=", GOVERNMENT_NOTICE], "applies_from": ["<=", nowdate()]}
    for name in frappe.get_all(DOCTYPE, waiting, pluck="name"):
        notify_staff(frappe.get_doc(DOCTYPE, name))


def job_id(name):
    return f"fetch_policy_document::{name}"


def is_fetched(doc):
    return bool(doc.file) and bool(frappe.db.exists(
        "File", {"attached_to_doctype": DOCTYPE, "attached_to_name": doc.name, "file_url": doc.file}
    ))


@frappe.whitelist(methods=["POST"])
def fetch_notice(name: str) -> dict:
    """Queue the download of a government PDF, once for the whole site."""
    frappe.has_permission(DOCTYPE, "create", throw=True)
    doc = frappe.get_doc(DOCTYPE, name)
    if not get_notice(doc):
        frappe.throw(_("Only the documents added by the app can be fetched."))
    if not is_fetched(doc):
        frappe.cache.delete_value(job_id(name))
        frappe.enqueue(
            "nepal_compliance.policy_documents.download_notice",
            name=name, job_id=job_id(name), deduplicate=True, timeout=120,
        )
    return get_fetch_status(name)


@frappe.whitelist()
def get_fetch_status(name: str) -> dict:
    doc = frappe.get_doc(DOCTYPE, name)
    doc.check_permission("read")
    if is_fetched(doc):
        return {"state": "ready"}
    if is_job_enqueued(job_id(name)):
        return {"state": "fetching"}
    return {"state": frappe.cache.get_value(job_id(name), expires=True)}


def get_notice(doc):
    if not doc.is_standard:
        return None
    key = (doc.title, getdate(doc.applies_from))
    return next((n for n in GOVERNMENT_NOTICES if (n["title"], getdate(n["applies_from"])) == key), None)


def download_notice(name):
    """Background job: save the government's PDF on its record, or note why it couldn't be."""
    doc = frappe.get_doc(DOCTYPE, name)
    notice = get_notice(doc)
    if not notice or is_fetched(doc):
        return
    try:
        content = download_pdf(notice["pdf_url"])
        if hashlib.sha256(content).hexdigest() != notice["sha256"]:
            set_fetch_error(name, "changed")
            return
        file = frappe.get_doc({
            "doctype": "File", "file_name": notice["file_name"], "content": content, "is_private": 1,
            "attached_to_doctype": DOCTYPE, "attached_to_name": name, "attached_to_field": "file",
        }).insert(ignore_permissions=True)
        doc.file = file.file_url
        doc.flags.from_app = True
        doc.save(ignore_permissions=True)
    except (requests.RequestException, JobTimeoutException):
        set_fetch_error(name, "unreachable")
    except Exception:
        set_fetch_error(name, "not_saved")


def download_pdf(url):
    with requests.get(url, timeout=(10, 30), allow_redirects=False, stream=True) as response:
        if response.status_code != 200:
            raise requests.HTTPError(f"{response.status_code} from {url}")
        content = b""
        for chunk in response.iter_content(64 * 1024):
            content += chunk
            if len(content) > MAX_PDF_SIZE:
                break
        return content


def set_fetch_error(name, reason):
    frappe.db.rollback()
    frappe.log_error(
        title=f"Government PDF not fetched: {reason}",
        message=frappe.get_traceback() or "The PDF is not the one this app version knows.",
        reference_doctype=DOCTYPE, reference_name=name,
    )
    frappe.cache.set_value(job_id(name), reason, expires_in_sec=3600)


@frappe.whitelist()
def get_documents() -> dict:
    """Return the documents the user may read, one entry per title with its other versions."""
    if not frappe.has_permission(DOCTYPE):
        return {"documents": [], "can_add": False}
    fields = ["name", "title", "document_type", "company", "file", "applies_from", "source_url", "note", "is_standard"]
    is_hr = bool(HR_ROLES.intersection(frappe.get_roles()))
    rows = frappe.get_list(
        DOCTYPE,
        fields=fields + ["owner", "creation", "modified_by", "modified"] if is_hr else fields,
        order_by="applies_from desc, creation desc",
        limit_page_length=0,
    )
    use_ad = use_ad_dates()
    titles = {}
    for row in rows:
        row.applies_from_label = date_label(row.applies_from, use_ad)
        if row.is_standard and not is_fetched(row):
            row.file = None
            row.fetch_state = get_fetch_status(row.name)["state"]
        if is_hr and not row.is_standard:
            row.history = get_history(row, use_ad)
        titles.setdefault((row.document_type, row.company, row.title.casefold()), []).append(row)

    today = getdate(nowdate())
    documents = []
    for versions in titles.values():
        # the newest version in force, or the next one when none has started
        current = next((v for v in versions if v.applies_from <= today), versions[-1])
        current.upcoming = current.applies_from > today
        current.versions = [v for v in versions if v is not current]
        documents.append(current)

    own = frappe.db.get_value("Employee", {"user_id": frappe.session.user, "status": "Active"}, "company")
    own = own or frappe.defaults.get_user_default("Company")
    # policies by title, notices stay newest first
    documents.sort(key=lambda d: (
        d.document_type == GOVERNMENT_NOTICE, d.company != own, d.company or "", d.title != "HR Policy", d.title if d.company else ""
    ))
    return {"documents": documents, "can_add": bool(frappe.has_permission(DOCTYPE, "create"))}


def get_history(row, use_ad):
    if row.modified > row.creation:
        return _("Updated by {0}, {1}").format(get_fullname(row.modified_by), date_label(getdate(row.modified), use_ad))
    return _("Added by {0}, {1}").format(get_fullname(row.owner), date_label(getdate(row.creation), use_ad))


def use_ad_dates():
    return bool(
        not frappe.get_cached_doc("Nepal Compliance Settings").enable_nepali_date
        or frappe.get_cached_doc("User", frappe.session.user).get("use_ad_date")
    )


def date_label(value, use_ad):
    from nepal_compliance.analytics import BS_MONTHS

    first, last = bs_calendar_range()
    if use_ad or not first <= value <= last:
        return format_date(value, "d MMMM yyyy")
    bs = ad_to_bs(value)
    return f"{bs['day']} {_(BS_MONTHS[bs['month'] - 1])} {bs['year']}"
