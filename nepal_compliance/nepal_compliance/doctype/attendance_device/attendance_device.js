frappe.ui.form.on("Attendance Device", {
    refresh(frm) {
        if (frm.is_new()) return;
        frm.add_custom_button(__("Punch Logs"), () =>
            frappe.set_route("List", "Attendance Device Log", { device: frm.doc.name })
        );
    },
});
