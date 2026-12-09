// Copyright (c) 2025, Yarsa Labs Pvt. Ltd. and contributors
// For license information, please see LICENSE at the root of this repository

(function () {
	"use strict";

	const lib = window.NepaliDateLib;
	const NepaliDate = lib.NepaliDate;
	const NepaliCalendar = lib.NepaliCalendar;

	const CALENDAR_TYPE_KEY = "nepal_compliance_picker_calendar";
	let activeCalendarType = null;

	function getCalendarType() {
		if (activeCalendarType === null) {
			try {
				activeCalendarType =
					window.localStorage.getItem(CALENDAR_TYPE_KEY) === "AD" ? "AD" : "BS";
			} catch (e) {
				activeCalendarType = "BS";
			}
		}
		return activeCalendarType;
	}

	function setCalendarType(type) {
		activeCalendarType = type === "AD" ? "AD" : "BS";
		try {
			window.localStorage.setItem(CALENDAR_TYPE_KEY, activeCalendarType);
		} catch (e) {
			// storage blocked: the switch still works for this page
		}
	}

	const pad2 = (n) => String(n).padStart(2, "0");
	const utcDate = (y, m, d) => new Date(Date.UTC(y, m, d));
	const ne = (n) => lib.formatNumber(n, "ne");
	const bsKey = (y, m, d) => `${y}-${pad2(m + 1)}-${pad2(d)}`;

	// toAD() is UTC midnight, so read it with UTC getters
	function toADString(nepaliDateValue) {
		const ad = nepaliDateValue.toAD();
		return `${ad.getUTCFullYear()}-${pad2(ad.getUTCMonth() + 1)}-${pad2(ad.getUTCDate())}`;
	}

	let adRange = null;
	function getAdRange() {
		if (!adRange) {
			const { minYear, maxYear } = NepaliCalendar;
			adRange = {
				min: lib.bsToAd(minYear, 0, 1),
				max: lib.bsToAd(maxYear, 11, lib.getMonthLength(maxYear, 11)),
			};
		}
		return adRange;
	}

	function clampAd(date) {
		const { min, max } = getAdRange();
		if (date < min) return min;
		if (date > max) return max;
		return date;
	}

	function parseSelected(props) {
		try {
			if (props.selectedDateBS) return NepaliDate.fromBS(props.selectedDateBS);
			if (props.selectedDateAD) {
				return NepaliDate.fromAD(NepaliDate.parse(props.selectedDateAD, "AD").toAD());
			}
		} catch (e) {
			// bad input opens the picker on today
		}
		return null;
	}

	function bsYearLabel(y1, y2) {
		return y1 === y2 ? ne(y1) : `${ne(y1)}/${ne(y2 % 100)}`;
	}

	const ICON_PREV = "M15.75 19.5 8.25 12l7.5-7.5";
	const ICON_NEXT = "m8.25 4.5 7.5 7.5-7.5 7.5";
	const ICON_UPDOWN = "M8.25 15 12 18.75 15.75 15m-7.5-6L12 5.25 15.75 9";

	const svg = (d, width = "1.5") =>
		`<svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="${width}" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" d="${d}"/></svg>`;

	const wrapper = (label, body) =>
		`<div class="calendar-wrapper" role="application" aria-label="${label}">${body}</div>`;

	const actionBar = (title) =>
		`<div class="picker-action-bar"><button type="button" class="back-button" data-action="back">${svg(
			ICON_PREV
		)}<span>${title}</span></button></div>`;

	const navButton = (action, label, disabled, path) =>
		`<button type="button" class="month-button" data-action="${action}" aria-label="${label}"${
			disabled ? " disabled" : ""
		}><span class="button-feedback">${svg(path)}</span></button>`;

	function daysHeader({ canPrev, canNext, yearMain, yearSub, yearLabel, monthMain, monthSub }) {
		return `<div class="days-header">
			<div class="header-actions">
				${navButton("prev", "Previous month", !canPrev, ICON_PREV)}
				<div class="year-wrapper">
					<button type="button" class="year-button" data-action="years" aria-label="Current year ${yearLabel}, click to change">
						<span class="bs">${yearMain}</span><span class="ad">| ${yearSub}</span>${svg(ICON_UPDOWN, "1.5")}
					</button>
				</div>
				${navButton("next", "Next month", !canNext, ICON_NEXT)}
			</div>
			<div class="selected-month"><p class="np">${monthMain}</p><p>${monthSub}</p></div>
		</div>`;
	}

	const weekDays = (names) =>
		`<div class="week-days">${names
			.map((d, i) => `<span class="day${i === 6 ? " holiday" : ""}" aria-label="${d}">${d}</span>`)
			.join("")}</div>`;

	function daysGrid(cells) {
		const html = cells.map((cell, i) => {
			if (!cell || cell.disabled) {
				return `<div class="day empty" role="gridcell">${cell ? cell.label : ""}</div>`;
			}
			const classes = ["day"];
			if (i % 7 === 6) classes.push("holiday");
			if (cell.today) classes.push("today");
			if (cell.selected) classes.push("selected");
			return `<button type="button" class="${classes.join(" ")}" data-action="day" data-bs="${cell.key}" role="gridcell" aria-label="${cell.ariaLabel}" aria-selected="${!!cell.selected}"${
				cell.today ? ' aria-current="date"' : ""
			}>${cell.today ? '<span class="today-indicator" aria-hidden="true"></span>' : ""}${
				cell.label
			}<span class="ad" aria-hidden="true">${cell.sub}</span></button>`;
		});
		return `<div class="days-grid" role="grid">${html.join("")}</div>`;
	}

	const footer = (label) =>
		`<div class="footer"><button type="button" class="today-button" data-action="today" aria-label="Go to today's date"><span>${label}</span></button></div>`;

	const yearGrid = (years, current, label) =>
		`<div class="content-scroll"><div class="year-grid">${years
			.map(
				(y) =>
					`<button type="button" class="year${y === current ? " current" : ""}" data-action="year" data-value="${y}" aria-label="Year ${y}"${
						y === current ? ' aria-current="date"' : ""
					}>${label(y)}</button>`
			)
			.join("")}</div></div>`;

	const monthGrid = (months, current) =>
		`<div class="content-scroll"><div class="month-grid">${months
			.map(
				(m, i) =>
					`<button type="button" class="month${i === current ? " current" : ""}" data-action="month" data-value="${i}" aria-label="${m.label}"${
						i === current ? ' aria-current="date"' : ""
					}${m.disabled ? " disabled" : ""}><p class="np">${m.main}</p><p class="ad">${m.sub}</p></button>`
			)
			.join("")}</div></div>`;

	class Picker {
		constructor(el, props) {
			this.el = el;
			this.props = props;
			this.mode = "day";
			this.today = new NepaliDate();
			this.calendars = {};

			const start = parseSelected(props) || this.today;
			this.bsYear = start.year;
			this.bsMonth = start.monthIndex;
			const ad = lib.bsToAd(start.year, start.monthIndex, start.day);
			this.adYear = ad.getUTCFullYear();
			this.adMonth = ad.getUTCMonth();

			this.onClick = (e) => this.handle(e);
			el.addEventListener("click", this.onClick);
		}

		update(props) {
			this.props = props;
			this.paint();
		}

		destroy() {
			this.el.removeEventListener("click", this.onClick);
			this.el.innerHTML = "";
			this.el = null;
		}

		get isAD() {
			return this.props.calendarType === "AD";
		}

		calendar(year) {
			if (!this.calendars[year]) this.calendars[year] = new NepaliCalendar(year);
			return this.calendars[year];
		}

		select(nepaliDateValue) {
			if (this.props.onSelect) this.props.onSelect(nepaliDateValue);
		}

		handle(e) {
			const target = e.target.closest("[data-action]");
			if (!target || target.disabled || !this.el.contains(target)) return;
			const action = target.dataset.action;
			const value = Number(target.dataset.value);
			if (this.isAD) this.handleAD(action, value, target);
			else this.handleBS(action, value, target);
			if (this.el) this.paint();
		}

		handleBS(action, value, target) {
			const { minYear, maxYear } = NepaliCalendar;
			if (action === "prev" && (this.bsYear > minYear || this.bsMonth > 0)) {
				if (this.bsMonth === 0) {
					this.bsMonth = 11;
					this.bsYear--;
				} else this.bsMonth--;
			} else if (action === "next" && (this.bsYear < maxYear || this.bsMonth < 11)) {
				if (this.bsMonth === 11) {
					this.bsMonth = 0;
					this.bsYear++;
				} else this.bsMonth++;
			} else if (action === "years") this.mode = "year";
			else if (action === "year") {
				this.bsYear = value;
				this.mode = "month";
			} else if (action === "month") {
				this.bsMonth = value;
				this.mode = "day";
			} else if (action === "back") this.mode = this.mode === "month" ? "year" : "day";
			else if (action === "day") this.select(NepaliDate.fromBS(target.dataset.bs));
			else if (action === "today") {
				const today = new NepaliDate();
				this.bsYear = today.year;
				this.bsMonth = today.monthIndex;
				this.mode = "day";
				this.select(today);
			}
		}

		handleAD(action, value, target) {
			const { min, max } = getAdRange();
			const minY = min.getUTCFullYear();
			const minM = min.getUTCMonth();
			const maxY = max.getUTCFullYear();
			const maxM = max.getUTCMonth();
			const y = this.adYear;
			const m = this.adMonth;
			if (action === "prev" && (y > minY || (y === minY && m > minM))) {
				if (m === 0) {
					this.adYear--;
					this.adMonth = 11;
				} else this.adMonth--;
			} else if (action === "next" && (y < maxY || (y === maxY && m < maxM))) {
				if (m === 11) {
					this.adYear++;
					this.adMonth = 0;
				} else this.adMonth++;
			} else if (action === "years") this.mode = "year";
			else if (action === "year") {
				this.adYear = value;
				if (value === minY && m < minM) this.adMonth = minM;
				if (value === maxY && m > maxM) this.adMonth = maxM;
				this.mode = "month";
			} else if (action === "month") {
				this.adMonth = value;
				this.mode = "day";
			} else if (action === "back") this.mode = this.mode === "month" ? "year" : "day";
			else if (action === "day") this.select(NepaliDate.fromBS(target.dataset.bs));
			else if (action === "today") {
				const now = new Date();
				this.adYear = now.getFullYear();
				this.adMonth = now.getMonth();
				this.mode = "day";
				this.select(new NepaliDate());
			}
		}

		paint() {
			const selected = parseSelected(this.props);
			const selectedKey = selected ? bsKey(selected.year, selected.monthIndex, selected.day) : null;
			this.el.innerHTML = this.isAD ? this.renderAD(selectedKey) : this.renderBS(selectedKey);
		}

		isToday(y, m, d) {
			return y === this.today.year && m === this.today.monthIndex && d === this.today.day;
		}

		renderBS(selectedKey) {
			const label = "Nepali Calendar";
			const year = this.bsYear;

			if (this.mode === "year") {
				const years = [...NepaliCalendar.years].reverse();
				return wrapper(label, actionBar("वर्ष रोज्नुहोस्") + yearGrid(years, year, ne));
			}
			if (this.mode === "month") {
				const months = lib.BS_MONTHS_WITH_AD.map((entry) => ({
					main: entry.np,
					sub: entry.ad,
					label: `${entry.np} (${entry.ad})`,
				}));
				return wrapper(
					label,
					actionBar(`${ne(year)} – महिना रोज्नुहोस्`) + monthGrid(months, this.bsMonth)
				);
			}

			const calendar = this.calendar(year);
			const monthData = calendar.getMonth(this.bsMonth);
			const cells = monthData.days.map((day) => {
				if (!day) return null;
				const d = day.date;
				const key = bsKey(d.year, d.monthIndex, d.day);
				return {
					key,
					label: day.np,
					sub: day.ad,
					ariaLabel: `Nepali date ${key}`,
					today: this.isToday(d.year, d.monthIndex, d.day),
					selected: key === selectedKey,
				};
			});

			return wrapper(
				label,
				daysHeader({
					canPrev: year > NepaliCalendar.minYear || this.bsMonth > 0,
					canNext: year < NepaliCalendar.maxYear || this.bsMonth < 11,
					yearMain: ne(year),
					yearSub: calendar.getMonthAdYear(this.bsMonth),
					yearLabel: year,
					monthMain: monthData.month.np,
					monthSub: monthData.month.ad,
				}) +
					weekDays(lib.WEEKDAY_SHORT_NE) +
					daysGrid(cells) +
					footer("आज")
			);
		}

		renderAD(selectedKey) {
			const label = "AD Calendar";
			const { min, max } = getAdRange();
			const minY = min.getUTCFullYear();
			const minM = min.getUTCMonth();
			const maxY = max.getUTCFullYear();
			const maxM = max.getUTCMonth();
			const year = this.adYear;
			const month = this.adMonth;

			if (this.mode === "year") {
				const years = [];
				for (let y = maxY; y >= minY; y--) years.push(y);
				return wrapper(label, actionBar("Select year") + yearGrid(years, year, String));
			}
			if (this.mode === "month") {
				const months = lib.MONTH_NAMES_EN_AD.map((name, index) => {
					const first = lib.adToBs(clampAd(utcDate(year, index, 1)));
					const last = lib.adToBs(clampAd(utcDate(year, index + 1, 0)));
					const short = lib.MONTH_SHORT_NE_BS;
					return {
						main: name,
						sub:
							first.monthIndex === last.monthIndex
								? short[first.monthIndex]
								: `${short[first.monthIndex]}/${short[last.monthIndex]}`,
						label: name,
						disabled: (year === minY && index < minM) || (year === maxY && index > maxM),
					};
				});
				return wrapper(label, actionBar(`${year} – Select month`) + monthGrid(months, month));
			}

			const cells = [];
			const leading = utcDate(year, month, 1).getUTCDay();
			const daysInMonth = utcDate(year, month + 1, 0).getUTCDate();
			for (let i = 0; i < leading; i++) cells.push(null);
			const inRange = [];
			for (let d = 1; d <= daysInMonth; d++) {
				const ad = utcDate(year, month, d);
				if (ad < min || ad > max) {
					cells.push({ disabled: true, label: d });
					continue;
				}
				const bs = lib.adToBs(ad);
				inRange.push(bs);
				const key = bsKey(bs.year, bs.monthIndex, bs.day);
				cells.push({
					key,
					label: d,
					sub: ne(bs.day),
					ariaLabel: `${year}-${pad2(month + 1)}-${pad2(d)}`,
					today: this.isToday(bs.year, bs.monthIndex, bs.day),
					selected: key === selectedKey,
				});
			}

			const first = inRange[0];
			const last = inRange[inRange.length - 1];
			const names = lib.MONTH_NAMES_NE_BS;
			const bsMonth = !first
				? ""
				: first.monthIndex === last.monthIndex
				? names[first.monthIndex]
				: `${names[first.monthIndex]}/${names[last.monthIndex]}`;

			return wrapper(
				label,
				daysHeader({
					canPrev: year > minY || (year === minY && month > minM),
					canNext: year < maxY || (year === maxY && month < maxM),
					yearMain: year,
					yearSub: first ? bsYearLabel(first.year, last.year) : "",
					yearLabel: year,
					monthMain: lib.MONTH_NAMES_EN_AD[month],
					monthSub: bsMonth,
				}) +
					weekDays(lib.WEEKDAY_SHORT_EN) +
					daysGrid(cells) +
					footer("Today")
			);
		}
	}

	const pickers = new WeakMap();

	function render(el, props) {
		if (!el) return;
		let picker = pickers.get(el);
		if (!picker) {
			picker = new Picker(el, props || {});
			pickers.set(el, picker);
		}
		picker.update(props || {});
	}

	function unmount(el) {
		if (!el) return;
		const picker = pickers.get(el);
		if (picker) {
			picker.destroy();
			pickers.delete(el);
		}
	}

	window.NepaliCalendarLib = {
		render,
		unmount,
		toADString,
		getCalendarType,
		setCalendarType,
	};
})();
