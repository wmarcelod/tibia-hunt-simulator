"""``hunt-sim check``: how near is a scenario to the hunt that it comes from?  It is made from the first part of the hunt and compared with the second part.

The second part was not used to make the scenario.  Beside each number stands the range of the recording itself, cut into equal parts: a simulation cannot be
nearer to a hunt than the parts of the hunt are to each other."""
from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from functools import partial

import numpy as np

from . import export, from_reading as fr, hunt_data
from .engine import Result, run
from .experiment import low_priority, number, run_all, table
from .reproduce import Counted, arguments, few, seen

LEAST_MIN = 5.                                                       # shorter halves give no useful numbers
PART_MIN, FEW_PARTS, PARTS = 6., 3, 6                                # the recording's own parts: so long when there are more than 3 of them, and how many
SIM_MIN = 30.
ROWS = {'lap_s': 'seconds of a lap (median)', 'boxes_per_lap': 'stops of 4 s or more with 3 or more monsters near', 'box_s': 'mean seconds of such a stop',
        'box_monsters': 'most monsters within 3 tiles at one time, mean of the stops', 'monsters_per_lap': 'new monsters per lap, seen for 3 s or more',
        'monsters_per_h': 'the same per hour', 'near_leader': 'monsters within 3 tiles of the leader, mean over the time',
        'gone_per_h': 'monsters that vanished with little health in the picture', 'kills_per_h': 'kills in the log of the game',
        'xp_per_h': 'experience of {me} as the game counts it; the simulator has it only before sharing and bonus',
        'casts_per_min': 'spells of {me}', 'attacks_per_min': 'attack spells of {me}', 'attack_s': 'time between two attack spells of {me} (median)'}
OF_MEMBER = {'distance': 'tiles from {} to the leader, mean', 'health_p5': 'health of {} in %: 5 % of the time it is lower', 'damage_share_pct': 'share of {} in the damage',
             'taken_per_h': 'damage that {} took'}
FITTED = 'box_monsters', 'monsters_per_lap', 'monsters_per_h', 'box_s'


def fitted(k: str, truth: dict) -> bool:
    """Was this value of the first part used to set the scenario?  With known kills the new monsters are not."""
    if k.endswith('.damage_share_pct'):
        return 'share' in truth
    if k.endswith('.taken_per_h'):
        return 'taken' in truth
    return k in ('box_monsters', 'box_s', 'kills_per_h') if 'kills_per_h' in truth else k in FITTED


NO_CHECK = 'gone_per_h',                                             # the reader often does not see the last low health, so the recording has too few


def values(r: fr.Reading, names: dict[str, str]) -> Counted:
    """All numbers of a reading, recorded or simulated: name -> (value or None when it is not in the data, n)."""
    L = next(iter(names))
    M = fr.measure(r, L)
    F = few(r, names)
    out: Counted = {k: M.get(k) or F.get(k) or (None, 0) for k in ROWS}
    a, b = r.pictures[0].t - r.step, r.pictures[-1].t
    N = r.numbers or hunt_data.Numbers()
    xp, s = N.rate('xp', r.me, a, b)
    out['xp_per_h'] = xp, round(s)
    dealt = {n: N.rate('damage', n, a, b) for n in names}
    total = sum(v for v, _ in dealt.values()) if all(v is not None for v, _ in dealt.values()) else 0.
    for n, k in names.items():
        if n != L:
            D = [fr.far(p.players[n], p.players[L]) for p in r.pictures if n in p.players and L in p.players]
            out[f'{k}.distance'] = float(np.mean(D)) if len(D) >= 30 else None, len(D)
        H = [h for t, h, _ in N.bars.get(n, ()) if h is not None and a <= t <= b]
        out[f'{k}.health_p5'] = float(np.percentile(H, 5)) if len(H) >= 60 else None, len(H)
        out[f'{k}.damage_share_pct'] = (100 * dealt[n][0] / total if total else None), round(dealt[n][1])
        taken, s = N.rate('taken', n, a, b)
        out[f'{k}.taken_per_h'] = taken, round(s)
    return out


