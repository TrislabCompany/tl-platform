# Generated from `tl-product-ideas` (.factory/records_lib.py), do not edit here.
"""The fields of the central plan that only the factory writes (docs/v3/software-factory/process.md): `approved` by the
approval pull request, `tested` and `released` by the records pull request, and what `plan check --base` lets each of them
change. A person's acceptance is what finish_lib reads from the UAT issues. No network but through `gh`.
"""
import re

import yaml

import evidence_lib as E
import finish_lib as F
import github_lib as G
import plan_lib as P
import plan_schema_lib as PS
import release_lib as Rel
import waves_lib as W

RECORDED = ("tested", "released")
EVIDENCE_FILE = re.compile(re.escape(PS.EVIDENCE) + r"/w\d+-[a-z0-9-]+/\d+(\.\d+){3}\.yaml")


class RecordError(RuntimeError):
    pass


def load(files, names):
    """The entries of a plan without errors."""
    errors = PS.check(files, {}, names)
    if errors:
        raise RecordError("the plan has errors:\n  " + "\n  ".join(errors))
    return PS.entries(files)[0]


def merged_plan(clone, conf):
    """(files of the plan, files of the evidence, names) as they are on origin/main: only what has merged counts."""
    ref = "origin/main"

    def listed(folder):
        return W.git(clone, "ls-tree", "--name-only", ref, "--", folder).splitlines()
    W.git(clone, "fetch", "-q", "origin", "main")
    catalogs = {p: W.git(clone, "show", f"{ref}:{p}") for p in PS.CATALOGS if listed(p)}
    decisions = [p.rsplit("/", 1)[-1] for p in listed(PS.DECISIONS + "/")]
    return (P.read_ref(clone, ref, PS.PLAN, (".md", ".yaml", ".yml")), P.read_ref(clone, ref, PS.EVIDENCE, (".yaml",)),
            PS.names_of(conf, catalogs, decisions))


def approval_of(clone, conf, gh, entries, number):
    """{by, date, pull} of the merge that approved a task, or None."""
    entry = entries[number]
    sha = W.git(clone, "log", "-1", "--format=%H", "-G^approved: ", "origin/main", "--", f"{PS.PLAN}/{entry['path']}")
    pull = sha.strip() and gh.pull_of_commit(conf["headquarters"], sha.strip())
    if not pull:
        return None
    by = gh.merged(conf["headquarters"], pull)["by"]
    return {"by": by, "date": entry["fields"]["approved"], "pull": pull}


def stamp(text, field, value):
    """The text of a task with one more line at the end of its front matter."""
    head, body = text.split("\n---\n", 1)
    return f"{head}\n{field}: {value}\n---\n{body}"


# ---------------------------------------------------------------- approve
def approve(files, names, number, today):
    """{path inside the plan: text} of the draft tasks under a wave, lane, phase or task, now approved."""
    entries = load(files, names)
    if number not in entries:
        raise RecordError(f"there is no wave, lane, phase or task {number} in the merged plan")
    out = {e["path"]: stamp(files[e["path"]], "approved", today) for n, e in entries.items()
           if e["level"] == "task" and (n == number or n.startswith(number + ".")) and not e["fields"].get("approved")}
    if not out:
        raise RecordError(f"nothing under {number} is a draft task: there is nothing to approve")
    errors = PS.check({**files, **out}, {}, names)
    if errors:
        raise RecordError(f"{number} is not ready to approve:\n  " + "\n  ".join(errors))
    return out


# ---------------------------------------------------------------- what a change of the factory's fields may be
def _added(old, new):
    """(the factory fields that `new` adds to `old`, whether it changes nothing else)."""
    try:
        was, now = PS.front_matter(old)[0], PS.front_matter(new)[0]
    except PS.PlanError:
        return {}, False
    added = {k: now[k] for k in PS.FACTORY_FIELDS if k in now and k not in was}
    head, sep, body = new.partition("\n---\n")
    kept = "\n".join(line for line in head.split("\n") if line.split(":")[0] not in added)
    return added, kept + sep + body == old


