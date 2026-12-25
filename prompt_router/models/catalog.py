"""Which model ids exist: from your own sources ([catalog]) and from the sessions seen so far. No list is shipped."""
import json
import os
import subprocess
import sys
import time
import urllib.request

from ..config import levels, state_dir
from . import models

STALE = 24 * 3600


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


def _cache():
    return os.path.join(state_dir(), "catalog.json")


def _stored():
    try:
        with open(_cache(), encoding="utf-8") as f:
            data = json.load(f)
        return float(data["time"]), [str(i) for i in data["ids"]], data.get("source")
    except (OSError, ValueError, KeyError, TypeError):
        return 0.0, [], None


def _store(cfg, ids):
    try:
        os.makedirs(state_dir(), mode=0o700, exist_ok=True)
        with open(_cache(), "w", encoding="utf-8") as f:
            json.dump({"time": time.time(), "ids": ids, "source": cfg.get("catalog")}, f)
    except OSError:
        pass


def refresh(cfg):
    """(ids, problems), read from the sources now and kept for routing."""
    ids, problems = listed(cfg)
    if cfg.get("catalog"):
        _store(cfg, ids or _stored()[1])
    return ids, problems


def known(cfg):
    """The ids routing checks against, without waiting: a file is read, anything slower comes from the last reading,
    renewed in the background when it is a day old."""
    source = cfg.get("catalog", {})
    if not source:
        return []
    if set(source) == {"file"}:
        return listed(cfg)[0]
    when, ids, of = _stored()
    if of != source:
        ids, when = [], 0.0
    if time.time() - when > STALE:
        _store(cfg, ids)        # marks the attempt, so that a dead endpoint is not asked at every turn
        package = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = {**os.environ, "PYTHONPATH": package}
        try:
            subprocess.Popen([sys.executable, "-m", "prompt_router.cli", "models"], env=env, start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
    return ids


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
