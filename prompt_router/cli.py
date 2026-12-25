"""prompt-router: which skills and which model a prompt needs, by rules in your own words or a decision model.

Config: ~/.config/prompt-router/ (config.toml, rules.json), PROMPT_ROUTER_HOME moves the folder.
"""
import argparse
import json
import os
import sys

from . import engine
from .config import ConfigError, config_path, levels, load, load_secrets
from .models import catalog, core, migrate
from .models.classify import Inactive, chosen_model, classify
from .skills import core as skills
from .skills import filter as decision
from .skills import hook
from .skills.adapters import ADAPTERS

NAME = "prompt-router"
TEMPLATE = """# prompt-router configuration. Both halves are optional; full examples in the repository's examples/.
#
# [skills]                     # which skills a prompt needs, by the rules of rules.json
# mode = "both"                # both, rules, reminder or off
# [skills.filter]              # optional: a decision model drops the suggestions that do not fit
# provider = "jev"             # or openrouter, openai, ollama, custom, command
#
# Model routing is on once you name levels, weakest first:
# [[levels]]
# name = "light"
# model = "your-small-model"
# criteria = "Simple mechanical work."
#
# [[rules]]
# level = "light"
# pattern = "rename|typo|git status"
#
# [classifier]                 # optional: a decision model for what no rule settles
# type = "model"
# provider = "jev"
#
# [engine]                     # what `prompt-router run` calls
# type = "command"
# command = ["your-agent", "--model", "{model}"]
"""


def install(enable):
    path = config_path()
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
    if purge and os.path.exists(config_path()):
        os.unlink(config_path())
        print(f"config removed: {config_path()}")
    else:
        print(f"config kept: {config_path()} (--purge removes it)")
    return 0


def skill_checks():
    try:
        skills.read_settings()
    except ValueError as error:
        return [("failure", "skills", str(error))]
    s = skills.settings()
    if s["mode"] not in ("both", "rules", "reminder", "off"):
        return [("failure", "skills", f"unknown mode '{s['mode']}'")]
    if not os.path.exists(s["rules"]):
        out = [("warning", "skills", f"{s['rules']} does not exist: only the reminder and repo rules apply")]
    else:
        try:
            with open(s["rules"]) as f:
                out = [("ok", "skills", f"{len(json.load(f).get('rules', []))} rules")]
        except (OSError, ValueError, AttributeError) as error:
            return [("failure", "skills", f"{s['rules']}: {error}")]
    if s["filter"]:
        problem = decision.problem(s["filter"])
        out.append(("warning", "filter", problem) if problem else ("ok", "filter", s["filter"].get("provider", "jev")))
    return out


def checks():
    major, minor = sys.version_info[:2]
    out = [("ok" if (major, minor) >= (3, 11) else "failure", "python", f"{major}.{minor}")]
    try:
        cfg = load()
        if not cfg.get("levels"):
            return [*out, *skill_checks(), ("ok", "models", "off: no [[levels]]")]
        ladder = levels(cfg)
    except ConfigError as error:
        return [*out, ("failure", "config", str(error))]
    out += skill_checks()
    out.append(("ok", "config", f"{config_path()}: {', '.join(lv['name'] for lv in ladder)}"))
    kind = cfg.get("classifier", {}).get("type", "rules")
    if kind == "rules":
        ready = bool(cfg.get("rules") or cfg.get("default_level"))
        out.append(("ok" if ready else "failure", "classifier", "rules" if ready else "no [[rules]] nor default_level"))
    elif kind == "model":
        try:
            name, settings = chosen_model(cfg["classifier"])
        except Inactive as error:
            out.append(("failure", "classifier", str(error)))
        else:
            missing = settings["key_env"] and not os.environ.get(settings["key_env"])
            out.append(("warning", "classifier", f"{settings['key_env']} is not set") if missing else
                       ("ok", "classifier", f"model, {name} {settings.get('model', '')}".rstrip()))
    elif kind == "systemone":
        variable = cfg["classifier"].get("key_env")
        missing = variable and not os.environ.get(variable)
        out.append(("warning" if missing else "ok", "classifier", f"{variable} is not set" if missing else kind))
    elif kind == "engine":
        set_up = cfg["classifier"].get("engine") or cfg.get("engine")
        out.append(("ok" if set_up else "failure", "classifier", kind if set_up else "no engine configured"))
    else:
        out.append(("failure", "classifier", f"unknown type '{kind}'"))
    ids, problems = catalog.refresh(cfg)
    out += [("warning", "catalog", p) for p in problems]
    if not ids:
        out.append(("warning", "catalog", "no [catalog] source: unknown ids cannot be detected"))
    found = catalog.warnings(cfg, ids)
    out += [("warning", "models", w) for w in found]
    if ids and not found:
        out.append(("ok", "models", f"all known among {len(ids)} ids"))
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


