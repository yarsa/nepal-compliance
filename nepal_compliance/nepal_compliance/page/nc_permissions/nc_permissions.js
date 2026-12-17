frappe.pages["nc-permissions"].on_page_load = (wrapper) => {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Permission Viewer"), single_column: true });
	wrapper.nc_permissions = new NepalCompliancePermissions(page);
};

frappe.pages["nc-permissions"].on_page_show = (wrapper) => wrapper.nc_permissions?.show();

// Frappe gives these roles without a Has Role row, so the user list would be wrong
const NC_AUTOMATIC_ROLES = {
	Guest: __("Everyone, signed in or not"),
	All: __("Every signed-in user"),
	"Desk User": __("Every System User"),
	Administrator: __("Only the Administrator user"),
};

const NC_RIGHTS = [
	["select", __("Select")], ["read", __("Read")], ["write", __("Write")], ["create", __("Create")],
	["delete", __("Delete")], ["submit", __("Submit")], ["cancel", __("Cancel")], ["amend", __("Amend")],
	["report", __("Report")], ["export", __("Export")], ["import", __("Import")], ["print", __("Print")],
	["email", __("Email")], ["share", __("Share")],
];

const NC_FILTERS = {
	guest: { tab: "methods", label: __("Guests can call"), test: (m) => m.guest },
	unchecked: { tab: "methods", label: __("No check found"), test: (m) => !m.checks.length },
	everyone: { tab: "shares", label: __("Shared with everyone"), test: (s) => s.everyone },
};

class NepalCompliancePermissions {
	constructor(page) {
		this.page = page;
		this.body = $('<div class="nc-perm"></div>').appendTo(page.main);
		this.requests = {};
		this.search = page.add_field({
			fieldname: "search",
			label: __("Search"),
			fieldtype: "Data",
			change: () => this.render(),
		});
		this.search.$input.on("input", frappe.utils.debounce(() => this.render(), 200));
		this.user = page.add_field({
			fieldname: "user",
			label: __("Check a user"),
			fieldtype: "Link",
			options: "User",
			only_select: true,
			change: () => this.load_user(),
		});
		this.compare = page.add_field({
			fieldname: "compare",
			label: __("Compare with"),
			fieldtype: "Link",
			options: "User",
			only_select: true,
			change: () => this.load_compare(),
		});
		page.set_secondary_action(__("Refresh"), () => this.load(), "refresh");
		for (const [label, route] of [
			[__("Role Permissions Manager"), ["permission-manager"]],
			[__("User Permissions"), ["List", "User Permission"]],
			[__("Permitted Documents For User"), ["query-report", "Permitted Documents For User"]],
			[__("Document Share Report"), ["query-report", "Document Share Report"]],
			[__("Permission Inspector"), ["Form", "Permission Inspector", "Permission Inspector"]],
		]) {
			page.add_menu_item(label, () => frappe.set_route(...route));
		}
	}

	show() {
		this.tab = frappe.get_route()[1] || this.tab || "roles";
		if (this.data) this.render();
		else this.load();
	}

	// a newer request for the same key makes older responses stale
	request(key) {
		const id = (this.requests[key] || 0) + 1;
		this.requests[key] = id;
		return () => this.requests[key] === id;
	}

	load() {
		this.body.html(this.empty(__("Loading permissions…")));
		const current = { map: this.request("map"), user: this.request("user"), compare: this.request("compare") };
		const access = (field) => {
			const user = field.get_value();
			return user ? frappe.xcall("nepal_compliance.permission_viewer.get_user_access", { user }) : null;
		};
		Promise.all([
			frappe.xcall("nepal_compliance.permission_viewer.get_permission_map"),
			access(this.user),
			access(this.compare),
		])
			.then(([data, user_access, compare_access]) => {
				if (!current.map()) return;
				this.data = data;
				if (current.user()) this.user_access = user_access;
				if (current.compare()) this.compare_access = compare_access;
				this.render();
			})
			.catch(() => current.map() && this.body.html(this.empty(__("Could not load permissions."))));
	}

