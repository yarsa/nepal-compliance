frappe.pages["nc-analytics"].on_page_load = (wrapper) => {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Analytics"), single_column: true });
	wrapper.nc_analytics = new NepalComplianceAnalytics(page);
};

frappe.pages["nc-analytics"].on_page_show = (wrapper) => wrapper.nc_analytics?.load();

const NC_ANALYTICS_COLORS = ["blue", "cyan", "orange", "green", "purple", "yellow", "pink", "red"];
const NC_LABEL_SPACE = 0.9;
const NC_BS_SHORT = {
	Baishakh: "Bai", Jestha: "Jes", Ashadh: "Asa", Shrawan: "Shr", Bhadra: "Bha", Ashwin: "Asw",
	Kartik: "Kar", Mangsir: "Man", Poush: "Pou", Magh: "Mag", Falgun: "Fal", Chaitra: "Cha",
};

class NepalComplianceAnalytics {
	constructor(page) {
		this.page = page;
		this.body = $('<div class="nc-analytics"></div>').appendTo(page.main);
		this.charts = [];
		new MutationObserver(() => this.sections && !this.body.attr("aria-busy") && this.render(this.sections)).observe(document.documentElement, {
			attributes: true,
			attributeFilter: ["data-theme"],
		});
		this.company = page.add_field({
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			change: () => this.load(),
		});
		this.fiscal_year = page.add_field({
			fieldname: "fiscal_year",
			label: __("Fiscal Year"),
			fieldtype: "Link",
			options: "Fiscal Year",
			change: () => this.load(),
		});
		page.set_secondary_action(__("Refresh"), () => this.load(), "refresh");
	}

	load() {
		const request = (this.request = {});
		if (this.body.children(".nc-analytics-section").length) this.body.addClass("nc-analytics--loading");
		else this.body.html(this.placeholder());
		this.body.attr("aria-busy", "true");
		frappe
			.xcall("nepal_compliance.analytics.get_dashboard", {
				company: this.company.get_value(),
				fiscal_year: this.fiscal_year.get_value(),
			})
			.then((data) => {
				if (request !== this.request) return;
				this.currency = data.currency;
				this.comparison = data.comparison;
				if (!this.company.get_value() && data.company) this.company.set_value(data.company);
				if (!this.fiscal_year.get_value() && data.fiscal_year) this.fiscal_year.set_value(data.fiscal_year);
				this.render(data.sections);
			})
			.catch(() => {
				if (request !== this.request) return;
				this.clear();
				this.body.removeClass("nc-analytics--loading").removeAttr("aria-busy");
				this.body.html(`<div class="nc-analytics-empty">${__("Could not load analytics.")}
					<button class="btn btn-default btn-xs nc-analytics-retry">${__("Retry")}</button></div>`);
				this.body.find(".nc-analytics-retry").on("click", () => this.load());
			});
	}

	render(sections) {
		const strip = this.body.find(".nc-analytics-tabs").scrollLeft();
		// hold the height so a refresh doesn't scroll the page back to the top
		this.body.css("min-height", this.body.outerHeight());
		this.clear();
		this.body.removeClass("nc-analytics--loading").removeAttr("aria-busy").empty();
		if (!sections.length) {
			this.body.css("min-height", "").html(`<div class="nc-analytics-empty">${__("Pick a company and fiscal year.")}</div>`);
			return;
		}
		this.sections = sections;
		if (!sections.some((section) => section.title === this.active)) this.active = sections[0].title;
		const $tabs = $('<div class="nc-analytics-tabs" role="tablist"></div>')
			.attr("aria-label", __("Analytics sections"))
			.appendTo(this.body);
		sections.forEach((section, i) => {
			$('<button type="button" class="nc-analytics-tab" role="tab" aria-controls="nc-analytics-tabpanel"></button>')
				.text(section.title)
				.on("click", () => this.select(section.title))
				.on("keydown", (e) => {
					const last = sections.length - 1;
					const to = { ArrowRight: i === last ? 0 : i + 1, ArrowLeft: i ? i - 1 : last, Home: 0, End: last }[e.key];
					if (to === undefined) return;
					e.preventDefault();
					this.select(sections[to].title, true);
				})
				.appendTo($tabs);
		});
		$tabs.scrollLeft(strip || 0);
		this.select(this.active);
		this.body.css("min-height", "");
	}

