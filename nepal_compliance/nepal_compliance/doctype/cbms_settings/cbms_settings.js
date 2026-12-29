// Copyright (c) 2025, Yarsa Labs Pvt. Ltd. and contributors
// For license information, please see LICENSE at the root of this repository

const PORTAL = "https://taxpayerportal.ird.gov.np/taxpayer/app.html";
const INVOICE = "Sales Invoice";
const esc = (value) => frappe.utils.escape_html(value == null ? "" : String(value));
const dot = (color) => `<span class="nc-cbms-dot nc-cbms-dot--${color}" aria-hidden="true"></span>`;

frappe.ui.form.on("CBMS Settings", {
	refresh(frm) {
		if (!frm.is_dirty()) frm.nc_has_sign_in = Boolean(frm.doc.companies?.length);
		// a new password is plain text until it is saved
		frappe.meta.get_docfield("CBMS Company", "password", frm.doc.name).formatter = (value) => (value ? "••••••" : "");
		set_endpoints_editable(frm, Boolean(frm.nc_endpoints_unlocked));
		widen_main_column(frm);
		render(frm);
	},

	configure_cbms(frm) {
		render(frm, frm.nc_overview);
	},

	after_save(frm) {
		frm.nc_endpoints_unlocked = false;
	},
});

async function fill_pan(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	const { company } = row;
	if (!company) return;
	const { message } = await frappe.db.get_value("Company", company, "tax_id");
	// another company may have been picked meanwhile
	if (row.company !== company) return;
	frappe.model.set_value(cdt, cdn, "panvat_no", (message?.tax_id || "").replace(/\D/g, ""));
}

frappe.ui.form.on("CBMS Company", { company: fill_pan, companies_add: fill_pan });

// before the first sign-in is saved the page is a two-step setup
const is_fresh = (frm) => !frm.nc_has_sign_in && !frm.doc.configure_cbms;

const MOVED_FIELDS = ["companies", "sales_api_url", "credit_note_api_url"];

const sign_ins = (frm) => frm.doc.companies || [];
const is_complete = (row) => row.company && row.user_name && row.password && row.panvat_no;

// .html() strips the event handlers of every control inside, so move them out first
function rescue_fields(frm, wrapper) {
	for (const fieldname of MOVED_FIELDS) {
		const field = frm.fields_dict[fieldname].$wrapper;
		if ($.contains(wrapper[0], field[0])) frm.fields_dict.details_section.wrapper.append(field.detach());
	}
}

function render(frm, overview) {
	const fresh = is_fresh(frm);
	frm.toggle_display("details_section", !fresh);
	render_hero(frm, overview);
	if (fresh) {
		render_setup(frm);
		return;
	}
	render_credentials(frm, overview);
	render_endpoints(frm);
	if (overview) return;

	const generation = (frm.nc_overview_generation = (frm.nc_overview_generation || 0) + 1);
	frappe.xcall("nepal_compliance.nepal_compliance.doctype.cbms_settings.cbms_settings.get_overview").then((data) => {
		if (generation !== frm.nc_overview_generation) return;
		frm.nc_overview = data;
		render_hero(frm, data);
		render_credentials(frm, data);
		render_unsynced(frm, data);
		render_replies(frm, data);
	});
}

function widen_main_column(frm) {
	const right = frm.fields_dict.replies_html.$wrapper.closest(".form-column");
	right.removeClass("col-sm-6").addClass("col-sm-4");
	right.siblings(".form-column").removeClass("col-sm-6").addClass("col-sm-8");
}

