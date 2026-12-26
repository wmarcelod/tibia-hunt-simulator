"""One change, the same start: run a base and its variants on the same seeds, and confirm the winner of a search on new seeds.

Everything here takes the simulator as a function ``run(scenario, seed, minutes)`` that returns an object with ``.metrics`` (name -> number, groups
of names allowed).  With more than one process it must be a function at the top of a module, so that another process can import it."""
from __future__ import annotations

import json
import os
import re
import signal
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import contextmanager
from copy import deepcopy
from fnmatch import fnmatchcase
from math import isfinite
from multiprocessing import active_children, get_context

from .stats import FEW, paired

NAMES = ('name', 'role', 'id')                                       # an item of a list can be addressed by one of these
PROOF = 1001                                                         # first seed of the proof runs, far from the seeds of the search


def seed_list(seeds: int | str | Iterable[int]) -> list[int]:
    """``20`` -> 1 to 20, ``'101-120'``, ``'3,5,8'`` or any list of whole numbers."""
    if isinstance(seeds, str):
        t = seeds.replace(' ', '')
        if not re.fullmatch(r'\d+(-\d+)?(,\d+(-\d+)?)*', t):
            raise ValueError(f'{seeds!r} is not a list of seeds (use 20, 101-120 or 3,5,8)')
        seeds = int(t) if t.isdigit() else [s for a, _, b in (p.partition('-') for p in t.split(',')) for s in range(int(a), int(b or a) + 1)]
    out = list(range(1, seeds + 1)) if isinstance(seeds, int) else [int(s) for s in seeds]
    if not out or len(set(out)) != len(out):
        raise ValueError('a seed is there twice' if out else 'no seeds')
    return out


# --- changes in a scenario -------------------------------------------------------------------------------------------------------------------------

def _value(t: str):
    """JSON, or a number like ``.5`` and ``+3`` that JSON does not know, or plain text."""
    try:
        return float(t) if re.fullmatch(r'[+-]?(\d+\.?\d*|\.\d+)', t) and not re.fullmatch(r'-?(0|[1-9]\d*)', t) else json.loads(t)
    except ValueError:
        return t


def _child(d, key: str, path: str, new: bool = False):
    """-> the key or index under which ``key`` is found in ``d``."""
    if isinstance(d, list):
        i = int(key) if key.isdigit() else next((i for i, x in enumerate(d) if isinstance(x, dict) and key in (x.get(n) for n in NAMES)), -1)
        if 0 <= i < len(d):
            return i
        there = [next((str(x[n]) for n in NAMES if n in x), str(i)) if isinstance(x, dict) else str(i) for i, x in enumerate(d)]
    elif isinstance(d, dict):
        if key in d or new:
            return key
        there = [k for k in d if k != 'help']
    else:
        raise ValueError(f'{path}: {key!r} is asked of a plain value ({d!r})')
    raise ValueError(f"{path}: there is no {key!r} here, only {', '.join(there) or 'nothing'}" + (' (write + before the path to add it)' if isinstance(d, dict) else ''))


def change(scenario: dict, text: str) -> None:
    """Apply one change to the scenario itself.

    ``players.paladin.attack[0].when=new_box`` sets a value (JSON, or plain text), ``players.*.damage*=1.1`` multiplies, ``respawn.seconds+=10``
    adds.  ``*`` stands for all items of a group.  An unknown name is an error, because a typing error would look like "no effect"; a ``+`` at the start
    allows a new name (``+players.druid.cooldowns.exori=4``)."""
    m = re.fullmatch(r'(\+?)(.+?)(\*=|\+=|=)(.*)', text.strip(), re.S)
    if not m:
        raise ValueError(f'{text!r} is not a change (use path=value, path*=factor or path+=number)')
    new, path, op, value = bool(m[1]), m[2].strip(), m[3], _value(m[4].strip())
    if path.endswith('.') and op == '*=':                            # "players.*=1": the star belongs to the path
        path, op = path + '*', '='
    keys = re.findall(r'[^.\[\]]+', path)
    at = [scenario]
    for i, k in enumerate(keys):
        last, found = i == len(keys) - 1, []
        for d in at:
            if k == '*':
                pairs = [(d, j) for j in (range(len(d)) if isinstance(d, list) else [q for q in d if q != 'help'] if isinstance(d, dict) else [])]
            else:
                j = _child(d, k, path, new)
                if new and isinstance(d, dict) and j not in d and not last:
                    d[j] = {}
                pairs = [(d, j)]
            found += pairs
        if not last:
            at = [d[j] for d, j in found]
    if not found:
        raise ValueError(f'{path}: nothing is found there')
    for d, j in found:
        old = d.get(j) if isinstance(d, dict) else d[j]
        is_number = [isinstance(v, (int, float)) and not isinstance(v, bool) for v in (old, value)]
        if op != '=' and not all(is_number) or is_number[0] and isinstance(value, str):
            raise ValueError(f'{path}{op}{value}: there is {old!r}, so this must be a number')
        d[j] = deepcopy(value) if op == '=' else old * value if op == '*=' else old + value


