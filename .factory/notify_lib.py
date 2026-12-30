# Generated from `tl-product-ideas` (.factory/notify_lib.py), do not edit here.
"""How a person hears of what waits for them: one GitHub issue, assigned to the owners, so that GitHub notifies them by
e-mail and on their phone (docs/v3/software-factory/planning.md, "How you are notified")."""

URGENT, WAITING = "urgent", "waiting-for-you"


def tell(gh, conf, repo, title, body, kind=None, urgent=False):
    """Opens the issue and returns its address. `kind` is the inbox's label, such as `uat` or `blocked`."""
    labels = ("needs-human", *([kind] if kind else []), URGENT if urgent else WAITING)
    return gh.open_issue(repo, title, body, labels, tuple(conf.get("owners") or ()))


def escalate(gh, conf, repo, number):
    """Tells a person of an issue that was opened without: what it is about did not heal by itself."""
    gh.raise_issue(repo, number, ("needs-human", URGENT), tuple(conf.get("owners") or ()))


def _values(args, long, short):
    """The values of a `gh` option that takes a list, in each of its forms."""
    out = []
    for i, a in enumerate(args):
        if a in (long, short):
            out += args[i + 1:i + 2]
        elif a.startswith(f"{long}="):
            out.append(a[len(long) + 1:])
        elif a.startswith(short) and not a.startswith("--"):
            out.append(a[len(short):].lstrip("="))
    return [x.strip() for v in out for x in v.split(",") if x.strip()]


def addressed(args, owners):
    """(the arguments, the labels they need) of a `gh` call. `gh issue create` with the label `needs-human` gets the owners
    and `waiting-for-you`, unless it says otherwise; any other call stays as it is and needs none."""
    labels = _values(args, "--label", "-l")
    if list(args[:2]) != ["issue", "create"] or "needs-human" not in labels:
        return list(args), []
    more = [] if _values(args, "--assignee", "-a") else [x for o in owners for x in ("--assignee", o)]
    if not {URGENT, WAITING} & set(labels):
        more, labels = [*more, "--label", WAITING], [*labels, WAITING]
    return [*args[:2], *more, *args[2:]], labels
