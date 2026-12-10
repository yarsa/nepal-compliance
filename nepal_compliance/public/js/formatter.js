(function waitForBoot() {
    if (typeof frappe === "undefined" || !frappe.boot || typeof NepaliFunctions === "undefined") {
        return setTimeout(waitForBoot, 200);
    }

    const core = {
        Date: frappe.form.formatters.Date,
        Datetime: frappe.form.formatters.Datetime,
    };

    // callers that pass no doc (chart labels, filter pills) need plain text
    function withSecondary(primary, secondary, options, doc) {
        if (!doc || options?.only_value || options?.for_print) return primary;
        // read-only fields have room; list and report cells show it on hover
        if (options?.inline) {
            return `${primary} <span class="text-muted small nc-secondary-date">${secondary}</span>`;
        }
        return `<span class="nc-date" title="${frappe.utils.escape_html(secondary)}">${primary}</span>`;
    }

    function show(ad, bs, options, doc) {
        if (!bs) return ad;
        return frappe.boot.date_display === "AD Primary"
            ? withSecondary(ad, `${__("BS")} ${bs}`, options, doc)
            : withSecondary(bs, `${__("AD")} ${ad}`, options, doc);
    }

    frappe.form.formatters.Date = function (value, df, options, doc) {
        const ad = core.Date(value, df, options, doc);
        if (!value || typeof value !== "string" || frappe.boot.date_display === "AD Only") return ad;
        return show(ad, NepaliFunctions.AD2BS(value.slice(0, 10)), options, doc);
    };

    frappe.form.formatters.Datetime = function (value, df, options, doc) {
        const ad = core.Datetime(value, df, options, doc);
        if (!value || typeof value !== "string" || frappe.boot.date_display === "AD Only") return ad;
        const local = frappe.datetime.convert_to_user_tz(value, false);
        const bs = NepaliFunctions.AD2BS(local.format("YYYY-MM-DD"));
        const time = local.format(frappe.boot.sysdefaults.time_format || "HH:mm:ss");
        return show(ad, bs && `${bs} ${time}`, options, doc);
    };
})();
