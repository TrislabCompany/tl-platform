# Decisions digest

The decisions that bind this repository, each in one or two sentences. `factory digest` writes this file: never edit it.
The full texts are with the factory's headquarters, which is private.

## ADR-001: Personal apps: one app per idea, and a household is the tenant

Each personal app is its own product with its own deployment, built from the same shared modules. Its tenant is a household or workspace: a person who uses the app alone has a workspace of one, and others join by invite.

## ADR-002: Self-service sign-up of new tenants

Every product has self-service sign-up: a visitor signs up, confirms the e-mail and gets a new tenant on a trial plan. A platform change is needed only for a custom domain or a dedicated environment.

## ADR-003: Associations: one product per kind of club

Each kind of club gets its own product (hunting club, trade union, fan club, sports club). They share the modules underneath: members, news, events and fees.

## ADR-004: Product names are working names

Every product name is a working name and may change; the brand is chosen later. The product's id is the stable key and never changes, so code and links use the id.

## ADR-005: Health data in my-health

`my-health` covers wellness only: data that users enter about themselves, with no diagnoses or medical records. A data protection impact assessment is done before the pilot.

## ADR-006: One shared legal pack

All products share one legal pack: a data protection contact, a data processing agreement, terms of service, a privacy policy and a cookie policy. Each product fills in its own details.

## ADR-007: Payments and EU VAT

Households pay through a merchant of record, which handles EU VAT; companies and associations pay through Stripe. Both are behind one payment-provider interface and run in test mode in the sandbox.

## ADR-008: Invoicing: who issues which invoice

A SaaS product never issues Trislab's invoices: at the end of a tenant's billing period it sends a usage statement to Trislab's billing app, and shows the bill it gets back. A tenant's invoices to its own clients come from the `invoice-documents` module. The two stay apart.

## ADR-009: Every sold or public product has a presentation page in its own web app

Every SaaS product, and every webapp that is sold or has a public audience, has a presentation page in its own web app, as static HTML in each language. Trislab approves its text first, and plans are shown without amounts. An internal tool opens at sign-in.

## ADR-010: Every SaaS product and webapp may have a UI prototype before its backend

A SaaS product or webapp may have a UI prototype, on mock data and built with the framework's prototype tool. It stays: new functions are designed in it and approved before they are built. A built screen is read from the app. Its index shows what is reused from the framework and what is custom.

## ADR-011: One framework: packages, modular products and country packs

Webapps and SaaS products are modular monoliths on the same `tl-framework` packages, which all carry one version. A module has its own schema and migrations and is used only through its `Contracts`. Products talk through versioned APIs and events, never a shared database. Legal rules are in a package per country.

## ADR-012: Shared modules: the rule of three, contracts on both sides, a party with profiles

A need becomes a shared framework module when a third product has it; a capability marked `build_in: product` moves only after three real builds. Modules meet only through `Contracts` on the server and a package's index in the browser. A person or organization is one `parties` record, extended by profiles.

## ADR-013: A shared catalog for framework capabilities

Trislab keeps one catalog of the framework's building blocks and modules, and every SaaS product and webapp maps its features to it before anything new is built.

## ADR-014: Front end: React single-page apps, installable, in English and Slovenian

Webapps and SaaS products are React 19 and Vite single-page apps, installable as a PWA that works offline, in English and Slovenian from the start. Websites use Astro. The shared components and the translations are in the npm package `framework-ui`; each product builds its PWA set-up until three have done so.

## ADR-015: The security model: sign-in, permissions, and what the product admin may do

Each front end talks to its own BFF, which keeps the tokens; the browser holds only a secure session cookie. Permissions are read on the server, and every endpoint requires one or is explicitly anonymous. Machines use service accounts. The product admin only reads inside a tenant, and impersonation needs the user's approval.

## ADR-016: Configuration and secrets

One manifest per app lists every setting. Defaults are in `appsettings.json`, environments differ only by environment variables, and a missing required value stops the app at start. Secrets are never committed, except marked local development values; in Azure they come from Key Vault.

## ADR-017: Logs, metrics, traces and audit

Logs are JSON lines with tenant, user id and trace id, and never hold personal data. Every module has its own meter and trace source. Who changed what is an audit entry that the customer can read; a log line is never the only record of a change.

## ADR-018: Finbuckle 11 and its maintenance fee

The framework uses Finbuckle 11 for tenancy, with EF Core 11 and the matching Npgsql provider on .NET 11. Trislab accepts Finbuckle's Open Source Maintenance Fee terms.

## ADR-019: Transactional email provider

SaaS products and webapps send their e-mail with Azure Communication Services Email, in the EU, through the framework's mail building block.

