frappe.provide("nepal_compliance.home");

(() => {
	const COLORS = ["blue", "cyan", "orange", "green", "purple"];
	const ICONS = ["arrow-up-right", "refresh", "accounting", "right"];
	const SHORT = {
		Baishakh: "Bai", Jestha: "Jes", Ashadh: "Asa", Shrawan: "Shr", Bhadra: "Bha", Ashwin: "Asw",
		Kartik: "Kar", Mangsir: "Man", Poush: "Pou", Magh: "Mag", Falgun: "Fal", Chaitra: "Cha",
	};
	const esc = (text) => frappe.utils.escape_html(text == null ? "" : String(text));

	class Home {
		constructor(root) {
			this.root = root;
			this.charts = [];
			this.targets = [];
			// the block lives in a shadow root, which can't see the page's icon sprite or this file's styles
			const sprite = document.createElementNS("http://www.w3.org/2000/svg", "svg");
			sprite.setAttribute("style", "display: none");
			for (const name of ICONS) {
				const symbol = document.getElementById(`icon-${name}`);
				if (symbol) sprite.appendChild(symbol.cloneNode(true));
			}
			const css = document.createElement("link");
			css.rel = "stylesheet";
			css.href = `/assets/nepal_compliance/css/nc_home.css?v=${frappe.boot.versions?.nepal_compliance || ""}`;
			root.append(sprite, css);
			// the cards carry their own borders, so drop the workspace widget's box around them
			const box = root.host.closest(".widget");
			if (box) Object.assign(box.style, { border: "0", padding: "0", background: "none", boxShadow: "none" });
			this.body = $(root.querySelector(".nc-home"));
			this.body.on("click", "[data-target]", (e) => this.open(this.targets[e.currentTarget.dataset.target]));
			this.body.on("click", "[data-retry]", () => this.load());
			// the page's [data-theme] can't reach into the shadow root, so copy it onto the block
			const set_theme = () => this.body.attr("data-theme", document.documentElement.dataset.theme || "light");
			set_theme();
			const theme = (this.theme = new MutationObserver(() => {
				if (!root.host.isConnected) return theme.disconnect();
				set_theme();
				if (this.data) this.render();
			}));
			theme.observe(document.documentElement, {
				attributes: true,
				attributeFilter: ["data-theme"],
			});
			this.load();
		}

		dispose() {
			this.theme.disconnect();
			this.charts.forEach((chart) => chart.destroy());
			this.charts = [];
		}

		load() {
			this.body.html(this.placeholder());
			frappe
				.xcall("nepal_compliance.home.get_home")
				.then((data) => {
					this.data = data;
					this.render();
				})
				.catch(() => {
					this.data = null;
					this.body.html(`<div class="nc-home-empty">${__("Could not load the figures.")}
						<button type="button" class="btn btn-default btn-xs" data-retry>${__("Try again")}</button></div>`);
				})
				.finally(() => this.tiles());
		}

		tiles() {
			// the workspace's own shortcuts sit outside the block; give them icons and the tile style
			const page = this.root.host.closest(".codex-editor") || document;
			for (const s of frappe.workspace?.page_data?.shortcuts?.items || []) {
				const box = page.querySelector(`.shortcut-widget-box[data-widget-name="${CSS.escape(s.name)}"]`);
				if (!box || box.classList.contains("nc-tile")) continue;
				box.classList.add("nc-tile");
				box.querySelector(".widget-title")?.prepend($(frappe.utils.icon(s.icon || "file", "sm"))[0]);
			}
		}

		render() {
			const data = this.data;
			this.charts.forEach((chart) => chart.destroy());
			this.charts = [];
			this.targets = [];
			if (data.empty) return this.body.html(`<div class="nc-home-empty">${__("Set a default company and add a fiscal year that covers today to see figures here.")}</div>`);
			const cards = [...data.cards];
			const sync = data.attention.sync;
			if (data.vat_return && sync) {
				cards.push({
					label: __("CBMS Failed"),
					value: sync.failed,
					format: "Int",
					indicator: sync.failed ? "red" : null,
					period: data.fiscal_year,
					// "All sent" only when every invoice went through
					caption: sync.not_sent ? __("{0} not sent", [sync.not_sent]) : !sync.failed && sync.synced ? __("All sent") : null,
					link: data.attention.flags.find((f) => f.indicator === "red" && f.link?.filters?.cbms_status)?.link,
				});
			}
			const side = this.attention();
			this.body.html(`
				${cards.length ? `<div class="nc-home-cards" data-count="${cards.length}">${cards.map((c) => this.card(c)).join("")}</div>` : ""}
				${data.vat_return ? this.vat(data.vat_return) : ""}
				${data.charts.length || side ? `<div class="nc-home-grid ${side ? "" : "nc-home-grid--wide"}">
					<div class="nc-home-charts">${data.charts.map((c, i) => this.panel(c, i)).join("")}</div>
					${side}
				</div>` : ""}`);
			data.charts.forEach((c, i) => this.chart(this.root.getElementById(`nc-home-chart-${i}`), c));
		}

		card(c) {
			const target = c.link ? this.targets.push(c.link) - 1 : null;
			const pct = c.previous ? ((c.value - c.previous) / Math.abs(c.previous)) * 100 : null;
			const tone = pct && c.better ? ((pct > 0) === (c.better === "up") ? "good" : "bad") : "";
			const meta = pct != null
				? `<span class="nc-home-change nc-home-change--${tone}">${pct > 0 ? "▲" : pct < 0 ? "▼" : ""} ${format_number(Math.abs(pct), null, 1)}%</span> <span>${__("vs {0}", [esc(this.data.compare)])}</span>`
				: c.caption
					? `<span>${esc(c.caption)}</span>`
					: c.previous != null
						? `<span>${esc(this.data.compare)}: ${this.format(c.previous, c.format)}</span>`
						: "";
			return `<${target == null ? "div" : `button type="button" data-target="${target}"`} class="nc-home-card">
				<span class="nc-home-card-label">
					<span class="nc-home-card-title">${esc(c.label)}</span>
					${c.indicator ? `<span class="nc-home-dot nc-home-dot--${c.indicator}"></span>` : ""}
					${c.period ? `<span class="nc-home-badge">${esc(c.period)}</span>` : ""}
				</span>
				<span class="nc-home-card-value">${this.format(c.value, c.format)}</span>
				<span class="nc-home-card-meta">${meta}</span>
				${this.sparkline(c.trend)}
			</${target == null ? "div" : "button"}>`;
		}

		vat(v) {
			const target = v.link ? this.targets.push(v.link) - 1 : null;
			const late = v.days_left < 0;
			const badge = late ? __("Due date passed") : v.days_left === 1 ? __("1 day left") : __("{0} days left", [v.days_left]);
			const owed = v.net > 0 ? __("To pay") : v.net < 0 ? __("Credit to carry forward") : __("Nothing to pay");
			return `<section class="nc-home-vat">
				<span class="nc-home-vat-icon">${frappe.utils.icon("accounting", "md")}</span>
				<div class="nc-home-vat-title">
					<div><strong>${__("{0} VAT return", [esc(v.month)])}</strong>
						<span class="nc-home-badge nc-home-badge--${late || v.days_left <= 5 ? "red" : "orange"}">${badge}</span></div>
					<div class="nc-home-muted">${__("File by {0}", [esc(v.due)])}</div>
				</div>
				<dl class="nc-home-vat-figures">
					<div><dt>${__("Output VAT")}</dt><dd>${this.format(v.output)}</dd></div>
					<div><dt>${__("Input VAT")}</dt><dd>${this.format(v.input)}</dd></div>
					<div><dt>${owed}</dt><dd class="nc-home-vat-net nc-home-vat-net--${v.net > 0 ? "pay" : v.net < 0 ? "credit" : ""}">${this.format(Math.abs(v.net))}</dd></div>
				</dl>
				${target == null ? "" : `<button type="button" class="btn btn-default btn-sm" data-target="${target}">${__("VAT Return Report")} ${frappe.utils.icon("arrow-up-right", "xs")}</button>`}
			</section>`;
		}

		panel(c, i) {
			const insight = this.insight(c);
			return `<section class="nc-home-panel">
				<div class="nc-home-panel-title">${esc(c.title)}</div>
				${insight ? `<div class="nc-home-panel-subtitle">${esc(insight)}</div>` : ""}
				<div class="nc-home-chart" id="nc-home-chart-${i}"></div>
			</section>`;
		}

		attention() {
			const { flags, sync } = this.data.attention;
			if (!flags.length && !sync) return "";
			const groups = [
				{ red: true, title: __("Urgent"), hint: __("Fix now") },
				{ red: false, title: __("Warning"), hint: __("Check soon") },
			].map((g) => ({ ...g, items: flags.filter((f) => (f.indicator === "red") === g.red) }));
			const total = sync ? sync.synced + sync.failed + sync.not_sent : 0;
			const parts = sync ? [
				{ label: __("Synced"), value: sync.synced, tone: "green" },
				{ label: __("Failed"), value: sync.failed, tone: "red" },
				{ label: __("Not Sent"), value: sync.not_sent, tone: "orange" },
			] : [];
			const row = (f) => {
				const target = f.link ? this.targets.push(f.link) - 1 : null;
				return `<${target == null ? "div" : `button type="button" data-target="${target}"`} class="nc-home-row">
					<span class="nc-home-row-label">${esc(f.label)} <span class="nc-home-muted">· ${esc(f.section)}</span></span>
					<span class="nc-home-row-value">${this.format(f.value, f.format)}</span>
					${target == null ? "" : frappe.utils.icon("arrow-up-right", "xs")}
				</${target == null ? "div" : "button"}>`;
			};
			const strip = sync ? `<div class="nc-home-sync">
				<div class="nc-home-sync-head">
					${frappe.utils.icon("refresh", "sm")}
					<span>${__("CBMS Sync")}</span>
					<strong>${total ? Math.round((sync.synced / total) * 100) : 0}%</strong>
					<span class="nc-home-muted">${__("of {0}", [total])}</span>
				</div>
				<div class="nc-home-sync-bar">${parts.filter((p) => p.value).map((p) => `<span class="nc-home-fill--${p.tone}" style="width: ${(p.value / total) * 100}%" title="${esc(p.label)}: ${p.value}"></span>`).join("")}</div>
				<div class="nc-home-sync-legend">${parts.map((p) => `<span><span class="nc-home-dot nc-home-dot--${p.tone}"></span>${esc(p.label)} <strong>${p.value}</strong></span>`).join("")}</div>
			</div>` : "";
			return `<section class="nc-home-panel nc-home-attention">
				<div class="nc-home-attention-head">
					<div>
						<div class="nc-home-panel-title">${__("Needs a Look")}</div>
						<div class="nc-home-panel-subtitle">${flags.length ? __("{0} items this fiscal year", [flags.length]) : __("All clear")}</div>
					</div>
					${frappe.boot.page_info?.["nc-analytics"] ? `<button type="button" class="btn btn-link btn-xs" data-target="${this.targets.push({ page: "nc-analytics" }) - 1}">${__("All")} ${frappe.utils.icon("right", "xs")}</button>` : ""}
				</div>
				${strip}
				<div class="nc-home-groups">${groups.filter((g) => g.items.length).map((g) => `<div>
					<div class="nc-home-group nc-home-group--${g.red ? "red" : "orange"}"><strong>${g.title}</strong> <span>${g.items.length}</span><span>${g.hint}</span></div>
					${g.items.map(row).join("")}
				</div>`).join("")}</div>
			</section>`;
		}

		open(target) {
			if (!target) return;
			if (target.page) frappe.set_route(target.page);
			else if (target.report) frappe.set_route("query-report", target.report, target.filters);
			else frappe.set_route("List", target.doctype, target.filters);
		}

		insight(c) {
			// the running month is partial, so findings come from the full months before it
			const running = c.labels.length === this.data.labels.length;
			const full = c.labels.length - (running ? 1 : 0);
			if (!full) return "";
			const month = (i) => c.labels[i].split(" ")[0];
			const [first, second] = c.datasets;
			const negative = first.values.slice(0, full).map((v, i) => (v < 0 ? month(i) : null)).filter(Boolean);
			if (negative.length) return __("{0} in {1}", [c.below_zero || __("{0} below zero", [first.name]), negative.join(", ")]);
			const ahead = second && first.values.slice(0, full).filter((v, i) => v > second.values[i]).length;
			if (second && ahead < full) return __("{0} ahead of {1} in {2} of {3} months", [first.name, second.name, ahead, full]);
			const values = first.values.slice(0, full);
			const peak = values.indexOf(Math.max(...values));
			return __("Highest in {0}, {1}", [month(peak), this.format(values[peak], c.format)]);
		}

		chart(target, c) {
			if (!target) return;
			if (!c.datasets.some((d) => d.values.some((v) => v))) {
				target.innerHTML = `<div class="nc-home-empty">${__("No data for this period")}</div>`;
				return;
			}
			const months = c.labels.map((l) => l.split(" ")[0]);
			const roomy = (target.clientWidth / months.length) * 0.9 / 7 >= Math.max(...months.map((m) => m.length));
			const labels = roomy ? months : months.map((m) => SHORT[m] || m);
			const full = Object.fromEntries(labels.map((l, i) => [l, c.labels[i]]));
			const lowest = Math.min(...c.datasets.flatMap((d) => d.values));
			const data = { labels, datasets: c.datasets };
			if (c.below_zero && lowest < 0) data.yRegions = [{ label: "", start: lowest, end: 0 }];
			this.charts.push(new frappe.Chart(target, {
				type: c.kind,
				height: this.height(target),
				data,
				colors: COLORS,
				axisOptions: { xIsSeries: 1, shortenYAxisNumbers: 1, numberFormatter: (v) => this.short(v) },
				barOptions: { spaceRatio: 0.4 },
				tooltipOptions: {
					formatTooltipX: (l) => full[l] ?? l,
					formatTooltipY: (v) => this.format(v, c.format),
				},
			}));
		}

		height(target) {
			// a lone chart beside Needs a Look grows to end level with it
			const panel = target.closest(".nc-home-panel");
			const side = this.root.querySelector(".nc-home-attention");
			if (this.data.charts.length !== 1 || !side || side.offsetTop !== panel.offsetTop) return 280;
			return Math.max(260, side.offsetHeight - (panel.offsetHeight - target.offsetHeight));
		}

		sparkline(values) {
			if (!values || values.length < 2 || !values.some((v) => v)) return "";
			const low = Math.min(...values, 0);
			const span = Math.max(...values) - low || 1;
			const xy = values.map((v, i) => `${(i / (values.length - 1)) * 100},${30 - ((v - low) / span) * 26}`);
			return `<svg class="nc-home-spark" viewBox="0 0 100 32" preserveAspectRatio="none" aria-hidden="true">
				<polygon points="0,32 ${xy.join(" ")} 100,32" /><polyline points="${xy.join(" ")}" />
			</svg>`;
		}

		placeholder() {
			return `<div class="nc-home-cards" data-count="4">${'<div class="nc-home-skeleton"></div>'.repeat(4)}</div>
				<div class="nc-home-skeleton nc-home-skeleton--wide"></div>`;
		}

		format(value, fmt = "Currency") {
			if (value == null) return "–";
			if (fmt === "Currency") return format_currency(value, this.data?.currency, 0);
			if (fmt === "Float") return format_number(value, null, 1);
			return format_number(value, null, 0);
		}

		short(value) {
			const abs = Math.abs(value);
			const units = [[1e7, __("Cr")], [1e5, __("L")], [1e3, __("K")]];
			const [size, unit] = units.find(([size]) => abs >= size * 0.9995) || [1, ""];
			return `${+(value / size).toFixed(1)}${unit}`;
		}
	}

	// a widget refresh builds a new block without removing the old one, so drop it here
	nepal_compliance.home.mount = (root) => {
		nepal_compliance.home.active?.dispose();
		return (nepal_compliance.home.active = new Home(root));
	};
})();
