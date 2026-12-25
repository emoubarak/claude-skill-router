"""The routing rules: task and config in, level, model and effort out. Nothing here knows a harness or a vendor."""
from ..config import EFFORTS, levels
from . import models

DEFAULT_SENSITIVE = r"\b(sudo|password|passwd|passphrase)\b"
UNSURE = 0.6


def index(cfg, name):
    return next((i for i, level in enumerate(levels(cfg)) if level["name"] == name), None)


def rank(cfg, i):
    """Levels that share a model share a rank: changing only the effort keeps the model."""
    model = levels(cfg)[i]["model"]
    return next(j for j, level in enumerate(levels(cfg)) if level["model"] == model)


def model_rank(cfg, model):
    """Rank of a model the user picked, or None when the config does not place it."""
    ladder = levels(cfg)
    exact = [i for i, lv in enumerate(ladder)
             if models.normal(model) in map(models.normal, [lv["model"], *lv.get("also", [])])]
    near = exact or [i for i, lv in enumerate(ladder)
                     if any(models.same_line(model, m) for m in [lv["model"], *lv.get("also", [])])]
    return max(rank(cfg, i) for i in near) if near else None


def implicit(cfg):
    """Levels reachable without being asked for by name."""
    return [i for i, lv in enumerate(levels(cfg)) if not lv.get("explicit_only")]


def sensitive_level(cfg):
    name = cfg.get("safety", {}).get("sensitive_level")
    if name:
        return name
    ladder = levels(cfg)
    return ladder[max(implicit(cfg) or [len(ladder) - 1])]["name"]


def decide(cfg, raw, confidence, current=None):
    """The level to use for a verdict. An unsure verdict moves up, and inside a conversation the model never moves down
    (a switch rewrites the prompt cache); the effort can."""
    i, allowed = index(cfg, raw), implicit(cfg)
    if i is None:
        return current
    ladder = levels(cfg)
    above = [j for j in allowed if j > i]
    if confidence < UNSURE:
        if ladder[i].get("explicit_only"):
            i = max([j for j in allowed if j < i] or [i])
        else:
            i = above[0] if above else i
    elif confidence < ladder[i].get("min_confidence", 0):
        i = above[0] if above else i
    held = index(cfg, current) if current else None
    if held is not None and rank(cfg, i) < rank(cfg, held):
        i = max([j for j in allowed if rank(cfg, j) == rank(cfg, held)] or [held])
    return ladder[i]["name"]


def higher_effort(wanted, held):
    """The stronger of two efforts. A held value that is not a known word is left as it is."""
    if held in (None, ""):
        return wanted
    if held not in EFFORTS:
        return held
    if wanted not in EFFORTS:
        return held
    return wanted if EFFORTS.index(wanted) >= EFFORTS.index(held) else held


def apply(cfg, name, session_model=None, session_effort=None, forced=False):
    """What to run for level `name` in a session whose user picked `session_model`.

    The model is replaced only by a strictly higher one. A model the config does not place is never replaced.
    `forced` means the user asked for this level by name, which is a pick of their own."""
    level = levels(cfg)[index(cfg, name)]
    model, effort, warnings = level["model"], level.get("effort"), []
    if not forced and session_model:
        held = model_rank(cfg, session_model)
        if held is None:
            warnings.append(f"{session_model} is not placed by the config: left as it is (add it to a level's `also`)")
            return {"level": name, "model": session_model, "effort": session_effort, "warnings": warnings}
        if rank(cfg, index(cfg, name)) <= held:
            model = session_model
        if cfg.get("safety", {}).get("keep_effort", True):
            effort = higher_effort(effort, session_effort)
    return {"level": name, "model": model, "effort": effort, "warnings": warnings}
