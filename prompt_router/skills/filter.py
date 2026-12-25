"""Optional: a decision model drops the rule suggestions that do not fit. Any failure keeps them all."""
import json
import os
import urllib.request

from .. import engine
from ..models import classify

THRESHOLD = 0.10
TIMEOUT_MS = 1000       # the hook of a harness is on the way of every prompt
SENSITIVE = classify.DEFAULT_SENSITIVE


def settings_of(table):
    return classify.chosen_model({"timeout_ms": TIMEOUT_MS, **table})


def problem(table):
    """Why the filter cannot run, or None."""
    try:
        _, s = settings_of(table)
    except classify.Inactive as error:
        return str(error)
    return f"{s['key_env']} is not set" if s["key_env"] and not os.environ.get(s["key_env"]) else None


def apply(prompt, cwd, found, table, describe):
    """(suggestions kept, scores). `found` is [(skill, why)], `describe` gives a skill's description."""
    if classify.is_sensitive({"safety": table}, prompt):    # never sent
        return found, {}
    described = {name: text for name, text in ((n, describe(n)) for n, _ in found) if text}
    if not described or problem(table):
        return found, {}
    provider, s = settings_of(table)
    text = classify.redact(prompt[:table.get("prompt_chars", 3000)])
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
