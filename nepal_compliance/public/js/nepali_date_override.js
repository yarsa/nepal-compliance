function getUserDateFormat() {
    return frappe?.boot?.nepal_compliance?.date_format || "YYYY-MM-DD";
}

function formatDate(y, m, d, format) {
    const map = {
        YYYY: y,
        MM: String(m).padStart(2, "0"),
        M: m,
        DD: String(d).padStart(2, "0"),
        D: d
    };

    return format.replace(/YYYY|MM|DD|M|D/g, k => map[k]);
}

function parseUserDate(str, format) {
    if (!str) return null;

    const nums = str.match(/\d+/g);
    const fmt = format.match(/YYYY|MM|DD|M|D/g);

    if (!nums || !fmt || nums.length !== fmt.length) return null;

    let y, m, d;
    fmt.forEach((f, i) => {
        if (f === "YYYY") y = Number(nums[i]);
        if (f === "MM" || f === "M") m = Number(nums[i]);
        if (f === "DD" || f === "D") d = Number(nums[i]);
    });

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
        if (!bs?.year) return null;

        const isoBS = `${bs.year}-${String(bs.monthIndex + 1).padStart(2, "0")}-${String(bs.day).padStart(2, "0")}`;

        if (forDisplay) {
            return formatDate(bs.year, bs.monthIndex + 1, bs.day, getUserDateFormat());
        } else {
            return isoBS;
        }
    },

    BS2AD(bsString) {
        const parsed = parseUserDate(bsString, getUserDateFormat());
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
    if (use_ad_date) {
        extend_with_ad_date_picker();
    } else {
        extend_with_bs_date_picker();
        extend_with_bs_date_range_picker();
    }
}

function extend_with_ad_date_picker() {
    const originalSetFormattedInput = frappe.ui.form.ControlDate.prototype.set_formatted_input;
    const originalRefresh = frappe.ui.form.ControlDate.prototype.refresh;

    frappe.ui.form.ControlDate = class extends frappe.ui.form.ControlDate {

        set_formatted_input(value) {
            originalSetFormattedInput.call(this, value);
            if (value) this.render_equivalent_date(value);
        }

        refresh() {
            originalRefresh.call(this);
            if (this.get_value()) this.render_equivalent_date(this.get_value());
        }

        render_equivalent_date(value) {
            try {
                const bs_date = NepaliFunctions.AD2BS(value);
                this.show_equivalent_date(`BS Date: ${bs_date}`);
            } catch (err) {
                console.error("Failed AD → BS", err);
            }
        }

        show_equivalent_date(text) {
            display_equivalent_date(this.$wrapper, text);
        }
    };
}

