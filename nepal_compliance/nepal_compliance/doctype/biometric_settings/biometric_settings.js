frappe.ui.form.on("Biometric Settings", {
    setup(frm) {
        // new users go through Create API User, which checks the email is free
        frm.set_df_property("api_user", "only_select", 1);
        frm.set_query("api_user", () => ({
            filters: { enabled: 1, name: ["not in", ["Administrator", "Guest"]] },
        }));
    },

    refresh(frm) {
        frm.set_df_property("api_user", "read_only", !frappe.user.has_role("System Manager"));
        frm.nc_bio_filter = frm.nc_bio_filter || "All";
        render_hero(frm);
        if (frm.doc.enabled) load(frm);
    },

    enabled(frm) {
        frm.trigger("refresh");
    },
});

const SYNC_TOOL_STALE_MINUTES = 15;
const DEVICE = "Attendance Device";
const LOG = "Attendance Device Log";
const DEVICE_LIMIT = 20;
const AREAS = ["Devices", "Sync Tool", "Punches"];
const esc = (value) => frappe.utils.escape_html(value == null ? "" : String(value));
const dot = (color) => `<span class="nc-bio-dot nc-bio-dot--${color}" aria-hidden="true"></span>`;

const STYLE = `<style>
    .nc-bio-hero { display: flex; flex-wrap: wrap; align-items: center; gap: var(--padding-md) var(--padding-lg); padding: var(--padding-lg); border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); }
    .nc-bio-hero-icon { display: grid; flex: none; width: 56px; height: 56px; place-items: center; border-radius: 50%; }
    .nc-bio-hero-icon--red { background: var(--bg-red); color: var(--text-on-red); }
    .nc-bio-hero-icon--green { background: var(--bg-green); color: var(--text-on-green); }
    .nc-bio-hero-icon--gray { background: var(--bg-light-gray); color: var(--text-muted); }
    .nc-bio-hero-icon .icon { width: 24px; height: 24px; }
    .nc-bio-hero-text { flex: 1; min-width: 220px; }
    .nc-bio-hero-title { margin: 0; color: var(--heading-color); font-size: var(--text-2xl); font-weight: 600; }
    .nc-bio-hero-line { margin: 4px 0 0; color: var(--text-muted); }
    .nc-bio-switch { padding: 6px 12px; border: 1px solid var(--border-color); border-radius: var(--border-radius-md); }
    .nc-bio-switch .frappe-control { margin-bottom: 0; }
    .nc-bio-switch .help-box { display: none; }
    .nc-bio-stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); row-gap: var(--padding-md); margin-top: var(--margin-lg); }
    .nc-bio-stat { display: block; min-width: 0; padding: 0 var(--padding-md); border-left: 1px solid var(--border-color); color: inherit; }
    .nc-bio-stat:first-child { padding-left: 0; border-left: 0; }
    a.nc-bio-stat:hover { color: inherit; text-decoration: none; }
    a.nc-bio-stat:hover .nc-bio-stat-value { text-decoration: underline; }
    .nc-bio-stat-label { display: flex; align-items: center; gap: 6px; color: var(--text-muted); font-size: var(--text-sm); }
    .nc-bio-stat-value { margin-top: 6px; color: var(--heading-color); font-size: var(--text-2xl); font-weight: 600; font-variant-numeric: tabular-nums; }
    .nc-bio-stat-value small { color: var(--text-muted); font-size: var(--text-base); font-weight: 400; }
    .nc-bio-stat-sub { overflow: hidden; color: var(--text-muted); font-size: var(--text-sm); text-overflow: ellipsis; white-space: nowrap; }
    .nc-bio-stat-sub--bad { color: var(--red-600); }
    .nc-bio-head { display: flex; flex-wrap: wrap; align-items: center; gap: var(--padding-sm) var(--padding-md); margin: var(--margin-xl) 0 var(--margin-sm); }
    .nc-bio-head h4 { margin: 0; color: var(--heading-color); font-size: var(--text-lg); font-weight: 600; }
    .nc-bio-head-meta { color: var(--text-muted); font-size: var(--text-sm); font-variant-numeric: tabular-nums; }
    .nc-bio-head > .btn, .nc-bio-head > .nc-bio-filter { margin-left: auto; }
    .nc-bio-filter { display: flex; padding: 2px; border-radius: var(--border-radius-md); background: var(--bg-light-gray); }
    .nc-bio-filter button { padding: 3px 10px; border: 0; border-radius: var(--border-radius-sm); background: none; color: var(--text-muted); font-size: var(--text-sm); }
    .nc-bio-filter button.active { background: var(--card-bg); color: var(--text-color); box-shadow: var(--shadow-sm); }
    .nc-bio-filter span { margin-left: 4px; color: var(--text-light); font-variant-numeric: tabular-nums; }
    .nc-bio-rows { margin: 0; padding: 0; list-style: none; border-top: 1px solid var(--border-color); border-bottom: 1px solid var(--border-color); }
    .nc-bio-rows > li + li { border-top: 1px solid var(--border-color); }
    .nc-bio-issue { display: flex; flex-wrap: wrap; align-items: center; gap: var(--padding-sm) var(--padding-md); padding: var(--padding-sm) 0; min-height: 56px; }
    .nc-bio-issue > .nc-bio-dot { align-self: flex-start; margin-top: 8px; }
    .nc-bio-issue-body { flex: 1; min-width: 240px; }
    .nc-bio-issue-title { color: var(--text-color); font-weight: 500; }
    .nc-bio-issue-meta { margin-top: 2px; color: var(--text-muted); font-size: var(--text-sm); }
    .nc-bio-issue-action { display: flex; flex-wrap: wrap; align-items: center; gap: var(--padding-sm); }
    .nc-bio-issue-action .frappe-control { width: 220px; margin-bottom: 0; }
    .nc-bio-issue-action .control-label, .nc-bio-issue-action .help-box { display: none; }
    .nc-bio-step-mark { display: grid; flex: none; align-self: flex-start; width: 20px; height: 20px; margin-top: 1px; place-items: center; border-radius: 50%; background: var(--bg-light-gray); color: var(--text-muted); font-size: var(--text-xs); font-weight: 600; }
    .nc-bio-step-mark--done { background: var(--bg-green); color: var(--text-on-green); }
    .nc-bio-clear { display: flex; align-items: center; gap: var(--padding-sm); padding: var(--padding-md); border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); color: var(--text-muted); }
    .nc-bio-devices { margin-bottom: 0; }
    .nc-bio-devices tbody tr { cursor: pointer; }
    .nc-bio-devices td, .nc-bio-devices th { vertical-align: middle; }
    .nc-bio-devices .muted-row a { color: var(--text-muted); }
    .nc-bio-status { display: inline-flex; align-items: center; gap: 8px; }
    .nc-bio-error { max-width: 280px; padding-left: 16px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .nc-bio-dot { display: inline-block; flex: none; width: 8px; height: 8px; border-radius: 50%; }
    .nc-bio-dot--red { background: var(--red-500); }
    .nc-bio-dot--orange { background: var(--orange-500); }
    .nc-bio-dot--green { background: var(--green-500); }
    .nc-bio-dot--gray { background: var(--gray-400); }
    .nc-bio-sheet > li { display: flex; align-items: center; gap: var(--padding-md); min-height: 48px; padding: 6px 0; }
    .nc-bio-sheet-label { flex: none; width: 130px; color: var(--text-muted); font-size: var(--text-sm); }
    .nc-bio-sheet-value { display: flex; flex: 1; min-width: 0; align-items: center; justify-content: space-between; gap: var(--padding-sm); }
    .nc-bio-sheet-value .frappe-control { flex: 1; margin-bottom: 0; }
    .nc-bio-sheet-value .control-label, .nc-bio-sheet-value .help-box { display: none; }
    .nc-bio-sheet-value--bad { color: var(--red-600); }
    .nc-bio-retention { justify-content: flex-start; }
    .nc-bio-retention .frappe-control { flex: none; width: 96px; }
    .nc-bio-punch { display: flex; gap: var(--padding-sm); padding: 10px 0; }
    .nc-bio-punch > .icon { flex: none; margin-top: 2px; }
    .nc-bio-punch-body { flex: 1; min-width: 0; }
    .nc-bio-punch-top { display: flex; align-items: baseline; gap: var(--padding-sm); }
    .nc-bio-punch-top a, .nc-bio-punch-top span:first-child { overflow: hidden; color: var(--text-color); font-weight: 500; text-overflow: ellipsis; white-space: nowrap; }
    .nc-bio-punch-time { flex: none; margin-left: auto; color: var(--text-muted); font-size: var(--text-sm); font-variant-numeric: tabular-nums; }
    .nc-bio-punch-meta { overflow: hidden; color: var(--text-muted); font-size: var(--text-sm); text-overflow: ellipsis; white-space: nowrap; }
    .nc-bio-punch--Processed > .icon { stroke: var(--green-600); }
    .nc-bio-punch--Duplicate > .icon { stroke: var(--gray-500); }
    .nc-bio-punch--Unmapped > .icon { stroke: var(--orange-500); }
    .nc-bio-punch--Failed > .icon { stroke: var(--red-500); }
    .nc-bio-empty { padding: var(--padding-lg) 0; color: var(--text-muted); text-align: center; }
    @media (max-width: 767px) {
        .nc-bio-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        .nc-bio-stat:nth-child(3) { padding-left: 0; border-left: 0; }
        .nc-bio-issue-action { padding-left: 20px; }
        .nc-bio-sheet-label { width: 110px; }
    }
</style>`;

