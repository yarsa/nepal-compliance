// Copyright (c) 2025, Yarsa Labs Pvt. Ltd. and contributors
// For license information, please see LICENSE at the root of this repository

const IRD_DOCTYPE = "IRD Certification";
const IRD_TEST_CUSTOMER = "Test Customer One";
const ird_esc = (value) => frappe.utils.escape_html(value == null ? "" : String(value));
const ird_report = (name) => ({ label: name, url: `/app/query-report/${encodeURIComponent(name)}` });
const ird_invoices = () => ({
	label: __("Test Invoices"),
	url: `/app/sales-invoice?customer=${encodeURIComponent(IRD_TEST_CUSTOMER)}`,
});

frappe.ui.form.on(IRD_DOCTYPE, {
	refresh(frm) {
		if (frm.is_new()) return;
		ird_widen_main_column(frm);
		ird_load(frm);
	},
});

// order matches the checklist_<index> each upload is saved under, so it must never change
function ird_required_documents() {
	return [
		{ ne: "स्थायी लेखा नम्बरः", en: __("PAN number"), group: "applicant" },
		{ ne: "अनूसूचि ३ अनुसारको निवेदन", en: __("Application under Schedule 3"), group: "applicant" },
		{ ne: "अनूसूचि २", en: __("Schedule 2"), group: "applicant" },
		{ ne: "स्थायी लेखा नम्बर प्रमाणपत्रको प्रतिलिपी", en: __("Copy of PAN certificate"), group: "applicant" },
		{ ne: "कम्पनी वा फर्म दर्ता प्रमाणपत्रको प्रतिलिपी", en: __("Copy of company or firm registration"), group: "applicant" },
		{ ne: "कर चुक्ता प्रमाणपत्रको प्रतिलिपी", en: __("Copy of tax clearance"), group: "applicant" },
		{ ne: "Pen Drive मा सफ्टवेयरको आधिकारीक सेटअप फाइल", en: __("Official setup file on a pen drive"), group: "outputs" },
		{ ne: "Tax Invoice / Invoice", en: __("A printed tax invoice"), group: "outputs", link: ird_invoices() },
		{ ne: "बीजकको Reprint गरिएको प्रति", en: __("A reprinted copy of that invoice"), group: "outputs", link: ird_invoices() },
		{ ne: "VAT Sales Register / Sales Report", en: __("VAT sales register"), group: "outputs", link: ird_report("Sales Register IRD") },
		{ ne: "Stock Report", en: __("Stock report"), group: "outputs", link: ird_report("Stock Balance") },
		{ ne: "Credit / Debit Note प्रति", en: __("Credit or debit note"), group: "outputs", link: ird_invoices() },
		{ ne: "रद्ध बीजकको प्रति", en: __("A cancelled invoice"), group: "outputs", link: ird_report("Sales Cancellation Register") },
		{ ne: "रद्ध पछि Stock Report", en: __("Stock report after the cancellation"), group: "outputs", link: ird_report("Stock Balance") },
		{ ne: "Audit Trial Report", en: __("Audit trail report"), group: "outputs", link: ird_report("Audit Trail") },
		{ ne: "CBMS Test Server Materialized View Report", en: __("CBMS test server materialized view"), group: "outputs", link: ird_report("Materialized Report") },
		{ ne: "अनूसूचि ७", en: __("Schedule 7"), group: "outputs" },
		{ ne: "Data Backup व्यवस्था", en: __("How data is backed up"), group: "controls" },
		{ ne: "Data Edit/Delete व्यवस्था (screenshot सहित)", en: __("How edits and deletes are controlled, with screenshots"), group: "controls" },
		{ ne: "User Manual", en: __("User manual"), group: "controls" },
		{ ne: "System Architecture Design", en: __("System architecture"), group: "controls" },
		{ ne: "Software Provider को PAN र Tax Clearance", en: __("Provider's PAN and tax clearance"), group: "provider" },
		{ ne: "Software बिक्री बिल प्रति", en: __("Bill for buying the software"), group: "provider" },
		{ ne: "पछिल्लो बिक्री विजक प्रति", en: __("Your latest sales invoice"), group: "provider" },
		{ ne: "AnyDesk Number", en: __("AnyDesk number for IRD to connect"), group: "provider" },
	];
}

