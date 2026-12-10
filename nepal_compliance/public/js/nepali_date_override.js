function getUserDateFormat() {
    return frappe?.boot?.nepal_compliance?.date_format || "YYYY-MM-DD";
}

function formatDate(y, m, d, format) {
    const map = {
        YYYY: y,
        MMMM: NepaliDateLib.MONTH_NAMES_EN_BS[m - 1],
        MM: String(m).padStart(2, "0"),
        M: m,
        DD: String(d).padStart(2, "0"),
        D: d
    };

    return format.replace(/YYYY|MMMM|MM|DD|M|D/g, k => map[k]);
}

// common spellings people type besides the names the picker shows
const BS_MONTH_ALIASES = {
    baisakh: 1, baishak: 1, jeth: 2, asar: 3, ashad: 3, asadh: 3, saun: 4, shrawan: 4, sawan: 4,
    bhadau: 5, bhadra: 5, asoj: 6, ashoj: 6, kartik: 7, kattik: 7, mangsir: 8, poush: 9, push: 9,
    magh: 10, falgun: 11, phagun: 11, fagun: 11, chait: 12, chaitra: 12,
};

function bsMonthFromName(str) {
    const word = (str.match(/[A-Za-z]+/) || [""])[0].toLowerCase();
    const index = NepaliDateLib.MONTH_NAMES_EN_BS.findIndex(name => name.toLowerCase() === word);
    return index >= 0 ? index + 1 : BS_MONTH_ALIASES[word];
}

function parseUserDate(str, format) {
    if (!str) return null;

    const fmt = format.match(/YYYY|MMMM|MM|DD|M|D/g);
    if (!fmt) return null;
    const numeric = fmt.filter(f => f !== "MMMM");
    const nums = str.match(/\d+/g);

    if (!nums || nums.length !== numeric.length) return null;

    let y, m, d;
    numeric.forEach((f, i) => {
        if (f === "YYYY") y = Number(nums[i]);
        if (f === "MM" || f === "M") m = Number(nums[i]);
        if (f === "DD" || f === "D") d = Number(nums[i]);
    });
    if (fmt.includes("MMMM")) m = bsMonthFromName(str);

    if (![y, m, d].every(Number.isFinite)) return null;
    return { y, m, d };
}

window.NepaliFunctions = {
    AD2BS(adString, forDisplay = true) {
        if (!adString || typeof adString !== "string") return null;

        const [y, m, d] = adString.split("-").map(Number);
        if (![y, m, d].every(Number.isFinite)) return null;

        const date = new Date(Date.UTC(y, m - 1, d));
        if (isNaN(date.getTime())) return null;

        const bs = NepaliDateLib.adToBs(date);
        // outside the calendar table adToBs returns an out-of-range day instead of throwing
        if (!bs?.year || bs.day < 1 || bs.day > NepaliDateLib.getDaysInMonth(bs.year, bs.monthIndex)) return null;

        const isoBS = `${bs.year}-${String(bs.monthIndex + 1).padStart(2, "0")}-${String(bs.day).padStart(2, "0")}`;

        if (forDisplay) {
            return formatDate(bs.year, bs.monthIndex + 1, bs.day, getUserDateFormat());
        } else {
            return isoBS;
        }
    },

    BS2AD(bsString) {
        // typed YYYY-MM-DD still works when the display format uses month names
        const parsed = parseUserDate(bsString, getUserDateFormat()) || parseUserDate(bsString, "YYYY-MM-DD");
        if (!parsed) return null;

        const { y, m, d } = parsed;
        const ad = NepaliDateLib.bsToAd(y, m - 1, d);
        if (!(ad instanceof Date) || isNaN(ad.getTime())) return null;

        return `${ad.getUTCFullYear()}-${String(ad.getUTCMonth() + 1).padStart(2, "0")}-${String(ad.getUTCDate()).padStart(2, "0")}`;
    },

    getToday() {
        const bs = NepaliDateLib.adToBs(new Date());
        return formatDate(bs.year, bs.monthIndex + 1, bs.day, getUserDateFormat());
    }
};

function override_with_nepali_date_picker(use_ad_date) {
    // AD Only keeps Frappe's own date controls
    if (use_ad_date) return;
    extend_with_bs_date_picker();
    extend_with_bs_date_range_picker();
}

