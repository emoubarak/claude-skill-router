"""The command and the other harness adapters: their own skill folders and wording."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Adapters(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = self.tmp.name
        os.makedirs(os.path.join(self.home, ".agents", "skills", "seo"))
        os.makedirs(os.path.join(self.home, ".config", "prompt-router"))
        with open(os.path.join(self.home, ".config", "prompt-router", "rules.json"), "w") as f:
            json.dump({"rules": [{"skill": "seo", "pattern": "\\bseo\\b"}]}, f)
        self.env = {"PATH": os.environ["PATH"], "HOME": self.home}

    def router(self, *args, stdin="", **env):
        done = subprocess.run([sys.executable, os.path.join(ROOT, "prompt-router"), *args], input=stdin,
                              capture_output=True, text=True, env={**self.env, **env}, cwd=self.home, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_each_harness_looks_in_its_own_skill_folders(self):
        for harness, expected in (("codex", "seo"), ("pi", "seo"), ("opencode", "seo"), ("claude-code", "")):
            self.assertEqual(self.router("suggest", "--harness", harness, stdin="audit the seo").strip(), expected)

    def test_codex_hook_wording(self):
        out = self.router("hook", "--harness", "codex", stdin=json.dumps({"prompt": "audit the seo of the site"}))
        text = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("SKILL.md", text)
        self.assertNotIn("Skill tool", text)

    def test_hook_fails_open(self):
        self.assertEqual(self.router("hook", "--harness", "pi", stdin="not json"), "")

    @unittest.skipIf(sys.version_info < (3, 11), "config.toml needs tomllib")
    def test_config_toml_and_variables(self):
        folder = os.path.join(self.home, "instance")
        os.makedirs(folder)
        with open(os.path.join(folder, "config.toml"), "w") as f:
            f.write('[skills]\nmode = "off"\n')
        event = json.dumps({"prompt": "audit the seo of the site"})
        self.assertEqual(self.router("hook", stdin=event, PROMPT_ROUTER_HOME=folder), "")
        self.assertNotEqual(self.router("hook", stdin=event, PROMPT_ROUTER_HOME=folder, PROMPT_ROUTER_SKILLS_MODE="both"), "")


if __name__ == "__main__":
    unittest.main()
