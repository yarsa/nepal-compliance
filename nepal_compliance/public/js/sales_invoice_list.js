// Bulk download: merge the attached Tax Invoice and/or Invoice copies of the
// selected invoices into one PDF, to print or file a batch at once.
const INVOICE_COPY_FIELDS = {
	tax_invoice: ["tax_invoice_attachment"],
	invoice: ["invoice_attachment"],
	both: ["tax_invoice_attachment", "invoice_attachment"],
};

// Wraps any onload set before this file, once even if the list script runs again.
const sales_invoice_list = (frappe.listview_settings["Sales Invoice"] ||= {});
if (!sales_invoice_list.nc_invoice_download) {
	sales_invoice_list.nc_invoice_download = true;
	const previous_onload = sales_invoice_list.onload;
	sales_invoice_list.onload = function (listview) {
		previous_onload?.call(this, listview);
		listview.page.add_actions_menu_item(
			__("Download Attached Invoices"),
			() => open_invoice_download(listview),
			false
		);
	};
}

function open_invoice_download(listview) {
	const names = listview.get_checked_items(true);
	const dialog = new frappe.ui.Dialog({
		title: __("Download Attached Invoices"),
		fields: [
			{
				fieldname: "copies",
				fieldtype: "Select",
				label: __("Copies"),
				reqd: 1,
				default: "both",
				options: [
					{ value: "tax_invoice", label: __("Tax Invoice (customer copy)") },
					{ value: "invoice", label: __("Invoice (company copy)") },
					{ value: "both", label: __("Both: all tax invoices, then all invoices") },
				],
			},
		],
		primary_action_label: __("Download"),
		async primary_action({ copies }) {
			const fields = INVOICE_COPY_FIELDS[copies];
			const rows = await frappe.db.get_list("Sales Invoice", {
				filters: { name: ["in", names] },
				fields: ["name", "is_return", ...fields],
				limit: names.length,
			});
			// A credit note has only a Tax Invoice copy, so it never misses an Invoice copy.
			const needed = (row) => (row.is_return ? fields.filter((field) => field !== "invoice_attachment") : fields);
			const missing = rows.filter((row) => needed(row).some((field) => !row[field])).map((row) => row.name);
			const download = () => {
				dialog.hide();
				download_invoice_copies(names, copies);
			};
			if (!missing.length) {
				download();
			} else if (!rows.some((row) => fields.some((field) => row[field]))) {
				frappe.msgprint(__("None of the selected invoices has that copy attached."));
			} else {
				frappe.confirm(
					__("{0} of {1} invoices are missing an attached copy, which is left out: {2}. Download the rest?", [
						missing.length,
						rows.length,
						missing.map((name) => frappe.utils.escape_html(name)).join(", "),
					]),
					download
				);
			}
		},
	});
	dialog.show();
}

// not open_url_post, which would leave the list for an error page
async function download_invoice_copies(names, copies) {
	frappe.show_alert({ message: __("Preparing your file..."), indicator: "blue" });
	try {
		const response = await fetch("/api/method/nepal_compliance.invoice_download.download_attached_invoices", {
			method: "POST",
			headers: { "X-Frappe-CSRF-Token": frappe.csrf_token, Accept: "application/json" },
			body: new URLSearchParams({ names: JSON.stringify(names), copies }),
		});
		if (!response.ok) {
			const { _server_messages } = await response.json().catch(() => ({}));
			if (_server_messages) return frappe.msgprint(JSON.parse(_server_messages));
			throw new Error(response.statusText);
		}
		const link = document.createElement("a");
		link.href = URL.createObjectURL(await response.blob());
		link.download = `sales-invoices-${copies.replace("_", "-")}.pdf`;
		link.click();
		URL.revokeObjectURL(link.href);
	} catch (error) {
		console.error("Download error:", error);
		frappe.msgprint(__("Could not download the file. Please try again."));
	}
}
