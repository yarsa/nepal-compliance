from datetime import timedelta

import frappe
from frappe import _
from frappe.core.doctype.user.user import generate_keys
from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification
from frappe.utils import add_days, cint, flt, format_datetime, get_datetime, get_url, now, now_datetime, nowdate, strip_html
from frappe.utils.password import Auth, get_decrypted_password
from frappe.utils.user import get_users_with_role

MAX_PUNCHES = 1000
MAX_ERROR_LENGTH = 500
CLOCK_TOLERANCE = timedelta(minutes=10)
RETRY_STATUSES = ("Unmapped", "Failed")
SYNC_ROLE = "Biometric Sync Tool"
DEFAULT_RETENTION_DAYS = 90
DEFAULT_STALE_MINUTES = 60
CLEARED_STATUSES = ("Processed", "Duplicate")


def is_enabled():
    return bool(frappe.db.get_single_value("Biometric Settings", "enabled"))


def ensure_sync_role():
    # no doctype grants this role, so nothing else creates it on a new site
    if not frappe.db.exists("Role", SYNC_ROLE):
        frappe.get_doc({"doctype": "Role", "role_name": SYNC_ROLE, "desk_access": 1}).insert(ignore_permissions=True)


def can_sync(user=None):
    return SYNC_ROLE in frappe.get_roles(user)


def check_sync_tool_access():
    user = frappe.session.user
    # a former API User keeps its keys, so only the selected one may sync
    if not can_sync() or user not in ("Administrator", frappe.db.get_single_value("Biometric Settings", "api_user")):
        frappe.throw(_("Only the API User selected in Biometric Settings can do this."), frappe.PermissionError)
    if not is_enabled():
        frappe.throw(_("Biometric attendance is turned off in Biometric Settings."))


@frappe.whitelist(methods=["GET"])
def get_sync_tool_devices() -> list[dict]:
    check_sync_tool_access()
    # the sync role can't read devices, so this returns only what the sync tool needs
    devices = frappe.get_all(
        "Attendance Device",
        filters={"enabled": 1},
        fields=["name", "ip", "port", "punch_direction", "last_punch"],
        order_by="name asc",
    )
    return [
        {
            "device_id": d.name,
            "ip": d.ip,
            "port": cint(d.port) or 4370,
            "comm_key": cint(get_decrypted_password("Attendance Device", d.name, "comm_key", raise_exception=False)),
            "punch_direction": d.punch_direction or None,
            # the sync tool reads from here when its own position is ahead, e.g. after a restore from backup
            "last_punch": replay_position(d.name, d.last_punch),
        }
        for d in devices
    ]


def replay_position(device, last_punch):
    limit = now_datetime() + CLOCK_TOLERANCE
    if last_punch and get_datetime(last_punch) > limit:
        # stored before future-dated punches were left out of it
        last_punch = next(
            iter(
                frappe.get_all(
                    "Attendance Device Log",
                    filters={"device": device, "punch_time": ["<=", limit]},
                    order_by="punch_time desc",
                    limit=1,
                    pluck="punch_time",
                )
            ),
            None,
        )
    return get_datetime(last_punch).strftime("%Y-%m-%d %H:%M:%S") if last_punch else None


@frappe.whitelist(methods=["POST"])
def receive_punches(
    device_id: str,
    punches: list | str | None = None,
    serial_number: str | None = None,
    complete: bool | int = 1,
    read_age: float | int = 0,
) -> dict:
    check_sync_tool_access()
    received_at = now_datetime()
    punches = frappe.parse_json(punches) or []
    if len(punches) > MAX_PUNCHES:
        frappe.throw(_("Send at most {0} punches per request.").format(MAX_PUNCHES))

    touch_sync_tool()
    device = get_enabled_device(device_id, ["name", "enabled", "company", "serial_number"])
    check_serial_number(device, serial_number)

    result = {"received": 0, "already_received": 0, "invalid": 0}
    latest = None
    for punch in punches:
        user_id = str(punch.get("user_id") or "").strip()
        timestamp = str(punch.get("timestamp") or "").strip()
        try:
            # get_datetime returns now for an empty value
            punch_time = get_datetime(timestamp).replace(microsecond=0) if timestamp else None
        except Exception:
            punch_time = None
        if not user_id or not punch_time:
            result["invalid"] += 1
            continue

        key = {"device": device.name, "device_user_id": user_id, "punch_time": punch_time}
        if frappe.db.exists("Attendance Device Log", key):
            result["already_received"] += 1
            continue

        log_type = punch.get("log_type") if punch.get("log_type") in ("IN", "OUT") else None
        log = frappe.get_doc(
            {"doctype": "Attendance Device Log", **key, "log_type": log_type, "company": device.company}
        ).insert(ignore_permissions=True)
        process_log(log)
        result["received"] += 1
        result[log.status] = result.get(log.status, 0) + 1
        # a punch from a clock that is ahead must not move the position the sync tool replays from
        if punch_time <= received_at + CLOCK_TOLERANCE:
            latest = max(latest, punch_time) if latest else punch_time

    mark_synced(device.name, latest, complete=cint(complete), read_age=flt(read_age), received_at=received_at)
    return result


