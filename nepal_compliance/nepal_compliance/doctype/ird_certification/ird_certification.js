// Copyright (c) 2025, Yarsa Labs Pvt. Ltd. and contributors
// For license information, please see LICENSE at the root of this repository

frappe.ui.form.on("IRD Certification", {
	refresh(frm) {
		if (frm.is_new()) return;
		ird_show_test_data(frm);
		ird_render_log(frm);
		ird_render_documents(frm);
	},
});

function ird_required_documents() {
	return [
		"स्थायी लेखा नम्बरः",
		"अनूसूचि ३ अनुसारको निवेदन",
		"अनूसूचि २",
		"स्थायी लेखा नम्बर प्रमाणपत्रको प्रतिलिपी",
		"कम्पनी वा फर्म दर्ता प्रमाणपत्रको प्रतिलिपी",
		"कर चुक्ता प्रमाणपत्रको प्रतिलिपी",
		"Pen Drive मा सफ्टवेयरको आधिकारीक सेटअप फाइल",
		"Tax Invoice / Invoice",
		"बीजकको Reprint गरिएको प्रति",
		"VAT Sales Register / Sales Report",
		"Stock Report",
		"Credit / Debit Note प्रति",
		"रद्ध बीजकको प्रति",
		"रद्ध पछि Stock Report",
		"Audit Trial Report",
		"CBMS Test Server Materialized View Report",
		"अनूसूचि ७",
		"Data Backup व्यवस्था",
		"Data Edit/Delete व्यवस्था (screenshot सहित)",
		"User Manual",
		"System Architecture Design",
		"Software Provider को PAN र Tax Clearance",
		"Software बिक्री बिल प्रति",
		"पछिल्लो बिक्री विजक प्रति",
		"AnyDesk Number",
	];
}

function ird_call(frm, method, message) {
	return frappe.call({ method, args: { docname: frm.doc.name }, freeze: true, freeze_message: message }).then((r) => {
		if (!r.exc) frm.reload_doc();
	});
}

function ird_show_test_data(frm) {
	frappe
		.xcall("nepal_compliance.setup.install.check_test_data_status", { docname: frm.doc.name })
		.then(({ masters_created, transactions_created }) => {
			frm.dashboard.add_indicator(
				masters_created ? __("Test Masters: Created") : __("Test Masters: Not Created"),
				masters_created ? "green" : "gray"
			);
			frm.dashboard.add_indicator(
				transactions_created ? __("Test Invoices: Created") : __("Test Invoices: Not Created"),
				transactions_created ? "green" : "gray"
			);

			if (!masters_created) {
				frm.add_custom_button(__("Generate Test Masters"), () =>
					ird_confirm_company(frm, () =>
						ird_call(frm, "nepal_compliance.setup.install.generate_test_masters", __("Generating Test Masters..."))
					)
				);
			} else if (!transactions_created) {
				frm.add_custom_button(__("Generate Test Invoices"), () =>
					ird_confirm_company(frm, () =>
						ird_call(
							frm,
							"nepal_compliance.setup.install.generate_test_transactions",
							__("Generating Test Invoices...")
						)
					)
				);
			}

			if (masters_created || transactions_created) {
				frm.add_custom_button(
					__("Clear Test Data"),
					() =>
						frappe.confirm(
							__("Delete the records listed as created in the Test Data Log?"),
							() =>
								ird_call(frm, "nepal_compliance.setup.uninstall.clear_test_data", __("Clearing Test Data..."))
						),
					__("Actions")
				);
			}
		});
}

function ird_confirm_company(frm, proceed) {
	if (!frm.doc.company || frm.doc.company === "Test Pvt Ltd") return proceed();
	frappe.warn(
		__("Use {0} for test data?", [frm.doc.company]),
		__(
			"Test invoices take numbers from {0}'s invoice series. Clearing them later leaves gaps in that numbering, which IRD registers report. Leave Company empty to use Test Pvt Ltd instead.",
			[frappe.utils.escape_html(frm.doc.company)]
		),
		proceed,
		__("Use {0}", [frappe.utils.escape_html(frm.doc.company)])
	);
}

function ird_render_log(frm) {
	const wrapper = frm.fields_dict.test_data_log_html.$wrapper;
	let entries = [];
	try {
		entries = JSON.parse(frm.doc.test_data_log || "[]");
	} catch (e) {
		entries = [];
	}
	if (!entries.length) {
		wrapper.html(`<p class="text-muted small">${__("Nothing created or deleted yet.")}</p>`);
		return;
	}
	const esc = frappe.utils.escape_html;
	const colors = { Created: "green", Deleted: "red", Updated: "blue", Skipped: "orange" };
	const rows = entries
		.slice()
		.reverse()
		.map(
			(e) => `
				<tr>
					<td class="text-muted text-nowrap">${esc(frappe.datetime.str_to_user(e.time))}</td>
					<td><span class="indicator-pill ${colors[e.action] || "gray"}">${esc(__(e.action))}</span></td>
					<td>${esc(__(e.doctype))}</td>
					<td>${
						e.action === "Deleted"
							? esc(e.name)
							: `<a href="/app/${frappe.router.slug(e.doctype)}/${encodeURIComponent(e.name)}">${esc(e.name)}</a>`
					}</td>
					<td class="text-muted">${esc(e.note || "")}</td>
				</tr>`
		)
		.join("");
	wrapper.html(`
		<table class="table table-hover small">
			<thead><tr><th>${__("Time")}</th><th>${__("Action")}</th><th>${__("Type")}</th><th>${__("Record")}</th><th>${__("Note")}</th></tr></thead>
			<tbody>${rows}</tbody>
		</table>
	`);
}