// BS/AD switch for date fields; stored value is always AD
const NCCalendar = {
    controls: new Set(),

    get type() {
        return NepaliCalendarLib?.getCalendarType?.() === "AD" ? "AD" : "BS";
    },

    set(type) {
        NepaliCalendarLib?.setCalendarType?.(type);
        const display = type === "AD" ? "AD Primary" : "BS Primary";
        if (frappe.boot.date_display !== display) {
            frappe.boot.date_display = display;
            frappe.xcall("nepal_compliance.nepali_date_utils.date_display.set_date_display", { value: display });
        }
        for (const control of NCCalendar.controls) {
            if (!control.$wrapper || !document.body.contains(control.$wrapper[0])) {
                NCCalendar.controls.delete(control);
                continue;
            }
            control.nc_refresh_display();
        }
    },

    toDisplay(valueAD) {
        if (!valueAD) return "";
        if (NCCalendar.type === "AD") return frappe.datetime.str_to_user(valueAD);
        // outside the BS calendar the date can only be shown in AD
        return NepaliFunctions.AD2BS(valueAD) || frappe.datetime.str_to_user(valueAD);
    },

    equivalentText(valueAD) {
        if (!valueAD) return "";
        return NCCalendar.type === "AD"
            ? `BS Date: ${NepaliFunctions.AD2BS(valueAD)}`
            : `AD Date: ${frappe.datetime.str_to_user(valueAD)}`;
    },

    parse(value) {
        if (!value) return value;
        return NCCalendar.type === "AD"
            ? frappe.datetime.user_to_str(value, false)
            : NepaliFunctions.BS2AD(value);
    },
};

// BS/AD toggle for Date and DateRange controls
const NCCalendarSwitch = {
    make_calendar_switch() {
        const $controlInput = this.$input.parent();
        if ($controlInput.find(".nc-calendar-switch").length) return;

        this.$input.addClass("has-nc-calendar-switch");
        const $switch = $(`
            <button type="button" class="nc-calendar-switch">
                <span class="nc-calendar-option" data-calendar="BS" aria-hidden="true">BS</span>
                <span class="nc-calendar-option" data-calendar="AD" aria-hidden="true">AD</span>
            </button>
        `).appendTo($controlInput);
        this.$calendar_switch = $switch;
        this.align_calendar_switch();
        this.$input.on("focus", () => this.align_calendar_switch());
        this.$wrapper.on("mouseenter", () => this.align_calendar_switch());

        let reopen = false;
        $switch.on("mousedown", (e) => {
            // before the outside-click handler closes the popover
            reopen = this.nc_popover_is_open();
            e.preventDefault();
        });
        $switch.on("click", async (e) => {
            e.preventDefault();
            e.stopPropagation();
            // Enter/Space fire click without mousedown, with the popover still open
            const wasOpen = reopen || this.nc_popover_is_open();
            reopen = false;
            await this.nc_commit_typed_input();
            NCCalendar.set(NCCalendar.type === "AD" ? "BS" : "AD");
            if (wasOpen) this.nc_reopen_popover();
        });
        this.update_calendar_switch();
    },

    // Frappe commits typed text on "change" (blur), which the switch skips.
    // Commit it with the current calendar before switching, like a blur would.
    nc_commit_typed_input() {
        if (!this.$input?.length) return Promise.resolve();
        const typed = this.$input.val() || "";
        if (typed === this.nc_display_text()) return Promise.resolve();
        if (this.change) {
            this.$input.trigger("change");
            return Promise.resolve();
        }
        return Promise.resolve(this.parse_validate_and_set_in_model(typed)).catch((err) =>
            console.error("Could not commit typed date", err)
        );
    },

    // keep the icon inside the input (filters have padded columns)
    align_calendar_switch() {
        const $sw = this.$calendar_switch;
        const input = this.$input?.[0];
        if (!$sw || !input) return;
        const parent = input.parentElement;
        const right = parent.clientWidth - (input.offsetLeft + input.offsetWidth);
        if (input.offsetWidth) {
            $sw.css({
                right: Math.max(right, 0) + 4 + "px",
                top: input.offsetTop + input.offsetHeight / 2 + "px",
            });
        } else {
            // not visible yet
            const pad = parseFloat(getComputedStyle(parent).paddingRight) || 0;
            $sw.css({ right: pad + 4 + "px" });
        }
    },

    update_calendar_switch() {
        const next = NCCalendar.type === "AD" ? "BS" : "AD";
        const label = __("Switch to {0} date", [next]);
        const $sw = this.$wrapper.find(".nc-calendar-switch").attr({
            title: label,
            "aria-label": __("Showing {0} dates. Switch to {1} date", [NCCalendar.type, next]),
        });
        $sw.find(".nc-calendar-option").each((_, el) => {
            el.classList.toggle("active", el.dataset.calendar === NCCalendar.type);
        });
    },
};