function ird_groups() {
	return [
		{ key: "applicant", label: __("Applicant"), hint: __("Your application and registration papers") },
		{ key: "outputs", label: __("Software Outputs"), hint: __("Printouts and reports from this system, made with the test data") },
		{ key: "controls", label: __("Controls and Manuals"), hint: __("How data is backed up, guarded and documented") },
		{ key: "provider", label: __("Software Provider"), hint: __("Papers from whoever sold you the software") },
	];
}

function ird_widen_main_column(frm) {
	const right = frm.fields_dict.test_data_html.$wrapper.closest(".form-column");
	right.removeClass("col-sm-6").addClass("col-sm-4");
	right.siblings(".form-column").removeClass("col-sm-6").addClass("col-sm-8");
}

function ird_load(frm) {
	const generation = (frm.ird_generation = (frm.ird_generation || 0) + 1);
	Promise.all([
		frappe.xcall("nepal_compliance.setup.install.check_test_data_status", { docname: frm.doc.name }),
		frappe.db.get_list("File", {
			filters: { attached_to_doctype: IRD_DOCTYPE, attached_to_name: frm.doc.name },
			fields: ["name", "file_name", "file_url", "file_size", "attached_to_field", "creation"],
			order_by: "creation desc",
			limit: 0,
		}),
	]).then(([status, files]) => {
		if (generation !== frm.ird_generation) return;
		const by_index = {};
		for (const file of files || []) {
			const match = /^checklist_(\d+)$/.exec(file.attached_to_field || "");
			if (match && !by_index[match[1]]) by_index[match[1]] = file;
		}
		frm.ird = { status, files: by_index };
		ird_render(frm);
	});
}

function ird_render(frm) {
	ird_render_overview(frm);
	ird_render_documents(frm);
	ird_render_test_data(frm);
}

function ird_counts(frm) {
	const documents = ird_required_documents();
	const done = documents.filter((_, i) => frm.ird.files[i]).length;
	const next = documents.findIndex((_, i) => !frm.ird.files[i]);
	return { documents, done, total: documents.length, next };
}

function ird_render_overview(frm) {
	const { masters_created, transactions_created } = frm.ird.status;
	const { documents, done, total, next } = ird_counts(frm);
	const ready = done === total;
	const line = ready
		? __("All 25 documents are in. Download the package and take it to your IRD office with the pen drive.")
		: !masters_created
			? __("Start with the test data. IRD watches you make invoices with it, and most software outputs are printed from it.")
			: !done
				? __("Test data is ready. Now collect the 25 documents IRD asks for, one file each.")
				: __("Next: {0}.", [documents[next].en]);
	const r = 26;
	const c = 2 * Math.PI * r;
	const steps = [
		{
			label: __("Test Data"),
			done: masters_created && transactions_created,
			sub: masters_created && transactions_created ? __("Masters and invoices made") : masters_created ? __("Invoices not made yet") : __("Not made yet"),
		},
		{ label: __("Documents"), done: ready, sub: __("{0} of {1} uploaded", [done, total]) },
		{ label: __("Package"), done: false, sub: ready ? __("Ready to download") : __("After all documents") },
	];

	const wrapper = frm.fields_dict.overview_html.$wrapper;
	wrapper.html(`${IRD_STYLE}
		<div class="ird-hero">
			<svg viewBox="0 0 64 64" class="ird-ring" aria-hidden="true">
				<circle cx="32" cy="32" r="${r}" class="ird-ring-track" />
				<circle cx="32" cy="32" r="${r}" class="ird-ring-fill ${ready ? "ird-ring-fill--done" : ""}" stroke-dasharray="${(done / total) * c} ${c}" />
			</svg>
			<div class="ird-hero-text">
				<div class="ird-meta">${__("{0} of {1} documents", [done, total])}</div>
				<h3 class="ird-hero-title">${ready ? __("Ready to Submit") : __("Getting Certified by IRD")}</h3>
				<p class="ird-hero-line">${ird_esc(line)}</p>
			</div>
			<div class="dropdown">
				<button class="btn ${ready ? "btn-primary" : "btn-default"} btn-sm dropdown-toggle" data-toggle="dropdown" ${done ? "" : "disabled"}>
					${frappe.utils.icon("down-arrow", "sm")} ${__("Download Package")}
				</button>
				<div class="dropdown-menu dropdown-menu-right">
					<a class="dropdown-item ird-zip">${__("All Files (ZIP)")}</a>
					<a class="dropdown-item ird-pdf">${__("One Combined PDF")}</a>
				</div>
			</div>
		</div>
		<ol class="ird-steps">${steps
			.map(
				(s, i) => `<li>
					<span class="ird-badge ${s.done ? "ird-badge--done" : ""}">${s.done ? frappe.utils.icon("tick", "xs") : i + 1}</span>
					<div><div class="ird-steps-label">${ird_esc(s.label)}</div><div class="ird-meta">${ird_esc(s.sub)}</div></div>
				</li>`
			)
			.join("")}</ol>`);
	wrapper.find(".ird-zip").on("click", () => ird_download(frm, "download_all_ird_files_stream"));
	wrapper.find(".ird-pdf").on("click", () => ird_download(frm, "generate_combined_ird_pdf_stream"));
}