def changed(scenario: dict, sets: str | Iterable[str]) -> dict:
    """A copy of the scenario with the changes."""
    out = deepcopy(scenario)
    for s in [sets] if isinstance(sets, str) else sets:
        change(out, s)
    _tidy(scenario, out)
    return out


def _tidy(old: dict, new: dict) -> None:
    """The own cooldown of a spell that the changes took out of the lists goes with it: with it the scenario would be wrong, and no such spell could be exchanged."""
    group = lambda s: {n: p for n, p in q.items() if isinstance(p, dict)} if isinstance(q := s.get('players'), dict) else {}
    lists = lambda p: {q.get('spell') for k in ('attack', 'heal') if isinstance(p.get(k), list) for q in p[k] if isinstance(q, dict)} | {p.get('auto')}
    for n, p in group(new).items():
        before = group(old).get(n, {})
        own, mine = before.get('cooldowns'), p.get('cooldowns')
        if isinstance(own, dict) and isinstance(mine, dict):
            for w in (lists(before) - lists(p)) & own.keys() & mine.keys():
                if mine[w] == own[w]:                                # a cooldown that was changed too is a contradiction, and stays an error
                    del mine[w]


# --- runs ------------------------------------------------------------------------------------------------------------------------------------------

def low_priority() -> None:
    try:
        if os.name == 'nt':
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
        else:
            os.nice(5)
    except (OSError, AttributeError):
        pass


@contextmanager
def _deaf() -> Iterator[None]:
    """Processes that start in here never hear Ctrl+C: this process ends them, and nobody sees their tracebacks.  They inherit it from this one."""
    if os.name == 'nt':
        import ctypes
        ignore = ctypes.windll.kernel32.SetConsoleCtrlHandler
        ignore(None, True)
        try:
            yield
        finally:
            ignore(None, False)
    elif threading.current_thread() is threading.main_thread():
        old = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            yield
        finally:
            signal.signal(signal.SIGINT, old)
    else:
        yield


def flat(metrics: Mapping, before: str = '') -> dict[str, float]:
    """Metrics in groups -> one level with names like ``damage.druid``.  Text and values that were not measured (None, NaN) are left out."""
    out = {}
    for k, v in metrics.items():
        if isinstance(v, Mapping):
            out.update(flat(v, f'{before}{k}.'))
        elif not isinstance(v, (str, bytes, list, tuple, type(None))) and isfinite(float(v)):
            out[f'{before}{k}'] = float(v)
    return out


def _one(run: Callable, scenario: dict, seed: int, minutes: float) -> dict:
    try:
        return {'metrics': flat(run(scenario, seed, minutes).metrics)}
    except Exception as e:                                           # one broken seed must not lose the others; it is reported
        return {'error': f'{type(e).__name__}: {e}'}


_work: tuple = ()


def _begin(*work) -> None:
    """Start of a worker process.  It gets the scenarios once: a job of 20 KB would still be on its way through the full pipe when Ctrl+C ends the workers, and that prints a traceback."""
    global _work
    _work = work
    low_priority()


