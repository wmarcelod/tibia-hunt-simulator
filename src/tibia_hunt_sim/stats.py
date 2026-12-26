"""Is a difference real or luck?  Ranges for pairs of simulated runs, and the number of laps that a person needs in the game."""
from __future__ import annotations

from functools import lru_cache
from math import atan, comb, cos, erf, exp, pi, sin, sqrt
from statistics import NormalDist

import numpy as np

NORMAL = NormalDist()
FEW = 6                                                              # below this many pairs a 95 % range or a sign test can not work


def t_below(t: float, df: int) -> float:
    """Student's t: chance of a value below ``t`` (finite sums for whole degrees of freedom, so no other package is needed)."""
    a = atan(t / sqrt(df))
    c, s, term = cos(a), sin(a), 1.
    total = 0. if df == 1 else 1.
    for k in range(3 if df % 2 else 2, df - 1, 2):
        term *= (k - 1) / k * c * c
        total += term
    return .5 + (a + s * c * total) / pi if df % 2 else .5 + s * total / 2


def t_point(p: float, df: int) -> float:
    """The value below which a share ``p`` of Student's t lies."""
    if df > 500:                                                     # close to the normal curve: a short series is exact enough
        z = NORMAL.inv_cdf(p)
        return z + (z ** 3 + z) / (4 * df) + (5 * z ** 5 + 16 * z ** 3 + 3 * z) / (96 * df * df)
    low, high = -1e4, 1e4
    for _ in range(80):
        mid = (low + high) / 2
        low, high = (mid, high) if t_below(mid, df) < p else (low, mid)
    return (low + high) / 2


def sign_test(up: int, down: int) -> float:
    """Two-sided p: how often a fair coin gives a split of ``up`` against ``down`` or a more extreme one.  Equal pairs are left out before."""
    n, k = up + down, max(up, down)
    return min(1., 2 * sum(comb(n, i) for i in range(k, n + 1)) / 2 ** n) if n else 1.


@lru_cache(maxsize=4)
def _draws(n: int, boot: int, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, n, (boot, n))


def paired(base, new, level: float = .95, boot: int = 10000, seed: int = 0) -> dict:
    """Compare two variants that were run on the same seeds; ``base[i]`` and ``new[i]`` belong together, NaN = not measured (the pair is left out).

    The range comes from drawing whole pairs again and again (bootstrap).  The plain version is too narrow for few pairs, so the cut points are moved
    out as far as Student's t asks for (Hesterberg 2015, "expanded percentile interval").  ``sees``: the smallest effect that this many pairs find in
    8 of 10 tries; a "no effect" only speaks about effects of that size or larger."""
    a, b = np.asarray(base, float), np.asarray(new, float)
    if a.shape != b.shape or a.ndim != 1:
        raise ValueError('base and new must be two lists of the same length')
    ok = np.isfinite(a) & np.isfinite(b)
    a, b = a[ok], b[ok]
    n, d = len(a), b - a
    up, down = int((d > 0).sum()), int((d < 0).sum())
    out = dict(n=n, base=None, new=None, diff=None, low=None, high=None, pct=None, pct_low=None, pct_high=None, sees=None, sees_pct=None,
               up=up, down=down, same=n - up - down, p=sign_test(up, down), verdict='not measured')
    if not n:
        return out
    m = float(a.mean())
    out.update(base=m, new=float(b.mean()), diff=float(d.mean()), pct=100 * float(d.mean()) / m if m > 0 else None, verdict='too few')
    if n < 3:
        return out
    t = t_point((1 + level) / 2, n - 1)
    cut = NORMAL.cdf(-t * sqrt(n / (n - 1)))
    I = _draws(n, boot, seed)
    A, D = a[I].mean(1), d[I].mean(1)
    out['low'], out['high'] = (float(v) for v in np.quantile(D, [cut, 1 - cut]))
    out['sees'] = (t + t_point(.8, n - 1)) * float(d.std(ddof=1)) / sqrt(n)
    if m > 0:
        out['sees_pct'] = 100 * out['sees'] / m
        if (A > 0).all():                                            # the base mean varies too: percent of the mean of the same draw
            out['pct_low'], out['pct_high'] = (float(v) for v in np.quantile(100 * D / A, [cut, 1 - cut]))
    if n >= FEW:
        out['verdict'] = 'equal' if n == out['same'] else 'up' if out['low'] > 0 else 'down' if out['high'] < 0 else 'open'
    return out


def power(sd: float, effect: float, n: int, pairs: bool = False, alpha: float = .05) -> float:
    """Chance that a t test finds an effect that is really there (in the right direction).

    Two groups of ``n`` laps with the variation ``sd`` from lap to lap; with ``pairs`` it is ``n`` pairs and ``sd`` is the variation of the
    differences.  ``sd`` and ``effect`` in the same unit, for example % of the mean."""
    df = n - 1 if pairs else 2 * n - 2
    if df < 1:
        return 0.
    shift, cut = abs(effect) / sd * sqrt(n if pairs else n / 2), t_point(1 - alpha / 2, df)
    s = np.linspace(1e-6, 1 + 9 / sqrt(2 * df), 1500)                # measured variation / true variation: a chi distribution
    w = (df - 1) * np.log(s) - df * s * s / 2
    w = np.exp(w - w.max())
    w[[0, -1]] /= 2
    return float(sum(p * .5 * (1 + erf((shift - cut * x) / sqrt(2))) for p, x in zip(w, s)) / w.sum())