function ird_render_documents(frm) {
	const { documents, done, total } = ird_counts(frm);
	const files = frm.ird.files;
	const filter = (frm.ird_filter = frm.ird_filter || "All");
	const filters = [
		["All", __("All"), total],
		["Missing", __("Missing"), total - done],
		["Uploaded", __("Uploaded"), done],
	];
	const groups = ird_groups()
		.map((g) => {
			const items = documents.map((d, i) => ({ ...d, i })).filter((d) => d.group === g.key);
			const shown = items.filter((d) => filter === "All" || (filter === "Uploaded") === Boolean(files[d.i]));
			return { ...g, shown, done: items.filter((d) => files[d.i]).length, total: items.length };
		})
		.filter((g) => g.shown.length);

	const row = (d) => {
		const file = files[d.i];
		const sub = file
			? `<a href="${ird_esc(file.file_url)}" target="_blank" rel="noopener">${ird_esc(file.file_name)}</a> · ${ird_esc(frappe.form.formatters.FileSize(file.file_size))} · ${ird_esc(frappe.datetime.str_to_user(file.creation).split(" ")[0])}`
			: ird_esc(d.en);
		const actions = file
			? `<div class="dropdown">
					<button class="btn btn-default btn-xs ird-icon-btn" data-toggle="dropdown" aria-label="${__("Actions for document {0}", [d.i + 1])}">${frappe.utils.icon("dot-horizontal", "sm")}</button>
					<div class="dropdown-menu dropdown-menu-right">
						<a class="dropdown-item" href="${ird_esc(file.file_url)}" target="_blank" rel="noopener">${__("View")}</a>
						<a class="dropdown-item ird-upload" data-index="${d.i}">${__("Replace")}</a>
						<a class="dropdown-item text-danger ird-remove" data-index="${d.i}">${__("Remove")}</a>
					</div>
				</div>`
			: `${d.link ? `<a class="btn btn-link btn-xs ird-report" href="${d.link.url}">${ird_esc(d.link.label)} ${frappe.utils.icon("arrow-up-right", "xs")}</a>` : ""}
				<button class="btn btn-default btn-xs ird-upload" data-index="${d.i}">${frappe.utils.icon("upload", "xs")} ${__("Upload")}</button>`;
		return `<li class="ird-doc ${file ? "" : "ird-doc--missing"}">
			<span class="ird-badge ${file ? "ird-badge--done" : ""}">${file ? frappe.utils.icon("tick", "xs") : d.i + 1}</span>
			<div class="ird-doc-body"><div class="ird-doc-name">${ird_esc(d.ne)}</div><div class="ird-meta ird-truncate">${sub}</div></div>
			<div class="ird-doc-actions">${actions}</div>
		</li>`;
	};

	const wrapper = frm.fields_dict.list_of_required_documents_for_ird_approval.$wrapper;
	wrapper.html(`<div class="ird-head">
			<h4>${__("Documents")}</h4><span class="ird-meta">${__("PDF, JPG or PNG, up to 25 MB each")}</span>
			<div class="ird-segment" role="tablist">${filters
				.map(([value, label, n]) => `<button role="tab" aria-selected="${filter === value}" class="${filter === value ? "active" : ""}" data-filter="${value}">${label} <span>${n}</span></button>`)
				.join("")}</div>
		</div>
		${groups.length
			? groups
					.map(
						(g) => `<div class="ird-group">
							<div class="ird-group-head"><h5>${ird_esc(g.label)}</h5><span class="ird-meta ${g.done === g.total ? "ird-good" : ""}">${g.done}/${g.total}</span><span class="ird-meta ird-truncate ird-hint">· ${ird_esc(g.hint)}</span></div>
							<ul class="ird-list">${g.shown.map(row).join("")}</ul>
						</div>`
					)
					.join("")
			: `<p class="ird-empty">${filter === "Missing" ? __("Nothing missing. Every document is uploaded.") : __("Nothing uploaded yet.")}</p>`}`);

	wrapper.find("[data-filter]").on("click", function () {
		frm.ird_filter = $(this).data("filter");
		ird_render_documents(frm);
	});
	wrapper.find(".ird-upload").on("click", function () {
		ird_upload(frm, $(this).data("index"));
	});
	wrapper.find(".ird-remove").on("click", function () {
		const file = files[$(this).data("index")];
		frappe.confirm(__("Remove {0}?", [ird_esc(file.file_name)]), () =>
			frappe.db.delete_doc("File", file.name).then(() => {
				frappe.show_alert({ message: __("File removed."), indicator: "green" });
				ird_load(frm);
			})
		);
	});
}

