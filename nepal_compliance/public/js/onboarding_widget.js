frappe.provide("frappe.widget.widget_factory");

(() => {
	const ONBOARDING = "Nepal Compliance";
	const Base = frappe.widget.widget_factory.onboarding;
	if (!Base) return;

	frappe.widget.widget_factory.onboarding = class NepalComplianceOnboarding extends Base {
		must_stay() {
			const name = this.onboarding_name || this.label;
			if (this.in_customize_mode || ![ONBOARDING, __(ONBOARDING)].includes(name)) return false;
			const steps = this.steps || [];
			return steps.filter((s) => s.is_complete).length * 2 < steps.length;
		}

		is_dismissed() {
			return !this.must_stay() && super.is_dismissed();
		}

		set_actions() {
			super.set_actions();
			if (this.must_stay()) this.action_area.empty();
		}

		update_step_status(step, status, value, callback) {
			super.update_step_status(step, status, value, () => {
				callback();
				this.set_actions();
			});
		}
	};
})();
