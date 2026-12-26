"""The attack cycle of one player: how many auto attacks and attack spells per hour, for a given delay after each of them is ready.

The rule behind it: an attack spell (or attack rune) starts the timer of the auto attack again, so the next shot is possible 2.0 s after the spell.
Healing spells do not do this.  The best rhythm is therefore shot, spell, shot, spell: each delay between them makes every cycle longer, and a spell
that is cast before the shot has left deletes that shot.  ``rates`` is the closed form, ``simulate`` plays the same rule with a clock."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from math import inf, sqrt

import numpy as np

from .experiment import number, table


@dataclass(frozen=True)
class Cycle:
    """All times in seconds.  The defaults are round example values, not measured ones; in recorded party hunts one attack followed the other after
    2.15 to 2.35 s (medians of five vocations in six hunts), so ``wait`` and ``delay`` together are usually 0.15 to 0.35 s."""
    delay: float | Sequence[float] = .2                              # from the shot to the attack spell; a number or measured values; inf = never look at the shot
    wait: float | Sequence[float] = .04                              # from "shot possible" to the shot: the mean (exponential), or measured values of all shots
    late: float = .1                                                 # share of shots that take longer: target dead, too far or hidden, or the player walks
    late_by: float = .6                                              # mean waiting time of these (exponential); measured values in ``wait`` replace both
    limit: float = inf                                               # the spell is cast at the latest this long after "shot possible", shot or no shot
    spells: float = 1.                                               # share of cycles in which an attack spell is ready and used
    period: float = 2.                                               # attack timer

    def __post_init__(self):
        d, w = np.atleast_1d(self.delay), np.atleast_1d(self.wait)
        if not (d.size and w.size and (d >= 0).all() and (w >= 0).all() and np.isfinite(w).all() and self.late_by >= 0 and self.limit >= 0 and self.period > 0):
            raise ValueError('times must be zero or more')
        if not (0 <= self.late <= 1 and 0 <= self.spells <= 1):
            raise ValueError('late and spells are shares between 0 and 1')
        if not np.isfinite(d).all() and self.limit == inf and self.spells:
            raise ValueError('without a delay after the shot the spell needs a limit')


def _parts(c: Cycle) -> list[tuple[float, float]]:
    """(share, mean) of the two kinds of shots, on time and late; a mean of zero needs no exponential."""
    return [(1 - c.late, max(c.wait, 1e-12)), (c.late, max(c.late_by, 1e-12))]


def _in_time(c: Cycle) -> float:
    """Share of shots that leave before the limit."""
    if np.ndim(c.wait):
        return float((np.asarray(c.wait) <= c.limit).mean())
    return 1 - float(sum(q * np.exp(-c.limit / m) for q, m in _parts(c)))


def _mean_wait(c: Cycle, most) -> np.ndarray:
    """Mean of min(waiting time, most)."""
    most = np.maximum(np.asarray(most, float), 0)
    if np.ndim(c.wait):
        return np.minimum(np.asarray(c.wait, float)[:, None], most.ravel()).mean(0).reshape(most.shape)
    return sum(q * m * -np.expm1(-most / m) for q, m in _parts(c))


def rates(c: Cycle) -> dict:
    """Shots and spells per hour in the long run.

    The spell leaves at min(wait + delay, limit) after the moment when the shot was possible.  In a cycle without a spell the next shot is possible one
    period after the last one.  Everything is a mean over one cycle, so the hour is 3600 / mean cycle."""
    g = np.atleast_1d(np.asarray(c.delay, float))
    if c.limit == inf:
        to_spell = float(g.mean() + _mean_wait(c, inf)) if c.spells else 0.
    else:
        early = g < c.limit                                          # only then can he answer to the shot before the limit
        g = np.where(early, g, 0)
        to_spell = float(np.where(early, g + _mean_wait(c, c.limit - g), c.limit).mean())
    hit = _in_time(c)
    cycle = c.period + c.spells * to_spell + (1 - c.spells) * float(_mean_wait(c, inf))
    n = 3600 / cycle
    return dict(cycle_s=cycle, shots_h=n * (c.spells * hit + 1 - c.spells), spells_h=n * c.spells, lost_h=n * c.spells * (1 - hit), lost_share=1 - hit)


def simulate(c: Cycle, hours: float = 50., seed: int = 0, parts: int = 20) -> dict:
    """The same numbers from a clock that runs event by event, with standard errors from ``parts`` equal parts of the time."""
    r = np.random.default_rng(seed)
    waits, delays = [np.asarray(v, float) if np.ndim(v) else None for v in (c.wait, c.delay)]
    seen = np.zeros((parts, 3))                                      # shots, spells, lost shots
    length = hours * 3600 / parts
    possible, end = c.period, hours * 3600
    while possible < end:
        k = seen[min(parts - 1, int(possible / length))]
        wait = r.exponential(c.late_by if r.random() < c.late else c.wait) if waits is None else waits[r.integers(len(waits))]
        if r.random() >= c.spells:
            k[0] += 1
            possible += wait + c.period
            continue
        delay = c.delay if delays is None else delays[r.integers(len(delays))]
        cast = min(wait + delay, c.limit)                            # he answers to the shot, or he does not want to wait any longer
        k[0 if wait <= cast else 2] += 1
        k[1] += 1
        possible += cast + c.period
    m, e = seen.sum(0) / hours, seen.std(0, ddof=1) * sqrt(parts) / hours
    return {'hours': hours, **{f'{k}_h': float(v) for k, v in zip(('shots', 'spells', 'lost'), m)}, **{f'{k}_se': float(v) for k, v in zip(('shots', 'spells', 'lost'), e)}}


def damage(q: dict, shot: float, spell: float) -> float:
    """Damage per hour when one shot and one spell do this much (all monsters that they hit together)."""
    return q['shots_h'] * shot + q['spells_h'] * spell


def tables(c: Cycle, delays: Sequence[float] = (.05, .1, .15, .2, .25, .3, .4, .5), limits: Sequence[float] = (.05, .1, .2, .3, .4, .6, .8, 1., 1.5, 2., inf),
           shot: float = 0., spell: float = 0., hours: float = 50.) -> dict:
    """The given rhythm, then the same with other delays, with other limits (longer than the delay), and with spells by the clock without a look at
    the shot.  ``shot`` and ``spell``: damage of one, to weigh them against each other."""
    def row(name: str, value: float, **new) -> dict:
        q = rates(replace(c, **new))
        return {name: None if value == inf else value, **q, **({'damage_h': damage(q, shot, spell)} if shot or spell else {})}
    mean = float(np.mean(c.delay))
    return {'now': [row('limit', c.limit)], 'check': simulate(c, hours), 'delay': [row('delay', d, delay=d) for d in delays],
            'limit': [row('limit', v, limit=v) for v in limits if v > mean], 'clock': [row('after', v, delay=inf, limit=v) for v in limits if v < inf]}


def tables_text(t: dict) -> str:
    whole = lambda v: number(round(v))
    hurt = 'damage_h' in t['now'][0]
    k, L = t['check'], []
    for key, title, name in (('now', 'this rhythm', 'limit'), ('delay', 'other delays from the shot to the spell', 'delay'),
                             ('limit', 'other limits for the wait for a late shot', 'limit'), ('clock', 'spell by the clock, without a look at the shot', 'after')):
        body = [['none' if q[name] is None else f'{q[name]:g} s', whole(q['shots_h']), whole(q['spells_h']), whole(q['lost_h']), f"{q['cycle_s']:.2f}",
                 *([whole(q['damage_h'])] if hurt else [])] for q in t[key]]
        L += [f'{title}:', table([name, 'shots/h', 'spells/h', 'deleted shots/h', 'cycle s', *['damage/h'] * hurt], body), '']
        if key == 'now':
            L[-1:] = [f"check with a clock, {k['hours']:g} h: {k['shots_h']:,.1f} +- {k['shots_se']:.1f} shots/h, "
                      f"{k['spells_h']:,.1f} +- {k['spells_se']:.1f} spells/h (standard error)", '']
    return '\n'.join(L[:-1])
