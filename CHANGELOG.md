# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Breaking

- The Sales Invoice and Sales Order **Nepali Date** field is no longer a separate BS input. Pick the BS date in the posting or transaction date picker.
- Server-side dates are no longer converted to BS. The app used to replace `frappe.format_value`, `frappe.utils.formatdate`, `make_xlsx` and `to_csv` for every app on the site. Now:
  - Excel and CSV exports keep dates in AD, so a re-imported file reads them correctly.
  - Print formats and emails show whatever their template asks for. Use the `format_bs` or `bs_date` Jinja helpers for BS. The print formats shipped with this app already do.
  - Custom print formats that relied on `doc.get_formatted` showing BS now show AD.
- The **Use AD Date** checkbox on User is replaced by **Date Display**. Users who had it ticked are moved to **AD Only**. AD Only now shows no BS date anywhere, including the BS hint under date fields.

### Deprecated

- **Enable Nepali Date** in Nepal Compliance Settings. It is hidden and no longer read: BS dates on prints, reports, exports and IRD files are always produced. Sites that had it off are moved to Default Date Display **AD Only**, so their screens stay in AD. A later release removes the field.
- The `nepali_*` and `*_bs` Data fields that store a BS copy of a date (97 fields on about 70 doctypes, e.g. Sales Invoice `nepali_date`). The app no longer reads them, and they are now hidden and read-only. Sales Invoice and Sales Order still fill `nepali_date` on save, and Payroll Entry and Salary Slip still fill their start and end copies. A later release removes them all. Read the AD field and convert it with `bs_date` or `format_bs` instead.

### Added

- BS dates in drag-and-drop print formats, with no code to write:
  - Classic Print Format Builder: **BS Dates → Add BS Dates** on the Print Format form puts a "(BS)" line under every date. **Remove BS Dates** takes them out.
  - New (Beta) builder: drag a "(BS)" field, e.g. "Posting Date (BS) - Sales Invoice", from the field list. These are created on migrate for the main selling, buying, accounting and payroll documents.
- Report view exports (Excel and CSV) get a "(BS)" column after every date column, for every doctype. The AD column is unchanged, so the file can still be re-imported. Users with **AD Only** get no BS columns.
- **Date Display** preference (BS Primary, AD Primary or AD Only), with a site default in Nepal Compliance Settings and a per-user override on User. The date picker's BS/AD toggle saves it.
- Lists, reports and grids show the other calendar on hover. Read-only fields show it next to the date. Datetime fields follow the same rules.
- BS date columns next to each date in the IRD registers, VAT registers, VAT Return and Sales Cancellation Register, so exports carry both calendars.
- BS date formats with English month names: **MMMM D, YYYY** (Mangsir 24, 2083) and **D MMMM YYYY** (24 Mangsir 2083), in Nepal Compliance Settings. Date fields accept typed month names, common spellings such as Push or Asoj, and plain YYYY-MM-DD.
- Decision record: `docs/adr/0001-date-display.md`.

### Fixed

- Purchase Invoice QR codes, approval emails and the Purchase Invoice Nepal Compliance print format showed a blank Nepali date. The Sales Invoice QR could carry the previous date after the posting date changed.
- The IRD Sales Register's Export Declaration Date was empty when only the AD customs declaration date was filled.
- Income Tax Slab used Fiscal Year's empty BS start date.
- BS 2004 and 2087 month lengths. The JavaScript and Python converters now read one calendar file, `bs_calendar.json`, and a test keeps them in sync.
- Dates outside the BS calendar, such as ERPNext's default 2099-12-31 end-of-life date, show in AD instead of an invalid BS date.
