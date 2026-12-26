"""The block start, the page of reproduce and the table of check, with an invented hunt whose truth is known: the film of the simulator."""
import json
import re

import pytest
from hunt_folder import write

from tibia_hunt_sim import check as ch, cli, export, from_reading as fr, hunt_data as hd, reproduce as rp
from tibia_hunt_sim.engine import Run, run
from tibia_hunt_sim.scenario import ScenarioError, check, load


@pytest.fixture(scope='module')
def hunt():
    return run(load('party-circuit'), 7, 14, 3, record=export.FPS)


@pytest.fixture(scope='module')
def folder(hunt, tmp_path_factory):
    """With a log of the kills in the first 10 minutes."""
    dead = [{'kind': 'death', 't_ms': 2000 * k, 'source': 1, 'target': 1100, 'origin': 'observed', 'conf': .99} for k in range(1, 301)]
    read = [{'entity': '', 'channel': 'death', 'source': 1, 't0_ms': 0, 't1_ms': 600000, 'state': 'read'}]
    return write(tmp_path_factory.mktemp('hunt') / 'one', list(export.records(hunt, 'druid', .3)), events=dead, coverage=read)


@pytest.fixture(scope='module')
def reading(folder):
    return hd.load(folder)


@pytest.fixture(scope='module')
def scenario(reading):
    """-> (scenario, draft, names of the members with the leader first)."""
    s, _, report, d = fr.make(reading, runs=0)
    names = {n: k for n, k in sorted(report['roles'].items(), key=lambda q: q[1] != report['leader'])}
    return s, d, names


# ---- the block start ---------------------------------------------------------------------------------------------------------

def begun(**more) -> dict:
    """solo-loop with a block: the paladin on place B, three monsters near him."""
    s = load('solo-loop')
    X = {c: (x, y) for y, l in enumerate(s['map']['rows']) for x, c in enumerate(l) if c.isalpha()}
    x, y = X[s['route'][1]]
    kind = next(k for k in s['species'] if k != 'help')
    s['start'] = {'next': 1, 'in_box_s': 2., 'players': {'paladin': {'x': x, 'y': y, 'hp': 60., 'mana': 40.}},
                  'monsters': [{'species': kind, 'x': x + 1, 'y': y, 'hp': h} for h in (90., 50., 20.)]} | more
    return s


def test_the_first_instant_is_the_one_of_the_block():
    s = check(begun())
    r = Run(s, 3, 1, 0, 2)
    p, w = r.leader, r.world
    q = s['start']['players']['paladin']
    assert (r.X[p.i], r.Y[p.i]) == (q['x'], q['y']) and p.hp == pytest.approx(.6 * p.hp_max) and p.mana == pytest.approx(.4 * p.mana_max)
    M = [m for D in (r.awake, r.asleep) for m in D.values()]
    assert len(M) == len(r.points) == s['monsters']['points'], 'as many monsters as without the block'
    near = sorted((m for m in M if w.distance(m.i, p.i) <= 2), key=lambda m: -m.hp)
    assert [round(100 * m.hp / m.kind.hp) for m in near[:3]] == [90, 50, 20] or {90, 50, 20} <= {round(100 * m.hp / m.kind.hp) for m in near}
    assert len({m.i for m in M} | {p.i}) == len(M) + 1, 'nobody stands on another one, although three labels were on one tile'
    assert r.stop == 1 and r.arrived_at == -2000


def test_it_goes_on_alone_and_the_same_seed_is_the_same_hunt():
    a, b, c = run(begun(), 3, 4), run(begun(), 3, 4), run(begun(), 4, 4)
    assert a.metrics == b.metrics != c.metrics and a.metrics['kills_per_h'] > 100 and a.warmup == 0
    assert run(load('solo-loop'), 3, 4).metrics != a.metrics


def test_spawn_points_that_are_empty():
    s = load('solo-loop')
    T = [[x, y, 30.] for y, l in enumerate(s['map']['rows']) for x, c in enumerate(l) if c == '*']
    r = Run(check(begun(later=T)), 3, 1, 0, 2)
    assert sum(len(D) for D in (r.awake, r.asleep)) == 3, 'only the monsters of the block'
    r.go()
    assert r.film['frames'][-1]['t'] > 31 and len(r.film['frames'][-1]['monsters']) > 3


@pytest.mark.parametrize('more, said', [
    ({'next': 99}, 'start.next: the route has'), ({'players': {'nobody': {'x': 1, 'y': 1}}}, "start.players.nobody: there is no such player"),
    ({'players': {}}, 'start.players'), ({'monsters': [{'species': 'Dog', 'x': 1, 'y': 1}]}, r"start.monsters\[0\].species: there is no 'Dog'"),
    ({'monsters': [{'species': 'Dog', 'x': 0, 'y': 0}]}, r'start.monsters\[0\]: 0,0 is not floor'), ({'later': [[0, 0, 5]]}, 'start.later: rows of'),
    ({'hp': 5}, 'start')])
def test_a_wrong_block_is_told(more, said):
    with pytest.raises(ScenarioError, match=said):
        check(begun(**more))