function extend_with_bs_date_picker() {
    const originalRefresh = frappe.ui.form.ControlDate.prototype.refresh;

    frappe.ui.form.ControlDate = class extends frappe.ui.form.ControlDate {

        make_input() {
            super.make_input();

            if (this.datepicker) {
                this.datepicker.destroy();
                this.datepicker = null;
            }

            this.$wrapper.find(".datepicker-icon").remove();

            if (this.$input) {
                this.$input.attr("type", "text");
                NepaliCalendarLib.bind(this.$input[0], () => this.open_popover());
                this.make_calendar_switch();
            }
            NCCalendar.controls.add(this);
        }

        nc_popover_is_open() {
            return !!this._nc_popover?.isOpen;
        }

        nc_reopen_popover() {
            this._nc_popover?.close();
            this.open_popover();
        }

        // saved AD value; get_value() re-parses the screen text
        nc_model_value() {
            const fieldname = this.df?.fieldname;
            if (this.doc && fieldname && fieldname in this.doc) return this.doc[fieldname];
            return this.value;
        }

        // read-only date text follows the switch too
        set_disp_area(value) {
            // read-only fields never call make_input()
            NCCalendar.controls.add(this);
            super.set_disp_area(value);
            const valueAD = value || this.nc_model_value();
            if (!this.disp_area || !valueAD) return;
            try {
                $(this.disp_area).text(NCCalendar.toDisplay(valueAD));
            } catch (err) {
                console.error("Read-only date display failed", err);
            }
        }

        nc_display_text() {
            const valueAD = this.nc_model_value();
            return valueAD ? NCCalendar.toDisplay(valueAD) || "" : "";
        }

        nc_refresh_display() {
            const valueAD = this.nc_model_value();
            this.update_calendar_switch();
            if (this.disp_area && valueAD) this.set_disp_area(valueAD);
            if (!valueAD) {
                this.safe_set_input("");
                this.show_equivalent_date("");
                return;
            }
            this.safe_set_input(NCCalendar.toDisplay(valueAD));
            this.show_equivalent_date(NCCalendar.equivalentText(valueAD));
        }

        safe_set_input(value) {
            if (this.$input && this.$input.length) {
                this.$input.val(value);
            } else {
                const staticField = this.$wrapper.find(".static-input");
                if (staticField.length) staticField.text(value);
            }
        }

        refresh() {
            originalRefresh.call(this);

            this.update_calendar_switch?.();
            this.align_calendar_switch?.();
            const valueAD = this.get_value();
            if (!valueAD) return;

            try {
                this.safe_set_input(NCCalendar.toDisplay(valueAD));
                this.show_equivalent_date(NCCalendar.equivalentText(valueAD));
            } catch (err) {
                console.error("Refresh date display failed", err);
            }
        }

        open_popover() {
            if (!this.$input) return;
            const ad = this.nc_model_value();

            this._nc_popover = NepaliCalendarLib.open(this.$input[0], {
                selectedDateBS: ad ? NepaliFunctions.AD2BS(ad, false) : undefined,
                calendarType: NCCalendar.type,
                onSelect: (selected) => {
                    const adDate = NepaliCalendarLib.toADString(selected);
                    this.safe_set_input(NCCalendar.toDisplay(adDate));
                    this.set_model_value(adDate);
                    this.$input?.trigger("change");
                    this.show_equivalent_date(NCCalendar.equivalentText(adDate));
                    this._nc_popover?.close();
                }
            });
        }

        format_for_input(valueAD) {
            try {
                return NCCalendar.toDisplay(valueAD);
            } catch {
                return valueAD;
            }
        }

        set_formatted_input(valueAD) {
            try {
                this.safe_set_input(NCCalendar.toDisplay(valueAD));
                this.show_equivalent_date(NCCalendar.equivalentText(valueAD));
            } catch {
                this.safe_set_input(valueAD);
            }
        }

        parse(value) {
            // unchanged text keeps the saved date, including AD shown for dates outside the BS calendar
            const valueAD = this.nc_model_value();
            if (valueAD && value === NCCalendar.toDisplay(valueAD)) return valueAD;
            try {
                return NCCalendar.parse(value);
            } catch {
                return value;
            }
        }

        show_equivalent_date(text) {
            display_equivalent_date(this.$wrapper, text);
        }
    };
    Object.assign(frappe.ui.form.ControlDate.prototype, NCCalendarSwitch);
}

