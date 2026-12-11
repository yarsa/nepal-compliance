function getPayrollFrequency(frm) {
    return (frm.doc.payroll_frequency || "").toLowerCase();
}

function shouldUseBsEndDate(frm) {
    const use_ad_date =
        (frappe.boot?.use_ad_date !== undefined)
            ? frappe.boot.use_ad_date
            : frappe.boot?.user?.use_ad_date ?? true;
    const frequency = getPayrollFrequency(frm);

    return (frequency === "monthly" || frequency === "") && (!!frm.doc.nepali_start_date || !use_ad_date);
}

function getBsStartIso(frm) {
    if (frm.doc.nepali_start_date) {
        const parsed = NepaliDateLib?.parse?.(frm.doc.nepali_start_date, "BS");
        if (parsed?.year !== undefined) {
            return `${parsed.year}-${String(parsed.monthIndex + 1).padStart(2, "0")}-${String(parsed.day).padStart(2, "0")}`;
        }
    }

    if (frm.doc.start_date) {
        return NepaliFunctions.AD2BS(frm.doc.start_date, false);
    }

    return null;
}

function computeMonthlyEndDate(frm) {
    const bsIso = getBsStartIso(frm);
    if (!bsIso) {
        return null;
    }

    const parts = bsIso.split("-").map(Number);
    if (parts.length !== 3 || parts.some(Number.isNaN)) {
        return null;
    }

    const [by, bm] = parts;
    const monthIndex = bm - 1;
    const daysInMonth =
        typeof NepaliDateLib?.getDaysInMonth === "function"
            ? NepaliDateLib.getDaysInMonth(by, monthIndex)
            : typeof NepaliDateLib?.getMonthLength === "function"
                ? NepaliDateLib.getMonthLength(by, monthIndex)
                : null;

    if (!daysInMonth) {
        return null;
    }

    const adDate = NepaliDateLib.bsToAd(by, monthIndex, daysInMonth);
    if (!(adDate instanceof Date) || isNaN(adDate.getTime())) {
        return null;
    }

    return `${adDate.getUTCFullYear()}-${String(adDate.getUTCMonth() + 1).padStart(2, "0")}-${String(adDate.getUTCDate()).padStart(2, "0")}`;
}

const BS_PAYROLL_MONTHS = [
    "Baishakh (बैशाख)",
    "Jestha (जेष्ठ)",
    "Ashadh (आषाढ)",
    "Shrawan (श्रावण)",
    "Bhadra (भाद्र)",
    "Ashwin (आश्विन)",
    "Kartik (कार्तिक)",
    "Mangsir (मंसिर)",
    "Poush (पौष)",
    "Magh (माघ)",
    "Falgun (फाल्गुन)",
    "Chaitra (चैत्र)",
];