function list_url(doctype, filters) {
    const params = Object.entries(filters).map(([key, value]) => [key, Array.isArray(value) ? JSON.stringify(value) : value]);
    const query = new URLSearchParams(params).toString();
    return `/app/${frappe.router.slug(doctype)}${query ? `?${query}` : ""}`;
}

function is_stale(frm) {
    const last_seen = frm.doc.sync_tool_last_seen;
    return !last_seen || frappe.datetime.get_minute_diff(frappe.datetime.now_datetime(), last_seen) > SYNC_TOOL_STALE_MINUTES;
}

// before the first report the page is a set-up checklist
const is_fresh = (frm) => !frm.doc.sync_tool_last_seen;

// one word for the whole set-up, then the sentence behind it
function hero_state(frm, data) {
    if (!frm.doc.enabled) {
        return { tone: "gray", icon: "lock", title: __("Turned off"), line: __("Punches from the sync tool are refused. Devices and punch logs are kept.") };
    }
    if (!data) return { tone: "gray", icon: "scan", title: __("Biometric Attendance"), line: __("Loading...") };
    if (is_fresh(frm)) {
        return { tone: "gray", icon: "scan", title: __("Not set up yet"), line: __("Three steps below, and punches start turning into check-ins.") };
    }
    const parts = [];
    if (data.not_syncing) parts.push(__("{0} of {1} devices stopped syncing", [data.not_syncing, data.active]));
    if (data.to_fix) parts.push(__("{0} punches need a fix", [data.to_fix]));
    if (data.stale) parts.push(__("the sync tool is silent"));
    if (data.waiting.length) parts.push(__("{0} devices haven't synced yet", [data.waiting.length]));
    if (parts.length) {
        const line = parts.join(", ");
        return { tone: "red", icon: "scan", title: __("Needs attention"), line: line.charAt(0).toUpperCase() + line.slice(1) + "." };
    }
    return { tone: "green", icon: "scan", title: __("All syncing"), line: __("{0} devices reported in the last few minutes.", [data.active]) };
}

