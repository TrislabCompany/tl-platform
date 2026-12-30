# Architecture

`tl-platform` holds versioned parts that other repositories pin. Nothing is applied from here. The folders, and what
each one is released as, are in the [repository map](../AGENTS.md#repository-map).

## How the parts reach a consumer

| Part | Used by | Pinned by |
| --- | --- | --- |
| `landing-zone` module | `landing-zones/_root` in `tl-cloud-infrastructure` | Release tag |
| Stamp templates, with the building blocks in `blocks/` | The stamps in `tl-cloud-infrastructure` | Release tag |
| App workflows `app-*.yml` | App repositories | Release tag of `app-workflows` |
| Factory workflows | Repositories of the factory | A commit of `main` |
| Images | Stamp templates and apps | Version and digest |
| Renovate preset | Every Trislab repository | Read from `main` |

What a consumer relies on in each of these is its contract: [`contracts.md`](../.claude/rules/contracts.md).

## The local telemetry stack

`observability/` runs on a developer's computer only and is not released:
[`observability/README.md`](../observability/README.md).