function extend_with_bs_date_range_picker() {
    const BaseDateRange = frappe.ui.form.ControlDateRange;

    frappe.ui.form.ControlDateRange = class extends BaseDateRange {
        make_input() {
            super.make_input();

            if (this.datepicker) {
                this.datepicker.destroy();
                this.datepicker = null;
            }

            this.$input
                .attr("type", "text")
                .off(".nepaliDateRange")
                .on("focusout.nepaliDateRange", (event) => {
                    if (this.nc_popover_is_open()) event.stopImmediatePropagation();
                });
            NepaliCalendarLib.bind(this.$input[0], () => this.open_nepali_range_popover());
            this.make_calendar_switch();
            NCCalendar.controls.add(this);
        }

        nc_popover_is_open() {
            return !!this._nc_popover?.isOpen;
        }

        nc_reopen_popover() {
            this._nc_popover?.close();
            this.open_nepali_range_popover();
        }

        nc_display_text() {
            const value = Array.isArray(this.value) ? this.value : null;
            return value ? this.format_for_input(value[0], value[1]) : "";
        }

        nc_refresh_display() {
            this.update_calendar_switch();
            const value = Array.isArray(this.value) ? this.value : null;
            this.$input?.val(value ? this.format_for_input(value[0], value[1]) : "");
        }

        open_nepali_range_popover() {
            if (!this.$input) return;
            const selected = [];
            // stored [from, to], not the screen text
            const current = this.value;

            const popover = NepaliCalendarLib.open(this.$input[0], {
                title: __("Select start date"),
                selectedDateAD: Array.isArray(current) ? current[0] : undefined,
                calendarType: NCCalendar.type,
                onSelect: (date) => {
                    selected.push(NepaliCalendarLib.toADString(date));
                    if (selected.length === 1) {
                        popover.setTitle(__("Select end date"));
                        popover.render({ selectedDateAD: selected[0] });
                        return;
                    }
                    const range = selected.sort();
                    Promise.resolve(this.set_value(range)).then(() => {
                        this.$input.trigger("change");
                    });
                    popover.close();
                },
            });
            if (popover) this._nc_popover = popover;
        }

        format_for_input(value1, value2) {
            if (!value1 || !value2) return "";
            const from = NCCalendar.toDisplay(value1);
            const to = NCCalendar.toDisplay(value2);
            return __("{0} to {1}", [from, to]);
        }

        parse(value) {
            if (value == null || typeof value === "object") return value;

            // month-name formats contain spaces and commas, so split on the "to" used by format_for_input
            const marker = __("{0} to {1}", ["\u0001", "\u0002"]);
            const separator = marker.slice(marker.indexOf("\u0001") + 1, marker.indexOf("\u0002"));
            let dates = value.split(separator).map(part => part.trim()).filter(Boolean);
            if (dates.length !== 2) {
                dates = value.match(/\d{1,4}[./-]\d{1,2}[./-]\d{1,4}/g) || [];
            }
            if (dates.length !== 2) return;

            try {
                const from = NCCalendar.parse(dates[0]);
                const to = NCCalendar.parse(dates[1]);
                return from && to ? [from, to].sort() : undefined;
            } catch {
                return undefined;
            }
        }
    };
    Object.assign(frappe.ui.form.ControlDateRange.prototype, NCCalendarSwitch);
}

function display_equivalent_date(wrapper, text) {
    const $target = wrapper.find('.static-input');
    const container = $target.length ? $target : wrapper;

    if (!text || text.includes("undefined") || text.includes("null")) {
        container.find('.equivalent-date').remove();
        return;
    }

    const $eq = container.find('.equivalent-date');
    if ($eq.length) {
        $eq.text(text);
    } else {
        container.append(`<div class="equivalent-date">${text}</div>`);
    }
}

// keep last: needs everything above to be defined
(function waitForFrappeReady() {
    if (
        typeof frappe === "undefined" ||
        !frappe.boot ||
        !frappe.ui?.form?.ControlDate ||
        !frappe.ui?.form?.ControlDateRange
    ) {
        return setTimeout(waitForFrappeReady, 200);
    }

    if (window._date_picker_overridden) return;
    window._date_picker_overridden = true;

    const use_ad_date =
        (frappe.boot?.use_ad_date !== undefined)
            ? frappe.boot.use_ad_date
            : frappe.boot?.user?.use_ad_date ?? true;

    NepaliCalendarLib?.setCalendarType?.(frappe.boot?.date_display === "AD Primary" ? "AD" : "BS");
    override_with_nepali_date_picker(use_ad_date);
})();
