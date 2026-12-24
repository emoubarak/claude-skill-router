"""Pluggable classifiers: your rules, any engine (CLI agent or OpenAI-compatible endpoint), or a `systemone` API.

A classifier returns (level name, confidence) or None. Safeguards apply to all of them: a sensitive prompt is never
sent, what is sent is masked and cut, and a failure or a timeout changes nothing.
"""
import json
import os
import re
import urllib.request

from . import engine
from .config import levels
from .core import DEFAULT_SENSITIVE, decide, index, sensitive_level

SECRETS = [
    r"\b(sk|pk|rk)[-_][A-Za-z0-9_-]{16,}",
    r"\b(ghp|gho|ghs|github_pat|glpat|xox[abp])_[A-Za-z0-9_]{16,}",
    r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}",
    r"\b(?=[A-Za-z0-9+_-]*\d)(?=[A-Za-z0-9+_-]*[A-Za-z])[A-Za-z0-9+_-]{32,}={0,2}",
]


class Inactive(Exception):
    """The classifier cannot run; the message says why."""


def redact(text):
    for pattern in SECRETS:
        text = re.sub(pattern, "[secret]", text, flags=re.ASCII)
    return text


def is_sensitive(cfg, prompt):
    pattern = cfg.get("safety", {}).get("sensitive_pattern", DEFAULT_SENSITIVE)
    return bool(pattern) and bool(re.search(pattern, prompt, re.I))


def trimmed(cfg, prompt, previous):
    settings = cfg.get("classifier", {})
    before = previous[-settings.get("previous_chars", 1200):] if previous else ""
    return redact(prompt[:settings.get("prompt_chars", 4000)]), redact(before)


def by_rules(cfg, prompt):
    for rule in cfg.get("rules", []):
        if re.search(rule.get("pattern", ""), prompt, re.I):
            return rule["level"], rule.get("confidence", 1.0)
    default = cfg.get("default_level")
    return (default, 1.0) if default else None


def question(cfg, prompt, previous):
    lines = ["Pick the lowest level that is enough to do the request correctly.",
             "A short approval (\"go\", \"yes\") is worth the work it starts.", "Levels, weakest first:"]
    lines += [f"- {lv['name']}: {lv.get('criteria', '')}" for lv in levels(cfg)]
    lines.append("Answer with the level name, then your confidence from 0 to 1. Nothing else.")
    if previous:
        lines += ["", "End of the assistant's previous message:", previous]
    return "\n".join([*lines, "", "Request:", prompt])


def parse_reply(cfg, reply):
    names = sorted((lv["name"] for lv in levels(cfg)), key=len, reverse=True)
    found = re.search(r"(?<![\w-])(" + "|".join(map(re.escape, names)) + r")(?![\w-])", reply, re.I)
    if not found:
        return None
    number = re.search(r"(?<![\w.])(0(\.\d+)?|1(\.0+)?)(?![\w.])", reply[found.end():])
    name = next(n for n in names if n.lower() == found[1].lower())
    return name, float(number[1]) if number else 0.8


def by_engine(cfg, prompt, previous):
    settings = cfg.get("classifier", {})
    chosen = settings.get("engine") or cfg.get("engine") or {}
    timeout = settings.get("timeout_ms", 30000) / 1000
    try:
        return parse_reply(cfg, engine.ask(chosen, question(cfg, prompt, previous), timeout))
    except engine.EngineError as error:
        raise Inactive(f"classifier failed: {error}") from error


def systemone_body(cfg, prompt, previous):
    s = cfg.get("classifier", {})
    ask = f"{s.get('request_label', 'Request:')}\n{prompt}"
    text = f"{s.get('previous_label', 'Previous reply, end:')}\n{previous}\n\n{ask}" if previous else ask
    instructions = {"goal": s.get("goal", "Route the request to the right level."), "rules": s.get("guidance", [])}
    questions = {s.get("level_key", "level"): {
        "type": "choice", "criteria": {lv["name"]: lv.get("criteria", "") for lv in levels(cfg)},
        "instructions": instructions}}
    follow = s.get("follow_up")
    if follow:
        questions[follow["key"]] = {"type": "choice", "criteria": follow["criteria"], "instructions": instructions}
    return {"model": s.get("model"), "state": {"page": {"url": "", "title": s.get("page_title", ""), "text": text},
                                              "elements": [], "recent_actions": []}, "questions": questions}


def by_systemone(cfg, prompt, previous):
    s = cfg.get("classifier", {})
    variable = s.get("key_env")
    if variable and not os.environ.get(variable):
        raise Inactive(f"{variable} is not set")
    if not s.get("url") or not s.get("model"):
        raise Inactive("[classifier] needs url and model")
    headers = {"Content-Type": "application/json"}
    if variable:
        headers["Authorization"] = f"Bearer {os.environ[variable]}"
    request = urllib.request.Request(s["url"], json.dumps(systemone_body(cfg, prompt, previous)).encode(), headers)
    try:
        with urllib.request.urlopen(request, timeout=s.get("timeout_ms", 2500) / 1000) as reply:
            answer = json.load(reply)["answers"][s.get("level_key", "level")]
        if answer["choice"] not in [lv["name"] for lv in levels(cfg)]:
            return None
        return answer["choice"], float(answer["confidence"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def classify(cfg, prompt, previous="", current=None):
    """{level, confidence, source, sensitive, note}. `level` is what to use now; `current` is what the conversation
    already reached."""
    out = {"level": current, "confidence": None, "source": None, "sensitive": False, "note": None}
    levels(cfg)
    if is_sensitive(cfg, prompt):
        level = decide(cfg, sensitive_level(cfg), 1.0, current)
        if current and index(cfg, current) is not None and index(cfg, current) > index(cfg, level):
            level = current
        return {**out, "level": level, "source": "sensitive", "sensitive": True}
    kind = cfg.get("classifier", {}).get("type", "rules")
    try:
        if kind == "rules":
            verdict = by_rules(cfg, prompt)
        elif kind in ("engine", "systemone"):
            function = by_engine if kind == "engine" else by_systemone
            verdict = function(cfg, *trimmed(cfg, prompt, previous))
        else:
            raise Inactive(f"unknown classifier type '{kind}'")
    except Inactive as error:
        return {**out, "note": str(error)}
    if not verdict:
        return out
    raw, confidence = verdict
    return {**out, "level": decide(cfg, raw, confidence, current), "confidence": confidence, "source": kind}