# ---- from the picture to the block -------------------------------------------------------------------------------------------

def test_the_start_is_what_the_picture_shows(hunt, reading, scenario):
    s, d, names = scenario
    b, t, said = rp.start_of(reading, d, s, names, 200.)
    f = next(f for f in hunt.record['frames'] if f['t'] == t)
    who = [p['name'] for p in hunt.record['players']]
    (x0, y0), full = d.corner, {p['name']: p for p in hunt.record['players']}
    assert t == 200 and list(b['players']) and b['players']['knight']
    hidden = next((q for q in said if q.startswith('hidden in this picture')), '')
    for n, q in b['players'].items():
        x, y, hp, mana = f['players'][who.index(n)][:4]
        assert (q['x'] + x0, q['y'] + y0) == (x, y) or n in hidden
        assert abs(q['hp'] - 100 * hp / full[n]['hp_max']) < .2 and abs(q['mana'] - 100 * mana / full[n]['mana_max']) < .2, 'the bars of this picture, not of the next one'
    true = {(m[1] - x0, m[2] - y0): m[3] for m in f['monsters']}
    assert len(b['monsters']) >= 3 and all(true[m['x'], m['y']] == pytest.approx(m['hp'], abs=.1) for m in b['monsters'])
    assert all(0 < t <= s['monsters']['respawn_s'] for *_, t in b['later']) and 'taken from the picture at 3:20' in said[0]
    assert any('assumed: all other spawn points' in q for q in said)
    check(s | {'start': b})


def test_the_next_place_is_the_one_of_the_recording(reading, scenario):
    s, d, names = scenario
    every = fr.stops(reading, 'knight-1')
    S = [q for q in every if any(fr.far(q.place, p) <= fr.SAME for p in d.places)]
    P = reading.pictures
    for q in S[2:8]:
        b, _, said = rp.start_of(reading, d, s, names, P[q.first].t + 2)
        assert fr.far(d.places[b['next']], q.place) <= fr.SAME and b['in_box_s'] == pytest.approx(2, abs=.6) and 'stands in box' in said[1]
        b, t, _ = rp.start_of(reading, d, s, names, P[q.first].t - 2)
        assert (b['in_box_s'] is not None) == any(P[w.first].t <= t <= P[w.last].t for w in every), 'on his way, or still in the stop before it'


def test_a_changed_route_begins_at_the_same_box(reading, scenario):
    s, d, names = scenario
    b, _, _ = rp.start_of(reading, d, s, names, 200.)
    box, after = (s['route'][(b['next'] + k) % len(s['route'])] for k in (0, 1))
    for route in (s['route'][::-1], s['route'][2:] + s['route'][:2]):
        assert route[rp.start_of(reading, d, s | {'route': route}, names, 200.)[0]['next']] == box
    route = [q for q in s['route'] if q != box]
    c, _, _ = rp.start_of(reading, d, s | {'route': route}, names, 200.)
    assert route[c['next']] == after and c['in_box_s'] is None, 'the box is not in the route now: he goes on to the next one'


def test_what_was_not_read_is_said_and_not_invented(reading, scenario):
    """Without bars health is assumed to be full, and the report says so."""
    from dataclasses import replace
    s, d, names = scenario
    r = replace(reading, numbers=hd.Numbers())
    b, t, said = rp.start_of(r, d, s, names, 200.)
    assert all(q['hp'] == 100 for q in b['players'].values()) and any('assumed: full health of knight' in q for q in said)
    hidden = [n for n in names if n != 'druid-1']
    for p in r.pictures[390:402]:
        p.players = {k: v for k, v in p.players.items() if k in ('knight-1', 'druid-1')}
    b, _, said = rp.start_of(r, d, s, names, 200.)
    assert set(b['players']) == {'knight', 'druid'} and len(hidden) == 4 and any(re.match('assumed: .*monk.*: not in the picture, so beside the leader', q) for q in said)


def test_no_leader_no_start(reading, scenario):
    s, d, names = scenario
    with pytest.raises(ValueError, match='from 13:59 on there is no picture for 30 s that shows the leader'):
        rp.start_of(reading.piece(0, 1000), d, s, names, 839.)


# ---- the page ----------------------------------------------------------------------------------------------------------------

def package(html: str) -> dict:
    return json.loads(re.search(r'const REPLAY = (.*);\n', html)[1].replace('<\\/', '</'))


@pytest.fixture(scope='module')
def made(folder, tmp_path_factory):
    out = tmp_path_factory.mktemp('page') / 'page.html'
    call = ['reproduce', str(folder), '--from', '3:20', '--minutes', '2', '--no-fit', '-j', '1', '--minimap', 'none', '--set', 'players.druid.follow.distance=5', '-o', str(out)]
    assert cli.main(call) == 0
    return package(out.read_text('utf-8'))


