// Copyright (c) 2025, Yarsa Labs Pvt. Ltd. and contributors
// For license information, please see LICENSE at the root of this repository

// Adds a "Fiscal Year" picker before From Date on every report that has From Date and
// To Date filters. Picking a Nepali fiscal year (Shrawan 1 to the end of Ashadh) fills both
// dates. The picker is only a shortcut: it is never sent to the server, and its label is
// worked out again from the dates whenever the report refreshes.

frappe.provide("frappe.views");
frappe.provide("nepal_compliance.fiscal_year");

(function () {
	const FY = nepal_compliance.fiscal_year;
	FY.FIELD = "nc_fiscal_year";
	FY.YEARS = 6;
	// Reports that already pick a period another way
	FY.SKIP_FILTERS = ["fiscal_year", "from_fiscal_year", "to_fiscal_year", "bs_month"];

	FY.applies = function (filters) {
		if (!frappe.boot?.nepal_compliance_enabled) return false;
		const is_date = (name) => filters.some((df) => df.fieldname === name && df.fieldtype === "Date");
		return (
			is_date("from_date") &&
			is_date("to_date") &&
			!filters.some((df) => df.fieldname === FY.FIELD || FY.SKIP_FILTERS.includes(df.fieldname))
		);
	};

	FY.years = function () {
		const now = nepal_compliance.get_current_bs_year_month?.();
		if (!now) return [];
		const current = now.month >= 4 ? now.year : now.year - 1;
		const years = [];
		for (let year = current; year > current - FY.YEARS; year--) {
			const from = nepal_compliance._ird_bs_to_ad(year, 4, 1);
			const next = nepal_compliance._ird_bs_to_ad(year + 1, 4, 1);
			if (!from || !next) continue;
			years.push({
				label: `${year}/${String(year + 1).slice(-2)}`,
				from,
				to: frappe.datetime.add_days(next, -1),
				current: year === current,
			});
		}
		return years;
	};

	FY.match = function (from, to, years) {
		const today = frappe.datetime.get_today();
		for (const year of years || FY.years()) {
			if (from !== year.from) continue;
			if (to === year.to) return { year, mode: "full" };
			if (year.current && to === today) return { year, mode: "ytd" };
		}
		return null;
	};

	FY.sync = function (report) {
		const field = report.get_filter?.(FY.FIELD);
		if (!field?.$input) return;
		const state = FY.match(report.get_filter_value("from_date"), report.get_filter_value("to_date"));
		field.$input.val(state ? __("FY {0}", [state.year.label]) : "");
		const hint = !state ? "" : state.mode === "ytd" ? __("Year to date") : __("Full year");
		let $hint = field.$wrapper.find(".nc-fy-hint");
		if (!$hint.length) $hint = $('<div class="equivalent-date nc-fy-hint"></div>').appendTo(field.$wrapper);
		$hint.text(hint).toggle(Boolean(hint));
	};

	FY.close = function () {
		const pop = document.querySelector(".nc-fy-picker");
		$(document).off(".ncFyPicker");
		if (!pop) return false;
		pop.remove();
		return true;
	};

	FY.pick = function (report, year, mode) {
		FY.close();
		const to = mode === "ytd" ? frappe.datetime.get_today() : year.to;
		report.set_filter_value({ from_date: year.from, to_date: to });
	};

	FY.button = function (label, on_click) {
		const button = document.createElement("button");
		button.type = "button";
		button.className = "btn btn-xs btn-default";
		button.textContent = label;
		button.addEventListener("click", (e) => {
			e.preventDefault();
			on_click();
		});
		return button;
	};

	FY.open = function (report, $input) {
		if (FY.close()) return;
		const years = FY.years();
		if (!years.length) {
			nepal_compliance._warn_ird_date_unavailable?.();
			return;
		}
		const state = FY.match(report.get_filter_value("from_date"), report.get_filter_value("to_date"), years);
		const pop = document.createElement("div");
		pop.className = "nepali-calendar-popover nc-fy-picker";

		const head = document.createElement("div");
		head.className = "nc-fy-head";
		const title = document.createElement("span");
		title.textContent = __("Fiscal year (Shrawan to Ashadh)");
		head.append(
			title,
			FY.button(__("Custom dates"), () => {
				FY.close();
				report.get_filter("from_date")?.$input?.trigger("focus");
			})
		);
		pop.append(head);

		const ad = (date) => moment(date).format("D MMM YYYY");
		for (const year of years) {
			const row = document.createElement("div");
			row.className = "nc-fy-row" + (state?.year.label === year.label ? " selected" : "");
			const text = document.createElement("div");
			text.className = "nc-fy-text";
			const name = document.createElement("div");
			name.className = "nc-fy-name";
			name.textContent = year.current ? __("{0} · current", [year.label]) : year.label;
			const range = document.createElement("div");
			range.className = "nc-fy-range";
			range.textContent = `${ad(year.from)} – ${ad(year.to)}`;
			text.append(name, range);
			row.append(text);
			if (year.current) row.append(FY.button(__("Year to date"), () => FY.pick(report, year, "ytd")));
			row.append(FY.button(__("Full year"), () => FY.pick(report, year, "full")));
			pop.append(row);
		}

		const rect = $input[0].getBoundingClientRect();
		Object.assign(pop.style, { position: "fixed", top: rect.bottom + 4 + "px", left: rect.left + "px", zIndex: 1050 });
		document.body.appendChild(pop);
		const pop_rect = pop.getBoundingClientRect();
		if (pop_rect.right > window.innerWidth - 8) {
			pop.style.left = Math.max(8, window.innerWidth - pop_rect.width - 8) + "px";
		}
		pop.querySelector(".nc-fy-row button")?.focus();

		setTimeout(() => {
			$(document).on("mousedown.ncFyPicker", (e) => {
				if (!pop.contains(e.target) && e.target !== $input[0]) FY.close();
			});
			$(document).on("keydown.ncFyPicker", (e) => {
				if (e.key === "Escape") {
					FY.close();
					$input.trigger("focus");
				}
			});
		}, 0);
	};

	FY.bind = function (report) {
		const field = report.get_filter?.(FY.FIELD);
		if (!field?.$input || field.$input.hasClass("nc-fy-input")) return;
		const $input = field.$input;
		$input.addClass("nc-fy-input").attr({ readonly: true, autocomplete: "off" });
		const open = (e) => {
			e.preventDefault();
			FY.open(report, $input);
		};
		$input.on("mousedown", open);
		$input.on("keydown", (e) => {
			if (["Enter", " ", "ArrowDown"].includes(e.key)) open(e);
		});
	};

	FY.install = function (QueryReport) {
		const proto = QueryReport?.prototype;
		if (!proto || proto._nc_fiscal_year) return;
		proto._nc_fiscal_year = true;

		const setup_filters = proto.setup_filters;
		proto.setup_filters = function (...args) {
			const settings = this.report_settings;
			const filters = settings?.filters || [];
			if (FY.applies(filters)) {
				const at = filters.findIndex((df) => df.fieldname === "from_date");
				settings.filters = [
					...filters.slice(0, at),
					{ fieldname: FY.FIELD, label: __("Fiscal Year"), fieldtype: "Data" },
					...filters.slice(at),
				];
			}
			const result = setup_filters.apply(this, args);
			FY.bind(this);
			return result;
		};

		const get_filter_values = proto.get_filter_values;
		proto.get_filter_values = function (...args) {
			const values = get_filter_values.apply(this, args);
			if (values && typeof values === "object") delete values[FY.FIELD];
			return values;
		};

		const refresh = proto.refresh;
		proto.refresh = function (...args) {
			FY.sync(this);
			return refresh.apply(this, args);
		};
	};

	// report.bundle.js loads on the first visit to a report and assigns frappe.views.QueryReport
	if (frappe.views.QueryReport) {
		FY.install(frappe.views.QueryReport);
	} else {
		let QueryReport;
		Object.defineProperty(frappe.views, "QueryReport", {
			configurable: true,
			enumerable: true,
			get: () => QueryReport,
			set: (value) => {
				QueryReport = value;
				FY.install(value);
			},
		});
	}
})();