	load_user() {
		const current = this.request("user");
		const user = this.user.get_value();
		if (!user) {
			this.user_access = null;
			return this.go(this.tab === "user" ? "roles" : this.tab);
		}
		frappe.xcall("nepal_compliance.permission_viewer.get_user_access", { user }).then((access) => {
			if (!current()) return;
			this.user_access = access;
			this.go("user");
		});
	}

	load_compare() {
		const current = this.request("compare");
		const user = this.compare.get_value();
		if (!user) {
			this.compare_access = null;
			return this.go(this.tab === "compare" ? (this.user_access ? "user" : "roles") : this.tab);
		}
		frappe.xcall("nepal_compliance.permission_viewer.get_user_access", { user }).then((access) => {
			if (!current()) return;
			this.compare_access = access;
			this.go(this.user_access ? "compare" : this.tab);
		});
	}

	go(tab, filter = null) {
		this.filter = filter;
		this.tab = tab;
		// the route keeps the tab, so a link or the back button opens the same one
		if (frappe.get_route()[1] !== tab) frappe.set_route("nc-permissions", tab);
		else this.render();
	}

	tabs() {
		const d = this.data;
		return [
			...(this.user_access ? [["user", this.user_access.user.full_name || this.user_access.user.name]] : []),
			...(this.user_access && this.compare_access ? [["compare", __("Compare")]] : []),
			["roles", __("Roles"), d.roles.length],
			["doctypes", __("Doctypes"), d.doctypes.length],
			["extended", __("Other Doctypes"), d.extended.length],
			["reports", __("Reports and Pages")],
			["methods", __("API Methods"), d.methods.length],
			["user_permissions", __("User Permissions"), d.user_permissions.length],
			["shares", __("Shared Documents"), d.shares.length],
		];
	}

	render() {
		if (!this.data) return;
		const tabs = this.tabs();
		if (!tabs.some(([key]) => key === this.tab)) this.tab = "roles";
		if (this.filter && NC_FILTERS[this.filter].tab !== this.tab) this.filter = null;
		this.query = (this.search.get_value() || "").trim().toLowerCase();
		this.body.empty().append(this.site_settings(), this.cards());
		const $list = $('<div class="form-tabs-list"><ul class="nav form-tabs" role="tablist"></ul></div>').appendTo(this.body);
		for (const [key, label, count] of tabs) {
			$(`<li class="nav-item"><button type="button" class="nav-link" role="tab"></button></li>`)
				.find("button")
				.toggleClass("active", key === this.tab)
				.attr("aria-selected", key === this.tab)
				.html(esc(label) + (count === undefined ? "" : ` <span class="nc-perm-count">${count}</span>`))
				.on("click", () => this.go(key))
				.end()
				.appendTo($list.find("ul"));
		}
		const $panel = $('<div class="nc-perm-panel" role="tabpanel"></div>').appendTo(this.body);
		if (this.filter) {
			$(`<div class="nc-perm-filter">${pill(NC_FILTERS[this.filter].label, "blue")}
				<button type="button" class="btn btn-xs btn-default">${__("Clear")}</button></div>`)
				.find("button")
				.on("click", () => this.go(this.tab))
				.end()
				.appendTo($panel);
		}
		$panel.append(this[`render_${this.tab}`]() || this.empty(__("Nothing matches.")));
	}

	site_settings() {
		const s = this.data.site;
		return `<div class="nc-perm-site">
			<span class="text-muted">${__("Site settings")}:</span>
			${pill(s.strict_user_permissions ? __("Strict user permissions: On") : __("Strict user permissions: Off"), s.strict_user_permissions ? "orange" : "gray")}
			${pill(s.sharing_disabled ? __("Document sharing: Off") : __("Document sharing: On"), s.sharing_disabled ? "orange" : "gray")}
			<a href="/app/system-settings">${__("System Settings")}</a>
		</div>`;
	}