def test_page_has_the_hunts_from_the_same_start(made):
    names = [v['nome'] for v in made['versoes']]
    assert names == ['Gravada', 'Simulada', 'Com a mudança: players.druid.follow.distance=5']
    L, R, C = (v['replay'] for v in made['versoes'])
    assert L['mapas'] == R['mapas'] == C['mapas'] and len(L['mapas']) == 1, 'one map for all'
    first = [q['quadros'][0] for q in (L, R, C)]
    assert first[1] == first[2] and abs(first[0]['t'] - first[1]['t']) < .6 and R['quadros'][-1]['t'] - R['quadros'][0]['t'] == pytest.approx(120, abs=1)
    place = lambda rep, k: {rep['entidades'][e[0]]['id']: (e[1], e[2]) for e in rep['quadros'][k]['e'] if rep['entidades'][e[0]]['tipo'] == 'jogador'}
    A, B = place(L, 0), place(R, 0)
    both = A.keys() & B.keys()
    assert len(both) >= 3 and all(max(abs(A[n][0] - B[n][0]), abs(A[n][1] - B[n][1])) <= 1 for n in both), 'the same people on the same places'
    assert place(L, -1) != place(R, -1) != place(C, -1), 'and then other hunts'


def test_page_compares_the_numbers(made):
    row = {q[0]: q for q in made['numeros']}
    assert row['mortes por hora'][1] == 1800, 'the log of the invented hunt has a kill every 2 s'


def test_values_that_are_not_in_the_data_are_not_zero(reading, scenario):
    s, d, names = scenario
    V = rp.few(reading.piece(1300, 1500), names)
    assert V['kills_per_h'] == (None, 0), 'here the log was not read'
    rows = dict((k, a) for k, a, _ in rp.numbers(V, V, 'druid', list(names.values())))
    assert rows['kills per hour'] == 'not in the data' and rows['spells of druid per minute'] != 'not in the data'


@pytest.mark.slow
def test_a_scenario_made_before(folder, tmp_path, capsys):
    f = tmp_path / 'my.json'
    assert fr.main([str(folder), '-o', str(f), '--runs', '0', '-j', '1']) == 0
    capsys.readouterr()
    call = ['reproduce', str(folder), '--from', '5:00', '--minutes', '1', '--scenario', str(f), '-o', str(tmp_path / 'p.html'), '--json']
    assert cli.main(call) == 0
    assert json.loads(capsys.readouterr().out)['seconds'] == 60
    other = tmp_path / 'other.json'
    assert cli.main(['new', str(other), '--from', 'solo-loop']) == 0
    assert cli.main([str(other) if v == str(f) else v for v in call]) == 2 and 'Use a scenario that from-reading made from the same hunt' in capsys.readouterr().err


def test_wrong_times(folder, capsys, tmp_path):
    with pytest.raises(SystemExit):
        cli.main(['reproduce', str(folder), '--from', '200'])
    assert "'200' is not a time of the hunt (use 12:30 or 1:02:30)" in capsys.readouterr().err
    assert rp.seconds('1:02:30') == 3750 and rp.seconds('12:30') == 750
    assert cli.main(['reproduce', str(folder), '--from', '50:00', '--no-fit', '-j', '1', '-o', str(tmp_path / 'p.html')]) == 2
    assert '--from must be between 0:0' in capsys.readouterr().err


# ---- check -------------------------------------------------------------------------------------------------------------------

@pytest.mark.slow
def test_check_is_against_the_part_that_was_not_used(reading, monkeypatch):
    given = []
    real = fr.make
    monkeypatch.setattr(fr, 'make', lambda r, **k: given.append(r) or real(r, **k))
    d = ch.check(reading, 2)
    assert len(given) == 1 and given[0].pictures[-1].t < 421 and d['minutes'] == [pytest.approx(7, abs=.1)] * 2 and d['parts'] == 3
    V = {q['name']: q for q in d['rows']}
    late = ch.values(reading.piece(len(reading.pictures) // 2, len(reading.pictures)), {'knight-1': 'knight', 'druid-1': 'druid'})
    assert V['lap_s']['recorded'] == late['lap_s'][0] and V['druid.distance']['recorded'] == late['druid.distance'][0]
    assert V['kills_per_h']['recorded'] == pytest.approx(1800) and V['kills_per_h']['simulated'] > 500
    assert V['knight.taken_per_h']['recorded'] is None and V['knight.taken_per_h']['inside'] is None and V['knight.taken_per_h']['simulated'] > 0
    assert abs(V['attack_s']['simulated'] / V['attack_s']['recorded'] - 1) < .1 and abs(V['druid.distance']['simulated'] / V['druid.distance']['recorded'] - 1) < .25
    assert all(q['low'] <= q['simulated'] <= q['high'] for q in d['rows'] if q['simulated'] is not None)
    said = ch.text(d)
    line = next(l for l in said.splitlines() if l.startswith('knight.taken_per_h'))
    assert 'not measured' in line and re.search(r'\d+ of \d+ values that were not fitted are inside', said) and 'no check' in next(l for l in said.splitlines() if l.startswith('gone_per_h'))


def test_check_needs_two_parts(reading):
    with pytest.raises(ValueError, match='the hunt has 5.0 min of pictures; two parts of 5 min or more are needed'):
        ch.check(reading.piece(0, 600))