def sight(scenario: dict, seed: int, minutes: float, me: str = '', miss: float = fr.MISS, names: tuple[str, ...] = ()) -> Result:
    """Play the scenario and look at it through the screen of ``me``.  What no screen shows comes from the simulator itself."""
    r = run(scenario, seed, minutes, 4., record=export.FPS)
    V = {k: v for k, (v, _) in values(*seen(r, me, miss, list(names))).items() if v is not None}
    V['kills_per_h'] = r.metrics['kills_per_h']
    for n in names:
        V |= {f'{n}.damage_share_pct': r.metrics.get(f'{n}.damage_share_pct'), f'{n}.taken_per_h': r.metrics[f'{n}.damage_taken_per_h']}
    return Result(V, [], [])


def cut(r: fr.Reading, lap: float | None) -> list[fr.Reading]:
    """Three to six equal parts of the recording, each with two laps or more when it is long enough for that."""
    n = max(FEW_PARTS, min(PARTS, int(r.seconds / max(60 * PART_MIN, 2.2 * (lap or 0)))))
    at = [round(k * len(r.pictures) / n) for k in range(n + 1)]
    return [r.piece(a, b) for a, b in zip(at, at[1:])]


def check(r: fr.Reading, runs: int = 5, say: Callable[[str], None] | None = None, **more) -> dict:
    """-> {rows: [{name, recorded, n, simulated, low, high, parts, inside}], and what was used}.  ``more``: the arguments of from_reading.make."""
    if runs < 1:
        raise ValueError('--runs must be 1 or more')
    half = len(r.pictures) // 2
    if half * r.step < 60 * LEAST_MIN:
        raise ValueError(f'the hunt has {r.seconds / 60:.1f} min of pictures; two parts of {LEAST_MIN:g} min or more are needed')
    a, b = r.piece(0, half), r.piece(half, len(r.pictures))
    s, _, report, _ = fr.make(a, say=say, **more)
    L = next(n for n, k in report['roles'].items() if k == report['leader'])
    names = {L: report['roles'][L]} | {n: k for n, k in report['roles'].items() if n != L}
    minutes = min(SIM_MIN, max(10., b.seconds / 60))
    if say:
        say(f'{runs} runs with new seeds')
    look = partial(sight, me=report['me'], miss=report['miss'], names=tuple(names.values()))
    R = run_all(look, {'s': s}, range(201, 201 + runs), minutes, more.get('j', 1))['s']
    if bad := [q['error'] for q in R.values() if 'error' in q]:
        raise RuntimeError(f'the simulation of this scenario failed: {bad[0]}')
    first, second, whole = values(a, names), values(b, names), values(r, names)
    P = cut(r, whole['lap_s'][0])
    own = [values(p, names) for p in P]
    rows = []
    for k in second:
        v, n = second[k]
        S = [q['metrics'][k] for q in R.values() if q['metrics'].get(k) is not None]
        O = [q[k][0] for q in own if q[k][0] is not None]
        m = sum(S) / len(S) if S else None
        rows.append({'name': k, 'recorded': v, 'n': n, 'first_part': first[k][0], 'simulated': m, 'low': min(S, default=None), 'high': max(S, default=None),
                     'parts': [min(O), max(O)] if len(O) >= FEW_PARTS else None, 'parts_n': len(O), 'inside': None if m is None or v is None or len(O) < FEW_PARTS else min(O) <= m <= max(O),
                     'fitted': fitted(k, report['truth']) and bool(more.get('fit')), 'checked': k not in NO_CHECK})
    return {'rows': rows, 'me': report['me'], 'leader': report['leader'], 'minutes': [a.seconds / 60, b.seconds / 60], 'sim_minutes': minutes, 'runs': runs, 'seeds': [201, 200 + runs],
            'parts_minutes': P[0].seconds / 60, 'parts': len(P), 'miss': report['miss'], 'fit': bool(more.get('fit')), 'way': report['way'], 'laps': report['laps']['n'], 'notes': report['notes']}