function hero_state(frm, data) {
	if (is_fresh(frm)) {
		return { tone: "gray", icon: "link-url", title: __("Not connected yet"), line: __("Add each company's IRD CBMS sign-in once, and its submitted invoices are sent to IRD.") };
	}
	if (!frm.doc.configure_cbms) {
		return { tone: "gray", icon: "lock", title: __("Turned off"), line: __("Submitted invoices are not sent to IRD. Your sign-in details are kept.") };
	}
	if (!data) return { tone: "gray", icon: "refresh", title: __("CBMS"), line: __("Loading...") };
	if (data.site_copy) {
		return { tone: "red", icon: "solid-warning", title: __("This looks like a copy of your live site"), line: __("Nothing is sent to IRD from here, because IRD can't remove a bill. If you moved or renamed the live site, click Send From This Site.") };
	}
	if (sign_ins(frm).some((row) => !row.company)) {
		return { tone: "red", icon: "solid-warning", title: __("Choose a company"), line: __("No invoice is sent until you choose the company of the IRD sign-in below and save. Then retry the failed ones.") };
	}
	if (!sign_ins(frm).length || !sign_ins(frm).every(is_complete)) {
		return { tone: "red", icon: "solid-warning", title: __("Sign-in details missing"), line: __("CBMS is on, but a company, username, password or PAN is empty. Fill them in below and save.") };
	}
	if (data.rejected.length) {
		return { tone: "red", icon: "solid-warning", title: __("IRD is rejecting invoices"), line: __("The latest answer for {0} was “{1}”. Check the sign-in below.", [data.rejected[0].company, data.rejected[0].cbms_response]) };
	}
	if (data.failed) {
		return { tone: "red", icon: "solid-warning", title: __("{0} invoices failed", [data.failed]), line: __("Read the reason on each. Fix it and retry, unless it says the invoice is sent again automatically.") };
	}
	const last = data.last_success[0];
	if (!last) {
		return { tone: "green", icon: "solid-success", title: __("Connected"), line: __("The next submitted invoice is the first one sent to IRD.") };
	}
	return { tone: "green", icon: "solid-success", title: __("Sending to IRD"), line: __("Nothing is waiting or failed. The last invoice reached IRD {0}.", [frappe.datetime.prettyDate(last.modified)]) };
}

function render_hero(frm, data) {
	const wrapper = frm.get_field("overview_html").$wrapper;
	const fresh = is_fresh(frm);
	const toggle = frm.fields_dict.configure_cbms.$wrapper.detach();
	const hero = hero_state(frm, data);
	rescue_fields(frm, wrapper);
	wrapper.html(`${STYLE}
		<div class="nc-cbms-hero">
			<span class="nc-cbms-hero-icon nc-cbms-hero-icon--${hero.tone}">${frappe.utils.icon(hero.icon, "md")}</span>
			<div class="nc-cbms-hero-text">
				<h3 class="nc-cbms-hero-title">${esc(hero.title)}</h3>
				<p class="nc-cbms-hero-line">${esc(hero.line)}</p>
			</div>
			<div class="nc-cbms-hero-actions">
				<div class="nc-cbms-switch"></div>
				${frm.doc.configure_cbms && data?.site_copy && data.can_write ? `<button class="btn btn-default btn-sm nc-cbms-this-site">${__("Send From This Site")}</button>` : ""}
				<a class="btn btn-default btn-sm" href="${PORTAL}" target="_blank" rel="noopener">${__("Taxpayer Portal")} ${frappe.utils.icon("arrow-up-right", "xs")}</a>
			</div>
		</div>
		${data && frm.doc.configure_cbms && !fresh ? stats_html(data) : ""}
		<div class="nc-cbms-setup"></div>`);
	wrapper.find(".nc-cbms-this-site").on("click", () =>
		frappe.confirm(__("Is this your live site? Its invoices are sent to IRD from now on, and IRD can't remove them. On a test copy, choose No."), () =>
			frappe
				.call({ method: "nepal_compliance.nepal_compliance.doctype.cbms_settings.cbms_settings.send_from_this_site", freeze: true })
				.then(() => frm.reload_doc())
		)
	);
	if (fresh) {
		wrapper.find(".nc-cbms-switch").remove();
		frm.fields_dict.overview_section.wrapper.append(toggle.addClass("hide-control"));
	} else {
		wrapper.find(".nc-cbms-switch").append(toggle.removeClass("hide-control"));
	}
}

