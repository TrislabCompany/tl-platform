# aca-app

Runs 1–10 container apps in one Container Apps environment, as one stamp, as specified in `06-stamp-templates.md` sections 2 to 8 of `tl-cloud-infrastructure`. A stamp's generated `main.tf` calls it, at a tag `aca-app/v<x.y.z>`.

## Inputs

The inputs of section 2, all passed by the generated `main.tf`, and nothing else: `config` (`stamp.yaml`), `lz`, `tenants`, `cloudflare_ips`, `data_access`, `github_owner_id`, `app_repo_ids`, `origin_cert_versions`, `edge_hostnames`, `origin_certs` (ephemeral), `ghcr_pull_token_version`, `ghcr_pull_token` (ephemeral) and `alert_action_group_ids`.

The local module `catalog/` reads what the template needs from the repository besides them: the stamp's folder and landing zone from its path, and `catalog/owners.yaml` (the product code) and `catalog/ipam.yaml` (the stamp's range), through `path.root`, like the generated `main.tf` reads the other files.

## What it creates

Steps 1 to 6 of section 6.1, in `rg-<stamp>`: with `network.mode: vnet`, the default, the subnet and NSG (`blocks/stamp-network`); `id-<stamp>-workload` and `id-<stamp>-appdeploy` (`blocks/app-deploy-identity`), the secrets in the landing zone's Key Vault (`blocks/kv-secret-access`), `cae-<stamp>`, one `ca-<stamp>-<app>` per app on the placeholder image `platform-placeholder:1.0.0`, pinned by digest, and the hostname bindings (`blocks/hostname-bindings`).

### `network.mode`

| Mode | The environment | Fixed cost of the stamp | Use it for |
|---|---|---|---|
| `vnet` (default) | Runs in `network.subnet_cidr`, its range in `catalog/ipam.yaml`, with the stamp's NSG. Azure adds a Standard load balancer and a public IP in `rg-<stamp>-infra` | About EUR 20 a month for the load balancer and the IP, even with every app scaled to zero | A stamp in a `regulated` landing zone, with `zone_redundant: true`, or that reaches private endpoints or a private database through the spoke |
| `managed` | Runs on Azure's network: no subnet, NSG, ipam range, load balancer or public IP of the stamp's, and Azure names its own infrastructure resource group | None of its own: an app scaled to zero costs nothing | Every other stamp, such as a website or an app whose backing services are public SaaS |

In both modes an app with `ingress: external` admits only Cloudflare's `ipv4` ranges, as IP restrictions on its ingress (ADR 0027): the NSG never filtered public traffic to the environment, so `managed` keeps the same ingress control. The mode is fixed once the stamp exists; changing it means a new stamp (06 section 3.1). The plan refuses `managed` with a `subnet_cidr`, with a range left in `catalog/ipam.yaml`, in a `regulated` landing zone, or with `zone_redundant: true`.

In a prod landing zone, also the alert rules of section 6.8, sent to every action group in `alert_action_group_ids` (`ag-platform`), and a prod stamp fails the plan without one:

| Rule | Apps | Fires when |
|---|---|---|
| `<stamp>-<app>-restarts` | Every app | Its replicas restart more than 3 times in 15 minutes |
| `<stamp>-<app>-server-errors` | Every app with ingress | 5 or more requests are answered with 5xx in 15 minutes. Azure Monitor can't divide one metric by another, so the 5 per cent of section 6.8 waits for the observability platform app, and 15 minutes is the nearest metric alert window to 10 |
| `<stamp>-<app>-no-replica` | Every app with ingress and `caps.min_replicas` above 0 | It has no running replica for 5 minutes. The deploy refuses a `min_replicas` below the caps, so only the caps promise a lower limit above 0 |

## Settings

Every app of the stamp, internal and without ingress too, gets these settings as environment variables, besides its own `env` and a secret per entry in `secrets` (section 6.4). They are set by this template on every apply; the app deploy changes only the images, sizing and profile, so they survive every deploy.

| Setting | Value |
|---|---|
| `PLATFORM_STAMP` | The stamp's name, such as `shr-web-staging` |
| `PLATFORM_ENVIRONMENT` | `environment` from `stamp.yaml` |
| `PLATFORM_TENANCY` | `shared` or `dedicated` |
| `PLATFORM_TENANTS` | The stamp's tenants, comma-separated |
| `PLATFORM_PUBLIC_URLS` | The public origins of each external app, as compact JSON: the key is the app's name, the value an array of `https://<hostname>` origins, with no trailing slash or path, the primary one first. Only an external app with at least one hostname appears; `{}` when none has one. Example: `{"web":["https://example.com","https://staging-corporate-site.trislab.com"]}` |

An app's hostnames are those of `catalog/tenants.yaml` for it, plus the derived `*.trislab.com` name (`07-catalog-and-ipam.md` section 3.1). **The primary origin** is the first: custom domains, any hostname not under `trislab.com`, come before `*.trislab.com` names, and each group is sorted alphabetically. So a product's own domain is primary once it is in the catalog, and the stamp's `trislab.com` name until then. An app's API builds the links in its e-mails, such as a password reset or an invitation, from the primary origin of its front end. A change to the hostnames changes the setting, so the next apply starts a new revision of every app.

## Logs

Every app writes its logs as one JSON object per line on standard output, never to files (ADR 0062 in `tl-cloud-infrastructure`). Azure Monitor collects the lines into `ContainerAppConsoleLogs_CL` in the landing zone's Log Analytics workspace and keeps them for 30 days (section 6.8). `tl-template-saas` and `tl-template-webapp` write this format out of the box.

