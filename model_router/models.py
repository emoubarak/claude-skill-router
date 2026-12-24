"""Model ids: compare them without knowing any of them.

An id is split into a stem and a version ("acme-large-5-2" is ("acme-large-*", (5, 2))). Sizes such as "9b" and date
suffixes are not versions.
"""
import re


def normal(model):
    """Lower case, without a bracketed variant ("[1m]"), a date suffix or "-latest"."""
    name = re.sub(r"\[[^\]]*\]$", "", str(model or "").strip().lower())
    return re.sub(r"(-\d{8}|-\d{4}-\d{2}-\d{2}|-latest)$", "", name)


def parse(model):
    stem, version = [], []
    for part in re.split(r"[-_:]", normal(model)):
        match = re.fullmatch(r"([a-z]*)(\d+(?:\.\d+)*)", part)
        if not match:
            stem.append(part)
            continue
        version += [int(n) for n in match[2].split(".")]
        if match[1] or not stem or not stem[-1].endswith("*"):
            stem.append(match[1] + "*")
    return "-".join(stem), tuple(version)


def is_alias_of(alias, model):
    """An unversioned name ("large") that is one of the words of an id ("acme-large-5")."""
    return not parse(alias)[1] and normal(alias) in re.split(r"[-_:/]", normal(model))


def same_line(a, b):
    """The same model, another version of it, or an alias of it."""
    if normal(a) == normal(b) or is_alias_of(a, b) or is_alias_of(b, a):
        return True
    (stem_a, version_a), (stem_b, version_b) = parse(a), parse(b)
    return bool(version_a and version_b) and stem_a == stem_b


def newer(model, known):
    """The highest version of the same line among `known`, if it is above `model`'s."""
    stem, version = parse(model)
    if not version:
        return None
    found = [(parse(k)[1], k) for k in known if parse(k)[0] == stem and parse(k)[1] > version]
    return max(found)[1] if found else None


def check(configured, catalog, seen=(), superseded=None):
    """Warnings about the configured ids. `catalog` empty means that unknown ids cannot be detected."""
    warnings = []
    replaced = superseded or {}
    for model in dict.fromkeys(configured):
        if model in replaced:
            warnings.append(f"{model} is superseded by {replaced[model]}")
            continue
        better = newer(model, [*catalog, *seen])
        if better:
            warnings.append(f"{model} is superseded by {better}")
        if catalog and not any(normal(model) == normal(k) or is_alias_of(model, k) for k in catalog):
            warnings.append(f"{model} is unknown: it is not in the model catalog")
    return warnings
