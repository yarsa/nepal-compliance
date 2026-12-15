import json
import unittest
from pathlib import Path
from unittest.mock import patch

import frappe

from nepal_compliance import onboarding

MODULE_DIR = Path(frappe.get_app_path("nepal_compliance", "nepal_compliance"))

test_dependencies = ["Company"]


def step_files():
    return {
        d["name"]: d
        for d in (json.loads(p.read_text()) for p in MODULE_DIR.glob("onboarding_step/*/*.json"))
    }


class TestOnboardingDefinition(unittest.TestCase):
    def test_module_onboarding_lists_every_step_file(self):
        steps = {
            s["step"]
            for path in MODULE_DIR.glob("module_onboarding/*/*.json")
            for s in json.loads(path.read_text())["steps"]
        }
        self.assertEqual(steps, set(step_files()))

    def test_every_step_has_a_check(self):
        self.assertEqual(set(step_files()), set(onboarding.get_checks()))
        watched = {s for group in onboarding.WATCHED.values() for s in group}
        self.assertGreaterEqual(set(onboarding.get_checks()), watched)

    def test_step_targets_exist(self):
        for name, d in step_files().items():
            with self.subTest(step=name):
                if d["action"] != "Go to Page":
                    self.assertTrue(frappe.db.exists("DocType", d["reference_document"]))

    def test_guide_links_point_at_the_guides(self):
        for name, d in step_files().items():
            guide = "/docs/biometric-attendance.md#" if name in onboarding.BIOMETRIC_STEPS else "/wiki/Getting-Started#"
            with self.subTest(step=name):
                self.assertIn(guide, d["description"])


def make_step(name):
    if not frappe.db.exists("Onboarding Step", name):
        frappe.get_doc(doctype="Onboarding Step", name=name, title=name, action="Watch Video", video_url="https://example.com").insert()


