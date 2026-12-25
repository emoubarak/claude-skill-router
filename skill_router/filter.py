"""Optional: a decision model drops the rule suggestions that do not fit. Any failure keeps them all."""
import json
import os
import re
import urllib.request

from . import engine

THRESHOLD = 0.10
TIMEOUT_MS = 1000       # the hook of a harness is on the way of every prompt
SENSITIVE = r"\b(sudo|password|passwd|passphrase)\b"   # a matching prompt is never sent
SECRETS = [
    r"\b(sk|pk|rk)[-_][A-Za-z0-9_-]{16,}",
    r"\b(ghp|gho|ghs|github_pat|glpat|xox[abp])_[A-Za-z0-9_]{16,}",
    r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}",
    r"\b(?=[A-Za-z0-9+_-]*\d)(?=[A-Za-z0-9+_-]*[A-Za-z])[A-Za-z0-9+_-]{32,}={0,2}",
]
PROVIDERS = {
    "jev": {"url": "https://api.typesafe.ai/v1/systemone",
            "model": "jev-latest", "key_env": "TYPESAFE_API_KEY"},
    "openrouter": {"base_url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY"},
    "openai": {"base_url": "https://api.openai.com/v1", "key_env": "OPENAI_API_KEY"},
    "ollama": {"base_url": "http://127.0.0.1:11434/v1"},
    "custom": {},           # any OpenAI-compatible endpoint: base_url, and key_env if it wants one
    "command": {},          # any command line agent: command
}


class Inactive(Exception):
    """The filter cannot run; the message says why."""


def settings_of(table):
    """(provider name, its settings completed by the provider's defaults)."""
    name = table.get("provider", "jev")
    if name not in PROVIDERS:
        raise Inactive(f"unknown provider '{name}': one of {', '.join(PROVIDERS)}")
    out = {"timeout_ms": TIMEOUT_MS, **PROVIDERS[name], **table}
    out["key_env"] = table.get("key_env") or table.get("api_key_env") or PROVIDERS[name].get("key_env")
    if name == "command":
        if not out.get("command"):
            raise Inactive('provider "command" needs command')
    elif name != "jev" and not (out.get("model") and out.get("base_url")):
        raise Inactive(f'provider "{name}" needs model' + (" and base_url" if name == "custom" else ""))
    return name, out


def is_sensitive(table, prompt):
    pattern = table.get("sensitive_pattern", SENSITIVE)
    return bool(pattern) and bool(re.search(pattern, prompt, re.I))


def redact(text):
    for pattern in SECRETS:
        text = re.sub(pattern, "[secret]", text, flags=re.ASCII)
    return text


def problem(table):
    """Why the filter cannot run, or None."""
    try:
        _, s = settings_of(table)
    except Inactive as error:
        return str(error)
    return f"{s['key_env']} is not set" if s["key_env"] and not os.environ.get(s["key_env"]) else None


def apply(prompt, cwd, found, table, describe):
    """(suggestions kept, scores). `found` is [(skill, why)], `describe` gives a skill's description."""
    if is_sensitive(table, prompt):    # never sent
        return found, {}
    described = {name: text for name, text in ((n, describe(n)) for n, _ in found) if text}
    if not described or problem(table):
        return found, {}
    provider, s = settings_of(table)
    text = redact(prompt[:table.get("prompt_chars", 3000)])
    folder = (cwd or "").replace(os.path.expanduser("~"), "~")
    try:
        ask = _jev if provider == "jev" else _generic
        scores = ask(provider, s, text, folder, described)
    except (OSError, ValueError, KeyError, TypeError, engine.EngineError):
        return found, {}
    threshold = float(table.get("threshold", THRESHOLD))
    return ([(n, w) for n, w in found if scores.get(n, 1.0) >= threshold],
            {n: round(v, 3) for n, v in scores.items()})


def _jev(provider, s, text, folder, described):
    """One yes or no question per skill; the score is the probability of yes."""
    body = {"model": s["model"], "state": {"request": text, "folder": folder}, "questions": {
        name: {"type": "noul",
               "instructions": f'Should the assistant load the skill "{name}" to handle this request? '
                               f"Skill description: {description}",
               "criteria": {"true": "Yes: the request is what this skill is for",
                            "false": "No: the skill is unrelated or only shares a word with the request"}}
        for name, description in described.items()}}
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ[s['key_env']]}"}
    request = urllib.request.Request(s["url"], json.dumps(body).encode(), headers)
    with urllib.request.urlopen(request, timeout=s["timeout_ms"] / 1000) as reply:
        return {name: float(answer["noul"]) for name, answer in json.load(reply)["answers"].items()}


def _generic(provider, s, text, folder, described):
    """Any other provider: one question, the reply names the skills to keep (or none)."""
    lines = ["Which of these skills should an assistant load to handle the request? A shared word is not enough.",
             "Answer with their names separated by commas, or the word none. Nothing else.", ""]
    lines += [f"- {name}: {description}" for name, description in described.items()]
    lines += ["", f"Folder: {folder}", "Request:", text]
    target = ({"type": "command", "command": s["command"]} if provider == "command" else
              {"type": "openai", "base_url": s["base_url"], "model": s["model"], "api_key_env": s["key_env"]})
    if provider == "command" and s.get("model"):
        target["command"] = [p.replace("{model}", s["model"]) for p in target["command"]]
    reply = engine.ask(target, "\n".join(lines), s["timeout_ms"] / 1000).lower()
    kept = {name for name in described if name.lower() in reply}
    if not kept and "none" not in reply:
        raise ValueError("unreadable reply")
    return {name: 1.0 if name in kept else 0.0 for name in described}
