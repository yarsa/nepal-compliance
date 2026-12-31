frappe.ui.form.on("Leave Policy Detail", {
    leave_type(frm, cdt, cdn) {
        if (frappe.get_doc(cdt, cdn).leave_type !== "Annual Home Leave") return;
        // after HRMS fills in the maximum, which is 0 so that leave can carry forward
        frappe.after_ajax(() => {
            if (!flt(frappe.get_doc(cdt, cdn).annual_allocation)) {
                frappe.model.set_value(cdt, cdn, "annual_allocation", 18);
            }
        });
    },
});
