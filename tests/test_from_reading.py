"""A simulated hunt is written as a reading and made into a scenario again, so the truth is known: the original scenario."""
import gzip
import json
import random
import re

import pytest

from tibia_hunt_sim import export, from_reading as fr, hunt_data
from tibia_hunt_sim.engine import Result, Run, run
from tibia_hunt_sim.scenario import load

MOVED = 31000                                                        # the map of the reading begins far away from 0, as in the game


def rough(rows, seed=1):
    """Nearer to a real reading: a lost monster comes back with a new number, labels are sometimes one tile off, players are sometimes hidden."""
    R, last, number, new = random.Random(seed), {}, {}, 5000
    for q in rows:
        if q['type'] == 'frame':
            C = []
            for c in q['creatures']:
                if c['kind'] == 'monster':
                    k = c['id']
                    if q['t'] - last.get(k, -9) > 1.6:
                        new += 1
                        number[k] = new
                    last[k], c['id'] = q['t'], number[k]
                    if R.random() < .1:
                        c['x'] += R.choice((-1, 0, 1))
                elif (c['x'] or c['y']) and R.random() < .1:
                    continue
                C.append(c)
            q['creatures'] = C
            q['position']['x'] += MOVED
            q['position']['y'] += MOVED
        yield q


def copy(rows):
    return json.loads(json.dumps(rows))


