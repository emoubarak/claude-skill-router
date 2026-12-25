"""The optional decision model over the rule suggestions, and the two halves living in one command."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from prompt_router.skills import filter as decision  # noqa: E402

FOUND = [("seo", "SEO"), ("video", "clips")]
TABLE = {"provider": "custom", "base_url": "http://x/v1", "model": "judge"}


def describe(name):
    return f"about {name}"


class Filter(unittest.TestCase):
    def test_the_model_drops_what_it_does_not_name(self):
        with mock.patch.object(decision.engine, "ask", return_value="seo"):
            kept, scores = decision.apply("audit", "/w", FOUND, TABLE, describe)
        self.assertEqual((kept, scores), ([("seo", "SEO")], {"seo": 1.0, "video": 0.0}))

    def test_a_failure_or_an_unreadable_reply_keeps_everything(self):
        for side in ({"side_effect": decision.engine.EngineError("down")}, {"return_value": "maybe?"}):
            with mock.patch.object(decision.engine, "ask", **side):
                self.assertEqual(decision.apply("audit", "/w", FOUND, TABLE, describe)[0], FOUND)

    def test_a_sensitive_prompt_is_never_sent(self):
        with mock.patch.object(decision.engine, "ask", side_effect=AssertionError("sent")):
            self.assertEqual(decision.apply("sudo password: x", "/w", FOUND, TABLE, describe)[0], FOUND)

    def test_without_a_key_nothing_is_sent(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(decision.apply("audit", "/w", FOUND, {}, describe), (FOUND, {}))
            self.assertIn("TYPESAFE_API_KEY", decision.problem({}))


class OneCommand(unittest.TestCase):
    def test_skills_alone_is_a_healthy_install(self):
        with tempfile.TemporaryDirectory() as home:
            env = {"PATH": os.environ["PATH"], "HOME": home}
            out = subprocess.run([sys.executable, str(ROOT / "prompt-router"), "doctor", "--json"],
                                 capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertIn({"status": "ok", "name": "models", "detail": "off: no [[levels]]"}, json.loads(out.stdout))


if __name__ == "__main__":
    unittest.main()