function list_url(filters) {
	const params = Object.entries(filters).map(([key, value]) => [key, Array.isArray(value) ? JSON.stringify(value) : value]);
	return `/app/${frappe.router.slug(INVOICE)}?${new URLSearchParams(params)}`;
}

function invoices_url(data, filters) {
	return list_url(data.companies.length ? { company: ["in", data.companies], ...filters } : filters);
}

function stats_html(data) {
	const last = data.last_success[0];
	const stats = [
		{ label: __("Reached IRD"), value: format_number(data.synced, null, 0), sub: __("Submitted invoices"), url: invoices_url(data, { docstatus: 1, cbms_status: "Success" }) },
		{ label: __("Failed"), value: data.failed, sub: data.failed ? __("Refused by IRD") : __("None"), color: data.failed && "red", url: invoices_url(data, { docstatus: 1, cbms_status: "Failed" }) },
		{ label: __("Not Sent"), value: data.not_sent, sub: data.not_sent ? __("Queued or sent while off") : __("None waiting"), color: data.not_sent && "orange", url: invoices_url(data, { docstatus: 1, cbms_status: ["in", ["Pending", ""]] }) },
		{
			label: __("Last Accepted"),
			value: last ? esc(frappe.datetime.str_to_user(last.modified).split(" ")[1]?.slice(0, 5) || "") : "—",
			sub: last ? `${frappe.datetime.str_to_user(last.modified, false, true)} · ${last.name}` : __("Nothing yet"),
		},
	];
	return `<div class="nc-cbms-stats">${stats
		.map((s) => {
			const tag = s.url ? "a" : "div";
			return `<${tag} class="nc-cbms-stat" ${s.url ? `href="${esc(s.url)}"` : ""}>
				<div class="nc-cbms-stat-label">${s.color ? dot(s.color) : ""}${esc(s.label)}</div>
				<div class="nc-cbms-stat-value">${esc(s.value)}</div>
				<div class="nc-cbms-stat-sub ${s.color === "red" ? "nc-cbms-bad" : ""}">${esc(s.sub)}</div>
			</${tag}>`;
		})
		.join("")}</div>`;
}

function render_setup(frm) {
	const wrapper = frm.get_field("overview_html").$wrapper.find(".nc-cbms-setup");
	const steps = [__("IRD Sign-in"), __("Review and Turn On")];
	const step = (frm.nc_setup_step = frm.nc_setup_step || 0);
	rescue_fields(frm, wrapper);
	wrapper.html(`<div class="nc-cbms-flow">
		<ol class="nc-cbms-flow-steps">${steps
			.map((label, i) => `<li class="${i === step ? "active" : i < step ? "done" : ""}">${i < step ? frappe.utils.icon("tick", "xs") : `<span>${i + 1}</span>`}${esc(label)}</li>`)
			.join("")}</ol>
		<div class="nc-cbms-flow-body ${step ? "" : "nc-cbms-flow-body--wide"}">
			<div class="text-muted small">${__("Step {0} of {1}", [step + 1, steps.length])}</div>
			<h4 class="nc-cbms-flow-title">${esc(steps[step])}</h4>
			<div class="nc-cbms-flow-fields"></div>
			${step === 1
				? `<ul class="nc-cbms-rows nc-cbms-review">
					${sign_ins(frm).map((row) => `<li><span>${esc(row.company)}</span><span>${__("PAN {0}, signed in as {1}", [esc(row.panvat_no), esc(row.user_name)])}</span></li>`).join("")}
					<li><span>${__("Sends To")}</span><code>${esc(frm.doc.sales_api_url)}</code></li>
				</ul>
				<p class="text-muted small">${__("From now on, each Sales Invoice and Sales Return of these companies is sent to IRD when it is submitted. Invoices submitted before are not sent.")}</p>`
				: ""}
			<div class="nc-cbms-flow-nav">
				${step ? `<button class="btn btn-default btn-sm" data-go="back">${__("Back")}</button>` : ""}
				${step < 1
					? `<button class="btn btn-primary btn-sm" data-go="next">${__("Continue")}</button>`
					: `<button class="btn btn-primary btn-sm" data-go="finish">${__("Turn On CBMS")}</button>`}
			</div>
		</div>
	</div>`);
	if (step === 0) wrapper.find(".nc-cbms-flow-fields").append(frm.fields_dict.companies.$wrapper.detach());
	const go = (to) => {
		frm.nc_setup_step = to;
		render_setup(frm);
	};
	wrapper.find('[data-go="back"]').on("click", () => go(step - 1));
	wrapper.find('[data-go="next"]').on("click", () => {
		if (!sign_ins(frm).length || !sign_ins(frm).every(is_complete)) {
			frappe.msgprint(__("For each company, enter the PAN and the username and password you use on the taxpayer portal."));
			return;
		}
		if (!sign_ins(frm).every((row) => /^\d{9}$/.test(row.panvat_no.trim()))) {
			frappe.msgprint(__("PAN/VAT Number must be the 9-digit PAN registered with IRD."));
			return;
		}
		go(step + 1);
	});
	wrapper.find('[data-go="finish"]').on("click", () => {
		frm.set_value("configure_cbms", 1)
			.then(() => frm.save())
			.then(() => {
				frm.nc_setup_step = 0;
				frappe.show_alert({ message: __("CBMS is on. New invoices go to IRD when submitted."), indicator: "green" });
			});
	});
}

