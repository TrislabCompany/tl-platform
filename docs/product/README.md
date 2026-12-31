# What the platform parts give a product

This page is for people who decide about the platform or build a product on it. It says what these parts do, not how. Every pull request that changes what they offer updates it. How they work is in [architecture](../architecture.md).

This repository holds reusable parts and runs nothing by itself. `tl-cloud-infrastructure` and the app repositories choose a released version of each.

## What is offered

| Part | What it gives | Who uses it |
| --- | --- | --- |
| Landing zone | A separate Azure space for a group of products, with its access rights and a monthly budget that warns when spending grows | Whoever runs the cloud |
| App stamp | One environment of one product: 1 to 10 apps that can scale to zero, their secrets, restricted access from the internet, and, in production, alerts when an app fails | Whoever runs the cloud |
| Build and check | Every proposed change of an app is built, tested and scanned for known weaknesses; a change of documents only is checked without building | Developers |
| Deploy | A merged change goes to the development environment | Developers |
| Release | A version tag publishes what was already built and puts it on the test environment | Developers |
| Promote | A tested version goes to production after the environment's reviewers approve, and can be taken back to the version before | Developers, approvers |
| Dependency updates | Shared settings that propose newer versions as pull requests | Every repository |
| Local cost view | On a developer's computer, shows what the coding agents cost | Developers |

## Rules that hold

- What was tested is what reaches production: a release and a promotion build nothing again.
- Apps admit public traffic only through Cloudflare.
- A stamp can run without its own network (no fixed cost when idle) or with one (about EUR 20 a month) for regulated or private data.

## Limits

- The landing zone covers Azure only.
- A production alert on the share of failed requests is not there yet; it warns on a number of failed requests.