function ird_render_test_data(frm) {
	const { masters_created, transactions_created } = frm.ird.status;
	const real_company = frm.doc.company && frm.doc.company !== "Test Pvt Ltd";
	const can_write = frm.perm[0]?.write;
	let entries = [];
	try {
		entries = JSON.parse(frm.doc.test_data_log || "[]");
	} catch (e) {
		entries = [];
	}
	const step = (done, enabled, label, sub, action, primary) => `<li class="ird-test-step">
		<span class="ird-dot ${done ? "ird-dot--green" : ""}" aria-hidden="true"></span>
		<div class="ird-doc-body"><div class="${enabled ? "ird-doc-name" : "ird-meta"}">${label}</div><div class="ird-meta">${sub}</div></div>
		${done
			? `<span class="ird-good small">${__("Created")}</span>`
			: can_write
				? `<button class="btn ${primary ? "btn-primary" : "btn-default"} btn-xs" data-generate="${action}" ${enabled ? "" : "disabled"}>${__("Generate")}</button>`
				: ""}
	</li>`;
	const colors = { Created: "green", Deleted: "red", Updated: "blue", Skipped: "orange" };
	const log = entries
		.slice()
		.reverse()
		.map(
			(e) => `<li class="ird-log-item">
				<span class="ird-dot ird-dot--${colors[e.action] || "gray"}" aria-hidden="true"></span>
				<div class="ird-doc-body">
					${e.action === "Deleted"
						? `<s class="ird-meta">${ird_esc(e.name)}</s>`
						: `<a class="ird-truncate" href="/app/${frappe.router.slug(e.doctype)}/${encodeURIComponent(e.name)}">${ird_esc(e.name)}</a>`}
					<div class="ird-meta ird-truncate">${ird_esc(__(e.action))} ${ird_esc(__(e.doctype))}${e.note ? ` · ${ird_esc(e.note)}` : ""}</div>
				</div>
				<span class="ird-meta ird-time">${ird_esc(frappe.datetime.prettyDate(e.time))}</span>
			</li>`
		)
		.join("");

	const wrapper = frm.fields_dict.test_data_html.$wrapper;
	const company = frm.fields_dict.company.$wrapper.detach();
	wrapper.html(`<div class="ird-panel">
		<div class="ird-panel-top">
			<h4>${__("Test Data")}</h4>
			<p class="ird-meta">${__("Sample records for the IRD software demo.")}</p>
			<div class="ird-company"></div>
			<p class="ird-meta">${real_company
				? `<span class="ird-warn">${__("Test invoices will use this company's invoice numbers.")}</span>`
				: __("Leave empty to use Test Pvt Ltd (recommended).")}</p>
		</div>
		<ol class="ird-test-steps">
			${step(masters_created, true, __("Masters"), __("Customer, supplier, item, addresses"), "masters", true)}
			${step(transactions_created, masters_created, __("Invoices"), __("Draft sales, purchase and their returns"), "invoices", false)}
		</ol>
		<div class="ird-panel-log">
			<div class="ird-log-head"><h5>${__("Log")}</h5>
				${can_write && (masters_created || transactions_created) ? `<button class="btn btn-link btn-xs text-danger ird-clear">${__("Clear Test Data")}</button>` : ""}
			</div>
			${log ? `<ul class="ird-log">${log}</ul>` : `<p class="ird-meta ird-log-empty">${__("Nothing created or deleted yet.")}</p>`}
		</div>
	</div>`);
	wrapper.find(".ird-company").append(company);
	frm.set_df_property("company", "read_only", masters_created ? 1 : 0);

	wrapper.find('[data-generate="masters"]').on("click", () =>
		ird_confirm_company(frm, () => ird_call(frm, "nepal_compliance.setup.install.generate_test_masters", __("Generating Test Masters...")))
	);
	wrapper.find('[data-generate="invoices"]').on("click", () =>
		ird_confirm_company(frm, () => ird_call(frm, "nepal_compliance.setup.install.generate_test_transactions", __("Generating Test Invoices...")))
	);
	wrapper.find(".ird-clear").on("click", () =>
		frappe.confirm(__("Delete the records listed as created in the log?"), () =>
			ird_call(frm, "nepal_compliance.setup.uninstall.clear_test_data", __("Clearing Test Data..."))
		)
	);
}

