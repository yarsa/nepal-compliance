frappe.ui.form.on("Leave Application", {
    leave_type: show_paper_certificate,
    total_leave_days: show_paper_certificate,
});

async function show_paper_certificate(frm) {
    if (!frm.doc.leave_type || frm.doc.docstatus !== 0) return;
    const { message } = await frappe.db.get_value("Leave Type", frm.doc.leave_type, "medical_certificate_required_after");
    const days = cint(message?.medical_certificate_required_after);
    frm.set_value("medical_certificate_required", cint(days && flt(frm.doc.total_leave_days) > days));
}
