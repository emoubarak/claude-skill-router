"""The routing rules, the classifiers' safeguards, the model-id checks, the migration and the command."""
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from prompt_router.models import classify, core, migrate, models  # noqa: E402

CFG = {"levels": [{"name": "light", "model": "acme-small-5-5", "effort": "low", "min_confidence": 0.85},
                  {"name": "standard", "model": "acme-mid-5-5", "effort": "medium"},
                  {"name": "deep", "model": "acme-big-5-5", "effort": "medium"},
                  {"name": "max", "model": "acme-big-5-5", "effort": "xhigh", "explicit_only": True}]}
# Assembled at run time so that secret scanners do not flag the sources.
FAKE_KEY = "-".join(["sk", "proj", "AbCdEf0123456789xyzXYZ"])
FAKE_GIT = "_".join(["ghp", "0123456789abcdefABCDEF"])
FAKE_JWT = ".".join(["eyJhbGciOiJIUzI1", "eyJzdWIiOiIxMjM0", "SflKxwRJSMeKKF2QT4fw"])


class Decide(unittest.TestCase):
    def test_inside_a_conversation_the_model_never_moves_down_the_effort_can(self):
        for raw, expected in (("standard", "deep"), ("deep", "deep")):
            self.assertEqual(core.decide(CFG, raw, 1, "max"), expected)
        self.assertEqual(core.decide(CFG, "light", 0.95, "deep"), "deep")
        self.assertEqual(core.decide(CFG, "standard", 1, "deep"), "deep")

    def test_it_moves_up_when_needed_and_a_new_conversation_chooses_freely(self):
        self.assertEqual(core.decide(CFG, "deep", 1, "standard"), "deep")
        self.assertEqual(core.decide(CFG, "max", 1, "deep"), "max")
        self.assertEqual(core.decide(CFG, "light", 0.95), "light")

    def test_an_unsure_verdict_moves_up_one_level_never_to_an_explicit_only_one(self):
        self.assertEqual(core.decide(CFG, "standard", 0.4), "deep")
        self.assertEqual(core.decide(CFG, "light", 0.7), "standard")
        self.assertEqual(core.decide(CFG, "max", 0.3), "deep")
        self.assertEqual(core.decide(CFG, "deep", 0.3), "deep")

    def test_an_invented_level_changes_nothing(self):
        self.assertEqual(core.decide(CFG, "constructor", 1, "standard"), "standard")
        self.assertIsNone(classify.parse_reply(CFG, "maybe something else"))
        self.assertEqual(classify.parse_reply(CFG, "Deep 0.4"), ("deep", 0.4))


class Floor(unittest.TestCase):
    def apply(self, level, model, effort="medium", **kw):
        out = core.apply(CFG, level, model, effort, **kw)
        return out["model"], out["effort"]

    def test_only_a_strictly_higher_model_replaces_the_picked_one(self):
        self.assertEqual(self.apply("light", "acme-big-5-5", "high"), ("acme-big-5-5", "high"))
        self.assertEqual(self.apply("deep", "acme-small-5-5"), ("acme-big-5-5", "medium"))

    def test_a_newer_version_than_configured_is_kept(self):
        self.assertEqual(self.apply("standard", "acme-mid-5-6[1m]"), ("acme-mid-5-6[1m]", "medium"))
        self.assertEqual(self.apply("light", "acme-mid-6"), ("acme-mid-6", "medium"))

    def test_an_unplaced_model_is_never_replaced(self):
        out = core.apply(CFG, "deep", "acme-story-9", "low")
        self.assertEqual((out["model"], out["effort"]), ("acme-story-9", "low"))
        self.assertIn("not placed", out["warnings"][0])

    def test_effort_floor_can_be_turned_off(self):
        cfg = {**CFG, "safety": {"keep_effort": False}}
        self.assertEqual(core.apply(cfg, "light", "acme-big-5-5", "high")["effort"], "low")

    def test_a_level_asked_by_name_is_the_users_own_pick(self):
        self.assertEqual(self.apply("light", "acme-big-5-5", "high", forced=True), ("acme-small-5-5", "low"))