def status(as_json):
    data = {"tool": NAME, "config": config_path(), "units": []}
    print(json.dumps(data) if as_json else f"config: {config_path()}\nno units")
    return 0


def emit(data):
    print(json.dumps(data, ensure_ascii=False))
    return 0


def route(cfg, task, a):
    verdict = {"level": None, "confidence": None, "source": None, "sensitive": False, "note": None}
    if not a.level:     # a level asked by name needs no classifier, and sends nothing
        verdict = classify(cfg, task, a.previous, a.current)
    name = a.level or verdict["level"] or cfg.get("default_level")
    if not name:
        raise ConfigError(verdict["note"] or "no rule matched and no default_level is set")
    if core.index(cfg, name) is None:
        raise ConfigError(f"no level is named '{name}'")
    chosen = core.apply(cfg, name, a.floor, a.effort, forced=bool(a.level))
    chosen["warnings"] += catalog.warnings(cfg, catalog.known(cfg))
    return {**chosen, "confidence": verdict["confidence"], "source": verdict["source"],
            "sensitive": verdict["sensitive"], "note": verdict["note"]}


def run(cfg, task, a):
    chosen = route(cfg, task, a)
    level = levels(cfg)[core.index(cfg, chosen["level"])]
    if chosen["model"] != level["model"]:       # the floor kept your model: use the engine of its own level
        held = core.model_rank(cfg, chosen["model"])
        level = levels(cfg)[held] if held is not None else {}
    target = dict(level.get("engine") or cfg.get("engine") or {})
    fill = {"{model}": chosen["model"], "{effort}": chosen["effort"] or ""}
    if target.get("command"):
        argv = []
        for part in target["command"]:
            for key, text in fill.items():
                part = part.replace(key, text) if part != "{prompt}" else part
            argv.append(part)
        target["command"] = argv
    else:
        target["model"] = chosen["model"]
    for warning in chosen["warnings"]:
        print(f"{NAME}: warning: {warning}", file=sys.stderr)
    print(f"{NAME}: {chosen['level']} -> {chosen['model']}", file=sys.stderr)
    print(engine.ask(target, task, a.timeout))
    return 0


