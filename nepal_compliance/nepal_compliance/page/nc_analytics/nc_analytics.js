frappe.pages["nc-analytics"].on_page_load = (wrapper) => {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Analytics"), single_column: true });
	wrapper.nc_analytics = new NepalComplianceAnalytics(page);
};

frappe.pages["nc-analytics"].on_page_show = (wrapper) => wrapper.nc_analytics?.load();

const NC_ANALYTICS_COLORS = ["blue", "cyan", "orange", "green", "purple", "yellow", "pink", "red"];

class NepalComplianceAnalytics {
	constructor(page) {
		this.page = page;
		this.body = $('<div class="nc-analytics"></div>').appendTo(page.main);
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
		else this.body.html(`<div class="nc-analytics-empty">${__("Loading...")}</div>`);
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
				this.body.removeClass("nc-analytics--loading");
				this.body.html(`<div class="nc-analytics-empty">${__("Could not load analytics.")}
					<button class="btn btn-default btn-xs nc-analytics-retry">${__("Retry")}</button></div>`);
				this.body.find(".nc-analytics-retry").on("click", () => this.load());
			});
	}

	render(sections) {
		this.body.removeClass("nc-analytics--loading").empty();
		if (!sections.length) {
			this.body.html(`<div class="nc-analytics-empty">${__("Pick a company and fiscal year.")}</div>`);
			return;
		}
		for (const section of sections) {
			const $section = $(`<section class="nc-analytics-section">
				<h5 class="nc-analytics-title">${frappe.utils.escape_html(section.title)}</h5>
				<div class="nc-analytics-cards"></div>
				<div class="nc-analytics-charts"></div>
			</section>`).appendTo(this.body);
			for (const widget of section.widgets) {
				if (widget.type === "card") this.add_card($section.find(".nc-analytics-cards"), widget);
				else this.add_chart($section.find(".nc-analytics-charts"), widget);
			}
		}
	}

	format(value, fmt) {
		if (fmt === "Currency") return format_currency(value, this.currency, 0);
		if (fmt === "Percent") return `${format_number(value, null, 1)}%`;
		if (fmt === "Float") return format_number(value, null, 1);
		return format_number(value, null, 0);
	}

	add_card($parent, card) {
		const indicator = card.indicator ? `nc-analytics-card--${card.indicator}` : "";
		$(`<div class="nc-analytics-card ${indicator}">
			<div class="nc-analytics-card-label">${frappe.utils.escape_html(card.label)}</div>
			<div class="nc-analytics-card-value">${this.format(card.value, card.format)}</div>
			${this.change(card)}
		</div>`).appendTo($parent);
	}

	change(card) {
		if (!this.comparison || !card.previous) return "";
		const pct = ((card.value - card.previous) / Math.abs(card.previous)) * 100;
		const arrow = pct > 0 ? "▲" : pct < 0 ? "▼" : "";
		const title = __("{0} from {1} to {2}", [
			this.format(card.previous, card.format),
			frappe.datetime.str_to_user(this.comparison.start),
			frappe.datetime.str_to_user(this.comparison.end),
		]);
		return `<div class="nc-analytics-card-change" title="${frappe.utils.escape_html(title)}">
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
			return new frappe.Chart(target, {
				type: "heatmap",
				height: 160,
				data: { dataPoints: points, start: frappe.datetime.str_to_obj(widget.start), end: frappe.datetime.str_to_obj(widget.end) },
				discreteDomains: 0,
			});
		}

		const has_data = widget.datasets.some((d) => d.values.some((v) => v));
		if (!widget.labels.length || !has_data) return this.no_data(target);
		if (widget.kind === "ranking") return this.add_ranking(target, widget);
		const mixed = widget.datasets.some((d) => d.chartType);
		const datasets = mixed ? widget.datasets.map((d) => ({ chartType: widget.kind, ...d })) : widget.datasets;
		new frappe.Chart(target, {
			type: mixed ? "axis-mixed" : widget.kind,
			height: widget.kind === "percentage" ? 200 : 260,
			data: { labels: widget.labels, datasets },
			colors: widget.colors || NC_ANALYTICS_COLORS,
			axisOptions: { xIsSeries: 1, shortenYAxisNumbers: 1 },
			barOptions: { spaceRatio: 0.4 },
			tooltipOptions: { formatTooltipY: (value) => this.format(value, widget.format) },
		});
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