function render_hero(frm, data) {
    const wrapper = frm.get_field("overview_html").$wrapper;
    const enabled = frm.fields_dict.enabled.$wrapper.detach();
    const hero = hero_state(frm, data);
    wrapper.html(`${STYLE}
        <div class="nc-bio-hero">
            <span class="nc-bio-hero-icon nc-bio-hero-icon--${hero.tone}">${frappe.utils.icon(hero.icon, "md")}</span>
            <div class="nc-bio-hero-text">
                <h3 class="nc-bio-hero-title">${esc(hero.title)}</h3>
                <p class="nc-bio-hero-line">${esc(hero.line)}</p>
            </div>
            <div class="nc-bio-switch"></div>
        </div>
        ${data && frm.doc.enabled && !is_fresh(frm) ? stats_html(frm, data) : ""}`);
    wrapper.find(".nc-bio-switch").append(enabled);
}

function stats_html(frm, data) {
    const last_seen = frm.doc.sync_tool_last_seen;
    const silent_days = frappe.datetime.get_day_diff(frappe.datetime.get_today(), last_seen.slice(0, 10));
    const disabled = data.total - data.active;
    const stats = [
        {
            label: __("Devices"),
            value: `${esc(data.active)}<small> / ${esc(data.total)}</small>`,
            sub: data.not_syncing ? __("{0} not syncing", [data.not_syncing]) : disabled ? __("{0} disabled", [disabled]) : __("All active"),
            bad: !!data.not_syncing,
            url: list_url(DEVICE, {}),
        },
        {
            label: __("Sync Tool"),
            value: esc(data.stale ? __("{0}d", [silent_days]) : __("Live")),
            sub: data.stale
                ? __("Silent since {0}", [frappe.datetime.str_to_user(last_seen, false, true)])
                : __("Reported {0}", [frappe.datetime.prettyDate(last_seen)]),
            bad: data.stale,
        },
        {
            label: __("Punches Today"),
            value: esc(format_number(data.today, null, 0)),
            sub: __("{0} processed in all", [format_number(data.logs.Processed, null, 0)]),
            url: list_url(LOG, { punch_time: [">=", frappe.datetime.get_today()] }),
        },
        {
            label: __("To Fix"),
            value: esc(data.to_fix),
            sub: data.to_fix ? __("{0} unmapped · {1} failed", [data.logs.Unmapped, data.logs.Failed]) : __("Nothing waiting"),
            bad: !!data.to_fix,
            url: list_url(LOG, { status: ["in", ["Unmapped", "Failed"]] }),
        },
    ];
    return `<div class="nc-bio-stats">${stats
        .map((s) => {
            const tag = s.url ? "a" : "div";
            return `<${tag} class="nc-bio-stat" ${s.url ? `href="${s.url}"` : ""}>
                <div class="nc-bio-stat-label">${s.bad ? dot("red") : ""}${esc(s.label)}</div>
                <div class="nc-bio-stat-value">${s.value}</div>
                <div class="nc-bio-stat-sub ${s.bad ? "nc-bio-stat-sub--bad" : ""}">${esc(s.sub)}</div>
            </${tag}>`;
        })
        .join("")}</div>`;
}