function render_unsynced(frm, data) {
	const wrapper = frm.get_field("unsynced_html").$wrapper;
	if (!frm.doc.configure_cbms) {
		wrapper.empty();
		return;
	}
	const rows = data.unsynced;
	const reasons = data.reasons
		.filter((r) => r.cbms_response)
		.map((r) => `<li><strong>${esc(r.count)}×</strong> ${esc(r.cbms_response)}</li>`)
		.join("");
	const retryable = data.failed - data.unclear;
	const left_out = data.unclear
		? `<p class="nc-cbms-meta">${__("Left out of Retry: {0} credit note(s) IRD may already have. Open each one and use Confirm IRD Status.", [data.unclear])}</p>`
		: "";
	const retry = retryable > 0 && data.can_write && !data.site_copy
		? `<button class="btn btn-primary btn-xs nc-cbms-retry">${__("Retry {0} Failed", [retryable])}</button>`
		: "";
	const all = rows.length
		? `<a class="btn btn-default btn-xs" href="${esc(invoices_url(data, { docstatus: 1, cbms_status: ["!=", "Success"] }))}">${__("All Unsynced")}</a>`
		: "";
	const body = rows.length
		? `${reasons ? `<ul class="nc-cbms-reasons">${reasons}</ul>` : ""}
			<ul class="nc-cbms-rows">${rows
				.map((r) => `<li><a class="nc-cbms-invoice" href="/app/${frappe.router.slug(INVOICE)}/${encodeURIComponent(r.name)}">
					${dot(r.cbms_status === "Failed" ? "red" : "orange")}
					<div class="nc-cbms-invoice-body">
						<div class="nc-cbms-invoice-who">${esc(r.customer_name)}${r.is_return ? ` <span class="indicator-pill gray">${__("Return")}</span>` : ""}</div>
						<div class="nc-cbms-meta">${esc(r.name)}${data.companies.length === 1 ? "" : ` · ${esc(r.company)}`} · ${esc(r.cbms_status === "Failed" ? r.cbms_response || __("Failed") : __("Not sent yet"))}</div>
					</div>
					<div class="nc-cbms-invoice-amount">
						<div>${esc(format_currency(r.grand_total, r.currency))}</div>
						<div class="nc-cbms-meta">${esc(frappe.datetime.str_to_user(r.posting_date))}</div>
					</div>
				</a></li>`)
				.join("")}</ul>`
		: `<div class="nc-cbms-clear">${dot("green")}${__("Nothing is waiting or failed.")}</div>`;
	wrapper.html(`<div class="nc-cbms-head"><h4>${__("Didn't Reach IRD")}</h4>
		${rows.length ? `<span class="nc-cbms-meta">${rows.length}</span>` : ""}<span class="nc-cbms-head-actions">${all}${retry}</span></div>${left_out}${body}`);
	wrapper.find(".nc-cbms-retry").on("click", () =>
		frappe.confirm(__("Send {0} failed invoices to IRD again? Fix the reason first, or they fail the same way.", [retryable]), () =>
			frappe
				.call({
					method: "nepal_compliance.cbms_api.sync_failed_cbms_invoices",
					freeze: true,
					freeze_message: __("Queueing invoices..."),
				})
				.then(() => {
					frm.nc_overview = null;
					frm.refresh();
				})
		)
	);
}

