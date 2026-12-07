frappe.provide("frappe.widget.widget_factory");

(() => {
	const ONBOARDING = "Nepal Compliance";
	const Base = frappe.widget.widget_factory.onboarding;
	if (!Base) return;

	frappe.widget.widget_factory.onboarding = class NepalComplianceOnboarding extends Base {
		is_nepal_compliance() {
			const name = this.onboarding_name || this.label;
			return [ONBOARDING, __(ONBOARDING)].includes(name);
		}

		must_stay() {
			if (this.in_customize_mode || !this.is_nepal_compliance()) return false;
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
			if (!this.is_nepal_compliance()) return super.update_step_status(step, status, value, callback);

			frappe.route_hooks = {};
			frappe
				.call("frappe.desk.desktop.update_onboarding_step", { name: step.name, field: status, value })
				.then((r) => {
					if (r.message?.accepted === false) return;
					callback();
					step.$step
						.removeClass("pending complete skipped")
						.addClass(status === "is_complete" ? "complete" : "skipped");
					if (this.steps.every((s) => s.is_complete || s.is_skipped)) this.show_success();
					this.set_actions();
				});
		}
	};
})();