function load(frm) {
    const statuses = ["Processed", "Duplicate", "Unmapped", "Failed"];
    Promise.all([
        frappe.db.get_list(DEVICE, {
            fields: ["name", "device_name", "ip", "port", "company", "enabled", "sync_status", "last_sync", "last_error"],
            order_by: "device_name asc",
            limit: DEVICE_LIMIT + 1,
        }),
        frappe.db.count(DEVICE),
        frappe.db.count(DEVICE, { filters: { enabled: 1 } }),
        // fetched on their own, so a device past the table's limit still counts
        frappe.db.get_list(DEVICE, {
            fields: ["name", "device_name", "ip", "port", "sync_status", "last_sync", "last_error"],
            filters: { enabled: 1 },
            or_filters: [["last_error", "is", "set"], ["sync_status", "in", ["Not Syncing", "Waiting"]]],
            order_by: "device_name asc",
            limit: 500,
        }),
        Promise.all(statuses.map((status) => frappe.db.count(LOG, { filters: { status } }))),
        frappe.db.count(LOG, { filters: { punch_time: [">=", frappe.datetime.get_today()] } }),
        frappe.db.get_list(LOG, {
            filters: { status: "Unmapped" },
            fields: ["device_user_id", "device", "count(name) as punches", "min(punch_time) as first", "max(punch_time) as last"],
            group_by: "device_user_id, device",
            order_by: "punches desc",
            limit: 20,
        }),
        frappe.db.get_list(LOG, {
            fields: ["name", "punch_time", "employee", "device_user_id", "device", "status", "log_type", "error"],
            order_by: "punch_time desc",
            limit: 5,
        }),
    ]).then(([devices, total, active, unwell, log_counts, today, unmapped, recent]) => {
        const logs = Object.fromEntries(statuses.map((status, i) => [status, log_counts[i]]));
        const troubled = unwell.filter((d) => d.last_error || d.sync_status === "Not Syncing");
        const waiting = unwell.filter((d) => !d.last_error && d.sync_status === "Waiting");
        const data = {
            devices,
            total,
            active,
            troubled,
            waiting,
            not_syncing: troubled.length,
            logs,
            today,
            unmapped,
            recent,
            to_fix: logs.Unmapped + logs.Failed,
            stale: !is_fresh(frm) && is_stale(frm),
            device_name: (name) => devices.find((d) => d.name === name)?.device_name || name,
        };
        frm.toggle_display(["devices_html", "setup_section"], !is_fresh(frm));
        render_hero(frm, data);
        render_issues(frm, data);
        if (is_fresh(frm)) return;
        render_devices(frm, data);
        render_setup(frm, data);
        render_punches(frm, data);
    });
}

function setup_steps(frm, data) {
    return [
        {
            key: "user",
            done: !!frm.doc.api_user,
            title: __("Pick the API user"),
            meta: __("The sync tool signs in as this user. It needs the Biometric Sync Tool role."),
        },
        {
            key: "config",
            done: false,
            title: __("Copy the config to the sync tool computer"),
            meta: __("Save it as local_config.ini next to biometric_sync.py, then start biometric_sync.py on the office network."),
        },
        {
            key: "device",
            done: data.devices.length > 0,
            title: __("Add your first device"),
            meta: data.devices.length
                ? __("{0} added. The sync tool reads them from here.", [data.devices.length])
                : __("One for each device on the office network. The sync tool reads them from here."),
        },
    ];
}

