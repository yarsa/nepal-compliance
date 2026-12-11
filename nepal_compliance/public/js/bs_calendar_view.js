// Loaded through doctype_calendar_js, after the doctype's own calendar settings
(() => {
	const DOCTYPES = ["Attendance", "Leave Application"];
	const VIEW_KEY = "nc_calendar_view";
	const pad = (n) => String(n).padStart(2, "0");

	function date_display() {
		return frappe.boot.date_display || (frappe.boot.use_ad_date ? "AD Only" : "BS Primary");
	}

	function to_bs(date) {
		const [year, month, day] = NepaliFunctions.AD2BS(date.format("YYYY-MM-DD"), false).split("-").map(Number);
		return { year, month, day };
	}

	function bs_month_start(year, month) {
		if (month < 1) [year, month] = [year - 1, 12];
		if (month > 12) [year, month] = [year + 1, 1];
		return moment.utc(NepaliFunctions.BS2AD(`${year}-${pad(month)}-01`));
	}

	function bs_month(date) {
		const { year, month } = to_bs(date);
		const start = bs_month_start(year, month);
		return { year, month, start, end: start.clone().add(NepaliDateLib.getMonthLength(year, month - 1), "days") };
	}

	function bs_month_name(month) {
		return NepaliDateLib.MONTH_NAMES_NE_BS[month - 1];
	}

	const ne = (n) => NepaliDateLib.formatNumber(n, "ne");
	const WEEKDAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];

	// whole weeks around the BS month
	function visible_range(current) {
		const { start, end } = bs_month(current);
		const first_day = frappe.datetime.get_first_day_of_the_week_index();
		return {
			start: start.clone().subtract((start.day() - first_day + 7) % 7, "days"),
			end: end.clone().add((first_day - end.day() + 7) % 7, "days"),
		};
	}

	function step(button, direction) {
		const $cal = $(button).closest(".fc");
		if ($cal.fullCalendar("getView").name !== "bsMonth") {
			$cal.fullCalendar(direction > 0 ? "next" : "prev");
			return;
		}
		let { year, month } = to_bs($cal.fullCalendar("getDate"));
		month += direction;
		if (month < 1) [year, month] = [year - 1, 12];
		if (month > 12) [year, month] = [year + 1, 1];
		const { minYear, maxYear } = NepaliDateLib.NepaliCalendar;
		if (year < minYear || year > maxYear) return;
		$cal.fullCalendar("gotoDate", bs_month_start(year, month));
	}

	function secondary(text) {
		return $('<span class="nc-cal-secondary">').text(text);
	}

	function label_days(view, element) {
		const $cal = element.closest(".fc");
		const bs_view = view.name === "bsMonth";
		const shown = bs_view && bs_month($cal.fullCalendar("getDate"));

		element.find(".fc-day-top[data-date]").each(function () {
			const ad = moment.utc(this.dataset.date);
			const bs = to_bs(ad);
			// Frappe wraps day numbers only on the first render, so keep one layout of our own
			const $number = $(this).find(".fc-day-number").wrap('<div class="nc-cal-day"></div>');
			if (bs_view) {
				$number.text(ne(bs.day));
				$number.after(secondary(ad.date() === 1 ? ad.format("MMM D") : ad.date()));
				if (ad.isBefore(shown.start) || !ad.isBefore(shown.end)) {
					$cal.find(`[data-date="${this.dataset.date}"]`).addClass("fc-other-month");
				}
			} else {
				$number.after(secondary(bs.day === 1 ? `${bs_month_name(bs.month)} ${ne(1)}` : ne(bs.day)));
			}
		});

		element.find("th.fc-day-header[data-date]").each(function () {
			const bs = to_bs(moment.utc(this.dataset.date));
			$(this).append(secondary(`${bs_month_name(bs.month)} ${ne(bs.day)}`));
		});

		if (bs_view) {
			$cal.find(".fc-toolbar h2").text(`${bs_month_name(shown.month)} ${ne(shown.year)}`);
			element.find("th.fc-day-header").each(function () {
				const day = WEEKDAYS.findIndex((name) => this.classList.contains(`fc-${name}`));
				if (day >= 0) $(this).text(NepaliDateLib.WEEKDAY_SHORT_NE[day]);
			});
		}
		// keep Frappe's icon, swap only the label
		const $today = $cal.find(".fc-today-button");
		$today.contents().filter((i, node) => node.nodeType === Node.TEXT_NODE).remove();
		$today.append(document.createTextNode(bs_view ? "आज" : __("Today")));
		if (bs_view) {
			// the padded weeks hide today's BS month from FullCalendar's own check
			const now = to_bs($cal.fullCalendar("getNow"));
			const current = now.year === shown.year && now.month === shown.month;
			$today.prop("disabled", current).toggleClass("fc-state-disabled", current);
		}
		$cal.find(".fc-ncPrev-button:not(:has(svg))").html(frappe.utils.icon("left"));
		$cal.find(".fc-ncNext-button:not(:has(svg))").html(frappe.utils.icon("right"));
	}

	function bs_header(header) {
		const swap = (part) =>
			(part || "")
				.replace(/\bprev\b/, "ncPrev")
				.replace(/\bnext\b/, "ncNext")
				.replace(/\bmonth\b/, "bsMonth,month");
		return { left: swap(header.left), center: swap(header.center), right: swap(header.right) };
	}

	function add_bs_calendar(doctype) {
		const settings = frappe.views.calendar[doctype];
		if (!settings || settings.nc_bs_calendar || date_display() === "AD Only") return;
		settings.nc_bs_calendar = true;

		const options = settings.options || {};
		const stored = localStorage.getItem(VIEW_KEY);
		settings.options = Object.assign({}, options, {
			header: bs_header(options.header || { left: "prev,title,next", right: "today,month" }),
			defaultView: ["bsMonth", "month"].includes(stored)
				? stored
				: date_display() === "BS Primary" ? "bsMonth" : "month",
			views: { bsMonth: { type: "basic", visibleRange: visible_range } },
			customButtons: {
				ncPrev: { text: "‹", click() { step(this, -1); } },
				ncNext: { text: "›", click() { step(this, 1); } },
			},
			buttonText: {
				today: __("Today"),
				month: __("AD Month"),
				bsMonth: __("BS Month"),
				week: __("Week"),
				day: __("Day"),
			},
			viewRender(view, element) {
				try {
					if (["bsMonth", "month"].includes(view.name)) localStorage.setItem(VIEW_KEY, view.name);
				} catch (e) {
					// the view preference is a convenience
				}
				label_days(view, element);
			},
		});
	}

	DOCTYPES.forEach(add_bs_calendar);
})();