def meaning(k: str, me: str) -> str:
    who, _, what = k.partition('.')
    return OF_MEMBER[what].format(who) if what else ROWS[k].format(me=me)


def text(d: dict) -> str:
    """The table for a person."""
    n = lambda v: 'not measured' if v is None else number(v)
    pct = lambda q: '-' if None in (q['recorded'], q['simulated']) or not q['recorded'] else f"{100 * (q['simulated'] / q['recorded'] - 1):+.0f} %"
    told = lambda q: '-' if q['inside'] is None else 'no check' if not q['checked'] else ('yes' if q['inside'] else 'no') + (' (fitted)' if q['fitted'] else '')
    rows = [[q['name'], n(q['recorded']), n(q['simulated']) + ('' if q['simulated'] is None else f" ({number(q['low'])} to {number(q['high'])})"), pct(q),
             f"{number(q['parts'][0])} to {number(q['parts'][1])}" if q['parts'] else 'not measured', told(q), meaning(q['name'], d['me'])] for q in d['rows']]
    test = [q for q in d['rows'] if q['inside'] is not None and q['checked'] and not q['fitted']]
    return '\n'.join([
        f"The scenario was made from the first {d['minutes'][0]:.1f} min of the hunt" + (f" ({d['laps']} full laps)" if not d['way'] else ' (no full lap, see below)') +
        f" and is compared with the {d['minutes'][1]:.1f} min after them.",
        f"simulated: mean of {d['runs']} run{'s' * (d['runs'] != 1)} of {d['sim_minutes']:.0f} min (seeds {d['seeds'][0]} to {d['seeds'][1]}), in brackets the lowest and the highest run.",
        f"own parts: lowest and highest of {d['parts']} equal parts of the recording, {d['parts_minutes']:.1f} min each.", '',
        table(['value', 'recorded', 'simulated', 'difference', 'own parts', 'inside', 'what'], rows), '',
        f"{sum(q['inside'] for q in test)} of {len(test)} values that were not fitted are inside the range of the recording's own parts.",
        '"not measured": it is not in the data, that does not mean 0.  Kills, damage and damage taken of the simulation come from the simulator itself, all other '
        f"numbers through one screen on which {100 * d['miss']:.0f} % of the monsters are missed.",
        'This says how near the scenario is to this hunt. It does not say that a change in the scenario would have the same effect in the game.',
        *(['', 'Look at this:', *(f'  * {q}' for q in d['notes'])] if d['notes'] else [])])


def main(argv: list[str] | None = None) -> int:
    a = argparse.ArgumentParser('hunt-sim check', description='Make a scenario from the first half of a recorded hunt and compare it with the second half.')
    arguments(a)
    a.add_argument('--runs', type=int, default=5, help='simulations with new seeds (default 5)')
    a.add_argument('--json', action='store_true', help='print JSON and not text')
    q = a.parse_args(argv)
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, 'reconfigure'):
            f.reconfigure(encoding='utf-8', errors='replace')
    low_priority()
    say = (lambda t: print(f'\r{t}   ', end='', file=sys.stderr, flush=True)) if sys.stderr.isatty() else None
    try:
        d = check(hunt_data.load(q.hunt, q.screen), q.runs, say, leader=q.leader, role=dict(q.role), health=dict(q.health), miss=q.miss, fit=q.fit, j=max(1, q.j))
        if say:
            print('\r' + ' ' * 60 + '\r', end='', file=sys.stderr)
        print(json.dumps(d, indent=1) if q.json else text(d))
    except (ValueError, OSError, RuntimeError) as e:
        print(f'hunt-sim check: {e}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