def _date_tested(number, entry, answer, gh):
    """The date on which a task counts as tested, or None: a person's acceptance of a commit that holds all its merged
    work, or for `uat: auto` its merge."""
    repo = entry["fields"]["repo"]
    merged = [p for p in gh.pulls(repo) if p["merged"] and G.step_of(p)[0] == number]
    if not merged or answer["rejected"] or answer["reverted"]:
        return None
    if entry["fields"]["uat"] == "auto":
        return max(gh.merged(repo, p["number"])["at"] for p in merged)[:10]
    if not answer["accepted"] or F.merged_after(entry, number, answer["accepted"][2], gh):
        return None
    return answer["accepted"][1][:10]


def _released(number, entry, comp, tag, gh):
    """The problems of a task's release tag."""
    repo = entry["fields"]["repo"]
    plain = comp and re.match(r"^v\d", tag) and None in Rel._please(gh, repo)  # release-please without components
    if comp and not (plain or tag.startswith(f"{comp}/v")):
        return [f"task {number}: the tag {tag} is not one of {comp}, which its phase releases"]
    if tag not in gh.tag_names(repo):
        return [f"task {number}: there is no tag {tag}"]
    head = gh.commit_of(repo, tag)
    early = [p for p in gh.pulls(repo) if p["merged"] and G.step_of(p)[0] == number
             and not gh.contains(repo, gh.merged(repo, p["number"])["sha"], head)]
    return [f"task {number}: the tag {tag} does not hold #{p['number']}" for p in early]


def check_changes(before, after, evidence_before, evidence, outside, conf, gh, names, approval):
    """Every problem of the factory's fields and evidence between two states of the plan. `outside` are the changed
    paths of the repository that are neither plan nor evidence. A records change has to be what `records` writes from
    what GitHub says, so nothing in it is taken on trust."""
    protected = PS.factory_changes(before, after)
    records = sorted(p for p in set(evidence_before) | set(evidence) if evidence_before.get(p) != evidence.get(p))
    if not protected and not records:
        return []
    refused = protected + [f"{PS.EVIDENCE}/{p}: evidence is written only by the factory" for p in records]
    changed = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))
    stamps = {}
    for path in changed:
        if path not in before or path not in after:
            return refused
        added, only = _added(before[path], after[path])
        if not added or not only:
            return refused
        stamps[path] = added
    if not records and all(set(a) == {"approved"} for a in stamps.values()):
        return []  # the approval pull request: a person merges it
    if any("approved" in a for a in stamps.values()):
        return refused
    out = [f"{p}: a records pull request changes nothing but the factory's fields and evidence" for p in sorted(outside)]
    entries = PS.entries(after)[0]
    by_path = {e["path"]: (n, e) for n, e in entries.items()}
    stamped = {by_path[p][0]: p for p in stamps if p in by_path}
    files = {n: f"{p.split('/')[0]}/{n}.yaml" for n, p in stamped.items()}
    out += [f"{PS.EVIDENCE}/{p}: changes without its task" for p in records if p not in files.values()]
    try:
        releases = {}
        for number, path in stamped.items():
            if "released" in stamps[path]:
                entry, tag = by_path[path][1], stamps[path]["released"]
                releases[number] = (tag, str(yaml.safe_load(evidence[files[number]])["released"]["date"]))
                phase = entries.get(number.rsplit(".", 1)[0])
                comp = phase["fields"].get("release", "none") if phase else "none"
                out += _released(number, entry, None if comp == "none" else comp, tag, gh)
        def ran(number):  # only the computer that built it knows these two, so they are read from the record itself
            effort = (yaml.safe_load(evidence.get(files.get(number), "")) or {}).get("effort") or {}
            return {k: effort[k] for k in ("computer", "profile") if k in effort}

        expected, written, notes = records_of(before, names, conf, gh, approval, releases, evidence_before, ran)
        for number, path in sorted(stamped.items()):
            record = files[number]
            if expected.get(path) != after[path]:
                why = next((n for n in notes if n.startswith((f"{number}:", f"{F.unit_of(entries, number)}:"))), "")
                out.append(f"task {number}: these fields are not what GitHub and the UAT say" + (f" ({why})" if why else ""))
            elif record not in evidence or yaml.safe_load(evidence[record]) != yaml.safe_load(written[record]):
                out.append(f"{PS.EVIDENCE}/{record}: is missing, or not what GitHub and the UAT say")
    except (G.GitHubError, F.FinishError, RecordError, OSError, KeyError, TypeError, yaml.YAMLError) as e:
        out.append(f"the records cannot be checked: {e!r}")
    return out


