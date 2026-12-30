# Generated from `tl-product-ideas` (.factory/plan_schema_lib.py), do not edit here.
"""The central plan, docs/v3/plan/ (docs/v3/software-factory/plan-format.md): `factory plan new|check|migrate|templates`.

The schemas in schemas/ say what each file holds; the templates and the field reference are generated from them. The
plan is in tl-product-ideas only. The repositories' own docs/plan/ (schema 1) is read by plan_lib.py. No network.
"""
import datetime as dt
import functools
import json
import os
import re
import subprocess
import textwrap
import unicodedata

import yaml

import plan_lib as P

HERE = os.path.dirname(os.path.abspath(__file__))
PLAN, EVIDENCE, TEMPLATES = "docs/v3/plan", "docs/v3/evidence", "templates/plan"
DECISIONS = "docs/v3/decisions"
VERSION = 2  # of the layout; plan/README.md holds it
SCHEMAS = ("wave", "lane", "phase", "task", "planning", "priorities", "question", "evidence")
LEVELS = ("wave", "lane", "phase", "task")
FACTORY_FIELDS = ("approved", "tested", "released")
TOP_FILES = {"README.md", "priorities.yaml", "open-questions.md", "not-planned.md", "number-map.md"}
CATALOGS = {"product-saas/catalog.yaml": "products", "product-website/catalog.yaml": "websites",
            "product-webapp/catalog.yaml": "webapps"}
PART = r"(?:0|[1-9]\d*)"  # no leading zero: 3.04 would be 3.4 a second time
NUMBER = re.compile(rf"^({PART}(?:\.{PART}){{0,3}})-[^.]")
WAVE_FOLDER = re.compile(rf"w({PART})-[^/]+$")
FENCE = re.compile(r"^\s*(```|~~~)\s*(.*?)\s*$")
# version: (path, text) -> text, from that version to the next one. A change of a schema adds one here.
MIGRATIONS = {}


class PlanError(ValueError):
    pass


# ---------------------------------------------------------------- reading
class _Loader(yaml.SafeLoader):
    """YAML where a date stays text, and a field given twice is an error instead of the last one winning."""


_Loader.yaml_implicit_resolvers = {key: [r for r in found if r[0] != "tag:yaml.org,2002:timestamp"]
                                   for key, found in yaml.SafeLoader.yaml_implicit_resolvers.items()}


def _mapping(loader, node):
    seen = set()
    for key, _ in node.value:
        if not isinstance(key, yaml.ScalarNode):  # {{x}} left in a file
            raise yaml.constructor.ConstructorError(None, None, "a field's name is not a text", key.start_mark)
        if key.value in seen:
            raise yaml.constructor.ConstructorError(None, None, f"{key.value} is given twice", key.start_mark)
        seen.add(key.value)
    return {str(k): v for k, v in loader.construct_mapping(node, deep=True).items()}


_Loader.add_constructor("tag:yaml.org,2002:map", _mapping)


def parse(text):
    try:
        return yaml.load(text, _Loader)
    except yaml.YAMLError as e:
        raise PlanError("not YAML: " + " ".join(str(e).split())[:200]) from None


def front_matter(text):
    """(fields, body)."""
    parts = text.split("---\n", 2)
    if len(parts) < 3 or parts[0].strip():
        raise PlanError("no front matter")
    fields = parse(parts[1])
    if not isinstance(fields, dict):
        raise PlanError("no front matter")
    return fields, parts[2]


@functools.lru_cache(maxsize=None)
def schema(name):
    with open(os.path.join(HERE, "schemas", f"{name}.schema.json"), encoding="utf-8") as f:
        return json.load(f)


@functools.lru_cache(maxsize=None)
def _validator(name):
    try:
        import jsonschema  # only the plan commands need it
    except ImportError:
        raise PlanError("the plan needs the package jsonschema: pip install jsonschema") from None
    return jsonschema.Draft202012Validator(schema(name), format_checker=jsonschema.FormatChecker())


