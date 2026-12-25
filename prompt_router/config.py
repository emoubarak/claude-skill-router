"""The config file both halves read: [[levels]] and friends for models, [skills] for skills. No model or level
of yours is built in."""
import os
import re
import tomllib

NAME = "prompt-router"
EFFORTS = ["minimal", "low", "medium", "high", "xhigh", "max"]
TOP_KEYS = {"levels", "engine", "classifier", "rules", "safety", "catalog", "superseded", "default_level", "skills"}


class ConfigError(Exception):
    pass


def home():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.expanduser(os.environ.get("PROMPT_ROUTER_HOME") or os.path.join(base, NAME))


def config_path():
    return os.environ.get("PROMPT_ROUTER_CONFIG") or os.path.join(home(), "config.toml")


def state_dir():
    if os.environ.get("PROMPT_ROUTER_HOME"):
        return os.path.join(home(), "state")
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(base, NAME)


def load_secrets():
    """secrets.env beside the config: NAME=value lines. The environment wins."""
    try:
        with open(os.path.join(home(), "secrets.env"), encoding="utf-8") as f:
            for line in f:
                key, sep, value = line.strip().partition("=")
                key = key.removeprefix("export ").strip()
                if sep and key.isidentifier():
                    os.environ.setdefault(key, value.strip().strip("\"'"))
    except OSError:
        pass


def load(path=None):
    path = path or config_path()
    data = {}
    if os.path.exists(path):
        try:
            with open(path, "rb") as f:
                data = tomllib.load(f)
        except (tomllib.TOMLDecodeError, OSError) as error:
            raise ConfigError(f"cannot read {path}: {error}") from error
    unknown = set(data) - TOP_KEYS
    if unknown:
        raise ConfigError(f"unknown keys in {path}: {', '.join(sorted(unknown))}")
    validate(data)
    return data


def validate(data):
    names = []
    for level in data.get("levels", []):
        name = level.get("name")
        if not name or not level.get("model"):
            raise ConfigError("every [[levels]] needs a name and a model")
        if name in names or name in ("auto", "off"):
            raise ConfigError(f"level name '{name}' is taken")
        names.append(name)
    referenced = [r.get("level") for r in data.get("rules", [])]
    referenced += [data.get("default_level"), data.get("safety", {}).get("sensitive_level")]
    for name in filter(None, referenced):
        if name not in names:
            raise ConfigError(f"no level is named '{name}'")
    patterns = [r.get("pattern", "") for r in data.get("rules", [])]
    patterns.append(data.get("safety", {}).get("sensitive_pattern", ""))
    for pattern in patterns:
        try:
            re.compile(pattern)
        except re.error as error:
            raise ConfigError(f"bad pattern {pattern!r}: {error}") from error


def levels(data):
    if not data.get("levels"):
        raise ConfigError(f"no [[levels]] in {config_path()}: see examples/config.toml")
    return data["levels"]