| Field | Content |
|---|---|
| `timestamp` | UTC, ISO 8601 with milliseconds |
| `level` | `Trace`, `Debug`, `Information`, `Warning`, `Error`, `Critical` |
| `message`, `messageTemplate` | The rendered message, and its template so lines of one kind group together |
| `category` | The logger name |
| `trace_id`, `span_id` | The W3C ids of the current request or job |
| `environment`, `stamp` | `PLATFORM_ENVIRONMENT` and `PLATFORM_STAMP`, which this template sets on every app |
| `version` | The app's build version, which the app reads from its own build. The image is built once per commit and tagged at release, so the template passes no version to the app |
| `tenant` | The tenant id, when the request has one |
| `exception` | Type, message and stack trace, on errors |

The rules:

- **Levels.** `Error` means a person must act; `Warning` is degraded but handled; `Information` is one line per meaningful step, never per item in a loop. `Debug` and `Trace` are off outside `local`. Health probes write no `Information` line.
- **Correlation.** The app accepts the W3C `traceparent` header and returns the trace id as `X-Correlation-ID`, and as `traceId` in every ProblemDetails response. Support quotes it; the query below finds the request from it.
- **Never logged.** Secrets, tokens, connection strings, request and response bodies, e-mail addresses, names, phone numbers and IP addresses. Log the id instead.
- **Traces and metrics.** OpenTelemetry, exported only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set. This template doesn't set it yet; the observability platform app brings a collector (roadmap phase 17).

Every line of one request, across the apps of a landing zone:

```kusto
ContainerAppConsoleLogs_CL
| extend l = parse_json(Log_s)
| where tostring(l.trace_id) == "<trace id>"
| project TimeGenerated, ContainerAppName_s, level = tostring(l.level), message = tostring(l.message)
| order by TimeGenerated asc
```

The errors of the last day, by stamp and environment:

```kusto
ContainerAppConsoleLogs_CL
| where TimeGenerated > ago(1d)
| extend l = parse_json(Log_s)
| where tostring(l.level) in ("Error", "Critical")
| summarize errors = count() by stamp = tostring(l.stamp), environment = tostring(l.environment), template = tostring(l.messageTemplate)
| order by errors desc
```

## Files

| File | What it is |
|---|---|
| `stamp.schema.json` | The JSON schema of `stamp.yaml` for this release, which `stamp-check.yml` validates against |
| `generate.ps1` | Writes a stamp's `main.tf`: `pwsh generate.ps1 -Stamp stamps/<lz>/<folder> -StateAccount stplatformtfstate<nnnn>`, run from the root of `tl-cloud-infrastructure` |

## Tests

`tests/` runs offline with mock providers: `tofu init -backend=false`, then `tofu test`. The check on every PR runs them. `tests/rejected.tftest.hcl` plans on an empty state, so each rejected file fails only its own check.

## To check in the pilot

- A plan never gets `ghcr_pull_token` or `origin_certs`, so it passes a stand-in to `value_wo`, which isn't written. The apply job must pass both.
- The environment loads the Origin CA certificate, a PEM secret, from the Key Vault with `id-<stamp>-workload`.
- The No replica rule fires when an app is stopped: a static metric alert doesn't fire on missing data, so check that `Replicas` reports 0 rather than nothing (phase 10 exit test).
- The landing zone's deploy identity can link `ag-platform`, which lives in another subscription, to an alert rule.

## Changes

- `v1.3.0`: the new setting `PLATFORM_PUBLIC_URLS` on every app: the public origins of each external app, primary first (a custom domain before a `*.trislab.com` name), so an app's API can build the links in its e-mails to its front end. The new section Settings lists every setting an app may rely on. A stamp needs no change in `stamp.yaml`; its first apply on this version adds the setting, which starts a new revision of every app.
- `v1.2.0`: the new optional `network.mode`, `vnet` by default or `managed` (ADR 0058 in `tl-cloud-infrastructure`). A `managed` stamp has no subnet, NSG or range in `catalog/ipam.yaml`, so Azure creates no load balancer or public IP for it, about EUR 20 a month less per stamp; its apps keep the Cloudflare IP restrictions. `managed` is refused in a `regulated` landing zone, with `zone_redundant: true`, with a `subnet_cidr` or with an ipam range, and the mode joins the fields that can't change. A stamp without `network.mode` plans as before: a `moved` block keeps its subnet and NSG at `module.network[0]`.
- `v1.1.0`: the alert rules of section 6.8 in a prod landing zone, sent to the new input `alert_action_group_ids`, which the generator passes from `ALERT_ACTION_GROUP_IDS` in `lz-<lz>`; a prod stamp fails the plan without one. The new optional `caps.min_replicas`, 0 by default, is the lower replica limit the deploy must keep, and above 0 adds the No replica rule. A `pr<n>` check no longer matches `prod`, which failed every prod stamp. A sandbox stamp plans as before; a stamp that takes this version regenerates its `main.tf`.

- `v1.0.3`: every app with `ingress: external` admits only the `ipv4` ranges of `cloudflare_ips`, as IP restrictions on its ingress: the NSG doesn't filter traffic to the environment's public address (ADR 0027).
- `v1.0.2`: writes the Key Vault secrets through Azure Resource Manager (`azapi_resource`) instead of `azurerm_key_vault_secret`, whose refresh reads the value, which the plan identity's Key Vault Reader can't (ADR 0024). A `moved` block takes over the existing secrets.
- `v1.0.1`: binds the hostnames in `edge_hostnames`, from `EDGE_HOSTNAMES`, instead of looking up `asuid.<hostname>`: the `dns` provider failed the plan on a name that didn't exist yet (ADR 0027). The generator passes the new input.
- `v1.0.0`: first release. `Consumption` only, no zone redundancy, no `data` (section 8).
