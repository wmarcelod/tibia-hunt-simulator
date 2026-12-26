import json
from math import sqrt

import numpy as np
import pytest

from tibia_hunt_sim import export
from tibia_hunt_sim.engine import run
from tibia_hunt_sim.scenario import load as scenario
from tibia_hunt_sim.supplies import (CAN_NOT, TESTED, Curve, bad_case, counters, curve, drink_rates, load, main, plan, plan_text, potion_gain, read_csv, read_curve,
                                     read_reading, replay, rounds, threshold, threshold_text)


# --- one lap and many laps -------------------------------------------------------------------------------------------------------------------------

def test_bad_case_by_hand():
    assert bad_case([10, 12]) is None
    assert bad_case([10, 12, 14]) == pytest.approx(12 + 1.8856 * 2 * sqrt(4 / 3), abs=1e-3)               # Student's t with 2 degrees of freedom, 90 %
    assert bad_case([1] * 8 + [50, 50]) == 50                                                             # here the measured value is the larger bound
    assert bad_case([7] * 5) == pytest.approx(7) and bad_case([7] * 5, laps=4) == pytest.approx(28)
    old_was_worse = [30, 31, 29, 30, 10, 11, 9, 10, 11, 9]
    assert bad_case(old_was_worse, half_life=2) < bad_case(old_was_worse) - 5


@pytest.mark.parametrize('n', [5, 8, 17])
def test_nine_of_ten_new_laps_stay_below_the_bad_case(n):
    r = np.random.default_rng(n)
    for draw, low in ((lambda s: r.normal(40, 10, s), .88), (lambda s: r.gamma(4, 10, s), .85)):          # an even use, and one with a long tail
        X, new, ten = draw((1200, n)), draw(1200), draw((1200, 10)).sum(1)
        assert low <= np.mean([y <= bad_case(x) for x, y in zip(X, new)]) <= .95
        assert low - .05 <= np.mean([y <= bad_case(x, laps=10) for x, y in zip(X, ten)]) <= .94


def test_a_bad_evening_needs_the_larger_number():
    """When all laps of a hunt are alike, the sum of N independent laps is too little and N bad laps are enough."""
    r = np.random.default_rng(1)
    X, level = r.normal(40, 8, (800, 12)), r.normal(40, 8, 800)
    ten = 10 * level
    assert np.mean([y <= bad_case(x, laps=10) for x, y in zip(X, ten)]) < .8 < .88 < np.mean([y <= 10 * bad_case(x) for x, y in zip(X, ten)])


def test_plan_by_hand():
    laps = [{'potion': 10, 'rune': 20}] * 4
    p = plan(laps, 5, {'potion': 62, 'rune': 90}, {'potion': 5}, [{'potion': 3}], [{'potion': 4}] * 3)
    a, b = p['items']['potion'], p['items']['rune']
    assert (a['bad'], a['way_in'], a['way_back'], a['leave_below'], a['bring'], a['bring_low'], a['laps_bad']) == (10, 3, 4, 19, 62, 62, 5)
    assert (b['leave_below'], b['bring'], b['laps_bad'], b['laps_mean']) == (20, 100, 4, 4)
    assert p['first'] == p['first_mean'] == 'rune' and p['check']['plan'] == {'laps': 4., 'used_up': 0.}
    t = plan_text(p)
    assert 'rune ends first: enough for 4 laps' in t and 'the ways of potion were measured less than 3 times' in t
    assert 'are not in the numbers of rune,' in t and [r.split() for r in t.splitlines() if r.startswith('rune ')][0][5:7] == ['-', '-']      # not 0
    assert 'tested with invented laps: 83' in t and 'tested with invented laps' not in plan_text(plan(laps, level=.8))


def test_not_measured_is_not_zero():
    p = plan([{'a': 6, 'b': 1}, {'a': 6}, {'a': 6, 'b': None}, {'a': 6, 'b': 0}, {'c': 0}, {'c': 0}, {'c': 0}], stock={'c': 5})
    a, b, c = (p['items'][k] for k in 'abc')
    assert (a['n'], a['mean']) == (4, 6) and (b['n'], b['mean'], b['bad'], b['bring']) == (2, .5, None, None)
    assert c['bad'] == 0 and c['laps_bad'] is None and p['first'] is None                                 # never used: it does not end
    assert 'no bad lap for b (2)' in plan_text(p)


def test_leaving_by_the_table_is_safer():
    r = np.random.default_rng(2)
    laps = [{'potion': float(v), 'rune': float(w)} for v, w in zip(r.gamma(4, 10, 20), r.gamma(9, 5, 20))]
    p = plan(laps, 8, {'potion': 400, 'rune': 5000})
    c = p['check']
    assert p['first'] == 'potion' and c['plan']['used_up'] < .1 < c['mean']['used_up'] and c['plan']['laps'] < c['mean']['laps']
    assert p['items']['potion']['bring_low'] < p['items']['potion']['bring']


def test_bad_plans_are_refused():
    for bad in (dict(want=0), dict(level=1.), dict(half_life=0), dict(stock={'gold': 3})):
        with pytest.raises(ValueError):
            plan([{'a': 1}] * 3, **bad)
    with pytest.raises(ValueError):
        plan([{'a': -1}] * 3)
    with pytest.raises(ValueError, match='no laps'):
        plan([])