def _job(name: str, seed: int) -> dict:
    run, scenarios, minutes = _work
    return _one(run, deepcopy(scenarios[name]), seed, minutes)


def run_all(run: Callable, scenarios: dict[str, dict], seeds: Iterable[int], minutes: float, j: int = 2,
            say: Callable[[str], None] | None = None) -> dict[str, dict[int, dict]]:
    """Every scenario on every seed -> {name: {seed: {'metrics': ...} or {'error': ...}}}.  The result does not depend on ``j``.  Ctrl+C ends all runs at once."""
    jobs = [(name, s) for s in seeds for name in scenarios]
    out: dict[str, dict[int, dict]] = {name: {} for name in scenarios}

    def done(name, s, r, k):
        out[name][s] = r
        if say:
            say(f'{k}/{len(jobs)} runs' + (f": {name}, seed {s} failed ({r['error']})" if 'error' in r else ''))

    if j <= 1:
        for k, (name, s) in enumerate(jobs, 1):
            done(name, s, _one(run, deepcopy(scenarios[name]), s, minutes), k)
    else:
        others = active_children()
        with ProcessPoolExecutor(min(j, len(jobs)), get_context('spawn'), _begin, (run, scenarios, minutes)) as pool:
            try:
                with _deaf():
                    waiting = {pool.submit(_job, name, s): (name, s) for name, s in jobs}
                left, k = set(waiting), 0
                while left:                                          # short waits: Windows shows Ctrl+C only between two of them
                    ended, left = wait(left, .2, FIRST_COMPLETED)
                    for k, f in enumerate(ended, k + 1):
                        done(*waiting[f], f.result(), k)
            except BaseException:
                ours = [p for p in active_children() if p not in others]
                for p in ours:                                       # without this the runs that began would first go on to their end
                    p.terminate()
                for p in ours:                                       # the pool writes to processes that still live, and shows a traceback when one of them ends in that moment
                    p.join(5)
                pool.shutdown(wait=False, cancel_futures=True)
                raise
    return {name: dict(sorted(r.items())) for name, r in out.items()}


def rows(base: dict[int, dict], new: dict[int, dict], metrics: Iterable[str] | None = None, boot: int = 10000) -> list[dict]:
    """The paired comparison of every metric, or of those that fit one of the patterns (``kills_per_h``, ``paladin.*``).

    A seed counts only when it has the metric in both variants."""
    A, B = [{s: r.get('metrics', {}) for s, r in R.items()} for R in (base, new)]
    names = list(dict.fromkeys(k for R in (A, B) for m in R.values() for k in m))
    if metrics is not None:
        metrics = list(metrics)
        if unknown := [q for q in metrics if not any(fnmatchcase(k, q) for k in names)]:
            raise ValueError(f"no run has the metric {', '.join(unknown)}; there are: {', '.join(sorted(names))}")
        names = [k for q in metrics for k in names if fnmatchcase(k, q)]
        names = list(dict.fromkeys(names))
    seeds = [s for s in A if s in B]
    return [{'metric': k, **paired([A[s].get(k, float('nan')) for s in seeds], [B[s].get(k, float('nan')) for s in seeds], boot=boot)} for k in names]


def _must_work(name: str, runs: dict[int, dict]) -> None:
    if all('error' in r for r in runs.values()):
        raise RuntimeError(f"every run of {name} failed, first: {next(iter(runs.values()))['error']}")


def _failed(runs: dict[str, dict[int, dict]]) -> list[dict]:
    return [{'variant': name, 'seed': s, 'error': r['error']} for name, R in runs.items() for s, r in R.items() if 'error' in r]