// only what is wrong, each row with its own fix
function issue_list(frm, data) {
    const issues = [];
    if (data.stale) {
        issues.push({
            key: "sync",
            area: "Sync Tool",
            color: "red",
            title: __("Sync tool silent since {0}", [frappe.datetime.str_to_user(frm.doc.sync_tool_last_seen, false, true)]),
            meta: __("Check that the computer running biometric_sync.py is on and on the office network."),
        });
    }
    for (const d of data.troubled) {
        const address = [d.ip, d.port].filter(Boolean).join(":");
        issues.push({
            key: "device",
            device: d.name,
            area: "Devices",
            color: "red",
            title: d.last_error ? __("{0} has an error", [d.device_name]) : __("{0} stopped syncing", [d.device_name]),
            meta: `${d.last_error || address} · ${__("last sync {0}", [d.last_sync ? frappe.datetime.prettyDate(d.last_sync) : __("never")])}`,
        });
    }
    for (const d of data.waiting) {
        issues.push({
            key: "device",
            device: d.name,
            area: "Devices",
            color: "orange",
            title: __("{0} hasn't synced yet", [d.device_name]),
            meta: __("Check that the sync tool can reach {0}.", [[d.ip, d.port].filter(Boolean).join(":")]),
        });
    }
    data.unmapped.forEach((u, index) => {
        const span = [...new Set([u.first, u.last].map((t) => frappe.datetime.str_to_user(t, false, true)))].join(" – ");
        issues.push({
            key: "map",
            index,
            area: "Punches",
            color: "orange",
            title: __("User ID {0} on {1} matches no employee", [u.device_user_id, data.device_name(u.device)]),
            meta: `${__("{0} punches", [u.punches])} · ${span}`,
        });
    });
    if (data.logs.Failed) {
        issues.push({
            key: "retry",
            area: "Punches",
            color: "red",
            title: __("{0} punches failed", [data.logs.Failed]),
            meta: __("Most often there is no shift on that day. Fix the shift, then retry."),
        });
    }
    return issues;
}

function render_issues(frm, data) {
    const wrapper = frm.get_field("issues_html").$wrapper;
    const is_system_manager = frappe.user.has_role("System Manager");
    const api_user = frm.fields_dict.api_user.$wrapper;
    // .html() strips the control's event handlers, so move it out of the checklist first
    if ($.contains(wrapper[0], api_user[0])) frm.fields_dict.setup_section.wrapper.append(api_user.detach());

    if (is_fresh(frm)) {
        const steps = setup_steps(frm, data);
        wrapper.html(`<div class="nc-bio-head"><h4>${__("Set Up")}</h4>
                <span class="nc-bio-head-meta">${__("{0} of {1} done", [steps.filter((s) => s.done).length, steps.length])}</span></div>
            <ul class="nc-bio-rows">${steps
                .map((s, i) => `<li class="nc-bio-issue" data-key="${s.key}">
                    <span class="nc-bio-step-mark ${s.done ? "nc-bio-step-mark--done" : ""}" aria-hidden="true">${s.done ? frappe.utils.icon("tick", "xs") : i + 1}</span>
                    <div class="nc-bio-issue-body"><div class="nc-bio-issue-title">${esc(s.title)}</div><div class="nc-bio-issue-meta">${esc(s.meta)}</div></div>
                    <div class="nc-bio-issue-action"></div>
                </li>`)
                .join("")}</ul>`);
        const action = (key) => wrapper.find(`[data-key="${key}"] .nc-bio-issue-action`);
        action("user").append(api_user);
        if (is_system_manager) {
            $(`<button class="btn btn-xs btn-default">${__("Create API User")}</button>`).on("click", () => create_api_user(frm)).appendTo(action("user"));
            $(`<button class="btn btn-xs btn-default" ${frm.doc.api_user ? "" : "disabled"}>${__("Sync Tool Config")}</button>`)
                .on("click", () => show_sync_tool_config(frm))
                .appendTo(action("config"));
        }
        if (frappe.model.can_create(DEVICE)) {
            $(`<button class="btn btn-xs btn-default">${__("Add Device")}</button>`).on("click", () => frappe.new_doc(DEVICE)).appendTo(action("device"));
        }
        return;
    }

    const issues = issue_list(frm, data);
    if (!issues.some((i) => i.area === frm.nc_bio_filter)) frm.nc_bio_filter = "All";
    const shown = issues.filter((i) => frm.nc_bio_filter === "All" || i.area === frm.nc_bio_filter);
    const filter = issues.length
        ? `<div class="nc-bio-filter" role="tablist">${["All", ...AREAS.filter((area) => issues.some((i) => i.area === area))]
              .map((area) => {
                  const count = area === "All" ? issues.length : issues.filter((i) => i.area === area).length;
                  const active = frm.nc_bio_filter === area;
                  return `<button type="button" role="tab" data-area="${area}" class="${active ? "active" : ""}" aria-selected="${active}">${esc(__(area))}<span>${count}</span></button>`;
              })
              .join("")}</div>`
        : "";
    const body = shown.length
        ? `<ul class="nc-bio-rows">${shown
              .map((i, n) => `<li class="nc-bio-issue" data-n="${n}">
                  ${dot(i.color)}
                  <div class="nc-bio-issue-body">
                      <div class="nc-bio-issue-title">${esc(i.title)}</div>
                      <div class="nc-bio-issue-meta">${esc(__(i.area))} · ${esc(i.meta)}</div>
                  </div>
                  <div class="nc-bio-issue-action"></div>
              </li>`)
              .join("")}</ul>`
        : `<div class="nc-bio-clear">${dot("green")}${__("Nothing needs a look. Every device is syncing and every punch found its employee.")}</div>`;
    wrapper.html(`<div class="nc-bio-head"><h4>${__("Needs a Look")}</h4>${filter}</div>${body}`);

    wrapper.find(".nc-bio-filter button").on("click", (e) => {
        frm.nc_bio_filter = $(e.currentTarget).attr("data-area");
        render_issues(frm, data);
    });

    const can_map = frappe.model.can_write("Employee");
    const can_retry = frappe.model.can_write(LOG);
    shown.forEach((issue, n) => {
        const action = wrapper.find(`[data-n="${n}"] .nc-bio-issue-action`);
        if (issue.key === "sync" && is_system_manager && frm.doc.api_user) {
            $(`<button class="btn btn-xs btn-default">${__("Sync Tool Config")}</button>`).on("click", () => show_sync_tool_config(frm)).appendTo(action);
        }
        if (issue.key === "device") {
            $(`<button class="btn btn-xs btn-default">${__("Open Device")}</button>`).on("click", () => frappe.set_route("Form", DEVICE, issue.device)).appendTo(action);
        }
        if (issue.key === "map" && can_map) make_picker(frm, data, data.unmapped[issue.index], action);
        if (issue.key === "retry" && can_retry) {
            $(`<button class="btn btn-xs btn-default">${__("Retry")}</button>`).on("click", (e) => retry_failed(frm, $(e.currentTarget))).appendTo(action);
        }
    });
}