	hooks(dt) {
		if (!dt.hooks.length) return "";
		const kinds = { record: __("can block a record"), list: __("can hide records from lists") };
		return this.note(
			`<b>${__("Extra checks in code")}:</b> ` +
				dt.hooks.map((h) => `<code>${esc(h.method)}</code> ${kinds[h.kind]}`).join("; ") +
				". " + __("They only remove access.")
		);
	}

	cards() {
		const d = this.data;
		const cards = [
			[__("Roles with access"), d.roles.length, "", () => this.go("roles")],
			[__("Methods guests can call"), d.methods.filter(NC_FILTERS.guest.test).length, "red", () => this.go("methods", "guest")],
			[__("Methods with no check found"), d.methods.filter(NC_FILTERS.unchecked.test).length, "orange", () => this.go("methods", "unchecked")],
			[__("Shared with everyone"), d.shares.filter(NC_FILTERS.everyone.test).length, "red", () => this.go("shares", "everyone")],
			[__("Users with user permissions"), new Set(d.user_permissions.map((p) => p.user)).size, "", () => this.go("user_permissions")],
		];
		const $row = $('<div class="nc-perm-cards"></div>');
		for (const [title, value, color, open] of cards) {
			$(`<div class="widget number-widget-box" role="button" tabindex="0">
				<div class="widget-head"><div class="widget-label"><div class="widget-title">${esc(title)}</div></div></div>
				<div class="widget-body"><div class="widget-content"><div class="number ${value && color ? `nc-perm-${color}` : ""}">${value}</div></div></div>
			</div>`)
				.on("click", open)
				.on("keydown", (e) => ["Enter", " "].includes(e.key) && (e.preventDefault(), open()))
				.appendTo($row);
		}
		return $row;
	}

	matches(...values) {
		return !this.query || values.flat().some((v) => String(v ?? "").toLowerCase().includes(this.query));
	}

	empty(text) {
		return `<div class="nc-perm-empty text-muted">${text}</div>`;
	}

	note(text) {
		return `<p class="nc-perm-note">${text}</p>`;
	}

