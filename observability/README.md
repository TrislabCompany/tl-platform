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

Dashboard: <http://127.0.0.1:13000>. It opens on **Claude Code usage**, for today. The **Repository** list at the top limits every panel to one repository; **(not labelled)** is what arrived without a repository name, so the choices add up to **All**. **Cost by source** splits the cost into the main session, each kind of subagent and the requests Claude Code makes by itself. **Sessions by cost** lists every session with its cost, requests and largest context.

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

No prompts, answers or tool arguments: `setup.py` leaves them off, and the collector drops those fields if a sender turns them on. Claude Code always attaches the account's e-mail and ids; the collector deletes them before anything is stored, as it does the repository's owner and address and any folder paths.

Counting starts when the export is switched on. Earlier use does not appear in the stack; `usage.py` reads it from the logs that are still there.

## Sessions that send nothing

Claude Code reads the export settings when its process starts. A session sends nothing when:

- it started before the export was switched on, and the same window or process is still open (an editor window left open for days is the usual case);
- it uses another config folder (`CLAUDE_CONFIG_DIR`) where the export is off;
- the stack was down while it ran.

`usage.py` lists the sessions that are in the logs and never reached the stack, with the likely reason. A session in an editor extension sends like one in a terminal once its window is restarted.

## Summary of the session logs

```bash
python claude-code/usage.py            # the last 7 days; --days 30 for more
```

It reads the logs of every config folder it finds (`CLAUDE_CONFIG_DIR`, `~/.claude`, `~/.claude-*`; `--config <folder>` names them instead), subagents included, and prints:

- per day, repository and branch: sessions, subagents, requests, tokens, the share of subagents, context size per request and merged pull requests;
- the text each tool returned, and commands by their first word;
- per day, the logs' tokens against the stack's, and the sessions the stack did not receive.

The totals go to `~/.claude-usage/usage.db` (`--db`), outside any repository, and stay after Claude Code deletes the logs. Claude Code keeps logs for 30 days by default, so run it at least that often. The file holds ids, times, counts, tool, repository, branch and config folder names, and the first word of commands, and no path. A word that does not look like a program name is not kept.

- **Repository and branch** come from each log line's folder and branch. A subagent counts in the checkout it changed or ran commands in, if its tool calls name one: workers start in the orchestrator's folder and build in a worktree. A removed worktree `<repository>-<topic>` counts as branch `<topic>` of that repository. The branch is the one the log line names; for a subagent that worked in another checkout than it started in, it is the one checked out when it was first counted, and a later run does not replace it.
- **Merged pull requests** are every one merged in the repositories the sessions worked in, asked from GitHub with `gh` (`--no-gh` skips it).
- **Not in the logs:** the requests Claude Code makes on the side (session titles, prompt suggestions, web fetch summaries). Only the stack counts them.
- Logs of other computers and cloud sessions are not read.

## Labels

Every metric and event carries `host`, `lane` and `stage`, so work can be compared. `setup.py --lane <name> --stage <n>` sets them for every session on the computer (default: `main`, `0`). One value per terminal window is not set up yet.

Each also carries `vcs.repository.name`: Claude Code takes it once per session from the `origin` remote of the folder it starts in, so a worktree counts under its repository (Claude Code 2.1.269 or later). A folder without such a remote shows as "(not labelled)". The branch is not sent.

After pulling a change here, run `python claude-code/setup.py` again (with the same `--lane` and `--stage`), `docker compose up -d --force-recreate collector`, and start new sessions.

## The numbers

- **Tokens, logs against stack:** compare `usage.py`'s daily tokens with the panel "Main session against subagents" (main plus subagents). "Tokens" also counts the side requests.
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