## ADR-020: AI and OCR provider

Receipts are read with Azure AI Document Intelligence and recommendations come from Azure OpenAI, both in an EU region.

## ADR-021: Environments: local first, then its own sandbox, then production

Trislab owns every SaaS product. It is built and accepted locally; an Azure environment is created only when it is mature and Trislab says go. It then runs in its own sandbox at `dev-<product>.trislab.com` for user acceptance, and moves to production only after Trislab approves that.

## ADR-022: Cloud region choice and CO₂ estimates for clients

A product runs in its landing zone's region, `northeurope` by default; a client may choose another allowed EU region. CO₂ is reported once a year, from Azure's emissions report and, for websites, the Sustainable Web Design model.

## ADR-023: Versions and upgrades: framework, starters, products and every other dependency

Packages and starter files reach a product separately: a framework release directly, scaffolding as an `update-from-template` pull request the factory opens. Until production, an agent moves every dependency to its latest release at the start of a milestone, others' once 7 days old; from then on Renovate does. Version tags go only on merged commits.

## ADR-024: Website platform: Cloudflare Pages, and a starter that holds everything shared

Every website is a Cloudflare Pages project with `dev`, `staging` and `production`; only `production` can be public. `tl-product-website` holds everything the sites share and does not need `tl-platform`: what it lacks is built there first, not in one site, while the site starts its content.

## ADR-025: Website forms and shared Cloudflare Workers

A website starts with an e-mail link and a phone number. A site that needs a form uses Trislab's one shared Cloudflare Worker, protected by Turnstile: it e-mails the form and stores nothing. A shared Worker is its own kind of product, named `<tenant>-worker-<service>`. PDFs inside an app stay in the framework.

## ADR-026: SEO at and after a website's launch

Trislab sets up and co-owns the Search Console property of every website, submits the sitemap at launch, and checks the search results 4 to 6 weeks later.

## ADR-027: Visitor analytics on websites

Visitor analytics on a website are off by default. A site can turn on Plausible or Cloudflare Web Analytics, both without cookies; they count only on the production domain, and the privacy policy names the tool.

## ADR-028: Image optimisation on websites, webapps and SaaS products

Websites optimise images at build time with Astro (AVIF and WebP, several widths). Images that people upload in webapps and SaaS products are resized at the edge with Cloudflare Image Transformations.

## ADR-029: Start Project submissions arrive as pull requests

A confirmed Start Project submission arrives in Trislab's private records as a pull request with the answers in a file. Trislab reviews and merges it.

## ADR-030: One delivery process from idea to live

Every product follows one process: analysis, go decision, build, test, live. Its repository is created only by the platform's onboarding pull request. `docs/product/` says in plain language what is built, and a pull request that changes what a user sees updates it. No client data is ever in a product repository.

## ADR-031: Repository roles, names and boundaries

Reusable modules live in `tl-framework` as versioned packages, the starters stay thin, and a product repository holds only what is its own. The plan is central. Infrastructure is in `tl-platform` (reusable) and `tl-cloud-infrastructure` (live). Each `AGENTS.md` says where a change belongs. Repetitive work is done by scripts.

## ADR-032: The specification comes first: plan, data model and contracts agreed before code

Nothing is built before a person has approved its specification: the tasks, the data model with demo data in business terms, the contracts and the acceptance tests. A change found while building goes into the specification first. Products are built in parallel against agreed contracts. Data models hold only made-up values.

## ADR-033: Agents do the coding; a person decides at two gates

A person approves the plan before the build and tests the result after it. In between, a worker builds one task in its own worktree, an independent verifier judges it, and until a product is in production it merges by itself when all checks are green, except in `tl-cloud-infrastructure`. Agents never merge, approve or push to `main`.

## ADR-034: Agent identity and gate integrity

Agents act on GitHub through two apps, never as a person: `trislab-factory` opens pull requests and makes module release tags, and only `trislab-verifier` posts the verifier's verdict. The plan, the acceptance tests and the gate files belong to a person, and a pull request that touches them waits for that person's approval, unless a starter upgrade copies them unchanged from its release.

## ADR-035: One central plan with four levels

Trislab keeps one plan for all products, in its private headquarters: waves, lanes, phases and tasks. Contracts, data models and acceptance tests stay in the code repositories, a contract at its provider. Work already planned in a repository's `docs/plan/` goes on there until it is moved. Decisions arrive as a generated digest.

## ADR-036: Priorities between waves, and work on several computers

A person keeps the order of the waves in one file. The highest wave takes every place it can use, and shared work inherits the priority of what waits for it. A task is claimed by creating its branch on GitHub, so two computers can never take the same one. New work waits when a computer is full; running work is never stopped for it.