def compare(run: Callable, scenario: dict, sets: str | Iterable[str], seeds: int | str | Iterable[int] = 20, minutes: float = 30., j: int = 2,
            metrics: Iterable[str] | None = None, say: Callable[[str], None] | None = None) -> dict:
    """The scenario against the same scenario with the changes ``sets``, on the same seeds.  The text shows the asked ``metrics``, or those of the
    whole party; the result has the values of every run."""
    sets, seeds = [sets] if isinstance(sets, str) else list(sets), seed_list(seeds)
    new = changed(scenario, sets)
    if new == scenario:
        raise ValueError('the change leaves the scenario as it is' if sets else 'no change given')
    R = run_all(run, {'base': scenario, 'new': new}, seeds, minutes, j, say)
    _must_work('the base', R['base']), _must_work('the variant', R['new'])
    return {'sets': sets, 'seeds': seeds, 'minutes': minutes, 'all': metrics is not None, 'rows': rows(R['base'], R['new'], metrics),
            'failed': _failed(R), 'runs': R}


def sweep(run: Callable, scenario: dict, path: str, values: Iterable, metric: str, seeds: int | str | Iterable[int] = 12,
          proof: int | str | Iterable[int] | None = None, minutes: float = 30., j: int = 2, least: bool = False, say: Callable[[str], None] | None = None) -> dict:
    """Try several values of one setting on the search seeds, then run the best one again on NEW seeds.

    The best of many values had luck as well, so its result in the search is too good on average; only the proof runs tell what it is worth.
    ``proof``: seeds, or how many from 1001 on (default: as many as in the search).  ``path`` may end with ``*`` or ``+`` to multiply or add.
    ``least``: the lowest value of the metric is the best one."""
    seeds = seed_list(seeds)
    count = len(seeds) if proof is None else int(proof) if isinstance(proof, int) or isinstance(proof, str) and proof.strip().isdigit() else None
    first = max(PROOF, max(seeds) + 1)
    proof = seed_list(proof) if count is None else seed_list(range(first, first + count))
    if both := set(seeds) & set(proof):
        raise ValueError(f'the proof needs new seeds; {min(both)} was already used in the search')
    arms = {v: changed(scenario, f'{path}={v}') for v in (v if isinstance(v, str) else json.dumps(v) for v in values)}
    same = [v for v, s in arms.items() if s == scenario]
    arms = {v: s for v, s in arms.items() if v not in same}
    if not arms:
        raise ValueError('no value differs from the base')
    R = run_all(run, {'base': scenario, **arms}, seeds, minutes, j, say)
    _must_work('the base', R['base'])
    if all('error' in r for v in arms for r in R[v].values()):
        _must_work('all values', R[next(iter(arms))])
    found = [{'value': v, **rows(R['base'], R[v], [metric])[0]} for v in arms]
    good = [t for t in found if t['diff'] is not None and (t['diff'] < 0 if least else t['diff'] > 0)]
    best = (min if least else max)(good, key=lambda t: t['diff']) if good else None
    out = {'path': path, 'metric': metric, 'least': least, 'minutes': minutes, 'seeds': seeds, 'proof_seeds': proof, 'same_as_base': same, 'search': found,
           'best': best and best['value'], 'proof': None, 'proof_rows': None, 'failed': _failed(R)}
    if best:
        P = run_all(run, {'base': scenario, best['value']: arms[best['value']]}, proof, minutes, j, say)
        out['proof_rows'] = rows(P['base'], P[best['value']])
        out['proof'] = next((r for r in out['proof_rows'] if r['metric'] == metric), None)
        out['failed'] += _failed(P)
    return out


# --- text -----------------------------------------------------------------------------------------------------------------------------------------

def number(v: float | None) -> str:
    return '-' if v is None else f'{v:,.0f}' if abs(v) >= 100 or v == int(v) else f'{v:.1f}' if abs(v) >= 10 else f'{v:.3g}'


def _cells(r: dict) -> list[str]:
    """change, range, up/down/same, sign test, verdict"""
    if r['verdict'] == 'equal':
        c, g, sees = '0', '-', ''
    elif r['pct_low'] is not None:
        c, g, sees = f"{r['pct']:+.1f} %", f"{r['pct_low']:+.1f} to {r['pct_high']:+.1f} %", f"{r['sees_pct']:.1f} %"
    else:                                                            # the base is zero in some draws: a percentage means nothing there
        s = lambda v: '-' if v is None else ('+' if v > 0 else '') + number(v)
        c, g, sees = s(r['diff']), f"{s(r['low'])} to {s(r['high'])}" if r['low'] is not None else '-', number(r['sees'])
    v = {'up': 'higher', 'down': 'lower', 'equal': 'equal in every seed', 'open': f'no effect shown (these runs would probably find {sees} or more)',
         'too few': f'fewer than {FEW} pairs: no conclusion', 'not measured': 'not measured'}[r['verdict']]
    return [c, g, f"{r['up']}/{r['down']}/{r['same']}", f"{r['p']:.3f}", v]