class DecisionModel(unittest.TestCase):
    CFG = {**CFG, "rules": [{"level": "light", "pattern": "^rename"}], "default_level": "standard",
           "classifier": {"type": "model", "provider": "custom", "base_url": "http://x/v1", "model": "judge"}}

    def test_a_rule_settles_without_any_call(self):
        with mock.patch.object(classify.engine, "ask", side_effect=AssertionError("sent")):
            out = classify.classify(self.CFG, "rename foo")
        self.assertEqual((out["level"], out["source"]), ("light", "rules"))

    def test_what_no_rule_settles_goes_to_the_model_not_to_the_default(self):
        with mock.patch.object(classify.engine, "ask", return_value="deep 0.9") as ask:
            out = classify.classify(self.CFG, "why does it deadlock?")
        self.assertEqual((out["level"], out["source"]), ("deep", "model"))
        self.assertEqual(ask.call_args.args[0]["base_url"], "http://x/v1")

    def test_jev_is_the_provider_when_none_is_named(self):
        cfg = {**CFG, "classifier": {"type": "model"}}
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(classify.classify(cfg, "hello")["note"], "TYPESAFE_API_KEY is not set")
        name, settings = classify.chosen_model(cfg["classifier"])
        self.assertEqual((name, settings["model"]), ("jev", "jev-latest"))

    def test_a_command_gets_the_classifier_model(self):
        cfg = {**CFG, "classifier": {"type": "model", "provider": "command", "model": "judge",
                                     "command": ["agent", "-m", "{model}"]}}
        with mock.patch.object(classify.engine, "ask", return_value="deep") as ask:
            classify.classify(cfg, "hello")
        self.assertEqual(ask.call_args.args[0]["command"], ["agent", "-m", "judge"])

    def test_an_unreachable_service_is_said_and_changes_nothing(self):
        cfg = {**CFG, "classifier": {"type": "systemone", "url": "http://127.0.0.1:1/x", "model": "m"}}
        out = classify.classify(cfg, "hello", current="deep")
        self.assertEqual(out["level"], "deep")
        self.assertIn("classifier failed", out["note"])


class Safeguards(unittest.TestCase):
    def test_secrets_are_masked(self):
        text = classify.redact(f"{FAKE_KEY} {FAKE_GIT} {FAKE_JWT}")
        for leaked in ("sk-proj", "ghp_", "eyJhbGci"):
            self.assertNotIn(leaked, text)
        self.assertEqual(classify.redact("/srv/projects/website/demo"), "/srv/projects/website/demo")

    def test_a_sensitive_prompt_is_never_sent(self):
        cfg = {**CFG, "classifier": {"type": "engine", "engine": {"type": "command", "command": ["false"]}}}
        with mock.patch.object(classify.engine, "ask", side_effect=AssertionError("sent")):
            out = classify.classify(cfg, "fix apache, sudo password: hunter2")
            self.assertEqual((out["level"], out["sensitive"]), ("deep", True))
            self.assertEqual(classify.classify(cfg, "sudo ls", current="max")["level"], "max")

    def test_a_failing_classifier_keeps_the_level_and_says_why(self):
        cfg = {**CFG, "classifier": {"type": "systemone", "key_env": "NOT_SET_HERE"}}
        out = classify.classify(cfg, "rename it", current="standard")
        self.assertEqual((out["level"], out["note"]), ("standard", "NOT_SET_HERE is not set"))

    def test_rules_and_engine_classifiers(self):
        cfg = {**CFG, "rules": [{"level": "light", "pattern": "rename"}], "default_level": "standard"}
        self.assertEqual(classify.classify(cfg, "rename it")["level"], "light")
        self.assertEqual(classify.classify(cfg, "write it")["level"], "standard")
        cfg = {**CFG, "classifier": {"type": "engine", "engine": {"type": "command", "command": ["echo", "deep", "1"]}}}
        self.assertEqual(classify.classify(cfg, "anything")["level"], "deep")


class ModelIds(unittest.TestCase):
    def test_versions_sizes_and_dates(self):
        self.assertEqual(models.parse("acme-big-5-2-20261001"), ("acme-big-*", (5, 2)))
        self.assertEqual(models.parse("qwen3.5-9b"), ("qwen*-9b", (3, 5)))

    def test_unknown_and_superseded(self):
        found = models.check(["acme-mid-5-5", "ghost-1", "large"], ["acme-mid-5-5", "acme-large-2"], ["acme-mid-5-6"])
        self.assertEqual(found, ["acme-mid-5-5 is superseded by acme-mid-5-6",
                                 "ghost-1 is unknown: it is not in the model catalog"])
        self.assertEqual(models.check(["old"], [], superseded={"old": "new"}), ["old is superseded by new"])
        self.assertEqual(models.check(["ghost-1"], []), [])


class Migration(unittest.TestCase):
    def test_a_0_1_config_becomes_config_toml(self):
        old = {"routes": {"haiku": {"model": "acme-small-1"}}, "sensitivePattern": r"\b(mdp|password)\b",
               "request": {"level": {"key": "niveau", "criteria": {"haiku": "Travail \"simple\"."}}}, "text": {}}
        cfg = tomllib.loads(migrate.toml(old))
        self.assertEqual([lv["name"] for lv in cfg["levels"]], ["haiku", "sonnet", "opus", "max"])
        self.assertEqual(cfg["levels"][0], {"name": "haiku", "model": "acme-small-1", "effort": "low",
                                            "criteria": 'Travail "simple".', "min_confidence": 0.85})
        self.assertEqual(cfg["classifier"]["level_key"], "niveau")
        self.assertEqual(cfg["safety"]["sensitive_pattern"], r"\b(mdp|password)\b")
        self.assertEqual(classify.systemone_body(cfg, "x", "")["questions"]["niveau"]["criteria"]["haiku"],
                         'Travail "simple".')