def square(side=30, laps=4, speed=5, other_floor=False, step=.5):
    """A small reading: a paladin runs round a square, always over the same tiles, and stands 15 s in every corner beside three monsters, which die.
    ``other_floor``: the last side of the square is on another floor."""
    corner = [(0, 0), (side, 0), (side, side), (0, side)]
    yield {'type': 'meta', 't': 0., 'format': 2, 'fps': 1 / step}
    yield {'type': 'layout', 't': 0., 'me': 'Some Paladin', 'players': ['Some Paladin'], 'monsters': ['Crawler']}
    k = number = 0

    def picture(x, y, z, monsters):
        nonlocal k
        k += 1
        return {'type': 'frame', 't': k * step, 'position': {'x': MOVED + x, 'y': MOVED + y, 'z': z, 'conf': .9}, 'creatures': [
            {'id': i, 'kind': 'monster', 'name': 'Crawler', 'x': dx, 'y': 0, 'hp': h, 'conf': .9} for i, dx, h in monsters]}
    for n in range(4 * laps + 1):
        (x, y), (u, v) = corner[n % 4], corner[(n + 1) % 4]
        number += 3
        for i in range(round(15 / step)):
            yield picture(x, y, 7, [(number + m, m - 1 or 2, max(5, 100 - 7 * i * step)) for m in range(3)])
            if i % round(2 / step) == 0:
                yield {'type': 'cast', 't': k * step, 'who': 'Some Paladin', 'spell': 'exevo mas san', 'conf': .9}
        for i in range(1, side // speed):
            yield picture(x + (u - x) * i * speed // side, y + (v - y) * i * speed // side, 8 if other_floor and n % 4 == 3 else 7, [])


@pytest.fixture(scope='module')
def hunt():
    return run(load('party-circuit'), 1, 14, 3, record=export.FPS)   # on 7 of the seeds 1 to 14 a long wait on the way is taken for one more place


@pytest.fixture(scope='module')
def rows(hunt):
    return list(rough(export.records(hunt, 'druid', .3)))


@pytest.fixture(scope='module')
def reading(rows):
    return fr.read(rows)


@pytest.fixture(scope='module')
def solo():
    return list(rough(export.records(run(load('solo-loop'), 8, 12, 3, record=export.FPS), 'paladin', .3)))   # on some seeds a wait on the way becomes an eighth place


def truth(name='party-circuit'):
    """-> (scenario, floor tile -> letter of the map, place -> tile), all moved like the reading."""
    T = load(name)
    at = {(x + MOVED, y + MOVED): c for y, l in enumerate(T['map']['rows']) for x, c in enumerate(l) if c not in '# '}
    return T, at, {c: q for q, c in at.items() if c.isalpha()}


def test_map_is_where_somebody_stood(reading):
    _, floor, _ = truth()
    b = fr.board(reading)
    assert len(b.seen - set(floor)) <= .02 * len(b.seen) and len(b.floor & set(floor)) > .7 * len(floor)
    assert all((x - 1, y) in b.floor and (x + 1, y) in b.floor or (x, y - 1) in b.floor and (x, y + 1) in b.floor or
               sum((x + i, y + j) in b.floor for i in (-1, 0, 1) for j in (-1, 0, 1)) >= 5 for x, y in b.filled)
    assert not b.filled & b.seen and all(p.place in b.floor for p in reading.pictures)


def test_fast_walk_is_joined_and_lonely_floor_is_left_out():
    P = [fr.Picture(k / 2, 0, (4 * k, 0), {'me': (4 * k, 0)}, [(1, 'Crawler', (50, 50), 100.)]) for k in range(4) for _ in range(3)]
    b = fr.board(fr.Reading(.5, 'me', P, [], ['me']))
    assert b.seen == {(0, 0), (4, 0), (8, 0), (12, 0)} and b.floor == {(x, 0) for x in range(13)} and b.away == 1


def test_holes_and_corners_are_filled_but_no_wall_of_two_tiles():
    room = {(x, y) for x in range(9) for y in range(9)}
    assert fr._holes(room - {(4, 4), (4, 5), (5, 4), (5, 5)}) == {(4, 4), (4, 5), (5, 4), (5, 5)}, 'nobody stood in the middle'
    two = {(x, y) for x, y in room if x not in (4, 5)}
    assert fr._holes(two) == set() and fr._holes({q for q in room if q[0] != 4}) == {(4, y) for y in range(9)}
    stairs = {(x, y) for x in range(12) for y in range(12) if x + y < 12}
    assert fr._holes(stairs) == set(), 'a slope stays a slope'


def test_the_way_that_was_walked_is_open_on_a_round():
    """The two ends of a hole are connected the long way round, so a look at the connected parts is not enough."""
    d, report = fr.draft(fr.read(square()))
    ways = [fr._steps(d.floor, a)[b] for a, b in zip(d.places, d.places[1:] + d.places[:1])]
    assert ways == [30] * 4 and report['map']['joined'] >= 80 and report['laps'] == {'n': 4, 'exact': 4, 'other_stops': 0}
    assert not any('way' in n for n in report['notes'])


def test_short_reading_has_no_way_that_is_much_longer_than_the_walk(solo):
    """Here one corridor of the round was walked twice, over the same tiles."""
    r = fr.read(q for q in solo if q['t'] <= 180)
    d, _ = fr.draft(r)
    _, floor, _ = truth('solo-loop')
    for a, b in zip(d.places, d.places[1:] + d.places[:1]):
        assert fr._steps(d.floor, a)[b] <= 1.5 * fr.far(a, b) + 10
    b = fr.board(r)
    assert len(b.joined & set(floor)) >= .85 * len(b.joined) > 10


def test_leader_in_front_of_unknown_floor():
    P = [fr.Picture(k / 2, 0, (min(k, 6), 0), {'me': (min(k, 6), 0), 'Some Knight': (12, 2)}, []) for k in range(12)]
    b = fr.board(fr.Reading(.5, 'me', P, [], ['me', 'Some Knight']), [(12, 2)])
    assert (12, 2) in b.seen and 5 == len(b.joined) and b.away == 0 and len(fr._steps(b.floor, (0, 0))) == len(b.floor)


def test_side_on_another_floor():
    """The map cannot have the way: a note when the long way round can be simulated, else an error that says what to do."""
    d, report = fr.draft(fr.read(square(other_floor=True)))
    long = 'from D to A the way on the map has 8. tiles, but the places are only 30 tiles apart and nobody was seen walking'
    assert any(re.match(long, n) for n in report['notes'])
    with pytest.raises(ValueError, match=r'nobody was seen walking from D \(2,61\) to A \(2,1\) .*Use a longer part'):
        fr.draft(fr.read(square(60, other_floor=True)))


def test_few_laps():
    """With two laps a box place needs a stop in both; with one lap nobody can tell, and the report says so."""
    r = fr.read(square(laps=2))
    S = fr.stops(r, 'Some Paladin')
    extra = fr.Stop(S[1].last + 3, S[1].last + 12, (r.pictures[0].place[0] + 30, r.pictures[0].place[1] + 15), True, True, 3)
    assert len(fr.route_of(r, sorted([*S, extra], key=lambda s: s.first), 70.).places) == 4
    for laps, text in ((1, 'only 1 full lap: every single stop'), (2, 'only 2 full laps: a box that he skipped')):
        _, report = fr.draft(fr.read(square(laps=laps)))
        assert report['laps']['n'] == laps == report['reading']['lap_s'][1] and any(text in n for n in report['notes'])


def test_route_of_the_leader(reading):
    T, _, place = truth()
    lap = fr.median(fr.lap_seconds(reading))
    W = fr.route_of(reading, fr.stops(reading, 'Sim Knight'), lap)
    found = [min(place, key=lambda c: fr.far(place[c], p.tile)) for p in W.places]
    n = T['route'].index(found[0])
    assert found == T['route'][n:] + T['route'][:n], 'the same places in the same order'
    assert all(fr.far(place[c], p.tile) <= 2 for c, p in zip(found, W.places)) and len(W.laps) >= 2 and 180 < lap < 235


def test_route_with_two_moments_and_too_many_places():
    def route(order, laps=4):
        T = [(10 * n, (20 * c, 0)) for n, c in enumerate(order * laps + order[:1])]
        r = fr.Reading(1., 'me', [fr.Picture(k, 0, None, {}, []) for k in range(T[-1][0] + 9)], [], ['me'])
        return fr.route_of(r, [fr.Stop(t, t + 5, q, True, True, 3) for t, q in T], 10. * len(order))
    W = route([0, 1, 2, 3, 1, 4, 5, 6])
    assert sorted(p.tile[0] // 20 for p in W.places) == [0, 1, 1, 2, 3, 4, 5, 6] and W.exact == len(W.laps) >= 2, 'one place at two moments of the lap'
    assert W.single is None
    W = route(list(range(28)))
    assert len(W.places) == 26 and W.left == 2 and [p.seconds[0] for p in W.places] == [5] * 26


def test_habits_of_the_players(reading):
    T, _, _ = truth()
    S = fr.stops(reading, 'Sim Knight')
    for n in 'paladin', 'druid', 'sorcerer', 'monk':
        f, true = fr.follow_of(fr.habits(reading, S, 'Sim Knight', 'Sim ' + n.title())), T['players'][n]['follow']
        assert f['distance'] == true['distance'] and abs(f['leave_delay_s'] - true['leave_delay_s']) < 1, n


def test_attack_order_and_cooldown(reading, hunt):
    true = load('party-circuit')['players']['druid']['cooldowns']['exevo fur tera']
    a = fr.attack_order(reading, .3)
    assert {q['spell'] for q in a['order']} == {'exevo tera hur', 'exevo fur tera'} and a['order'][-1]['min_targets'] == 1
    assert a['in_turn'] == [('exevo tera hur', 'exevo fur tera')], 'strictly in turn: nobody can see which one comes first in the list'
    assert a['cooldowns']['exevo fur tera'] == true and 'exevo tera hur' not in a['cooldowns'], 'shorter than the 6 s of the table'
    assert not a['unknown'] and min(a['casts'].values()) > 100
    assert abs(fr.measure(reading, 'Sim Knight')['attack_s'][0] - hunt.metrics['druid.attack_interval_s']) < .1, 'better than 0.5 s, the time between pictures'


def test_order_of_two_spells():
    P = [fr.Picture(k / 2, 0, (0, 0), {'me': (0, 0)}, [(n, 'Crawler', (3, n), 100.) for n in range(-1, 2)]) for k in range(400)]
    C = [(t0 + dt, 'me', w, None) for t0 in range(0, 200, 10) for dt, w in ((0, 'exevo tera hur'), (2, 'exevo fur tera'), (6, 'exori strange'))]
    a = fr.attack_order(fr.Reading(.5, 'me', P, [*C, (3., 'me', 'exevo pan', None), (3., 'Some Druid', 'exevo fur tera', None)], ['me']), 0.)
    assert [q['spell'] for q in a['order'][:2]] == ['exevo tera hur', 'exevo fur tera'] and not a['in_turn'] and a['cooldowns'] == {}
    assert a['casts'] == {'exevo tera hur': 20, 'exevo fur tera': 20} and a['unknown'] == {'exori strange': 20} and a['order'][0]['min_targets'] == 3
    C = [(t0 + dt, 'me', ('exevo tera hur', 'exevo fur tera')[(k + i) % 2], None) for k, t0 in enumerate(range(0, 200, 10)) for i, dt in enumerate((0, 2))]
    assert len(fr.attack_order(fr.Reading(.5, 'me', P, C, ['me']), 0.)['in_turn']) == 1, 'each one was first in half of the cases'


@pytest.mark.parametrize('first', ['exevo tera hur', 'exevo fur tera'])
def test_a_spell_that_waits_for_monsters_keeps_its_place(first):
    """The first spell of the list wants 4 monsters.  In small boxes the other one is cast while the first is ready: this says nothing about their order."""
    second, = {'exevo tera hur', 'exevo fur tera'} - {first}
    near, P, C, free, R, n, until = [(2, 0), (3, 0), (3, 1), (3, -1), (4, 0)], [], [], {first: 0., second: 0.}, random.Random(5), 2, 0
    for k in range(2400):
        t = k / 2
        if t >= until:                                               # a walk of 7 s, then a box; one box of three is large
            n, until = (0, t + 7) if n else (R.choice((2, 2, 5)), t + R.randint(5, 20))
        P.append(fr.Picture(t, 0, (0, 0), {'me': (0, 0)}, [(i, 'Crawler', m, 100.) for i, m in enumerate(near[:n])]))
        if k and k % 4 == 0 and (w := next((w for w, least in ((first, 4), (second, 1)) if n >= least and t >= free[w]), None)):
            C.append((t + .1, 'me', w, None))
            free[w] = t + (4. if w == 'exevo tera hur' else 6.)
    a = fr.attack_order(fr.Reading(.5, 'me', P, C, ['me']), 0.)
    assert [q['spell'] for q in a['order'][:2]] == [first, second] and [q['min_targets'] for q in a['order'][:2]] == [5, 2] and not a['in_turn']


@pytest.mark.parametrize('spells, first_every, first_least', [(('exori mas nia', 'exori gran mas pug'), 22., 1), (('exevo gran vis lux', 'exevo max mort', 'exevo mort ora'), 6., 7)])
def test_a_spell_that_was_not_there_yet_keeps_its_place(spells, first_every, first_least):
    """A spell with charges comes back much later than the table says, and two beams block each other.  What is cast before that does not show the order."""
    near, P, C, R = [(x, y) for y in (0, -1, 1) for x in range(1, 4)], [], [], random.Random(8)
    free, every = dict.fromkeys(spells, 0.), {w: fr.spells()[w].cooldown_s for w in spells} | {spells[0]: first_every}
    for k in range(2400):
        t = k / 2
        n = 0 if t % 60 > 45 else (9, 6)[int(t // 60) % 2]           # a walk of 15 s after each box, and every second box is smaller
        P.append(fr.Picture(t, 0, (0, 0), {'me': (0, 0)}, [(i, 'Crawler', m, 100.) for i, m in enumerate(near[:n])]))
        if k % 4 == 0 and (w := next((w for w in spells if t >= free[w] and n >= (first_least if w == spells[0] else 1)), None)) and R.random() < .5:
            C.append((t + .1, 'me', w, None))
            free[w] = t + every[w]
            if fr.spells()[w].second_group:
                free |= {v: max(free[v], t + 6) for v in spells[:2]}
    a = fr.attack_order(fr.Reading(.5, 'me', P, C, ['me']), 0.)
    assert [q['spell'] for q in a['order'][:len(spells)]] == list(spells) and not a['in_turn']
    assert a['cooldowns'] == ({spells[0]: first_every} if first_every > 20 else {}), 'the charges come back every 22 s; a beam that waits for monsters keeps its 6 s'


def test_the_true_order_comes_back(solo):
    true = list(dict.fromkeys(q['spell'] for q in load('solo-loop')['players']['paladin']['attack']))
    a = fr.attack_order(fr.read(copy(solo)), .3)
    assert list(dict.fromkeys(q['spell'] for q in a['order'])) == true, 'the first spell waits for 4 monsters, so the second one is cast more often'


def test_cooldown_without_the_delay():
    """Every gap also has the delay after the spell is ready, which the simulator adds again: the cooldown is shorter than the shortest gaps."""
    R, P, C, t = random.Random(3), [fr.Picture(k / 10, 0, (0, 0), {'me': (0, 0)}, [(1, 'Crawler', (1, 0), 100.)]) for k in range(2500)], [], 0.
    for k in range(100):
        t += 2 + R.lognormvariate(-1.7, .4)                          # two spells in turn, 0.18 s after the group is ready
        C.append((round(t, 1), 'me', ('exevo tera hur', 'exevo fur tera')[k % 2], None))
    assert fr.attack_order(fr.Reading(.1, 'me', P, C, ['me']), 0.)['cooldowns'] == {'exevo fur tera': 4.}, 'not 4.2'


def test_roles(reading, rows):
    who, leader, _ = fr.roles(reading, None, {})
    assert who == {f'Sim {v.title()}': v for v in fr.VOCATIONS} and leader == 'Sim Knight'
    own = fr.read([q for q in rows if q['type'] != 'cast' or q['who'] == 'Sim Druid'])
    with pytest.raises(ValueError, match='(?s)not known.*Sim Knight: leader.*Sim Paladin: usually 2 tiles.*--role "Sim Monk=ROLE"'):
        fr.roles(own, None, {})
    given = {'sim knight': 'knight', 'Sim Paladin': 'none', 'Sim Sorcerer': 'sorcerer', 'Sim Monk': 'monk'}
    who, leader, how = fr.roles(own, None, given)
    assert leader == 'Sim Knight' and 'Sim Paladin' not in who and who['Sim Druid'] == 'druid'
    with pytest.raises(ValueError, match='not in this party: Nobody'):
        fr.roles(own, 'Nobody', given)
    with pytest.raises(ValueError, match='unknown role'):
        fr.roles(own, None, {'Sim Monk': 'bard'})
    alone = fr.Reading(.5, reading.me, [fr.Picture(p.t, p.run, p.place, {reading.me: p.place}, []) for p in reading.pictures[:50]], reading.casts, reading.party)
    with pytest.raises(ValueError, match='leader is Sim Knight .*no picture shows where he is.* --leader Sim Druid'):
        fr.roles(alone, None, {})


def test_formats_and_places(rows, reading):
    old = copy(rows)
    for q in old:
        q.pop('track', None)
    assert [p.place for p in fr.read(old).pictures] == [p.place for p in reading.pictures], 'format 1 has no track'
    way = copy(rows)
    for q in way:
        q.pop('position', None)
    r = fr.read(way)
    x, y = reading.pictures[0].place
    assert not r.on_map and 'no map position' in r.notes[0] and all((p.place[0] + x, p.place[1] + y) == q.place for p, q in zip(r.pictures, reading.pictures))
    big = copy(rows)
    for q in big:                                                    # one pixel of the minimap is 2 tiles: the track finds the tile
        if q['type'] == 'frame':
            q['position'] |= {'x': q['position']['x'] // 2 * 2, 'y': q['position']['y'] // 2 * 2, 'error': 2}
    r = fr.read(big)
    assert sum(p.place == q.place for p, q in zip(r.pictures, reading.pictures)) > .95 * len(r.pictures) and r.pixel == 2
    for q in way:
        q.pop('track', None)
    with pytest.raises(ValueError, match='no own place'):
        fr.read(way)


def test_what_a_newer_reader_writes(rows, reading):
    """Records and fields that are not known here change nothing; every value can be null; what was filled in or seen only once does not count."""
    R = []
    for n, q in enumerate(copy(rows)):
        if q['type'] == 'frame':
            q |= {'step': {'dx': 0, 'dy': 0, 'conf': None}, 'floor': False, 'self_why': None, 'cast_visible': None, 'battle_list': None, 'repeated': False}
            q['position'] |= {'conf': None, 'error': None}
            for c in q['creatures']:
                c |= {'seen': True, 'since': 0., 'single': False, 'known': q['t'] + 1, 'name_from': 'read'}
            q['creatures'] += [{'id': 9001, 'kind': 'monster', 'name': 'Ghost', 'x': 0, 'y': 1, 'hp': None, 'conf': .9, 'seen': False, 'fill': 'both'},
                               {'id': 9002, 'kind': 'monster', 'name': 'Ghost', 'x': 0, 'y': 1, 'hp': 50, 'conf': .9, 'single': True},
                               {'id': 9003, 'kind': 'summon', 'name': 'Some Pet', 'x': 0, 'y': 1, 'hp': None, 'conf': None},
                               {'id': 9004, 'kind': 'monster', 'name': 'Ghost', 'x': None, 'y': None, 'hp': 50, 'conf': .9}]
            if n % 9 == 0:
                q['creatures'] += [{'id': 9005, 'kind': None, 'name': 'Ghost', 'x': 0, 'y': 1, 'hp': 50},
                                   {'id': None, 'kind': 'monster', 'name': None, 'x': 1, 'y': 1}]
            if 'party_list' in q:
                q['party_list'].append({'name': None, 'hp': None, 'mana': None, 'conf': None})
        elif q['type'] == 'cast':
            q |= {'known': q['t'] + .5, 't_before': None, 'conf': None}
        R.append(q)
        if n % 50 == 9:
            R += [{'type': 'result', 't': q['t'], 'who': 'Sim Druid', 'spell': 'exevo tera hur', 'struck': None, 'on': [{'id': 1, 'hp0': None}]},
                  {'type': 'member', 't': q['t'], 'name': 'Sim Druid', 'damage': 5, 'healing': None}, {'type': 'something new', 't': None},
                  {'type': 'cut', 't': q['t'], 'conf': .1, 'why': ['clock']}, {'type': 'cast', 't': q['t'], 'who': None, 'spell': None, 'conf': None}]
    r = fr.read(R)
    assert r.pictures == reading.pictures and r.casts == reading.casts and r.party == reading.party and r.notes == reading.notes == []


def test_many_names_that_were_not_read_are_reported():
    R = list(square())
    for q in R:
        for c in q.get('creatures', ()):
            if c['id'] % 3 == 0:
                c |= {'name': None, 'kind': 'unknown'}
    assert fr.read(R).notes == ['33 % of the creatures have no name or no kind in the reading and were left out']


def test_cuts_and_a_frozen_picture():
    R = list(square())
    F = [q for q in R if q['type'] == 'frame']
    for q in F[20:30]:
        q['repeated'] = True
    r = fr.read([*R, {'type': 'cut', 't': F[50]['t'], 'conf': .9, 'why': ['picture']}])
    assert len(r.pictures) == len(F) - 10 and [p.run for p in r.pictures[:41]] == [0] * 20 + [1] * 20 + [2] and r.pictures[40].t == F[50]['t']
    gone = copy(R)
    G = [q for q in gone if q['type'] == 'frame']
    for q in G[10:12]:
        q['position'] = None
    for q in G[12:]:
        q['position']['x'] += 200
    P = fr.read(gone).pictures
    assert P[11].place is None and P[11].run == P[9].run != P[12].run, 'a teleport behind two pictures without a place'


def test_hits_of_the_monsters(reading, solo):
    party = load('party-circuit')['monsters']['damage']
    assert fr.draft(reading)[0].base['monsters']['damage'] == party != 1
    assert fr.draft(fr.read(solo))[0].base['monsters']['damage'] == 1, 'fitted to a party with a healer, so not for a player alone'


def test_one_picture_per_second():
    d, report = fr.draft(fr.read(square(speed=10, step=1.)))
    assert report['laps']['n'] == 4 and report['map']['joined'] >= 80 and any('pause between two attack spells' in n for n in report['notes'])
    assert d.base['players']['paladin']['delay']['median_s'] == load('party-circuit')['players']['paladin']['delay']['median_s']


def test_other_floor_holes_and_wrong_places(rows, reading):
    R = copy(rows)
    F = [q for q in R if q['type'] == 'frame']
    for q in F[100:140]:
        q['position']['z'] = 8
    F[300]['position']['x'] += 90                                    # one wrong reading of the map
    del F[300]['track']
    r = fr.read(R)
    assert len(r.pictures) == len(F) - 40 and 'left out: 8 (20 s)' in r.notes[0]
    assert r.pictures[99].run != r.pictures[100].run and r.pictures[260].place in (None, reading.pictures[300].place)
    old = [{'type': 'meta', 't': 0., 'format': 1, 'fps': 2.}, {'type': 'layout', 't': 0., 'me': 'me', 'players': ['me']}]
    old += [{'type': 'frame', 't': k / 2, 'position': {'x': 5, 'y': 5, 'z': 7}, 'creatures': [
        {'id': 1, 'kind': 'monster', 'name': 'Crawler', 'x': 1, 'y': 0, 'hp': h}]} for k, h in enumerate((100, 60, 100))]
    assert [p.monsters[0][3] for p in fr.read(old).pictures] == [None, 60, None], 'format 1 writes 100 for not read'
    for bad, text in (([], 'no pictures'), ([{'type': 'frame', 't': 0.}], 'own character')):
        with pytest.raises(ValueError, match=text):
            fr.read(bad)


def test_pieces_of_a_monster():
    def r(*seen):
        P = [fr.Picture(k / 2, 0, (0, 0), {'me': (0, 0)}, [(i, 'Crawler', (x, 0), hp) for i, x, hp in M]) for k, M in enumerate(seen)]
        return fr.Reading(.5, 'me', P, [], ['me'])
    a = r([(1, 2, 100.)], [(1, 2, 80.)], [], [], [(2, 3, 60.)], [(2, 3, 20.)], [], [], [])
    L = fr.lives(a)
    assert len(L) == 1 and (L[0].hp0, L[0].hp, L[0].born, L[0].tile) == (100., 20., (2, 0), (3, 0)) and fr.died(a, L[0])
    assert len(fr.lives(r([(1, 2, 50.)], [], [(2, 2, 100.)]))) == 2, 'a healthy one is a new one'
    assert len(fr.lives(r([(1, -7, 100.)], [], [(2, 7, 100.)]))) == 2, 'too far for one second'
    edge = r([(1, 7, 10.)], [], [], [])
    assert not fr.died(edge, fr.lives(edge)[0]), 'it can have left the picture'


def test_monsters_come_from_farther_away():
    P = [fr.Picture(k / 2, 0, (0, 0), {'me': (0, 0), 'Some Knight': (min(k, 3), 0)}, [(1, 'Crawler', (6, 0), 100.)] if k == 4 else []) for k in range(5)]
    r = fr.Reading(.5, 'me', P, [], ['me', 'Some Knight'])
    assert fr.origin(r, fr.lives(r)[0]) == (9, 0), 'near enough to the knight in pictures 3, 2 and 1'
    for p in P:
        p.players = {'me': (0, 0)}
    assert fr.origin(r, fr.lives(r)[0]) == (8, 0)


def test_spawn_tiles_against_the_truth(reading):
    """Nearer to the tiles that were really used than as many random tiles of the floor."""
    T, _, _ = truth()
    used = Run(T, 7, 1, 0)
    true = [(used.world.X[i] + MOVED, used.world.Y[i] + MOVED) for i in used.points]
    d, _ = fr.draft(reading)
    n, free, R = len(true), sorted(d.floor - set(d.places)), random.Random(1)
    away = lambda S: sum(min(fr.far(q, b) for b in S) for q in true) / n
    built = fr.spawn_tiles(reading, d.lives, d.floor, set(d.places), n)
    assert len(built) == len(set(built)) == n and set(built) <= d.floor
    assert away(built) < .9 * min(away(R.sample(free, n)) for _ in range(20))


def test_fit_finds_the_factors(rows, monkeypatch):
    d, report = fr.draft(fr.read(rows))
    M = {k: v for k, (v, _) in report['reading'].items()}

    def world(s, seed, minutes, me, miss):                           # a simple world in place of the simulator: 40,000 health, 150 points, rate 0.5
        h = next(k for n, k in s['species'].items() if n != 'help')['hp'] / 40000 * 1.1 / s['damage_factor']
        p, r = s['monsters']['points'] / 150, s['leader']['leave']['rate'] / .5
        kills = M['monsters_per_lap'] * 3600 / M['lap_s']
        return Result(M | {'box_s': M['box_s'] * h * p ** .5 * r ** -.25, 'box_monsters': M['box_monsters'] * h ** .2 * p,
                           'monsters_per_lap': M['monsters_per_lap'] * p, 'true.box_monsters': 1.,
                           'true.damage_per_h': 40000 * kills * s['damage_factor'] / 1.1, 'true.kills_per_h': 1., 'true.kills_per_lap': 1.}, [], [])
    monkeypatch.setattr(fr, 'eye', world)
    s, _ = fr.tune(d, report, True, 1, 1, None)
    json.dumps(report)
    hp = next(k for n, k in s['species'].items() if n != 'help')['hp']
    assert hp == pytest.approx(40000, rel=.05) and s['monsters']['points'] == pytest.approx(150, rel=.05)
    assert .37 < s['leader']['leave']['rate'] < .67, '6 % of the time in a box are 25 % of the rate'
    assert all(abs(report['simulated'][k][0] / M[k] - 1) < .06 for k in fr.GOAL)
    d.given = {n: 80000. for n in s['species'] if n != 'help'}       # known health: the damage moves
    s, _ = fr.tune(d, report, True, 0, 1, None)
    assert s['damage_factor'] == pytest.approx(2.2, rel=.05) and 'health: as you gave it' in fr.text(report | {'health_given': d.given})


def test_fit_with_known_kills_shares_and_damage_taken(rows, monkeypatch):
    """The reader counts a fifth too many monsters.  With the kills of the log this does not matter, and each member gets his share and his damage taken."""
    d, report = fr.draft(fr.read(rows))
    M = {k: v for k, (v, _) in report['reading'].items()}
    names = [n for n in d.base['players'] if n != 'help']
    share = {n: (i + 1) / sum(range(1, len(names) + 1)) for i, n in enumerate(names)}
    report['truth'] = {'kills_per_h': 1500., 'kills_from': 'log', 'damage_per_h': 6e7, 'share': share, 'taken_per_h': 1e6 * len(names), 'taken': dict.fromkeys(names, 1e6), 'taken_from': 'log'}

    def world(s, seed, minutes, me, miss):                           # 150 points are 1500 kills; a member with damage 1 and taken 1 deals 1 part and takes 2 million
        P = {n: s['players'][n] for n in names}
        dealt, p = sum(q['damage'] for q in P.values()), s['monsters']['points'] / 150
        return Result(M | {'box_monsters': M['box_monsters'] * p, 'monsters_per_lap': 9e9, 'true.kills_per_h': 1500 * p, 'true.kills_per_lap': 1., 'true.box_monsters': 1.,
                           'true.damage_per_h': 6e7 * s['damage_factor'], 'true.damage_taken_per_h': 1., 'true.zero_health_per_h': 0.}
                      | {f'true.{n}.damage_share_pct': 100 * q['damage'] / dealt for n, q in P.items()} | {f'true.{n}.damage_taken_per_h': 2e6 * q['taken'] for n, q in P.items()}, [], [])
    monkeypatch.setattr(fr, 'eye', world)
    s, _ = fr.tune(d, report, True, 1, 1, None)
    json.dumps(report)
    P = {n: s['players'][n] for n in names}
    assert s['monsters']['points'] == pytest.approx(150, rel=.05), 'the count of the reader is not used'
    assert all(P[n]['damage'] / sum(q['damage'] for q in P.values()) == pytest.approx(share[n], rel=.05) and P[n]['taken'] == pytest.approx(.5, rel=.02) for n in names)
    said = fr.text(report)
    assert 'kills per hour: 1,500 (from the log of the game)' in said and 'players.*.taken' in said and 'as many monsters as in the video' in said
    assert ' no ' in next(l for l in said.splitlines() if l.startswith('monsters_per_lap')), 'it was not fitted'


def test_kills_from_the_panel_when_the_health_is_known():
    r = fr.read(square())
    a, b = r.pictures[0].t - r.step, r.pictures[-1].t
    who = {n: n.lower() for n in r.pictures[0].players}
    r.numbers = hunt_data.Numbers(sums={(w, n): [(a, b, v * (b - a) / 3600)] for w, v in (('damage', 3e7), ('healing', 4.3e6)) for n in who})
    k = len(who)
    T = fr.truth(r, who, {'Slow Beast': 20000., 'Big Beast': 40000.}, {'Slow Beast': .5, 'Big Beast': .5})
    assert T['kills_per_h'] == pytest.approx(k * 3e7 / 30000) and T['kills_from'] == 'panel' and T['taken_per_h'] == pytest.approx(k * 5e6) and 'taken' not in T
    assert 'kills_per_h' not in fr.truth(r, who, {'Slow Beast': 20000.}, {'Slow Beast': .5, 'Big Beast': .5}), 'half of the health is not known'
    r.numbers = None
    assert fr.truth(r, who, {}, {}) == {}


def test_a_totem_that_a_reader_mixes_up_is_still_a_totem():
    walk = lambda t, wide: (100 + (3 if t % wide == 0 else 0), 100)
    P = [fr.Picture(t=.5 * i, run=0, place=(100, 100), players={}, monsters=[(m, n, (walk(i // 2, w)[0] + m, 100), 100.) for m, n, w in ((1, 'Hound', 2), (2, 'Rat', 2), (3, 'Totem', 20))])
         for i in range(400)]
    assert fr.fixed_ones(fr.Reading(step=.5, me='', pictures=P, casts=[], party=[]), ['Hound', 'Rat', 'Totem']) == ['Totem']


def test_broken_lines(tmp_path):
    """A reader that was stopped leaves half a line at the end."""
    f, T = tmp_path / 'r.jsonl', [json.dumps(q) for q in square()]
    n = len(fr.read(square()).pictures)
    f.write_text('\ufeff' + '\n'.join(T) + '\n{"type": "frame", "t": 99', 'utf-8')
    assert len(fr.read(fr.rows_of(f)).pictures) == n
    f.write_bytes(gzip.compress('\n'.join(T).encode()))
    assert len(fr.read(fr.rows_of(f)).pictures) == n, 'packed with gzip'
    f.write_text('\n'.join([*T[:9], T[9][:30], *T[10:]]), 'utf-8')
    with pytest.raises(ValueError, match='line 10 is not a record'):
        fr.read(fr.rows_of(f))
    f.write_text('no reading at all', 'utf-8')
    with pytest.raises(ValueError, match='line 1 is not a record'):
        fr.read(fr.rows_of(f))


def test_numbers_of_the_person_are_checked_first(tmp_path, capsys, monkeypatch):
    f, out = tmp_path / 'r.jsonl', tmp_path / 'my-hunt.json'
    f.write_text('\n'.join(map(json.dumps, square())), 'utf-8')
    monkeypatch.setattr(fr, 'eye', lambda *a, **k: pytest.fail('no run is needed to see this'))
    for what, v in (('health', '0'), ('health', '-5'), ('health', 'nan'), ('health', 'inf'), ('xp', '-1'), ('xp', 'nan')):
        assert fr.main([str(f), '-o', str(out), '-j', '1', f'--{what}', f'crawler={v}']) == 2
        said = capsys.readouterr().err
        assert f'--{what}: crawler={v} is not between' in said and said.count('\n') == 1


def test_files_are_checked_first(tmp_path, capsys, monkeypatch):
    f, out = tmp_path / 'r.jsonl', tmp_path / 'my-hunt.json'
    f.write_text('\n'.join(map(json.dumps, square())), 'utf-8')
    note, call = tmp_path / 'my-hunt.txt', [str(f), '-o', str(out), '-j', '1', '--runs', '0']
    note.write_text('MILK\nBREAD\n', 'utf-8')
    with monkeypatch.context() as m:
        m.setattr(fr, 'build', lambda *a, **k: pytest.fail('the work begins although the result cannot be written'))
        assert fr.main(call) == 2 and 'my-hunt.txt exists already' in capsys.readouterr().err
        assert fr.main([*call, '--replace']) == 2 and 'is not a map' in capsys.readouterr().err
        assert fr.main([str(f), '-o', str(tmp_path / 'no' / 'x.json')]) == 2 and 'there is no folder' in capsys.readouterr().err
    assert note.read_text('utf-8') == 'MILK\nBREAD\n' and not out.exists()
    note.write_text('; a map\n#####\n#A.B#\n', 'utf-8')
    assert fr.files(out, True) == (out, note)


def test_deaths_are_shown_but_are_no_check():
    _, report = fr.draft(fr.read(square()))
    value = {k: (2 * v, 1.) for k, (v, _) in report['reading'].items()}
    report |= {'set': dict.fromkeys(('points', 'health', 'damage_factor', 'leave_rate', 'leave_default', 'minutes'), 1), 'fit': [], 'simulated': value,
               'simulated_true': dict.fromkeys(('kills_per_lap', 'box_monsters', 'kills_per_h'), 1.), 'runs': {'n': 3, 'minutes': 10., 'seeds': [101, 103]}}
    said = {l.split()[0]: l for l in fr.text(report).splitlines() if l.strip()}
    dead = said['deaths_per_lap']
    assert '+100 %' in said['lap_s'] and 'no check' in dead and '%  ' not in dead and 'lower limit' in dead
    assert '+- is the standard deviation of the runs.' in fr.text(report)
    report['attack']['cooldowns'] = {'exori gran': 5.5}
    assert 'exori gran 5.5 s. Upper limits, most of all the long ones' in fr.text(report)
    assert report['laps']['n'] == report['reading']['lap_s'][1] == 4 and report['reading']['boxes_per_lap'][1] == 17, 'laps that were seen, and stops'


def test_file_to_scenario_and_back(solo, tmp_path, capsys):
    f, out = tmp_path / 'my reading.jsonl', tmp_path / 'my-hunt.json'
    f.write_text('\n'.join(map(json.dumps, solo)), 'utf-8')
    kinds = [n for n in load('solo-loop')['species'] if n != 'help']
    assert fr.main([str(f), '-o', str(out), '--runs', '1', '-j', '1', '--xp', f'{kinds[0].lower()}=1500']) == 0
    said = capsys.readouterr().out
    s = load(out)
    T, floor, place = truth('solo-loop')
    assert list(s['players']) == ['help', 'paladin'] and s['leader']['who'] == 'paladin' and s['leader']['challenge'] is None
    assert len(s['route']) == len(T['route']) and set(s['species']) == {'help', *kinds} and s['species'][kinds[0]]['xp'] == 1500
    assert s['players']['paladin']['hp'] == T['players']['paladin']['hp']
    text = said + out.read_text('utf-8') + out.with_suffix('.txt').read_text('utf-8')
    assert 'Sim ' not in out.read_text('utf-8') and '310' not in text.replace(',', ''), 'no names of players, no coordinates of the game'
    assert all(w in said for w in ('Measured in the video', 'Set by runs of the simulator', 'Defaults of party-circuit', 'monsters_per_lap'))
    assert run(s, 3, 3, 2).metrics['kills_per_h'] > 100
    assert fr.main([str(f), '-o', str(out)]) == 2 and 'exists already' in capsys.readouterr().err
    assert fr.files(out, True) == (out, out.with_suffix('.txt')), 'its own map may be written over'
    assert fr.main([str(tmp_path / 'none.jsonl'), '-o', str(tmp_path / 'y')]) == 2


def test_laps_that_drift_apart():
    """Places from the movement of the picture: only the first box and one more are found again in the next lap.  One lap is taken as it was walked."""
    T, t = [], 0
    for n in range(3):
        for c in range(8):
            T.append((t, (20 * c + (0 if c in (0, 4) else 6 * n), 0)))
            t += 10 + 4 * (n == 1)                                   # the second lap is slower
    T.append((t, (0, 0)))
    r = fr.Reading(1., 'me', [fr.Picture(k, 0, None, {}, []) for k in range(t + 9)], [], ['me'])
    S = [fr.Stop(k, k + 5, q, True, True, 3) for k, q in T]
    W = fr.route_of(r, S, 80.)
    assert W.single == (0, 80) and [p.tile for p in W.places] == [(20 * c, 0) for c in range(8)] and len(W.laps) == 3 and W.exact == 1 and W.other == 12
    same = [fr.Stop(s.first, s.last, (s.place[0] // 20 * 20, 0), True, True, 3) for s in S]
    assert fr.route_of(r, same, 80.).single is None


def test_no_lap(rows):
    """100 s, less than half a lap: the leader goes there and back between the places that he really visited, one after the other."""
    r = fr.read([q for q in rows if q['t'] < 100])
    d, report = fr.draft(r)
    _, _, place = truth()
    n = len(set(d.places))
    assert report['way'] and n >= 3 and d.places == d.places[:n] + d.places[n - 2:0:-1], 'there and back'
    off = [min(fr.far(q, p) for p in place.values()) for q in d.places[:n]]
    assert sum(k <= 1 for k in off) >= n - 1 and max(off) <= 5 and report['laps']['n'] == 0, 'one short stop is a few tiles before the place'
    assert all(report['reading'][k][0] is None for k in ('lap_s', 'monsters_per_lap')) and report['reading']['monsters_per_h'][0] > 500, 'nothing per lap'
    s, rows_, report, _ = fr.make(r, runs=1)
    said = fr.text(report)
    assert 'no full lap: the way from' in said and 'monsters_per_h' in said and '\nlap_s' not in said and run(s, 1, 2, 1).metrics['kills_per_h'] > 0
    with pytest.raises(ValueError, match='no route was found. No lap: nobody comes back to the same place'):
        fr.draft(fr.read([q for q in rows if q['t'] < 14]))