def parser():
    ap = argparse.ArgumentParser(prog=NAME, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="config file to use")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("suggest", help="skills that fit a prompt read from stdin (nothing is logged)")
    p.add_argument("--harness", choices=ADAPTERS, default="claude-code")
    p.add_argument("--cwd", default=None)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("hook", help="skills, as a harness hook: JSON on stdin, added context on stdout")
    p.add_argument("--harness", choices=ADAPTERS, default="claude-code")
    for verb, text in (("route", "say which level, model and effort a task gets (JSON)"),
                       ("run", "send the task to that model and print its answer")):
        p = sub.add_parser(verb, help=text)
        p.add_argument("task", nargs="?", help="the task; read from stdin when absent or '-' (keeps it off `ps`)")
        p.add_argument("--level", help="force a level by name")
        p.add_argument("--floor", help="the model you picked: never go below it")
        p.add_argument("--effort", help="the effort you picked: never go below it")
        p.add_argument("--current", help="level already reached in this conversation")
        p.add_argument("--previous", default="", help="end of the previous reply, for follow-ups")
        p.add_argument("--timeout", type=float, default=600)
    sub.add_parser("classify", help="adapter contract: {prompt, previous, current} on stdin, verdict as JSON")
    p = sub.add_parser("apply", help="adapter contract: what a level means for a running session (JSON)")
    p.add_argument("--level", required=True)
    p.add_argument("--model")
    p.add_argument("--effort")
    p.add_argument("--forced", action="store_true", help="the user asked for this level by name")
    sub.add_parser("levels", help="the configured levels (JSON)")
    sub.add_parser("models", help="warn about unknown or superseded model ids")
    p = sub.add_parser("migrate", help="print config.toml for a 0.1 config.json")
    p.add_argument("old")
    p = sub.add_parser("install", help="write the config, never over yours")
    p.add_argument("--enable", action="store_true", help="accepted; there is nothing to schedule")
    p = sub.add_parser("uninstall", help="nothing to disable; --purge deletes the config")
    p.add_argument("--purge", action="store_true")
    p = sub.add_parser("doctor", help="check the installation; exit 1 only on a failure")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("config", help="show the effective configuration (no secret values)")
    p.add_argument("--path", action="store_true")
    p = sub.add_parser("status", help="config file and units")
    p.add_argument("--json", action="store_true")
    return ap


def main(argv=None):
    a = parser().parse_args(argv)
    if a.config:
        os.environ["PROMPT_ROUTER_CONFIG"] = os.path.abspath(a.config)
    try:
        load_secrets()
        if a.command == "hook":
            hook.run(ADAPTERS[a.harness])
            return 0
        if a.command == "suggest":
            cwd = a.cwd or os.getcwd()
            found = skills.candidates(sys.stdin.read(), cwd, ADAPTERS[a.harness])
            if a.json:
                return emit([{"skill": name, "why": why} for name, why in found])
            print("\n".join(f"{name}\t{why}" for name, why in found))
            return 0
        if a.command == "install":
            return install(a.enable)
        if a.command == "uninstall":
            return uninstall(a.purge)
        if a.command == "doctor":
            return doctor(a.json)
        if a.command == "status":
            return status(a.json)
        if a.command == "config":
            print(config_path() if a.path else json.dumps(load(), indent=2))
            return 0
        if a.command == "migrate":
            with open(a.old, encoding="utf-8") as f:
                print(migrate.toml(json.load(f)))
            return 0
        cfg = load()
        if a.command in ("route", "run"):
            task = sys.stdin.read() if a.task in (None, "-") else a.task
            return emit(route(cfg, task, a)) if a.command == "route" else run(cfg, task, a)
        if a.command == "classify":
            asked = json.load(sys.stdin)
            return emit(classify(cfg, asked.get("prompt", ""), asked.get("previous") or "", asked.get("current")))
        if a.command == "apply":
            if core.index(cfg, a.level) is None:
                raise ConfigError(f"no level is named '{a.level}'")
            catalog.remember(a.model)
            out = core.apply(cfg, a.level, a.model, a.effort, a.forced)
            out["warnings"] += catalog.warnings(cfg, catalog.known(cfg))
            return emit(out)
        if a.command == "levels":
            return emit(levels(cfg))
        ids, problems = catalog.refresh(cfg)
        found = problems + catalog.warnings(cfg, ids)
        print("\n".join(found) if found else "nothing to report" if ids else "nothing to report (no [catalog] source)")
        return 0
    except ConfigError as error:
        print(f"{NAME}: {error}", file=sys.stderr)
        return 2
    except (engine.EngineError, OSError, ValueError) as error:
        print(f"{NAME}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
