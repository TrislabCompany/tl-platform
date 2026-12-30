# Generated from `tl-product-ideas` (.factory/report_lib.py), do not edit here.
"""`factory report`: how the factory is doing, as text (docs/v3/software-factory/quality.md, "Evidence, observability,
feedback"): progress per wave, delivery, what went wrong, the tokens of today and what waits for a person.

The numbers of delivery are metrics_lib's, so they mean what `factory metrics` says they mean. Only reads.
"""
import metrics_lib as M
import state_lib as S

COUNTED = (("Started", "start"), ("Failures", "failure"), ("Refused", "refused"), ("Verdicts", "verdict"),
           ("Stopped", "breaker"), ("UAT rejections", "uat-rejected"), ("Escapes", "escape"), ("Releases", "release"))


def _order(wave):
    return (0, int(wave), "") if wave.isdigit() else (1, 0, wave)


def progress(plan, state):
    """One line for each wave: its tasks by where they are."""
    waves = {}
    for unit in state["units"]:
        task = plan["steps"][unit["step"]]
        if unit["stopped"]:
            where = "stopped"
        elif task["tested"]:
            where = "tested"
        elif unit["state"] == S.DONE:
            where = "merged"
        elif unit["state"] in (S.WORK, S.REVIEW):
            where = "running"
        elif unit["state"] == S.READY:
            where = "ready"
        else:
            where = "waiting" if task["approved"] else "draft"
        found = waves.setdefault(unit["step"].split(".")[0], {})
        found[where] = found.get(where, 0) + 1
    order = ("tested", "merged", "running", "ready", "waiting", "stopped", "draft")
    return [f" wave {wave}: {sum(found.values())} tasks: " + ", ".join(f"{found[w]} {w}" for w in order if w in found)
            for wave, found in sorted(waves.items(), key=lambda kv: _order(kv[0]))] or [" no task"]


def delivery(pulls, runs, v3_steps, days):
    """`pulls` were merged in the period; `v3_steps` are metrics_lib.step_rows of the tasks that finished in it."""
    total = M.summary(pulls, runs, days)
    return [f" merged: {total['merged']} pull requests ({total['per_day']:.1f} a day)",
            f" lead time of a task: {M.spread([r['hours'] for r in v3_steps], M.duration)}",
            f" CI passed first time: {total['ci']}",
            f" rework: {total['rework']}"]


def logged(events):
    """The factory log by wave; what belongs to no task of the central plan is in one row."""
    rows = {}
    for e in events:
        rows.setdefault(e.get("wave") or "–", []).append(e["event"])
    if not rows:
        return [" nothing in the factory log"]
    return [f" wave {wave}: " + ", ".join(f"{found.count(name)} {title.lower()}" for title, name in COUNTED
                                          if name in found)
            for wave, found in sorted(rows.items(), key=lambda kv: _order(kv[0]))
            if any(name in found for _, name in COUNTED)]


def unplanned(issues, since):
    """The `urgent` issues opened in the period: each one is a time the factory could not go on by itself."""
    found = [(repo, i) for repo, i in issues if i["createdAt"][:10] >= str(since)]
    return [f" {len(found)} urgent issues"] + [f"  {i['createdAt'][:10]}  {repo}#{i['number']}  {i['title']}"
                                               for repo, i in sorted(found, key=lambda x: x[1]["createdAt"])]


def render(since, until, plan, state, events, pulls, runs, v3_steps, issues, tokens, waiting):
    days = (until - since).days + 1
    mine = [e for e in events if M.in_period(e["time"].astimezone(M.dt.timezone.utc), since, until)]
    return "\n".join([f"report: {since} to {until} (UTC)", "", "progress", *progress(plan, state), "", "delivery",
                      *delivery(pulls, runs, v3_steps, days), "", "from the factory log of this computer",
                      *logged(mine), "", "unplanned interventions", *unplanned(issues, since), "",
                      f"today: {tokens}", "", *waiting])
