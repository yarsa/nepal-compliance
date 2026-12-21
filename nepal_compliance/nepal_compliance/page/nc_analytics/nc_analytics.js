frappe.pages["nc-analytics"].on_page_load = (wrapper) => {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Analytics"), single_column: false });
	wrapper.nc_analytics = new NepalComplianceAnalytics(page);
	$(wrapper).on("hide", () => (wrapper.nc_analytics.left = true));
};

frappe.pages["nc-analytics"].on_page_show = (wrapper) => wrapper.nc_analytics?.show();

const NC_ANALYTICS_COLORS = ["blue", "cyan", "orange", "green", "purple", "yellow", "pink", "red"];
const NC_LABEL_SPACE = 0.9;
const NC_BS_SHORT = {
	Baishakh: "Bai", Jestha: "Jes", Ashadh: "Asa", Shrawan: "Shr", Bhadra: "Bha", Ashwin: "Asw",
	Kartik: "Kar", Mangsir: "Man", Poush: "Pou", Magh: "Mag", Falgun: "Fal", Chaitra: "Cha",
};
const NC_SECTION_ICONS = {
	sales: "sell", "ird-cbms": "integration", purchases: "buying",
	"vat-and-tds": "accounting", payroll: "hr", compliance: "permission",
};

class NepalComplianceAnalytics {
	constructor(page) {
		this.page = page;
		this.nav = $('<div class="standard-sidebar nc-analytics-nav"></div>').appendTo(page.sidebar);
		this.body = $('<div class="nc-analytics"></div>').appendTo(page.main);
		this.charts = [];
		this.targets = [];
		this.body.on("click", "[data-target]", (e) => this.open(this.targets[e.currentTarget.dataset.target]));
		new MutationObserver(() => this.data && !this.body.attr("aria-busy") && this.render()).observe(document.documentElement, {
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

	show() {
		// switching sections reuses the figures; coming back from another page asks the server again
		if (!this.left && (this.data || this.request)) return this.data && this.render();
		this.left = false;
		this.load();
	}

	load() {
		// latest names the newest request; request is cleared once it settles, for the loading look
		const request = (this.request = this.latest = {});
		if (this.data) this.body.addClass("nc-analytics--loading");
		else this.body.html(this.placeholder());
		this.body.attr("aria-busy", "true");
		frappe
			.xcall("nepal_compliance.analytics.get_dashboard", {
				company: this.company.get_value(),
				fiscal_year: this.fiscal_year.get_value(),
			})
			.then((data) => {
				if (request !== this.latest) return;
				this.request = null;
				for (const section of data.sections) section.slug = frappe.scrub(section.title).replace(/_/g, "-");
				this.data = data;
				this.currency = data.currency;
				this.comparison = data.comparison;
				this.plot_months = data.plot_months;
				// full months so far, 0 in the year's first month; null for a closed or future year
				this.months = data.plot_months == null ? null : data.plot_months - 1;
				if (!this.company.get_value() && data.company) this.company.set_value(data.company);
				if (!this.fiscal_year.get_value() && data.fiscal_year) this.fiscal_year.set_value(data.fiscal_year);
				this.render();
			})
			.catch(() => {
				if (request !== this.latest) return;
				this.request = null;
				this.data = null;
				this.destroy_charts();
				this.nav.empty();
				this.body.removeClass("nc-analytics--loading").removeAttr("aria-busy");
				this.body.html(`<div class="nc-analytics-empty">${__("Could not load analytics.")}
					<button class="btn btn-default btn-xs nc-analytics-retry">${__("Retry")}</button></div>`);
				this.body.find(".nc-analytics-retry").on("click", () => this.load());
			});
	}

	render() {
		const sections = this.data.sections;
		const slug = frappe.get_route()[1];
		const section = slug && sections.find((s) => s.slug === slug);
		// hold the height so a refresh doesn't scroll the page back to the top
		this.body.css("min-height", this.body.outerHeight());
		this.destroy_charts();
		this.targets = [];
		this.body.empty();
		// cached figures shown while a new request runs must still look stale
		if (!this.request) this.body.removeClass("nc-analytics--loading").removeAttr("aria-busy");
		this.render_nav(section);
		this.page.set_title(section ? section.title : __("Analytics"));
		if (!sections.length) this.body.html(this.blank(__("Pick a company and fiscal year.")));
		else if (slug && !section) this.body.html(this.blank(__("Your roles don't let you read the records behind this section.")));
		else if (section) this.view_section(section);
		else this.view_overview(sections);
		this.body.css("min-height", "");
	}

	render_nav(current) {
		const item = (href, icon, label, count, selected) => `
			<a class="standard-sidebar-item ${selected ? "selected" : ""}" href="/app/nc-analytics${href}">
				<span class="sidebar-item-icon">${frappe.utils.icon(icon, "md")}</span>
				<span class="sidebar-item-label">${frappe.utils.escape_html(label)}</span>
				${count ? `<span class="nc-analytics-nav-count">${count}</span>` : ""}
			</a>`;
		const sections = this.data.sections;
		const flagged = (s) => this.cards(s).filter((c) => this.flagged(c)).length;
		const total = sections.reduce((n, s) => n + flagged(s), 0);
		this.nav.html(`
			<div class="standard-sidebar-section">${item("", "dashboard", __("Overview"), total, !current)}</div>
			${sections.length ? `<div class="standard-sidebar-section">
				<div class="standard-sidebar-label">${__("Sections")}</div>
				${sections.map((s) => item(`/${s.slug}`, NC_SECTION_ICONS[s.slug] || "chart", s.title, flagged(s), s === current)).join("")}
			</div>` : ""}`);
	}

	view_overview(sections) {
		const kpis = sections
			.map((section) => {
				const cards = this.cards(section);
				const card = cards.find((c) => c.better && c.trend) || cards.find((c) => c.trend);
				return card && { card, href: section.slug, caption: section.title };
			})
			.filter(Boolean)
			.slice(0, 4);
		const flags = sections.flatMap((section) => this.cards(section).filter((c) => this.flagged(c)).map((card) => ({ section, card })));
		flags.sort((a, b) => (a.card.indicator === "red" ? 0 : 1) - (b.card.indicator === "red" ? 0 : 1));

		const money = { type: "chart", kind: "bar", title: __("Money In and Out"), labels: [], datasets: [], format: "Currency" };
		const seen = new Set();
		for (const section of sections) {
			const chart = section.widgets.find((w) => w.kind === "bar" && w.format === "Currency" && this.monthly(w.labels));
			const first = chart?.datasets[0];
			if (!first || seen.has(first.name)) continue;
			chart.datasets.forEach((d) => seen.add(d.name));
			money.labels = chart.labels;
			money.datasets.push({ name: first.name, values: first.values });
		}
		const widgets = [
			...(money.datasets.length ? [money] : []),
			...sections.flatMap((s) => s.widgets.filter((w) => w.kind === "ranking" || (w.kind === "donut" && w.colors))),
		];

		this.body.append(this.kpis(kpis));
		if (flags.length) this.body.append(this.attention(flags, true));
		this.body.append(this.bento(widgets));
		this.draw();
	}

	view_section(section) {
		const all = this.cards(section);
		const score = (c) => (c.trend ? 2 : 0) + (c.previous != null ? 1 : 0);
		const top = [...all]
			.sort((a, b) => score(b) - score(a))
			.filter((c) => !this.flagged(c) || score(c))
			.slice(0, 4);
		const rest = all.filter((c) => !top.includes(c) && !this.flagged(c));
		const flags = all.filter((c) => this.flagged(c)).map((card) => ({ section, card }));
		const widgets = section.widgets.filter((w) => w.type !== "card");
		if (rest.length) widgets.push({ type: "figures", title: __("Other Figures"), items: rest });

		if (top.length) this.body.append(this.kpis(all.filter((c) => top.includes(c)).map((card) => ({ card }))));
		if (flags.length) this.body.append(this.attention(flags, false));
		if (widgets.length) this.body.append(this.bento(widgets));
		this.draw();
	}

	kpis(items) {
		const tiles = items.map(({ card, href, caption }) => {
			// a section link wins; otherwise a card's own link, e.g. the VAT credit to its report
			const target = !href && card.link ? this.targets.push(card.link) - 1 : null;
			const tag = href ? "a" : target != null ? "button" : "div";
			const dot = card.indicator ? `<span class="nc-analytics-dot nc-analytics-dot--${card.indicator}"></span>` : "";
			const change = this.change(card);
			const progress = card.format === "Percent" && card.value != null
				? `<div class="nc-analytics-progress"><span style="width: ${Math.min(Math.max(card.value, 0), 100)}%"></span></div>`
				: "";
			const meta = change || (caption ? `<span>${frappe.utils.escape_html(caption)}</span>` : "");
			const attrs = href ? `href="/app/nc-analytics/${href}"` : target != null ? `type="button" data-target="${target}"` : "";
			return `<${tag} class="nc-analytics-kpi" ${attrs}>
				<div class="nc-analytics-kpi-label">${frappe.utils.escape_html(card.label)}${dot}</div>
				<div class="nc-analytics-kpi-value">${this.format(card.value, card.format)}</div>
				${meta ? `<div class="nc-analytics-kpi-meta">${meta}</div>` : ""}
				${progress}
				${this.sparkline(card.trend)}
			</${tag}>`;
		});
		return `<div class="nc-analytics-kpis" data-count="${items.length}">${tiles.join("")}</div>`;
	}

	attention(flags, overview) {
		const columns = [
			{ red: true, title: __("Urgent"), hint: __("Fix now"), empty: __("All clear") },
			{ red: false, title: __("Warning"), hint: __("Check soon"), empty: __("All clear") },
		];
		const tile = ({ section, card }) => {
			const target = card.link || (overview && { section: section.slug });
			const index = target ? this.targets.push(target) - 1 : null;
			const opens = card.link && __("Opens {0}", [__(card.link.report || card.link.doctype)]);
			const tag = target ? "button" : "div";
			return `<${tag} class="nc-analytics-tile" ${target ? `type="button" data-target="${index}"` : ""} ${opens ? `title="${frappe.utils.escape_html(opens)}"` : ""}>
				<span class="nc-analytics-tile-top">
					${frappe.utils.icon(NC_SECTION_ICONS[section.slug] || "chart", "xs")}
					<span>${frappe.utils.escape_html((overview ? section.title : card.note) || "")}</span>
					${card.link ? frappe.utils.icon("arrow-up-right", "xs") : ""}
				</span>
				<span class="nc-analytics-tile-value">${this.format(card.value, card.format)}</span>
				<span class="nc-analytics-tile-label">${frappe.utils.escape_html(card.label)}${overview && card.note ? ` · ${frappe.utils.escape_html(card.note)}` : ""}</span>
			</${tag}>`;
		};
		const html = columns.map((col) => {
			const items = flags.filter((f) => (f.card.indicator === "red") === col.red);
			return `<div class="nc-analytics-urgency nc-analytics-urgency--${col.red ? "red" : "orange"}">
				<div class="nc-analytics-urgency-head">
					<span class="nc-analytics-dot nc-analytics-dot--${col.red ? "red" : "orange"}"></span>
					<span class="nc-analytics-urgency-title">${col.title}</span>
					<span class="nc-analytics-urgency-count">${items.length}</span>
					<span class="nc-analytics-urgency-hint">${col.hint}</span>
				</div>
				${items.length
					? `<div class="nc-analytics-tiles">${items.map(tile).join("")}</div>`
					: `<div class="nc-analytics-clear">${frappe.utils.icon("tick", "sm")} ${col.empty}</div>`}
			</div>`;
		});
		return `<section>
			<h2 class="nc-analytics-heading">${__("Important")} <span>${flags.length}</span></h2>
			<div class="nc-analytics-urgencies">${html.join("")}</div>
		</section>`;
	}

	open(target) {
		if (target.section) frappe.set_route("nc-analytics", target.section);
		else if (target.report) frappe.set_route("query-report", target.report, target.filters);
		else frappe.set_route("List", target.doctype, target.filters);
	}

	bento(widgets) {
		this.pending = [];
		const panels = this.layout(widgets).map(({ widget, span }) => {
			const id = `nc-analytics-${frappe.utils.get_random(8)}`;
			this.pending.push({ id, widget });
			const subtitle = widget.type === "figures" || this.empty(widget) ? "" : this.insight(widget);
			return `<section class="nc-analytics-panel" style="grid-column: span ${span}">
				<div class="nc-analytics-panel-title">${frappe.utils.escape_html(widget.title)}</div>
				${subtitle ? `<div class="nc-analytics-panel-subtitle">${frappe.utils.escape_html(subtitle)}</div>` : ""}
				<div class="nc-analytics-panel-body" id="${id}"></div>
			</section>`;
		});
		return `<div class="nc-analytics-bento">${panels.join("")}</div>`;
	}

	draw() {
		for (const { id, widget } of this.pending || []) this.add_chart(document.getElementById(id), widget);
		this.pending = [];
	}

	// rows of three: a month chart takes two, a breakdown one, a calendar the whole row;
	// a gap is filled by the next piece that fits, else the last piece in the row stretches
	layout(widgets) {
		const span = (w) => {
			if (w.type === "heatmap") return 3;
			if (w.type === "figures") return w.items.length > 3 ? 2 : 1;
			if (w.kind === "percentage") return 2;
			return this.monthly(w.labels) ? 2 : 1;
		};
		const queue = [...widgets];
		const placed = [];
		while (queue.length) {
			let room = 3;
			const row = [];
			while (room && queue.length) {
				const i = queue.findIndex((w) => span(w) <= room);
				if (i < 0) break;
				const [widget] = queue.splice(i, 1);
				row.push({ widget, span: span(widget) });
				room -= span(widget);
			}
			if (!row.length) {
				row.push({ widget: queue.shift(), span: 3 });
				room = 0;
			}
			row[row.length - 1].span += room;
			placed.push(...row);
		}
		return placed;
	}

	insight(widget) {
		if (widget.type === "heatmap") {
			const by_day = [0, 0, 0, 0, 0, 0, 0];
			for (const [day, count] of Object.entries(widget.points)) by_day[frappe.datetime.str_to_obj(day).getDay()] += count;
			const busiest = moment().day(by_day.indexOf(Math.max(...by_day))).format("dddd");
			return __("{0} active days, busiest on {1}", [Object.keys(widget.points).length, busiest]);
		}
		const values = widget.datasets[0].values;
		const total = values.reduce((a, b) => a + b, 0);
		const share = (part) => (total ? Math.round((part / total) * 100) : 0);
		if (widget.kind === "ranking") return __("Top 3 make {0}% of the total", [share(values.slice(0, 3).reduce((a, b) => a + b, 0))]);
		if (widget.kind === "donut" || widget.kind === "percentage") {
			const top = values.indexOf(Math.max(...values));
			return __("{0} is {1}%", [widget.labels[top], share(values[top])]);
		}
		if (!this.monthly(widget.labels)) return __("{0} in total", [this.format(total, widget.format)]);
		const count = this.months ?? widget.labels.length;
		if (!count) return "";
		const month = (i) => widget.labels[i].split(" ")[0];
		const negative = widget.datasets.find((d) => d.values.slice(0, count).some((v) => v < 0));
		if (negative) {
			const months = negative.values.slice(0, count).map((v, i) => (v < 0 ? month(i) : null)).filter(Boolean).join(", ");
			return widget.below_zero ? __("{0} in {1}", [widget.below_zero, months]) : __("{0} below zero in {1}", [negative.name, months]);
		}
		const so_far = values.slice(0, count);
		const peak = so_far.indexOf(Math.max(...so_far));
		const amount = widget.format === "Currency" ? `${get_currency_symbol(this.currency) || ""} ${this.short(so_far[peak])}`.trim() : this.format(so_far[peak], widget.format);
		return __("Highest in {0}, {1}", [month(peak), amount]);
	}

	cards(section) {
		return section.widgets.filter((w) => w.type === "card");
	}

	flagged(card) {
		return ["red", "orange"].includes(card.indicator) && !!card.value;
	}

	monthly(labels) {
		return !!labels?.length && labels.every((label) => NC_BS_SHORT[label.split(" ")[0]]);
	}

	empty(widget) {
		if (widget.type === "figures") return false;
		if (widget.type === "heatmap") return !Object.keys(widget.points).length;
		return !widget.labels.length || !widget.datasets.some((d) => d.values.some((v) => v));
	}

	destroy_charts() {
		this.charts.forEach((chart) => chart.destroy());
		this.charts = [];
	}

	placeholder() {
		const block = (kind) => `<div class="nc-analytics-skeleton nc-analytics-skeleton--${kind}"></div>`;
		return `<div class="nc-analytics-kpis" data-count="4">${block("card").repeat(4)}</div>
			${block("rows")}
			<div class="nc-analytics-bento">${block("chart")}</div>`;
	}

	blank(text) {
		return `<div class="nc-analytics-empty">${text}</div>`;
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

	sparkline(values) {
		const points = values || [];
		if (points.length < 2 || !points.some((v) => v)) return "";
		const low = Math.min(...points, 0);
		const span = Math.max(...points) - low || 1;
		const xy = points.map((v, i) => `${(i / (points.length - 1)) * 100},${30 - ((v - low) / span) * 26}`);
		return `<svg class="nc-analytics-spark" viewBox="0 0 100 32" preserveAspectRatio="none" aria-hidden="true">
			<polygon points="0,32 ${xy.join(" ")} 100,32" />
			<polyline points="${xy.join(" ")}" />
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
		return `<span class="nc-analytics-change ${tone && `nc-analytics-change--${tone}`}" title="${frappe.utils.escape_html(title)}">${arrow} ${format_number(Math.abs(pct), null, 1)}%</span>
			<span>${__("vs last year")}</span>`;
	}

	add_chart(target, widget) {
		if (!target) return;
		if (widget.type === "figures") return this.add_figures(target, widget);
		if (this.empty(widget)) return this.no_data(target);

		if (widget.type === "heatmap") {
			const points = {};
			for (const [day, count] of Object.entries(widget.points)) {
				points[frappe.datetime.str_to_obj(day).getTime() / 1000] = count;
			}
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

		if (widget.kind === "ranking") return this.add_ranking(target, widget);
		const count = this.monthly(widget.labels) && this.plot_months ? this.plot_months : widget.labels.length;
		const trimmed = widget.datasets.map((d) => ({ ...d, values: d.values.slice(0, count) }));
		const mixed = trimmed.some((d) => d.chartType);
		const datasets = mixed ? trimmed.map((d) => ({ chartType: widget.kind, ...d })) : trimmed;
		const labels = this.axis_labels(widget.labels.slice(0, count), target.clientWidth);
		const full = Object.fromEntries(labels.map((label, i) => [label, widget.labels[i]]));
		const lowest = Math.min(...trimmed.flatMap((d) => d.values));
		const data = { labels, datasets };
		if (widget.below_zero && lowest < 0) data.yRegions = [{ label: "", start: lowest, end: 0 }];
		const round = widget.kind === "donut" || widget.kind === "percentage";
		const chart = new frappe.Chart(target, {
			type: mixed ? "axis-mixed" : widget.kind,
			height: widget.kind === "percentage" ? 80 : widget.kind === "donut" ? 200 : 240,
			data,
			colors: widget.colors || NC_ANALYTICS_COLORS,
			maxSlices: round ? 6 : undefined,
			showLegend: round ? 0 : 1,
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
		});
		this.charts.push(chart);
		if (round) this.add_legend(target, chart, widget);
	}

	// the chart's own legend clips long names, so list the slices below it
	add_legend(target, chart, widget) {
		const { labels, sliceTotals, grandTotal } = chart.state;
		const rows = labels.map((label, i) => !sliceTotals[i] ? "" : `<div class="nc-analytics-legend-row">
			<span class="nc-analytics-dot" style="background: ${chart.colors[i]}"></span>
			<span class="nc-analytics-legend-label" title="${frappe.utils.escape_html(label)}">${frappe.utils.escape_html(label)}</span>
			<span class="nc-analytics-legend-value">${this.format(sliceTotals[i], widget.format)}</span>
			<span class="nc-analytics-legend-share">${grandTotal ? Math.round((sliceTotals[i] / grandTotal) * 100) : 0}%</span>
		</div>`);
		$(target).append(`<div class="nc-analytics-legend">${rows.join("")}</div>`);
	}

	axis_labels(labels, width) {
		if (!this.monthly(labels)) return labels;
		const months = labels.map((label) => label.split(" ")[0]);
		if (new Set(months).size < months.length) return labels;
		// the chart blanks labels longer than its letter budget of 7px each
		const letters = ((width / labels.length) * NC_LABEL_SPACE) / 7;
		return letters >= Math.max(...months.map((m) => m.length)) ? months : months.map((m) => NC_BS_SHORT[m]);
	}

	add_ranking(target, widget) {
		const values = widget.datasets[0].values;
		const max = Math.max(...values);
		const total = values.reduce((a, b) => a + b, 0);
		const rows = widget.labels.map((label, i) => {
			const name = frappe.utils.escape_html(label);
			return `<li class="nc-analytics-rank-row ${i >= 5 ? "hide" : ""}">
				<span class="nc-analytics-rank-place">${i + 1}</span>
				<span class="nc-analytics-rank-name" title="${name}">${name}</span>
				<span class="nc-analytics-rank-value">${this.format(values[i], widget.format)}</span>
				<span class="nc-analytics-rank-bar"><span style="width: ${max > 0 ? Math.max((values[i] / max) * 100, 0) : 0}%"></span></span>
				<span class="nc-analytics-rank-share">${total ? Math.round((values[i] / total) * 100) : 0}%</span>
			</li>`;
		});
		const more = rows.length > 5 ? `<button type="button" class="btn btn-link btn-xs nc-analytics-rank-more">${__("Show all {0}", [rows.length])}</button>` : "";
		$(target).html(`<ol class="nc-analytics-rank">${rows.join("")}</ol>${more}`);
		$(target).find(".nc-analytics-rank-more").on("click", (e) => {
			$(target).find(".nc-analytics-rank-row").removeClass("hide");
			$(e.currentTarget).remove();
		});
	}

	add_figures(target, widget) {
		const rows = widget.items.map((card) => `<div class="nc-analytics-figure">
			<span>${frappe.utils.escape_html(card.label)}</span>
			<span>${this.format(card.value, card.format)}</span>
		</div>`);
		$(target).html(rows.join(""));
	}

	no_data(target) {
		$(target).html(`<div class="nc-analytics-empty">${__("No data for this period")}</div>`);
	}
}
