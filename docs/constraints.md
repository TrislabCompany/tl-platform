# Constraints

What every change to the platform's parts has to stay within. This page only points to the rules and files that hold
the detail; where it disagrees with one of them, they are right.

## Security

- Nothing signs in from this repository, and tags are made only as [Rules](../AGENTS.md#rules) says.
- Workflow permissions, pinned actions and images, and untrusted input in a run:
  [`workflows.md`](../.claude/rules/workflows.md).
- The repository is public: no secrets, customer names, subscription ids or internal URLs.

## Privacy

- What a workflow may log: [`workflows.md`](../.claude/rules/workflows.md).
- The local telemetry stack keeps its data on the developer's computer:
  [`observability/README.md`](../observability/README.md).

## Cost

- Build only what the pilots need ([Rules](../AGENTS.md#rules)).
- Every landing zone gets a monthly budget with alerts at 50, 80 and 100 per cent: `landing-zone/budget.tf`. The amount
  is set where the landing zone is used.

## Performance budgets

None. No service runs from this repository.

## Accessibility

Not applicable: there is no user interface of a product here.

## Supported versions

| What | Version | Set in |
| --- | --- | --- |
| OpenTofu | 1.12.6 or newer | `.opentofu-version`, each `versions.tf` |
| Providers | Pinned with `~>` | Each `versions.tf` |
| Node.js in the app workflows | 26 | `.github/workflows/` |
| Actions and images | Pinned by commit SHA and digest | Where used |

A change that breaks a consumer is a major version: [Rules](../AGENTS.md#rules).