class Command(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        home = Path(self.tmp.name)
        text = "default_level = 'standard'\n" + "".join(
            f"[[levels]]\nname = '{lv['name']}'\nmodel = '{lv['model']}'\n" for lv in CFG["levels"])
        text += "[engine]\ntype = 'command'\ncommand = ['echo', 'ran {model}']\n"
        (home / "config.toml").write_text(text)
        self.env = {**os.environ, "PROMPT_ROUTER_HOME": str(home)}
        self.env.pop("PROMPT_ROUTER_CONFIG", None)

    def router(self, *args, stdin=""):
        return subprocess.run([str(ROOT / "prompt-router"), *args], input=stdin, capture_output=True, text=True,
                              env=self.env, timeout=30)

    def test_route_and_run(self):
        out = json.loads(self.router("route", stdin="do it").stdout)
        self.assertEqual((out["level"], out["model"]), ("standard", "acme-mid-5-5"))
        out = json.loads(self.router("route", "--floor", "acme-big-5-5", stdin="do it").stdout)
        self.assertEqual(out["model"], "acme-big-5-5")
        done = self.router("run", stdin="do it")
        self.assertEqual(done.stdout.strip(), "ran acme-mid-5-5", done.stderr)

    def test_no_config_is_refused_not_guessed(self):
        os.unlink(Path(self.tmp.name) / "config.toml")
        done = self.router("route", "x")
        self.assertEqual(done.returncode, 2)
        self.assertIn("no [[levels]]", done.stderr)

    def test_the_catalog_is_checked_while_routing(self):
        home = Path(self.tmp.name)
        (home / "ids.txt").write_text("acme-mid-5-5\n")
        config = home / "config.toml"
        config.write_text(f"{config.read_text()}[catalog]\nfile = '{home / 'ids.txt'}'\n")
        out = json.loads(self.router("apply", "--level", "deep", "--model", "acme-mid-5-5").stdout)
        self.assertIn("acme-big-5-5 is unknown: it is not in the model catalog", out["warnings"])

    def test_a_slow_catalog_is_read_from_the_last_reading(self):
        config = Path(self.tmp.name) / "config.toml"
        config.write_text(config.read_text() + "[catalog]\ncommand = ['echo', 'acme-mid-5-9']\n")
        self.router("models")
        out = json.loads(self.router("route", stdin="do it").stdout)
        self.assertIn("acme-mid-5-5 is superseded by acme-mid-5-9", out["warnings"])

    def test_run_uses_the_engine_of_the_model_it_keeps(self):
        config = Path(self.tmp.name) / "config.toml"
        text = config.read_text()
        for name in ("standard", "deep"):
            text = text.replace(f"name = '{name}'\n", f"name = '{name}'\nengine = {{type = 'command', "
                                f"command = ['echo', '{name} {{model}}']}}\n")
        config.write_text(text)
        done = self.router("run", "--floor", "acme-big-5-5", stdin="do it")
        self.assertEqual(done.stdout.strip(), "deep acme-big-5-5", done.stderr)
        done = self.router("run", "--floor", "somebody-else-1", stdin="do it")
        self.assertEqual(done.stdout.strip(), "ran somebody-else-1", done.stderr)

    def test_an_explicit_config_file_shares_the_state_of_the_plain_command(self):
        home = Path(self.tmp.name)
        env = {k: v for k, v in self.env.items() if not k.startswith("PROMPT_ROUTER_")}
        env.update(XDG_CONFIG_HOME=str(home / "xdg"), XDG_STATE_HOME=str(home / "state"))
        for args in (["--config", str(home / "config.toml"), "apply", "--level", "standard", "--model", "acme-mid-6"],):
            done = subprocess.run([str(ROOT / "prompt-router"), *args], capture_output=True, text=True, env=env)
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads((home / "state/prompt-router/seen.json").read_text()), ["acme-mid-6"])

    def test_a_newer_session_model_marks_the_configured_one_superseded(self):
        out = json.loads(self.router("apply", "--level", "standard", "--model", "acme-mid-5-6").stdout)
        self.assertEqual(out["model"], "acme-mid-5-6")
        self.assertIn("acme-mid-5-5 is superseded by acme-mid-5-6", out["warnings"])
        self.assertIn("superseded", self.router("models").stdout)


if __name__ == "__main__":
    unittest.main()