function render_credentials(frm, data) {
	const wrapper = frm.get_field("credentials_html").$wrapper;
	const rejected = (frm.doc.configure_cbms && data?.rejected) || [];
	rescue_fields(frm, wrapper);
	wrapper.html(`<div class="nc-cbms-head"><h4>${__("IRD Sign-in")}</h4></div>
		<p class="nc-cbms-meta">${__("One row for each company that reports to IRD. Its invoices are sent with its own PAN.")}</p>
		${rejected
			.map((r) => `<div class="nc-cbms-alert">${__("{0}: IRD answered “{1}”. Sign in to the taxpayer portal to check the details, update them here, save, then retry.", [esc(r.company), esc(r.cbms_response)])}</div>`)
			.join("")}
		<div class="nc-cbms-sign-ins"></div>
		${frm.doc.configure_cbms && data?.not_reporting?.length
			? `<p class="nc-cbms-meta">${__("Not sent to IRD: {0}. Add a row to send a company's invoices.", [esc(data.not_reporting.join(", "))])}</p>`
			: ""}`);
	wrapper.find(".nc-cbms-sign-ins").append(frm.fields_dict.companies.$wrapper.detach());
}

function render_endpoints(frm) {
	const wrapper = frm.get_field("endpoints_html").$wrapper;
	const unlocked = Boolean(frm.nc_endpoints_unlocked);
	rescue_fields(frm, wrapper);
	wrapper.html(`<div class="nc-cbms-head"><h4>${__("IRD Endpoints")}</h4>
			${unlocked ? "" : `<span class="nc-cbms-meta">${frappe.utils.icon("lock", "xs")}</span><span class="nc-cbms-head-actions"><button class="btn btn-default btn-xs nc-cbms-edit">${__("Edit")}</button></span>`}</div>
		<p class="nc-cbms-meta">${__("IRD's published addresses. Locked, since a wrong one stops every invoice.")}</p>
		<div class="nc-cbms-card">
			<div class="nc-cbms-setting" data-field="sales_api_url"><div class="nc-cbms-setting-text"><div class="nc-cbms-setting-label">${__("Sales")}</div></div><div class="nc-cbms-setting-control nc-cbms-wide"></div></div>
			<div class="nc-cbms-setting" data-field="credit_note_api_url"><div class="nc-cbms-setting-text"><div class="nc-cbms-setting-label">${__("Returns")}</div></div><div class="nc-cbms-setting-control nc-cbms-wide"></div></div>
		</div>`);
	for (const fieldname of ["sales_api_url", "credit_note_api_url"]) {
		wrapper.find(`[data-field="${fieldname}"] .nc-cbms-setting-control`).append(frm.fields_dict[fieldname].$wrapper.detach());
	}
	wrapper.find(".nc-cbms-edit").on("click", () =>
		frappe.warn(
			__("Edit IRD Endpoints?"),
			__("These are the addresses IRD publishes for CBMS. A wrong address stops every invoice from reaching IRD. Change them only if IRD has published new ones."),
			() => {
				frm.nc_endpoints_unlocked = true;
				set_endpoints_editable(frm, true);
				render_endpoints(frm);
			},
			__("Edit Anyway")
		)
	);
}

