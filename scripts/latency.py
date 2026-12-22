"""Summarize v1 stop-to-draft JSONL without mixing sources or model states."""
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

STAMPS = ('poll', 'closed', 'loaded', 'split', 'decoded', 'corrected')
STAGES = ('poll', 'close', 'load', 'segment', 'asr', 'terms', 'transport', 'draft')


def stages(row):
    for key in (*STAMPS, 'audioMs', 'cpuMs', 'startup', 'received', 'pasted'):
        value = row[key]
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError(key)
    if row['audioMs'] == 0 or row['pasted'] == 0:
        raise ValueError('empty sample')
    if row['source'] not in ('mic', 'replay') or type(row['cold']) is not bool:
        raise ValueError('group')
    # Subtract durations, never absolute timestamps from different clocks.
    bounds = [0, *(row[key] for key in STAMPS), row['received'], row['pasted']]
    parts = [b - a for a, b in zip(bounds, bounds[1:])]
    if min(parts) < 0:
        raise ValueError('non-monotonic timestamps')
    return dict(zip(STAGES, parts), total=row['pasted'], startup=row['startup'],
                audio=row['audioMs'], cpu=row['cpuMs'])


def summarize(lines):
    statuses = Counter()
    groups = defaultdict(list)
    for n, line in enumerate(lines, 1):
        try:
            row = json.loads(line)
            if row['v'] != 1 or row['status'] not in ('ok', 'automatic', 'early', 'cancelled', 'failed', 'incomplete'):
                raise ValueError('unknown version or status')
            statuses[row['status']] += 1
            if row['status'] == 'ok':
                sample = stages(row)
                groups[row['source'], 'cold' if row['cold'] else 'warm'].append(sample)
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError(f'invalid trace at line {n}') from exc
    print('counts', dict(statuses))
    if not groups:
        raise ValueError('no successful manual stops')
    for group, samples in sorted(groups.items()):
        size = len(samples)
        print(*group, f'n={size}', 'p95=max (small sample)' if size < 20 else '')
        print('ms                 p50        p95        min        max   >50% total')
        for key in samples[0]:
            values = sorted(s[key] for s in samples)
            majority = sum(s[key] > s['total'] / 2 for s in samples) if key in STAGES else ''
            print(f'{key:12}', *(f'{values[math.ceil(q * size) - 1]:10.3f}' for q in (0.5, 0.95)),
                  f'{values[0]:10.3f} {values[-1]:10.3f} {majority!s:>8}')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('usage: python scripts/latency.py outputs/voice-NAME.jsonl')
    with Path(sys.argv[1]).open(encoding='utf-8') as src:
        summarize(src)