function ird_render_documents(frm) {
	const wrapper = frm.fields_dict.list_of_required_documents_for_ird_approval.$wrapper;
	const documents = ird_required_documents();

	frappe.db
		.get_list("File", {
			filters: { attached_to_doctype: "IRD Certification", attached_to_name: frm.doc.name },
			fields: ["name", "file_name", "file_url", "attached_to_field"],
			order_by: "creation desc",
			limit: 0,
		})
		.then((files) => {
			const by_index = {};
			for (const file of files || []) {
				const match = /^checklist_(\d+)$/.exec(file.attached_to_field || "");
				if (match && !by_index[match[1]]) by_index[match[1]] = file;
			}
			const uploaded = documents.filter((_, i) => by_index[i]).length;
			const percent = Math.round((uploaded / documents.length) * 100);
			const esc = frappe.utils.escape_html;

			const rows = documents
				.map((label, i) => {
					const file = by_index[i];
					const status = file
						? `<a href="${esc(file.file_url)}" target="_blank" rel="noopener">${esc(file.file_name)}</a>`
						: `<span class="text-muted">${__("Not uploaded")}</span>`;
					return `
						<tr>
							<td class="text-muted">${i + 1}</td>
							<td>${file ? frappe.utils.icon("check", "sm") : ""} ${esc(label)}</td>
							<td class="ird-file">${status}</td>
							<td class="text-right">
								<button class="btn btn-xs btn-default ird-upload" data-index="${i}">
									${file ? __("Replace") : __("Upload")}
								</button>
							</td>
						</tr>`;
				})
				.join("");

			wrapper.html(`
				<div class="ird-documents">
					<div class="ird-progress">
						<span>${__("{0} of {1} documents uploaded", [uploaded, documents.length])}</span>
						<div class="progress"><div class="progress-bar" style="width:${percent}%"></div></div>
					</div>
					<table class="table table-hover">
						<thead><tr>
							<th style="width:40px">#</th><th>${__("Document")}</th><th>${__("File")}</th><th></th>
						</tr></thead>
						<tbody>${rows}</tbody>
					</table>
					<div class="ird-downloads">
						<button class="btn btn-sm btn-default ird-zip" ${uploaded ? "" : "disabled"}>${__("Download All (ZIP)")}</button>
						<button class="btn btn-sm btn-default ird-pdf" ${uploaded ? "" : "disabled"}>${__("Download as One PDF")}</button>
					</div>
				</div>
				<style>
					.ird-documents .ird-progress { align-items: center; display: flex; gap: var(--padding-md); margin-bottom: var(--padding-md); color: var(--text-muted); font-size: var(--text-sm); }
					.ird-documents .ird-progress .progress { flex: 1; height: 6px; margin: 0; }
					.ird-documents .table { font-size: var(--text-sm); margin-bottom: var(--padding-md); }
					.ird-documents .table td { vertical-align: middle; }
					.ird-documents .ird-file { max-width: 220px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
					.ird-documents .ird-downloads { display: flex; gap: var(--padding-sm); }
				</style>
			`);

			wrapper.off("click").on("click", ".ird-upload", function () {
				ird_upload(frm, $(this).data("index"));
			});
			wrapper.find(".ird-zip").on("click", () => ird_download(frm, "download_all_ird_files_stream"));
			wrapper.find(".ird-pdf").on("click", () => ird_download(frm, "generate_combined_ird_pdf_stream"));
		});
}

function ird_upload(frm, index) {
	new frappe.ui.FileUploader({
		doctype: "IRD Certification",
		docname: frm.doc.name,
		folder: "Home/Attachments",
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
					attached_to_doctype: "IRD Certification",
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
			ird_render_documents(frm);
		},
	});
}

function ird_download(frm, method) {
	const url = frappe.urllib.get_full_url(
		`/api/method/nepal_compliance.nepal_compliance.doctype.ird_certification.ird_certification.${method}?docname=${encodeURIComponent(frm.doc.name)}`
	);
	frappe.show_alert({ message: __("Preparing your file..."), indicator: "blue" });
	fetch(url, { credentials: "include" })
		.then(async (response) => {
			if (!response.ok) throw new Error(response.statusText);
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
