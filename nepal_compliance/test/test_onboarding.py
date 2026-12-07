import json
import unittest
from pathlib import Path
from unittest.mock import patch

import frappe

from nepal_compliance import onboarding

MODULE_DIR = Path(frappe.get_app_path("nepal_compliance", "nepal_compliance"))


def step_files():
    return {
        d["name"]: d
        for d in (json.loads(p.read_text()) for p in MODULE_DIR.glob("onboarding_step/*/*.json"))
    }


class TestOnboardingDefinition(unittest.TestCase):
    def test_module_onboarding_lists_every_step_file(self):
        module = json.loads((MODULE_DIR / "module_onboarding/nepal_compliance/nepal_compliance.json").read_text())
        self.assertEqual({s["step"] for s in module["steps"]}, set(step_files()))

    def test_every_step_but_the_report_has_a_check(self):
        steps = step_files()
        unchecked = {n for n, d in steps.items() if d["action"] != "View Report"}
        self.assertEqual(unchecked, set(onboarding.get_checks()))
        watched = {s for group in onboarding.WATCHED.values() for s in group}
        self.assertGreaterEqual(set(onboarding.get_checks()), watched)

    def test_step_targets_exist(self):
        for name, d in step_files().items():
            with self.subTest(step=name):
                if d["action"] == "View Report":
                    self.assertTrue(frappe.db.exists("Report", d["reference_report"]))
                elif d["action"] != "Go to Page":
                    self.assertTrue(frappe.db.exists("DocType", d["reference_document"]))

    def test_guide_links_point_at_the_getting_started_page(self):
        for name, d in step_files().items():
            with self.subTest(step=name):
                self.assertIn("/wiki/Getting-Started#", d["description"])


class TestOnboardingChecks(unittest.TestCase):
    def tearDown(self):
        frappe.db.rollback()

    def test_checks_run_on_a_real_site(self):
        for name, (check, message) in onboarding.get_checks().items():
            with self.subTest(step=name):
                self.assertIsInstance(check(), bool)
                self.assertTrue(message)

    def test_saving_a_holiday_list_ticks_its_step(self):
        frappe.db.set_value("Module Onboarding", onboarding.ONBOARDING, "is_complete", 0)
        frappe.db.value_cache.clear()
        frappe.db.set_value("Onboarding Step", "NC Holiday List", "is_complete", 0)
        frappe.get_doc(
            doctype="Holiday List", holiday_list_name="_Test NC Onboarding", from_date="2026-07-17", to_date="2027-07-16"
        ).insert()
        self.assertEqual(frappe.db.get_value("Onboarding Step", "NC Holiday List", "is_complete"), 1)

    def test_sync_ticks_done_steps_and_never_unticks(self):
        frappe.db.set_value("Onboarding Step", "NC Holiday List", "is_complete", 0)
        frappe.db.set_value("Onboarding Step", "NC Employee", "is_complete", 1)
        done = {"NC Holiday List": True, "NC Employee": False}
        with patch.object(onboarding, "_is_done", side_effect=lambda s: done.get(s, False)):
            onboarding.sync(["NC Holiday List", "NC Employee"])
        self.assertEqual(frappe.db.get_value("Onboarding Step", "NC Holiday List", "is_complete"), 1)
        self.assertEqual(frappe.db.get_value("Onboarding Step", "NC Employee", "is_complete"), 1)

    @patch.object(onboarding, "_is_done", return_value=False)
    def test_unfinished_entry_step_cannot_be_ticked(self, _done):
        with self.assertRaises(frappe.ValidationError):
            onboarding.update_onboarding_step("NC Holiday List", "is_complete", 1)

    @patch.object(onboarding, "frappe_update_onboarding_step")
    @patch.object(onboarding, "_is_done", return_value=False)
    def test_unfinished_page_step_is_left_pending(self, _done, original):
        result = onboarding.update_onboarding_step("NC Fiscal Year", "is_complete", 1)
        self.assertEqual(result, {"accepted": False})
        original.assert_not_called()

    @patch.object(onboarding, "frappe_update_onboarding_step")
    @patch.object(onboarding, "_is_done", return_value=False)
    def test_skip_and_unchecked_steps_pass_through(self, _done, original):
        frappe.db.set_value("Onboarding Step", {"name": ["like", "NC %"]}, {"is_complete": 0, "is_skipped": 0})
        results = [
            onboarding.update_onboarding_step("NC CBMS", "is_skipped", 1),
            onboarding.update_onboarding_step("NC Sales Register IRD", "is_complete", 1),
        ]
        self.assertEqual(results, [{"accepted": True}] * 2)
        self.assertEqual(original.call_count, 2)

    @patch.object(onboarding, "frappe_update_onboarding_step")
    def test_skipping_the_last_steps_needs_half_completed(self, original):
        steps = frappe.get_all("Onboarding Step Map", filters={"parent": onboarding.ONBOARDING}, pluck="step")
        last = steps[-1]
        for i, step in enumerate(steps[:-1]):
            frappe.db.set_value("Onboarding Step", step, {"is_complete": int(i < 2), "is_skipped": int(i >= 2)})
        frappe.db.set_value("Onboarding Step", last, {"is_complete": 0, "is_skipped": 0})
        with self.assertRaises(frappe.ValidationError):
            onboarding.update_onboarding_step(last, "is_skipped", 1)
        original.assert_not_called()

        for step in steps[:6]:
            frappe.db.set_value("Onboarding Step", step, {"is_complete": 1, "is_skipped": 0})
        self.assertEqual(onboarding.update_onboarding_step(last, "is_skipped", 1), {"accepted": True})
