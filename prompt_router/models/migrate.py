"""Turn the config.json of the 0.1 Claude Code plugin into config.toml.

The defaults below are the ones 0.1 shipped: an old config only holds what differs from them.
"""
import json

LEGACY = {
    "routes": {"haiku": {"model": "haiku", "effort": "low"}, "sonnet": {"model": "sonnet", "effort": "medium"},
               "opus": {"model": "opus", "effort": "medium"}, "max": {"model": "opus", "effort": "xhigh"}},
    "classifier": {"url": "https://api.typesafe.ai/v1/systemone", "model": "jev-latest",
                   "keyEnv": "TYPESAFE_API_KEY", "timeoutMs": 2500, "haikuSure": 0.85, "promptChars": 4000,
                   "previousChars": 1200},
    "sensitivePattern": r"\b(sudo|password|passwd|passphrase)\b",
    "request": {
        "pageTitle": "Claude Code routing",
        "goal": "Route the request to the right model and the right level of thinking.",
        "rules": [
            "The user's request is in page.text, after the end of the assistant's previous message.",
            "For an approval or a follow-up, judge the work the message triggers: a \"go\" that starts the plan the "
            "assistant proposed is worth that plan's level.",
            "Choose the lowest level that is enough to do the work correctly."],
        "previousLabel": "End of the assistant's previous message:",
        "requestLabel": "User's request:",
        "level": {"key": "level", "criteria": {
            "haiku": "Simple mechanical work, no thinking needed: answer a short factual question or one about the "
                     "current state, read or show a file, a git command, rename, reformat, translate a short text.",
            "sonnet": "Ordinary, well defined work: fix a local bug, a small feature, touch up a page, write an "
                      "e-mail, a simple web search, explain something.",
            "opus": "Demanding work: several files or steps, a bug with an unknown cause, in-depth research, analysis "
                    "of real data, design, a decision with stakes (money, production release, legal, tax).",
            "max": "Very hard and long work: a system's architecture, a large rewrite or migration, a bug that "
                   "survived several attempts, a full audit."}},
        "followUp": {"key": "followup",
                     "fresh": {"key": "new", "criterion": "The message starts a new request, understandable without "
                                                          "the preceding exchange."},
                     "continued": {"key": "continued", "criterion": "The message continues the exchange: approval, "
                                                                    "feedback, detail or an answer."}}},
}
ORDER = ["haiku", "sonnet", "opus", "max"]


def merge(base, over):
    if isinstance(base, dict) and isinstance(over, dict):
        return {k: merge(base.get(k), over[k]) if k in over else base[k] for k in {**base, **over}}
    return over


def is_legacy(data):
    return any(k in data for k in ("routes", "classifier", "request", "sensitivePattern"))


def value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False).replace("\x7f", "\\u007f")
    if isinstance(v, list):
        return "[" + ", ".join(value(x) for x in v) + "]"
    return "{" + ", ".join(f"{json.dumps(k)} = {value(x)}" for k, x in v.items()) + "}"


def table(header, data):
    return "\n".join([header, *(f"{k} = {value(v)}" for k, v in data.items() if v is not None)]) + "\n"


def toml(old):
    s = merge(LEGACY, {k: v for k, v in old.items() if k in LEGACY})
    request, classifier = s["request"], s["classifier"]
    criteria, follow = request["level"]["criteria"], request["followUp"]
    out = ["# Written by `prompt-router migrate` from a 0.1 config.json.\n"]
    for name in ORDER:
        level = {"name": name, **s["routes"][name], "criteria": criteria[name]}
        if name == "haiku":
            level["min_confidence"] = classifier["haikuSure"]
        if name == "max":
            level["explicit_only"] = True
        out.append(table("[[levels]]", level))
    out.append(table("[classifier]", {
        "type": "systemone", "url": classifier["url"], "model": classifier["model"], "key_env": classifier["keyEnv"],
        "timeout_ms": classifier["timeoutMs"], "prompt_chars": classifier["promptChars"],
        "previous_chars": classifier["previousChars"], "page_title": request["pageTitle"], "goal": request["goal"],
        "guidance": request["rules"], "previous_label": request["previousLabel"],
        "request_label": request["requestLabel"], "level_key": request["level"]["key"],
        "follow_up": {"key": follow["key"], "criteria": {follow[k]["key"]: follow[k]["criterion"]
                                                         for k in ("fresh", "continued")}}}))
    out.append(table("[safety]", {"sensitive_pattern": s["sensitivePattern"], "sensitive_level": "opus"}))
    return "\n".join(out)