@frappe.whitelist(methods=["POST"])
def report_device_error(device_id: str, error: str | None = None):
    check_sync_tool_access()
    touch_sync_tool()
    device = get_enabled_device(device_id)
    error = strip_html(error or "").strip()[:MAX_ERROR_LENGTH] or _("Unknown error")
    frappe.db.set_value("Attendance Device", device.name, "last_error", error, update_modified=False)


def get_enabled_device(device_id, fields=("name", "enabled")):
    device = frappe.db.get_value("Attendance Device", device_id, list(fields), as_dict=True)
    if not device or not device.enabled:
        frappe.throw(_("Attendance Device {0} is not registered or is disabled.").format(device_id))
    return device


def touch_sync_tool():
    frappe.db.set_single_value("Biometric Settings", "sync_tool_last_seen", now(), update_modified=False)


def check_serial_number(device, serial_number):
    serial_number = (serial_number or "").strip()
    if not serial_number:
        if device.serial_number:
            frappe.throw(
                _(
                    "The sync tool couldn't read the serial number of Attendance Device {0}, so its punches weren't saved. "
                    "It tries again on the next sync."
                ).format(device.name),
                title=_("Serial Number Not Read"),
            )
        return
    if not device.serial_number:
        frappe.db.set_value("Attendance Device", device.name, "serial_number", serial_number, update_modified=False)
    elif device.serial_number != serial_number:
        frappe.throw(
            _(
                "Attendance Device {0} belongs to the device with serial number {1}, but these punches came from {2}. "
                "Check the IP of Attendance Device {0}. If the device was replaced, clear its Serial Number."
            ).format(device.name, device.serial_number, serial_number),
            title=_("Wrong Device"),
        )


def process_log(log):
    punch_time = get_datetime(log.punch_time)
    if punch_time > now_datetime() + CLOCK_TOLERANCE:
        _set_status(log, "Failed", error=_("Punch time is in the future. Check the device clock."))
        return

    employee = find_employee(log)
    if not employee:
        if log.employee:
            _set_status(log, "Failed", employee=log.employee, error=_("Employee {0} no longer exists.").format(log.employee))
        else:
            _set_status(log, "Unmapped")
        return
    # the employee's HR team sees the punch, even on another company's device
    log.db_set("company", employee.company, update_modified=False)
    employee = employee.name

    device = frappe.db.get_value(
        "Attendance Device", log.device, ["ignore_repeat_within", "latitude", "longitude"], as_dict=True
    )
    window = timedelta(seconds=cint(device.ignore_repeat_within))
    existing = frappe.db.get_value(
        "Employee Checkin",
        [
            ["employee", "=", employee],
            ["time", ">=", punch_time - window],
            ["time", "<=", punch_time + window],
        ],
        "name",
        # a locking read sees a check-in another request saved after this one started
        for_update=True,
    )
    if existing:
        _set_status(log, "Duplicate", employee=employee, employee_checkin=existing)
        return

    frappe.db.savepoint("attendance_punch")
    try:
        checkin = frappe.get_doc(
            {
                "doctype": "Employee Checkin",
                "employee": employee,
                "time": punch_time,
                "log_type": log.log_type,
                "device_id": log.device,
                "latitude": device.latitude,
                "longitude": device.longitude,
            }
        ).insert(ignore_permissions=True)
    except frappe.ValidationError as e:
        frappe.db.rollback(save_point="attendance_punch")
        frappe.clear_messages()
        _set_status(log, "Failed", employee=employee, error=strip_html(str(e)))
        return

    _set_status(log, "Processed", employee=employee, employee_checkin=checkin.name)


def find_employee(log):
    # a punch already attributed to an employee stays theirs even if the Biometric ID moves on
    filters = log.employee or {"attendance_device_id": log.device_user_id}
    return frappe.db.get_value("Employee", filters, ["name", "company"], as_dict=True, for_update=True)


