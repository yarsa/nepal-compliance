// Copyright (c) 2025, Yarsa Labs Pvt. Ltd. and contributors
// For license information, please see LICENSE at the root of this repository

frappe.ui.form.on("CBMS Settings", {
	refresh(frm) {
		frm.add_custom_button(__("Taxpayer Portal"), () =>
			window.open("https://taxpayerportal.ird.gov.np/taxpayer/app.html", "_blank", "noopener")
		);
		set_endpoints_editable(frm, Boolean(frm.nc_endpoints_unlocked));

		if (!frm.doc.configure_cbms) {
			frm.set_intro(__("CBMS is off. Submitted invoices are not sent to IRD."), "blue");
			return;
		}
		frm.set_intro("");
		if (frm.is_dirty()) return;

		const generation = (frm.nc_summary_generation = (frm.nc_summary_generation || 0) + 1);
		frappe
			.xcall("nepal_compliance.nepal_compliance.doctype.cbms_settings.cbms_settings.get_sync_summary")
			.then((summary) => {
				if (generation === frm.nc_summary_generation) show_sync_summary(frm, summary);
			});
	},

	configure_cbms(frm) {
		frm.refresh();
	},

	edit_endpoints(frm) {
		frappe.warn(
			__("Edit IRD Endpoints?"),
			__(
				"These are the addresses IRD publishes for CBMS. A wrong address stops every invoice from reaching IRD. Change them only if IRD has published new ones."
			),
			() => {
				frm.nc_endpoints_unlocked = true;
				set_endpoints_editable(frm, true);
			},
			__("Edit Anyway")
		);
	},

	after_save(frm) {
		frm.nc_endpoints_unlocked = false;
	},
});

function set_endpoints_editable(frm, editable) {
	for (const field of ["sales_api_url", "credit_note_api_url"]) {
		frm.set_df_property(field, "read_only", editable ? 0 : 1);
	}
	frm.toggle_display("edit_endpoints", !editable);
}

function show_sync_summary(frm, { synced, failed, not_sent }) {
	frm.dashboard.add_indicator(__("Synced: {0}", [synced]), "green");
	frm.dashboard.add_indicator(__("Failed: {0}", [failed]), failed ? "red" : "gray");
	frm.dashboard.add_indicator(__("Not Sent: {0}", [not_sent]), not_sent ? "orange" : "gray");

	const unsynced = failed + not_sent;
	if (!unsynced) return;

	frm.add_custom_button(
		__("View Unsynced Invoices"),
		() => frappe.set_route("List", "Sales Invoice", { docstatus: 1, cbms_status: ["!=", "Success"] }),
		__("CBMS")
	);
	frm.add_custom_button(
		__("Retry Unsynced Invoices"),
		() =>
			frappe.confirm(
				__("Send {0} unsynced invoice(s) to IRD CBMS again?", [unsynced]),
				() =>
					frappe.call({
						method: "nepal_compliance.cbms_api.sync_failed_cbms_invoices",
						freeze: true,
						freeze_message: __("Queueing invoices..."),
					})
			),
		__("CBMS")
	);
}