function make_picker(frm, data, unmapped, parent) {
    const button = $(`<button class="btn btn-xs btn-default" disabled>${__("Map")}</button>`);
    const control = frappe.ui.form.make_control({
        parent,
        df: {
            fieldtype: "Link",
            options: "Employee",
            fieldname: `nc_bio_employee_${frappe.scrub(unmapped.device_user_id)}_${frappe.scrub(unmapped.device)}`,
            placeholder: __("Who is this?"),
            only_select: 1,
            // a punch goes to the employee's own company, so anyone active can be mapped
            get_query: () => ({ filters: { status: "Active" } }),
            change: () => button.prop("disabled", !control.get_value()),
        },
        render_input: true,
    });
    button.appendTo(parent).on("click", () => map_employee(frm, unmapped, control.get_value()));
}

function retry_failed(frm, button) {
    button.prop("disabled", true);
    frappe.db
        .get_list(LOG, { filters: { status: "Failed" }, pluck: "name", limit: 500 })
        .then((names) => frappe.xcall("nepal_compliance.biometric_attendance.retry_logs", { names }))
        .then((result) => {
            const done = Object.entries(result || {})
                .map(([status, count]) => `${count} ${__(status)}`)
                .join(", ");
            frappe.show_alert({ message: __("Retried: {0}", [done || __("nothing")]), indicator: "green" });
            load(frm);
        })
        .finally(() => button.prop("disabled", false));
}

function device_status(d) {
    if (!d.enabled) return ["Disabled", "gray"];
    if (d.last_error) return ["Error", "red"];
    return [d.sync_status, { Syncing: "green", "Not Syncing": "red" }[d.sync_status] || "gray"];
}