// BS/AD switch for date fields; stored value is always AD
const NCCalendar = {
    controls: new Set(),

    get type() {
        return NepaliCalendarLib?.getCalendarType?.() === "AD" ? "AD" : "BS";
    },

    set(type) {
        NepaliCalendarLib?.setCalendarType?.(type);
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
        return NCCalendar.type === "AD"
            ? frappe.datetime.str_to_user(valueAD)
            : NepaliFunctions.AD2BS(valueAD);
    },

    equivalentText(valueAD) {
        if (!valueAD) return "";
        return NCCalendar.type === "AD"
            ? `BS Date: ${NepaliFunctions.AD2BS(valueAD)}`
            : `AD Date: ${valueAD}`;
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

function attach_filter_popover_guard(el) {
    // List filters live in a Bootstrap popover. Frappe closes that popover on
    // any body click that is not `.datepicker`. The BS calendar is mounted on
    // document.body, so the first Between click was treated as "outside" and
    // the filter closed before an end date could be picked.
    if (!el || el._nepaliFilterGuard) return;
    el._nepaliFilterGuard = true;
    ["pointerdown", "mousedown", "click"].forEach((type) => {
        el.addEventListener(type, (event) => event.stopPropagation());
    });
}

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
                this.$input.on("focus", () => this.open_popover());
                this.make_calendar_switch();
            }
            NCCalendar.controls.add(this);
        }

        nc_popover_is_open() {
            return !!this._popover;
        }

        nc_reopen_popover() {
            this.close_popover?.();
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
            if (this._popover || !this.$input || this.$input[0]._ncSkipOpen) return;

            const rect = this.$input[0].getBoundingClientRect();
            const pop = document.createElement("div");
            pop.classList.add("nepali-calendar-popover");

            Object.assign(pop.style, {
                position: "absolute",
                top: rect.bottom + window.scrollY + "px",
                left: rect.left + window.scrollX + "px",
                zIndex: 99999,
            });

            document.body.appendChild(pop);
            this._popover = pop;
            attach_filter_popover_guard(pop);

            const onClose = () => {
                NepaliCalendarLib.unmount?.(pop);
                pop.remove();
                this._popover = null;
                this.close_popover = null;
                document.removeEventListener("mousedown", outsideClick);
            };
            this.close_popover = onClose;

            const outsideClick = (e) => {
                if (!pop.contains(e.target) && e.target !== this.$input[0]) onClose();
            };

            document.addEventListener("mousedown", outsideClick);

            const ad = this.nc_model_value();
            const bs = ad ? NepaliFunctions.AD2BS(ad, false) : undefined;

            NepaliCalendarLib.render(pop, {
                selectedDateBS: bs,
                calendarType: NCCalendar.type,
                inputEl: this.$input[0],
                onClose,
                onSelect: (selected) => {
                    const adDate = NepaliCalendarLib.toADString(selected);

                    this.safe_set_input(NCCalendar.toDisplay(adDate));
                    this.set_model_value(adDate);

                    this.$input?.trigger("change");

                    this.show_equivalent_date(NCCalendar.equivalentText(adDate));

                    onClose();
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
                .on("focus.nepaliDateRange", () => this.open_nepali_range_popover())
                .on("focusout.nepaliDateRange", (event) => {
                    if (this._nepali_range_popover) event.stopImmediatePropagation();
                });
            this.make_calendar_switch();
            NCCalendar.controls.add(this);
        }

        nc_popover_is_open() {
            return !!this._nepali_range_popover;
        }

        nc_reopen_popover() {
            this._nepali_range_close?.();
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
            if (this._nepali_range_popover || !this.$input || this.$input[0]._ncSkipOpen) return;

            const rect = this.$input[0].getBoundingClientRect();
            const popover = document.createElement("div");
            popover.classList.add("nepali-calendar-popover");
            Object.assign(popover.style, {
                position: "absolute",
                top: rect.bottom + window.scrollY + "px",
                left: rect.left + window.scrollX + "px",
                zIndex: 99999,
                background: "white",
            });

            const instruction = document.createElement("div");
            instruction.className = "text-muted small px-3 pt-2";
            instruction.textContent = __("Select start date");
            const calendar = document.createElement("div");
            popover.append(instruction, calendar);
            document.body.appendChild(popover);
            this._nepali_range_popover = popover;
            attach_filter_popover_guard(popover);

            const selected = [];
            const close = () => {
                NepaliCalendarLib.unmount?.(calendar);
                popover.remove();
                this._nepali_range_popover = null;
                this._nepali_range_close = null;
                document.removeEventListener("mousedown", outsideClick);
                document.removeEventListener("keydown", closeOnEscape);
                removalObserver.disconnect();
            };
            this._nepali_range_close = close;
            const outsideClick = (event) => {
                if (
                    !popover.contains(event.target) &&
                    event.target !== this.$input[0]
                ) {
                    close();
                }
            };
            const closeOnEscape = (event) => {
                if (event.key === "Escape") close();
            };
            const removalObserver = new MutationObserver(() => {
                if (!document.body.contains(this.$input[0])) close();
            });
            document.addEventListener("mousedown", outsideClick);
            document.addEventListener("keydown", closeOnEscape);
            removalObserver.observe(document.body, {
                childList: true,
                subtree: true,
            });

            // stored [from, to], not the screen text
            const current = this.value;
            const paint = (selectedAD) => {
                NepaliCalendarLib.render(calendar, {
                    selectedDateAD: selectedAD,
                    calendarType: NCCalendar.type,
                    inputEl: this.$input[0],
                    onClose: close,
                    onSelect: (date) => {
                        selected.push(NepaliCalendarLib.toADString(date));
                        if (selected.length === 1) {
                            instruction.textContent = __("Select end date");
                            paint(selected[0]);
                            return;
                        }

                        const range = selected.sort();
                        Promise.resolve(this.set_value(range)).then(() => {
                            this.$input.trigger("change");
                        });
                        close();
                    },
                });
            };
            paint(Array.isArray(current) ? current[0] : undefined);
        }

        format_for_input(value1, value2) {
            if (!value1 || !value2) return "";
            const from = NCCalendar.toDisplay(value1);
            const to = NCCalendar.toDisplay(value2);
            return __("{0} to {1}", [from, to]);
        }

        parse(value) {
            if (value == null || typeof value === "object") return value;

            const dates = value.match(
                /\d{1,4}[./-]\d{1,2}[./-]\d{1,4}/g
            ) || [];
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

    override_with_nepali_date_picker(use_ad_date);
})();