	clear() {
		clearTimeout(this.panel_timer);
		this.destroy_charts();
		this.sections = null;
	}

	destroy_charts() {
		this.charts.forEach((chart) => chart.destroy());
		this.charts = [];
	}

	select(title, focus) {
		this.active = title;
		const $tab = this.body
			.find(".nc-analytics-tab")
			.each((_, tab) => {
				const selected = tab.textContent === title;
				$(tab).attr({ "aria-selected": selected, tabindex: selected ? 0 : -1 });
			})
			.filter('[aria-selected="true"]');
		if (focus) $tab.trigger("focus")[0].scrollIntoView({ block: "nearest", inline: "nearest" });
		// arrowing through tabs only draws the one the user stops on
		clearTimeout(this.panel_timer);
		if (focus) this.panel_timer = setTimeout(() => this.show_panel(), 150);
		else this.show_panel();
	}

	show_panel() {
		const section = this.sections.find((s) => s.title === this.active);
		this.destroy_charts();
		this.body.children(".nc-analytics-section").remove();
		const $section = $(`<section class="nc-analytics-section" role="tabpanel" tabindex="0">
			<div class="nc-analytics-cards"></div>
			<div class="nc-analytics-charts"></div>
		</section>`)
			.attr({ id: "nc-analytics-tabpanel", "aria-label": section.title })
			.appendTo(this.body);
		for (const widget of section.widgets) {
			if (widget.type === "card") this.add_card($section.find(".nc-analytics-cards"), widget);
			else this.add_chart($section.find(".nc-analytics-charts"), widget);
		}
	}

	placeholder() {
		const block = (kind) => `<div class="nc-analytics-skeleton nc-analytics-skeleton--${kind}"></div>`;
		return `${block("tabs")}<section class="nc-analytics-section">
			<div class="nc-analytics-cards">${block("card").repeat(4)}</div>
			<div class="nc-analytics-charts">${block("chart")}</div>
		</section>`;
	}

	format(value, fmt) {
		if (value == null) return "–";
		if (fmt === "Currency") return format_currency(value, this.currency, 0);
		if (fmt === "Percent") return `${format_number(value, null, 1)}%`;
		if (fmt === "Float") return format_number(value, null, 1);
		return format_number(value, null, 0);
	}

	short(value) {
		const abs = Math.abs(value);
		// 0.9995 so a value that rounds up to the next unit uses it
		const units = [[1e7, __("Cr")], [1e5, __("L")], [1e3, __("K")]];
		const [size, unit] = units.find(([size]) => abs >= size * 0.9995) || [1, ""];
		return `${+(value / size).toFixed(1)}${unit}`;
	}

	add_card($parent, card) {
		const note = card.note
			? `<span class="indicator-pill ${card.indicator}">${frappe.utils.escape_html(card.note)}</span>`
			: "";
		$(`<div class="nc-analytics-card">
			<div class="nc-analytics-card-head">
				<div class="nc-analytics-card-label">${frappe.utils.escape_html(card.label)}</div>
				${note}
			</div>
			<div class="nc-analytics-card-value">${this.format(card.value, card.format)}</div>
			${this.change(card)}
			${this.sparkline(card.trend)}
		</div>`).appendTo($parent);
	}

	sparkline(values) {
		if (!values || values.length < 2 || !values.some((v) => v)) return "";
		const low = Math.min(...values, 0);
		const span = Math.max(...values) - low || 1;
		const points = values.map((v, i) => `${(i / (values.length - 1)) * 100},${29 - ((v - low) / span) * 28}`);
		return `<svg class="nc-analytics-spark" viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden="true">
			<polyline points="${points.join(" ")}" />
		</svg>`;
	}

	change(card) {
		if (!this.comparison || !card.previous || card.value == null) return "";
		const pct = ((card.value - card.previous) / Math.abs(card.previous)) * 100;
		const arrow = pct > 0 ? "▲" : pct < 0 ? "▼" : "";
		const tone = arrow && card.better ? ((pct > 0) === (card.better === "up") ? "good" : "bad") : "";
		const title = __("{0} from {1} to {2}", [
			this.format(card.previous, card.format),
			frappe.datetime.str_to_user(this.comparison.start),
			frappe.datetime.str_to_user(this.comparison.end),
		]);
		return `<div class="nc-analytics-card-change ${tone && `nc-analytics-card-change--${tone}`}" title="${frappe.utils.escape_html(title)}">
			${arrow} ${format_number(Math.abs(pct), null, 1)}% ${__("vs last year")}
		</div>`;
	}