function render_devices(frm, data) {
    const wrapper = frm.get_field("devices_html").$wrapper;
    const devices = data.devices.slice(0, DEVICE_LIMIT);
    const can_write = frappe.model.can_write(DEVICE);
    const can_create = frappe.model.can_create(DEVICE);
    const rows = devices
        .map((d) => {
            const [status, color] = device_status(d);
            const error = d.enabled && d.last_error
                ? `<div class="text-muted small nc-bio-error" title="${esc(d.last_error)}">${esc(d.last_error)}</div>`
                : "";
            const last_sync = d.last_sync
                ? `<span title="${esc(frappe.datetime.str_to_user(d.last_sync))}">${frappe.datetime.prettyDate(d.last_sync)}</span>`
                : `<span class="text-muted">${__("Never")}</span>`;
            const address = [d.ip, d.port].filter(Boolean).join(":");
            const menu = can_write
                ? `<div class="dropdown">
                    <button class="btn btn-xs btn-link text-muted" data-toggle="dropdown" aria-label="${esc(__("Actions for {0}", [d.device_name]))}">${frappe.utils.icon("dot-horizontal", "sm")}</button>
                    <div class="dropdown-menu dropdown-menu-right">
                        <a class="dropdown-item" data-action="open">${__("Open Device")}</a>
                        ${address ? `<a class="dropdown-item" data-action="copy">${__("Copy Address")}</a>` : ""}
                        <a class="dropdown-item" data-action="toggle">${d.enabled ? __("Disable") : __("Enable")}</a>
                    </div>
                </div>`
                : "";
            return `<tr data-name="${esc(d.name)}" data-address="${esc(address)}" data-enabled="${d.enabled ? 1 : 0}" class="${d.enabled ? "" : "muted-row"}">
                <td><a class="bold" href="/app/${frappe.router.slug(DEVICE)}/${encodeURIComponent(d.name)}">${esc(d.device_name)}</a>
                    <div class="text-muted small">${__("ID")} ${esc(d.name)}${address ? ` · ${esc(address)}` : ""}</div></td>
                <td>${esc(d.company)}</td>
                <td><span class="nc-bio-status">${dot(color)}${esc(__(status))}</span>${error}</td>
                <td class="text-right">${last_sync}</td>
                <td class="text-right">${menu}</td>
            </tr>`;
        })
        .join("");
    const table = `<table class="table table-hover nc-bio-devices">
        <thead><tr><th>${__("Device")}</th><th>${__("Company")}</th><th>${__("Status")}</th><th class="text-right">${__("Last Sync")}</th><th></th></tr></thead>
        <tbody>${rows}</tbody>
    </table>`;
    const more = data.devices.length > DEVICE_LIMIT
        ? `<a class="btn btn-xs btn-default" href="${list_url(DEVICE, {})}">${__("View All")}</a>`
        : "";
    const add = can_create
        ? `<button class="btn btn-xs btn-default add-device">${frappe.utils.icon("add", "xs")} ${__("Add Device")}</button>`
        : "";
    wrapper.html(`<div class="nc-bio-head"><h4>${__("Devices")}</h4>
            <span class="nc-bio-head-meta">${data.active ? __("{0} active", [data.active]) : ""}</span>${add}${more}</div>
        ${devices.length ? table : `<p class="nc-bio-empty">${__("No devices yet. Add one for each device on the office network.")}</p>`}`);

    wrapper.find(".add-device").on("click", () => frappe.new_doc(DEVICE));
    wrapper.find("tbody tr").on("click", (e) => {
        if ($(e.target).closest("a, .dropdown").length) return;
        frappe.set_route("Form", DEVICE, $(e.currentTarget).attr("data-name"));
    });
    wrapper.find(".dropdown-item").on("click", (e) => {
        e.preventDefault();
        const row = $(e.currentTarget).closest("tr");
        const name = row.attr("data-name");
        const action = $(e.currentTarget).attr("data-action");
        if (action === "open") frappe.set_route("Form", DEVICE, name);
        if (action === "copy") frappe.utils.copy_to_clipboard(row.attr("data-address"));
        if (action === "toggle") {
            frappe.db.set_value(DEVICE, name, "enabled", row.attr("data-enabled") === "1" ? 0 : 1).then(() => load(frm));
        }
    });
}

// label and value rows, the way a settings sheet reads
function render_setup(frm, data) {
    const wrapper = frm.get_field("sync_tool_html").$wrapper;
    const api_user = frm.fields_dict.api_user.$wrapper.detach();
    const retention = frm.fields_dict.log_retention_days.$wrapper.detach();
    const last_seen = frm.doc.sync_tool_last_seen;
    wrapper.html(`<div class="nc-bio-head"><h4>${__("Setup")}</h4></div>
        <ul class="nc-bio-rows nc-bio-sheet">
            <li><span class="nc-bio-sheet-label">${__("API User")}</span><div class="nc-bio-sheet-value" data-row="user"></div></li>
            <li><span class="nc-bio-sheet-label">${__("Sync Tool Config")}</span><div class="nc-bio-sheet-value" data-row="config"><span>local_config.ini</span></div></li>
            <li><span class="nc-bio-sheet-label">${__("Last Report")}</span>
                <div class="nc-bio-sheet-value ${data.stale ? "nc-bio-sheet-value--bad" : ""}">${last_seen ? esc(frappe.datetime.str_to_user(last_seen.replace("T", " ").slice(0, 19))) : esc(__("Never"))}</div></li>
            <li><span class="nc-bio-sheet-label">${__("Keep Logs For")}</span>
                <div class="nc-bio-sheet-value nc-bio-retention" data-row="retention" title="${esc(__("Processed and Duplicate punch logs older than this are deleted every night; their check-ins stay. 0 keeps every log."))}"><span class="text-muted small">${__("days")}</span></div></li>
        </ul>`);
    wrapper.find('[data-row="user"]').append(api_user);
    wrapper.find('[data-row="retention"]').prepend(retention);
    if (frappe.user.has_role("System Manager")) {
        $(`<button class="btn btn-xs btn-default">${__("Create API User")}</button>`).on("click", () => create_api_user(frm)).appendTo(wrapper.find('[data-row="user"]'));
        if (frm.doc.api_user) {
            $(`<button class="btn btn-xs btn-default">${__("Show")}</button>`).on("click", () => show_sync_tool_config(frm)).appendTo(wrapper.find('[data-row="config"]'));
        }
    }
}