class TestOnboardingChecks(unittest.TestCase):
    def setUp(self):
        # Developer mode would export test records into the repo
        no_export = patch.dict(frappe.conf, {"developer_mode": 0})
        no_export.start()
        self.addCleanup(no_export.stop)

    def tearDown(self):
        frappe.db.rollback()

    def test_checks_run_on_a_real_site(self):
        for name, (check, message) in onboarding.get_checks().items():
            with self.subTest(step=name):
                self.assertIsInstance(check(), bool)
                self.assertTrue(message)

    def test_saving_a_company_ticks_the_pan_step(self):
        frappe.db.set_value("Module Onboarding", onboarding.ONBOARDING, "is_complete", 0)
        frappe.db.value_cache.clear()
        frappe.db.set_value("Onboarding Step", "NC Company PAN", "is_complete", 0)
        companies = frappe.get_all("Company", pluck="name")
        for company in companies:
            frappe.db.set_value("Company", company, "tax_id", "123456789")
        frappe.get_doc("Company", companies[0]).save()
        self.assertEqual(frappe.db.get_value("Onboarding Step", "NC Company PAN", "is_complete"), 1)

    def test_biometric_steps_tick_after_the_main_card_is_done(self):
        frappe.db.set_value("Module Onboarding", onboarding.ONBOARDING, "is_complete", 1)
        frappe.db.set_value("Module Onboarding", onboarding.BIOMETRIC_ONBOARDING, "is_complete", 0)
        frappe.db.value_cache.clear()
        frappe.db.set_value("Onboarding Step", {"name": ["in", onboarding.BIOMETRIC_STEPS]}, "is_complete", 0)
        frappe.db.delete("Attendance Device")

        settings = frappe.get_single("Biometric Settings")
        settings.enabled = 1
        settings.api_user = None
        settings.save()
        frappe.get_doc(doctype="Attendance Device", device_id="9904", device_name="Gate", company="_Test Company", ip="10.0.0.4").insert()

        complete = dict(frappe.get_all("Onboarding Step", {"name": ["in", onboarding.BIOMETRIC_STEPS]}, ["name", "is_complete"], as_list=True))
        self.assertEqual(complete["NC Biometric Enable"], 1)
        self.assertEqual(complete["NC Biometric Device"], 1)
        self.assertEqual(complete["NC Biometric API User"], 0)

    def test_sync_ticks_done_steps_and_never_unticks(self):
        frappe.db.set_value("Onboarding Step", "NC Salary Structure", "is_complete", 0)
        frappe.db.set_value("Onboarding Step", "NC First Sales Invoice", "is_complete", 1)
        done = {"NC Salary Structure": True, "NC First Sales Invoice": False}
        with patch.object(onboarding, "_is_done", side_effect=lambda s: done.get(s, False)):
            onboarding.sync(["NC Salary Structure", "NC First Sales Invoice"])
        self.assertEqual(frappe.db.get_value("Onboarding Step", "NC Salary Structure", "is_complete"), 1)
        self.assertEqual(frappe.db.get_value("Onboarding Step", "NC First Sales Invoice", "is_complete"), 1)

    def test_step_status_syncs_before_reporting(self):
        frappe.db.set_value("Onboarding Step", "NC Salary Structure", {"is_complete": 0, "is_skipped": 1})
        with patch.object(onboarding, "_is_done", side_effect=lambda s: s == "NC Salary Structure"):
            status = onboarding.get_step_status()
        self.assertEqual(status["NC Salary Structure"], {"is_complete": 1, "is_skipped": 1})
        self.assertEqual(set(status), set(step_files()))

    @patch.object(onboarding, "_is_done", return_value=False)
    def test_unfinished_entry_step_cannot_be_ticked(self, _done):
        with self.assertRaises(frappe.ValidationError):
            onboarding.update_onboarding_step("NC Salary Structure", "is_complete", 1)

    @patch.object(onboarding, "frappe_update_onboarding_step")
    @patch.object(onboarding, "_is_done", return_value=False)
    def test_unfinished_page_step_is_left_pending(self, _done, original):
        result = onboarding.update_onboarding_step("NC Fiscal Year", "is_complete", 1)
        self.assertEqual(result, {"accepted": False})
        original.assert_not_called()

    @patch.object(onboarding, "frappe_update_onboarding_step")
    @patch.object(onboarding, "_is_done", return_value=False)
    def test_any_step_can_be_skipped(self, _done, original):
        frappe.db.set_value("Onboarding Step", {"name": ["like", "NC %"]}, {"is_complete": 0, "is_skipped": 0})
        for step in onboarding.get_checks():
            self.assertEqual(onboarding.update_onboarding_step(step, "is_skipped", 1), {"accepted": True})
        self.assertEqual(original.call_count, len(onboarding.get_checks()))

    def test_only_retired_steps_are_removed(self):
        for name in ("NC Holiday List", "NC Someone Elses Step"):
            make_step(name)
        onboarding.remove_retired_steps()
        self.assertFalse(frappe.db.exists("Onboarding Step", "NC Holiday List"))
        self.assertTrue(frappe.db.exists("Onboarding Step", "NC Someone Elses Step"))
        for step in step_files():
            self.assertTrue(frappe.db.exists("Onboarding Step", step))

    def test_retired_step_left_in_our_map_is_removed(self):
        make_step("NC Employee")
        frappe.get_doc("Module Onboarding", onboarding.ONBOARDING).append("steps", {"step": "NC Employee"}).db_insert()
        onboarding.remove_retired_steps()
        self.assertFalse(frappe.db.exists("Onboarding Step Map", {"parent": onboarding.ONBOARDING, "step": "NC Employee"}))
        self.assertFalse(frappe.db.exists("Onboarding Step", "NC Employee"))

    def test_retired_step_used_by_another_onboarding_is_kept(self):
        make_step("NC Employee")
        frappe.get_doc(
            doctype="Module Onboarding", name="_Test Other Onboarding", title="_Test Other Onboarding", subtitle="Test", module="Nepal Compliance",
            success_message="Done", documentation_url="https://example.com",
            allow_roles=[{"role": "System Manager"}], steps=[{"step": "NC Employee"}],
        ).insert()
        onboarding.remove_retired_steps()
        self.assertTrue(frappe.db.exists("Onboarding Step", "NC Employee"))

    def test_viewing_status_never_deletes_steps(self):
        with patch.object(onboarding, "remove_retired_steps") as remove:
            onboarding.get_step_status()
        remove.assert_not_called()