	add_chart($parent, widget) {
		const $panel = $(`<div class="nc-analytics-panel" data-width="${widget.width}">
			<div class="nc-analytics-panel-title">${frappe.utils.escape_html(widget.title)}</div>
			<div class="nc-analytics-panel-body"></div>
		</div>`).appendTo($parent);
		const target = $panel.find(".nc-analytics-panel-body")[0];

		if (widget.type === "heatmap") {
			const points = {};
			for (const [day, count] of Object.entries(widget.points)) {
				points[frappe.datetime.str_to_obj(day).getTime() / 1000] = count;
			}
			if (!Object.keys(points).length) return this.no_data(target);
			return this.charts.push(new frappe.Chart(target, {
				type: "heatmap",
				height: 160,
				data: { dataPoints: points, start: frappe.datetime.str_to_obj(widget.start), end: frappe.datetime.str_to_obj(widget.end) },
				discreteDomains: 0,
				colors: ["--control-bg", "--blue-200", "--blue-400", "--blue-600", "--blue-800"].map((name) =>
					getComputedStyle(document.documentElement).getPropertyValue(name).trim()
				),
			}));
		}

		const has_data = widget.datasets.some((d) => d.values.some((v) => v));
		if (!widget.labels.length || !has_data) return this.no_data(target);
		if (widget.kind === "ranking") return this.add_ranking(target, widget);
		const mixed = widget.datasets.some((d) => d.chartType);
		const datasets = mixed ? widget.datasets.map((d) => ({ chartType: widget.kind, ...d })) : widget.datasets;
		const labels = this.axis_labels(widget.labels, target.clientWidth);
		const full = Object.fromEntries(labels.map((label, i) => [label, widget.labels[i]]));
		const lowest = Math.min(...widget.datasets.flatMap((d) => d.values));
		const data = { labels, datasets };
		if (widget.below_zero && lowest < 0) data.yRegions = [{ label: widget.below_zero, start: lowest, end: 0 }];
		this.charts.push(new frappe.Chart(target, {
			type: mixed ? "axis-mixed" : widget.kind,
			height: widget.kind === "percentage" ? 200 : 260,
			data,
			colors: widget.colors || NC_ANALYTICS_COLORS,
			axisOptions: {
				xIsSeries: 1,
				seriesLabelSpaceRatio: NC_LABEL_SPACE,
				shortenYAxisNumbers: 1,
				numberFormatter: (value) => this.short(value),
			},
			barOptions: { spaceRatio: 0.4 },
			tooltipOptions: {
				formatTooltipX: (label) => full[label] ?? label,
				formatTooltipY: (value) => this.format(value, widget.format),
			},
		}));
	}

	axis_labels(labels, width) {
		const months = labels.map((label) => label.split(" ")[0]);
		if (!months.every((month) => NC_BS_SHORT[month]) || new Set(months).size < months.length) return labels;
		// the chart blanks labels longer than its letter budget of 7px each
		const letters = ((width / labels.length) * NC_LABEL_SPACE) / 7;
		return letters >= Math.max(...months.map((m) => m.length)) ? months : months.map((m) => NC_BS_SHORT[m]);
	}

	add_ranking(target, widget) {
		const values = widget.datasets[0].values;
		const max = Math.max(...values);
		const rows = widget.labels.map((label, i) => {
			const name = frappe.utils.escape_html(label);
			return `<div class="nc-analytics-rank-row">
				<div class="nc-analytics-rank-name" title="${name}">${name}</div>
				<div class="nc-analytics-rank-value">${this.format(values[i], widget.format)}</div>
				<div class="nc-analytics-rank-bar"><span style="width: ${max > 0 ? Math.max((values[i] / max) * 100, 0) : 0}%"></span></div>
			</div>`;
		});
		$(target).html(`<div class="nc-analytics-rank">${rows.join("")}</div>`);
	}

	no_data(target) {
		$(target).html(`<div class="nc-analytics-empty">${__("No data for this period")}</div>`);
	}
}
