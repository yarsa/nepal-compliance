frappe.ui.form.on("Attendance Device Log", {
    refresh(frm) {
        if (!["Unmapped", "Failed"].includes(frm.doc.status) || !frm.perm[0]?.write) return;
        frm.add_custom_button(__("Retry"), () =>
            frappe
                .call("nepal_compliance.biometric_attendance.retry_logs", { names: [frm.doc.name] })
                .then(() => frm.reload_doc())
        );
    },
});
