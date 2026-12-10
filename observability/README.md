# Local telemetry

Shows what Claude Code costs and how it works: tokens, cost, sessions, cache reuse and failed tool calls. It runs on the developer's computer with Docker. Nothing signs in anywhere and nothing here costs money.

```text
Claude Code ----\                     /--> Prometheus (metrics) ------\
                 --> OTel Collector --+--> Loki (events) -------------+--> Grafana
products (later) /                    \--> Tempo (traces) ------------/
```

## Start

Run from this folder, in a checkout that stays: the containers read their configuration from it. Use the main clone, not a worktree that will be removed.

```bash
docker compose up -d
python check.py --wait 90
python claude-code/setup.py            # switch Claude Code's export on; new sessions only
```

Dashboard: <http://127.0.0.1:13000>. It opens on **Claude Code usage**, for today.

`python claude-code/setup.py --off` switches the export off. `docker compose down` stops the stack and keeps the data; `down -v` deletes it. The containers start again with Docker.

## Ports

All on `127.0.0.1` only, because nothing asks who you are.

| Port | What |
| --- | --- |
| 14317, 14318 | OTLP in, gRPC and HTTP |
| 13000 | Grafana |
| 19090, 13100, 13200 | Prometheus, Loki, Tempo |
| 13133 | Collector health |

## What is kept

| Data | Kept for |
| --- | --- |
| Metrics | 90 days |
| Events | 30 days |
| Traces | 14 days |

No prompts, answers or tool arguments: `setup.py` leaves them off, and the collector drops those fields if a sender turns them on. Claude Code always attaches the account's e-mail and ids; the collector deletes them before anything is stored.

Counting starts when the export is switched on. Earlier use does not appear.

## Labels

Every metric and event carries `host`, `lane` and `stage`, so work can be compared. `setup.py --lane <name> --stage <n>` sets them for every session on the computer (default: `main`, `0`). One value per terminal window is not set up yet.

## The numbers

- **Cost** is Claude Code's own estimate at list prices. A subscription does not bill it.
- The dashboard's totals come from the events in Loki, one per model request, so they are exact for the chosen time range. They reach back 30 days. The metrics in Prometheus reach back 90.

## Not yet

- Products do not send here yet. They export through the framework once an endpoint is set.
- Claude Code traces are not switched on (they are a beta).

## Moving to Azure

Described here, not built.

| Topic | Local | Azure |
| --- | --- | --- |
| Configuration, dashboards, labels | in git | the same files |
| Storage | Docker volumes | a persistent disk and Blob storage |
| Claude Code sends to | localhost | its own gateway, with a token |
| Products send to | localhost | a gateway inside their environment |
| Sign-in | none | Entra |
| Old data | | not moved |

Open for that step: Tempo is not in the platform design; where Prometheus stores its data; one gateway or two.
