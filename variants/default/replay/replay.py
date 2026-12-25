#!/usr/bin/env python3
"""What /route really cost, measured on your Claude Code transcripts, against "everything on the strongest tier".

    python3 replay.py --since 2026-10-09T08:00

- Actual: the usage the API recorded (main thread only, without subagents or advisor), at list prices.
- Reference: the same calls on Opus medium, with no model switch at all (an estimate: it assumes the same token counts).
- Rules: the chosen levels replayed under "go back down at every request" and under the router's rule
  (the model does not move down inside a conversation, the effort can).
A model switch writes the history to the cache again (1 h write = 2x input); changing only the effort keeps the cache on
the models priced here (https://code.claude.com/docs/en/prompt-caching.md).
Models listed under `exact` in prices.json are counted as billed and left as they are in the replayed rules.

Prices are in prices.json with the date they were read: check your vendor's pricing page and override them
with PROMPT_ROUTER_PRICES, a JSON file such as {"sonnet": [2, 10, 0.1]} ($ per million: input, output, cache read).
PROMPT_ROUTER_TRANSCRIPTS replaces the transcript globs (several separated by the path separator).

A replay.json next to this script sets the same two things for good: {"transcripts": ["glob", ...], "prices": {...}}.
The environment variables win over it.
"""
import argparse
import collections
import glob
import json
import os
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_SOURCES = ['~/.claude/projects/*/*.jsonl']
LOCAL_CONFIG = Path(__file__).with_name('replay.json')

# Prices and model names are data: prices.json beside this script, with the date they were read. Tiers go from the
# cheapest to the strongest; `exact` holds models the router never picks, counted as billed and left as they are.
PRICE_FILE = Path(__file__).with_name('prices.json')
PRICES, FIXED, TIERS = {}, {}, []


def load_prices():
    table = json.loads(PRICE_FILE.read_text(encoding='utf-8'))
    local = local_config().get('prices', {})
    if os.environ.get('PROMPT_ROUTER_PRICES'):
        with open(os.environ['PROMPT_ROUTER_PRICES'], encoding='utf-8') as f:
            local = {**local, **json.load(f)}
    TIERS[:] = table['tiers']
    PRICES.clear()
    PRICES.update({t['match']: tuple(t['price']) for t in TIERS})
    PRICES.update({f"{t['match']}_long": tuple(t['long_price']) for t in TIERS if 'long_price' in t})
    PRICES.update({k: tuple(v) for k, v in local.items()})
    FIXED.clear()
    FIXED.update({k: tuple(v) for k, v in table.get('exact', {}).items()})


def local_config():
    return json.loads(LOCAL_CONFIG.read_text(encoding='utf-8')) if LOCAL_CONFIG.exists() else {}


def sources():
    given = os.environ.get('PROMPT_ROUTER_TRANSCRIPTS')
    return given.split(os.pathsep) if given else local_config().get('transcripts') or DEFAULT_SOURCES


def level(model, effort):
    base = next((m for m in sorted(FIXED, key=len, reverse=True) if model.startswith(m)), None)
    if base:
        return base
    kind = next((t['match'] for t in TIERS if t['match'] in model), None)
    if kind is None:
        raise ValueError(f'unknown model in the transcripts: {model} (add its price in prices.json)')
    return 'max' if kind == TIERS[-1]['match'] and effort in ('high', 'xhigh', 'max') else kind


def family(lv):
    return TIERS[-1]['match'] if lv == 'max' else lv


def price(lv, prompt):
    if lv in FIXED:
        return FIXED[lv]
    tier = next(t for t in TIERS if t['match'] == family(lv))
    if 'long_above' in tier and prompt > tier['long_above']:
        return PRICES[f'{family(lv)}_long']
    return PRICES[family(lv)]


def cost(lv, i, o, read, write):
    a, b, c = price(lv, i + read + write)
    return (i * a + o * b + read * c + write * a * 2) / 1e6


def stamp(text):
    moment = datetime.fromisoformat(text.replace('Z', '+00:00'))
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).timestamp()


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
    if wanted in FIXED or cur in FIXED:
        return wanted
    order = [t['match'] for t in TIERS]
    if cur is None or order.index(family(wanted)) >= order.index(family(cur)):
        return wanted
    return family(cur)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--since', required=True, help='UTC timestamp, e.g. 2026-10-09T08:00')
    since = parser.parse_args().since
    load_prices()
    sessions = load(since)
    counted = [r for rows in sessions.values() for r in rows if r['counted']]
    if not counted:
        print(f'no main-thread call since {since} in: {", ".join(sources())}')
        return
    real = sum(cost(r['lv'], r['i'], r['o'], r['read'], r['write']) for r in counted)
    base = replay(sessions, lambda wanted, cur: TIERS[-1]['match'])[0]
    mix = collections.Counter(r['lv'] for r in counted)
    print(f'since {since}: {len(sessions)} sessions, {len(counted)} main-thread calls')
    print('levels: ' + ', '.join(f'{k} {v} ({100 * v / len(counted):.0f} %)' for k, v in mix.most_common()))
    print(f'reference, all on the strongest tier (estimated): {base:.2f} $')
    print(f'actual (billed): {real:.2f} $, {100 * (real / base - 1):+.1f} %')
    for name, rule in (('go back down at every request, replayed', old_rule), ('current rule, replayed', current_rule)):
        total, switches = replay(sessions, rule)
        print(f'{name}: {total:.2f} $, {100 * (total / base - 1):+.1f} %, {switches} model switches')


if __name__ == '__main__':
    main()
