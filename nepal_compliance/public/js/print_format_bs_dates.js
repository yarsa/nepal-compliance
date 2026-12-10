frappe.ui.form.on("Print Format", {
    refresh(frm) {
        const doc = frm.doc;
        if (frm.is_new() || !doc.format_data || doc.print_format_builder_beta || !frm.perm[0]?.write) return;

        const run = (method, done) =>
            frappe
                .xcall(`nepal_compliance.print_bs_dates.${method}`, { print_format: doc.name })
                .then((count) => {
                    frm.reload_doc();
                    frappe.show_alert({ message: done(count), indicator: "green" });
                });

        frm.add_custom_button(
            __("Add BS Dates"),
            () => run("add_bs_dates", (n) => __("Added a BS date under {0} date fields", [n])),
            __("BS Dates")
        );
        frm.add_custom_button(
            __("Remove BS Dates"),
            () => run("remove_bs_dates", (n) => __("Removed {0} BS dates", [n])),
            __("BS Dates")
        );
    },
});
