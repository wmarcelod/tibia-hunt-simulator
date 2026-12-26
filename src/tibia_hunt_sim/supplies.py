"""How much to bring, when to leave, and at which mana an expensive full restore pays: from laps that were really played.

``plan``: the use of each lap gives a bad case, a use that 9 of 10 further laps stay below.  Stock, leaving and the item that ends first follow from it.
``threshold``: plays a recorded mana curve again with another rule for the restore.  The damage stays as it was recorded, so it says nothing about deaths.

The input is a CSV that a person writes, or files of tibia-vod-reader.  Nothing here uses the simulator; ``hunt-sim export`` makes files to try it."""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from bisect import bisect_left, bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import groupby
from math import ceil, floor, inf, isfinite, nan, sqrt
from pathlib import Path

import numpy as np

from .experiment import number, table
from .stats import t_point

LEAST = 3                                                            # laps that a bad case needs
SURE = .5                                                            # records with a lower confidence are not used
EVERY, LONG, FAR, BACK, APART = 5., 60., 25, 3, 8                    # laps: s between places to try, shortest lap, tiles away, tiles at the return, tiles for a direction
SMALL = 10                                                           # a hunt with fewer tiles from side to side has no laps
MOST = 12                                                            # a number that falls by more in one picture was read wrong, or the item was moved
APART_S = 3.                                                         # two uses that are more s apart are read one by one, if the number can be read
QUIET = 10.                                                          # s that a number can always be silent without a doubt that it is readable
SEEN = .9                                                            # share of a lap that must be in the video
HOLE = 5.                                                            # s without mana: the replay does not add or take potions there
BANDS = (*range(0, 100, 5), 101)                                     # mana in %: how fast somebody drinks is measured in each
SAMPLE = 60.                                                         # s that a band needs
LIMITS = (15, 20, 25, 30, 35, 40, 50, 60)                            # % of the mana at which the restore is tried
HARDER = 1.25                                                        # the best limit is tried again with losses so many times as large
TESTED = ('Tested with two invented players, 160 hunts of one hour, for exactly this case (potions known, floor 10 %, a restore to full mana, no prices): this number was '
          'within 10 points of the truth in 114 of 158, up to 20 too high and 21 too low. The lowest mana in the row of the advised limit was within 5 points in 137 of '
          '158, up to 19 too high and 13 too low. A hint, not a promise.')      # python tests/test_supplies.py repeats it; two hunts of the 160 got no advice
GUESS = .03                                                          # a rule that spends more of the time in bands without a measurement is not recommended


# --- one lap and many laps -------------------------------------------------------------------------------------------------------------------------

_t = lru_cache(maxsize=1000)(t_point)                                # the same few points are asked again and again


def _weights(n: int, half_life: float | None) -> np.ndarray:
    return np.ones(n) if not half_life else .5 ** (np.arange(n)[::-1] / half_life)


def bad_case(used: Sequence[float], level: float = .9, half_life: float | None = None, laps: int = 1) -> float | None:
    """A use that the next lap stays below in ``level`` of the cases; None with fewer than 3 laps.

    The larger one of two bounds: the smallest measured value that ``level`` of the laps do not exceed, and the one-sided prediction limit
    mean + t * sd * sqrt(1 + 1/n), which knows that few laps measure the spread badly.  ``half_life``: a lap counts half when so many newer ones exist.
    ``laps`` > 1: the same limit for the SUM of so many laps, if they have nothing to do with each other.

    Tested with seven kinds of invented laps, 3 to 40 laps, level 0.9, 2,000 draws each: the next lap stayed below the bad case in 83 to 98 %.  The sum of 10
    laps stayed below in 80 to 91 % when the use is even or a little uneven, and in 54 to 88 % when it is very uneven (used in one lap of five, one lap of ten
    costs four times as much, a spread larger than the mean).  Other levels and ``half_life`` were not tested."""
    x = np.asarray(used, float)
    if len(x) < LEAST:
        return None
    w = _weights(len(x), half_life)
    w = w / w.sum()
    n = 1 / float((w * w).sum())                                     # laps that the weights are worth
    mean = float(w @ x)
    sd = sqrt(float(w @ (x - mean) ** 2) * n / (n - 1)) if n > 1 else 0.
    limit = laps * mean + _t(level, max(1, floor(n - 1 + 1e-9))) * sd * sqrt(laps + laps * laps / n)
    if laps > 1:
        return limit
    k = np.argsort(x, kind='stable')
    return max(limit, float(x[k][min(len(x) - 1, int(np.searchsorted(np.cumsum(w[k]), level - 1e-9)))]))


def _way(rows: Sequence[Mapping[str, float]], item: str, level: float) -> tuple[float, float, int]:
    """(mean, bad case, n) of the way to or from the cave.  It happens once per hunt, so there are few values: with 1 or 2 the largest one is all we know."""
    v = [r[item] for r in rows if r.get(item) is not None]
    return (0., 0., 0) if not v else (float(np.mean(v)), max(v) if len(v) < LEAST else bad_case(v, level), len(v))


def plan(laps: Sequence[Mapping[str, float]], want: int = 10, stock: Mapping[str, float] | None = None, keep: Mapping[str, float] | None = None,
         way_in: Sequence[Mapping[str, float]] = (), way_back: Sequence[Mapping[str, float]] = (), level: float = .9, half_life: float | None = None) -> dict:
    """What to bring for ``want`` laps and when to leave.  ``laps``: {item: used} of each lap, the oldest first; an item that is not in a lap was not
    measured there (0 = nothing was used).  ``stock``: what you have, ``keep``: what must be left at the end.

    items.NAME: ``n`` laps, ``mean``, ``bad`` (one lap), ``most``; ``way_in``, ``way_back`` (bad cases); ``leave_below``: leave when a lap ends with less
    than this, it covers one more bad lap, the way back and ``keep``; ``bring_low`` and ``bring``: for all laps, the first if the laps have nothing to do
    with each other, the second if every lap is a bad one (a bad evening stays bad); ``laps_bad`` and ``laps_mean``: laps that ``stock`` is enough for.
    ``first``: the item that ends first when every lap is bad, ``first_mean`` with mean laps.  ``notes``: what a person must know to use the numbers."""
    if want < 1 or not .5 <= level < 1:
        raise ValueError('the number of laps must be 1 or more, and the level from 50 to below 100 %')
    if half_life is not None and half_life <= 0:
        raise ValueError('half_life must be above 0')
    if not any(laps):
        raise ValueError('there are no laps with a use')
    if any(v is not None and not 0 <= v < inf for r in (*laps, *way_in, *way_back) for v in r.values()):
        raise ValueError('a use must be 0 or more')
    stock, keep, out = dict(stock or {}), dict(keep or {}), {}
    for item in dict.fromkeys(k for r in laps for k in r):
        x = [r[item] for r in laps if r.get(item) is not None]
        q = dict(n=len(x), mean=float(np.mean(x)) if x else None, bad=bad_case(x, level, half_life), most=max(x, default=None))
        (in_mean, in_bad, q['n_in']), (back_mean, back_bad, q['n_back']) = _way(way_in, item, level), _way(way_back, item, level)
        q |= dict(way_in=in_bad, way_back=back_bad, keep=keep.get(item, 0), stock=stock.get(item),
                  **dict.fromkeys(('leave_below', 'bring_low', 'bring', 'laps_bad', 'laps_mean')))
        if q['bad'] is not None:
            rest = back_bad + q['keep']
            q['leave_below'], q['bring'] = _up(q['bad'] + rest), _up(in_bad + want * q['bad'] + rest)
            q['bring_low'] = min(q['bring'], _up(in_bad + bad_case(x, level, half_life, want) + rest))
            if q['stock'] is not None and q['bad'] > 0:
                q['laps_bad'] = max(0, floor((q['stock'] - in_bad - rest) / q['bad'] + 1e-9))
                q['laps_mean'] = max(0, floor((q['stock'] - in_mean - back_mean - q['keep']) / q['mean'] + 1e-9))
        out[item] = q
    if unknown := [k for k in (*stock, *keep) if k not in out]:
        raise ValueError(f"no lap has the item {unknown[0]!r}. There are: {', '.join(out)}")
    least = lambda k: min((n for n in out if out[n][k] is not None), key=lambda n: out[n][k], default=None)
    r = dict(laps=len(laps), want=want, level=level, half_life=half_life, items=out, first=least('laps_bad'), first_mean=least('laps_mean'), check=None)
    if r['first']:
        r['check'] = play(laps, {k: q['stock'] for k, q in out.items() if q['stock'] is not None and q['bad'] is not None}, r, way_in, way_back)
    r['notes'] = _plan_remarks(r)
    return r


def _up(v: float) -> int:
    return ceil(v - 1e-9)


