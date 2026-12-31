// Copyright (c) 2026, Yarsa Labs Pvt. Ltd. and contributors
// For license information, please see LICENSE at the root of this repository

frappe.ui.form.on("Policy Document", {
	refresh(frm) {
		frm.set_df_property("file", "options", {
			restrictions: { allowed_file_types: [".pdf"] },
			allow_toggle_private: false,
		});
		if (frm.is_new()) return;
		const can_add = nepal_compliance.policies.can_add_version(frm.doc);
		if (frm.doc.is_standard) {
			frm.disable_form();
			frm.set_intro(can_add
				? __("This document was added by the app, so it can't be edited. To update it, click Add Newer Version.")
				: __("This document was added by the app, so it can't be edited."), "blue");
		}
		frm.add_custom_button(__("View"), () => nepal_compliance.policies.open({ name: frm.doc.name }));
		if (can_add) {
			frm.add_custom_button(__("Add Newer Version"), () => nepal_compliance.policies.add_version(frm.doc));
		}
	},
});
