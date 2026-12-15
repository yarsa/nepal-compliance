# Contributing to Nepal Compliance
Thank you for your interest in contributing to Nepal Compliance. We're excited to hear and learn from you. All your contributions are valuable to the project.

Nepal Compliance is one of Yarsa Labs’ first open-source projects that is under active development and also being used as an ERP solution within the organization.
We welcome everyone who wants to contribute in a positive, constructive, and collaborative manner within our community. We've created the following guidelines to help you identify how your contributions can make a meaningful impact on both the project and the community.

This document is a guide to help you through the process of contributing to Nepal Compliance.

# Become a Contributor
As an open source project, you can contribute to the Nepal Compliance in many ways. Here are few examples of contributions:

* Contribute directly to the codebase. [Open a Pull Request](https://github.com/yarsa/nepal-compliance/pulls)

* Report bugs and suggest enhancements. [Create an Issue](https://github.com/yarsa/nepal-compliance/issues)

* Request for a new feature. [Start a new discussion](https://github.com/yarsa/nepal-compliance/discussions/new?category=feature-request)

* Contribute to documentation for users and contributors. [Write in Wiki](https://github.com/yarsa/nepal-compliance/wiki)

* Find the frequently asked questions and answers. [Ask community for help](https://github.com/yarsa/nepal-compliance/discussions/new?category=questions-answers)

* Help us with a code review. Help us identify problems in the source code and find solutions.

Even if you don't have the time or expertise to write code, there are still other ways to contribute and engage in the project. You can report bugs, suggest enhancements, improve documentation or help others by answering about the ERPNext and Nepal Compliance.

These types of contributions are also a great opportunity to connect with other community members, and building those relationships can lead to opportunities to collaborate on different parts of the project.

## Suggest Improvements

Start by reviewing the existing pull requests to check if someone else has already proposed a similar change or asked a related question.

If you don’t find your idea covered in the issues or pull requests and you believe it adds something new to the project, then feel free to [open a new pull request](https://github.com/yarsa/nepal-compliance/pulls).

If you're a first-time contributor, learn more ways on how to contribute with [Open Source Guides](https://opensource.guide/how-to-contribute/).

## Contributing to Documentation

We regularly update the documents to ensure accurate and timely information sharing. If you spot any mistakes or have suggestions for improvement, we also encourage you to contribute to the documentation.

Your contributions in these areas would be a huge help to the project and greatly appreciated!

## Open Development

All development work on the Nepal Compliance takes place directly on GitHub. Both core team members and external contributors submit pull requests, all of which undergo the same review process.

## Third Party Integrations

Nepal Compliance includes what Nepali law requires and asks of every business. Connections to a commercial or private company's service go in a separate Frappe app.

To decide where an integration goes, ask:

1. Does Nepali law or a government body require every business to use it? Then it goes in **Nepal Compliance**.
2. Does it need an account or contract with a commercial/ private company? Then it goes in a **separate app**.
3. Do only some users/ businesses need it? Then mostly it goes in a **separate app**.

| In Nepal Compliance | In a separate app |
|---|---|
| VAT, TDS, income tax and payroll | Payment providers: Fonepay, NepalPay, eSewa, Khalti |
| IRD registers and IRD certification | Banks |
| IRD CBMS | SMS and email services |
| BS calendar and fiscal year | Couriers and online marketplaces |
| Other government systems (case by case) | Anything built on a provider's private or frequently changing API |

For any other government system, [open a feature request](https://github.com/yarsa/nepal-compliance/discussions/new?category=feature-request) and we will decide together.

**If your pull request adds a commercial integration/ service,** we will ask you to move it into its own Frappe app that lists `nepal_compliance` in `required_apps`. If that app needs a change in Nepal Compliance to plug in, open a feature request and we will add it together.

## Branch Flow

Changes move through 3 branches:

`develop` → `staging` → `master`

* **`develop`**: where all work lands. Open your PRs against `develop`.
* **`staging`**: test and QA before release; pre-production environment.
* **`master`**: production; public releases only.

Create your new branch from the `develop`. A bot will retarget your PR opened against `staging` or `master` to `develop`.

## Semantic Versioning

Nepal Compliance will follow semantic versioning. All changes will be documented in the upcoming [CHANGELOG file](https://github.com/yarsa/nepal-compliance/blob/master/CHANGELOG.md).

## Code of Conduct

Nepal Compliance adopts the **Contributor Covenant** as its **Code of Conduct**.

To foster an open and positive community experience for everyone, we ask all contributors to read and follow our [Code of Conduct](https://github.com/yarsa/nepal-compliance/blob/master/CODE_OF_CONDUCT.md).

As a contributor, you can help us keep the Nepal Compliance community open and inclusive.

This Code of Conduct is adapted from the **Contributor Covenant**, version 2.0, available at https://www.contributor-covenant.org/version/2/0/code_of_conduct.html.

## License

By contributing to Nepal Compliance, you agree that your contributions will be licensed under its [GPL-3.0 license](https://github.com/yarsa/nepal-compliance/blob/master/LICENSE).