import math
from dataclasses import replace

import numpy as np
import pytest

from tibia_hunt_sim.cycle import Cycle, damage, rates, simulate, tables, tables_text

SAMPLES = np.random.default_rng(3)
CASES = [Cycle(), Cycle(limit=.4), Cycle(delay=math.inf, limit=.1), Cycle(delay=.3, limit=.2), Cycle(limit=.02), Cycle(spells=.7, limit=.5),
         Cycle(spells=0), Cycle(wait=0, limit=.5),
         Cycle(delay=list(SAMPLES.lognormal(math.log(.2), .5, 300)), wait=list(SAMPLES.exponential(.1, 400)), limit=.35, spells=.8)]


@pytest.mark.parametrize('c', CASES)
def test_closed_form_and_clock_agree(c):
    a, b = rates(c), simulate(c, hours=70, seed=1)
    for k in ('shots', 'spells', 'lost'):
        assert abs(a[k + '_h'] - b[k + '_h']) <= 4 * b[k + '_se'] + .05
    assert a['shots_h'] + a['lost_h'] == pytest.approx(3600 / a['cycle_s'])             # every cycle has one shot, or loses it


def test_a_perfect_rhythm_and_a_plain_delay():
    assert rates(Cycle(delay=0, wait=0, late=0))['shots_h'] == pytest.approx(1800)
    q = rates(Cycle(delay=.2, wait=0, late=0))
    assert q['shots_h'] == q['spells_h'] == pytest.approx(3600 / 2.2) and q['lost_h'] == pytest.approx(0)


def by_hand(waits, delay, limit, ticks=1000):
    """The rule once more with a clock of 10 ms and a player who looks at it: hundredths of a second, one wait after the other."""
    shots = spells = i = 0
    timer, seen, t = 0, None, 0
    while i < len(waits):
        t += 1
        timer += 1
        over = timer - 200                                           # since the shot was possible
        if over >= waits[i] and seen is None:
            shots, seen = shots + 1, t
        if over >= limit or (seen is not None and t - seen >= delay):
            spells, timer, seen, i = spells + 1, 0, None, i + 1
    return shots * 360000 / t, spells * 360000 / t


def test_against_a_clock_that_ticks():
    waits = [3, 7, 0, 90, 12, 5, 33, 1, 2, 60]
    for delay, limit in ((20, 200), (20, 40), (5, 8), (50, 30)):
        shots, spells = by_hand(waits, delay, limit)
        q = rates(Cycle(delay=delay / 100, wait=[w / 100 for w in waits], limit=limit / 100))
        assert (q['shots_h'], q['spells_h']) == (pytest.approx(shots), pytest.approx(spells))


def test_what_each_setting_does():
    c = Cycle(limit=.6)
    assert rates(replace(c, delay=.05))['shots_h'] > rates(c)['shots_h'] > rates(replace(c, delay=.4))['shots_h']
    assert rates(replace(c, limit=1.))['lost_h'] < rates(c)['lost_h'] and rates(replace(c, limit=1.))['spells_h'] < rates(c)['spells_h']
    assert rates(replace(c, late=.2))['shots_h'] < rates(c)['shots_h']
    q = rates(c)
    assert damage(q, 10, 20) == pytest.approx(10 * q['shots_h'] + 20 * q['spells_h'])


def test_bad_values_are_refused():
    for bad in (dict(delay=-1), dict(late=1.5), dict(wait=[]), dict(delay=math.inf), dict(wait=[.1, math.inf]), dict(period=0)):
        with pytest.raises(ValueError):
            Cycle(**bad)


def test_tables():
    t = tables(Cycle(limit=.6), shot=4000, spell=5000, hours=5)
    assert [q['limit'] for q in t['limit']][0] > .2 and t['limit'][-1]['limit'] is None and t['now'][0]['damage_h'] > 1e7
    s = tables_text(t)
    assert 'none' in s and 'damage/h' in s and f"{t['now'][0]['shots_h']:,.0f}" in s
    assert 'damage' not in tables_text(tables(Cycle(limit=.6), hours=5))