# --- CSV -------------------------------------------------------------------------------------------------------------------------------------------

def test_csv(tmp_path):
    a, b = tmp_path / 'a.csv', tmp_path / 'b.csv'
    a.write_text('hunt,lap,item,used\n1,in,Mana Potion,3\n1,1,Mana Potion,30\n1,1,Mana Potion,2\n1,2,Mana Potion,41\n1,2,Rune,\n1,back,Mana Potion,9\n'
                 '2,1,Mana Potion,35\n2,1,Rune,0\n')
    u = read_csv(str(a))
    assert u.laps == [{'mana potion': 32}, {'mana potion': 41}, {'mana potion': 35, 'rune': 0}]
    assert u.way_in == [{'mana potion': 3}] and u.way_back == [{'mana potion': 9}]
    b.write_text('\ufeffLap;Item;Used\r\n1;Potion;3,5\r\n2;Potion;4\r\n', 'utf-8')                         # as a German or Brazilian spreadsheet writes it
    assert read_csv(str(b)).laps == [{'potion': 3.5}, {'potion': 4}]
    for letters in ('cp1252', 'utf-16'):                             # "CSV" and "Unicode text" of a spreadsheet on Windows
        b.write_bytes('Lap;Item;Used\r\n1;Poção;3,5\r\n'.encode(letters))
        assert read_csv(str(b)).laps == [{'poção': 3.5}]
    for text, word in (('lap,used\n1,3\n', 'item'), ('lap,item,used\n1,a,many\n', 'line 2'), ('lap,item,used\n1,a,3\n2,a,nan\n', 'line 3')):
        a.write_text(text)
        with pytest.raises(ValueError, match=word):
            read_csv(str(a))


# --- readings of tibia-vod-reader ------------------------------------------------------------------------------------------------------------------

RING = [(x, 0) for x in range(30)] + [(30, y) for y in range(20)] + [(x, 20) for x in range(30, 0, -1)] + [(0, y) for y in range(20, 0, -1)]      # 100 tiles
USED = [7, 12, 5, 9]                                                 # potions of each lap
EVEN = [10, 10, 10, 10]


def film(tmp_path, place='position', message=True, slot=(), skip=(), extra=(), name='x.jsonl', used=USED, hidden=(), said=(0, 1e9), left=100, numbers=True):
    """Laps of 100 s around a ring, two pictures per second; the potions of a lap are drunk at its 20th second and later, one every 5 s.  ``slot``: places on
    the bars that show them, ``hidden``: times in which the bars are covered, ``said``: time in which the messages can be read, ``numbers``: with their number."""
    R, shown = [], {}
    drink = {lap * 100 + 20 + 5 * i for lap, n in enumerate(used) for i in range(n)}
    for i in range(2 * (100 * len(used) + 15)):
        t = i / 2
        x, y = RING[int(t) % 100]
        if t in drink:
            left -= 1
            if message and said[0] <= t < said[1]:
                R.append({'type': 'use', 't': t, 'item': 'mana potion', 'left': left if numbers else None, 'count': 1, 'conf': .9})
        for n, (b, s) in enumerate(slot):
            if not any(a <= t < b for a, b in hidden) and not i % 2 and (was := shown.get(n, 100)) != left:
                R.append({'type': 'amount', 't': t + .5 * n, 'bar': b, 'slot': s, 'from': was, 'to': left})
                shown[n] = left
        if not any(a <= t < b for a, b in skip):
            R.append({'type': 'frame', 't': t, place: {'x': 1000 + x, 'y': 500 + y, **({'z': 9, 'conf': .9} if place == 'position' else {})}})
    p = tmp_path / name
    p.write_text('\n'.join(json.dumps(r) for r in sorted([*R, *extra], key=lambda r: r['t'])) + '\n')
    return str(p)


def column(u, item) -> list:
    return [q[item] for q in u.laps]


def test_laps_and_uses_of_a_reading(tmp_path):
    for place in ('position', 'track'):
        u = read_reading(film(tmp_path, place))
        assert column(u, 'mana potion') == USED and '4 laps of 100 s' in u.notes[0] and [b - a for _, a, b in u.times] == [100] * 4
    wrong = {'type': 'frame', 't': 150.25, 'position': {'x': 1500, 'y': 900, 'z': 9, 'conf': .9}}         # one place that was read wrong
    assert len(read_reading(film(tmp_path, extra=[wrong])).laps) == 4
    u = read_reading(film(tmp_path, skip=[(130, 160)]))                                                  # a third of the second lap is not in the video
    assert column(u, 'mana potion') == [7, 5, 9] and '1 left out' in u.notes[0]
    odd = [{'type': 'member', 't': 5, 'name': None, 'known': 7}, {'type': 'use', 't': 6, 'item': None, 'left': None, 'conf': None}, {'type': 'cut', 't': 7, 'why': ['clock']},
           {'type': 'frame', 't': 8.25, 'position': None, 'track': None, 'self': None, 'repeated': True}, {'type': 'amount', 't': 9, 'bar': 1, 'slot': 1, 'from': None, 'to': 4}]
    assert column(read_reading(film(tmp_path, extra=odd)), 'mana potion') == USED                         # records and fields of a newer reader