// the server reads the saved company, so save a changed one first
function ird_call(frm, method, message) {
	return (frm.is_dirty() ? frm.save() : Promise.resolve())
		.then(() => frappe.call({ method, args: { docname: frm.doc.name }, freeze: true, freeze_message: message }))
		.then((r) => {
			if (r && !r.exc) frm.reload_doc();
		});
}

function ird_confirm_company(frm, proceed) {
	if (!frm.doc.company || frm.doc.company === "Test Pvt Ltd") return proceed();
	frappe.warn(
		__("Use {0} for test data?", [frm.doc.company]),
		__(
			"Test invoices take numbers from {0}'s invoice series. Clearing them later leaves gaps in that numbering, which IRD registers report. Leave Company empty to use Test Pvt Ltd instead.",
			[ird_esc(frm.doc.company)]
		),
		proceed,
		__("Use {0}", [ird_esc(frm.doc.company)])
	);
}

function ird_upload(frm, index) {
	const uploader = new frappe.ui.FileUploader({
		doctype: IRD_DOCTYPE,
		docname: frm.doc.name,
		folder: "Home/Attachments",
		allow_multiple: false,
		allow_toggle_private: false,
		restrictions: {
			max_file_size: 25 * 1024 * 1024,
			allowed_file_types: [".pdf", ".jpg", ".jpeg", ".png"],
		},
		async on_success(file) {
			const field = `checklist_${index}`;
			await frappe.db.set_value("File", file.name, "attached_to_field", field);
			const old = await frappe.db.get_list("File", {
				filters: {
					attached_to_doctype: IRD_DOCTYPE,
					attached_to_name: frm.doc.name,
					attached_to_field: field,
					name: ["!=", file.name],
				},
				fields: ["name"],
			});
			await Promise.all(
				old.map(({ name }) =>
					frappe.db.delete_doc("File", name).catch((err) => console.error(`Could not delete ${name}`, err))
				)
			);
			frappe.show_alert({ message: __("File uploaded."), indicator: "green" });
			ird_load(frm);
		},
	});
	// Frappe keeps the "Set all public" button even when the switch is off
	uploader.dialog.get_secondary_btn().remove();
}

