frappe.provide("nepal_compliance.policies");

(() => {
	const API = "nepal_compliance.policy_documents";
	const METHOD = `${API}.get_documents`;
	const esc = (text) => frappe.utils.escape_html(text == null ? "" : String(text));
	const file_url = (doc) => encodeURI(doc.file).replace(/[?#]/g, encodeURIComponent);
	const is_small = () => window.matchMedia("(max-width: 767px)").matches;
	const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
	const FETCH_ERRORS = {
		unreachable: __("Couldn't reach the government site. Please try again later."),
		changed: __("The government's PDF has changed. Please check it on their site, then add it as a newer version."),
		not_saved: __("Couldn't save the PDF. Please try again later."),
	};
	const starts = (doc) => __("Applies from {0}", [doc.applies_from_label]);

	class PolicyViewer {
		constructor(wanted) {
			this.wanted = wanted;
			this.dialog = new frappe.ui.Dialog({ title: __("Policies & Notices"), size: "extra-large" });
			this.dialog.$wrapper.addClass("nc-policies");
			this.dialog.onhide = () => this.dialog.$wrapper.remove();
			this.body = $(this.dialog.body).html(`<div class="nc-policies-empty">${__("Loading...")}</div>`);
			this.body.on("click", "a[data-name]", (e) => {
				const { name } = e.currentTarget.dataset;
				const to_fetch = this.can_add && !this.all.find((doc) => doc.name === name).file;
				// a phone opens the PDF itself, and so does Ctrl or Cmd + click
				if ((is_small() && !to_fetch) || e.ctrlKey || e.metaKey) return;
				e.preventDefault();
				this.show(name);
			});
			this.body.on("click", "[data-action]", (e) => this[e.currentTarget.dataset.action]());
			this.dialog.show();
			frappe
				.xcall(METHOD)
				.then((data) => this.render(data))
				.catch(() => this.body.html(`<div class="nc-policies-empty">${__("Could not load the documents.")}</div>`));
		}

		render({ documents, can_add }) {
			this.documents = documents;
			this.can_add = can_add;
			this.all = documents.flatMap((doc) => [doc, ...doc.versions]);
			const policies = documents.filter((doc) => doc.company);
			const sections = [...new Set(policies.map((doc) => doc.company))].map((company) => [
				company,
				policies.filter((doc) => doc.company === company),
			]);
			const notices = documents.filter((doc) => !doc.company);
			if (notices.length) sections.push([__("Government"), notices]);

			this.body.html(`<div class="nc-policies-layout">
				<nav class="nc-policies-list">
					${can_add && !policies.length ? `<p class="nc-policies-hint">${__("Add your HR policy so everyone can find it.")}</p>` : ""}
					${sections.map(([title, docs]) => `<div class="nc-policies-heading">${esc(title)}</div>${docs.map((doc) => this.item(doc)).join("")}`).join("")}
					${can_add ? `<div class="nc-policies-actions">
						<button type="button" class="btn btn-default btn-xs" data-action="add">${__("Add Document")}</button>
						<button type="button" class="btn btn-default btn-xs" data-action="manage">${__("Manage")}</button>
					</div>` : ""}
				</nav>
				<section class="nc-policies-view"></section>
			</div>`);

			const first = this.all.find((doc) => doc.name === this.wanted.name)
				|| notices.find((doc) => doc.title === this.wanted.notice)
				|| documents[0];
			if (first) this.show(first.name);
			else this.body.find(".nc-policies-view").html(`<div class="nc-policies-empty">${__("No documents yet.")}</div>`);
		}

		item(doc) {
			const link = (d, label, meta, note) => `<a class="nc-policies-item" href="${esc(d.file ? file_url(d) : d.source_url)}" target="_blank" rel="noopener" data-name="${esc(d.name)}">
				<span>${esc(label)}</span>${meta ? `<small>${esc(meta)}</small>` : ""}${d.file ? "" : `<small>${__("Not on this site yet")}</small>`}${note ? `<small class="nc-policies-note">${esc(note)}</small>` : ""}</a>`;
			return `${link(doc, doc.title, starts(doc), doc.note)}
				${doc.versions.length ? `<details class="nc-policies-versions">
					<summary>${__("Other versions ({0})", [doc.versions.length])}</summary>
					${doc.versions.map((version) => link(version, starts(version))).join("")}
				</details>` : ""}`;
		}

		show(name) {
			this.current = this.all.find((doc) => doc.name === name);
			const doc = this.current;
			const links = this.body.find("a[data-name]").removeClass("active").removeAttr("aria-current");
			const active = links.filter((i, el) => el.dataset.name === name).addClass("active").attr("aria-current", "true");
			active.closest("details").prop("open", true);
			const view = this.body.find(".nc-policies-view");
			// a phone shows only the fetch controls here
			const hidden = is_small() && (doc.file || !this.can_add);
			view.toggleClass("nc-policies-view-small", !hidden);
			if (hidden) return;
			view.html(`
				${doc.file ? `<iframe src="${esc(file_url(doc))}#navpanes=0&view=FitH" title="${esc(doc.title)}"></iframe>` : this.not_fetched(doc)}
				<div class="nc-policies-footer">
					<span>${esc(starts(doc))}${doc.is_standard && doc.file ? ` · ${__("Published copy")}` : ""}${doc.note ? `<br>${esc(doc.note)}` : ""}${doc.history ? `<br>${esc(doc.history)}` : ""}</span>
					<span class="nc-policies-links">
						${nepal_compliance.policies.can_add_version(doc) ? `<button type="button" class="btn btn-link btn-xs" data-action="add_version">${__("Add Newer Version")}</button>` : ""}
						${doc.source_url ? `<a href="${esc(doc.source_url)}" target="_blank" rel="noopener noreferrer">${__("View on Government Site")}</a>` : ""}
						${doc.file ? `<a href="${esc(file_url(doc))}" target="_blank" rel="noopener">${__("Open in New Tab")}</a>` : ""}
					</span>
				</div>`);
			if (doc.fetch_state === "fetching") this.watch(doc);
		}

		not_fetched(doc) {
			const error = FETCH_ERRORS[doc.fetch_state];
			const button = (label) => `<button type="button" class="btn btn-primary btn-sm" data-action="fetch">${label}</button>`;
			let html = `<p>${__("This PDF isn't on your site yet. Please ask HR to fetch it.")}</p>`;
			if (doc.fetch_state === "slow") html = `<p>${__("Still fetching. Please check back in a moment.")}</p>`;
			else if (doc.fetch_state === "fetching") html = `<p>${__("Fetching the PDF…")}</p>`;
			else if (this.can_add && error) html = `<p>${error}</p>${doc.fetch_state === "changed" ? "" : button(__("Try Again"))}`;
			else if (this.can_add) html = `<p>${__("This PDF isn't on your site yet. Fetch it once, and all staff can read it here.")}</p>${button(__("Fetch PDF"))}`;
			return `<div class="nc-policies-empty nc-policies-fetch" role="status">${html}</div>`;
		}

		fetch() {
			const doc = this.current;
			doc.request = frappe.xcall(`${API}.fetch_notice`, { name: doc.name }).catch(() => this.set_state(doc, null));
			this.set_state(doc, "fetching");
		}

		set_state(doc, state) {
			doc.fetch_state = state;
			if (this.current === doc) this.show(doc.name);
		}

		async watch(doc) {
			if (doc.watching) return;
			doc.watching = true;
			let state = "slow";
			await doc.request;
			for (let i = 0; i < 45; i++) {
				await wait(2000);
				if (!this.dialog.display || !this.all.includes(doc) || doc.fetch_state !== "fetching") break;
				const status = await frappe.xcall(`${API}.get_fetch_status`, { name: doc.name }).catch(() => null);
				if (status && status.state !== "fetching") {
					state = status.state || "not_saved";
					break;
				}
			}
			doc.watching = false;
			if (!this.dialog.display || !this.all.includes(doc) || doc.fetch_state !== "fetching") return;
			if (state !== "ready") return this.set_state(doc, state);
			const data = await frappe.xcall(METHOD);
			this.wanted = { name: this.current.name };
			this.render(data);
			if (is_small() && this.current.file) {
				this.body.find(".nc-policies-view").addClass("nc-policies-view-small").html(`<div class="nc-policies-empty">
					<a class="btn btn-primary btn-sm" href="${esc(file_url(this.current))}" target="_blank" rel="noopener">${__("Open PDF")}</a></div>`);
			}
		}

		add() {
			this.dialog.hide();
			frappe.new_doc("Policy Document");
		}

		add_version() {
			this.dialog.hide();
			nepal_compliance.policies.add_version(this.current);
		}

		manage() {
			this.dialog.hide();
			frappe.set_route("List", "Policy Document");
		}
	}

	// wanted: { name } of a Policy Document, or { notice } for a government notice's title
	nepal_compliance.policies.open = (wanted = {}) => new PolicyViewer(wanted);

	// someone limited to a few companies can't add a government notice
	nepal_compliance.policies.can_add_version = (doc) => {
		const limits = frappe.defaults.get_user_permissions()?.Company || [];
		return frappe.model.can_create("Policy Document")
			&& (!!doc.company || !frappe.perm.get_allowed_docs_for_doctype(limits, "Policy Document").length);
	};

	nepal_compliance.policies.add_version = ({ title, document_type, company }) =>
		frappe.new_doc("Policy Document", { title, document_type, company });

	function add_to_help() {
		const divider = document.querySelector("#toolbar-help .documentation-links");
		if (!divider || document.querySelector(".nc-policies-link")) return;
		$(`<a class="dropdown-item nc-policies-link" href="/policies">${__("Policies & Notices")}</a>`)
			.on("click", (e) => {
				if (e.ctrlKey || e.metaKey) return;
				e.preventDefault();
				nepal_compliance.policies.open();
			})
			.insertAfter(divider);
	}

	$(document).on("app_ready", add_to_help);
	// links from the bell's notifications and What's New
	$(document).on("click", '.dropdown-notifications a[href^="/policies"]', (e) => {
		if (e.ctrlKey || e.metaKey) return;
		e.preventDefault();
		const name = new URL(e.currentTarget.href).searchParams.get("document");
		nepal_compliance.policies.open({ name });
	});
	// open the workspace shortcut here instead of leaving the desk
	document.addEventListener("click", (e) => {
		const id = e.target.closest?.(".shortcut-widget-box")?.dataset.widgetName;
		if (!id || e.ctrlKey || e.metaKey || !frappe.workspace?.is_read_only) return;
		const shortcut = frappe.workspace.page_data?.shortcuts?.items.find((item) => item.name === id);
		if (shortcut?.url !== "/policies") return;
		e.stopPropagation();
		nepal_compliance.policies.open();
	}, true);
	$(document).on("click", "a[data-policy-notice]", (e) => {
		e.preventDefault();
		frappe.hide_msgprint?.(true);
		nepal_compliance.policies.open({ notice: e.currentTarget.dataset.policyNotice });
	});
})();