def needed(sd: float, effect: float, pairs: bool = False, alpha: float = .05, wanted: float = .8, most: int = 100000) -> int | None:
    """Laps per group (or pairs) until ``power`` reaches ``wanted``; None when even ``most`` are not enough."""
    low, high = 1, 2
    while power(sd, effect, high, pairs, alpha) < wanted:
        low, high = high, high * 2
        if low > most:
            return None
    while high - low > 1:
        mid = (low + high) // 2
        low, high = (low, mid) if power(sd, effect, mid, pairs, alpha) >= wanted else (mid, high)
    return high


def fooled(sd: float, shown: float, n: int, tries: int = 1) -> float:
    """Chance that a change that does NOTHING looks ``shown`` better or more, when the means of ``n`` laps are compared without any test.

    ``tries``: so many useless changes are tried against the same ``n`` base laps and the best one is kept.  With ``tries=1`` this is also the chance
    that a real gain of ``shown`` looks like a loss."""
    x = np.linspace(-8, 8, 1601)                                     # luck of the base laps, in standard errors
    w = np.exp(-x * x / 2)
    k = shown / sd * sqrt(n)
    return float(sum(p * (1 - (.5 * (1 + erf((k + v) / sqrt(2)))) ** tries) for p, v in zip(w, x)) / w.sum())


def plan(sd: float, effect: float, laps: tuple[int, ...] = (3,), hunt_sd: float = 0., laps_per_hunt: int = 0, alike: float = 0.,
         tries: int = 5, alpha: float = .05, wanted: float = .8) -> dict:
    """What a person must do in the game to see an effect of ``effect`` %, and what a few laps are worth.

    ``sd``: variation from lap to lap in %; ``alike``: correlation of the two laps of a pair (0: a pair is as different as any two laps).
    ``hunt_sd``: variation between whole hunts in % (other day, other people, other boost).  When a hunt has only one variant, more laps do not
    remove it, so then the hunts are counted and not the laps."""
    if sd <= 0 or not effect or not 0 <= alike < 1:
        raise ValueError('sd must be above zero, effect not zero, alike from 0 to below 1')
    out = dict(sd=sd, effect=effect, alpha=alpha, wanted=wanted, tries=tries, alike=alike,
               laps_per_group=needed(sd, effect, alpha=alpha, wanted=wanted),
               pairs=needed(sd * sqrt(2 * (1 - alike)), effect, True, alpha, wanted), few=[], hunts=None)
    for n in laps:
        out['few'].append(dict(laps=n, power=power(sd, effect, n, alpha=alpha), fooled=fooled(sd, effect, n), fooled_best=fooled(sd, effect, n, tries),
                               all_better=.5 ** n))                  # n pairs of laps, each better by luck
    if hunt_sd and laps_per_hunt:
        s = sqrt(hunt_sd ** 2 + sd ** 2 / laps_per_hunt)
        out['hunts'] = dict(hunt_sd=hunt_sd, laps_per_hunt=laps_per_hunt, sd=s, per_group=needed(s, effect, alpha=alpha, wanted=wanted),
                            fooled=fooled(s, effect, 1))
    return out


def plan_text(p: dict) -> str:
    n = lambda v: 'more than 100,000' if v is None else f'{v:,}'
    alike = f"have a correlation of {p['alike']:g}." if p['alike'] else 'are as different as any two laps.'
    e, of = f"{abs(p['effect']):g} %", f"{p['wanted']:.0%}".replace('%', ' %')
    pct = lambda v: f'{100 * v:.0f} %' if v >= .01 else 'less than 1 %'
    L = [f"Variation from lap to lap {p['sd']:g} % (standard deviation, your input), real effect {e}.", '',
         f"To find it in {of} of the tries (t test, {100 * p['alpha']:g} % false alarms):",
         f"  {n(p['laps_per_group'])} laps with the change and {n(p['laps_per_group'])} laps without, in the same hunts and in mixed order, or",
         f"  {n(p['pairs'])} pairs of laps (one with, one without), if the two laps of a pair {alike}"]
    if p['hunts']:
        h = p['hunts']
        L += [f"  {n(h['per_group'])} whole hunts with and {n(h['per_group'])} without, if each hunt of {h['laps_per_hunt']} laps has only one variant "
              f"and hunts differ by {h['hunt_sd']:g} %.",
              f"  One hunt against one hunt: a change that does nothing looks {e} better or more in {pct(h['fooled'])} of the tries."]
    for f in p['few']:
        k = f['laps']
        L += ['', f"With {k} lap{'s' * (k > 1)} on each side:",
              *([f"  the test finds the real {e} in {pct(f['power'])} of the tries;"] if k > 1 else []),
              f"  a change that does NOTHING looks {e} better or more in {pct(f['fooled'])} of the tries;",
              f"  a real gain of {e} looks like a loss just as often;",
              f"  if {p['tries']} changes that do nothing are tried and the best is kept, it looks {e} better or more in {pct(f['fooled_best'])} of the tries;",
              f"  all {k} pairs of laps are better by luck alone once in {round(1 / f['all_better']):,} tries."]
    return '\n'.join(L)
