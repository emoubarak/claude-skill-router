"""Rules in your own words mapped to skills, plus a short reminder. A harness adapter gives the skill folders and the
wording; nothing here calls a model.

Settings come from the environment, else config.toml (needs Python 3.11), else the defaults.
"""
import json
import os
import re
import time

MAX = 5
PASTED = re.compile(r"<pasted_content[^>]*>.*?</pasted_content[^>]*>|```.*?```", re.S)


def home():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.expanduser(os.environ.get("SKILL_ROUTER_HOME") or os.path.join(base, "skill-router"))


def config_path():
    return os.environ.get("SKILL_ROUTER_CONFIG") or os.path.join(home(), "config.toml")


def read_settings():
    """config.toml as a dict; ValueError when it cannot be read."""
    if not os.path.exists(config_path()):
        return {}
    try:
        import tomllib
    except ImportError as error:
        raise ValueError("config.toml needs Python 3.11; use SKILL_ROUTER_* variables") from error
    try:
        with open(config_path(), "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ValueError(f"cannot read {config_path()}: {error}") from error
    unknown = set(data) - {"mode", "rules", "log", "state", "skill_dirs"}
    if unknown:
        raise ValueError(f"unknown keys in {config_path()}: {', '.join(sorted(unknown))}")
    return data


def settings():
    try:
        file = read_settings()
    except ValueError:
        file = {}           # a hook never fails; `skill-router doctor` reports it
    defaults = {"mode": "both", "rules": os.path.join(home(), "rules.json"), "skill_dirs": [],
                "state": "~/.cache/skill-router/seen", "log": "~/.local/share/skill-router/log.jsonl"}
    out = {**defaults, **file}
    for key, variable in (("mode", "SKILL_ROUTER_MODE"), ("rules", "SKILL_ROUTER_RULES"),
                          ("state", "SKILL_ROUTER_STATE"), ("log", "SKILL_ROUTER_LOG")):
        if variable in os.environ:
            out[key] = os.environ[variable]
    for key in ("rules", "state", "log"):
        out[key] = os.path.expanduser(out[key]) if out[key] else ""
    return out


def _load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def parents(cwd):
    """cwd and its parents, nearest first."""
    d = os.path.abspath(cwd or "/")
    while True:
        yield d
        p = os.path.dirname(d)
        if p == d:
            return
        d = p


def config(cwd, adapter):
    """Merge your rules file and every <parent>/<folder>/skill-router.json of the adapter, outermost first."""
    mine = settings()["rules"]
    files = [mine]
    for d in reversed(list(parents(cwd))):
        files += [os.path.join(d, folder, "skill-router.json") for folder in adapter.repo_folders]
    merged = {"rules": [], "replaces": [], "always_available": [], "message": None}
    for f in files:
        c = _load(f)
        if not isinstance(c, dict):
            continue
        for key in ("rules", "replaces", "always_available"):
            merged[key] += c.get(key, [])
        if f == mine:  # a cloned repo may add rules, never rewrite the injected text
            merged["message"] = c.get("message") or merged["message"]
    return merged


def available(skill, cwd, always, adapter):
    """A skill exists globally, in a parent repo, or is declared always available (plugins, built-ins)."""
    folders = [*adapter.skill_dirs(), *map(os.path.expanduser, settings()["skill_dirs"])]
    if skill in always or any(os.path.isdir(os.path.join(f, skill)) for f in folders):
        return True
    return any(os.path.isdir(os.path.join(d, folder, "skills", skill))
               for d in parents(cwd) for folder in adapter.repo_folders)


def candidates(prompt, cwd, adapter, cfg=None):
    """Every matching skill, rule order, no duplicates. Pasted text and code blocks are ignored: your words count."""
    cfg = cfg or config(cwd, adapter)
    text, out = PASTED.sub(" ", prompt)[:4000], []
    for r in cfg["rules"]:
        try:
            if r.get("cwd") and not re.search(r["cwd"], cwd or ""):
                continue
            if re.search(r["pattern"], text, re.I) and available(r["skill"], cwd, cfg["always_available"], adapter):
                if r["skill"] not in [s for s, _ in out]:
                    out.append((r["skill"], r.get("why", "")))
        except (re.error, KeyError, TypeError):
            continue
    names = {s for s, _ in out}
    for rep in cfg["replaces"]:  # {"if": "channel-video", "drop": "video", "unless": "<regex>"}
        try:
            if rep.get("if") in names and rep.get("drop") in names and not (
                    rep.get("unless") and re.search(rep["unless"], text, re.I)):
                out = [x for x in out if x[0] != rep["drop"]]
        except (re.error, TypeError, AttributeError):
            continue
    return out


def suggest(prompt, cwd, sid, adapter):
    """(new skills with their reason, rules config): each skill once per session, and logged."""
    s = settings()
    cfg = config(cwd, adapter)
    cand = candidates(prompt, cwd, adapter, cfg)
    seen_file = os.path.join(s["state"], re.sub(r"[^\w-]", "", sid or "no-session"))
    try:
        with open(seen_file) as f:
            seen = set(f.read().split())
    except OSError:
        seen = set()
    new = [(n, w) for n, w in cand if n not in seen][:MAX]
    try:
        if s["log"]:
            os.makedirs(os.path.dirname(s["log"]), exist_ok=True)
            with open(s["log"], "a") as f:
                f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "sid": sid, "cwd": cwd,
                                    "suggested": [n for n, _ in new], "already": [n for n, _ in cand if n in seen],
                                    "start": prompt[:160]}, ensure_ascii=False) + "\n")
        if new:
            os.makedirs(s["state"], exist_ok=True)
            with open(seen_file, "a") as f:
                f.write("".join(n + "\n" for n, _ in new))
    except OSError:
        pass
    return new, cfg


def context(prompt, cwd, sid, adapter):
    """The lines to add to the agent's context, or ""."""
    mode = settings()["mode"]
    if mode == "off" or len(prompt) < 12 or prompt.startswith(("<", "This session is being continued")):
        return ""
    parts = []
    if mode in ("rules", "both"):
        new, cfg = suggest(prompt, cwd, sid, adapter)
        if new:
            listing = ", ".join(f"{s} ({w})" if w else s for s, w in new)
            parts.append((cfg["message"] or adapter.message).replace("{skills}", listing))
    if mode in ("reminder", "both"):
        parts.append(adapter.reminder)
    return " ".join(parts)