def test_laps_by_hand(tmp_path):
    p = film(tmp_path)
    assert column(read_reading(p, cuts=[0, 100, 200]), 'mana potion') == [7, 12]
    assert column(read_reading(p, cuts=[[0, 100], [200, 300, 400]]), 'mana potion') == [7, 5, 9]          # a break after the first lap
    assert len(read_reading(p, every=60).laps) == 6
    for bad in ([300, 200, 100, 0], [0, 100, 50, 200], [5], [0, float('nan')], [[0, 200], [100, 300]]):
        with pytest.raises(ValueError, match='times'):
            read_reading(p, cuts=bad)
    for bad in (dict(cuts=[0, 100], every=60), dict(every=0)):
        with pytest.raises(ValueError):
            read_reading(p, **bad)
    with pytest.raises(ValueError, match='from 0 to 414 s'):
        read_reading(p, cuts=[1000, 1100])
    still = tmp_path / 'still.jsonl'
    still.write_text('\n'.join(json.dumps({'type': 'frame', 't': i / 2, 'track': {'x': 0, 'y': 0}}) for i in range(400)) +
                     '\n{"type": "use", "t": 9, "item": "a", "left": 3, "count": 1}\n')
    with pytest.raises(ValueError, match='stayed within 0 tiles'):
        read_reading(str(still))
    still.write_text('{"type": "frame", "t": 1}\nnothing\n{"type": "frame", "t": 2}\n')
    with pytest.raises(ValueError, match='line 2'):
        read_reading(str(still))


def walk(*laps):
    P = np.array([(*q, 7) for lap in laps for q in lap] + [(*q, 7) for q in laps[0][:15]], float)
    return np.arange(len(P)) * 1., P


def test_a_long_lap_counts_and_a_double_one_does_not(tmp_path):
    trapped = RING[:50] + [RING[50]] * 60 + RING[50:]
    laps, seen = rounds(*walk(RING, RING, trapped, RING, RING))
    assert [round(b - a) for a, b in laps] == [100, 100, 160, 100, 100] and [b - a for a, b in seen['long']] == [160]
    t, P = walk(*[RING] * 8)
    away = np.any([(t >= 125 * k) & (t < 125 * k + 35) for k in range(1, 5)], 0)                          # in four laps another third was not seen
    laps, seen = rounds(t[~away], P[~away])
    assert seen['missed'] == 1 and all(95 <= b - a <= 105 for a, b in laps) and len(laps) == 6
    R = [json.loads(line) for line in open(film(tmp_path, used=[10] * 6))]
    for r in R:                                                      # he stands still for 60 s in lap 3, and drinks 20 more
        r['t'] += 60 * (r['t'] >= 250)
    stand = [{'type': 'frame', 't': 250 + i / 2, 'position': {'x': 1030, 'y': 500, 'z': 9}} for i in range(120)]
    more = [{'type': 'use', 't': 260 + 2 * i, 'item': 'mana potion', 'left': None, 'count': 1} for i in range(20)]
    p = tmp_path / 'long.jsonl'
    p.write_text('\n'.join(json.dumps(r) for r in sorted([*R, *stand, *more], key=lambda r: r['t'])))
    u = read_reading(str(p))
    assert [round(b - a) for _, a, b in u.times] == [100, 100, 160, 100, 100, 100] and '1 of these laps is more than 40 % longer' in u.notes[1]


