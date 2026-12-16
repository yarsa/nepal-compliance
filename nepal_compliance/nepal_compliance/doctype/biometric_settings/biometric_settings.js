frappe.ui.form.on("Biometric Settings", {
    setup(frm) {
        // new users go through Create API User, which checks the email is free
        frm.set_df_property("api_user", "only_select", 1);
        frm.set_query("api_user", () => ({
            filters: { enabled: 1, name: ["not in", ["Administrator", "Guest"]] },
        }));
    },

    refresh(frm) {
        const is_system_manager = frappe.user.has_role("System Manager");
        frm.set_df_property("api_user", "read_only", !is_system_manager);
        frm.toggle_display("create_api_user", is_system_manager);
        frm.toggle_display("show_sync_tool_config", is_system_manager && !!frm.doc.api_user);
        if (frm.doc.enabled) {
            render_overview(frm);
            render_devices(frm);
        }
    },

    enabled(frm) {
        frm.trigger("refresh");
    },

    create_api_user(frm) {
        if (frm.is_dirty()) {
            frappe.msgprint(__("Save the settings first."));
            return;
        }
        const dialog = new frappe.ui.Dialog({
            title: __("Create API User"),
            fields: [
                {
                    fieldname: "email",
                    fieldtype: "Data",
                    options: "Email",
                    label: __("Email"),
                    reqd: 1,
                    description: __(
                        "A new user only for the sync tool. It gets only the Biometric Sync Tool role and a new API Key and API Secret. To use a user you already have, select it in API User instead."
                    ),
                },
            ],
            primary_action_label: __("Create"),
            primary_action({ email }) {
                frappe
                    .xcall("nepal_compliance.biometric_attendance.create_api_user", { email })
                    .then((r) => {
                        dialog.hide();
                        frm.reload_doc();
                        show_config(r);
                    });
            },
        });
        dialog.show();
    },

    show_sync_tool_config(frm) {
        if (frm.is_dirty()) {
            frappe.msgprint(__("Save the settings first."));
            return;
        }
        frappe.xcall("nepal_compliance.biometric_attendance.get_sync_tool_config").then(show_config);
    },
});

function new_keys() {
    frappe.confirm(
        __(
            "Generate a new API Key and API Secret for this user? The old secret stops working, so the sync tool or anything else using it stops syncing until you update its config."
        ),
        () =>
            frappe
                .xcall("nepal_compliance.biometric_attendance.get_sync_tool_config", { new_keys: 1 })
                .then(show_config)
    );
}

