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
python check.py --privacy              # content must not be stored; stop when it fails
python check.py --compose              # the compose file parses; run it after every change to docker-compose.yml
python claude-code/setup.py            # export on (new sessions only) and the job below
```

Dashboard: <http://127.0.0.1:13000>. It opens on **Claude Code usage**, for today. The **Repository** list at the top limits every panel to one repository; **(not labelled)** is what has no repository name, so the choices add up to **All**. The panels count by one of [two rules](#two-rules-for-the-repository). **Cost by source** splits the cost into the main session, each kind of subagent and the requests Claude Code makes by itself. **Sessions by cost** lists every session with its cost, requests and largest context. The row **Skills and agents** at the bottom counts, per repository, the skills loaded (by Claude or typed), the agents run and the cost of the requests made while a skill was active.

The row **MCP, plugins and skills** below it gives shares in percent of the chosen time range, for the chosen repository:

| Panel | 100% is |
| --- | --- |
| Tool calls by kind: built-in, MCP, Skill | all tool calls |
| MCP servers, MCP tools | all MCP tool calls |
| Skills | all skill loads, typed commands included |
| Plugins | all skill loads and MCP tool calls; **(no plugin)** is what no plugin provided |

A plugin's use is read from names: the `plugin:` prefix of its skills and the `plugin_<plugin>_` prefix of its MCP servers. `plugin_loaded` is not counted, because it is sent for every installed plugin in every session. MCP calls stored before the collector kept their names read **(not recorded)**. `python claude-code/usage.py --shares` prints the same tables from the session logs, without the stack.

`python claude-code/setup.py --off` switches the export off and removes the job; the job stays while another `~/.claude` or `~/.claude-*` folder still exports. `docker compose down` stops the stack and keeps the data; `down -v` deletes it. The containers start again with Docker.

**Portainer** starts with the stack: a web view of the local Docker containers, at <https://127.0.0.1:19443> (self-signed certificate, so the browser warns once). On first run, create the admin user within 5 minutes; Portainer then closes its setup page for safety, and `docker compose restart portainer` reopens it. A setup token may be printed in `docker compose logs portainer`. Portainer mounts the Docker socket read-write, because it must start, stop and inspect containers: that is root-equivalent access to the host's Docker. It is a local developer tool, on `127.0.0.1` only, and its admin password is the only protection, so choose a strong one. Its data is in the `portainer` volume.

## Software factory

The dashboard **Software factory** shows the log of the software factory: events by kind and over time, what went wrong, and every event, for all waves or the ones that the **Wave** box matches. The factory sends each line of its log to the collector (`telemetry` in its `factory.yaml`) under the service `factory`, with the event, repository, task number, cause, wave, lane, computer name and profile name. A line that is sent while the stack is down stays only in the factory's own log file.

## Two rules for the repository

| Panels | A request counts under | Source |
| --- | --- | --- |
| All above the row **By the repository worked in** | the repository the session started in; a subagent counts under its session | what Claude Code sends as it runs |
| **By repository worked in** and **By day, repository worked in and branch** | the repository and branch the agent worked in, as [`usage.py`](#summary-of-the-session-logs) works them out | the session logs |

They differ when a session of one repository sends a worker to build in another.

The second pair gets its numbers from a job that `setup.py` adds for your user: `usage.py --publish`, every 30 minutes, as a scheduled task on Windows and a crontab line elsewhere, both named `tl-observability usage`. It reads the logs, takes each request's cost from the stack by its request id, and sends Prometheus the day, repository, branch, requests, tokens, cost and requests without a cost. Nothing else. A run sends only what differs from what Prometheus holds, so running it twice changes no total, and after `down -v` the next run sends everything again. When the stack is down it still saves the totals and sends them later. How the last run went is in `~/.claude-usage/publish.log`; an old time there means the job is not running. By hand: `python claude-code/usage.py --publish`, which takes neither `--db` nor `--config`.

- **Time range:** a day shows when its start (local midnight) is inside the range, and always whole. **Last 24 hours** shows today only.
- **Cost** is what Claude Code reported for the request. **Requests without cost** never reached the stack, for example because the export was off; nothing is estimated. They are looked up again for three days.
- **Repository names** are the logs': a git folder without an `origin` remote shows here under its folder name, and as **(not labelled)** above the row. A folder outside git, and a home folder that is a repository without `origin`, are **(not labelled)** in both.
- **Side requests** are not in the logs: only the panels above the row count them.
- **One account publishes to a stack.** A second one (another user, or WSL beside Windows) would zero or hold back the other's rows: run `setup.py` in one only.
- A day with fewer requests in the saved totals than Prometheus holds is left as it is: that happens when `usage.db` was made again after Claude Code had deleted a part of the logs.
- The job runs the checkout `setup.py` was run from, so run it from one that stays. It reads `~/.claude` and `~/.claude-*`; it does not see a `CLAUDE_CONFIG_DIR` set elsewhere.

## Ports

All on `127.0.0.1` only, because nothing asks who you are.

| Port | What |
| --- | --- |
| 14317, 14318 | OTLP in, gRPC and HTTP |
| 13000 | Grafana |
| 19090, 13100, 13200 | Prometheus, Loki, Tempo |
| 13133 | Collector health |
| 19443 | Portainer (HTTPS) |

## What is kept

| Data | Kept for |
| --- | --- |
| Metrics | 365 days |
| Events | 365 days |
| Traces | 14 days |

Stored: the names of skills, agents, plugins, MCP servers and MCP tools. The collector copies the MCP server and tool names out of `tool_parameters` and then deletes it. Not stored: prompts, answers, commands, tool inputs, file paths, diffs, error messages, git branches and commits, and hook definitions.

`setup.py` leaves prompts and answers off. It switches tool details on (`OTEL_LOG_TOOL_DETAILS`), because without them our own skills and agents have no name (`custom_skill`). With them Claude Code also sends the content above to the collector on this computer, and the collector deletes it before anything is stored. `python check.py --privacy` proves it: it sends made-up events with a marker in each of those fields, reads them back from Loki, and fails when a marker was stored. Run it after every change to `otel-collector.yaml`, and after a Claude Code update look at a new event in Grafana Explore: a field it adds is stored until it is listed.

Claude Code always attaches the account's e-mail and ids; the collector deletes them before anything is stored, as it does the repository's owner and address and any folder paths.

Counting starts when the export is switched on. Earlier use does not appear in the panels above the row **By the repository worked in**. The two panels there, and `usage.py`, read it from the logs that are still there, without a cost.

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
- from the logs of the days shown, for this run only (`--no-insights` skips it): files read more than once in a session, commands that failed more than once with the first line of their error, and the longest outputs by command. File names, commands and errors appear on screen only; the totals file below gets none of them;
- per day, the logs' tokens against the stack's, and the sessions the stack did not receive.

`--shares` prints only the percentage tables of the row **MCP, plugins and skills** (`--days` and `--config` as above; all repositories). It neither reads nor writes `usage.db`.

```bash
python claude-code/usage.py --shares --days 30
```

`--corrections [N]` also lists the N (default 5) sessions with the most corrections, that is user messages that start like one ("no", "stop", "wrong", "don't", "that's not", "instead", "actually", "undo", "revert", "you forgot"); it is a heuristic and misses corrections worded another way, with their log file and a ready prompt. It calls no model and costs nothing: to have a model read them, paste the prompt into Claude Code yourself.

The totals go to `~/.claude-usage/usage.db` (`--db`), outside any repository, and stay after Claude Code deletes the logs. Claude Code keeps logs for 30 days by default, so run it at least that often. The file holds ids, times, counts, reported costs, tool, repository, branch and config folder names, and the first word of commands, and no path. A word that does not look like a program name is not kept.

- **Repository and branch** come from each log line's folder and branch. A subagent counts in the checkout it changed or ran commands in, if its tool calls name one: workers start in the orchestrator's folder and build in a worktree. A removed worktree `<repository>-<topic>` counts as branch `<topic>` of that repository. The branch is the one the log line names; for a subagent that worked in another checkout than it started in, it is the one checked out when it was first counted, and a later run does not replace it.
- **Merged pull requests** are every one merged in the repositories the sessions worked in, asked from GitHub with `gh` (`--no-gh` skips it).
- **Not in the logs:** the requests Claude Code makes on the side (session titles, prompt suggestions, web fetch summaries). Only the stack counts them.
- Logs of other computers and cloud sessions are not read.

## Labels

Every metric and event carries `host`, `lane` and `stage`, so work can be compared. `setup.py --lane <name> --stage <n>` sets them for every session on the computer (default: `main`, `0`). One value per terminal window is not set up yet.

Each also carries `vcs.repository.name`: Claude Code takes it once per session from the `origin` remote of the folder it starts in, so a worktree counts under its repository (Claude Code 2.1.269 or later). A folder without such a remote shows as "(not labelled)". The branch is not sent; the [panels by repository worked in](#two-rules-for-the-repository) take it from the logs.

After pulling a change here, run `docker compose up -d --force-recreate collector prometheus grafana`, `python check.py --wait 90` and `python check.py --privacy`, then `python claude-code/setup.py` again (with the same `--lane` and `--stage`), and start new sessions. The collector comes first: `setup.py` turns on what it has to filter.

## The numbers

- **Tokens, logs against stack:** compare `usage.py`'s daily tokens with the panel "Main session against subagents" (main plus subagents). "Tokens" also counts the side requests.
- **Cost** is Claude Code's own estimate at list prices. A subscription does not bill it.
- The totals above the row **By the repository worked in** come from the events in Loki, one per model request, so they are exact for the chosen time range. They reach back one year, as the metrics in Prometheus do.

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

Before anything is sent off a developer's computer, tool details must be off, or the content must be deleted on that computer first, by a local collector: the list under [What is kept](#what-is-kept) must not travel to the gateway.

Open for that step: Tempo is not in the platform design; where Prometheus stores its data; one gateway or two.
