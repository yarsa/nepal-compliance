from datetime import timedelta

import frappe
from erpnext.setup.doctype.employee.test_employee import make_employee
from frappe.auth import validate_api_key_secret
from frappe.permissions import AUTOMATIC_ROLES
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, get_datetime, now_datetime
from frappe.utils.password import Auth, set_encrypted_password

from nepal_compliance.biometric_attendance import check_device_sync, delete_old_logs, receive_punches, retry_logs, create_api_user, get_sync_tool_config, get_sync_tool_devices

test_dependencies = ["Company"]


def make_device(device_id, **kwargs):
    if frappe.db.exists("Attendance Device", device_id):
        frappe.delete_doc("Attendance Device", device_id, force=True)
    return frappe.get_doc(
        {"doctype": "Attendance Device", "device_id": device_id, "device_name": device_id, "company": "_Test Company", "ip": "10.0.0.1", **kwargs}
    ).insert()


def make_user(email, roles):
    if not frappe.db.exists("User", email):
        frappe.get_doc(
            {"doctype": "User", "email": email, "first_name": email, "send_welcome_email": 0, "roles": [{"role": r} for r in roles]}
        ).insert()
    else:
        frappe.get_doc("User", email).add_roles(*roles)
    return email


def punch(user_id, time, log_type=None):
    return {"user_id": user_id, "timestamp": str(time), "log_type": log_type}


def log_for(device, user_id, time):
    return frappe.get_doc(
        "Attendance Device Log",
        {"device": device, "device_user_id": user_id, "punch_time": get_datetime(time).replace(microsecond=0)},
    )