function show_config({ config }) {
    const note = __(
        "Save this as local_config.ini next to biometric_sync.py. Keep it private: it holds the API Secret. The sync tool gets the devices and their IPs from this site."
    );
    const dialog = new frappe.ui.Dialog({
        title: __("Sync Tool Config"),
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

const SYNC_TOOL_STALE_MINUTES = 15;

const STYLE = `<style>
    .nc-bio-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: var(--margin-sm); }
    .nc-bio-stat { display: block; padding: var(--padding-sm) var(--padding-md); border: 1px solid var(--border-color);
        border-radius: var(--border-radius-md); color: var(--text-color); }
    a.nc-bio-stat:hover { text-decoration: none; background: var(--fg-hover-color); }
    .nc-bio-stat .value { font-size: var(--text-2xl); font-weight: 600; }
    .nc-bio-stat .label { color: var(--text-muted); font-size: var(--text-sm); }
    .nc-bio-stat.red .value { color: var(--red-600); }
    .nc-bio-stat.orange .value { color: var(--orange-600); }
    .nc-bio-devices tbody tr { cursor: pointer; }
    .nc-bio-devices td, .nc-bio-devices th { vertical-align: middle; }
    .nc-bio-error { max-width: 320px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>`;

function list_url(doctype, filters) {
    const params = Object.entries(filters).map(([key, value]) => [key, Array.isArray(value) ? JSON.stringify(value) : value]);
    const query = new URLSearchParams(params).toString();
    return `/app/${frappe.router.slug(doctype)}${query ? `?${query}` : ""}`;
}

function render_overview(frm) {
    const wrapper = frm.get_field("overview_html").$wrapper;
    const DEVICE = "Attendance Device";
    const LOG = "Attendance Device Log";
    Promise.all([
        frappe.db.count(DEVICE, { filters: { enabled: 1 } }),
        frappe.db.count(DEVICE, { filters: { enabled: 1, sync_status: "Not Syncing" } }),
        frappe.db.count(LOG, { filters: { status: "Unmapped" } }),
        frappe.db.count(LOG, { filters: { status: "Failed" } }),
        frappe.db.count(DEVICE, { filters: { enabled: 1, last_error: ["is", "set"] } }),
    ]).then(([devices, not_syncing, unmapped, failed, errors]) => {
        const last_seen = frm.doc.sync_tool_last_seen;
        const stale = !last_seen || frappe.datetime.get_minute_diff(frappe.datetime.now_datetime(), last_seen) > SYNC_TOOL_STALE_MINUTES;
        const stats = [
            [devices, __("Active Devices"), "", list_url(DEVICE, { enabled: 1 })],
            [last_seen ? frappe.datetime.prettyDate(last_seen) : __("Never"), __("Sync Tool Last Seen"), stale ? "red" : ""],
            [not_syncing, __("Not Syncing"), "red", list_url(DEVICE, { enabled: 1, sync_status: "Not Syncing" })],
            [errors, __("Connection Errors"), "red", list_url(DEVICE, { enabled: 1, last_error: ["is", "set"] })],
            [unmapped, __("Unmapped Punches"), "orange", list_url(LOG, { status: "Unmapped" })],
            [failed, __("Failed Punches"), "red", list_url(LOG, { status: "Failed" })],
        ];
        wrapper.html(`${STYLE}<div class="nc-bio-stats">${stats
            .map(([value, label, color, url]) => {
                const tag = url ? "a" : "div";
                return `<${tag} class="nc-bio-stat ${value ? color : ""}" ${url ? `href="${url}"` : ""}>
                    <div class="value">${value}</div><div class="label">${label}</div>
                </${tag}>`;
            })
            .join("")}</div>`);
    });
}

function render_devices(frm) {
    const wrapper = frm.get_field("devices_html").$wrapper;
    const limit = 20;
    frappe.db
        .get_list("Attendance Device", {
            fields: ["name", "device_name", "ip", "company", "enabled", "sync_status", "last_sync", "last_error"],
            order_by: "device_name asc",
            limit: limit + 1,
        })
        .then((devices) => {
            const colors = { Syncing: "green", "Not Syncing": "red", Waiting: "gray", Error: "red" };
            const esc = frappe.utils.escape_html;
            const rows = devices
                .slice(0, limit)
                .map((d) => {
                    const status = !d.enabled ? "Disabled" : d.last_error ? "Error" : d.sync_status;
                    const error = d.enabled && d.last_error
                        ? `<div class="text-muted small nc-bio-error" title="${esc(d.last_error)}">${esc(d.last_error)}</div>`
                        : "";
                    const last_sync = d.last_sync
                        ? `<span title="${esc(frappe.datetime.str_to_user(d.last_sync))}">${frappe.datetime.prettyDate(d.last_sync)}</span>`
                        : `<span class="text-muted">${__("Never")}</span>`;
                    return `<tr data-name="${esc(d.name)}">
                        <td><a class="bold" href="/app/${frappe.router.slug("Attendance Device")}/${encodeURIComponent(d.name)}">${esc(d.device_name)}</a><div class="text-muted small">${__("ID")} ${esc(d.name)} · ${esc(d.ip || "")}</div></td>
                        <td>${esc(d.company || "")}</td>
                        <td><span class="indicator-pill ${colors[status] || "gray"}">${__(status)}</span>${error}</td>
                        <td>${last_sync}</td>
                    </tr>`;
                })
                .join("");
            const table = `<table class="table table-hover nc-bio-devices">
                <thead><tr><th>${__("Device")}</th><th>${__("Company")}</th><th>${__("Status")}</th><th>${__("Last Sync")}</th></tr></thead>
                <tbody>${rows}</tbody>
            </table>`;
            const empty = `<p class="text-muted">${__("No devices yet. Add one for each device on the office network.")}</p>`;
            const more =
                devices.length > limit
                    ? `<a class="btn btn-xs btn-default ml-2" href="${list_url("Attendance Device", {})}">${__("View All")}</a>`
                    : "";
            wrapper.html(`${STYLE}${devices.length ? table : empty}
                <button class="btn btn-xs btn-default add-device">${frappe.utils.icon("add", "xs")} ${__("Add Device")}</button>${more}`);
            wrapper.find(".add-device").on("click", () => frappe.new_doc("Attendance Device"));
            wrapper.find("tbody tr").on("click", (e) => {
                if ($(e.target).closest("a").length) return;
                frappe.set_route("Form", "Attendance Device", $(e.currentTarget).attr("data-name"));
            });
        });
}
