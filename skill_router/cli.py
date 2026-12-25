"""skill-router: which of your skills fit a prompt, by rules in your own words.

Config: ~/.config/skill-router/ (rules.json, config.toml), SKILL_ROUTER_HOME moves the folder.
"""
import argparse
import json
import os
import sys

from . import core, hook
from . import filter as decision
from .adapters import ADAPTERS

NAME = "skill-router"
TEMPLATE = """# skill-router configuration. Every key is optional; a SKILL_ROUTER_* variable wins over it.
# mode = "both"          # both, rules, reminder or off
# rules = "~/.config/skill-router/rules.json"
# log = "~/.local/share/skill-router/log.jsonl"    # "" turns the log off
# skill_dirs = []        # more folders of skills
# [filter]               # a decision model drops the suggestions that do not fit
# provider = "jev"       # or openrouter, openai, ollama, custom, command
# threshold = 0.10
"""


def install(enable):
    path = core.config_path()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    try:
        with open(path, "x", encoding="utf-8") as f:
            f.write(TEMPLATE)
        print(f"config written: {path}")
    except FileExistsError:
        print(f"config kept: {path}")
    print("Nothing to schedule. Connect a harness hook: see README.")
    return 0


def uninstall(purge):
    if purge and os.path.exists(core.config_path()):
        os.unlink(core.config_path())
        print(f"config removed: {core.config_path()}")
    else:
        print(f"config kept: {core.config_path()} (--purge removes it)")
    print("Your rules.json is never removed.")
    return 0


def checks():
    version = sys.version_info
    out = [("ok" if version >= (3, 9) else "failure", "python", f"{version.major}.{version.minor}")]
    try:
        core.read_settings()
        out.append(("ok", "config", core.config_path() if os.path.exists(core.config_path()) else "defaults"))
    except ValueError as error:
        return [*out, ("failure", "config", str(error))]
    s = core.settings()
    if s["mode"] not in ("both", "rules", "reminder", "off"):
        out.append(("failure", "mode", f"unknown mode '{s['mode']}'"))
    if not os.path.exists(s["rules"]):
        out.append(("warning", "rules", f"{s['rules']} does not exist: only the reminder and repo rules apply"))
    else:
        try:
            with open(s["rules"]) as f:
                out.append(("ok", "rules", f"{len(json.load(f).get('rules', []))} rules"))
        except (OSError, ValueError, AttributeError) as error:
            out.append(("failure", "rules", f"{s['rules']}: {error}"))
    if s["filter"]:
        why = decision.problem(s["filter"])
        out.append(("warning", "filter", why) if why else ("ok", "filter", s["filter"].get("provider", "jev")))
    return out


def doctor(as_json):
    try:
        results = checks()
    except Exception as error:  # a crashing check is a failure, never a traceback
        results = [("failure", "checks", f"{type(error).__name__}: {error}")]
    if as_json:
        print(json.dumps([{"status": s, "name": n, "detail": d} for s, n, d in results]))
    else:
        for status, name, detail in results:
            print(f"[{status}] {name}: {detail}")
    return 1 if any(s == "failure" for s, _, _ in results) else 0


def parser():
    ap = argparse.ArgumentParser(prog=NAME, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("suggest", help="skills that fit a prompt read from stdin (nothing is logged)")
    p.add_argument("--harness", choices=ADAPTERS, default="claude-code")
    p.add_argument("--cwd", default=None)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("hook", help="the hook protocol: JSON on stdin, added context on stdout")
    p.add_argument("--harness", choices=ADAPTERS, default="claude-code")
    p = sub.add_parser("install", help="write the config, never over yours")
    p.add_argument("--enable", action="store_true", help="accepted; there is nothing to schedule")
    p = sub.add_parser("uninstall", help="nothing to disable; --purge deletes config.toml")
    p.add_argument("--purge", action="store_true")
    p = sub.add_parser("doctor", help="check the installation; exit 1 only on a failure")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("config", help="show the effective settings")
    p.add_argument("--path", action="store_true")
    p = sub.add_parser("status", help="config file and units")
    p.add_argument("--json", action="store_true")
    return ap


def main(argv=None):
    a = parser().parse_args(argv)
    if a.command == "hook":
        hook.run(ADAPTERS[a.harness])
        return 0
    if a.command == "suggest":
        cwd = a.cwd or os.getcwd()
        found = core.candidates(sys.stdin.read(), cwd, ADAPTERS[a.harness])
        if a.json:
            print(json.dumps([{"skill": s, "why": w} for s, w in found]))
        else:
            print("\n".join(f"{s}\t{w}" for s, w in found))
        return 0
    if a.command == "install":
        return install(a.enable)
    if a.command == "uninstall":
        return uninstall(a.purge)
    if a.command == "doctor":
        return doctor(a.json)
    if a.command == "config":
        print(core.config_path() if a.path else json.dumps(core.settings(), indent=2))
        return 0
    data = {"tool": NAME, "config": core.config_path(), "units": []}
    print(json.dumps(data) if a.json else f"config: {core.config_path()}\nno units")
    return 0