class TestBiometricAttendance(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        frappe.db.set_single_value("Biometric Settings", "enabled", 1)
        self.device = make_device("9901").name
        self.time = add_to_date(now_datetime(), hours=-2).replace(microsecond=0)

    def tearDown(self):
        frappe.set_user("Administrator")

    def restricted_hr_manager(self, company):
        user = make_user("bio-company-hr@example.com", ["HR Manager"])
        if not frappe.db.exists("User Permission", {"user": user, "allow": "Company"}):
            frappe.get_doc({"doctype": "User Permission", "user": user, "allow": "Company", "for_value": company}).insert()
        return user

    def test_punch_creates_checkin(self):
        employee = make_employee("bio1@example.com", attendance_device_id="_BIO-1")
        result = receive_punches(self.device, [punch("_BIO-1", self.time, "IN")])

        self.assertEqual(result["Processed"], 1)
        log = log_for(self.device, "_BIO-1", self.time)
        checkin = frappe.get_doc("Employee Checkin", log.employee_checkin)
        self.assertEqual((checkin.employee, checkin.log_type, checkin.device_id), (employee, "IN", self.device))
        self.assertEqual(get_datetime(checkin.time), self.time)
        self.assertEqual(get_datetime(frappe.db.get_value("Attendance Device", self.device, "last_punch")), self.time)

    def test_resent_punch_is_ignored(self):
        make_employee("bio2@example.com", attendance_device_id="_BIO-2")
        receive_punches(self.device, [punch("_BIO-2", self.time)])
        result = receive_punches(self.device, [punch("_BIO-2", self.time)])

        self.assertEqual((result["received"], result["already_received"]), (0, 1))
        self.assertEqual(frappe.db.count("Employee Checkin", {"employee": log_for(self.device, "_BIO-2", self.time).employee}), 1)

    def test_repeat_punch_within_window_is_duplicate(self):
        make_employee("bio3@example.com", attendance_device_id="_BIO-3")
        receive_punches(
            self.device,
            [
                punch("_BIO-3", self.time),
                punch("_BIO-3", self.time + timedelta(seconds=30)),
                punch("_BIO-3", self.time + timedelta(minutes=5)),
            ],
        )

        first = log_for(self.device, "_BIO-3", self.time)
        repeat = log_for(self.device, "_BIO-3", self.time + timedelta(seconds=30))
        later = log_for(self.device, "_BIO-3", self.time + timedelta(minutes=5))
        self.assertEqual((first.status, repeat.status, later.status), ("Processed", "Duplicate", "Processed"))
        self.assertEqual(repeat.employee_checkin, first.employee_checkin)

    def test_unmapped_punch_is_processed_once_employee_gets_the_id(self):
        employee = make_employee("bio4@example.com")
        receive_punches(self.device, [punch("_BIO-4", self.time)])
        self.assertEqual(log_for(self.device, "_BIO-4", self.time).status, "Unmapped")

        doc = frappe.get_doc("Employee", employee)
        doc.attendance_device_id = "_BIO-4"
        doc.save()

        log = log_for(self.device, "_BIO-4", self.time)
        self.assertEqual((log.status, log.employee), ("Processed", employee))

    def test_future_punch_fails(self):
        make_employee("bio6@example.com", attendance_device_id="_BIO-6")
        future = add_to_date(now_datetime(), hours=3)
        receive_punches(self.device, [punch("_BIO-6", future)])

        self.assertEqual(log_for(self.device, "_BIO-6", future).status, "Failed")

    def test_checkin_validation_error_is_kept_and_retried(self):
        make_employee("bio7@example.com", attendance_device_id="_BIO-7")
        frappe.db.set_single_value("HR Settings", "allow_geolocation_tracking", 1)
        receive_punches(self.device, [punch("_BIO-7", self.time)])
        log = log_for(self.device, "_BIO-7", self.time)
        self.assertEqual(log.status, "Failed")
        self.assertIn("Latitude", log.error)

        frappe.db.set_value("Attendance Device", self.device, {"latitude": 27.7172, "longitude": 85.324})
        retry_logs([log.name])
        self.assertEqual(log_for(self.device, "_BIO-7", self.time).status, "Processed")
        frappe.db.set_single_value("HR Settings", "allow_geolocation_tracking", 0)

    def test_invalid_rows_and_unknown_or_disabled_device(self):
        result = receive_punches(self.device, [punch("", self.time), {"user_id": "_BIO-8", "timestamp": "not a date"}])
        self.assertEqual(result["invalid"], 2)

        self.assertRaises(frappe.ValidationError, receive_punches, "9999", [])
        make_device("9902", enabled=0)
        self.assertRaises(frappe.ValidationError, receive_punches, "9902", [])

    def test_only_sync_role_can_send_and_hr_user_cannot_retry(self):
        receive_punches(self.device, [punch("_BIO-9", self.time)])
        log = log_for(self.device, "_BIO-9", self.time)
        employee = make_user("bio-employee@example.com", ["Employee"])
        hr_user = make_user("bio-hr-user@example.com", ["HR User"])
        sync_user = make_user("bio-sync@example.com", ["Biometric Sync Tool"])
        frappe.db.set_single_value("Biometric Settings", "api_user", sync_user)

        frappe.set_user(employee)
        self.assertRaises(frappe.PermissionError, receive_punches, self.device, [])

        frappe.set_user(hr_user)
        self.assertRaises(frappe.PermissionError, retry_logs, [log.name])

        frappe.set_user(sync_user)
        result = receive_punches(self.device, [punch("_BIO-9", self.time + timedelta(minutes=1))])
        self.assertEqual(result["Unmapped"], 1)

    def test_shift_last_sync_waits_for_slowest_device(self):
        shift = "_Test Biometric Shift"
        if not frappe.db.exists("Shift Type", shift):
            frappe.get_doc({"doctype": "Shift Type", "name": shift, "start_time": "09:00:00", "end_time": "17:00:00"}).insert()
        slow_sync = add_to_date(now_datetime(), hours=-3).replace(microsecond=0)
        slow = make_device("9903", shift_types=[{"shift_type": shift}]).name
        frappe.db.set_value("Attendance Device", slow, "last_sync", slow_sync)
        gate = frappe.get_doc("Attendance Device", self.device)
        gate.append("shift_types", {"shift_type": shift})
        gate.save()

        receive_punches(self.device, [])
        self.assertEqual(get_datetime(frappe.db.get_value("Shift Type", shift, "last_sync_of_checkin")), slow_sync)

        frappe.db.set_value("Attendance Device", slow, "enabled", 0)
        receive_punches(self.device, [])
        self.assertGreater(get_datetime(frappe.db.get_value("Shift Type", shift, "last_sync_of_checkin")), slow_sync)

    def test_stale_device_alerts_hr_managers_once(self):
        manager = make_user("bio-hr-manager@example.com", ["HR Manager"])
        frappe.db.set_value(
            "Attendance Device",
            self.device,
            {"sync_status": "Syncing", "last_sync": add_to_date(now_datetime(), hours=-2), "alert_after": 60},
        )
        alerts = {"for_user": manager, "document_type": "Attendance Device", "document_name": self.device}

        check_device_sync()
        check_device_sync()
        self.assertEqual(frappe.db.get_value("Attendance Device", self.device, "sync_status"), "Not Syncing")
        self.assertEqual(frappe.db.count("Notification Log", alerts), 1)

        receive_punches(self.device, [])
        self.assertEqual(frappe.db.get_value("Attendance Device", self.device, "sync_status"), "Syncing")

    def test_turned_off_rejects_punches_and_skips_alerts(self):
        frappe.db.set_value("Attendance Device", self.device, {"sync_status": "Syncing", "last_sync": add_to_date(now_datetime(), hours=-2)})
        frappe.db.set_single_value("Biometric Settings", "enabled", 0)

        self.assertRaises(frappe.ValidationError, receive_punches, self.device, [])
        check_device_sync()
        self.assertEqual(frappe.db.get_value("Attendance Device", self.device, "sync_status"), "Syncing")

    def test_create_api_user_makes_a_send_only_user_and_config(self):
        result = create_api_user("Bio-Sync-Setup@example.com")

        self.assertEqual(set(frappe.get_roles("bio-sync-setup@example.com")) - set(AUTOMATIC_ROLES), {"Biometric Sync Tool"})
        self.assertEqual(frappe.db.get_single_value("Biometric Settings", "api_user"), "bio-sync-setup@example.com")
        self.assertNotIn("api_secret = \n", result["config"])
        self.assertIn(f"api_key = {frappe.db.get_value('User', 'bio-sync-setup@example.com', 'api_key')}", result["config"])
        self.assertNotIn("[device:", result["config"])

        self.assertRaises(frappe.ValidationError, create_api_user, "bio-sync-setup@example.com")

        frappe.set_user(make_user("bio-hr-manager@example.com", ["HR Manager"]))
        self.assertRaises(frappe.PermissionError, create_api_user, "bio-another@example.com")

    def test_create_api_user_refuses_an_email_another_user_has(self):
        frappe.db.set_value("User", "Administrator", "email", "bio-admin@example.com")

        self.assertRaises(frappe.ValidationError, create_api_user, "BIO-ADMIN@example.com")
        self.assertEqual(frappe.db.count("User", {"email": "bio-admin@example.com"}), 1)
        self.assertRaises(frappe.ValidationError, create_api_user, "  ")

        # a user created elsewhere with the same email is refused as API User
        frappe.get_doc(
            {"doctype": "User", "email": "bio-admin@example.com", "first_name": "Dup", "send_welcome_email": 0, "roles": [{"role": "Biometric Sync Tool"}]}
        ).insert()
        settings = frappe.get_single("Biometric Settings")
        settings.api_user = "bio-admin@example.com"
        self.assertRaisesRegex(frappe.ValidationError, "same email as Administrator", settings.save)

    def sign_in_with(self, config):
        keys = dict(line.split(" = ", 1) for line in config.splitlines() if " = " in line)
        frappe.local.login_manager = frappe._dict(user="Guest")
        frappe.set_user("Guest")
        validate_api_key_secret(keys["api_key"], keys["api_secret"])
        return frappe.session.user

    def test_sync_tool_config_always_has_the_secret(self):
        bot = make_user("bio-existing-bot@example.com", ["Biometric Sync Tool"])
        frappe.db.set_value("User", bot, "api_key", "existing-key")
        set_encrypted_password("User", bot, "existing-secret", "api_secret")
        settings = frappe.get_single("Biometric Settings")
        settings.api_user = bot
        settings.save()

        config = get_sync_tool_config()["config"]
        self.assertIn("api_key = existing-key\napi_secret = existing-secret\n", config)

        rotated = get_sync_tool_config(new_keys=1)["config"]
        secret = rotated.split("api_secret = ")[1].splitlines()[0]
        self.assertNotEqual(secret, "existing-secret")
        self.assertIn(f"api_key = existing-key\napi_secret = {secret}\n", rotated)

        self.assertEqual(self.sign_in_with(rotated), bot)
        self.assertEqual(receive_punches(self.device, [])["received"], 0)

    def test_sync_tool_config_keeps_a_secret_that_cannot_be_shown(self):
        bot = make_user("bio-hashed-bot@example.com", ["Biometric Sync Tool"])
        frappe.db.set_value("User", bot, "api_key", "hashed-key")
        # Frappe 15.133 and later store only a hash
        frappe.qb.into(Auth).columns(Auth.doctype, Auth.name, Auth.fieldname, Auth.password, Auth.encrypted).insert(
            "User", bot, "api_secret", "stored-hash", 0
        ).run()
        frappe.db.set_single_value("Biometric Settings", "api_user", bot)

        result = get_sync_tool_config()
        self.assertEqual(result["secret_hidden"], 1)
        self.assertIn("api_key = hashed-key\n", result["config"])
        self.assertNotIn("stored-hash", result["config"])
        self.assertEqual(frappe.db.get_value("User", bot, "api_key"), "hashed-key")
        stored = frappe.qb.from_(Auth).select(Auth.password, Auth.encrypted).where(
            (Auth.doctype == "User") & (Auth.name == bot) & (Auth.fieldname == "api_secret")
        ).run()
        self.assertEqual(stored, (("stored-hash", 0),))

    def test_sync_tool_config_creates_keys_for_a_user_without_them(self):
        bot = make_user("bio-keyless-bot@example.com", ["Biometric Sync Tool"])
        frappe.db.set_single_value("Biometric Settings", "api_user", bot)

        config = get_sync_tool_config()["config"]
        key = frappe.db.get_value("User", bot, "api_key")
        self.assertTrue(key)
        self.assertIn(f"api_key = {key}\n", config)
        self.assertEqual(self.sign_in_with(config), bot)

    def test_api_user_must_be_able_to_send_punches(self):
        settings = frappe.get_single("Biometric Settings")
        for user in ("Administrator", make_user("bio-hr-user-only@example.com", ["HR User"])):
            settings.api_user = user
            self.assertRaises(frappe.ValidationError, settings.save)

    def test_device_id_must_be_the_device_number(self):
        self.assertRaises(frappe.ValidationError, make_device, "main-gate")

    def test_old_processed_and_duplicate_logs_are_deleted(self):
        def make_log(user_id, status, days_ago):
            return frappe.get_doc(
                {
                    "doctype": "Attendance Device Log",
                    "device": self.device,
                    "device_user_id": user_id,
                    "punch_time": add_to_date(now_datetime(), days=-days_ago).replace(microsecond=0),
                    "status": status,
                }
            ).insert().name

        def remaining(names):
            return {n for n in names if frappe.db.exists("Attendance Device Log", n)}

        old_cleared = {make_log("_RET-1", "Processed", 100), make_log("_RET-2", "Duplicate", 100)}
        unresolved = {make_log("_RET-3", "Unmapped", 100), make_log("_RET-4", "Failed", 100)}
        recent = {make_log("_RET-5", "Processed", 10)}

        frappe.db.set_single_value("Biometric Settings", "log_retention_days", 0)
        delete_old_logs()
        self.assertEqual(remaining(old_cleared), old_cleared)

        frappe.db.delete("Singles", {"doctype": "Biometric Settings", "field": "log_retention_days"})
        delete_old_logs()
        self.assertEqual(remaining(old_cleared), set())
        self.assertEqual(remaining(unresolved | recent), unresolved | recent)

        frappe.db.set_single_value("Biometric Settings", "log_retention_days", 5)
        delete_old_logs()
        self.assertEqual(remaining(recent), set())
        self.assertEqual(remaining(unresolved), unresolved)

    def test_resent_punch_after_cleanup_does_not_double_the_checkin(self):
        employee = make_employee("bio-ret@example.com", attendance_device_id="_BIO-RET")
        old = add_to_date(now_datetime(), days=-100).replace(microsecond=0)
        receive_punches(self.device, [punch("_BIO-RET", old)])
        frappe.db.set_single_value("Biometric Settings", "log_retention_days", 90)
        delete_old_logs()

        result = receive_punches(self.device, [punch("_BIO-RET", old)])
        self.assertEqual(result["Duplicate"], 1)
        self.assertEqual(frappe.db.count("Employee Checkin", {"employee": employee}), 1)

    def test_company_restricted_hr_sees_only_its_devices_punches_and_alerts(self):
        other = make_device("9906", company="_Test Company 1").name
        user = self.restricted_hr_manager("_Test Company 1")
        receive_punches(self.device, [punch("_BIO-NOBODY", self.time)])
        receive_punches(other, [punch("_BIO-NOBODY", self.time)])
        frappe.db.set_value(
            "Attendance Device",
            [self.device, other],
            {"sync_status": "Syncing", "last_sync": add_to_date(now_datetime(), hours=-2), "alert_after": 60},
        )
        check_device_sync()

        frappe.set_user(user)
        mine = {"device": ["in", [self.device, other]]}
        self.assertEqual(frappe.get_list("Attendance Device", {"name": mine["device"]}, pluck="name"), [other])
        self.assertEqual({log.device for log in frappe.get_list("Attendance Device Log", mine, ["device"])}, {other})
        frappe.set_user("Administrator")
        alerts = frappe.get_all("Notification Log", {"for_user": user, "document_type": "Attendance Device"}, pluck="document_name")
        self.assertEqual(alerts, [other])

    def test_punch_belongs_to_the_employees_company(self):
        other = make_device("9906", company="_Test Company 1").name
        make_employee("bio-co@example.com", company="_Test Company", attendance_device_id="_BIO-CO")
        receive_punches(other, [punch("_BIO-CO", self.time), punch("_BIO-NONE", self.time)])

        self.assertEqual(log_for(other, "_BIO-CO", self.time).company, "_Test Company")
        self.assertEqual(log_for(other, "_BIO-NONE", self.time).company, "_Test Company 1")

    def test_serial_number_is_saved_and_a_different_device_is_refused(self):
        receive_punches(self.device, [], serial_number="SN-A")
        self.assertEqual(frappe.db.get_value("Attendance Device", self.device, "serial_number"), "SN-A")

        self.assertRaisesRegex(frappe.ValidationError, "SN-B", receive_punches, self.device, [], serial_number="SN-B")
        receive_punches(self.device, [], serial_number="SN-A")
        self.assertRaisesRegex(frappe.ValidationError, "couldn't read the serial number", receive_punches, self.device, [])

    def test_rename_moves_the_device_id_and_its_logs(self):
        receive_punches(self.device, [punch("_BIO-NOBODY", self.time)])
        if frappe.db.exists("Attendance Device", "9905"):
            frappe.delete_doc("Attendance Device", "9905", force=True)

        self.assertRaises(frappe.ValidationError, frappe.rename_doc, "Attendance Device", self.device, "gate")
        frappe.rename_doc("Attendance Device", self.device, "9905")

        self.assertEqual(frappe.db.get_value("Attendance Device", "9905", "device_id"), "9905")
        self.assertTrue(log_for("9905", "_BIO-NOBODY", self.time))
        receive_punches("9905", [])

    def test_duplicate_does_not_copy_the_device_identity(self):
        receive_punches(self.device, [], serial_number="SN-A")
        copy = frappe.copy_doc(frappe.get_doc("Attendance Device", self.device), ignore_no_copy=False)
        self.assertFalse(copy.device_id or copy.serial_number or copy.last_sync)

    def test_sync_tool_gets_enabled_devices_with_their_connection(self):
        make_device("9907", ip="10.0.0.7", port=4371, comm_key="1234", punch_direction="Auto")
        make_device("9908", enabled=0)
        sync_user = make_user("bio-sync-devices@example.com", ["Biometric Sync Tool"])
        frappe.db.set_single_value("Biometric Settings", "api_user", sync_user)

        frappe.set_user(sync_user)
        devices = {d["device_id"]: d for d in get_sync_tool_devices()}
        self.assertNotIn("9908", devices)
        self.assertEqual(
            devices["9907"],
            {"device_id": "9907", "ip": "10.0.0.7", "port": 4371, "comm_key": 1234, "punch_direction": "Auto", "last_punch": None},
        )
        self.assertEqual(
            (devices[self.device]["port"], devices[self.device]["comm_key"], devices[self.device]["punch_direction"]), (4370, 0, None)
        )

    def test_only_sync_users_get_devices_and_only_when_turned_on(self):
        frappe.set_user(make_user("bio-hr-user-devices@example.com", ["HR User"]))
        self.assertRaises(frappe.PermissionError, get_sync_tool_devices)

        frappe.set_user("Administrator")
        frappe.db.set_single_value("Biometric Settings", "enabled", 0)
        self.assertRaisesRegex(frappe.ValidationError, "turned off", get_sync_tool_devices)

    def test_device_connection_is_validated(self):
        for bad in ({"ip": "http://10.0.0.1"}, {"ip": "10.0.0.1:4370"}, {"port": 70000}, {"comm_key": "abc"}):
            self.assertRaises(frappe.ValidationError, make_device, "9909", **bad)
        self.assertEqual(make_device("9909", ip=" 10.0.0.9 ").ip, "10.0.0.9")