def play(laps: Sequence[Mapping[str, float]], stock: Mapping[str, float], p: dict, way_in: Sequence[Mapping[str, float]] = (),
         way_back: Sequence[Mapping[str, float]] = (), hunts: int = 5000, seed: int = 0) -> dict | None:
    """Many hunts from the measured laps in random order: how many laps, and in how many hunts an item is used up before the end.  ``plan``: leave by
    ``leave_below``.  ``mean``: leave when one more mean lap and the mean way back do not fit.  None when fewer than 3 laps have all these items."""
    items = list(stock)
    X = np.array([[r[k] for k in items] for r in laps if all(r.get(k) is not None for k in items)], float)
    if len(X) < LEAST:
        return None
    ways = [np.array([[r.get(k) or 0 for k in items] for r in rows] or [[0] * len(items)], float) for rows in (way_in, way_back)]
    have, r, out = np.array([stock[k] for k in items], float), np.random.default_rng(seed), dict(hunts=hunts, laps_used=len(X))
    keep = np.array([p['items'][k]['keep'] for k in items], float)
    rules = {'plan': np.array([p['items'][k]['leave_below'] for k in items], float), 'mean': X.mean(0) + ways[1].mean(0) + keep}
    if not (X.mean(0) > 0).any():
        return None
    first, last = (w[r.integers(len(w), size=hunts)] for w in ways)
    order = r.integers(len(X), size=(hunts, 1000))
    for name, limit in rules.items():
        left, done, on = have - first, np.zeros(hunts), np.ones(hunts, bool)
        for k in range(order.shape[1]):
            on &= (left >= limit).all(1)
            if not on.any():
                break
            left = left - X[order[:, k]] * on[:, None]
            done += on
        out[name] = dict(laps=float(done.mean()), used_up=float(((left - last) < 0).any(1).mean()))
    return out


# --- input -----------------------------------------------------------------------------------------------------------------------------------------

@dataclass
class Use:
    """The laps of some files.  A value None is "not measured".  ``way_in`` and ``way_back`` only from a CSV: a video does not say where the hunt begins.
    ``times``: file, begin and end (s) of each lap that came from a reading."""
    laps: list[dict] = field(default_factory=list)
    way_in: list[dict] = field(default_factory=list)
    way_back: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    times: list[tuple[str, float, float]] = field(default_factory=list)