	table(head, rows, matrix = false) {
		if (!rows.length) return "";
		return `<div class="table-responsive"><table class="table table-bordered nc-perm-table${matrix ? " nc-perm-table--matrix" : ""}">
			<thead><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr></thead>
			<tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c ?? ""}</td>`).join("")}</tr>`).join("")}</tbody>
		</table></div>`;
	}

	rights_head(first) {
		return [...first, ...NC_RIGHTS.map(([, label]) => label)];
	}

	rights_table(perms) {
		const rows = perms.map((p) => [
			role_link(p.role) + (p.if_owner ? ` ${pill(__("Own records only"), "orange")}` : ""),
			p.permlevel,
			...NC_RIGHTS.map(([key]) => (p.rights.includes(key) ? TICK : "")),
		]);
		return this.table(this.rights_head([__("Role"), __("Level")]), rows, true);
	}

	levels(fields) {
		if (!fields.length) return "";
		return this.note(
			__("Fields at a higher level: {0}", [fields.map((f) => `${esc(f.label || f.fieldname)} (${f.permlevel})`).join(", ")])
		);
	}

	block(title, meta, content, actions = "") {
		return `<section class="nc-perm-block">
			<div class="nc-perm-block-head"><h4>${title}</h4>${meta}<span class="nc-perm-actions">${actions}</span></div>
			${content}
		</section>`;
	}

	list(items, render = esc) {
		return items.length ? items.map(render).join(", ") : `<span class="text-muted">${__("None")}</span>`;
	}

	render_roles() {
		const d = this.data;
		return d.roles
			.map((r) => ({
				...r,
				doctypes: d.doctypes.filter((dt) => dt.perms.some((p) => p.role === r.role && p.permlevel === 0)).map((dt) => dt.name),
				items: ["reports", "pages", "workspaces", "charts"].flatMap((k) => d[k].filter((i) => i.roles.includes(r.role)).map((i) => i.name)),
			}))
			.filter((r) => this.matches(r.role, r.users.map((u) => [u.name, u.full_name]), r.doctypes, r.items))
			.map((r) =>
				this.block(
					role_link(r.role),
					NC_AUTOMATIC_ROLES[r.role] ? pill(__("Automatic"), "gray") : pill(r.users.length === 1 ? __("1 user") : __("{0} users", [r.users.length]), "blue"),
					this.note(`<b>${__("Users")}:</b> ${NC_AUTOMATIC_ROLES[r.role] || this.list(r.users, user_label)}`) +
						this.note(`<b>${__("Nepal Compliance doctypes")}:</b> ${this.list(r.doctypes, doctype_link)}`) +
						this.note(`<b>${__("Reports, pages and charts")}:</b> ${this.list(r.items)}`)
				)
			)
			.join("");
	}

	render_doctypes() {
		return this.data.doctypes
			.filter((dt) => this.matches(dt.name, dt.perms.map((p) => p.role)))
			.map((dt) => {
				const child = dt.kind === "Child table";
				return this.block(
					doctype_link(dt.name),
					(dt.kind ? pill(__(dt.kind), child ? "gray" : "blue") : "") + (dt.customized ? pill(__("Customized"), "orange") : "") +
						(dt.hooks.length ? pill(__("Extra checks in code"), "orange") : ""),
					(child
						? this.note(__("Follows its parent document's access."))
						: this.rights_table(dt.perms) || this.note(__("No role has access."))) +
						this.levels(dt.levels) +
						this.hooks(dt) +
						(dt.restricted_by.length && !child ? this.note(__("Narrowed by user permissions on: {0}", [dt.restricted_by.map(esc).join(", ")])) : ""),
					child ? "" : permission_manager_link(dt.name)
				);
			})
			.join("");
	}

	render_extended() {
		return (
			this.note(__("Doctypes from other apps that Nepal Compliance adds fields to. The fields follow each doctype's access.")) +
			this.data.extended
				.filter((dt) => this.matches(dt.name, dt.perms.map((p) => p.role)))
				.map((dt) =>
					this.block(
						doctype_link(dt.name),
						pill(dt.fields === 1 ? __("1 field added") : __("{0} fields added", [dt.fields]), "gray") +
							(dt.hooks.length ? pill(__("Extra checks in code"), "orange") : ""),
						this.rights_table(dt.perms) + this.levels(dt.levels) + this.hooks(dt),
						permission_manager_link(dt.name)
					)
				)
				.join("")
		);
	}

	render_reports() {
		const d = this.data;
		const roles = (i) => (i.roles.length ? i.roles.map(role_link).join(", ") : pill(__("Everyone"), "gray"));
		const reports = d.reports.filter((r) => this.matches(r.name, r.roles, r.ref_doctype));
		const others = [
			[__("Page"), d.pages, (i) => `<a href="/app/${encodeURIComponent(i.name)}">${esc(i.name)}</a>`],
			[__("Workspace"), d.workspaces, (i) => `<a href="/app/${frappe.router.slug(i.name)}">${esc(i.name)}</a>`],
			[__("Dashboard Chart"), d.charts, (i) => `<a href="/app/dashboard-chart/${encodeURIComponent(i.name)}">${esc(i.name)}</a>`],
		].flatMap(([type, items, link]) => items.filter((i) => this.matches(i.name, i.roles)).map((i) => [type, link(i), roles(i)]));
		return (
			this.block(
				__("Reports"),
				"",
				this.note(__("Needs one of the roles and Report access on the doctype.")) +
					this.table(
						[__("Report"), __("Type"), __("Doctype"), __("Roles"), __("Status")],
						reports.map((r) => [
							`<a href="/app/query-report/${encodeURIComponent(r.name)}">${esc(r.name)}</a>`,
							esc(r.report_type),
							r.ref_doctype ? doctype_link(r.ref_doctype) : "",
							roles(r),
							r.disabled ? pill(__("Disabled"), "gray") : pill(__("Enabled"), "green"),
						])
					)
			) +
			this.block(__("Pages, Workspaces and Charts"), "", this.table([__("Type"), __("Name"), __("Roles")], others)) +
			this.block(
				__("App Tile"),
				"",
				this.note(
					__("Shown to System Users who can read Nepal Compliance Settings: {0}", [
						this.list(d.app_tile, role_link),
					])
				)
			)
		);
	}

	render_methods() {
		const test = this.filter ? NC_FILTERS[this.filter].test : () => true;
		const methods = this.data.methods.filter((m) => test(m) && this.matches(m.path, m.checks));
		return (
			this.note(
				__("Methods callable from the browser or API. Without a check found, they rely on the checks of what they read or change.")
			) +
			this.table(
				[__("Method"), __("Who"), __("HTTP"), __("Checks found")],
				methods.map((m) => [
					`<code>${esc(m.path.replace(/^nepal_compliance\./, ""))}</code>`,
					m.guest ? pill(__("Guests too"), "red") : pill(__("Signed in"), "gray"),
					m.http.length >= 4 ? __("Any") : m.http.join(", "),
					m.checks.map(esc).join("<br>") || pill(__("None found"), "orange"),
				])
			)
		);
	}

	render_user_permissions() {
		const rows = this.data.user_permissions.filter((p) => this.matches(p.user, p.allow, p.for_value, p.applicable_for));
		return (
			this.note(__("Each user sees only records linked to these values.")) +
			this.user_permission_table(rows, true)
		);
	}

	user_permission_table(rows, with_user) {
		return this.table(
			[...(with_user ? [__("User")] : []), __("Allow"), __("Value"), __("Only for"), __("Default")],
			rows.map((p) => [
				...(with_user ? [`<a href="/app/user/${encodeURIComponent(p.user)}">${esc(p.user)}</a>`] : []),
				doctype_link(p.allow),
				`<a href="/app/${frappe.router.slug(p.allow)}/${encodeURIComponent(p.for_value)}">${esc(p.for_value)}</a>`,
				p.apply_to_all_doctypes ? pill(__("All doctypes"), "gray") : esc(p.applicable_for),
				p.is_default ? TICK : "",
			])
		);
	}

	shares_table(shares) {
		const right = ["read", "write", "submit", "share"].map((key) => [key, __(frappe.unscrub(key))]);
		return this.table(
			[__("Document"), __("Shared with"), __("Can"), __("Shared by"), __("On")],
			shares.map((s) => [
				(s.share_name === s.share_doctype ? "" : `${esc(__(s.share_doctype))} `) +
					`<a href="/app/${frappe.router.slug(s.share_doctype)}${s.share_name === s.share_doctype ? "" : `/${encodeURIComponent(s.share_name)}`}">${esc(s.share_name)}</a>`,
				s.everyone ? pill(__("Everyone"), "red") : `<a href="/app/user/${encodeURIComponent(s.user)}">${esc(s.user)}</a>`,
				right.filter(([key]) => s[key]).map(([, label]) => label).join(", "),
				esc(s.owner),
				frappe.datetime.str_to_user(s.creation),
			])
		);
	}

	render_shares() {
		const test = this.filter ? NC_FILTERS[this.filter].test : () => true;
		const shares = this.data.shares.filter((s) => test(s) && this.matches(s.share_doctype, s.share_name, s.user, s.everyone ? __("Everyone") : "", s.owner));
		return (
			this.note(__("A share opens that record even when roles don't allow it.")) +
			this.shares_table(shares)
		);
	}

	bind_user() {
		this.body.off("click.diff").on("click.diff", ".nc-perm-diff", () => {
			this.only_diff = !this.only_diff;
			this.render();
		});
		this.body.off("click.why").on("click.why", ".nc-perm-why, .nc-perm-test", (e) => {
			const { doctype, right } = e.currentTarget.dataset;
			this.explain(doctype, right);
		});
	}

	explain(doctype, right = "read") {
		const user = this.user_access.user.name;
		const all = [...this.data.doctypes.filter((d) => d.kind !== "Child table"), ...this.data.extended].map((d) => d.name);
		const dialog = new frappe.ui.Dialog({
			title: __("Why? Access for {0}", [user]),
			size: "large",
			fields: [
				{ fieldname: "ref_doctype", label: __("Doctype"), fieldtype: "Select", options: all.sort(), default: doctype || all[0], reqd: 1 },
				{ fieldname: "right", label: __("Right"), fieldtype: "Select", options: NC_RIGHTS.map(([key]) => key), default: right, reqd: 1 },
				{ fieldtype: "Column Break" },
				{ fieldname: "docname", label: __("Record (optional)"), fieldtype: "Dynamic Link", options: "ref_doctype", description: __("Needed to test user permissions, own records, shares and code checks.") },
				{ fieldtype: "Section Break" },
				{ fieldname: "result", fieldtype: "HTML" },
			],
		});
		const run = () => {
			const v = dialog.get_values(true);
			if (!v?.ref_doctype || !v.right) return;
			const current = this.request("explain");
			const $out = dialog.get_field("result").$wrapper.html(this.empty(__("Checking…")));
			frappe
				.xcall("nepal_compliance.permission_viewer.explain_access", { ref_doctype: v.ref_doctype, user, ptype: v.right, docname: v.docname || null })
				.then((r) => current() && $out.html(explain_html(r)))
				.catch(() => current() && $out.html(this.empty(__("Could not run the check."))));
		};
		dialog.fields_dict.ref_doctype.df.onchange = () => {
			dialog.set_value("docname", "");
			run();
		};
		dialog.fields_dict.right.df.onchange = run;
		dialog.fields_dict.docname.df.onchange = run;
		dialog.show();
		run();
	}

	render_compare() {
		this.bind_user();
		const [a, b] = [this.user_access, this.compare_access];
		const name = (x) => x.user.full_name || x.user.name;
		const who = (x) => pill(name(x), x === a ? "blue" : "purple");
		const diff = (x, y) => x.filter((v) => !y.includes(v));
		const both = (x, y) => x.filter((v) => y.includes(v));
		const row = (label, x, y) => {
			const differs = JSON.stringify(x) !== JSON.stringify(y);
			return differs || !this.only_diff ? [`${label}${differs ? ` ${pill(__("Differs"), "orange")}` : ""}`, x, y] : null;
		};
		const toggle = `<button type="button" class="btn btn-xs btn-default nc-perm-diff">${this.only_diff ? __("Show everything") : __("Only differences")}</button>`;
		const lists = (label, x, y, render = esc) => [
			label,
			this.list(diff(x, y), render),
			this.list(diff(y, x), render),
			this.list(both(x, y), render),
		];
		const head = ["", who(a), who(b), __("Both")];

		const summary = [
			row(__("Status"), a.user.enabled ? __("Enabled") : __("Disabled"), b.user.enabled ? __("Enabled") : __("Disabled")),
			row(__("User type"), __(a.user.user_type), __(b.user.user_type)),
			row(__("App tile"), a.app_tile ? __("Yes") : __("No"), b.app_tile ? __("Yes") : __("No")),
			row(__("Nepal Compliance module"), a.blocked_modules.length ? __("Blocked") : __("Open"), b.blocked_modules.length ? __("Blocked") : __("Open")),
		].filter(Boolean);

		const by_name = Object.fromEntries(b.doctypes.map((d) => [d.name, d]));
		const cell = (dt, key) => (dt.rights.includes(key) ? "yes" : dt.owner_only.includes(key) ? "own" : "");
		const show = { yes: TICK, own: pill(__("Own"), "orange"), "": `<span class="nc-perm-no">·</span>` };
		const doctype_rows = a.doctypes
			.filter((x) => this.matches(x.name))
			.map((x) => {
				const y = by_name[x.name];
				const limits_differ = JSON.stringify(x.limited_to) !== JSON.stringify(y.limited_to);
				const cells = NC_RIGHTS.map(([key]) => {
					const [cx, cy] = [cell(x, key), cell(y, key)];
					// only the user who has the right gets a mark, in their colour
					const mark = (v, color) => (v ? `<span class="indicator-pill no-indicator-dot ${color}">${v === "yes" ? TICK : __("Own")}</span>` : "");
					return cx === cy ? show[cx] : `<span class="nc-perm-split">${mark(cx, "blue")}${mark(cy, "purple")}</span>`;
				});
				const differs = limits_differ || cells.some((c) => c.includes("nc-perm-split"));
				if (this.only_diff && !differs) return null;
				const limits_html = limits_differ
					? `<div class="nc-perm-limit">${esc(name(a))}:</div>${limits(x.limited_to) || `<div class="nc-perm-limit">${__("No limits")}</div>`}` +
					  `<div class="nc-perm-limit">${esc(name(b))}:</div>${limits(y.limited_to) || `<div class="nc-perm-limit">${__("No limits")}</div>`}`
					: limits(x.limited_to);
				return [doctype_link(x.name) + limits_html, ...cells];
			})
			.filter(Boolean);

		const up = (p) => `${esc(__(p.allow))}: ${esc(p.for_value)}${p.apply_to_all_doctypes ? "" : ` (${esc(__(p.applicable_for))})`}`;
		const share = (s) =>
			`${esc(__(s.share_doctype))} ${esc(s.share_name)}${s.everyone ? ` (${__("everyone")})` : ""}: ` +
			["read", "write", "submit", "share"].filter((key) => s[key]).map((key) => __(frappe.unscrub(key))).join(", ");

		return (
			this.block(
				`${who(a)} <span class="text-muted">${__("vs.")}</span> ${who(b)}`,
				"",
				this.table(["", who(a), who(b)], summary) || this.note(__("No differences.")),
				toggle
			) +
			this.block(__("Roles"), "", this.table(head, [lists(__("Roles"), a.roles, b.roles, role_link)])) +
			this.block(
				__("Nepal Compliance Doctypes"),
				this.note(__("Where they differ, only the user with the right is marked: {0} or {1}.", [who(a), who(b)])),
				this.table(this.rights_head([__("Doctype")]), doctype_rows, true) || this.note(__("Same rights on every doctype."))
			) +
			this.block(
				__("Reports, Pages and Workspaces"),
				"",
				this.table(head, [
					lists(__("Reports"), a.reports, b.reports),
					lists(__("Pages"), a.pages, b.pages),
					lists(__("Workspaces"), a.workspaces, b.workspaces),
				])
			) +
			this.block(
				__("User Permissions and Shares"),
				"",
				this.table(head, [
					lists(__("User permissions"), a.user_permissions.map(up), b.user_permissions.map(up), (v) => v),
					lists(__("Shared records"), a.shares.map(share), b.shares.map(share), (v) => v),
				])
			)
		);
	}

	render_user() {
		this.bind_user();
		const a = this.user_access;
		const u = a.user;
		const status =
			(u.enabled ? pill(__("Enabled"), "green") : pill(__("Disabled"), "gray")) +
			pill(__(u.user_type), "blue") +
			(a.blocked_modules.length ? pill(__("Nepal Compliance module blocked"), "red") : "") +
			(a.app_tile ? pill(__("Sees the app tile"), "green") : pill(__("No app tile"), "gray"));
		return (
			this.block(user_label(u), status, this.note(`<b>${__("Roles")}:</b> ${this.list(a.roles, role_link)}`)) +
			this.block(
				__("Nepal Compliance Doctypes"),
				this.note(__("Click a cell to see why.")),
				this.table(
					this.rights_head([__("Doctype")]),
					a.doctypes
						.filter((dt) => this.matches(dt.name))
						.map((dt) => [
							doctype_link(dt.name) + limits(dt.limited_to),
							...NC_RIGHTS.map(
								([key]) =>
									`<button type="button" class="nc-perm-why" data-doctype="${esc(dt.name)}" data-right="${key}" title="${__("Why?")}">${
										dt.rights.includes(key) ? TICK : dt.owner_only.includes(key) ? pill(__("Own"), "orange") : "<span class=\"nc-perm-no\">·</span>"
									}</button>`
							),
						]),
					true
				),
				`<button type="button" class="btn btn-xs btn-default nc-perm-test">${__("Test a record")}</button>`
			) +
			(a.doctypes.some((dt) => dt.limited_to.length)
				? this.note(
						__("\"Only\" lines are user permissions: other records are hidden.") +
							" " +
							(this.data.site.strict_user_permissions
								? __("Records with the field empty are hidden too (strict).")
								: __("Records with the field empty still show."))
				  )
				: "") +
			this.block(
				__("Reports, Pages and Workspaces"),
				"",
				this.note(`<b>${__("Reports")}:</b> ${this.list(a.reports)}`) +
					this.note(`<b>${__("Pages")}:</b> ${this.list(a.pages)}`) +
					this.note(`<b>${__("Workspaces")}:</b> ${this.list(a.workspaces)}`)
			) +
			this.block(__("Shared with This User"), "", this.shares_table(a.shares) || this.note(__("None."))) +
			this.block(
				__("User Permissions"),
				"",
				this.user_permission_table(a.user_permissions, false) ||
					this.note(__("None."))
			)
		);
	}
}

