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

	const DAY_MS = 864e5;
	const addDays = (date, n) => new Date(date.getTime() + n * DAY_MS);
	const adText = (ad) =>
		`${ad.getUTCDate()} ${lib.MONTH_SHORT_EN_AD[ad.getUTCMonth()]} ${ad.getUTCFullYear()}`;
	const bsText = (bs) => `${lib.MONTH_NAMES_NE_BS[bs.monthIndex]} ${ne(bs.day)}, ${ne(bs.year)}`;

	function keyToAd(key) {
		const [y, m, d] = key.split("-").map(Number);
		return lib.bsToAd(y, m - 1, d);
	}

	function markActive(cells, keys) {
		const days = cells.filter((cell) => cell && !cell.disabled);
		const active =
			keys.map((key) => days.find((cell) => cell.key === key)).find(Boolean) || days[0];
		if (active) active.active = true;
	}

	function bsYearLabel(y1, y2) {
		return y1 === y2 ? ne(y1) : `${ne(y1)}/${ne(y2 % 100)}`;
	}

	const ICON_PREV = "M15.75 19.5 8.25 12l7.5-7.5";
	const ICON_NEXT = "m8.25 4.5 7.5 7.5-7.5 7.5";
	const ICON_UPDOWN = "M8.25 15 12 18.75 15.75 15m-7.5-6L12 5.25 15.75 9";
	const ICON_CLOSE = "M6 18 18 6M6 6l12 12";
	const t = (text) => (typeof window.__ === "function" ? window.__(text) : text);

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

	function daysGrid(cells, activeKeys) {
		markActive(cells, activeKeys);
		const html = cells.map((cell, i) => {
			if (!cell || cell.disabled) {
				return `<div class="day empty" role="gridcell">${cell ? cell.label : ""}</div>`;
			}
			const classes = ["day"];
			if (i % 7 === 6) classes.push("holiday");
			if (cell.today) classes.push("today");
			if (cell.selected) classes.push("selected");
			return `<button type="button" class="${classes.join(" ")}" data-action="day" data-bs="${cell.key}" role="gridcell" tabindex="${cell.active ? 0 : -1}" aria-label="${cell.ariaLabel}" title="${cell.ariaLabel}" aria-selected="${!!cell.selected}"${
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

			this.cursor = null;
			this.inputEl = null;

			this.onClick = (e) => this.handle(e);
			this.onKeyDown = (e) => this.handleKey(e);
			this.onInputKeyDown = (e) => this.handleInputKey(e);
			el.addEventListener("click", this.onClick);
			el.addEventListener("keydown", this.onKeyDown);
			el.addEventListener("focusin", this.onFocusIn);
		}

		// keeps Bootstrap modals from pulling focus back out of the picker
		onFocusIn(e) {
			e.stopPropagation();
		}

		update(props) {
			this.props = props;
			if (props.inputEl && !this.inputEl) {
				this.inputEl = props.inputEl;
				this.inputEl.addEventListener("keydown", this.onInputKeyDown);
			}
			this.paint();
		}

		destroy() {
			this.el.removeEventListener("click", this.onClick);
			this.el.removeEventListener("keydown", this.onKeyDown);
			this.el.removeEventListener("focusin", this.onFocusIn);
			if (this.inputEl) this.inputEl.removeEventListener("keydown", this.onInputKeyDown);
			this.el.innerHTML = "";
			this.el = null;
		}

		close() {
			const hadFocus = this.el.contains(document.activeElement);
			this.props.onClose();
			if (hadFocus) this.focusInput();
		}

		// focus the field without the caller's focus handler reopening the picker
		focusInput() {
			const input = this.inputEl;
			if (!input || !document.body.contains(input)) return;
			input._ncSkipOpen = true;
			input.focus();
			input._ncSkipOpen = false;
		}

		focusFirst(selectors) {
			for (const selector of selectors) {
				const target = selector && this.el.querySelector(selector);
				if (target) return target.focus();
			}
		}

		focusActive() {
			this.focusFirst(['.days-grid [tabindex="0"]']);
		}

		handleInputKey(e) {
			if (!this.el) return;
			if (e.key === "Escape" && this.props.onClose) {
				e.preventDefault();
				e.stopPropagation();
				this.props.onClose();
			} else if (e.key === "ArrowDown" && this.mode === "day") {
				e.preventDefault();
				this.focusActive();
			}
		}

		handleKey(e) {
			if (e.key === "Escape") {
				if (!this.props.onClose) return;
				e.preventDefault();
				e.stopPropagation();
				this.close();
				return;
			}
			const target = e.target.closest && e.target.closest('[data-action="day"]');
			if (!target || this.mode !== "day") return;

			const from = keyToAd(target.dataset.bs);
			const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key];
			let next;
			if (step) next = addDays(from, step);
			else if (e.key === "Home") next = addDays(from, -from.getUTCDay());
			else if (e.key === "End") next = addDays(from, 6 - from.getUTCDay());
			else if (e.key === "PageUp" || e.key === "PageDown") {
				const months = (e.key === "PageUp" ? -1 : 1) * (e.shiftKey ? 12 : 1);
				next = this.shiftMonths(from, months);
			} else return;

			e.preventDefault();
			this.moveCursor(clampAd(next));
		}

		shiftMonths(from, months) {
			if (this.isAD) {
				const total = from.getUTCMonth() + months;
				const days = utcDate(from.getUTCFullYear(), total + 1, 0).getUTCDate();
				return utcDate(from.getUTCFullYear(), total, Math.min(from.getUTCDate(), days));
			}
			const bs = lib.adToBs(from);
			const total = bs.monthIndex + months;
			const year = bs.year + Math.floor(total / 12);
			const month = ((total % 12) + 12) % 12;
			if (year < NepaliCalendar.minYear) return getAdRange().min;
			if (year > NepaliCalendar.maxYear) return getAdRange().max;
			return lib.bsToAd(year, month, Math.min(bs.day, lib.getMonthLength(year, month)));
		}

		moveCursor(ad) {
			const bs = lib.adToBs(ad);
			this.cursor = ad;
			this.bsYear = bs.year;
			this.bsMonth = bs.monthIndex;
			this.adYear = ad.getUTCFullYear();
			this.adMonth = ad.getUTCMonth();
			this.paint();
			this.focusActive();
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
			const hadFocus = this.el.contains(document.activeElement);
			if (action === "day") this.cursor = keyToAd(target.dataset.bs);
			if (this.isAD) this.handleAD(action, value, target);
			else this.handleBS(action, value, target);
			if (!this.el) {
				if (hadFocus) this.focusInput();
				return;
			}
			this.paint();
			if (hadFocus) {
				this.focusFirst([
					action !== "day" && `[data-action="${action}"]:not([disabled])`,
					'.days-grid [tabindex="0"]',
					".current",
					"button:not([disabled])",
				]);
			}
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
			const cursor = this.cursor && lib.adToBs(this.cursor);
			this.activeKeys = [
				cursor && bsKey(cursor.year, cursor.monthIndex, cursor.day),
				selectedKey,
				bsKey(this.today.year, this.today.monthIndex, this.today.day),
			];
			this.el.innerHTML = this.isAD ? this.renderAD(selectedKey) : this.renderBS(selectedKey);
			const current = this.el.querySelector(".year-grid .current");
			if (current) {
				const box = current.closest(".content-scroll");
				const offset = current.getBoundingClientRect().top - box.getBoundingClientRect().top;
				box.scrollTop += offset - (box.clientHeight - current.offsetHeight) / 2;
			}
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
			// weekday and AD day from UTC, matching the keyboard handling, whatever the browser time zone
			const days = monthData.days.filter(Boolean);
			const leading = days[0].date.toAD().getUTCDay();
			const cells = Array(leading).fill(null).concat(days.map((day) => {
				const d = day.date;
				const key = bsKey(d.year, d.monthIndex, d.day);
				return {
					key,
					label: day.np,
					sub: d.toAD().getUTCDate(),
					ariaLabel: `${bsText(d)} (${adText(d.toAD())})`,
					today: this.isToday(d.year, d.monthIndex, d.day),
					selected: key === selectedKey,
				};
			}));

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
					daysGrid(cells, this.activeKeys) +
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
					ariaLabel: `${adText(ad)} (${bsText(bs)})`,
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
					daysGrid(cells, this.activeKeys) +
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

	const popovers = new WeakMap();
	// one sheet at a time, so only one owns the page scroll lock
	let openSheet = null;

	function placePopover(pop, input) {
		const gap = 4;
		const margin = 8;
		const rect = input.getBoundingClientRect();
		const height = pop.offsetHeight;
		const width = pop.offsetWidth;
		const fitsBelow = rect.bottom + gap + height <= window.innerHeight;
		const fitsAbove = rect.top - gap - height >= 0;
		const top = fitsBelow || !fitsAbove ? rect.bottom + gap : rect.top - gap - height;
		const left = Math.max(margin, Math.min(rect.left, window.innerWidth - margin - width));
		pop.style.top = `${top + window.scrollY}px`;
		pop.style.left = `${left + window.scrollX}px`;
	}

	const SHEET_QUERY = "(max-width: 576px), (pointer: coarse) and (max-height: 500px)";
	const mediaMatches = (query) => !!(window.matchMedia && window.matchMedia(query).matches);

	function labelFor(input) {
		const control = input.closest(".frappe-control");
		const label = control && control.querySelector(".control-label");
		return (label && label.textContent.trim()) || input.getAttribute("aria-label") || input.placeholder || "";
	}

	function summaryFor(props) {
		const selected = parseSelected(props);
		if (!selected) return "";
		const bs = bsText(selected);
		const ad = adText(selected.toAD());
		return props.calendarType === "AD" ? `${ad} (${bs})` : `${bs} (${ad})`;
	}

	const stopEvents = (el, types) => {
		types.forEach((type) => el.addEventListener(type, (e) => e.stopPropagation()));
	};

	// horizontal swipe on the days grid changes the month
	function addSwipe(body) {
		let start = null;
		let swiped = false;
		body.addEventListener("pointerdown", (e) => {
			start = e.target.closest(".days-grid") ? { x: e.clientX, y: e.clientY } : null;
		});
		body.addEventListener("pointercancel", () => (start = null));
		body.addEventListener("pointerup", (e) => {
			if (!start) return;
			const dx = e.clientX - start.x;
			const dy = e.clientY - start.y;
			start = null;
			if (Math.abs(dx) < 50 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
			const nav = body.querySelector(`[data-action="${dx < 0 ? "next" : "prev"}"]:not([disabled])`);
			if (nav) nav.click();
			swiped = true;
			setTimeout(() => (swiped = false), 400);
		});
		// the swipe must not also pick the day it ended on
		body.addEventListener(
			"click",
			(e) => {
				if (!swiped) return;
				swiped = false;
				e.preventDefault();
				e.stopPropagation();
			},
			true
		);
	}

	// one picker per input: a popover, or a bottom sheet on phones
	function open(input, options = {}) {
		if (!input || input._ncSkipOpen) return null;
		if (popovers.has(input)) return popovers.get(input);

		const sheet = mediaMatches(SHEET_QUERY);
		if (sheet && openSheet) openSheet.close();
		const pop = document.createElement("div");
		pop.className = sheet ? "nepali-calendar-popover nc-sheet" : "nepali-calendar-popover";
		if (!sheet) {
			Object.assign(pop.style, { position: "absolute", top: "0", left: "0", zIndex: 99999 });
		}

		const title = document.createElement("div");
		title.className = "nc-popover-title";
		title.hidden = !options.title;
		title.textContent = options.title || "";
		const body = document.createElement("div");
		pop.append(title, body);

		// Frappe closes list filter popovers and grid rows on outside clicks,
		// and Bootstrap modals pull focus back out of anything outside them
		stopEvents(pop, ["pointerdown", "mousedown", "click", "focusin"]);

		let backdrop = null;
		let summary = null;
		let bodyOverflow = "";
		if (sheet) {
			const label = labelFor(input);
			pop.setAttribute("role", "dialog");
			pop.setAttribute("aria-modal", "true");
			if (label) pop.setAttribute("aria-label", label);

			const header = document.createElement("div");
			header.className = "nc-sheet-header";
			header.innerHTML = `<div class="nc-sheet-heading"><div class="nc-sheet-label"></div><div class="nc-sheet-summary"></div></div><button type="button" class="nc-sheet-close" aria-label="${t(
				"Close"
			)}">${svg(ICON_CLOSE, "2")}</button>`;
			header.querySelector(".nc-sheet-label").textContent = label;
			summary = header.querySelector(".nc-sheet-summary");
			header.querySelector(".nc-sheet-close").addEventListener("click", () => handle.close());

			pop.prepend(header);
			addSwipe(body);

			backdrop = document.createElement("div");
			backdrop.className = "nc-sheet-backdrop";
			stopEvents(backdrop, ["pointerdown", "mousedown", "focusin"]);
			// close on click, not mousedown, so the tap does not land on the page underneath
			backdrop.addEventListener("click", (e) => {
				e.stopPropagation();
				handle.close();
			});
		}

		const onOutside = (e) => {
			if (!pop.contains(e.target) && e.target !== input && e.target !== backdrop) handle.close();
		};
		const onEscape = (e) => {
			if (e.key === "Escape") handle.close();
		};
		// follows the input through dialog animations and scrolling, closes once it is gone
		let frame = 0;
		let lastPlacement = "";
		const follow = () => {
			if (!input.isConnected || !input.getClientRects().length) return handle.close();
			const rect = input.getBoundingClientRect();
			const placement = [rect.top, rect.left, window.scrollX, window.scrollY, pop.offsetHeight].join();
			if (!sheet && placement !== lastPlacement) {
				lastPlacement = placement;
				placePopover(pop, input);
			}
			frame = requestAnimationFrame(follow);
		};

		let props = options;
		const handle = {
			input,
			get isOpen() {
				return popovers.get(input) === handle;
			},
			render(next) {
				if (!handle.isOpen) return;
				props = Object.assign({}, props, next);
				render(body, Object.assign({}, props, { inputEl: input, onClose: handle.close }));
				if (summary) summary.textContent = summaryFor(props);
			},
			setTitle(text) {
				title.hidden = !text;
				title.textContent = text || "";
			},
			focusGrid() {
				const day = body.querySelector('.days-grid [tabindex="0"]');
				if (day) day.focus();
			},
			close() {
				if (!handle.isOpen) return;
				popovers.delete(input);
				document.removeEventListener("mousedown", onOutside);
				document.removeEventListener("keydown", onEscape);
				cancelAnimationFrame(frame);
				unmount(body);
				pop.remove();
				if (backdrop) {
					backdrop.remove();
					document.body.style.overflow = bodyOverflow;
				}
				if (openSheet === handle) openSheet = null;
				if (options.onClose) options.onClose();
			},
		};

		popovers.set(input, handle);
		if (backdrop) {
			openSheet = handle;
			bodyOverflow = document.body.style.overflow;
			document.body.style.overflow = "hidden";
			document.body.appendChild(backdrop);
		}
		document.body.appendChild(pop);
		handle.render();
		document.addEventListener("mousedown", onOutside);
		document.addEventListener("keydown", onEscape);
		follow();
		return handle;
	}

	// opens on focus, click and ArrowDown; touch devices get no on-screen keyboard
	function bind(input, opener) {
		if (!input) return;
		input._ncOpener = opener;
		if (input._ncBound) return;
		input._ncBound = true;

		if (mediaMatches("(pointer: coarse)")) input.setAttribute("inputmode", "none");

		const openIfClosed = () => {
			if (!popovers.has(input)) input._ncOpener();
		};
		input.addEventListener("focus", openIfClosed);
		input.addEventListener("click", openIfClosed);
		input.addEventListener("keydown", (e) => {
			if (e.key !== "ArrowDown" || popovers.has(input)) return;
			e.preventDefault();
			input._ncOpener();
			const handle = popovers.get(input);
			if (handle) handle.focusGrid();
		});
	}

	window.NepaliCalendarLib = {
		open,
		bind,
		render,
		unmount,
		toADString,
		getCalendarType,
		setCalendarType,
	};
})();