def _set_status(log, status, employee=None, employee_checkin=None, error=None):
    log.db_set({"status": status, "employee": employee, "employee_checkin": employee_checkin, "error": error})


def mark_synced(device_name, latest_punch=None, complete=True, read_age=0, received_at=None):
    values = {"last_error": None}
    # a read sent in batches counts as a sync only once its last batch arrives,
    # and only up to when the device was read, so later punches aren't skipped
    if complete:
        read_at = (received_at or now_datetime()) - timedelta(seconds=max(read_age, 0))
        values.update(last_sync=read_at, sync_status="Syncing")
    last_punch = frappe.db.get_value("Attendance Device", device_name, "last_punch")
    if latest_punch and (not last_punch or latest_punch > get_datetime(last_punch)):
        values["last_punch"] = latest_punch
    frappe.db.set_value("Attendance Device", device_name, values, update_modified=False)
    if complete:
        update_shift_checkpoints(device_name)


def update_shift_checkpoints(*device_names):
    if not device_names:
        return
    shift_types = frappe.get_all(
        "Attendance Device Shift Type",
        filters={"parenttype": "Attendance Device", "parent": ["in", device_names]},
        pluck="shift_type",
    )
    update_checkpoints(shift_types)


def update_checkpoints(shift_types):
    for shift_type in set(shift_types):
        if not frappe.db.exists("Shift Type", shift_type):
            continue
        devices = frappe.get_all(
            "Attendance Device Shift Type",
            filters={"parenttype": "Attendance Device", "shift_type": shift_type},
            pluck="parent",
        )
        synced = frappe.get_all(
            "Attendance Device", filters={"name": ["in", devices], "enabled": 1}, pluck="last_sync"
        ) if devices else []
        if not synced:
            continue
        # auto attendance only processes check-ins before this, so wait for the slowest device;
        # a device that never synced pauses it, or its punches would be marked Absent
        checkpoint = min(synced) if all(synced) else None
        if checkpoint:
            # an employee's failed punch holds it too, so a retry isn't blocked by an Absent already marked
            first_failed = frappe.get_all(
                "Attendance Device Log",
                filters={"device": ["in", devices], "status": "Failed", "employee": ["is", "set"]},
                order_by="punch_time asc",
                limit=1,
                pluck="punch_time",
            )
            if first_failed:
                checkpoint = min(checkpoint, get_datetime(first_failed[0]))
        frappe.db.set_value("Shift Type", shift_type, "last_sync_of_checkin", checkpoint, update_modified=False)


@frappe.whitelist(methods=["POST"])
def retry_logs(names: list | str) -> dict:
    result, devices = {}, set()
    for name in frappe.parse_json(names):
        log = frappe.get_doc("Attendance Device Log", name)
        log.check_permission("write")
        if log.status not in RETRY_STATUSES:
            continue
        employee = find_employee(log)
        if employee and not frappe.has_permission("Employee", "read", doc=employee.name):
            frappe.throw(
                _("You can't create check-ins for Employee {0}.").format(employee.name), frappe.PermissionError
            )
        process_log(log)
        devices.add(log.device)
        result[log.status] = result.get(log.status, 0) + 1
    # a resolved Failed punch no longer holds its shifts back
    if is_enabled():
        update_shift_checkpoints(*devices)
    return result


def retry_unmapped(device_user_id, employee):
    # the ID may have moved to someone else since this was queued
    if not is_enabled() or frappe.db.get_value("Employee", employee, "attendance_device_id", for_update=True) != device_user_id:
        return
    devices = set()
    for name in frappe.get_all(
        "Attendance Device Log",
        filters={"device_user_id": device_user_id, "status": ["in", RETRY_STATUSES], "employee": ["is", "not set"]},
        order_by="punch_time asc",
        pluck="name",
    ):
        log = frappe.get_doc("Attendance Device Log", name)
        process_log(log)
        devices.add(log.device)
    update_shift_checkpoints(*devices)


def on_employee_update(doc, method=None):
    if doc.attendance_device_id and doc.has_value_changed("attendance_device_id") and is_enabled():
        frappe.enqueue(
            retry_unmapped,
            device_user_id=doc.attendance_device_id,
            employee=doc.name,
            enqueue_after_commit=True,
            now=frappe.flags.in_test,
        )