const esc = (value) => frappe.utils.escape_html(String(value ?? ""));
const pill = (text, color) => `<span class="indicator-pill no-indicator-dot ${color}">${esc(text)}</span>`;
const TICK = `<span class="nc-perm-tick">${frappe.utils.icon("tick", "sm")}</span>`;
const role_link = (role) => `<a href="/app/role/${encodeURIComponent(role)}">${esc(role)}</a>`;
const doctype_link = (doctype) => `<a href="/app/${frappe.router.slug(doctype)}">${esc(doctype)}</a>`;
const permission_manager_link = (doctype) =>
	`<a class="btn btn-xs btn-default" href="/app/permission-manager/${encodeURIComponent(doctype)}">${__("Edit permissions")}</a>`;
const user_label = (u) =>
	`<a href="/app/user/${encodeURIComponent(u.name)}">${esc(u.full_name || u.name)}</a>` +
	(u.full_name && u.full_name !== u.name ? ` <span class="text-muted">${esc(u.name)}</span>` : "") +
	(u.enabled === 0 ? ` ${pill(__("Disabled"), "gray")}` : "");

const explain_html = (r) => {
	const step = (text) => {
		const start = text.indexOf("{");
		if (start < 0) return esc(text);
		try {
			const perms = JSON.parse(text.slice(start));
			const granted = NC_RIGHTS.map(([key]) => key).filter((key) => perms[key]);
			const own = Object.keys(perms.if_owner || {}).filter((key) => perms.if_owner[key]);
			return (
				esc(text.slice(0, start).replace(/:\s*$/, "")) +
				": " +
				(granted.length ? granted.map((key) => pill(__(frappe.unscrub(key)), "green")).join(" ") : pill(__("None"), "gray")) +
				(own.length ? ` ${__("Own records only")}: ${own.map((key) => pill(__(frappe.unscrub(key)), "orange")).join(" ")}` : "")
			);
		} catch {
			return esc(text);
		}
	};
	return `<div class="nc-perm-explain">
		<p>${r.allowed ? pill(__("Allowed"), "green") : pill(__("Not allowed"), "red")}</p>
		<ol>${r.steps.map((s) => `<li>${step(s)}</li>`).join("")}</ol>
		<a href="/app/permission-inspector/Permission%20Inspector">${__("Open in Permission Inspector")}</a>
	</div>`;
};

const limits = (rows) =>
	rows
		.map((r) => {
			const shown = r.values.slice(0, 3).map(esc).join(", ");
			const more = r.values.length > 3 ? ` ${__("and {0} more", [r.values.length - 3])}` : "";
			return `<div class="nc-perm-limit" title="${esc(__("Checked on: {0}", [r.fields.join(", ")]))}">${__("Only {0}", [esc(__(r.allow))])}: ${shown}${more}</div>`;
		})
		.join("");
