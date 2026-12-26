"""Does the simulator agree with the recorded party hunts?  ``data/targets.json`` holds the recorded values and the tolerances.

Lists that must not be mixed: inputs and the leave table (the scenario was set from them), fitted (some settings were moved to meet them) and held-out checks.
Only the last list says something about the model."""
from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from statistics import mean, stdev

from .engine import run
from .experiment import number, run_all, seed_list, table
from .metrics import explain
from .scenario import load
from .spells import DATA

LISTS = {'inputs': 'Inputs (set from the recordings, no proof)',
         'leave_table': 'Leave table (an input: the table of the leader, counted again in the simulation like in the recordings, no proof)',
         'fitted': 'Fitted (the calibration was allowed to move some settings to meet these)',
         'held_out': 'Held-out checks (not used in the calibration)'}


def targets() -> dict:
    return json.loads((DATA / 'targets.json').read_text('utf-8'))


def pass_range(q: dict) -> tuple[float, float]:
    """The tolerance that follows from the recorded value by the rule of the item (texts in ``targets.json``)."""
    r, rule = q['recorded'], q['rule']
    if rule == 'pooled':
        return .85 * r, 1.15 * r
    a, b = r
    w = max((b - a) / 2, 1. if rule == 'stop' else .1 * (a + b) / 2 if rule == 'standing' else 0.)
    return max(0., a - w), b + w


def validate(scenario: dict | None = None, seeds: int | str | Iterable[int] | None = None, minutes: float | None = None, j: int = 2,
             say: Callable[[str], None] | None = None) -> dict:
    """Run the scenario on the report seeds and compare the means of the runs with every target."""
    T = targets()
    s, seeds, minutes = scenario or load(T['scenario']), seed_list(seeds or T['report_seeds']), minutes or T['minutes']
    runs = run_all(run, {'base': s}, seeds, minutes, j, say)['base'].values()
    if bad := [r['error'] for r in runs if 'error' in r]:
        raise RuntimeError(f'{len(bad)} runs failed, first: {bad[0]}')
    base = [r['metrics'] for r in runs]
    lists = {}
    for name in LISTS:
        lists[name] = []
        for q in T[name]:
            x, (lo, hi) = [m[q['key']] for m in base if q['key'] in m], q['pass']
            v = mean(x) if x else None
            lists[name].append({**q, 'simulated': v, 'sd': stdev(x) if len(x) > 1 else 0., 'runs': len(x), 'ok': None if v is None else lo <= v <= hi})
    return {'scenario': s['name'], 'seeds': seeds, 'minutes': minutes, **lists}


def middle(q: dict) -> float:
    """The recorded value, or the middle of the recorded range."""
    r = q['recorded']
    return sum(r) / 2 if isinstance(r, list) else r


def score(m: dict[str, float]) -> float:
    """How far the fitted values are from the middle of the recorded range, in half widths of the tolerance, squared and added."""
    return sum(((m[q['key']] - middle(q)) / ((q['pass'][1] - q['pass'][0]) / 2)) ** 2 if q['key'] in m else 100. for q in targets()['fitted'])


def text(r: dict) -> str:
    span = lambda v: number(v) if isinstance(v, (int, float)) else f'{number(v[0])} to {number(v[1])}'
    L = [f"{r['scenario']}, {len(r['seeds'])} runs of {r['minutes']:g} min (seeds {r['seeds'][0]} to {r['seeds'][-1]}), means of the runs", '']
    for name, title in LISTS.items():
        rows = r[name]
        body = [[q['key'], span(q['recorded']), span(q['pass']), number(q['simulated']), {True: 'pass', False: 'FAIL', None: 'not measured'}[q['ok']], explain(q['key'])]
                for q in rows]
        L += [f"{title}: {sum(q['ok'] is True for q in rows)} of {len(rows)} pass", table(['value', 'recorded', 'tolerance', 'simulated', '', 'what'], body), '']
    return '\n'.join(L[:-1])