def table(head: list[str], body: list[list[str]]) -> str:
    w = [max(len(r[i]) for r in [head, *body]) for i in range(len(head))]
    last = len(head) - 1
    return '\n'.join('  '.join(c if i == last else c.ljust(w[i]) if i == 0 else c.rjust(w[i]) for i, c in enumerate(r)).rstrip() for r in [head, *body])


def _seeds(s: list[int]) -> str:
    return f'{s[0]}-{s[-1]}' if len(s) > 1 and s == list(range(s[0], s[-1] + 1)) else ', '.join(map(str, s))


def _fails(failed: list[dict]) -> list[str]:
    f = failed[0] if failed else {}
    return [f"failed runs (their pairs are left out): {len(failed)}, first: {f['variant']}, seed {f['seed']}: {f['error']}"] if failed else []


def _shown(rows: list[dict], everything: bool) -> list[dict]:
    """Metrics of single players and spells have a dot in their name and are many, so the text only counts them."""
    return [q for q in rows if everything or '.' not in q['metric']] or rows


def _metrics(rows: list[dict], everything: bool) -> list[str]:
    show = _shown(rows, everything)
    more = [f'(metrics of single players and spells that are not shown: {len(rows) - len(show)})'] if len(show) < len(rows) else []
    return [table(['metric', 'pairs', 'base', 'new', *HEAD], [[q['metric'], str(q['n']), number(q['base']), number(q['new']), *_cells(q)] for q in show]), *more]


HEAD = ['change', '95 % range', 'up/down/same', 'sign test p', 'result']


def compare_text(r: dict) -> str:
    L = [f"change: {', '.join(r['sets'])}",
         f"{len(r['seeds'])} pairs of runs (seeds {_seeds(r['seeds'])}), {r['minutes']:g} min each, same start for both", '',
         *_metrics(r['rows'], r['all']), *_fails(r['failed'])]
    k = sum(q['verdict'] in ('up', 'down', 'open') for q in _shown(r['rows'], r['all']))
    if k > 5:
        L += ['', f'This table has {k} ranges. A range misses the true value about once in 20, so about {number(round(k / 20, 1))} of them are wrong by luck.']
    return '\n'.join(L)


def sweep_text(r: dict) -> str:
    L = [f"search: {r['path']}, best = {'lowest' if r['least'] else 'highest'} {r['metric']}, seeds {_seeds(r['seeds'])}, {r['minutes']:g} min each", '',
         table(['value', 'pairs', 'base', 'new', *HEAD],
               [[t['value'], str(t['n']), number(t['base']), number(t['new']), *_cells(t)] for t in r['search']])]
    if r['same_as_base']:
        L.append(f"the base already has {', '.join(r['same_as_base'])}")
    if not r['best']:
        return '\n'.join([*L, '', 'No value was better than the base, so there is nothing to prove.', *_fails(r['failed'])])
    p, s = r['proof'], next(t for t in r['search'] if t['value'] == r['best'])
    show = r['proof_rows'] if '.' not in r['metric'] else sorted(r['proof_rows'], key=lambda q: q['metric'] != r['metric'])
    L += ['', f"proof of {r['best']} on new seeds {_seeds(r['proof_seeds'])}:", '', *_metrics(show, False)]
    if p:
        L += ['', f"{r['metric']}: {_cells(s)[0]} in the search, {_cells(p)[0]} in the proof."]
        L += [f"Trust the second number: the first one is the best of {len(r['search'])} tries."] if len(r['search']) > 1 else []
    return '\n'.join([*L, *_fails(r['failed'])])
