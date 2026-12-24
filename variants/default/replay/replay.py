#!/usr/bin/env python3
"""What /route really cost, measured on your Claude Code transcripts, against "everything on Opus at medium".

    python3 replay.py --since 2026-10-09T08:00

- Actual: the usage the API recorded (main thread only, without subagents or advisor), at list prices.
- Reference: the same calls on Opus medium, with no model switch at all (an estimate: it assumes the same token counts).
- Rules: the chosen levels replayed under "go back down at every request" and under the router's rule
  (the model does not move down inside a conversation, the effort can).
A model switch writes the history to the cache again (1 h write = 2x input); changing only the effort keeps the cache on
the models priced here (https://code.claude.com/docs/en/prompt-caching.md).
Fable, which the router never picks, is counted as billed and left as is in the replayed rules.

Prices are list prices noted on 2026-11-15: check https://platform.claude.com/docs/en/about-claude/pricing and override
them with MODEL_ROUTER_PRICES, a JSON file such as {"sonnet": [2, 10, 0.1]} ($ per million: input, output, cache read).
MODEL_ROUTER_TRANSCRIPTS replaces the transcript globs (several separated by the path separator).

A replay.json next to this script sets the same two things for good: {"transcripts": ["glob", ...], "prices": {...}}.
The environment variables win over it.
"""
import argparse
import collections
import glob
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ORDER = ['haiku', 'sonnet', 'opus', 'max']
DEFAULT_SOURCES = ['~/.claude/projects/*/*.jsonl']
LOCAL_CONFIG = Path(__file__).with_name('replay.json')

# $/M: input, output, cache read. Fable is priced per model id; `haiku_long` applies above 100K prompt tokens.
FABLE = {'claude-fable-5-2': (8, 40, 0.20), 'claude-fable-5-1': (10, 50, 0.25), 'claude-fable-5': (10, 50, 1)}
PRICES = {'opus': (4, 20, 0.20), 'sonnet': (2, 10, 0.10), 'haiku': (0.10, 0.50, 0.01), 'haiku_long': (0.50, 2.50, 0.05)}


def local_config():
    return json.loads(LOCAL_CONFIG.read_text(encoding='utf-8')) if LOCAL_CONFIG.exists() else {}


def sources():
    given = os.environ.get('MODEL_ROUTER_TRANSCRIPTS')
    return given.split(os.pathsep) if given else local_config().get('transcripts') or DEFAULT_SOURCES


def level(model, effort):
    base = next((m for m in sorted(FABLE, key=len, reverse=True) if model.startswith(m)), None)
    if base:
        return base
    kind = next((k for k in ('haiku', 'sonnet', 'opus') if k in model), None)
    if kind is None:
        raise ValueError(f'unknown model in the transcripts: {model} (add its price in replay.py)')
    return 'max' if kind == 'opus' and effort in ('high', 'xhigh', 'max') else kind


def family(lv):
    return 'opus' if lv in ('opus', 'max') else lv


def price(lv, prompt):
    if lv in FABLE:
        return FABLE[lv]
    if lv == 'haiku' and prompt > 100_000:
        return PRICES['haiku_long']
    return PRICES[family(lv)]


def cost(lv, i, o, read, write):
    a, b, c = price(lv, i + read + write)
    return (i * a + o * b + read * c + write * a * 2) / 1e6


def stamp(text):
    moment = datetime.fromisoformat(text.replace('Z', '+00:00'))
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()


def load(since):
    sessions = {}
    for path in (p for pattern in sources() for p in glob.glob(os.path.expanduser(pattern))):
        calls = {}
        for line in open(path, encoding='utf-8', errors='ignore'):
            if '"assistant"' not in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            msg = row.get('message', {})
            if row.get('type') != 'assistant' or row.get('isSidechain') or not msg.get('id') or not msg.get('usage'):
                continue
            if 'claude' not in msg.get('model', ''):
                continue
            calls[msg['id']] = (row['timestamp'], level(msg['model'], row.get('effort')), msg['usage'])
        ordered = sorted(calls.values(), key=lambda c: c[0])
        if not any(stamp(t) >= stamp(since) for t, _, _ in ordered):
            continue
        rows, prev = [], None
        for t, lv, u in ordered:
            i, o = u.get('input_tokens', 0), u.get('output_tokens', 0)
            read, write = u.get('cache_read_input_tokens', 0), u.get('cache_creation_input_tokens', 0)
            prefix, now = read + write, stamp(t)
            natural = write
            # At a recorded model switch, only the growth of the context would have been written without it.
            if prev and family(lv) != family(prev['lv']) and now - prev['t'] < 3600:
                natural = min(write, max(0, prefix - prev['prefix']))
            rows.append(dict(lv=lv, i=i, o=o, read=read, write=write, prefix=prefix, natural=natural, t=now,
                             counted=now >= stamp(since)))
            prev = rows[-1]
        sessions[path] = rows
    return sessions


def replay(sessions, rule):
    total, switches = 0, 0
    for rows in sessions.values():
        cur = None
        for r in rows:
            new = rule(r['lv'], cur) if r['counted'] else r['lv']
            switched = cur is not None and family(new) != family(cur)
            write = r['prefix'] if switched else r['natural']
            if r['counted']:
                total += cost(new, r['i'], r['o'], r['prefix'] - write, write)
                switches += switched
            cur = new
    return total, switches


def old_rule(wanted, cur):
    return wanted


def current_rule(wanted, cur):
    if wanted in FABLE or cur in FABLE:
        return wanted
    if cur is None or ORDER.index(wanted) >= ORDER.index(cur) or family(wanted) == family(cur):
        return wanted
    return 'opus' if cur == 'max' else cur


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--since', required=True, help='UTC timestamp, e.g. 2026-10-09T08:00')
    since = parser.parse_args().since
    PRICES.update({k: tuple(v) for k, v in local_config().get('prices', {}).items()})
    if os.environ.get('MODEL_ROUTER_PRICES'):
        with open(os.environ['MODEL_ROUTER_PRICES'], encoding='utf-8') as f:
            PRICES.update({k: tuple(v) for k, v in json.load(f).items()})
    sessions = load(since)
    counted = [r for rows in sessions.values() for r in rows if r['counted']]
    if not counted:
        print(f'no main-thread call since {since} in: {", ".join(sources())}')
        return
    real = sum(cost(r['lv'], r['i'], r['o'], r['read'], r['write']) for r in counted)
    base = replay(sessions, lambda wanted, cur: 'opus')[0]
    mix = collections.Counter(r['lv'] for r in counted)
    print(f'since {since}: {len(sessions)} sessions, {len(counted)} main-thread calls')
    print('levels: ' + ', '.join(f'{k} {v} ({100 * v / len(counted):.0f} %)' for k, v in mix.most_common()))
    print(f'reference, all Opus medium (estimated): {base:.2f} $')
    print(f'actual (billed): {real:.2f} $, {100 * (real / base - 1):+.1f} %')
    for name, rule in (('go back down at every request, replayed', old_rule), ('current rule, replayed', current_rule)):
        total, switches = replay(sessions, rule)
        print(f'{name}: {total:.2f} $, {100 * (total / base - 1):+.1f} %, {switches} model switches')


if __name__ == '__main__':
    main()