def validate(name, data):
    """The problems of one file's fields."""
    out = []
    for e in sorted(_validator(name).iter_errors(data), key=lambda e: str(list(e.absolute_path))):
        where = ".".join(str(p) for p in e.absolute_path)
        message = "needs wave or lane, and not both" if e.validator == "oneOf" else e.message
        out.append(f"{where}: {message}" if where else message)
    return out


def read_files(folder, ends=(".md", ".yaml", ".yml")):
    """{path inside the folder: text}."""
    out = {}
    for base, _, names in os.walk(folder):
        for n in names:
            if n.endswith(ends):
                path = os.path.join(base, n)
                with open(path, encoding="utf-8") as f:
                    out[os.path.relpath(path, folder).replace(os.sep, "/")] = f.read()
    return out


def known(top, conf):
    """The repositories, products and decisions that a plan may name, from the files of a working tree."""
    catalogs = {}
    for path in CATALOGS:
        full = os.path.join(top, path)
        if os.path.exists(full):
            with open(full, encoding="utf-8") as f:
                catalogs[path] = f.read()
    folder = os.path.join(top, DECISIONS)
    return names_of(conf, catalogs, os.listdir(folder) if os.path.isdir(folder) else [])


def names_of(conf, catalogs, decision_files):
    """known() from {path of a catalog: text} and the names of the decision files."""
    repos = {conf["headquarters"], *(w["repo"] for w in conf["waves"]), *conf.get("starters", []),
             *conf.get("person_merges", []), *conf.get("other_repos", [])}
    products = set()
    for path, text in catalogs.items():
        found = (yaml.safe_load(text) or {}).get(CATALOGS[path]) or []
        products |= {e["id"] for e in found}
        repos |= {e["repo"] for e in found if e.get("repo")}
    decisions = {f"ADR-{m.group(1)}" for n in decision_files if (m := re.match(r"adr-(\d{3})-", n))}
    return {"repos": repos, "products": products, "decisions": decisions}


def entries(files):
    """({number: entry} of the waves, lanes, phases and tasks, problems of single files) of {path: text}."""
    return _load(files)


def numbers_in(paths):
    """Every number that a file or folder name holds."""
    out = set()
    for path in paths:
        for part in path.split("/"):
            if m := WAVE_FOLDER.match(part) or NUMBER.match(part):
                out.add(m.group(1))
    return out


