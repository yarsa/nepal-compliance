frappe.ui.form.on("Sales Invoice", {
    onload(frm) {
        if (frm.is_new()) fetch_vat_number(frm, "Company", "supplier_vat_number");
    },
    validate(frm) {
        validate_field(frm);
    },
    customer(frm) {
        fetch_vat_number(frm, "Customer", "vat_number");
    },
    async refresh(frm) {
        for (const field of ["cbms_status", "cbms_response", "vat_number", "supplier_vat_number"]) {
            frm.set_df_property(field, "read_only", 1);
        }
        handle_send_email(frm, "Sales Invoice");
        sync_nepali_date(frm, "posting_date");
        attach_bs_picker(frm, "posting_date");
        use_company_print_format(frm);
        add_send_to_ird(frm);
        add_confirm_ird_status(frm);
        await apply_manual_invoice_settings(frm);
    },
    async company(frm) {
        fetch_vat_number(frm, "Company", "supplier_vat_number");
        // the switches are per company, so re-read them when it changes
        use_company_print_format(frm);
        await apply_manual_invoice_settings(frm);
    },
    posting_date(frm) {
        sync_nepali_date(frm, "posting_date");
    },
    nepali_date(frm) {
        sync_ad_date(frm, "posting_date");
    },
    on_submit(frm) {
        frappe.call({
            method: "nepal_compliance.cbms_api.post_sales_invoice_status",
            args: {
                doc_name: frm.doc.name
            },
            freeze: true,
            freeze_message: __("Checking CBMS configuration..."),
            callback: function(r) {
                if (!r.message) return;

                if (r.message.status === "configuration_error") {
                    frappe.msgprint({
                        title: __("CBMS Configuration Required"),
                        message: r.message.message || __("CBMS is not properly configured. Please check your settings."),
                        indicator: "red",
                        primary_action: {
                            label: __("Configure CBMS"),
                            action() {
                                frappe.set_route("Form", "CBMS Settings");
                            }
                        }
                    });
                }
                else if (r.message.status === "queued") {
                    frappe.show_alert({
                        message: r.message.message || __("Invoice queued for CBMS"),
                        indicator: "green"
                    });
                }
                else if (["disabled", "not_found", "not_listed"].includes(r.message.status)) {
                    // Silent skip (intended behavior)
                }
                else if (r.message.status === "error") {
                    frappe.msgprint({
                        title: __("CBMS Error"),
                        message: r.message.message || __("An error occurred while submitting to CBMS."),
                        indicator: "red"
                    });
                }
                else {
                    frappe.show_alert({
                        message: r.message.message || __("Unexpected response from CBMS"),
                        indicator: "orange"
                    });
                }
            },
            error: function(r) {
                console.error("CBMS submission error:", r);
                frappe.msgprint({
                    title: __("CBMS Error"),
                    message: __("Failed to submit invoice to CBMS. Please try again or contact support."),
                    indicator: "red"
                });
            }
        });
    }
});

function add_send_to_ird(frm) {
    if (!frm.doc.__onload?.cbms_can_send || !["", "Failed"].includes(frm.doc.cbms_status || "")) return;
    frm.add_custom_button(__("Send to IRD"), () => {
        const question = frm.doc.cbms_status
            ? __("Send {0} to IRD again? Fix the reason in CBMS Response first, or it fails the same way.", [frm.doc.name])
            : __("Send {0} to IRD? It was not sent from here before. Don't send it if IRD already has it from another system, because IRD can't remove a bill.", [frm.doc.name]);
        frappe.confirm(question, async () => {
            const { message } = await frappe.call({
                method: "nepal_compliance.cbms_api.post_sales_invoice_or_return_to_cbms",
                args: { doc_name: frm.doc.name },
                freeze: true,
            });
            if (message && message.status !== "queued") {
                frappe.msgprint({ title: __("Not Sent to IRD"), message: message.message, indicator: "red" });
            }
            frm.reload_doc();
        });
    });
}

function add_confirm_ird_status(frm) {
    if (!frm.doc.__onload?.cbms_unclear || frm.doc.cbms_status !== "Failed") return;
    frm.add_custom_button(__("Confirm IRD Status"), () => {
        const confirm = (ird_has_it) => {
            dialog.hide();
            frappe.call({
                method: "nepal_compliance.cbms_api.confirm_ird_status",
                args: { invoice_name: frm.doc.name, ird_has_it },
                freeze: true,
            }).then(() => frm.reload_doc());
        };
        const dialog = new frappe.ui.Dialog({
            title: __("Does IRD have {0}?", [frm.doc.name]),
            fields: [{
                fieldtype: "HTML",
                options: `<p>${__("IRD gave no clear answer when this was sent. Look for it in the taxpayer portal first.")}</p>
                    <ul>
                        <li>${__("<b>IRD has it</b>: it is marked as sent and can no longer be cancelled.")}</li>
                        <li>${__("<b>IRD doesn't have it</b>: you can send it again with Send to IRD, or cancel it.")}</li>
                    </ul>`,
            }],
            primary_action_label: __("IRD Has It"),
            primary_action: () => confirm(1),
            secondary_action_label: __("IRD Doesn't Have It"),
            secondary_action: () => confirm(0),
        });
        dialog.show();
    });
}