def not_records(changes):
    """Why a change is not a records change alone, else []. `changes` is {path of the repository: (old, new)}, None for a
    file that is not there. Whether what it writes is true is check_changes()'s question."""
    out, stamped = [], False
    for path, (old, new) in sorted(changes.items()):
        if new is not None and EVIDENCE_FILE.fullmatch(path):
            continue
        added, only = _added(old, new) if path.startswith(PS.PLAN + "/") and old and new else ({}, False)
        if only and added and set(added) <= set(RECORDED):
            stamped = True
        else:
            out.append(f"{path} is not a change of the factory's records")
    return out if out or stamped else ["it writes no record on a task"]


# ---------------------------------------------------------------- the records pull request
def _merged(number, repo, gh):
    mine = [p for p in gh.pulls(repo) if G.step_of(p)[0] == number]
    return bool(mine) and all(p["merged"] for p in mine)


def _tested(entries, conf, gh):
    """({task: (date, its answer, the UAT issue)} of the tasks that count as tested now, notes): all of a phase together,
    and a task with `release: alone` by itself. A phase that cannot be read or judged is a note, and stops no other."""
    out, notes = {}, []
    units = dict.fromkeys(F.unit_of(entries, n) for n, e in entries.items() if e["level"] == "task")
    for unit in units:
        tasks = F.tasks_of(entries, unit)
        if all(entries[n]["fields"].get("tested") for n in tasks):
            continue
        ready, waits = {}, []
        try:
            answers, issue = F.answers(entries, unit, conf, gh)
            returned = F.returned(entries, conf, gh)
            for number in tasks:
                fields, answer = entries[number]["fields"], answers[number]
                gone = F.taken_out(answer, gh)
                if gone:
                    continue
                date = None
                if gone is None and fields.get("approved") and number not in returned \
                        and _merged(number, fields["repo"], gh):
                    date = _date_tested(number, entries[number], answer, gh)
                if date:
                    ready[number] = (date, answer, issue)
                else:
                    waits.append(number)
        except (F.FinishError, G.GitHubError) as e:
            notes.append(f"{unit}: not recorded, {e}")
            continue
        due = {n: found for n, found in ready.items() if not entries[n]["fields"].get("tested")}
        if not waits:
            out.update(due)
        elif due:
            notes.append(f"{unit}: waits for {', '.join(waits)}")
    return out, notes


def records_of(files, names, conf, gh, approval, releases, evidence=None, ran=None):
    """({plan path: text}, {evidence path: text}, lines) of what is due. `approval(number)` is {by, date, pull} of the
    merge that approved a task, or None. `releases` is {task: (tag, date)} of what `factory release` has tagged.
    `ran(number)` is {computer, profile} of a task, where they are known."""
    entries, evidence = load(files, names), evidence or {}
    due, notes = _tested(entries, conf, gh)
    new, written = {}, {}
    for number in sorted(set(due) | set(releases)):
        entry = entries.get(number)
        if not entry or entry["level"] != "task":
            notes.append(f"{number}: there is no such task")
            continue
        fields, path = entry["fields"], entry["path"]
        record = f"{path.split('/')[0]}/{number}.yaml"
        release = releases.get(number) if not fields.get("released") else None
        if number in due:
            date, answer, issue = due[number]
            try:
                found, why = E.build(number, entry, conf, gh, approval(number), date, answer, issue,
                                     ran(number) if ran else None)
            except G.GitHubError as e:
                found, why = None, str(e)
            if not found:
                notes.append(f"{number}: not recorded, {why}")
                continue
            text = stamp(files[path], "tested", date)
        elif release and fields.get("tested") and record in evidence:
            found, text = yaml.safe_load(evidence[record]), files[path]
        else:
            continue
        if release:
            text = stamp(text, "released", release[0])
            found["released"] = {"tag": release[0], "date": release[1]}
        new[path], written[record] = text, E.dump(found)
    return new, written, notes