function set_endpoints_editable(frm, editable) {
	for (const field of ["sales_api_url", "credit_note_api_url"]) {
		frm.set_df_property(field, "read_only", editable ? 0 : 1);
	}
}

function render_replies(frm, data) {
	const wrapper = frm.get_field("replies_html").$wrapper;
	const items = data.replies
		.map((r) => {
			const [code, ...rest] = (r.cbms_response || "").split(" - ");
			const ok = r.cbms_status === "Success";
			return `<li><a class="nc-cbms-reply" href="/app/${frappe.router.slug(INVOICE)}/${encodeURIComponent(r.name)}">
				<span class="nc-cbms-code nc-cbms-code--${ok ? "ok" : "bad"}">${esc(/^\d+$/.test(code) ? code : "—")}</span>
				<div class="nc-cbms-reply-body">
					<div class="nc-cbms-reply-top"><span>${esc(r.name)}</span>${r.is_return ? `<span class="nc-cbms-meta">${__("return")}</span>` : ""}<span class="nc-cbms-meta nc-cbms-time">${esc(frappe.datetime.prettyDate(r.modified))}</span></div>
					<div class="nc-cbms-meta ${ok ? "" : "nc-cbms-bad"}">${esc(rest.join(" - ") || r.cbms_response)}</div>
				</div>
			</a></li>`;
		})
		.join("");
	wrapper.html(`<div class="nc-cbms-log">
		<div class="nc-cbms-log-head">${frappe.utils.icon("list", "sm")}<span>${__("IRD Replies")}</span><span class="nc-cbms-meta">${__("{0} latest", [data.replies.length])}</span></div>
		${items ? `<ul>${items}</ul>` : `<p class="nc-cbms-empty">${__("Each invoice sent to IRD, and its answer, shows here.")}</p>`}
	</div>`);
}

