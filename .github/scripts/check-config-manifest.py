#!/usr/bin/env python3
"""Check a Container App's settings against the app's settings manifest (D-47).

  check-config-manifest.py <config-manifest.json> <container-app.json> <label>

The manifest is the app's config-manifest.json (tl-framework, Trislab.Framework.Testing);
the Container App is the ARM GET of the app. Every setting is read from the first
container's environment variables, as its `env` (or its key with `:` as `__`). The check
fails when a required setting has no value and no secret, when a secret setting is a plain
value, and when a secretRef names a secret the app doesn't have. A setting for the
`local` environment only is skipped. Values are never printed.

The app workflows embed this file (app-deploy, app-promote, app-release);
test_check_config_manifest.py fails when a copy differs. Exits 1 on a problem."""
import json
import re
import sys


def load_jsonc(text):
    """Parse JSON with comments and trailing commas, as the framework does."""
    out, i, n, in_str = [], 0, len(text), False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
            out.append(c)
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif text.startswith("/*", i):
            i = text.find("*/", i + 2)
            i = n if i < 0 else i + 2
            continue
        else:
            out.append(c)
        i += 1
    return json.loads(re.sub(r',(\s*[\]}])', r'\1', "".join(out)))


def check(manifest, app, label):
    """Return one line per problem of the Container App `app` against `manifest`."""
    settings = manifest.get("settings") if isinstance(manifest, dict) else None
    if not isinstance(settings, list):
        return [f"{label}: the manifest has no settings list"]
    props = app.get("properties", {})
    containers = props.get("template", {}).get("containers") or [{}]
    env = {e["name"]: e for e in containers[0].get("env") or []}
    secrets = {s["name"] for s in props.get("configuration", {}).get("secrets") or []}
    problems = []
    for name, e in sorted(env.items()):
        ref = e.get("secretRef")
        if ref and ref not in secrets:
            problems.append(f"{label}: {name} refers to the secret '{ref}', which the app doesn't have")
    for s in settings:
        key = s.get("key")
        if not key or s.get("environments") == ["local"]:
            continue
        name = s.get("env") or key.replace(":", "__")
        e = env.get(name)
        plain = bool(e and e.get("value"))
        has_secret = bool(e and e.get("secretRef") in secrets)
        if s.get("secret") and plain:
            problems.append(f"{label}: {key}: {name} is a secret but is set as a plain value; give it as a secret of the stamp")
        if s.get("required") and not (plain or has_secret):
            kind = "a secret" if s.get("secret") else "a value"
            problems.append(f"{label}: {key}: required, but {name} has no value or secret; give the stamp {kind} for it")
    return problems


def main(argv):
    if len(argv) != 4:
        print("usage: check-config-manifest.py <config-manifest.json> <container-app.json> <label>", file=sys.stderr)
        return 2
    try:
        with open(argv[1], encoding="utf-8") as f:
            manifest = load_jsonc(f.read())
    except (OSError, ValueError) as ex:
        print(f"::error::{argv[3]}: {argv[1]} can't be read as a manifest: {ex}")
        return 1
    with open(argv[2], encoding="utf-8") as f:
        app = json.load(f)
    problems = check(manifest, app, argv[3])
    for p in problems:
        print(f"::error::{p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