def retry_mapped_logs():
    # catches mappings whose queued retry was lost
    if not is_enabled():
        return
    user_ids = frappe.get_all("Attendance Device Log", filters={"status": "Unmapped"}, pluck="device_user_id", distinct=True)
    if not user_ids:
        return
    for employee in frappe.get_all(
        "Employee", filters={"attendance_device_id": ["in", user_ids]}, fields=["name", "attendance_device_id"]
    ):
        retry_unmapped(employee.attendance_device_id, employee.name)


def check_device_sync():
    if not is_enabled():
        return
    now = now_datetime()
    devices = frappe.get_all(
        "Attendance Device",
        filters={"enabled": 1, "sync_status": "Syncing"},
        fields=["name", "device_name", "last_sync", "alert_after", "last_error"],
    )
    for device in devices:
        stale_after = cint(device.alert_after) if cint(device.alert_after) > 0 else DEFAULT_STALE_MINUTES
        if get_datetime(device.last_sync) > now - timedelta(minutes=stale_after):
            continue
        frappe.db.set_value("Attendance Device", device.name, "sync_status", "Not Syncing", update_modified=False)
        if cint(device.alert_after) <= 0:
            continue
        users = [
            user
            for user in get_users_with_role("HR Manager")
            if frappe.has_permission("Attendance Device", "read", doc=device.name, user=user)
        ]
        if users:
            subject = _("Attendance device {0} has not synced since {1}.").format(
                device.device_name, format_datetime(device.last_sync)
            )
            if device.last_error:
                subject += " " + _("Last error: {0}").format(device.last_error)
            enqueue_create_notification(
                users,
                {
                    "type": "Alert",
                    "document_type": "Attendance Device",
                    "document_name": device.name,
                    "subject": subject,
                },
            )


@frappe.whitelist(methods=["POST"])
def create_api_user(email: str) -> dict:
    frappe.only_for("System Manager")
    email = (email or "").strip().lower()
    if not email:
        frappe.throw(_("Enter an email for the API user."))
    existing = frappe.db.exists("User", email) or frappe.db.exists("User", {"email": email})
    if existing:
        frappe.throw(
            _("User {0} already uses {1}. Select it in API User, or use another email.").format(existing, email),
            title=_("User Exists"),
        )
    frappe.get_doc(
        {
            "doctype": "User",
            "email": email,
            "first_name": _("Biometric Sync Tool"),
            "send_welcome_email": 0,
            "roles": [{"role": SYNC_ROLE}],
        }
    ).insert()
    api_secret = generate_keys(email)["api_secret"]
    settings = frappe.get_single("Biometric Settings")
    settings.api_user = email
    settings.save()
    return {"config": sync_tool_config(email, api_secret)}


@frappe.whitelist(methods=["POST"])
def get_sync_tool_config(new_keys: bool | int = 0) -> dict:
    frappe.only_for("System Manager")
    user = frappe.db.get_single_value("Biometric Settings", "api_user")
    if not user:
        frappe.throw(_("Select or create an API User first."))
    api_secret = None
    if not cint(new_keys) and frappe.db.get_value("User", user, "api_key"):
        api_secret = get_decrypted_password("User", user, "api_secret", raise_exception=False)
        if not api_secret and has_hashed_secret(user):
            return {"config": sync_tool_config(user, _("the one in your current file")), "secret_hidden": 1}
    if not api_secret:
        # new keys replace the secret, so anything else signed in as this user stops working
        api_secret = generate_keys(user)["api_secret"]
    return {"config": sync_tool_config(user, api_secret)}


def has_hashed_secret(user):
    """Frappe 15.133 and later keep only a hash, so an existing secret can't be shown again."""
    return bool(
        frappe.qb.from_(Auth)
        .select(Auth.name)
        .where((Auth.doctype == "User") & (Auth.name == user) & (Auth.fieldname == "api_secret") & (Auth.encrypted == 0))
        .run()
    )


def sync_tool_config(user, api_secret):
    lines = [
        "[site]",
        f"url = {get_url()}",
        f"api_key = {frappe.db.get_value('User', user, 'api_key')}",
        f"api_secret = {api_secret}",
        "pull_frequency = 1",
        f"import_start_date = {nowdate()}",
    ]
    return "\n".join(lines) + "\n"


def delete_old_logs():
    if not is_enabled():
        return
    # read raw so a never-saved setting falls back to the default instead of 0
    value = frappe.db.get_singles_dict("Biometric Settings").get("log_retention_days")
    days = DEFAULT_RETENTION_DAYS if value is None else cint(value)
    if days <= 0:
        return
    frappe.db.delete(
        "Attendance Device Log",
        {"status": ["in", CLEARED_STATUSES], "punch_time": ["<", add_days(now_datetime(), -days)]},
    )
