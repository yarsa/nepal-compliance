frappe.ui.form.on("Biometric Settings", {
    setup(frm) {
        // new users go through Create Agent User, which checks the email is free
        frm.set_df_property("agent_user", "only_select", 1);
        frm.set_query("agent_user", () => ({
            filters: { enabled: 1, name: ["not in", ["Administrator", "Guest"]] },
        }));
    },

    refresh(frm) {
        const is_system_manager = frappe.user.has_role("System Manager");
        frm.toggle_display("create_agent_user", is_system_manager);
        frm.toggle_display("show_agent_config", is_system_manager && !!frm.doc.agent_user);
        render_devices(frm);
    },

    create_agent_user(frm) {
        const dialog = new frappe.ui.Dialog({
            title: __("Create Agent User"),
            fields: [
                {
                    fieldname: "email",
                    fieldtype: "Data",
                    options: "Email",
                    label: __("Email"),
                    reqd: 1,
                    description: __(
                        "A new user only for the agent. It gets only the Attendance Device Agent role and new API keys. To use a user you already have, select it in Agent User instead."
                    ),
                },
            ],
            primary_action_label: __("Create"),
            primary_action({ email }) {
                frappe
                    .xcall("nepal_compliance.biometric_attendance.create_agent_user", { email })
                    .then((r) => {
                        dialog.hide();
                        frm.reload_doc();
                        show_config(r);
                    });
            },
        });
        dialog.show();
    },

    show_agent_config(frm) {
        if (frm.is_dirty()) {
            frappe.msgprint(__("Save the settings first."));
            return;
        }
        frappe.xcall("nepal_compliance.biometric_attendance.get_agent_config").then(show_config);
    },
});

function new_keys() {
    frappe.confirm(
        __(
            "Generate new API keys for this user? The old secret stops working, so an agent or anything else using it stops syncing until you update its config."
        ),
        () =>
            frappe
                .xcall("nepal_compliance.biometric_attendance.get_agent_config", { new_keys: 1 })
                .then(show_config)
    );
}

function show_config({ config }) {
    const note = __(
        "Save this as attendance_agent.ini next to the agent and fill in each device's host. Keep it private: it holds the API secret."
    );
    const dialog = new frappe.ui.Dialog({
        title: __("Agent Config"),
        size: "large",
        fields: [
            { fieldtype: "HTML", options: `<p>${note}</p>` },
            { fieldname: "config", fieldtype: "Code", read_only: 1, default: config },
        ],
        primary_action_label: __("Copy"),
        primary_action() {
            frappe.utils.copy_to_clipboard(config);
        },
        secondary_action_label: __("Generate New Keys"),
        secondary_action() {
            dialog.hide();
            new_keys();
        },
    });
    dialog.show();
}

function render_devices(frm) {
    const wrapper = frm.get_field("devices_html").$wrapper;
    frappe.db
        .get_list("Attendance Device", {
            fields: ["name", "device_name", "company", "enabled", "sync_status", "last_sync"],
            order_by: "device_name asc",
            limit: 100,
        })
        .then((devices) => {
            const colors = { Syncing: "green", "Not Syncing": "red", Waiting: "gray" };
            const rows = devices
                .map(
                    (d) => `<tr>
                        <td><a href="/app/attendance-device/${encodeURIComponent(d.name)}">${frappe.utils.escape_html(d.device_name)}</a></td>
                        <td>${frappe.utils.escape_html(d.name)}</td>
                        <td>${frappe.utils.escape_html(d.company || "")}</td>
                        <td>${
                            d.enabled
                                ? `<span class="indicator-pill ${colors[d.sync_status] || "gray"}">${__(d.sync_status)}</span>`
                                : `<span class="indicator-pill gray">${__("Disabled")}</span>`
                        }</td>
                        <td>${d.last_sync ? frappe.datetime.prettyDate(d.last_sync) : "-"}</td>
                    </tr>`
                )
                .join("");
            wrapper.html(`
                ${
                    devices.length
                        ? `<table class="table table-bordered">
                            <thead><tr><th>${__("Device")}</th><th>${__("Device ID")}</th><th>${__("Company")}</th><th>${__("Status")}</th><th>${__("Last Sync")}</th></tr></thead>
                            <tbody>${rows}</tbody>
                        </table>`
                        : `<p class="text-muted">${__("No devices yet.")}</p>`
                }
                <button class="btn btn-xs btn-default add-device">${__("Add Device")}</button>
            `);
            wrapper.find(".add-device").on("click", () => frappe.new_doc("Attendance Device"));
        });
}
