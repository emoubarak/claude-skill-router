"""Which model ids exist: from your own sources ([catalog]) and from the sessions seen so far. No list is shipped."""
import json
import os
import subprocess
import urllib.request

from . import models
from .config import levels, state_dir


def listed(cfg, timeout=10):
    """(ids, problems) from [catalog]: a file, a command, an OpenAI-compatible /models URL."""
    source, ids, problems = cfg.get("catalog", {}), [], []
    if source.get("file"):
        try:
            with open(os.path.expanduser(source["file"]), encoding="utf-8") as f:
                ids += [line.strip() for line in f if line.strip() and not line.startswith("#")]
        except OSError as error:
            problems.append(f"catalog file: {error}")
    if source.get("command"):
        try:
            done = subprocess.run(source["command"], capture_output=True, text=True, timeout=timeout, check=True)
            ids += [line.split()[0] for line in done.stdout.splitlines() if line.split()]
        except (OSError, subprocess.SubprocessError) as error:
            problems.append(f"catalog command: {type(error).__name__}")
    if source.get("url"):
        headers = {}
        key = os.environ.get(source.get("api_key_env") or "")
        if key:
            headers["Authorization"] = f"Bearer {key}"
        try:
            with urllib.request.urlopen(urllib.request.Request(source["url"], headers=headers), timeout=timeout) as r:
                ids += [row["id"] for row in json.load(r)["data"]]
        except (OSError, ValueError, KeyError, TypeError) as error:
            problems.append(f"catalog url: {type(error).__name__}")
    return ids, problems


def seen():
    try:
        with open(os.path.join(state_dir(), "seen.json"), encoding="utf-8") as f:
            return [str(m) for m in json.load(f)]
    except (OSError, ValueError):
        return []


def remember(model):
    known = seen()
    if not model or model in known:
        return
    try:
        os.makedirs(state_dir(), mode=0o700, exist_ok=True)
        with open(os.path.join(state_dir(), "seen.json"), "w", encoding="utf-8") as f:
            json.dump([*known, model][-200:], f)
    except OSError:
        pass


def warnings(cfg, catalog=()):
    configured = [m for lv in levels(cfg) for m in [lv["model"]]]
    return models.check(configured, list(catalog), seen(), cfg.get("superseded", {}))