def _text(path: str) -> str:
    """The text of a table: UTF-8, the UTF-16 of "Unicode text", or the old Windows letters that Excel writes for "CSV"."""
    raw = Path(path).read_bytes()
    if raw[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return raw.decode('utf-16', 'replace')
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        return raw.decode('cp1252', 'replace')


def _csv(path: str, need: tuple[str, ...]) -> list[dict]:
    """Rows of a CSV with a head line; comma, semicolon or tab between the columns, and with the last two also 3,5 for 3.5.  Empty cells are None."""
    t = _text(path)
    head = t.split('\n', 1)[0]
    sep = max(';\t,', key=head.count)
    rows = [{(k or '').strip().lower(): (v or '').strip() for k, v in r.items() if not isinstance(v, list)} for r in csv.DictReader(t.splitlines(), delimiter=sep)]
    if missing := [k for k in need if k not in [h.strip().strip('"').lower() for h in head.split(sep)]]:
        raise ValueError(f"{path}: the first line must name the columns {', '.join(need)} ({missing[0]!r} is not there)")
    for i, r in enumerate(rows):
        for k in ('t', 'used', 'mana', 'potions', 'restore'):
            if k in r:
                try:
                    r[k] = _finite(r[k].replace(',', '.') if sep != ',' else r[k]) if r[k] else None
                except ValueError:
                    raise ValueError(f'{path}: line {i + 2}: {r[k]!r} is not a number') from None
    return rows


def _finite(t: str) -> float:
    if not isfinite(v := float(t)):
        raise ValueError(f'{t!r} is not a number that can be used')
    return v


def read_csv(path: str) -> Use:
    """Columns lap, item, used and, for more than one hunt, hunt.  ``lap``: any name or number, the oldest first; ``in`` and ``back`` are the ways.
    An empty ``used`` or a missing line is "not measured"; nothing used is 0."""
    laps: dict[tuple, dict] = {}
    for r in _csv(path, ('lap', 'item', 'used')):
        if r['item'] and r['used'] is not None:
            q = laps.setdefault((r.get('hunt', ''), r['lap'].lower()), {})
            q[r['item'].lower()] = q.get(r['item'].lower(), 0) + r['used']
    get = lambda *names: [q for (_, k), q in laps.items() if k in names]
    return Use([q for (_, k), q in laps.items() if k not in ('in', 'back')], get('in'), get('back'))


def _records(path: str) -> list[dict]:
    """The records of a reading.  Types and fields that are not known here do no harm.  A last line that is cut off is left out: the reader was stopped."""
    rows = []
    lines = Path(path).read_text('utf-8-sig', 'replace').splitlines()
    for i, line in enumerate(lines):
        if line.strip():
            try:
                r = json.loads(line)
                r['type'], r['t'] = r['type'], _finite(r['t'])
            except (ValueError, KeyError, TypeError):
                if rows and i == len(lines) - 1:
                    break
                raise ValueError(f'{path}: line {i + 1} is not a record of tibia-vod-reader') from None
            rows.append(r)
    return rows


def _sure(q: Mapping, key: str = 'conf') -> bool:
    v = q.get(key, q.get('conf'))
    return v is None or v >= SURE


# --- laps of a reading

def _place(rows: list[dict]) -> list[tuple[np.ndarray, np.ndarray]]:
    """Own place in each picture: times, and x, y, floor.  From the map when most pictures have it.  Else from the movement of the picture, and then one
    piece for each layout of the video and between two cuts: this count starts again at 0 there."""
    F = [r for r in rows if r['type'] == 'frame']
    at = [(r['t'], q['x'], q['y'], q.get('z') or 0) for r in F if (q := r.get('position')) and q.get('x') is not None and q.get('y') is not None and _sure(q)]
    new: list[float] = []
    if len(at) < .5 * len(F):
        at = [(r['t'], q['x'], q['y'], 0) for r in F if (q := r.get('track')) and q.get('x') is not None and q.get('y') is not None]
        new = sorted(r['t'] for r in rows if r['type'] in ('layout', 'cut'))
    a, out = np.array(at, float).reshape(-1, 4), []
    for p in np.split(a, np.searchsorted(a[:, 0], new)) if new else [a]:
        if len(p) > 2:                                               # one picture far from both neighbours, which fit together: read wrong
            d = lambda u, v: np.abs(u[:, 1:3] - v[:, 1:3]).max(1)
            p = p[~np.r_[False, (d(p[1:-1], p[:-2]) > APART) & (d(p[1:-1], p[2:]) > APART) & (d(p[:-2], p[2:]) <= APART), False]]
        if len(p) > 1:
            out.append((p[:, 0], p[:, 1:]))
    return out


def _headings(P: np.ndarray, size: int = 64) -> np.ndarray:
    """Direction to the first later place that is 8 tiles away, NaN when there is none.  Whole blocks that stay near are skipped at once."""
    X, out = P[:, :2], np.full((len(P), 2), np.nan)
    begin = np.arange(0, len(P), size)
    low, high = np.minimum.reduceat(X, begin), np.maximum.reduceat(X, begin)
    for i, x in enumerate(X):
        if i and (x == X[i - 1]).all():
            out[i] = out[i - 1]
            continue
        b = i // size + 1
        d = X[i:b * size] - x
        k = int(np.argmax(far := np.abs(d).max(1) >= APART))
        if not far[k]:
            away = (np.maximum(high[b:] - x, x - low[b:]) >= APART).any(1)
            if not away.any():
                continue
            b += int(np.argmax(away))
            d = X[b * size:(b + 1) * size] - x
            k = int(np.argmax(np.abs(d).max(1) >= APART))
        out[i] = d[k] / np.hypot(*d[k])
    return out


def _arrivals(t: np.ndarray, P: np.ndarray, H: np.ndarray, i: int, far: float, back: float = BACK) -> np.ndarray:
    """Times at which the character comes to place ``i`` in the same direction, each after he was ``far`` tiles away."""
    d = np.abs(P[:, :2] - P[i, :2]).max(1)
    here = (d <= back) & (P[:, 2] == P[i, 2]) & (H @ H[i] > .5)
    e = np.flatnonzero(here | (d >= far))
    return t[e[here[e] & ~np.r_[False, here[e][:-1]]]]


def _way_places(t: np.ndarray, P: np.ndarray, a: float, b: float) -> np.ndarray:
    """Some places of the way from ``a`` to ``b``, 8 tiles apart (indices)."""
    out: list[int] = []
    for i in range(*np.searchsorted(t, (a, b))):
        if not out or np.abs(P[i, :2] - P[out[-1], :2]).max() >= APART or P[i, 2] != P[out[-1], 2]:
            out.append(i)
    return np.array(out, int)


def rounds(t: np.ndarray, P: np.ndarray, vague: Sequence[tuple[float, float]] = ()) -> tuple[list[tuple[float, float]], dict]:
    """Laps as (start, end), and what was seen: ``wide`` (tiles from one side of the hunt to the other), ``long`` (laps that last more than 40 % longer than
    the usual one: they count), ``short`` (left out: he came back early), ``missed`` (left out: two or more laps, he did not pass the place in between) and
    ``loops`` (returns that make one lap, when the way changes between loops through one corridor).

    Any place of the route can be the start.  The one is taken where the character comes by most regularly: within 3 tiles, in the same direction, after he
    was 25 tiles away (less in a small hunt).  ``vague``: times in which a number is not known well (a row of potions in a fight); a start there is worth less."""
    wide = float((np.percentile(P[:, :2], 99, axis=0) - np.percentile(P[:, :2], 1, axis=0)).max())
    seen = dict(wide=wide, long=[], short=0, missed=0, loops=1)
    if wide < SMALL:
        return [], seen
    far, H = min(FAR, max(BACK + 5, .6 * wide)), _headings(P)
    G, tried, last, best, D, a = np.nan_to_num(H), set(), -inf, 0., np.zeros(0), np.zeros(0)
    for i in range(len(t)):
        if t[i] - last < EVERY or np.isnan(H[i, 0]):
            continue
        key = *(P[i, :2] // 4), P[i, 2], round(float(np.arctan2(*H[i])) / .8)
        if key in tried:                                             # the same place in an earlier lap
            continue
        tried.add(key)
        last, q = t[i], _arrivals(t, P, G, i, far)
        q = q[np.r_[True, np.diff(q) >= LONG]] if len(q) else q
        if len(q) < 2:
            continue
        d = np.diff(q)
        good = np.abs(d - np.median(d)) <= .4 * np.median(d)
        score = float(d[good].sum() * (1 - d[good].std() / d[good].mean())) if good.any() else 0.
        score *= 1 - .5 * float(np.mean([any(a < x < b for a, b in vague) for x in q]))
        if score > best + 1e-9:
            best, D, a = score, d, q
    if not len(D):
        return [], seen
    usual = float(np.median(D[np.abs(D - np.median(D)) <= .4 * np.median(D)]))
    k = int(np.argmin(np.abs(D - usual)))
    passes = [_arrivals(t, P, G, i, far, min(APART, far - 5)) for i in _way_places(t, P, a[k], a[k + 1]) if not np.isnan(H[i, 0])]
    laps = []
    for x, y in zip(a, a[1:]):
        if y - x < .6 * usual:
            seen['short'] += 1
        elif y - x > 1.4 * usual and np.median([((p >= x) & (p < y)).sum() for p in passes]) >= 1.5:
            seen['missed'] += 1
        else:
            laps.append((float(x), float(y)))
    laps, seen['loops'] = _loops(t, P, laps)
    if laps:
        usual = float(np.median([y - x for x, y in laps]))
        seen['long'] = [(x, y) for x, y in laps if y - x > 1.4 * usual]
    return laps, seen


def _loops(t: np.ndarray, P: np.ndarray, laps: list[tuple[float, float]]) -> tuple[list[tuple[float, float]], int]:
    """Two (or three, four) different loops through one corridor are one lap.  They are seen by the way: the next return took another one, the return after it
    the same one again."""
    W = [P[_way_places(t, P, a, b)] for a, b in laps]
    alone = lambda p, q: float(np.mean([(np.abs(q - x).max(1) > APART).all() for x in p]))           # share of a way that is not near the other way
    other = lambda k: float(np.median([max(alone(p, q), alone(q, p)) for p, q in zip(W, W[k:])]))
    if len(laps) < 4 or (first := other(1)) < .25:
        return laps, 1
    k = next((k for k in (2, 3, 4) if len(laps) >= 2 * k and other(k) <= min(.15, .5 * first)), 1)
    out, i = [], 0
    while i + k <= len(laps):
        if all(laps[j][1] == laps[j + 1][0] for j in range(i, i + k - 1)):
            out.append((laps[i][0], laps[i + k - 1][1]))
            i += k
        else:
            i += 1
    return out, k


# --- use of a reading

@dataclass
class Count:
    """What one row of numbers says about the use of an item: a place on the screen (``1/4`` is slot 4 of bar 1), or the messages "Using one of 95 ...".

    ``gaps``: (from, to, used, hidden): two or more were used at unknown moments of this time, or None: the number says nothing about the use.  ``hidden``: the
    time is longer than this place is ever silent, so it was covered.  Before ``first`` and after ``last`` nobody knows if it was readable; ``rate``: uses per s,
    to judge what a short time there can hide."""
    source: str
    drops: list[tuple[float, float]]
    numbers: list[tuple[float, float]]
    gaps: list[tuple[float, float, float | None, bool]] = field(default_factory=list)
    first: float = -inf
    last: float = inf
    rate: float = 0.
    blank: bool = False                                              # messages without the number that is left: what was not read can not be noticed

    def used(self, a: float, b: float) -> float | None:
        """Used from ``a`` to ``b``; None when it was not readable: silence is not zero."""
        n = float(sum(k for t, k in self.drops if a < t <= b))
        if self.blank:
            return n or None
        if any(k is None and s < b and a < t for s, t, k, _ in self.gaps):
            return None
        doubt = sum(k for s, t, k, _ in self.gaps if k and (s < a < t or s < b < t)) + self.rate * (max(0., self.first - a) + max(0., b - self.last))
        return n if doubt <= max(1, .1 * n) else None


def _steps(changes: list[tuple[float, float, float]], begin: float) -> list[tuple[float, float, float | None]]:
    """(time of the change before, time, used or None) for each change of a number, without single wrong ones.  A number that grows is a refill, and one that
    falls by more than a player can use was moved: both say nothing about the use."""
    V: list[tuple[float, float]] = []
    for t, a, b in changes:
        V += ([] if V and V[-1][1] == a else [(t, a)]) + [(t, b)]
    fit = lambda a, v, b: not (0 <= a - b <= MOST and not b <= v <= a)
    V = [v for i, v in enumerate(V) if not 0 < i < len(V) - 1 or fit(V[i - 1][1], v[1], V[i + 1][1])]
    out, s, n = [], begin, V[0][1]
    for t, G in groupby(V, lambda v: v[0]):
        row = [n, *(v for _, v in G)]
        d = [a - b for a, b in zip(row, row[1:])]
        if any(d):
            out.append((s, t, float(sum(d)) if all(0 <= k <= max(MOST, t - s) for k in d) else None))
        s, n = t, row[-1]
    return out


def _counts(series: dict[tuple[str, str], list[tuple[float, float, float]]], begin: float, cut: Sequence[float] = ()) -> dict[str, Count]:
    """``series``: (group, source) -> changes.  A group is read together: the slots of one bar, or all messages.  So a slot that is silent was readable as long
    as something else in its group changed; how long a group can be silent is its longest pause that did not hide a second use.  ``cut``: times at which the
    layout changed: a place is not known before the first and after the last layout in which it did something."""
    S, out = {k: _steps(sorted(v), begin) for k, v in series.items()}, {}
    for group in dict.fromkeys(g for g, _ in S):
        own = {name: v for (g, name), v in S.items() if g == group}
        E = sorted({t for v in own.values() for _, t, _ in v})
        holes = [(s, t) for v in own.values() for s, t, k in v if k is None or k > 1]
        quiet = max([QUIET, *(b - a for a, b in zip(E, E[1:]) if not any(s < b and a < t for s, t in holes))])

        def reach(t: float, times: Sequence[float]) -> float:        # as far as the group goes on without a longer pause
            for u in times:
                if abs(u - t) > quiet:
                    break
                t = u
            return t
        for name, v in own.items():
            if v:
                a, b = reach(v[0][1], [u for u in E[::-1] if u < v[0][1]]) - quiet, reach(v[-1][1], [u for u in E if u > v[-1][1]]) + quiet
                a, b = max([a, *(c for c in cut if c <= v[0][1])]), min([b, *(c for c in cut if c > v[-1][1])])
                gaps = [(s if t - s > quiet else max(s, t - APART_S * k), t, k, t - s > quiet) for s, t, k in v if (k or 0) > 1 or k is None and t - s > quiet]
                D = [(t, k) for _, t, k in v if k]
                out[name] = Count(name, D, [(t, n) for t, _, n in sorted(series[group, name])], gaps, a, b, sum(k for _, k in D) / (b - a))
    return out


def _same(a: Count, b: Count) -> bool:
    """Do two sources show the same numbers at the same times?  "Using one of 95" is 95 or 94 on the bar."""
    a, b = (a, b) if len(a.numbers) <= len(b.numbers) else (b, a)
    T = [t for t, _ in b.numbers]
    near = sum(any(abs(v - n) <= 1 for _, n in b.numbers[bisect_left(T, t - 1.5):bisect_right(T, t + 1.5)]) for t, v in a.numbers)
    return near >= max(LEAST, .5 * len(a.numbers))


def _together(a: Count, b: Count) -> bool:
    """Were both read at the same time, so that ``_same`` can tell something?"""
    part = lambda p, q: sum(q.numbers[0][0] <= t <= q.numbers[-1][0] for t, _ in p.numbers) >= LEAST
    return bool(a.numbers and b.numbers) and part(a, b) and part(b, a)


PLACE = re.compile(r'(?:(.*):)?(\d+/\d+|worn \w+)( part \d+)?')


def counters(rows: list[dict], names: Mapping[str, str] | None = None, file: str = '') -> tuple[dict[str, list[Count]], dict[str, int], list[str]]:
    """item -> its sources, places that changed too rarely to count (with the number that was used), and notes.

    The reader does not know which item a slot holds: it is called ``1/4`` (bar and slot) or ``worn ring``, with ``FILE:`` before it when ``file`` is given,
    and ``part 2`` behind it when the layout of the video changed and the number does not go on.  ``names`` gives it a better name, by the whole name or by the
    place alone.  Places and messages that show the same numbers at the same times are one item."""
    names, notes = {k.lower(): v.lower() for k, v in (names or {}).items()}, []
    begin, cut = rows[0]['t'] if rows else 0., sorted(r['t'] for r in rows if r['type'] == 'layout')[1:]
    said: dict[tuple[str, str], list] = {}
    blank: dict[str, Count] = {}
    for r in rows:
        if r['type'] == 'use' and r.get('item') and _sure(r):
            item, n = str(r['item']).lower(), r.get('count') or 1
            if r.get('left') is not None:
                said.setdefault(('', item), []).append((r['t'], r['left'] + n, r['left']))
            else:
                blank.setdefault(item, Count(item, [], [], blank=not rows[0].get('simulated'))).drops.append((r['t'], n))
    slots: dict[tuple[str, str], list] = {}
    now: dict[str, tuple[int, str]] = {}                             # place -> layout and name of its last change
    for r in rows:
        if r['type'] == 'amount' and r.get('from') is not None and r.get('to') is not None:
            place, part = f"worn {r['worn']}" if r.get('worn') else f"{r.get('bar')}/{r.get('slot')}", bisect_right(cut, r['t'])
            group, (was, name) = place.split('/')[0].split()[0], now.get(place, (part, place))
            if was != part:
                t, _, n = slots[group, name][-1]
                name = name if 0 <= n - r['from'] <= max(MOST, r['t'] - t) else f'{place} part {part + 1}'
            now[place] = part, name
            slots.setdefault((group, name), []).append((r['t'], r['from'], r['to']))
    out: dict[str, list[Count]] = {}
    for item, c in [*_counts(said, begin).items(), *blank.items()]:
        out.setdefault(item, []).append(c)
    given, rare = set(), {}
    for place, c in sorted(_counts(slots, begin, cut).items(), key=lambda q: -len(q[1].numbers)):
        c.source = f'{file}:{place}' if file else place
        want = next((names[k] for k in (c.source.lower(), f'{file}:{place.split(" part")[0]}'.lower(), place, place.split(' part')[0]) if k in names), None)
        twin = next((k for k, C in out.items() if any(_same(c, q) for q in C)), None)
        if twin is None and want is None and len(c.drops) < LEAST:
            if c.drops:
                rare[c.source] = int(sum(k for _, k in c.drops))
            continue
        if want and twin and twin != want and PLACE.fullmatch(twin):  # the same item in two places, and the second one has the name
            out[want] = out.pop(twin) + out.get(want, [])
            twin = want
        name = twin or want or c.source
        if twin is None and name in out:
            if wrong := next((q for q in out[name] if _together(c, q)), None):
                raise ValueError(f'{c.source} and {wrong.source} have the name {name!r} but show different numbers at the same time: two items. Give them two names')
            given |= {name} if any(q.blank for q in out[name]) else set()
        out.setdefault(name, []).append(c)
    for item in blank:
        if item in given:
            notes.append(f'the messages of {item} do not show how many are left. By your --name the slot is the same item, and counts once')
        elif all(q.blank for q in out[item]):
            notes.append(f'the messages of {item} do not show how many are left, so a use that was not read can not be noticed: the use is at least this, and laps '
                         'without a message are not measured' + (f". If {', '.join(s)} is the same item, give it this name, or it counts twice" if
                                                                 (s := [k for k in out if PLACE.fullmatch(k)]) else ''))
    return out, rare, notes


def _lap_use(C: list[Count], a: float, b: float) -> float | None:
    """The use in one lap, from the first source that could be read in it."""
    return next((n for c in C if (n := c.used(a, b)) is not None), None)


def _groups(cuts) -> list[tuple[float, float]]:
    """Laps from times of the video: 0,100,200 are two laps; more than one list when there is a break between them."""
    L = []
    for c in cuts if len(cuts) and isinstance(cuts[0], (list, tuple)) else [cuts]:
        if len(c) < 2 or not all(isfinite(v) for v in c) or any(b <= a for a, b in zip(c, c[1:])):
            raise ValueError(f"the times of the laps must grow, and there must be two or more: {','.join(f'{v:g}' for v in c)}")
        L += zip(c, c[1:])
    if any(b > c for (_, b), (c, _) in zip(L, L[1:])):
        raise ValueError('the lists of times must follow each other')
    return L


def read_reading(path: str, names: Mapping[str, str] | None = None, cuts: Sequence | None = None, every: float | None = None, file: str = '') -> Use:
    """Laps and their use from a file of tibia-vod-reader.  Laps come from the own place, or from ``cuts`` (times of the video in s, a list of lists when there
    are breaks), or every ``every`` s.  ``file``: goes before the names of slots, when more than one file is read."""
    if cuts is not None and every is not None:
        raise ValueError('give the times of the laps or the length of the pieces, not both')
    if every is not None and not 0 < every < inf:
        raise ValueError('the length of a piece must be above 0')
    rows, name = _records(path), file or Path(path).name
    T = np.array([r['t'] for r in rows if r['type'] == 'frame'])
    if len(T) < 2:
        raise ValueError(f'{path}: there are no pictures (frame records)')
    U, rare, said = counters(rows, names, file)
    out = Use(notes=[f'{name}: {s}.' for s in said])
    if not U:
        raise ValueError(f'{path}: no use of an item was read' + (f" often enough (only {_list_of(rare)})" if rare else '') +
                         '. The numbers on the action bars are only readable in a sharp video (1080p); a CSV works too')
    S = []
    if every is not None:
        L = _groups(np.arange(T[0], T[-1] + 1e-6, every)) if T[-1] - T[0] >= every else []
    elif cuts is not None:
        L = _groups(cuts)
    else:
        vague = [g[:2] for C in U.values() for g in C[0].gaps]
        found = [rounds(*p, vague) for p in _place(rows)]
        L, S = [q for laps, _ in found for q in laps], [s for _, s in found]
    if not L:
        raise ValueError(f'{path}: no lap was found, {_why(S, T[-1] - T[0], every)}. Give the times of the laps with --cuts, or use pieces of 10 minutes with --every 10')
    step = float(np.median(np.diff(T)))
    ok = [(a, b) for a, b in L if ((T >= a) & (T < b)).sum() * step >= SEEN * (b - a)]
    if not ok:
        raise ValueError(f'{path}: none of the {len(L)} laps is in the video for {100 * SEEN:.0f} % of its time. The pictures go from {T[0]:.0f} to {T[-1]:.0f} s')
    out.laps = [{k: _lap_use(sorted(C, key=lambda c: -sum(c.used(*q) is not None for q in ok)), a, b) for k, C in U.items()} for a, b in ok]
    out.times = [(name, a, b) for a, b in ok]
    s, what = [b - a for a, b in ok], 'pieces' if every else 'laps'
    long, total = [q for r in S for q in r['long'] if q in ok], lambda k: sum(r[k] for r in S)
    note = [f"{name}: {len(ok)} {what} of {np.median(s):.0f} s (shortest {min(s):.0f}, longest {max(s):.0f})"]
    note += [f'{len(L) - len(ok)} left out because more than {100 * (1 - SEEN):.0f} % is not in the video'] * (len(ok) < len(L))
    note += [f"{total('short')} left out because the character was back much too early"] * bool(S and total('short'))
    note += [f"{total('missed')} left out because they hold two or more laps"] * bool(S and total('missed'))
    out.notes.insert(0, '; '.join(note) + '.')
    if long:
        out.notes.append(f"{name}: {len(long)} of these laps {'is' if len(long) == 1 else 'are'} more than 40 % longer than the usual lap (" +
                         ', '.join(f'{b - a:.0f} s at {a:.0f} s' for a, b in long[:6]) + ', ...' * (len(long) > 6) + '). They count: a bad lap is often a long one. '
                         'If one was no lap (a break, a way to the depot), give the times with --cuts.')
    if (k := max((r['loops'] for r in S), default=1)) > 1:
        out.notes.append(f'{name}: the way changes between {k} loops through one corridor; {k} loops count as one lap.')
    for k in U:
        if lost := sum(q[k] is None for q in out.laps):
            out.notes.append(f"{name}: {k} is not measured in {lost} of {len(ok)} {what}, it could not be read at their start, at their end or in between.")
    if slots := [k for k in U if PLACE.fullmatch(k)]:
        out.notes.append(f"{name}: the reader does not know the item of {', '.join(_places(k, U[k]) for k in slots)}. Give it a name: --name \"{slots[0]}=mana potion\"")
    if rare:
        out.notes.append(f'{name}: changed too rarely to count: {_list_of(rare)}. With a name they count too.')
    return out


def _list_of(rare: Mapping[str, float]) -> str:
    return ', '.join(f'{k} ({n:g} used)' for k, n in rare.items())


def _places(name: str, C: list[Count]) -> str:
    """A slot for people: where the same item was seen too."""
    more = [c.source for c in C if c.source != name]
    return f'bar/slot {name}' + (f" (the same item is at {', '.join(more)})" if more else '')


def _why(S: list[dict], seconds: float, every: float | None) -> str:
    if every is not None:
        return f'the video has only {seconds:.0f} s'
    if not S:
        return 'the own place was not read'
    if (wide := max(s['wide'] for s in S)) < SMALL:
        return f'the character stayed within {wide:.0f} tiles'
    return 'the character did not come back to a place in the same direction after a minute or more'


def _is_csv(path: str) -> bool:
    with open(path, 'rb') as f:
        return not f.read(200).lstrip(b'\xef\xbb\xbf \t\r\n').startswith(b'{')


def load(paths: Sequence[str], names: Mapping[str, str] | None = None, cuts: Sequence | None = None, every: float | None = None) -> Use:
    """All files together.  A slot belongs to the layout of one video, so with two readings or more its name begins with the file."""
    out, table = Use(), {p: _is_csv(p) for p in paths}
    films = [p for p in table if not table[p]]
    if len(table) < len(paths):
        raise ValueError('a file is given twice')
    short = {p: Path(p).name if [Path(q).name for q in films].count(Path(p).name) == 1 else p for p in films}
    for p in paths:
        q = read_csv(p) if table[p] else read_reading(p, names, cuts, every, short[p] if len(films) > 1 else '')
        for k in ('laps', 'way_in', 'way_back', 'notes', 'times'):
            getattr(out, k).extend(getattr(q, k))
    if len(films) > 1 and (plain := [k for k in names or {} if (m := PLACE.fullmatch(k.lower())) and not m[1]]):
        out.notes.append(f"The name of {', '.join(plain)} was used in all {len(films)} readings. A slot belongs to the layout of one video: check that it holds the same "
                         f'item in each, or name it for one file: --name "{short[films[0]]}:{plain[0]}=mana potion"')
    return out


# --- at which mana to use the expensive restore ----------------------------------------------------------------------------------------------------

@dataclass
class Curve:
    """A recorded mana curve in % of the full mana.  ``potions``: mana potions since the value before, NaN where they could not be read, None when they are
    not known at all.  ``restored``: this step contains a full restore, which the replay takes out.  ``notes``: what the person must know about it."""
    t: np.ndarray
    mana: np.ndarray
    potions: np.ndarray | None
    restored: np.ndarray
    notes: list[str] = field(default_factory=list)


def curve(t, mana, potions=None, restored=None, full: float | None = None, jump: float = 25.) -> Curve:
    """``mana`` in % or in points (then ``full`` is the full mana; without it the highest value, and a note says so).  ``potions``: None or NaN where they are
    not known.  ``restored``: times of the restores; without them every rise of ``jump`` % or more within 2 s is one."""
    t, m, notes = np.asarray(t, float), np.asarray(mana, float), []
    if len(t) < 2 or t.shape != m.shape or not np.isfinite(t).all() or not np.isfinite(m).all() or (np.diff(t) <= 0).any() or (m < 0).any():
        raise ValueError('a mana curve needs two or more values, times that grow, and no mana below 0')
    if full is not None and (full <= 0 or m.max() > 1.05 * full):
        raise ValueError(f'the full mana can not be {full:g}: the highest value is {m.max():g}')
    if full or m.max() > 100:
        if not full:
            notes.append(f'the highest mana, {number(m.max())}, counts as full mana. If it was never full here, every % is too high and the advice is too optimistic: '
                         'give the full mana with --full')
        m = np.minimum(100., 100 * m / (full or m.max()))
    p = None if potions is None else np.array([nan if v is None else v for v in potions], float)
    if (away := _covered(m)).any():
        notes.append(f'values near 0 between much higher ones are left out as read wrong ({int(away.sum())}): something covered the number')
        keep = np.flatnonzero(~away)
        t, m, p = t[keep], m[keep], None if p is None else np.add.reduceat(p, np.r_[0, keep[:-1] + 1])      # their potions belong to the next value
    raw = m
    m = _smooth(t, m, () if restored is None else restored)
    if n := int((low := raw < m).sum()):
        notes.append(f"{n} low value{'s' * (n > 1)} for up to 2 s with nearly the same mana before and after: taken as read wrong. The lowest was {raw[low].min():.0f} %. "
                     'If the mana really was so low, the advice is too optimistic')
    d, dt = np.diff(m, prepend=m[0]), np.diff(t, prepend=t[0])
    if restored is None:
        r = (d >= jump) & (dt <= 2.)
    else:
        r, lost = np.zeros(len(t), bool), 0
        for u in restored:
            near = np.flatnonzero((t >= u - 1.5) & (t <= u + 1.5) & (d > 0))
            if len(near):
                r[near[np.argmax(d[near])]] = True
            else:
                lost += 1
        if lost:
            notes.append(f'{lost} of {len(restored)} restores that were given do not show in the mana (it was not readable, or did not rise), so they are not taken out')
    return Curve(t, m, None if p is None or np.isnan(p).all() else p, r, notes)


def _covered(m: np.ndarray) -> np.ndarray:
    """Which values are only the last digits of a number that was partly covered: below 1 % after a fall of more than 15 % in one step, or from the beginning,
    and back up in one step.  Real empty mana comes back slowly.  When it comes back full, it can be real with a restore, and stays."""
    out = np.zeros(len(m), bool)
    low = np.r_[False, m < 1, False]
    begin, end = np.flatnonzero(low[1:] & ~low[:-1]), np.flatnonzero(low[:-1] & ~low[1:])
    for i, j in zip(begin, end):
        a, b = m[i - 1] if i else 100., m[j] if j < len(m) else 0.
        out[i:j] = a - m[i] > 15 and b - m[j - 1] > 15 and (b < 90 or a >= 90)
    return out


def _smooth(t: np.ndarray, m: np.ndarray, restored: Sequence[float] = ()) -> np.ndarray:
    """Without wrong readings: up to 3 values in 2 s that are more than 15 % away from the values before and after them, which fit together.  When these two
    are far apart, or the second is (nearly) full mana, it can be a real hit with a restore behind it, so it stays.  So do the values around the known times
    ``restored``: low mana just before a restore is real."""
    m = m.copy()
    for i in range(1, len(m) - 1):
        a = m[i - 1]
        if abs(m[i] - a) <= 15 or any(abs(u - t[i]) <= 3.5 for u in restored):
            continue
        for j in range(i + 1, min(i + 4, len(m))):
            b, part = m[j], m[i:j]
            if t[j - 1] - t[i] > 2:
                break
            if abs(b - a) <= 15 and ((part < min(a, b) - 15).all() and (b < 90 or a >= 90) or (part > max(a, b) + 15).all()):
                m[i:j] = b
                break
    return m


def _drunk(C: list[Count], t: np.ndarray) -> np.ndarray:
    """Number used since the picture before, NaN where it was not readable, from the source that was readable longest."""
    def one(c: Count) -> np.ndarray:
        n = np.zeros(len(t))
        for u, k in c.drops:
            n[min(len(t) - 1, int(np.searchsorted(t, u - 1e-6)))] += k
        n[(t < c.first) | (t > c.last)] = nan
        for a, b, k, hidden in c.gaps:
            if hidden or k is None:
                n[(t > a) & (t <= b)] = nan
        return n
    return min((one(c) for c in C), key=lambda n: np.isnan(n).sum())


def read_curve(path: str, potion: str = 'mana potion', restore: str | None = None, names: Mapping[str, str] | None = None, full: float | None = None,
               jump: float = 25.) -> Curve:
    """From a CSV with the columns t (s), mana and, if known, potions (number since the line before; empty = not known) and restore (1 = used here), or from a
    file of the reader."""
    if _is_csv(path):
        R, t, m, p, u, lost = _csv(path, ('t', 'mana')), [], [], [], [], 0.
        for i, r in enumerate(R):
            if r['t'] is None:
                raise ValueError(f'{path}: line {i + 2}: t is empty, it must be a number of seconds')
            lost += nan if r.get('potions') is None else r['potions']
            u += [r['t']] * bool(r.get('restore'))
            if r['mana'] is not None:                                # potions of a line without mana belong to the next one
                t, m, p, lost = [*t, r['t']], [*m, r['mana']], [*p, lost], 0.
        c = curve(t, m, p if R and 'potions' in R[0] else None, u if R and 'restore' in R[0] else None, full, jump)
        c.notes[:] = [f'{Path(path).name}: {s}' for s in c.notes]
        return c
    rows = _records(path)
    S = [(r['t'], s['mana_pct']) for r in rows if r['type'] == 'frame' and (s := r.get('self')) and s.get('mana_pct') is not None and _sure(s, 'mana_conf')]
    if len(S) < 2:
        raise ValueError(f'{path}: the own mana was not read')
    t = np.array([s[0] for s in S])
    U, rare, notes = counters(rows, names)
    find = lambda name: [C for k, C in U.items() if name.lower() in k]
    if restore and not find(restore):
        raise ValueError(f"{path}: no use of {restore!r} was read. There are: {', '.join([*U, *rare]) or 'none'}")
    P = find(potion)
    if not P and (slots := [k for k in U if PLACE.fullmatch(k)]):
        notes.append(f"no use of {potion!r} was read, but the numbers of these slots changed: {_list_of({_places(k, U[k]): sum(n for _, n in U[k][0].drops) for k in slots})}. "
                     f'If one of them is the mana potion, give it its name: --name "{slots[0]}={potion}"')
    c = curve(t, [s[1] for s in S], sum(_drunk(C, t) for C in P) if P else None, [u for C in find(restore) for u, _ in C[0].drops] if restore else None, 100., jump)
    c.notes[:] = [f'{Path(path).name}: {s}' for s in [*notes, *c.notes]]
    return c


def potion_gain(curves: Sequence[Curve]) -> tuple[float, float, int] | None:
    """(% of the full mana that one potion gives, standard error, n): the change around a potion against the change of the moments without one in the 10 s
    before and after it.  None when fewer than 20 single potions could be compared."""
    G = []
    for c in curves:
        if c.potions is None or len(c.t) < 5:
            continue
        d, dt = np.diff(c.mana, prepend=c.mana[0]), np.diff(c.t, prepend=c.t[0])
        three = lambda x: np.convolve(x, np.ones(3), 'same')         # the number and the mana can change one picture apart
        n, rise = three(c.potions), three(d)
        ok = (three(dt) <= 4) & (three(c.restored) == 0) & (np.convolve(c.mana >= 98, np.ones(3), 'same') == 0)
        ok[[0, -1]] = False
        free = np.flatnonzero(ok & (n == 0))
        for i in np.flatnonzero(ok & (n == 1) & (c.potions == 1)):
            near = free[np.searchsorted(c.t[free], c.t[i] - 10):np.searchsorted(c.t[free], c.t[i] + 10, 'right')]
            if len(near) >= 3:
                G.append(rise[i] - rise[near].mean())
    return (float(np.mean(G)), float(np.std(G, ddof=1) / sqrt(len(G))), len(G)) if len(G) >= 20 else None


def _band(v: np.ndarray) -> np.ndarray:
    return np.searchsorted(BANDS, v, 'right') - 1


def drink_rates(curves: Sequence[Curve]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(potions per second in each band of mana, seconds, potions that were seen).  A band with less than 60 s gets the rate of the next one above it, or of
    the one below when there is none above.  That is a guess: somebody with less mana often drinks faster."""
    n, s = np.zeros(len(BANDS) - 1), np.zeros(len(BANDS) - 1)
    for c in curves:
        if c.potions is not None:
            dt = np.diff(c.t)
            k, ok = _band(c.mana[:-1]), (dt <= HOLE) & ~np.isnan(c.potions[1:])
            np.add.at(s, k[ok], dt[ok])
            np.add.at(n, k[ok], c.potions[1:][ok])
    known = np.flatnonzero(s >= SAMPLE)
    if not len(known):
        return np.zeros(len(n)), s, n
    use = [next((j for j in known if j >= i), known[-1]) for i in range(len(n))]
    return n[use] / s[use], s, n


def replay(c: Curve, limit: float | None, *, cooldown: float = 0., gives: float = 100., potion: float = 0., rates: np.ndarray | None = None,
           harder: float = 1.) -> dict:
    """The recorded curve without its restores, and with a restore whenever the mana is below ``limit`` % and the cooldown is over (None: never).

    Every recorded change stays.  Potions change with the mana: in a lower band the player drinks faster, by the difference of the two measured rates.
    ``harder``: factor for every recorded loss."""
    R = [float(q) for q in rates] if rates is not None and potion else [0.] * (len(BANDS) - 1)
    band = lambda v: R[bisect_right(BANDS, v) - 1]
    T, M, gone = c.t.tolist(), c.mana.tolist(), c.restored.tolist()  # plain numbers are much faster in a loop
    v, last, owe, extra, V, used = M[0], -inf, 0., 0, [M[0]], []
    for i in range(1, len(T)):
        dt, d = T[i] - T[i - 1], 0. if gone[i] else M[i] - M[i - 1]
        before = v
        v += d * harder if d < 0 else d
        if dt <= HOLE:
            owe += (band(before) - band(M[i - 1])) * dt
            k = int(owe)                                             # towards zero: whole potions more, or fewer
            owe, extra, v = owe - k, extra + k, v + k * potion
        v = min(100., max(0., v))
        if limit is not None and v < limit and T[i] - last >= cooldown:
            v, last = min(100., v + gives), T[i]
            used.append(T[i])
        V.append(v)
    return dict(mana=np.array(V), used=used, extra=extra)


def _seconds(c: Curve) -> np.ndarray:
    """The time that each value stands for.  Holes in the reading do not count."""
    d = np.diff(c.t, append=c.t[-1])
    return np.where(d <= HOLE, d, 0)


def _row(curves: Sequence[Curve], V: Sequence[np.ndarray], used: int, extra: int, floor_: float, hours: float, blind: np.ndarray) -> dict:
    """What a rule did, over all recordings.  ``guessed_s``: time in a band of mana (``blind``) where nobody saw how fast the player drinks."""
    s = lambda test: float(sum(_seconds(c)[test(v)].sum() for v, c in zip(V, curves)))
    return dict(used=used, per_hour=used / hours, lowest=float(min(v.min() for v in V)), below_30_s=s(lambda v: v < 30), below_floor_s=s(lambda v: v < floor_),
                empty_s=s(lambda v: v <= 0), extra_potions=extra,
                guessed_s=float(sum(_seconds(c)[blind[_band(v)] & (_band(v) != _band(c.mana))].sum() for v, c in zip(V, curves))))


def threshold(curves: Curve | Sequence[Curve], limits: Sequence[float] = LIMITS, *, cooldown: float, gives: float = 100., potion: float | None = None,
              floor_: float = 10., price: float = 0., potion_price: float = 0., harder: float = HARDER) -> dict:
    """At which mana an expensive restore with a cooldown should be used: each limit on the same recorded curve, and never.

    ``potion``: % of the full mana that one mana potion gives (None: measured from the curve, when it shows it well enough).  ``floor_``: the mana that must
    never be passed.  ``pick``: of the limits that stay above it and did not need much guessing (``GUESS``), the one that costs least (without prices: the
    fewest restores), the highest one when equal; ``never`` when no restore was needed.  ``pick_harder``: the lowest mana of that limit when every recorded
    loss is ``harder`` times as large.  ``unclear``: large rises that are not marked, or in a hole of the reading; they stay in the curve, and can be restores.
    ``potion_share``: part of the time in which the potions were readable.  ``notes``: everything that a person must know to use the numbers."""
    C = [curves] if isinstance(curves, Curve) else list(curves)
    if not C or not 0 <= cooldown < inf or not 0 < gives < inf or not 1 <= harder < inf or not limits or not all(0 < v <= 100 for v in limits):
        raise ValueError('limits are % of the mana between 0 and 100, the cooldown 0 s or more, gives must be above 0 and harder 1 or more')
    if not 0 <= price < inf or not 0 <= potion_price < inf or not 0 <= floor_ < 100:
        raise ValueError('prices can not be below 0, and the floor is a % of the mana')
    hours = float(sum(_seconds(c).sum() for c in C)) / 3600
    if not hours:
        raise ValueError(f'the values are more than {HOLE:g} s apart: this is not a curve')
    rates, seconds, drunk = drink_rates(C)
    known, gain = any(c.potions is not None for c in C), None
    if potion is None and known:
        gain = potion_gain(C)
        potion = gain[0] if gain and gain[0] > 0 and gain[1] <= gain[0] / 4 else None
    adapt = known and bool(potion) and bool(rates.any())
    blind = (seconds < SAMPLE) if adapt else np.zeros(len(seconds), bool)
    real = sum(int(c.restored.sum()) for c in C)
    out = dict(recordings=len(C), hours=hours, recorded=_row(C, [c.mana for c in C], real, 0, floor_, hours, blind), rows=[], floor=floor_, cooldown=cooldown,
               gives=gives, pick=None, pick_harder=None, harder=harder,
               unclear=sum(int(((np.diff(c.mana) >= 25) & ~c.restored[1:]).sum()) for c in C), potion_share=float(seconds.sum() / (3600 * hours)),
               potion=potion if known else None, potion_se=gain and gain[1], potion_n=gain and gain[2], adapt=adapt,
               bands=[dict(low=a, high=min(b, 100), seconds=float(s), potions=float(n), per_minute=60 * float(q), measured=bool(s >= SAMPLE))
                      for a, b, s, n, q in zip(BANDS, BANDS[1:], seconds, drunk, rates)] if known else None,
               full_share=float(sum((c.mana >= 99).sum() for c in C) / sum(len(c.mana) for c in C)))

    def run(limit, k=1.):
        P = [replay(c, limit, cooldown=cooldown, gives=gives, potion=potion if adapt else 0., rates=rates, harder=k) for c in C]
        return _row(C, [p['mana'] for p in P], sum(len(p['used']) for p in P), sum(p['extra'] for p in P), floor_, hours, blind)
    for limit in (None, *sorted(set(limits))):
        q = {'limit': limit, **run(limit)}
        q['cost_h'] = (q['used'] * price + q['extra_potions'] * potion_price) / hours if price else None
        out['rows'].append(q)
    good = [q for q in out['rows'] if q['lowest'] >= floor_ and q['guessed_s'] <= GUESS * 3600 * hours]
    if good:
        best = min(good, key=lambda q: (q['cost_h'] if price else q['used'], -(q['limit'] or 0)))
        out['pick'] = best['limit'] if best['used'] else 'never'
        out['pick_harder'] = run(best['limit'], harder)['lowest']
    out['notes'] = [f'{s}.' for c in C for s in c.notes] + _remarks(out)
    return out


# --- text ------------------------------------------------------------------------------------------------------------------------------------------

def plan_text(p: dict, notes: Sequence[str] = ()) -> str:
    n = lambda v: '-' if v is None else number(round(v, 1))
    Q = p['items'].values()
    ways, have = any(q['n_in'] or q['n_back'] or q['keep'] for q in Q), any(q['stock'] is not None for q in Q)
    head = ['item', 'laps', 'mean lap', 'bad lap', 'most', *(['way in', 'way back', 'keep'] if ways else []), 'leave below', f"for {p['want']} laps", 'if all are bad',
            *(['you have', 'laps if mean', 'laps if bad'] if have else [])]
    keys = ['mean', 'bad', 'most', *(['way_in', 'way_back', 'keep'] if ways else []), 'leave_below', 'bring_low', 'bring',
            *(['stock', 'laps_mean', 'laps_bad'] if have else [])]
    shown = lambda q, k: n(None if k == 'way_in' and not q['n_in'] or k == 'way_back' and not q['n_back'] else q[k])
    body = [[item, str(q['n']), *(shown(q, k) for k in keys)] for item, q in p['items'].items()]
    return '\n'.join([*notes, *[''] * bool(notes), table(head, body), '', *p['notes']])


def _plan_remarks(p: dict) -> list[str]:
    """What the columns mean, how good they are, and what follows from the stock."""
    items, level, tried = p['items'], f"{100 * p['level']:g} of 100", p['level'] == .9 and not p['half_life']
    L = [f"bad lap: a use that about {level} laps stay below, from the laps that were measured" +
         (' (tested with invented laps: 83 to 98 of 100).' if tried else '. How good this is was tested only for 90 of 100 without a half-life.'),
         'leave below: leave when a lap ends with less than this. It is enough for one more bad lap, the way back and what you want to keep.',
         f"for {p['want']} laps: enough in about {level} hunts, if one lap says nothing about the next" +
         (' (tested with invented laps, for 10 laps: 80 to 91 of 100, but only 54 to 88 when the use is very uneven, as for an item that few laps need).' if tried else '.') +
         ' A bad evening is often bad in all laps: then the column beside it counts.']
    if few := [f"{k} ({q['n']})" for k, q in items.items() if q['bad'] is None]:
        L.append(f"no bad lap for {', '.join(few)}: fewer than {LEAST} laps were measured.")
    if none := [k for k, q in items.items() if not q['n_in'] or not q['n_back']]:
        L.append(f"the ways to and from the cave are not in the numbers of {', '.join(none)}, as far as they were not measured: add them with --way-in and --way-back.")
    if short := [k for k, q in items.items() if 0 < q['n_back'] < LEAST or 0 < q['n_in'] < LEAST]:
        L.append(f"the ways of {', '.join(short)} were measured less than {LEAST} times: the largest value is used, a worse one is likely.")
    if p['first']:
        a, b = p['first'], p['first_mean']
        L.append(f"{a} ends first: enough for {items[a]['laps_bad']} laps if all are bad." +
                 (f" With mean laps {b} ends first, after {items[b]['laps_mean']}." if b != a else ''))
    if c := p['check']:
        L += [f"The {c['laps_used']} measured laps in random order, {c['hunts']:,} hunts with what you have:",
              f"  leave below the numbers of the table: {c['plan']['laps']:.1f} laps, an item was used up too early in {100 * c['plan']['used_up']:.1f} % of the hunts;",
              f"  leave when one more mean lap does not fit: {c['mean']['laps']:.1f} laps, used up too early in {100 * c['mean']['used_up']:.1f} %.",
              '  These are the same laps that made the table, so real hunts will be a little worse.']
    return L


CAN_NOT = ('What this can not show: the damage, the heals and the spells stay as recorded. A player with less mana casts less, drinks instead of attacking, or dies; '
           'the replay does not know. The restore is ready at the start, and used at once.')


def threshold_text(r: dict) -> str:
    z, money = r['recorded'], r['rows'][0]['cost_h'] is not None
    line = lambda name, q: [name, str(q['used']), f"{q['per_hour']:.2f}", f"{q['lowest']:.0f} %", number(round(q['below_30_s'])), number(round(q['below_floor_s'])),
                            number(round(q['empty_s'])), f"{q['extra_potions']:+.0f}" if r['adapt'] else '-', number(round(q['guessed_s'])),
                            *([number(round(q['cost_h'])) if 'cost_h' in q else '-'] if money else [])]
    return '\n'.join([
        f"{r['recordings']} recording{'s' * (r['recordings'] > 1)}, {60 * r['hours']:.0f} min with readable mana. Restores that were found: {z['used']}. Check this number, "
        'the replay takes them out.', '',
        table(['use it below', 'used', 'per hour', 'lowest mana', 's below 30 %', f"s below {r['floor']:g} %", 's empty', 'potions', 's guessed', *['cost/h'] * money],
              [line('as recorded', z), *(line('never' if q['limit'] is None else f"{q['limit']:g} %", q) for q in r['rows'])]), '', *r['notes']])


def _remarks(r: dict) -> list[str]:
    """What follows from the table, and how far it can be trusted."""
    L, low = [], f"{r['floor']:g} %"
    if r['pick'] is None:
        L.append(f'No limit kept the mana above {low} all the time, or the replay had to guess too much for those that did (s guessed).')
    elif r['pick'] == 'never':
        L.append(f'This recording did not need the restore: without it the mana stayed above {low}.')
    else:
        L.append(f"{'Fewest restores' if r['rows'][0]['cost_h'] is None else 'Cheapest'} with the mana always above {low}: use it below {r['pick']:g} %.")
    if r['pick'] is not None:
        L.append(f"If every loss of mana were {100 * (r['harder'] - 1):.0f} % larger, the lowest mana with this rule would be about {r['pick_harder']:.0f} %. " +
                 (TESTED if r['harder'] == HARDER and r['adapt'] and r['gives'] == 100 and r['floor'] == 10 and r['rows'][0]['cost_h'] is None else
                  f'How good this number is was not tested for this case, so take it as a hint only. Tested: {100 * (HARDER - 1):.0f} %, potions that are known, floor 10 %, '
                  'a restore to full mana, no prices.'))
    if r['unclear']:
        L.append(f"{r['unclear']} rise{'s' * (r['unclear'] > 1)} of 25 % or more stay in the curve, because they are not marked as a restore or the mana was not readable "
                 'just before. If that was a restore, the numbers are too optimistic.')
    if 0 < (most := max(q['used'] for q in r['rows'])) < 10:
        L.append(f"No rule used it more than {most} time{'s' * (most != 1)}: limits with nearly the same number are equal, and one hunt more can change the order.")
    if r['bands'] is None:
        L.append('No mana potions were read, so the replay drinks as many as the recording did. With less mana a player drinks more: the low mana is too pessimistic.')
    elif not r['adapt']:
        L.append('Potions are not changed: it could not be measured what one potion gives. Give it in % of the full mana with --potion-gives.')
    else:
        how = f"measured, +- {r['potion_se']:.2f}, n = {r['potion_n']}" if r['potion_n'] else 'your input'
        four = [(b := r['bands'][i:i + 4], sum(q['seconds'] for q in b)) for i in range(0, len(r['bands']), 4)]
        L.append(f"One potion gives {r['potion']:.2f} % of the mana ({how}). Potions per minute by mana: " +
                 ', '.join(f"{b[0]['low']}-{b[-1]['high']} %: " + (f"{60 * sum(q['potions'] for q in b) / s:.1f} ({s:.0f} s)" if s >= SAMPLE else 'not measured')
                           for b, s in four) + '.')
        L.append('s guessed: time at a mana where the recording has less than 60 s. There the player drinks as fast as at the next higher mana, in truth probably faster.')
    if r['bands'] is not None and r['potion_share'] < .95:
        L.append(f"The potions were readable in {100 * r['potion_share']:.0f} % of this time; the rest is not measured, and not counted as no potion.")
    if r['full_share'] >= .1:
        L.append(f"The mana was full in {100 * r['full_share']:.0f} % of the pictures. What a lower mana would have gained there is not visible, so the replay is "
                 'too pessimistic.')
    return [*L, CAN_NOT]


# --- hunt-sim supplies -----------------------------------------------------------------------------------------------------------------------------

def _pairs(texts: Sequence[str], what: str = 'number') -> dict:
    out = {}
    for t in texts:
        k, eq, v = t.rpartition('=')
        try:
            out[k.strip().lower()] = _finite(v) if what == 'number' else v.strip().lower()
        except ValueError:
            eq = ''
        if not eq or not k.strip() or v.strip() == '':
            raise ValueError(f'{t!r} must be ITEM={what.upper()}')
    return out


def _names(texts: Sequence[str]) -> dict[str, str]:
    names = _pairs(texts, 'item')
    if wrong := next((k for k in names if not PLACE.fullmatch(k)), None):
        raise ValueError(f'{wrong!r} is not a place on the screen. Write BAR/SLOT=ITEM as the notes show it, for example 1/4=mana potion')
    return names


def _real(t: str) -> float:
    try:
        return _finite(t)
    except ValueError:
        raise argparse.ArgumentTypeError(f'{t!r} is not a number') from None


def _named(d: dict, items: Sequence[str]) -> dict:
    """Short names of items: ``mana`` is enough when only one item has it."""
    out = {}
    for k, v in d.items():
        hits = [k] if k in items else [i for i in items if k in i]
        if len(hits) != 1:
            raise ValueError(f"{k!r} {'fits more than one item' if hits else 'is not an item of these laps'}. There are: {', '.join(items)}")
        out[hits[0]] = v
    return out


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser('hunt-sim supplies', description='Supplies from real laps: how much to bring, when to leave, and at which mana an expensive restore pays.')
    s = p.add_subparsers(dest='command', required=True, metavar='plan|restore')
    q = s.add_parser('plan', help='how much of each item for N laps, what ends first, when to leave')
    q.add_argument('files', nargs='+', help='CSV with the columns lap,item,used (lap "in" and "back" are the ways), or files of tibia-vod-reader')
    q.add_argument('--laps', type=int, default=10, help='laps that you want to make (default 10)')
    q.add_argument('--have', action='append', default=[], metavar='ITEM=N', help='what you bring; can be repeated')
    q.add_argument('--keep', action='append', default=[], metavar='ITEM=N', help='what must be left at the end; can be repeated')
    q.add_argument('--way-in', action='append', default=[], metavar='ITEM=N', help='used on the way to the cave, if the CSV does not have it')
    q.add_argument('--way-back', action='append', default=[], metavar='ITEM=N', help='used on the way back')
    q.add_argument('--level', type=_real, default=90., help='a bad lap is one that so many of 100 laps stay below (default 90)')
    q.add_argument('--half-life', type=_real, help='a lap counts half when so many newer ones exist, for a play that changes (default: all count the same)')
    q.add_argument('--cuts', help='start of each lap and end of the last one in seconds of the video: 130,390,655. After a break a new list: "130,390;900,1160"')
    q.add_argument('--every', type=_real, metavar='MIN', help='no laps: pieces of so many minutes')
    r = s.add_parser('restore', help='at which mana to use an expensive full restore: the recorded mana curve with another rule')
    r.add_argument('files', nargs='+', help='files of tibia-vod-reader, or CSV with the columns t,mana and if known potions,restore')
    r.add_argument('--cooldown', type=_real, required=True, help='seconds until it can be used again: read it on the item')
    r.add_argument('--at', default=','.join(map(str, LIMITS)), help='limits in %% of the mana to try (default 15 to 60)')
    r.add_argument('--gives', type=_real, default=100., help='%% of the full mana that the restore gives (default 100)')
    r.add_argument('--floor', type=_real, default=10., help='the mana in %% that must never be passed (default 10)')
    r.add_argument('--restore', help='name of the item, to find its uses in the reading (default: every rise of --jump %% or more within 2 s)')
    r.add_argument('--jump', type=_real, default=25.)
    r.add_argument('--potion', default='mana potion', help='name of the mana potion in the reading (default "mana potion")')
    r.add_argument('--potion-gives', type=_real, help='%% of the full mana of one potion (default: measured)')
    r.add_argument('--full', type=_real, help='full mana, when the CSV has points (default: the highest value, which is wrong when it was never full)')
    r.add_argument('--price', type=_real, default=0., help='price of one restore')
    r.add_argument('--potion-price', type=_real, default=0.)
    r.add_argument('--harder', type=_real, default=HARDER, help='try the best limit also with every loss so many times as large (default 1.25)')
    for k in (q, r):
        k.add_argument('--name', action='append', default=[], metavar='SLOT=ITEM',
                       help='the item of an action bar slot in a reading: "1/4=mana potion", or for one of several files "a.jsonl:1/4=mana potion"')
        k.add_argument('--json', action='store_true', help='print JSON and not text')
    return p.parse_args(argv)


def _list(t: str, what: str) -> list[float]:
    try:
        return [_finite(v) for v in t.split(',')]
    except ValueError:
        raise ValueError(f'{what}: {t!r} is not a list of numbers') from None


def _answer(a: argparse.Namespace) -> str:
    names = _names(a.name)
    if a.command == 'restore':
        r = threshold([read_curve(f, a.potion, a.restore, names, a.full, a.jump) for f in a.files], _list(a.at, '--at'), cooldown=a.cooldown, gives=a.gives,
                      potion=a.potion_gives, floor_=a.floor, price=a.price, potion_price=a.potion_price, harder=a.harder)
        return json.dumps(r, indent=1, ensure_ascii=False) if a.json else threshold_text(r)
    if a.cuts and len(a.files) > 1:
        raise ValueError('--cuts needs a single file')
    for what in ('have', 'keep', 'way_in', 'way_back'):
        if low := next((t for t, v in zip(getattr(a, what), _pairs(getattr(a, what)).values()) if v < 0), None):
            raise ValueError(f"--{what.replace('_', '-')} {low}: the number must be 0 or more")
    u = load(a.files, names, [_list(c, '--cuts') for c in a.cuts.split(';')] if a.cuts else None, None if a.every is None else 60 * a.every)
    items = list(dict.fromkeys(k for r in u.laps for k in r))
    ways = [[*rows, *([_named(_pairs(t), items)] if t else [])] for rows, t in ((u.way_in, a.way_in), (u.way_back, a.way_back))]
    p = plan(u.laps, a.laps, _named(_pairs(a.have), items), _named(_pairs(a.keep), items), *ways, a.level / 100, a.half_life)
    return json.dumps(p | {'times': u.times, 'notes': u.notes + p['notes']}, indent=1, ensure_ascii=False) if a.json else plan_text(p, u.notes)


def main(argv: Sequence[str] | None = None) -> int:
    a = _arguments(argv)
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, 'reconfigure'):
            f.reconfigure(encoding='utf-8', errors='replace')
    try:
        print(_answer(a))
    except (ValueError, OSError) as e:
        print(f'hunt-sim supplies: {e}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