function ird_download(frm, method) {
	const url = frappe.urllib.get_full_url(
		`/api/method/nepal_compliance.nepal_compliance.doctype.ird_certification.ird_certification.${method}?docname=${encodeURIComponent(frm.doc.name)}`
	);
	frappe.show_alert({ message: __("Preparing your file..."), indicator: "blue" });
	fetch(url, { credentials: "include" })
		.then(async (response) => {
			if (!response.ok) {
				const { _server_messages } = await response.json().catch(() => ({}));
				if (_server_messages) return frappe.msgprint(JSON.parse(_server_messages));
				throw new Error(response.statusText);
			}
			const disposition = response.headers.get("Content-Disposition") || "";
			const name = /filename="?([^";]+)"?/.exec(disposition);
			const link = document.createElement("a");
			link.href = URL.createObjectURL(await response.blob());
			link.download = name ? name[1] : "download";
			document.body.appendChild(link);
			link.click();
			link.remove();
			URL.revokeObjectURL(link.href);
		})
		.catch((error) => {
			console.error("Download error:", error);
			frappe.msgprint(__("Could not download the file. Please try again."));
		});
}

const IRD_STYLE = `<style>
	.ird-meta { color: var(--text-muted); font-size: var(--text-sm); }
	.ird-good { color: var(--green-600) !important; }
	.ird-warn { color: var(--orange-600); }
	.ird-truncate { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.ird-hero { display: flex; flex-wrap: wrap; align-items: center; gap: var(--padding-md) var(--padding-lg); padding: var(--padding-lg); border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); }
	.ird-ring { flex: none; width: 64px; height: 64px; transform: rotate(-90deg); }
	.ird-ring circle { fill: none; stroke-width: 6; }
	.ird-ring-track { stroke: var(--gray-200); }
	.ird-ring-fill { stroke: var(--gray-800); stroke-linecap: round; }
	.ird-ring-fill--done { stroke: var(--green-600); }
	.ird-hero-text { flex: 1; min-width: 240px; }
	.ird-hero-title { margin: 2px 0 0; color: var(--heading-color); font-size: var(--text-2xl); font-weight: 600; }
	.ird-hero-line { margin: 4px 0 0; color: var(--text-muted); }
	.ird-steps { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); margin: var(--margin-lg) 0 0; padding: 0; list-style: none; }
	.ird-steps li { display: flex; align-items: flex-start; gap: var(--padding-sm); padding: 0 var(--padding-md); border-left: 1px solid var(--border-color); }
	.ird-steps li:first-child { padding-left: 0; border-left: 0; }
	.ird-steps-label { color: var(--text-color); font-weight: 500; }
	.ird-badge { display: grid; flex: none; width: 24px; height: 24px; place-items: center; border-radius: 50%; background: var(--bg-light-gray); color: var(--text-muted); font-size: var(--text-xs); font-variant-numeric: tabular-nums; }
	.ird-badge--done { background: var(--bg-green); color: var(--text-on-green); }
	.ird-head { display: flex; flex-wrap: wrap; align-items: center; gap: var(--padding-sm) var(--padding-md); margin-bottom: var(--margin-sm); }
	.ird-head h4 { margin: 0; color: var(--heading-color); font-size: var(--text-lg); font-weight: 600; }
	.ird-segment { display: flex; margin-left: auto; padding: 2px; border-radius: var(--border-radius-md); background: var(--bg-light-gray); }
	.ird-segment button { padding: 2px 10px; border: 0; border-radius: var(--border-radius-sm); background: none; color: var(--text-muted); font-size: var(--text-sm); }
	.ird-segment button span { color: var(--text-light); font-variant-numeric: tabular-nums; }
	.ird-segment button.active { background: var(--fg-color); box-shadow: var(--shadow-xs); color: var(--text-color); }
	.ird-group { margin-top: var(--margin-lg); }
	.ird-group-head { display: flex; align-items: baseline; gap: var(--padding-sm); min-width: 0; }
	.ird-group-head h5 { flex: none; margin: 0; color: var(--text-color); font-size: var(--text-base); font-weight: 600; }
	.ird-group-head .ird-meta { flex: none; font-variant-numeric: tabular-nums; }
	.ird-group-head .ird-hint { flex: 1; min-width: 0; }
	.ird-list { margin: var(--margin-sm) 0 0; padding: 0; list-style: none; border-top: 1px solid var(--border-color); border-bottom: 1px solid var(--border-color); }
	.ird-list > li + li { border-top: 1px solid var(--border-color); }
	.ird-doc { display: flex; align-items: center; gap: 6px var(--padding-md); padding: 10px 0; }
	.ird-doc--missing { flex-wrap: wrap; }
	.ird-doc-body { flex: 1; min-width: 0; }
	.ird-doc--missing .ird-doc-body { flex-basis: 220px; }
	.ird-doc-name { color: var(--text-color); }
	.ird-doc-actions { display: flex; align-items: center; gap: 6px; }
	.ird-report { color: var(--text-muted); }
	.ird-icon-btn { padding: 2px 6px; }
	.ird-empty { padding: var(--padding-md); border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); color: var(--text-muted); }
	.ird-panel { border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); }
	.ird-panel h4 { margin: 0; color: var(--heading-color); font-size: var(--text-base); font-weight: 600; }
	.ird-panel-top { padding: var(--padding-md); border-bottom: 1px solid var(--border-color); }
	.ird-panel-top > p { margin: 2px 0 0; }
	.ird-company { margin-top: var(--margin-sm); }
	.ird-company .frappe-control { margin-bottom: 0; }
	.ird-company .help-box { display: none; }
	.ird-test-steps { margin: 0; padding: 0; list-style: none; }
	.ird-test-steps li + li { border-top: 1px solid var(--border-color); }
	.ird-test-step { display: flex; align-items: center; gap: var(--padding-sm); padding: 10px var(--padding-md); }
	.ird-dot { flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--gray-400); }
	.ird-dot--green { background: var(--green-500); }
	.ird-dot--red { background: var(--red-500); }
	.ird-dot--blue { background: var(--blue-500); }
	.ird-dot--orange { background: var(--orange-500); }
	.ird-panel-log { border-top: 1px solid var(--border-color); }
	.ird-log-head { display: flex; align-items: center; padding: 10px var(--padding-md) 4px; }
	.ird-log-head h5 { margin: 0; color: var(--text-muted); font-size: var(--text-sm); font-weight: 600; }
	.ird-log-head .btn { margin-left: auto; }
	.ird-log { max-height: 320px; margin: 0; padding: 0 0 var(--padding-sm); overflow: auto; list-style: none; }
	.ird-log-item { display: flex; align-items: flex-start; gap: 10px; padding: 6px var(--padding-md); font-size: var(--text-sm); }
	.ird-log-item .ird-dot { width: 6px; height: 6px; margin-top: 7px; }
	.ird-log-item a { color: var(--text-color); }
	.ird-time { flex: none; font-size: var(--text-xs); }
	.ird-log-empty { margin: 0; padding: 4px var(--padding-md) var(--padding-md); }
	@media (max-width: 767px) {
		.ird-steps { grid-template-columns: 1fr; gap: var(--padding-sm); }
		.ird-steps li { padding: 0; border-left: 0; }
		.ird-segment { margin-left: 0; }
		.ird-hint { display: none; }
		.ird-doc--missing .ird-doc-actions { padding-left: 36px; }
		.ird-panel { margin-top: var(--margin-lg); }
	}
</style>`;