function toIso(date) {
    return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, "0")}-${String(date.getUTCDate()).padStart(2, "0")}`;
}

function todayBs() {
    return NepaliDateLib.adToBs(new Date(`${frappe.datetime.get_today()}T00:00:00Z`));
}

// the latest occurrence of the month that has started, so Chaitra in Baishakh is last year's
function bsMonthRange(frm) {
    const monthIndex = BS_PAYROLL_MONTHS.indexOf(frm.doc.nepali_payroll_month);
    if (monthIndex < 0 || typeof NepaliDateLib === "undefined") {
        return null;
    }
    try {
        const today = todayBs();
        const year = monthIndex > today.monthIndex ? today.year - 1 : today.year;
        const days = NepaliDateLib.getDaysInMonth(year, monthIndex);
        return {
            start: toIso(NepaliDateLib.bsToAd(year, monthIndex, 1)),
            end: toIso(NepaliDateLib.bsToAd(year, monthIndex, days)),
        };
    } catch (e) {
        return null;
    }
}

function setDefaultBsMonth(frm) {
    if (frm.doc.docstatus !== 0 || getPayrollFrequency(frm) !== "monthly" || frm.doc.nepali_payroll_month) {
        return;
    }
    if (frappe.boot?.use_ad_date) {
        return;
    }
    frm._nc_month_applying = true;
    frm.set_value("nepali_payroll_month", BS_PAYROLL_MONTHS[todayBs().monthIndex]).then(() => applyBsMonth(frm));
}

// HRMS fetches its own end date when the start date changes, so the end date is set once that call returns
function applyBsMonth(frm) {
    const range = bsMonthRange(frm);
    if (!range) {
        return;
    }
    const month = frm.doc.nepali_payroll_month;
    frm._nc_month_applying = true;
    frm.set_value("start_date", range.start).then(() => {
        frappe.after_ajax(() => {
            frm.set_value({
                start_date: range.start,
                end_date: range.end,
                nepali_start_date: NepaliFunctions.AD2BS(range.start),
                nepali_end_date: NepaliFunctions.AD2BS(range.end),
            }).then(() => {
                frm._nc_month_applying = false;
                // a month picked while this one was applying wins
                if (frm.doc.nepali_payroll_month && frm.doc.nepali_payroll_month !== month) {
                    applyBsMonth(frm);
                }
            });
        });
    });
}

// a hand-edited date no longer covers the whole month, so the month is cleared
function clearBsMonthIfChanged(frm, field) {
    if (frm._nc_month_applying || !frm.doc.nepali_payroll_month) {
        return;
    }
    const range = bsMonthRange(frm);
    const value = field === "start_date" ? range?.start : range?.end;
    if (frm.doc[field] !== value) {
        frm.set_value("nepali_payroll_month", "");
    }
}

frappe.ui.form.on("Payroll Entry", {
    onload(frm) {
        if (!frm.is_new()) {
            return;
        }
        if (!frm.doc.payroll_frequency && !frm.doc.salary_slip_based_on_timesheet) {
            frm.set_value("payroll_frequency", "Monthly");
        } else {
            frappe.after_ajax(() => setDefaultBsMonth(frm));
        }
    },

    refresh(frm) {
        frm.set_df_property("nepali_start_date", "hidden", 1);
        frm.set_df_property("nepali_end_date", "hidden", 1);
    },

    payroll_frequency(frm) {
        if (getPayrollFrequency(frm) !== "monthly") {
            frm.set_value("nepali_payroll_month", "");
            return;
        }
        frappe.after_ajax(() => setDefaultBsMonth(frm));
    },

    nepali_payroll_month(frm) {
        if (!frm._nc_month_applying) applyBsMonth(frm);
    },

    set_end_date(frm) {
        if (frm._nc_month_applying) {
            return;
        }
        if (shouldUseBsEndDate(frm)) {
            const adIso = computeMonthlyEndDate(frm);
            if (adIso) {
                frm.set_value("end_date", adIso);
                frm.set_value("nepali_end_date", NepaliFunctions.AD2BS(adIso));
                frm.refresh_field("end_date");
                frm.refresh_field("nepali_end_date");
                return;
            }
        }

        frappe.call({
            method: "hrms.payroll.doctype.payroll_entry.payroll_entry.get_end_date",
            args: {
                frequency: frm.doc.payroll_frequency,
                start_date: frm.doc.start_date,
            },
            callback(r) {
                if (r.message) {
                    frm.set_value("end_date", r.message.end_date);
                }
            },
        });
    },

    start_date(frm) {
        clearBsMonthIfChanged(frm, "start_date");
        if (frm.doc.start_date) {
            const nepaliStartDate = NepaliFunctions.AD2BS(frm.doc.start_date);
            frappe.model.set_value(frm.doctype, frm.docname, "nepali_start_date", nepaliStartDate);
            frm.refresh_field("nepali_start_date");
        }

        frm.trigger("set_end_date");
    },

    end_date(frm) {
        clearBsMonthIfChanged(frm, "end_date");
        if (frm.doc.end_date) {
            const nepaliEndDate = NepaliFunctions.AD2BS(frm.doc.end_date);
            frappe.model.set_value(frm.doctype, frm.docname, "nepali_end_date", nepaliEndDate);
            frm.refresh_field("nepali_end_date");
        }
    },

    nepali_start_date(frm) {
        if (frm.doc.nepali_start_date) {
            const startDate = NepaliFunctions.BS2AD(frm.doc.nepali_start_date);
            frappe.model.set_value(frm.doctype, frm.docname, "start_date", startDate);
            frm.refresh_field("start_date");
            frm.trigger("set_end_date");
        }
    },

    nepali_end_date(frm) {
        if (frm.doc.nepali_end_date) {
            const endDate = NepaliFunctions.BS2AD(frm.doc.nepali_end_date);
            frappe.model.set_value(frm.doctype, frm.docname, "end_date", endDate);
            frm.refresh_field("end_date");
        }
    },
});