function render_punches(frm, data) {
    const wrapper = frm.get_field("punch_logs_html").$wrapper;
    const icons = { Processed: "check", Duplicate: "duplicate", Unmapped: "users", Failed: "close" };
    const when = (t) => (t.slice(0, 10) === frappe.datetime.get_today() ? t.slice(11, 16) : `${frappe.datetime.str_to_user(t, false, true)} ${t.slice(11, 16)}`);
    const named = [...new Set(data.recent.filter((p) => p.employee).map((p) => p.employee))];
    // without Employee read the IDs are shown as they are
    const names = named.length && frappe.model.can_read("Employee")
        ? frappe.db.get_list("Employee", { filters: { name: ["in", named] }, fields: ["name", "employee_name"], limit: named.length })
        : Promise.resolve([]);
    names.then((rows) => {
        const employee_name = Object.fromEntries(rows.map((r) => [r.name, r.employee_name]));
        const items = data.recent
            .map((p) => {
                const who = p.employee
                    ? `<a href="/app/employee/${encodeURIComponent(p.employee)}">${esc(employee_name[p.employee] || p.employee)}</a>`
                    : `<span>${esc(__("User ID {0}", [p.device_user_id]))}</span>`;
                const note = p.status === "Processed" ? (p.log_type ? __(p.log_type) : __("Check-in")) : p.error || "";
                const meta = [__(p.status), note, data.device_name(p.device)].filter(Boolean).map(esc).join(" · ");
                return `<li class="nc-bio-punch nc-bio-punch--${esc(p.status)}">
                    ${frappe.utils.icon(icons[p.status] || "dot-horizontal", "sm")}
                    <div class="nc-bio-punch-body">
                        <div class="nc-bio-punch-top">${who}<span class="nc-bio-punch-time">${esc(when(p.punch_time))}</span></div>
                        <div class="nc-bio-punch-meta">${meta}</div>
                    </div>
                </li>`;
            })
            .join("");
        wrapper.html(`<div class="nc-bio-head"><h4>${__("Latest Punches")}</h4>
                <a class="btn btn-xs btn-default" href="${list_url(LOG, {})}">${__("Punch Logs")}</a></div>
            ${items ? `<ul class="nc-bio-rows">${items}</ul>` : `<p class="nc-bio-empty">${__("No punches yet.")}</p>`}`);
    });
}

function map_employee(frm, unmapped, employee) {
    if (!employee) return;
    frappe.db.get_value("Employee", employee, ["employee_name", "attendance_device_id"]).then(({ message }) => {
        const save = () =>
            frappe.db.set_value("Employee", employee, "attendance_device_id", unmapped.device_user_id).then(() => {
                frappe.show_alert({
                    message: __("Punches from user ID {0} are being turned into check-ins for {1}.", [unmapped.device_user_id, message.employee_name]),
                    indicator: "green",
                });
                setTimeout(() => load(frm), 2000);
            });
        const current = message.attendance_device_id;
        if (current && current !== unmapped.device_user_id) {
            frappe.confirm(
                __("{0} already has Attendance Device ID {1}. Replace it with {2}? Punches from {1} then stop matching them.", [
                    message.employee_name,
                    current,
                    unmapped.device_user_id,
                ]),
                save
            );
        } else {
            save();
        }
    });
}

function create_api_user(frm) {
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
}

function show_sync_tool_config(frm) {
    if (frm.is_dirty()) {
        frappe.msgprint(__("Save the settings first."));
        return;
    }
    frappe.xcall("nepal_compliance.biometric_attendance.get_sync_tool_config").then(show_config);
}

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

function show_config({ config, secret_hidden }) {
    const hidden_note = secret_hidden
        ? `<p>${__("The API Secret can't be shown again. Keep the one in your current file, or click Generate New Keys if you have lost it.")}</p>`
        : "";
    const note = __(
        "Save this as local_config.ini next to biometric_sync.py. Keep it private: it holds the API Secret. The sync tool gets the devices and their IPs from this site."
    );
    const dialog = new frappe.ui.Dialog({
        title: __("Sync Tool Config"),
        size: "large",
        fields: [
            { fieldtype: "HTML", options: `<p>${note}</p>${hidden_note}` },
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