def test_small_hunts_and_two_loops_through_one_corridor():
    small = [(x // 2, y) for x, y in RING if x % 2 == 0 or y % 20]                                        # 15 x 20 tiles
    assert {round(b - a) for a, b in rounds(*walk(*[small] * 8))[0]} <= {len(small), 2 * len(small)}      # laps under a minute are taken two by two
    square = lambda s: [(x, 0) for x in range(40)] + [(40, s * y) for y in range(40)] + [(x, s * 40) for x in range(40, 0, -1)] + [(0, s * y) for y in range(40, 0, -1)]
    laps, seen = rounds(*walk(*[square(1) + square(-1)] * 5))
    assert [round(b - a) for a, b in laps] == [320] * 5 and seen['loops'] == 2


def test_track_starts_again_with_each_layout(tmp_path):
    """The own place without a map is counted from 0 in each part of the video: a lap across the change does not exist."""
    p = film(tmp_path, 'track', used=EVEN * 2)
    R = [json.loads(line) for line in open(p)]
    x0, y0 = next((r['track']['x'], r['track']['y']) for r in R if r['type'] == 'frame' and r['t'] >= 430)
    for r in R:
        if r['type'] == 'frame' and r['t'] >= 430:
            r['track'] = {'x': r['track']['x'] - x0, 'y': r['track']['y'] - y0}
    parts = [{'type': 'layout', 't': 0, 'end': 430}, {'type': 'layout', 't': 430, 'end': 815}]
    open(p, 'w').write('\n'.join(json.dumps(r) for r in [*parts, *R]))
    u = read_reading(p)
    assert len(u.laps) >= 6 and {round(b - a) for _, a, b in u.times} == {100} and all(b <= 430 or a >= 430 for _, a, b in u.times)


def test_numbers_on_the_action_bars(tmp_path):
    u = read_reading(film(tmp_path, message=False, slot=[(1, 4), (3, 1)]))                                # the same item in two slots counts once
    assert column(u, '1/4') == USED and set(u.laps[0]) == {'1/4'} and '--name' in u.notes[1] and '3/1' in u.notes[1]
    u = read_reading(film(tmp_path, message=False, slot=[(1, 4)]), {'1/4': 'Mana Potion'})
    assert column(u, 'mana potion') == USED and len(u.notes) == 1
    assert set(read_reading(film(tmp_path, slot=[(1, 4)])).laps[0]) == {'mana potion'}                    # the message and the slot are the same item
    slot = lambda *V: [{'type': 'amount', 't': float(i), 'bar': 1, 'slot': 1, 'from': a, 'to': b} for i, (a, b) in enumerate(zip(V, V[1:]))]
    total = lambda *V: sum(n for _, n in counters(slot(*V))[0]['1/1'][0].drops)
    assert total(50, 49, 48, 47) == 3 and total(50, 49, 19, 48, 47, 46) == 4                              # a wrong digit in the middle
    assert total(5, 4, 3, 100, 99, 98) == 4 and total(90, 89, 88, 87, 20, 19) == 4                        # a refill, and an item that was moved away
    out, rare, _ = counters(slot(50, 49, 48))
    assert not out and rare == {'1/1': 2} and counters(slot(50, 49, 48), {'1/1': 'ring'})[0]['ring']      # with a name it counts


def test_a_message_that_was_read_for_a_short_time_does_not_hide_the_slot(tmp_path):
    u = read_reading(film(tmp_path, slot=[(1, 4)], used=EVEN, said=(0, 40)))
    assert column(u, 'mana potion') == EVEN
    u = read_reading(film(tmp_path, slot=[(1, 4)], used=EVEN, said=(0, 170), hidden=[(195, 420)]))        # each source has its laps
    assert column(u, 'mana potion')[:2] == [10, 10]
    u = read_reading(film(tmp_path, used=EVEN, said=(0, 40)))                                             # the message alone is not enough
    assert column(u, 'mana potion') == [None] * 4 and 'not measured in 4 of 4 laps' in u.notes[1]


def test_silence_is_not_zero(tmp_path):
    show = lambda *hidden: read_reading(film(tmp_path, message=False, slot=[(1, 4)], used=[10] * 6, hidden=hidden))
    u = show((400, 620))                                             # the bar is covered to the end
    assert column(u, '1/4') == [10, 10, 10, 10, None, None] and '1/4 is not measured in 2 of 6 laps' in u.notes[1]
    assert plan(u.laps)['items']['1/4']['bad'] == pytest.approx(10)
    assert column(show((195, 310)), '1/4') == [10, None, None, None, 10, 10]                              # covered in lap 3: nobody knows which lap had them
    assert column(show((0, 200)), '1/4')[:3] == [None, None, 10]
    assert column(show((180, 215), (380, 415)), '1/4') == [10] * 6                                        # short, and nothing was used
    fast = [{'type': 'amount', 't': t, 'bar': 1, 'slot': 5, 'from': 900 - t, 'to': 899 - t} for t in range(1, 415)]
    u = read_reading(film(tmp_path, message=False, slot=[(1, 4)], used=[10, 10, 0, 0], extra=fast))       # the slot beside it shows that the bar was readable
    assert column(u, '1/4') == [10, 10, 0, 0]


def test_messages_without_the_number_that_is_left(tmp_path):
    p = film(tmp_path, slot=[(1, 4)], numbers=False)
    u = read_reading(p)
    assert column(u, 'mana potion') == column(u, '1/4') == USED and 'counts twice' in ' '.join(u.notes)
    u = read_reading(p, {'1/4': 'mana potion'})
    assert u.laps == [{'mana potion': n} for n in USED] and 'counts once' in ' '.join(u.notes)
    assert column(read_reading(film(tmp_path, numbers=False, used=[5, 0, 6, 7])), 'mana potion') == [5, None, 6, 7]
    two = [{'type': 'amount', 't': t, 'bar': 3, 'slot': 1, 'from': 900 - t, 'to': 899 - t} for t in range(1, 400)]
    with pytest.raises(ValueError, match='Give them two names'):
        read_reading(film(tmp_path, slot=[(1, 4)], message=False, extra=two), {'1/4': 'potion', '3/1': 'potion'})


def test_a_slot_belongs_to_one_video(tmp_path):
    a = film(tmp_path, message=False, slot=[(1, 4)], used=EVEN, name='a.jsonl')
    b = film(tmp_path, message=False, slot=[(1, 4)], used=[2, 3, 2, 3], name='b.jsonl')
    p = plan(load([a, b]).laps)
    assert {k: (q['n'], q['mean']) for k, q in p['items'].items()} == {'a.jsonl:1/4': (4, 10), 'b.jsonl:1/4': (4, 2.5)}
    u = load([a, b], {'a.jsonl:1/4': 'potion', 'b.jsonl:1/4': 'rune'})
    assert [set(q) for q in u.laps] == [{'potion'}] * 4 + [{'rune'}] * 4
    u = load([a, b], {'1/4': 'potion'})
    assert column(u, 'potion') == [*EVEN, 2, 3, 2, 3] and 'was used in all 2 readings' in u.notes[-1]
    with pytest.raises(ValueError, match='twice'):
        load([a, a])
    change = [{'type': 'layout', 't': 0, 'end': 200}, {'type': 'layout', 't': 200, 'end': 415}]
    other = [{'type': 'amount', 't': 201. + 2 * i, 'bar': 1, 'slot': 4, 'from': 700 - i, 'to': 699 - i} for i in range(100)]
    R = [r for r in map(json.loads, open(a)) if r['type'] == 'frame' or r['t'] < 200]
    open(a, 'w').write('\n'.join(json.dumps(r) for r in sorted([*change, *R, *other], key=lambda r: r['t'])))
    u = read_reading(a)                                              # and to one layout of the video
    assert column(u, '1/4')[:2] == [10, 10] and column(u, '1/4 part 2')[2:] == pytest.approx([50, 50], abs=1) and column(u, '1/4 part 2')[0] is None


def test_the_laps_and_potions_of_a_simulated_hunt(tmp_path):
    r = run(scenario('solo-loop'), 3, 9, record=export.FPS)
    p = str(tmp_path / 'sim.jsonl')
    export.write(r, p, 'paladin')
    u = read_reading(p)
    true = [a['seconds'] for a in r.laps]
    drunk = sum(c['kind'] == 'potion' and c['who'] == 'paladin' for c in r.record['casts'])
    assert abs(len(u.laps) - len(true)) <= 1 and abs(float(u.notes[0].split(' of ')[1].split()[0]) - np.median(true)) <= 5
    assert .75 * drunk < sum(sum(q.values()) for q in u.laps) <= drunk and len(u.notes) == 1              # in a simulation nothing is missed


# --- the restore -----------------------------------------------------------------------------------------------------------------------------------

GAIN, WAIT = 1.6, 420.                                               # % of the mana that a potion of the first player gives, s until the restore is ready again


def player(limit, seed, minutes=50, cooldown=WAIT, worse=1.):
    """An invented player whose rules are known: the loss comes in waves, he drinks faster below 40 %, not above 80 %, and restores below ``limit``.
    ``worse``: factor for every loss."""
    r, n = np.random.default_rng(seed), minutes * 120
    k = np.arange(n) / 2
    loss = worse * np.maximum(0, .6 + .42 * np.sin(k / 130 + seed) + .14 * np.sin(k / 41)) * .5 * r.gamma(3, 1 / 3, n)
    luck, m, last, M, P, U = r.random(n), 100., -1e9, [100.], [0], []
    for i in range(n):
        drink = int(luck[i] < (.6 if m < 40 else .25 if m < 80 else 0) / 2)
        m, t = min(100., max(0., m - loss[i] + GAIN * drink)), (i + 1) / 2
        if limit is not None and m < limit and t - last >= cooldown:
            m, last = 100., t
            U.append(t)
        M.append(m)
        P.append(drink)
    return np.arange(n + 1) / 2, np.array(M), np.array(P), U


def second(limit, seed, minutes=50, cooldown=WAIT, worse=1.):
    """Another one, who fits the replay less well: he drinks by a smooth curve of the mana, a potion gives 1.7 to 2.9 %, the losses come in bursts, he needs 1.5 s
    until he uses the restore, and the readings have an error of .4 points.  -> the same, with these errors, and the true mana."""
    r, n = np.random.default_rng(5000 + seed), minutes * 120
    k = np.arange(n) / 2
    loss = worse * np.where(np.sin(k / 80 + seed) + np.sin(k / 29) > -.4, r.gamma(1.3, .35, n), r.gamma(1, .1, n)) * (1 + .4 * np.sin(k / 350 + seed))
    luck, pot, error = r.random(n), r.uniform(1.7, 2.9, n), r.normal(0, .4, n + 1)
    m, last, below, M, P, U = 95., -1e9, None, [95.], [0], []
    for i in range(n):
        drink = int(luck[i] < np.clip((84 - m) / 60, 0, 1) * .35)
        m, t = min(100., max(0., m - loss[i] + pot[i] * drink)), (i + 1) / 2
        below = None if limit is None or m >= limit else t if below is None else below
        if below is not None and t - last >= cooldown and t - below >= 1.5:
            m, last, below = 100., t, None
            U.append(t)
        M.append(m)
        P.append(drink)
    return np.arange(n + 1) / 2, np.clip(M + error, 0, 100), np.array(P), U, np.array(M)


def test_replay_finds_what_the_other_rule_would_have_done():
    """The truth is known here: the same player and the same losses, played again with the other rule."""
    same, far = 0, []
    for was in (55, 35):
        for seed in range(4):
            t, m, p, u = player(was, seed)
            c = curve(t, m, p)
            assert t[c.restored].tolist() == u                                                            # every restore was found, and nothing else
            for q in threshold(c, (20, 35, 45, 55), cooldown=WAIT, potion=GAIN)['rows']:
                _, M, _, U = player(q['limit'], seed)
                same, far = same + (q['used'] == len(U)), [*far, q['lowest'] - M.min()]
                assert abs(q['used'] - len(U)) <= 2
    assert len(far) == 40 and same >= 28 and np.mean(np.abs(far) <= 5) >= .75 and max(far) < 20


def miss(who, was, seed, price=0.) -> tuple[float, float]:
    """The lowest mana that ``threshold`` gives for its own advice minus the true one: with the recorded losses, and with 25 % larger ones.
    ``price`` of a restore; a potion then costs a hundredth of it."""
    q = who(was, seed, 60)
    r = threshold(curve(*q[:3]), cooldown=WAIT, price=price, potion_price=price / 100)
    if r['pick'] is None:
        return np.nan, np.nan
    limit = None if r['pick'] == 'never' else r['pick']
    low = lambda worse: (lambda q: q[4] if who is second else q[1])(who(limit, seed, 60, worse=worse)).min()
    return next(x['lowest'] for x in r['rows'] if x['limit'] == limit) - low(1.), r['pick_harder'] - low(1.25)


def test_how_far_the_advice_is_from_the_truth():
    """A small part of the sample behind ``TESTED``; run this file as a program for all of it."""
    D = np.array([miss(who, was, seed) for who in (player, second) for was in (55, 35) for seed in range(3)])
    D = D[~np.isnan(D[:, 0])]
    assert len(D) >= 9 and np.mean(np.abs(D[:, 0]) <= 5) >= .5 and np.mean(np.abs(D[:, 1]) <= 10) >= .5 and D.max() < 30 and D.min() > -20


def test_how_good_it_is_is_said_only_for_the_tested_case():
    t, m, p, _ = player(55, 1)
    with_potions, without = threshold(curve(t, m, p), cooldown=WAIT), threshold(curve(t, m), cooldown=WAIT, floor_=0)
    assert TESTED in threshold_text(with_potions)
    others = dict(harder=1.5, floor_=0), dict(floor_=5), dict(gives=60, floor_=0), dict(price=100, potion_price=1)
    for r in (without, *(threshold(curve(t, m, p), cooldown=WAIT, **q) for q in others)):
        assert TESTED not in threshold_text(r) and 'was not tested for this case' in threshold_text(r)


def test_replay_of_the_recorded_rule_gives_the_recorded_curve():
    t, m, p, u = player(55, 2)
    c = curve(t, m, p, u)
    q = replay(c, 55., cooldown=WAIT, potion=GAIN, rates=drink_rates([c])[0])
    assert q['used'] == pytest.approx(u, abs=2) and abs(q['extra']) <= 8 and np.abs(q['mana'] - m).mean() < 1.5
    assert replay(Curve(c.t, c.mana, None, np.zeros(len(t), bool)), None)['mana'].tolist() == pytest.approx(m.tolist())
    assert replay(c, None, harder=1.5)['mana'].min() < replay(c, None)['mana'].min() + 1e-9


def test_what_a_potion_gives_and_how_fast_he_drinks():
    C = [curve(t, m, p) for t, m, p, _ in (player(55, s) for s in range(3))]
    gain, error, n = potion_gain(C)
    assert abs(gain - GAIN) < .08 and error < .05 and n > 1000
    rate, seconds, _ = drink_rates(C)
    assert abs(rate[9] - .25) < .06 and abs(rate[12] - .25) < .06 and abs(rate[7] - .6) < .1 and rate[-1] == 0 and rate[0] == rate[np.flatnonzero(seconds >= 60)[0]]
    assert potion_gain([curve([0, 1, 2], [50, 49, 48], [0, 1, 0])]) is None


def test_potions_that_were_not_readable_are_not_counted_as_none():
    C = []
    for seed in range(4):
        t, m, p, _ = player(55, seed)
        C.append(curve(t, m, np.where((t // 300) % 2 == 0, p, np.nan)))                                   # five minutes readable, five minutes not
    _, seconds, seen = drink_rates(C)
    assert seconds.sum() == pytest.approx(4 * 1500, rel=.02) and seen[8:16].sum() / seconds[8:16].sum() == pytest.approx(.25, abs=.03)
    r = threshold(C[-1], cooldown=WAIT)
    assert r['potion_share'] == pytest.approx(.5, abs=.02) and 'readable in 50 % of this time' in threshold_text(r)
    assert curve(t, m, np.full(len(t), np.nan)).potions is None


def test_limits_below_the_recorded_mana_are_marked_as_a_guess():
    t, m, p, _ = player(65, 1, cooldown=0)                           # he never had less than 64 %
    r = threshold(curve(t, m, p), (20, 65), potion=GAIN, cooldown=0)
    never, low, high = r['rows']
    assert never['guessed_s'] > 1000 and high['guessed_s'] <= 60 and r['pick'] == 65
    assert 'not measured' in threshold_text(r)


def test_curve_repairs_wrong_readings_and_finds_the_restore():
    t = np.arange(12) / 2
    c = curve(t, [80, 79, 8, 8, 79, 78, 40, 39, 100, 99, 98, 98])
    assert c.mana.tolist() == [80, 79, 79, 79, 79, 78, 40, 39, 100, 99, 98, 98] and np.flatnonzero(c.restored).tolist() == [8]
    c = curve(t, [30, 29, 28, 27, 26, 41, 40, 39, 38, 37, 36, 35], restored=[2.4])                       # a food that gives 15 %: only with its time
    assert np.flatnonzero(c.restored).tolist() == [5]
    assert np.flatnonzero(curve(t, [44, 43, 42, 20, 62, 61, 60, 59, 58, 57, 56, 55]).restored).tolist() == [4]                         # a hit just before it
    c = curve(t, [70, 69, 0, .1, .1, 0, .1, 0, .2, 60, 59, 58], [0, 1, 0, 0, 0, 0, 0, 0, 0, 2, 0, 0])     # the number is covered for 3.5 s: only its last digits
    assert c.mana.tolist() == [70, 69, 60, 59, 58] and not c.restored.any() and c.potions.tolist() == [0, 1, 2, 0, 0] and '(7)' in c.notes[0]
    assert curve(t, [9, 5, 2, 0, 0, 2, 4, 6, 7, 9, 11, 12]).mana.min() == 0                               # really empty
    c = curve(t, [30, 29, 28, 27, 26, 25, 24, 23, 22, 21, 20, 19], restored=[2.4, 9])
    assert not c.restored.any() and '2 of 2 restores' in c.notes[0]


def test_the_full_mana_is_never_guessed_in_silence():
    c = curve([0, 1, 2], [400, 200, 100])
    assert c.mana.tolist() == [100, 50, 25] and 'the highest mana, 400, counts as full mana' in c.notes[0]
    c = curve([0, 1], [400, 200], full=800)
    assert c.mana.tolist() == [50, 25] and not c.notes and not curve([0, 1], [90, 80]).notes
    with pytest.raises(ValueError, match='can not be 300'):
        curve([0, 1], [400, 200], full=300)
    for bad in (([0, 0], [1, 2]), ([0], [1]), ([0, 1], [-1, 2])):
        with pytest.raises(ValueError):
            curve(*bad)


def test_cost_floor_and_wrong_input():
    c = curve(*player(55, 3)[:3])
    r = threshold(c, (20, 35, 55), cooldown=WAIT, potion=GAIN, price=100, potion_price=1, floor_=15.)
    assert [q['limit'] for q in r['rows']] == [None, 20, 35, 55] and r['rows'][3]['cost_h'] > r['rows'][1]['cost_h'] and r['pick'] in (20, 35)
    picked = next(q for q in r['rows'] if q['limit'] == r['pick'])
    assert picked['lowest'] >= 15 and r['pick_harder'] < picked['lowest'] and 'Cheapest' in threshold_text(r)
    assert threshold(curve(*player(None, 1)[:3]), (20,), cooldown=WAIT, potion=GAIN, floor_=1.)['pick'] == 'never'
    assert threshold(c, (90,), cooldown=WAIT, potion=GAIN, floor_=99.)['pick'] is None
    for bad in (dict(limits=(0,)), dict(limits=()), dict(harder=.5), dict(floor_=100.), dict(price=-1), dict(price=float('nan')), dict(cooldown=float('inf'))):
        with pytest.raises(ValueError):
            threshold(c, **{'cooldown': WAIT, **bad})
    assert threshold(curve([0, 1, 2, 9, 10], [60, 50, 40, 90, 89]), cooldown=0)['unclear'] == 1           # a rise that nobody saw
    assert threshold(curve([0, 1, 2, 3, 4], [60, 50, 40, 90, 89], restored=[]), cooldown=0)['unclear'] == 1                            # and one that is not marked
    with pytest.raises(ValueError, match='not a curve'):
        threshold(curve([0, 100, 200], [90, 80, 70]), cooldown=0)


# --- the command -----------------------------------------------------------------------------------------------------------------------------------

def command(capsys, *argv, code=0) -> str:
    assert main(list(argv)) == code
    t = capsys.readouterr()
    return t.err if code else t.out


def test_plan_command(capsys, tmp_path):
    p = film(tmp_path)
    t = command(capsys, 'plan', p, '--laps', '6', '--have', 'mana=100', '--way-back', 'potion=8')
    assert '4 laps of 100 s' in t and 'for 6 laps' in t and 'mana potion ends first' in t and 'random order' in t
    d = json.loads(command(capsys, 'plan', p, '--json', '--keep', 'mana potion=5'))
    assert d['items']['mana potion']['mean'] == sum(USED) / 4 and d['items']['mana potion']['keep'] == 5
    assert "'gold' is not an item" in command(capsys, 'plan', p, '--have', 'gold=3', code=2)
    for bad in ('mana', 'mana=inf', 'mana=nan'):
        assert 'ITEM=NUMBER' in command(capsys, 'plan', p, '--have', bad, code=2)
    assert 'must grow' in command(capsys, 'plan', p, '--cuts', '300,200,100', code=2) and 'not both' in command(capsys, 'plan', p, '--cuts', '0,100', '--every', '1', code=2)
    assert '3 laps' in command(capsys, 'plan', p, '--cuts', '0,100;200,300,400') and 'BAR/SLOT=ITEM' in command(capsys, 'plan', p, '--name', 'soup=mana', code=2)
    assert 'single file' in command(capsys, 'plan', p, p, '--cuts', '0,100', code=2)
    assert command(capsys, 'plan', str(tmp_path / 'none.csv'), code=2)


def test_low_mana_that_is_taken_as_wrong_is_said():
    t = np.arange(5) / 2
    note = lambda m, **k: ' '.join(q for q in curve(t[:len(m)], m, **k).notes if 'low value' in q)
    n = note([55, 40, 18, 52, 51])
    assert n.startswith('1 low value for up to 2 s') and 'The lowest was 18 %' in n and 'too optimistic' in n and curve(t, [55, 40, 18, 52, 51]).mana.min() > 18
    assert not note([55, 40, 18, 52, 51], restored=[1.2]) and curve(t, [55, 40, 18, 52, 51], restored=[1.2]).mana.min() == 18       # just before a restore low mana is real
    assert not note([55, 54, 90, 53, 52]) and not note([55, 54, 53, 52, 51])


@pytest.mark.parametrize('what', ['--have', '--keep', '--way-in', '--way-back'])
def test_a_number_of_items_below_zero_is_refused(capsys, tmp_path, what):
    p = tmp_path / 'laps.csv'
    p.write_text('lap,item,used\n' + ''.join(f'{i},mana potion,{50 + i}\n' for i in range(1, 6)))
    assert f'{what} mana potion=-5: the number must be 0 or more' in command(capsys, 'plan', str(p), '--laps', '5', what, 'mana potion=-5', code=2)


def test_restore_command(capsys, tmp_path):
    t, m, p, u = player(55, 0)
    a, b = tmp_path / 'mana.csv', tmp_path / 'mana.jsonl'
    a.write_text('t,mana,potions\n' + ''.join(f'{x},{120 * y:.0f},{z}\n' for x, y, z in zip(t, m, p)))
    seen = lambda x, y, z: [{'type': 'frame', 't': x, 'self': {'mana_pct': round(y, 1), 'conf': .3, 'mana_conf': .9}},
                            *[{'type': 'use', 't': x, 'item': 'great mana potion', 'left': None}] * z]
    b.write_text('\n'.join(json.dumps(r) for q in zip(t, m, p) for r in seen(*q)))
    wait = ('--cooldown', '420')
    assert np.abs(read_curve(str(a)).mana - read_curve(str(b)).mana).max() < .1 and read_curve(str(b)).potions.tolist() == p.tolist()
    s = command(capsys, 'restore', str(a), '--at', '20,35,55', '--price', '100', '--potion-price', '1', *wait)
    assert f'Restores that were found: {len(u)}' in s and 'cost/h' in s and CAN_NOT in s and '12,000, counts as full mana' in s
    d = json.loads(command(capsys, 'restore', str(b), '--at', '30', '--potion-gives', '1.6', '--json', *wait))
    assert d['adapt'] and d['recorded']['used'] == len(u) and [q['limit'] for q in d['rows']] == [None, 30] and d['notes'][-1] == CAN_NOT
    assert "no use of 'soup' was read" in command(capsys, 'restore', str(b), '--restore', 'soup', *wait, code=2)
    a.write_text('t,mana\n0,90\n1,80\n2,70\n')
    assert 'No mana potions were read' in command(capsys, 'restore', str(a), *wait)
    a.write_text('t,mana,potions\n0,90,0\n1,,2\n2,80,1\n3,70,\n4,60,0\n')                                # potions of a line without mana, and a line without potions
    assert read_curve(str(a)).potions.tolist() == pytest.approx([0, 3, np.nan, 0], nan_ok=True)
    left = iter(np.arange(9000, 0, -1).tolist())
    slot = lambda x, n: {'type': 'amount', 't': x, 'bar': 1, 'slot': 4, 'from': n, 'to': n - 1}
    b.write_text('\n'.join(json.dumps(r) for x, y, z in zip(t, m, p) for r in [*seen(x, y, 0), *(slot(x, next(left)) for _ in range(z))]))
    s = command(capsys, 'restore', str(b), *wait)
    assert 'the numbers of these slots changed: bar/slot 1/4' in s and '--name "1/4=mana potion"' in s
    assert 'One potion gives 1.' in command(capsys, 'restore', str(b), '--name', '1/4=mana potion', *wait)
    with pytest.raises(SystemExit):                                  # nobody but the player knows the item
        main(['restore', str(b)])


if __name__ == '__main__':                                           # the whole sample behind TESTED: python tests/test_supplies.py
    for price in (0, 100):
        D = np.array([miss(who, was, seed, price) for who in (player, second) for was in (55, 35) for seed in range(100, 140)])
        for name, d, near in (('the same losses', D[:, 0], 5), ('25 % larger losses', D[:, 1], 10)):
            d = d[~np.isnan(d)]
            print(f'{"with" if price else "no"} prices, {name}: {(np.abs(d) <= near).sum()} of {len(d)} within {near} points, highest {d.max():+.1f}, lowest {d.min():+.1f}', flush=True)