// Keep the BS "Nepali Date" field in sync with the AD date field both ways.
function sync_nepali_date(frm, ad_field) {
    if (typeof NepaliFunctions === "undefined") return;
    const ad_value = frm.doc[ad_field];
    if (!ad_value) return;

    const bs = NepaliFunctions.AD2BS(ad_value);
    if (bs && frm.doc.nepali_date !== bs) {
        frm.set_value("nepali_date", bs);
    }
}

function sync_ad_date(frm, ad_field) {
    if (typeof NepaliFunctions === "undefined") return;
    if (!frm.doc.nepali_date) return;

    const ad = NepaliFunctions.BS2AD(frm.doc.nepali_date);
    if (ad && frm.doc[ad_field] !== ad) {
        frm.set_value(ad_field, ad);
    }
}

// Open a BS calendar popover when the user clicks the "Nepali Date" field,
// so it can be set manually with a picker (not just typed).
function attach_bs_picker(frm, ad_field) {
    if (typeof NepaliCalendarLib === "undefined" || typeof NepaliFunctions === "undefined") return;

    const field = frm.get_field("nepali_date");
    if (!field || !field.$input) return;
    NepaliCalendarLib.bind(field.$input[0], () => open_bs_popover(frm, field, ad_field));
}

function open_bs_popover(frm, field, ad_field) {
    let selectedBS;
    if (frm.doc.nepali_date) {
        const ad = NepaliFunctions.BS2AD(frm.doc.nepali_date);
        if (ad) selectedBS = NepaliFunctions.AD2BS(ad, false);
    } else if (frm.doc[ad_field]) {
        selectedBS = NepaliFunctions.AD2BS(frm.doc[ad_field], false);
    }

    const popover = NepaliCalendarLib.open(field.$input[0], {
        selectedDateBS: selectedBS,
        onSelect: (selected) => {
            const adDate = NepaliCalendarLib.toADString(selected);
            frm.set_value(ad_field, adDate);
            frm.set_value("nepali_date", NepaliFunctions.AD2BS(adDate, true));
            popover.close();
        }
    });
}

// Hand bill support: Manual Invoice No and the hand bill attachment are only shown when
// the invoice's company allows manual numbers (an existing attachment stays visible). The
// attachment is flagged visually while being enforced server-side at submit, so drafts
// stay saveable without it.
async function apply_manual_invoice_settings(frm) {
    if (!frm.doc.company) {
        frm.toggle_display("manual_invoice_no", false);
        frm.toggle_display("attach_sales_invoice", !!frm.doc.attach_sales_invoice);
        return;
    }
    const response = await frappe.call({
        method: "nepal_compliance.utils.get_sales_invoice_requirements",
        args: { company: frm.doc.company },
    });
    const requirements = response.message || {};
    const allowed = !!cint(requirements.manual_number);
    if (!allowed && frm.is_new() && frm.doc.manual_invoice_no) {
        // otherwise the value survives a company change with no visible field
        // to clear it, and the server rejects the draft on save
        frm.set_value("manual_invoice_no", null);
    }
    frm.toggle_display("manual_invoice_no", allowed);
    frm.toggle_display("attach_sales_invoice", allowed || !!frm.doc.attach_sales_invoice);
    frm.get_field("attach_sales_invoice")
        ?.$wrapper.find(".control-label")
        .toggleClass("reqd", !!cint(requirements.attachment));
}

// A company can have its own Sales Invoice print format (Nepal Compliance Settings >
// Printing). Print opens on the doctype's default format, unless the print view still
// holds one picked for an earlier invoice, so that pick is cleared before printing.
function use_company_print_format(frm) {
    const formats = frappe.boot.nepal_compliance?.sales_invoice_print_formats || {};
    if (frm.meta.nc_default_print_format === undefined) {
        frm.meta.nc_default_print_format = frm.meta.default_print_format || "";
    }
    frm.meta.default_print_format = formats[frm.doc.company] || frm.meta.nc_default_print_format;
    if (!frm.nc_print_doc) {
        frm.nc_print_doc = frm.print_doc.bind(frm);
        frm.print_doc = () => {
            use_company_print_format(frm);
            $('[data-page-route="print"] input[data-fieldname="print_format"]').val("");
            frm.nc_print_doc();
        };
    }
}
