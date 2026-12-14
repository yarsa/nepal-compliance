(() => {
	const TIME_ZONE = "Asia/Kathmandu";
	const lib = () => window.NepaliDateLib;
	const ne = (value) => String(value).replace(/\d/g, (d) => lib().nepaliDigits[d]);

	const today = () => {
		const parts = new Intl.DateTimeFormat("en-US", {
			timeZone: TIME_ZONE,
			year: "numeric",
			month: "numeric",
			day: "numeric",
		}).formatToParts(new Date());
		const get = (type) => Number(parts.find((p) => p.type === type).value);
		const utc = new Date(Date.UTC(get("year"), get("month") - 1, get("day")));
		const bs = lib().adToBs(utc);
		return `${lib().WEEKDAY_NAMES_NE[utc.getUTCDay()]}, ${ne(bs.day)} ${lib().MONTH_NAMES_NE_BS[bs.monthIndex]} ${ne(bs.year)}`;
	};

	function setup() {
		const bar = document.querySelector(".navbar .navbar-collapse");
		if (!bar || !lib() || bar.querySelector(".nc-nepali-date")) return;

		const el = document.createElement("div");
		el.className = "nc-nepali-date";
		bar.prepend(el);
		const search = document.querySelector(".navbar .search-bar");

		const place = () => {
			el.hidden = frappe.get_route()?.[0] !== "Workspaces";
			if (el.hidden) return;
			el.textContent = today();
			const fits = !search || el.getBoundingClientRect().right + 16 < search.getBoundingClientRect().left;
			el.style.visibility = fits ? "visible" : "hidden";
		};

		window.addEventListener("resize", frappe.utils.debounce(place, 100));
		frappe.router.on("change", place);
		setInterval(() => !el.hidden && (el.textContent = today()), 60 * 1000);
		place();
	}

	$(document).on("app_ready", setup);
})();
