frappe.listview_settings["Attendance Device Log"] = {
    get_indicator(doc) {
        const colors = { Processed: "green", Duplicate: "gray", Unmapped: "orange", Failed: "red", Pending: "blue" };
        return [__(doc.status), colors[doc.status], `status,=,${doc.status}`];
    },
    onload(listview) {
        if (!frappe.model.can_write("Attendance Device Log")) return;
        listview.page.add_actions_menu_item(__("Retry"), () => {
            const names = listview.get_checked_items(true);
            if (!names.length) return;
            frappe
                .xcall("nepal_compliance.biometric_attendance.retry_logs", { names })
                .then((result) => {
                    const counts = Object.entries(result).map(([status, n]) => `${__(status)}: ${n}`);
                    frappe.show_alert({
                        message: counts.length ? counts.join(", ") : __("Nothing to retry"),
                        indicator: result.Processed ? "green" : "orange",
                    });
                    listview.refresh();
                });
        });
    },
};
