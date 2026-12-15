frappe.provide("frappe.widget.widget_factory");

(() => {
	const ONBOARDINGS = ["Nepal Compliance", "Biometric Attendance"];
	const Base = frappe.widget.widget_factory.onboarding;
	if (!Base) return;

	frappe.widget.widget_factory.onboarding = class NepalComplianceOnboarding extends Base {
		is_nepal_compliance() {
			const name = this.onboarding_name || this.label;
			return ONBOARDINGS.some((o) => [o, __(o)].includes(name));
		}

		async refresh() {
			await super.refresh();
			if (this.is_nepal_compliance() && !this.in_customize_mode) this.load_step_status();
		}

		// The workspace keeps old step data in memory, so ask the server again
		load_step_status() {
			frappe.xcall("nepal_compliance.onboarding.get_step_status").then((status) => {
				let changed = false;
				for (const step of this.steps || []) {
					const fresh = status[step.name];
					if (!fresh) continue;
					if (!!fresh.is_complete !== !!step.is_complete || !!fresh.is_skipped !== !!step.is_skipped) {
						Object.assign(step, fresh);
						changed = true;
					}
				}
				if (!changed) return;
				this.set_body();
				if (this.steps.every((s) => s.is_complete || s.is_skipped)) this.show_success();
			});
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
				});
		}
	};
})();