const STYLE = `<style>
	.nc-cbms-hero { display: flex; flex-wrap: wrap; align-items: center; gap: var(--padding-md) var(--padding-lg); padding: var(--padding-lg); border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); }
	.nc-cbms-hero-icon { display: grid; flex: none; width: 56px; height: 56px; place-items: center; border-radius: 50%; }
	.nc-cbms-hero-icon .icon { width: 24px; height: 24px; }
	.nc-cbms-hero-icon--red { background: var(--bg-red); color: var(--text-on-red); }
	.nc-cbms-hero-icon--green { background: var(--bg-green); color: var(--text-on-green); }
	.nc-cbms-hero-icon--gray { background: var(--bg-light-gray); color: var(--text-muted); }
	.nc-cbms-hero-text { flex: 1; min-width: 240px; }
	.nc-cbms-hero-title { margin: 0; color: var(--heading-color); font-size: var(--text-2xl); font-weight: 600; }
	.nc-cbms-hero-line { margin: 4px 0 0; color: var(--text-muted); }
	.nc-cbms-hero-actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--padding-sm); }
	.nc-cbms-switch { padding: 4px 12px; border: 1px solid var(--border-color); border-radius: var(--border-radius-md); }
	.nc-cbms-switch .frappe-control { margin-bottom: 0; }
	.nc-cbms-switch .help-box { display: none; }
	.nc-cbms-stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); row-gap: var(--padding-md); margin-top: var(--margin-lg); }
	.nc-cbms-stat { display: block; min-width: 0; padding: 0 var(--padding-md); border-left: 1px solid var(--border-color); color: inherit; }
	.nc-cbms-stat:first-child { padding-left: 0; border-left: 0; }
	a.nc-cbms-stat:hover { color: inherit; text-decoration: none; }
	a.nc-cbms-stat:hover .nc-cbms-stat-value { text-decoration: underline; }
	.nc-cbms-stat-label { display: flex; align-items: center; gap: 6px; color: var(--text-muted); font-size: var(--text-sm); }
	.nc-cbms-stat-value { margin-top: 6px; color: var(--heading-color); font-size: var(--text-2xl); font-weight: 600; font-variant-numeric: tabular-nums; }
	.nc-cbms-stat-sub { overflow: hidden; color: var(--text-muted); font-size: var(--text-sm); text-overflow: ellipsis; white-space: nowrap; }
	.nc-cbms-bad { color: var(--red-600) !important; }
	.nc-cbms-dot { display: inline-block; flex: none; width: 8px; height: 8px; border-radius: 50%; }
	.nc-cbms-dot--red { background: var(--red-500); }
	.nc-cbms-dot--orange { background: var(--orange-500); }
	.nc-cbms-dot--green { background: var(--green-500); }
	.nc-cbms-head { display: flex; flex-wrap: wrap; align-items: center; gap: var(--padding-sm); margin: var(--margin-lg) 0 var(--margin-sm); }
	.nc-cbms-head h4 { margin: 0; color: var(--heading-color); font-size: var(--text-lg); font-weight: 600; }
	.nc-cbms-head-actions { display: flex; gap: var(--padding-sm); margin-left: auto; }
	.nc-cbms-meta { color: var(--text-muted); font-size: var(--text-sm); }
	.nc-cbms-rows { margin: 0; padding: 0; list-style: none; border-top: 1px solid var(--border-color); border-bottom: 1px solid var(--border-color); }
	.nc-cbms-rows > li + li { border-top: 1px solid var(--border-color); }
	.nc-cbms-reasons { display: flex; flex-wrap: wrap; gap: var(--padding-sm); margin: 0 0 var(--margin-sm); padding: 0; list-style: none; }
	.nc-cbms-reasons li { padding: 3px 10px; border-radius: var(--border-radius-md); background: var(--bg-red); color: var(--text-on-red); font-size: var(--text-sm); }
	.nc-cbms-invoice { display: flex; align-items: center; gap: 4px var(--padding-md); padding: var(--padding-sm) 0; color: inherit; }
	.nc-cbms-invoice:hover { background: var(--fg-hover-color); color: inherit; text-decoration: none; }
	.nc-cbms-invoice-body { flex: 1; min-width: 0; }
	.nc-cbms-invoice-who { color: var(--text-color); font-weight: 500; }
	.nc-cbms-invoice-body .nc-cbms-meta { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.nc-cbms-invoice-amount { text-align: right; font-variant-numeric: tabular-nums; }
	.nc-cbms-clear { display: flex; align-items: center; gap: var(--padding-sm); padding: var(--padding-md); border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); color: var(--text-muted); }
	.nc-cbms-card { border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); }
	.nc-cbms-card > * + * { border-top: 1px solid var(--border-color); }
	.nc-cbms-setting { display: flex; flex-wrap: wrap; align-items: center; gap: var(--padding-sm) var(--padding-md); padding: var(--padding-md); }
	.nc-cbms-setting-text { flex: 1; min-width: 180px; }
	.nc-cbms-setting-label { color: var(--text-color); font-weight: 500; }
	.nc-cbms-setting-control { width: 260px; }
	.nc-cbms-setting-control.nc-cbms-wide { flex: 3; width: auto; min-width: 240px; }
	.nc-cbms-setting-control .frappe-control { margin-bottom: 0; }
	.nc-cbms-setting-control .control-label, .nc-cbms-setting-control .help-box { display: none; }
	.nc-cbms-sign-ins .control-label, .nc-cbms-flow-fields .control-label { display: none; }
	.nc-cbms-alert { margin-bottom: var(--margin-sm); border-radius: var(--border-radius-md); padding: 10px var(--padding-md); background: var(--bg-red); color: var(--text-on-red); font-size: var(--text-sm); }
	.nc-cbms-log { border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); background: var(--subtle-fg); }
	.nc-cbms-log-head { display: flex; align-items: center; gap: var(--padding-sm); padding: 10px var(--padding-md); border-bottom: 1px solid var(--border-color); font-weight: 600; }
	.nc-cbms-log-head .nc-cbms-meta { margin-left: auto; font-weight: 400; }
	.nc-cbms-log ul { margin: 0; padding: 0; list-style: none; }
	.nc-cbms-log li + li { border-top: 1px solid var(--border-color); }
	.nc-cbms-reply { display: flex; gap: var(--padding-sm); padding: 10px var(--padding-md); color: inherit; }
	.nc-cbms-reply:hover { background: var(--fg-hover-color); color: inherit; text-decoration: none; }
	.nc-cbms-code { flex: none; width: 38px; height: 20px; border-radius: var(--border-radius-sm); font-family: var(--font-stack-monospace, monospace); font-size: var(--text-xs); font-weight: 600; line-height: 20px; text-align: center; }
	.nc-cbms-code--ok { background: var(--bg-green); color: var(--text-on-green); }
	.nc-cbms-code--bad { background: var(--bg-red); color: var(--text-on-red); }
	.nc-cbms-reply-body { flex: 1; min-width: 0; }
	.nc-cbms-reply-top { display: flex; align-items: baseline; gap: 6px; font-size: var(--text-sm); }
	.nc-cbms-reply-top > span:first-child { overflow: hidden; color: var(--text-color); font-family: var(--font-stack-monospace, monospace); text-overflow: ellipsis; white-space: nowrap; }
	.nc-cbms-time { flex: none; margin-left: auto; font-size: var(--text-xs); }
	.nc-cbms-reply-body > .nc-cbms-meta { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.nc-cbms-empty { padding: var(--padding-xl) var(--padding-md); color: var(--text-muted); text-align: center; }
	.nc-cbms-flow { display: grid; grid-template-columns: 200px minmax(0, 1fr); gap: var(--padding-xl); margin-top: var(--margin-lg); padding: var(--padding-lg); border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); }
	.nc-cbms-flow-steps { margin: 0; padding: 0; list-style: none; }
	.nc-cbms-flow-steps li { display: flex; align-items: center; gap: var(--padding-sm); padding: 6px 10px; border-radius: var(--border-radius-md); color: var(--text-light); font-size: var(--text-sm); }
	.nc-cbms-flow-steps li span { display: grid; width: 18px; height: 18px; place-items: center; border-radius: 50%; background: var(--bg-light-gray); font-size: var(--text-xs); }
	.nc-cbms-flow-steps li.active { background: var(--bg-light-gray); color: var(--text-color); }
	.nc-cbms-flow-steps li.done { color: var(--text-muted); }
	.nc-cbms-flow-body { max-width: 440px; }
	.nc-cbms-flow-body--wide { max-width: none; min-width: 0; }
	.nc-cbms-flow-title { margin: 2px 0 var(--margin-md); color: var(--heading-color); font-size: var(--text-xl); font-weight: 600; }
	.nc-cbms-flow-nav { display: flex; justify-content: flex-end; gap: var(--padding-sm); margin-top: var(--margin-md); }
	.nc-cbms-review { margin-bottom: var(--margin-sm); }
	.nc-cbms-review li { display: flex; gap: var(--padding-md); padding: 8px 0; font-size: var(--text-sm); }
	.nc-cbms-review li > span:first-child { flex: none; width: 90px; color: var(--text-muted); }
	@media (max-width: 767px) {
		.nc-cbms-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
		.nc-cbms-stat:nth-child(3) { padding-left: 0; border-left: 0; }
		.nc-cbms-flow { grid-template-columns: 1fr; }
		.nc-cbms-setting-control { width: 100%; }
		.nc-cbms-invoice-body .nc-cbms-meta { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.nc-cbms-invoice-amount { text-align: left; padding-left: 20px; }
	}
</style>`;