def used_numbers(top):
    """The numbers of every plan file that any commit here ever had: a number is never reused."""
    r = subprocess.run(["git", "-C", top, "log", "--all", "--name-only", "--format=", "--", PLAN, EVIDENCE],
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise PlanError(f"git log failed, so a used number could be given again: {r.stderr.strip()[:200]}")
    return numbers_in(r.stdout.splitlines())


# ---------------------------------------------------------------- the files of a plan
def _level(path):
    """(level or "planning", the number of its folder or file) from the path alone; (None, None) when it is no file."""
    parts = path.split("/")
    wave = WAVE_FOLDER.match(parts[0])
    if not wave or len(parts) < 2:
        return None, None
    numbers = [wave.group(1)]
    for folder in parts[1:-1]:
        m = NUMBER.match(folder)
        if not m or m.group(1).count(".") != len(numbers):
            return None, None
        numbers.append(m.group(1))
    name, depth = parts[-1], len(numbers)
    if name == "README.md" and depth <= 3:
        return LEVELS[depth - 1], numbers
    if name == "planning.yaml" and depth <= 2:
        return "planning", numbers
    m = NUMBER.match(name)
    if depth == 3 and name.endswith(".md") and m and m.group(1).count(".") == 3:
        return "task", [*numbers, m.group(1)]
    return None, None


def _sections(level, fields, body):
    """The problems of the headings and of what must be under them."""
    out = [f"no ## {s['heading']} heading" for s in schema(level)["x-sections"]
           if not re.search(rf"^## {re.escape(s['heading'])}[ \t]*$", body, re.M)]
    if level != "task" or out:
        return out
    if not re.search(r"^- \[[ xX]\] \S", P.section(body, "Done when"), re.M):
        out.append("Done when has no checklist line")
    if fields.get("uat") == "person" and not P.section(body, "What to test"):
        out.append("uat: person needs steps under What to test")
    return out


def _load(files):
    """({number: entry} of waves, lanes, phases and tasks, problems of single files)."""
    entries, errs = {}, []
    for path in sorted(files):
        if path in TOP_FILES:
            continue
        level, numbers = _level(path)
        if not level:
            errs.append(f"{path}: not a file of the plan, or in a folder whose number does not fit")
            continue
        parents = [n for i, n in enumerate(numbers[:-1]) if i and not n.startswith(numbers[i - 1] + ".")]
        if parents or (len(numbers) > 1 and not numbers[-1].startswith(numbers[-2] + ".")):
            errs.append(f"{path}: {numbers[-1]} does not fit the folder of {numbers[-2]}")
            continue
        try:
            fields, body = (parse(files[path]), "") if level == "planning" else front_matter(files[path])
        except PlanError as e:
            errs.append(f"{path}: {e}")
            continue
        bad = validate(level, fields)
        errs += [f"{path}: {b}" for b in bad]
        if level == "planning":
            key = "wave" if len(numbers) == 1 else "lane"
            if not bad and fields.get(key) != numbers[-1]:
                errs.append(f"{path}: {key} does not fit the folder of {numbers[-1]}")
            elif not bad and not fields.get("phase", numbers[-1] + ".").startswith(numbers[-1] + "."):
                errs.append(f"{path}: phase {fields['phase']} does not fit the folder of {numbers[-1]}")
            continue
        errs += [f"{path}: {x}" for x in _sections(level, fields, body)]
        number = fields.get(level)
        if number != numbers[-1]:
            errs.append(f"{path}: {level} {number} does not fit its folder or file name, which say {numbers[-1]}")
            continue
        if number in entries:
            errs.append(f"{path}: {number} is also in {entries[number]['path']}")
            continue
        if not bad:
            entries[number] = {"level": level, "path": path, "fields": fields, "body": body,
                               "folder": path.rpartition("/")[0]}
    # A README that is missing: its folder's files have no parent.
    folders = {p.rpartition("/")[0] for p in files if "/" in p and _level(p)[0]}
    for folder in sorted(folders):
        parts = folder.split("/")
        errs += [f"{'/'.join(parts[:i])}: has no README.md" for i in range(1, len(parts) + 1)
                 if f"{'/'.join(parts[:i])}/README.md" not in files]
    return entries, list(dict.fromkeys(errs))


def _blocks(text):
    """(the yaml blocks, problems). Every other code block is a problem: a question in it would block nothing."""
    out, errs, mark, lines = [], [], None, []
    for line in text.split("\n"):
        m = FENCE.match(line)
        if mark is None:
            if m:
                mark, language, lines = m.group(1), m.group(2), []
        elif m and m.group(1) == mark and not m.group(2):
            if language in ("yaml", "yml"):
                out.append(textwrap.dedent("\n".join(lines)))
            else:
                errs.append(f"open-questions.md: a code block that is not yaml: {language or 'no language'}")
            mark = None
        else:
            lines.append(line)
    if mark:
        errs.append("open-questions.md: a code block is not closed")
    return out, errs


def _questions(text):
    out = []
    blocks, errs = _blocks(text)
    for i, block in enumerate(blocks, 1):
        try:
            fields = parse(block)
        except PlanError as e:
            errs.append(f"open-questions.md: block {i}: {e}")
            continue
        bad = validate("question", fields)
        errs += [f"open-questions.md: block {i}: {b}" for b in bad]
        if not bad:
            if any(q["id"] == fields["id"] for q in out):
                errs.append(f"open-questions.md: {fields['id']} is there twice")
            out.append(fields)
    return out, errs


def _circles(edges):
    errs, done = [], set()

    def visit(node, path):
        if node in done:
            return
        if node in path:
            errs.append("the needs go in a circle: " + " > ".join([*path[path.index(node):], node]))
            return
        for other in edges.get(node, []):
            visit(other, [*path, node])
        done.add(node)

    for node in sorted(edges):
        visit(node, [])
    return errs


def _needs(entries, names):
    """Needs that point nowhere, name an unknown repository, or go in a circle. A phase is tested when all its tasks
    are, so it needs each of them."""
    errs, edges = [], {}
    phase_of = {n: n.rsplit(".", 1)[0] for n, e in entries.items() if e["level"] == "task"}
    for number, entry in entries.items():
        if entry["level"] not in ("phase", "task"):
            continue
        mine = edges.setdefault(number, [])
        here = phase_of.get(number, number)
        if number in phase_of:
            edges.setdefault(here, []).append(number)
        for text in entry["fields"]["needs"]:
            if re.fullmatch(r"\d+(\.\d+){2,3}", text):
                if text not in entries:
                    errs.append(f"{entry['path']}: needs {text}, which points nowhere")
                    continue
                if number not in phase_of and phase_of.get(text) == number:
                    errs.append(f"{entry['path']}: the needs go in a circle: a phase cannot need its own task {text}")
                # A task of another phase means that whole phase.
                mine.append(phase_of[text] if text in phase_of and phase_of[text] != here else text)
                continue
            kind, parts = P.need(text)
            if kind not in ("version", "contract"):
                errs.append(f"{entry['path']}: need {text} has none of the four forms")
            elif parts["repo"] not in names["repos"]:
                errs.append(f"{entry['path']}: need {text}: unknown repository {parts['repo']}")
    for task, phase in phase_of.items():
        edges[task] += [n for n in edges.get(phase, []) if phase_of.get(n) != phase]
    return errs + _circles(edges)


def _lane_rules(entries, names):
    errs, lanes = [], {}
    for entry in entries.values():
        path, fields = entry["path"], entry["fields"]
        if "repo" in fields and fields["repo"] not in names["repos"]:
            errs.append(f"{path}: unknown repository {fields['repo']}")
        if fields.get("product") and fields["product"] not in names["products"]:
            errs.append(f"{path}: unknown product {fields['product']}")
        errs += [f"{path}: unknown decision {d}" for d in fields.get("decisions", []) if d not in names["decisions"]]
        errs += P._path_errors(path, fields.get("paths", []))
        errs += P._path_errors(f"{path}: shared", fields.get("shared", []))
        if entry["level"] == "lane":
            wave = entries.get(fields["lane"].split(".")[0])
            if wave:
                lanes.setdefault(wave["fields"]["wave"], []).append(
                    (entry, fields.get("repo") or wave["fields"]["repo"]))
    for wave, found in lanes.items():
        shared = entries[wave]["fields"].get("shared", [])
        for i, (one, repo) in enumerate(found):
            for other, other_repo in found[i + 1:]:
                if one["fields"]["module"] == other["fields"]["module"]:
                    errs.append(f"{other['path']}: module {one['fields']['module']} is also in {one['path']}")
                if repo == other_repo:
                    errs += [f"{other['path']}: paths overlap with {one['path']}: {a} and {b}"
                             for a, b in P.clashes(one["fields"]["paths"], other["fields"]["paths"], shared)]
    return errs


def _task_rules(entries, questions):
    errs = []
    for number, entry in entries.items():
        if entry["level"] != "task":
            continue
        path, fields = entry["path"], entry["fields"]
        wave = entries.get(number.split(".")[0])
        lane = entries.get(".".join(number.split(".")[:2]))
        if wave and lane and fields["repo"] == (lane["fields"].get("repo") or wave["fields"]["repo"]):
            allowed = lane["fields"]["paths"] + wave["fields"].get("shared", [])
            errs += [f"{path}: path {p} is outside the lane's paths" for p in fields["paths"]
                     if not any(P.covers(a, p) or a.removesuffix("/**").strip("/").lower() == p.strip("/").lower()
                                for a in allowed)]
        if "approved" not in fields:
            continue
        if re.search(r"\bTBD\b", json.dumps(fields) + entry["body"]):
            errs.append(f"{path}: is approved with TBD in it")
        if not P.section(entry["body"], "Why"):
            errs.append(f"{path}: is approved without a text under Why")
        blocked = {number, number.rsplit(".", 1)[0]}
        errs += [f"{path}: is approved while open question {q['id']} blocks it" for q in questions
                 if not q.get("answer") and blocked & set(q["blocks"])]
    return errs


def _evidence(evidence, entries, names):
    errs = []
    for path, text in sorted(evidence.items()):
        m = re.fullmatch(r"w(\d+)-[^/]+/(\d+(?:\.\d+){3})\.yaml", path)
        try:
            fields = parse(text)
        except PlanError as e:
            errs.append(f"{EVIDENCE}/{path}: {e}")
            continue
        bad = validate("evidence", fields)
        errs += [f"{EVIDENCE}/{path}: {b}" for b in bad]
        if not m or m.group(2).split(".")[0] != m.group(1) or not bad and fields["task"] != m.group(2):
            errs.append(f"{EVIDENCE}/{path}: the file does not fit <wave folder>/<task>.yaml")
            continue
        wave = entries.get(m.group(1))
        if m.group(2) not in entries or not wave or wave["folder"] != path.split("/")[0]:
            errs.append(f"{EVIDENCE}/{path}: task {m.group(2)} of this wave folder points nowhere")
        if not bad and fields["repo"] not in names["repos"]:
            errs.append(f"{EVIDENCE}/{path}: unknown repository {fields['repo']}")
    return errs


def check(files, evidence, names):
    """Every problem of the plan of {path: text}. `names` is known()'s."""
    errs = []
    try:
        version = front_matter(files.get("README.md", ""))[0].get("schema")
    except PlanError:
        version = None
    if version != VERSION:
        errs.append(f"README.md: schema {version} is not the schema {VERSION} of this version of the factory")
    entries, bad = _load(files)
    errs += bad
    if "priorities.yaml" in files:
        try:
            errs += [f"priorities.yaml: {b}" for b in validate("priorities", parse(files["priorities.yaml"]))]
        except PlanError as e:
            errs.append(f"priorities.yaml: {e}")
    questions, bad = _questions(files.get("open-questions.md", ""))
    errs += bad
    errs += [f"open-questions.md: {q['id']} blocks {n}, which points nowhere" for q in questions for n in q["blocks"]
             if n not in entries]
    return (errs + _lane_rules(entries, names) + _needs(entries, names) + _task_rules(entries, questions)
            + _evidence(evidence, entries, names))


def factory_changes(before, after):
    """The factory-only fields that differ between two states of the plan."""
    def fields(files):
        out = {}
        for path, text in files.items():
            level, numbers = _level(path)
            if level != "task":
                continue
            try:
                found = front_matter(text)[0]
            except PlanError:
                continue
            out[numbers[-1]] = {k: found[k] for k in FACTORY_FIELDS if k in found}
        return out
    old, new = fields(before), fields(after)
    return [f"task {number}: {key} is written only by the factory" for number in sorted(set(old) | set(new))
            for key in FACTORY_FIELDS if old.get(number, {}).get(key) != new.get(number, {}).get(key)]


# ---------------------------------------------------------------- templates and the field reference
def _scalar(value):
    """A value in front matter, quoted when YAML would read the bare text as something else."""
    if isinstance(value, list):
        return "[" + ", ".join(_scalar(v) for v in value) + "]"
    if not isinstance(value, str):
        return json.dumps(value)
    bare = not re.fullmatch(r"[\d.]+", value) and "\n" not in value
    try:
        bare = bare and yaml.load(f"[{value}]", _Loader) == [value] and yaml.load(f"k: {value}", _Loader) == {"k": value}
    except yaml.YAMLError:
        bare = False
    return value if bare else json.dumps(value, ensure_ascii=False)


def _defaults(name):
    """The required fields, and those that the schema gives a value."""
    shape = schema(name)
    return {key: p["default"] for key, p in shape["properties"].items() if "default" in p}


def _fields(name, values):
    return "".join(f"{key}: {_scalar(values[key])}\n" for key in schema(name)["properties"] if key in values)


def render(level, values):
    """A new file of a level: its fields, its heading and every section."""
    out = f"---\n{_fields(level, values)}---\n\n# {values[level]} {values['title']}\n"
    for s in schema(level)["x-sections"]:
        text = "" if s.get("may_be_empty") else "- [ ] TBD" if s["heading"] == "Done when" else "TBD"
        out += f"\n## {s['heading']}\n" + (f"\n{text}\n" if text else "")
    return out


def _type(shape):
    if "enum" in shape:
        return ", ".join(f"`{v}`" for v in shape["enum"])
    if shape.get("format") == "date":
        return "date"
    if shape.get("type") == "array":
        return f"list of {_type(shape['items'])}"
    kind = shape.get("type", "value")
    text = {"string": "text", "integer": "whole number", "object": "fields"}.get(kind, kind)
    if "maxLength" in shape:
        text += f", up to {shape['maxLength']} characters"
    if "pattern" in shape:
        text += f", `{shape['pattern']}`".replace("|", "\\|")
    return text


def _rows(shape, prefix=""):
    required = shape.get("required", [])
    for key, p in shape.get("properties", {}).items():
        need = "factory" if p.get("x-factory") else "yes" if key in required else "no"
        yield f"| `{prefix}{key}` | {need} | {_type(p)} | {p.get('description', '')} |"
        inner = p.get("items", p)
        if "properties" in inner:
            yield from _rows(inner, f"{prefix}{key}{'[]' if 'items' in p else ''}.")


def _reference():
    out = ["# The fields of the plan", "",
           "Generated from `.factory/schemas/` by `factory plan templates --write`. Do not edit by hand. What each field",
           "is for, with examples: [plan-format.md](../../docs/v3/software-factory/plan-format.md). Unknown fields are",
           "refused."]
    for name in SCHEMAS:
        shape = schema(name)
        out += ["", f"## {shape['title']}", "", shape["description"], "",
                "| Field | Required | Allowed | Meaning |", "| --- | --- | --- | --- |", *_rows(shape)]
        if "x-sections" in shape:
            out += ["", "| Section | Holds |", "| --- | --- |",
                    *(f"| {s['heading']} | {s['holds']} |" for s in shape["x-sections"])]
    return "\n".join(out) + "\n"


def templates():
    """{file name in templates/plan: text}."""
    out = {}
    for level in LEVELS:
        values = _defaults(level)
        optional = [k for k in schema(level)["properties"]
                    if k not in values and not schema(level)["properties"][k].get("x-factory")]
        text = render(level, values)
        note = f"# optional: {', '.join(optional)}\n" if optional else ""
        out[f"{level}.md"] = text.replace("\n---\n", f"\n{note}---\n", 1)
    for name in ("planning", "priorities", "question"):
        out[f"{name}.yaml"] = _fields(name, _defaults(name))
    out["fields.md"] = _reference()
    return out


def stale_templates(top):
    folder = os.path.join(top, TEMPLATES)
    want, have = templates(), read_files(folder)
    return [f"{TEMPLATES}/{n}: not what the schemas generate: factory plan templates --write"
            for n in sorted(set(want) | set(have)) if want.get(n) != have.get(n)]


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def write_templates(top):
    for name, text in templates().items():
        _write(os.path.join(top, TEMPLATES, name), text)


# ---------------------------------------------------------------- new
def slug(text):
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return "-".join(re.findall(r"[a-z0-9]+", plain.lower()))[:40].rstrip("-") or "untitled"


def _next(numbers, parent, first):
    """The number after the highest one under the parent ("" for waves)."""
    head = parent + "." if parent else ""
    mine = [int(n[len(head):]) for n in numbers if n.startswith(head) and n[len(head):].isdigit()]
    return f"{head}{max(mine, default=first - 1) + 1}"


def new(files, names, level, parent, options, used=()):
    """(path inside the plan, text) of a new wave, lane, phase or task with the next free number. It is refused when the
    plan with it has a problem that the plan without it does not have."""
    entries, _ = _load(files)
    numbers = numbers_in(files) | set(used)
    options = {k: v for k, v in options.items() if v not in (None, [])}
    number = options.pop("number", None)
    takes = {k for k, p in schema(level)["properties"].items() if not p.get("x-factory")} - {level}
    surplus = sorted(set(options) - takes) + (["number"] if number is not None and level != "wave" else [])
    if surplus:
        raise PlanError(f"a new {level} takes no " + " and no ".join(f"--{k}" for k in surplus))
    if number is not None and not re.fullmatch(PART, number):
        raise PlanError(f"--number {number} is not a number without a leading zero")
    above = LEVELS[LEVELS.index(level) - 1] if level != "wave" else None
    if above and (parent not in entries or entries[parent]["level"] != above):
        raise PlanError(f"a new {level} needs the number of a {above} that is there" + (f", not {parent}" if parent else ""))
    if level == "wave":
        if parent:
            raise PlanError("a wave has nothing above it: give --number to choose one")
        if number in numbers:
            raise PlanError(f"wave {number} is used already, and a number is never reused")
        number = number or _next(numbers, "", 0)
    else:
        number = _next(numbers, parent, 1)
    values = {**_defaults(level), level: number, **options}
    if "title" not in options:
        raise PlanError(f"a new {level} needs --title")
    name = slug(options["title"])
    if level == "wave":
        missing = [k for k in ("kind", "repo") if k not in options]
        folder = f"w{number}-{options.get('product') or name}"
    elif level == "lane":
        missing = [k for k in ("module", "paths") if k not in options]
        folder = f"{entries[parent]['folder']}/{number}-{options.get('module', name)}"
    elif level == "phase":
        missing = []
        folder = f"{entries[parent]['folder']}/{number}-{name}"
    else:
        missing = [k for k in ("type",) if k not in options]
        lane = entries.get(parent.rsplit(".", 1)[0])
        wave = entries.get(parent.split(".")[0])
        if not lane or not wave:
            raise PlanError(f"the lane or the wave of {parent} is not valid: factory plan check")
        home = lane["fields"].get("repo") or wave["fields"]["repo"]
        values["repo"] = options.get("repo", home)
        if "paths" not in options and values["repo"] == home:
            values["paths"] = lane["fields"]["paths"]
        folder = entries[parent]["folder"]
    if missing:
        raise PlanError(f"a new {level} needs " + " and ".join(f"--{k}" for k in missing))
    path = f"{folder}/{number}-{name}.md" if level == "task" else f"{folder}/README.md"
    if path in files:
        raise PlanError(f"{path} is there already")
    text = render(level, values)
    before = set(check(files, {}, names))
    found = [e for e in check({**files, path: text}, {}, names) if e not in before]
    if found:
        raise PlanError("not made:\n  " + "\n  ".join(found))
    return path, text


# ---------------------------------------------------------------- migrate
def migrate(files, migrations=None, to=VERSION):
    """(the files at schema `to`, the schema they had, `to`)."""
    migrations = MIGRATIONS if migrations is None else migrations
    try:
        was = front_matter(files.get("README.md", ""))[0].get("schema")
    except PlanError:
        was = None
    if not isinstance(was, int) or was > to or any(v not in migrations for v in range(was, to)):
        raise PlanError(f"no way from schema {was} to schema {to}")
    out = dict(files)
    for version in range(was, to):
        out = {p: t if p == "README.md" else migrations[version](p, t) for p, t in out.items()}
    if was != to:
        out["README.md"], count = re.subn(r"^(schema:[ \t]*)\d+", rf"\g<1>{to}", out["README.md"], count=1, flags=re.M)
        if not count:
            raise PlanError("README.md: write the version as a line `schema: <n>`")
    return out, was, to
