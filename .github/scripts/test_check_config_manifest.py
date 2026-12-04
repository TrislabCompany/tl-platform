#!/usr/bin/env python3
"""Tests of check-config-manifest.py: the manifest read, the three failures
(missing required setting, secret as a plain value, unknown secretRef), what passes,
and that every app workflow embeds the current script.

Run from the repository root: python3 -m unittest discover -s .github/scripts -p 'test_*.py'"""
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCRIPT = HERE / "check-config-manifest.py"
spec = importlib.util.spec_from_file_location("check_config_manifest", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def app(env=(), secrets=()):
    return {"properties": {
        "configuration": {"secrets": [{"name": s} for s in secrets]},
        "template": {"containers": [{"env": list(env)}]},
    }}


def plain(name, value="x"):
    return {"name": name, "value": value}


def ref(name, secret):
    return {"name": name, "secretRef": secret}


MANIFEST = {"settings": [
    {"key": "DatabaseOptions:ConnectionString", "env": "DATABASE_URL", "required": True, "secret": True, "environments": ["dev"]},
    {"key": "Frontend:Origin", "env": "PLATFORM_PUBLIC_URLS", "required": True, "environments": ["dev"]},
    {"key": "Jwt:Issuer", "required": True, "environments": ["dev"]},
    {"key": "Mail:ApiKey", "secret": True, "environments": ["dev"]},
    {"key": "Seed:DemoPassword", "env": "SEED_DEMO", "required": True, "secret": True, "environments": ["local"]},
    {"key": "Billing:Plan", "default": "free", "environments": ["dev"]},
]}

GOOD = app([ref("DATABASE_URL", "database-url"), plain("PLATFORM_PUBLIC_URLS", "{}"), plain("Jwt__Issuer", "me")], ["database-url"])


class Check(unittest.TestCase):
    def test_complete_app_passes(self):
        self.assertEqual(mod.check(MANIFEST, GOOD, "dev: api"), [])

    def test_missing_required_lists_every_one(self):
        problems = mod.check(MANIFEST, app(), "dev: api")
        self.assertEqual(len(problems), 3)
        self.assertIn("DatabaseOptions:ConnectionString: required, but DATABASE_URL has no value or secret; give the stamp a secret for it", problems[0])
        self.assertTrue(any("Jwt__Issuer" in p for p in problems), "a key with no env is read as Section__Key")

    def test_empty_plain_value_is_missing(self):
        env = [ref("DATABASE_URL", "database-url"), plain("PLATFORM_PUBLIC_URLS", ""), plain("Jwt__Issuer")]
        problems = mod.check(MANIFEST, app(env, ["database-url"]), "dev: api")
        self.assertEqual(len(problems), 1)
        self.assertIn("PLATFORM_PUBLIC_URLS", problems[0])

    def test_secret_as_plain_value_fails_without_printing_it(self):
        env = [plain("DATABASE_URL", "postgres://user:hunter2@host/db"), plain("PLATFORM_PUBLIC_URLS"), plain("Jwt__Issuer")]
        problems = mod.check(MANIFEST, app(env), "dev: api")
        self.assertTrue(any("DATABASE_URL is a secret but is set as a plain value" in p for p in problems))
        self.assertFalse(any("hunter2" in p for p in problems))

    def test_optional_secret_as_plain_value_fails(self):
        env = GOOD["properties"]["template"]["containers"][0]["env"] + [plain("Mail__ApiKey", "k")]
        problems = mod.check(MANIFEST, app(env, ["database-url"]), "dev: api")
        self.assertEqual(len(problems), 1)
        self.assertIn("Mail:ApiKey", problems[0])

    def test_secret_ref_to_an_unknown_secret_fails(self):
        env = [ref("DATABASE_URL", "database-url"), plain("PLATFORM_PUBLIC_URLS"), plain("Jwt__Issuer")]
        problems = mod.check(MANIFEST, app(env, []), "dev: api")
        self.assertTrue(any("refers to the secret 'database-url', which the app doesn't have" in p for p in problems))
        self.assertTrue(any("DatabaseOptions:ConnectionString: required" in p for p in problems))

    def test_local_only_setting_is_skipped(self):
        problems = mod.check(MANIFEST, app(), "dev: api")
        self.assertFalse(any("SEED_DEMO" in p or "Seed:" in p for p in problems))

    def test_manifest_without_settings_fails(self):
        self.assertEqual(len(mod.check({}, GOOD, "dev: api")), 1)


class Parse(unittest.TestCase):
    def test_comments_and_trailing_commas(self):
        text = '{\n // a comment\n "settings": [ {"key": "A//B", /* x */ "required": true,}, ],\n}'
        self.assertEqual(mod.load_jsonc(text), {"settings": [{"key": "A//B", "required": True}]})

    def test_escaped_quote_in_string(self):
        self.assertEqual(mod.load_jsonc(r'{"a": "q\"//z",}'), {"a": 'q"//z'})


class Cli(unittest.TestCase):
    def run_cli(self, manifest_text, container):
        with tempfile.TemporaryDirectory() as d:
            m, c = pathlib.Path(d, "m.json"), pathlib.Path(d, "c.json")
            m.write_text(manifest_text, encoding="utf-8")
            c.write_text(json.dumps(container), encoding="utf-8")
            return subprocess.run([sys.executable, str(SCRIPT), str(m), str(c), "dev: api"], capture_output=True, text=True)

    def test_exit_codes_and_annotations(self):
        ok = self.run_cli(json.dumps(MANIFEST), GOOD)
        self.assertEqual((ok.returncode, ok.stdout), (0, ""))
        bad = self.run_cli(json.dumps(MANIFEST), app())
        self.assertEqual(bad.returncode, 1)
        self.assertEqual(len(bad.stdout.splitlines()), 3)
        self.assertTrue(all(l.startswith("::error::dev: api: ") for l in bad.stdout.splitlines()))

    def test_unreadable_manifest_fails(self):
        r = self.run_cli("{not json", GOOD)
        self.assertEqual(r.returncode, 1)
        self.assertTrue(r.stdout.startswith("::error::dev: api: "))


class Embedded(unittest.TestCase):
    def test_every_app_workflow_embeds_the_current_script(self):
        script = SCRIPT.read_text(encoding="utf-8").replace("\r\n", "\n").rstrip("\n")
        embedded = "\n".join((" " * 10 + l) if l.strip() else "" for l in script.split("\n"))
        for name in ("deploy", "promote", "release"):
            text = (ROOT / ".github/workflows" / f"app-{name}.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
            self.assertIn(embedded, text, f"app-{name}.yml embeds an out-of-date check-config-manifest.py")


if __name__ == "__main__":
    unittest.main()
