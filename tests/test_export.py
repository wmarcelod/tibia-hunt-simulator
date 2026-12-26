import json

import pytest

from tibia_hunt_sim import export
from tibia_hunt_sim.engine import run
from tibia_hunt_sim.scenario import load

R = run(load('party-circuit'), 2, 2, record=2)


def rows(seen_by='druid', miss=0.):
    return list(export.records(R, seen_by, miss))


def test_file_has_the_records_of_the_reader(tmp_path):
    p = tmp_path / 'sim.jsonl'
    n = export.write(R, str(p), 'druid')
    L = [json.loads(l) for l in p.read_text('utf-8').splitlines()]
    assert [q['type'] for q in L[:2]] == ['meta', 'layout'] and L[-1]['type'] == 'summary'
    assert L[0]['format'] == 2 and L[0]['fps'] == 2 and L[1]['me'] == 'Sim Druid' and n['frame'] == len(R.record['frames'])
    assert L[-1]['records'] == {k: v for k, v in n.items() if k not in ('meta', 'layout', 'summary')}
    assert all(a['t'] <= b['t'] for a, b in zip(L[1:], L[2:]))


def test_frame_is_what_the_player_sees():
    F = [q for q in rows() if q['type'] == 'frame']
    me = [p['name'] for p in R.record['players']].index('druid')
    for q, f in zip(F, R.record['frames']):
        x, y = f['players'][me][:2]
        assert (q['position']['x'], q['position']['y']) == (x, y)
        assert all(abs(c['x']) <= 7 and abs(c['y']) <= 5 for c in q['creatures'])
        wanted = {(m[1], m[2]) for m in f['monsters'] if abs(m[1] - x) <= 7 and abs(m[2] - y) <= 5}
        assert {(c['x'] + x, c['y'] + y) for c in q['creatures'] if c['kind'] == 'monster'} == wanted
        assert sum(c['kind'] == 'player' and c['x'] == c['y'] == 0 for c in q['creatures']) == 1
    assert F[0]['track'] == {'x': 0, 'y': 0} and 'party_list' in F[0] and 'party_list' not in F[1]
    assert len({c['id'] for c in F[0]['creatures']}) == len(F[0]['creatures'])


def test_only_visible_texts_become_casts():
    C = [q for q in rows() if q['type'] == 'cast']
    own = [c for c in R.record['casts'] if c['who'] == 'druid' and c['kind'] in ('attack', 'healing')]
    assert sum(c['who'] == 'Sim Druid' for c in C) == len(own)
    assert not any(c['spell'].startswith('auto') for c in C) and any(c['spell'] == 'exura sio "Sim Knight"' for c in C)
    assert all(abs(c['x']) <= 7 and abs(c['y']) <= 5 for c in C)
    assert all(0 <= c['t'] - o['t'] < .5 for c, o in zip([c for c in C if c['who'] == 'Sim Druid'], own)), 'the time is the next picture'
    assert all(c['t'] * 2 % 1 == 0 for c in C)


def test_missed_monsters():
    count = lambda L: sum(c['kind'] == 'monster' for q in L if q['type'] == 'frame' for c in q['creatures'])
    full, less = count(rows()), count(rows(miss=.3))
    assert .6 < less / full < .8
    assert rows(miss=.3) == rows(miss=.3)
    with pytest.raises(ValueError, match='share'):
        rows(miss=1.)


def test_wrong_input():
    with pytest.raises(ValueError, match='no player'):
        rows('monkey')
    with pytest.raises(ValueError, match='record'):
        list(export.records(run(load('solo-loop'), 1, 1), 'paladin'))
