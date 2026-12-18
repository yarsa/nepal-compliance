<h1 align="center"><a href="https://erpnepal.org">Nepal Compliance</a></h1>
<p align="center">
  Open source ERP Solution for Nepalese businesses with HR, Payroll & Accounting compliance.
  <br/>
</p>

<p align="center">
  <a href="https://github.com/yarsa/nepal-compliance/blob/master/LICENSE">
    <img alt="license" src="https://img.shields.io/badge/license-GPLv3-blue"></a>
     <a href="https://github.com/yarsa/nepal-compliance/pulse"><img src="https://img.shields.io/github/commit-activity/m/yarsa/nepal-compliance" alt="Commits-per-month"></a>
     <a href="https://github.com/yarsa/nepal-compliance/blob/master/CONTRIBUTING.md#become-a-contributor"><img src="https://img.shields.io/badge/PRs-welcome-brightgreen" alt="PRs welcome"></a>
     <a href="https://deepwiki.com/yarsa/nepal-compliance"><img src="https://deepwiki.com/badge.svg" alt="Ask DeepWiki"></a>
</p>

<p align="center">
  <a href="https://hub.docker.com/r/yarsalabs/nepal-compliance" rel="nofollow"><img src="https://img.shields.io/docker/pulls/yarsalabs/nepal-compliance.svg"></a>
  <a href="https://github.com/yarsa/nepal-compliance/actions/workflows/semgrep-rules.yml" rel="nofollow"><img src="https://github.com/yarsa/nepal-compliance/actions/workflows/semgrep-rules.yml/badge.svg"></a>
  <a href="https://github.com/yarsa/nepal-compliance/actions/workflows/codeql.yml" rel="nofollow"><img src="https://github.com/yarsa/nepal-compliance/actions/workflows/codeql.yml/badge.svg"></a>
  <a href="https://github.com/yarsa/nepal-compliance/actions/workflows/docker-build-push.yml" rel="nofollow"><img src="https://github.com/yarsa/nepal-compliance/actions/workflows/docker-build-push.yml/badge.svg"></a>
</p>

This project is an app developed on top of <a href="https://github.com/frappe/frappe"> Frappe Framework </a>, <a href="https://github.com/frappe/erpnext"> ERPNext</a> and <a href="https://github.com/frappe/hrms"> Frappe HR</a>, free and open source projects built by Frappe Technologies.

<p align="center">
  <img src="docs/images/workspace.png" alt="Compliance analytics: VAT and TDS" width="900">
</p>

## Key Features
This app aims to customize the HR, Payroll and Accounting modules to make your installation of ERPNext compliant with the existing laws of Nepal. We plan to slowly roll out the compliance framework. This list may or may not sync with this repository's projects.

<table>
  <tr>
    <td><img src="docs/images/analytics-vat.png" alt="Nepal Compliance workspace with sales, VAT and CBMS cards"></td>
    <td><img src="docs/images/onboarding.png" alt="Guided Nepal Compliance setup"></td>
  </tr>
  <tr>
    <td align="center">Workspace with sales, VAT and CBMS at a glance</td>
    <td align="center">Guided Onboarding</td>
  </tr>
</table>

## Installation
* [Manual Install](/docs/manual-install.md)
* [Install with Docker](/docs/docker-install.md)
* [Local Development Setup and Tests](/docs/development.md)

### Basic Setup
- [x] Nepali Date support for fiscal year
- [x] Nepali Date support for input fields
- [x] Nepali Date support for lists, views, filters, sorting & searching
- [x] Nepali Date support for reports
- [x] Nepali Date support for print templates

<p align="center">
  <img src="docs/images/bs-date-picker.png" alt="Bikram Sambat date picker with BS and AD toggle" width="720">
</p>

### Accounting & Billing
The accounting module is expected to comply with the most recent directives of Nepal Rastra Bank (NRB) and the Inland Revenue Department (IRD).
- [x] Invoice Cancellation (No Deletion)
- [x] View or Print Report of Cancelled Invoices
- [x] Displays "Copy # of Original" on subsequent invoice prints
- [x] Audit trail records of user activities
- [x] Auto-incremented Invoice Numbers in chronological order
- [x] Sync with Central Billing Management System (CBMS) of the IRD
- [x] Sales and Sales Return VAT Register
- [x] Purchase and Purchase Return VAT Register
- [x] Party-wise Sales and Purchase Register
- [x] Monthly  Sales and Purchase Register
- [x] Landing Cost Reports for Purchase
- [x] Materialized Reports
- [x] VAT Return Reports
- [x] Balance Confirmation
- [x] Sales Cancellation Register
- [x] Audit Trial Report
- [x] SQL Query Audit Logs

<table>
  <tr>
    <td><img src="docs/images/ird-sales-register.png" alt="IRD sales register"></td>
    <td><img src="docs/images/analytics-cbms.png" alt="CBMS sync status"></td>
  </tr>
  <tr>
    <td align="center">IRD sales register</td>
    <td align="center">CBMS sync status</td>
  </tr>
  <tr>
    <td><img src="docs/images/ird-purchase-register.png" alt="IRD purchase register"></td>
    <td><img src="docs/images/analytics-sales.png" alt="Sales analytics"></td>
  </tr>
  <tr>
    <td align="center">IRD purchase register</td>
    <td align="center">Sales analytics</td>
  </tr>
</table>


### HR & Payroll
The HR and payroll module from Frappe HR is expected to fully comply with the Labor Law 2074 BS, and the latest regulations of Nepal.
- [x] Fiscal year allocation based on Nepali Date
- [x] Mandatory fields in Employee database
- [x] Attendance, Leaves and Holidays based on Nepali Date
- [x] Automatic sick leaves and home leaves based on working days
- [x] Automatic tax slab allocation based on marital status (Filing as an Individual vs Filing as a household)
- [x] Automatic Grades and Gratitude calculation
- [x] Automatic Minimum Basic Salary configuration
- [x] CIT, Insurance & other optional contributions calculation
- [x] Compliance for Employee's Provident Fund (EPF)
- [x] Compliance for Social Security Fund (SSF)
- [x] Compatible with Biometric attendance systems ([setup](/docs/biometric-attendance.md))

<table>
  <tr>
    <td><img src="docs/images/salary-slip.png" alt="Salary slip with SSF and income tax"></td>
    <td><img src="docs/images/biometric-settings.png" alt="Biometric Settings"></td>
  </tr>
  <tr>
    <td align="center">Salary slip with SSF and income tax</td>
    <td align="center">Biometric device health</td>
  </tr>
</table>

### Roles & Permission Viewer
Every feature follows ERPNext's roles, doctype permissions and user permissions, such as limiting a user to one company.
- [x] **Permission Viewer** page for System Managers, under Settings in the Nepal Compliance workspace
- [x] Who can open each report, page, workspace and chart
- [x] Server methods the app exposes, which of them guests can call, and the permission checks in their code
- [x] User permissions and documents shared through Share
- [x] Check a user: their roles, rights, reports, user permissions and shared documents in one place
- [x] Compare two users side by side, or only where they differ


## Contributing
Nepal Compliance is an open source project that everyone is welcome to contribute to.

If you're interested in contributing to the project:
* Start by reading our [Contributing Guide](/CONTRIBUTING.md).
* Open pull requests against `develop`.
* Changes move `develop` → `staging` (pre-prod) → `master` (prod).

### License
Nepal Compliance is licensed under the [GNU General Public License v3.0 (GPL-3.0)](/LICENSE).
