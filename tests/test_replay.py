"""The film of the engine on the 2D board."""
import json
import re

import pytest
from hunt2d import replay as board

from tibia_hunt_sim import replay
from tibia_hunt_sim.engine import run
from tibia_hunt_sim.scenario import load

R = run(load('party-circuit'), 1, 1, record=replay.FPS)
F = R.record


def test_film_becomes_a_replay():
    d = replay.film(R)
    assert d['versao'] == 2 and len(d['quadros']) == len(F['frames']) == 60 * replay.FPS + 1
    q, f, n = d['quadros'][7], F['frames'][7], len(F['players'])
    assert [e[:3] for e in q['e'][:n]] == [[i, *p[:2]] for i, p in enumerate(f['players'])] and [e[1:3] for e in q['e'][n:]] == [m[1:3] for m in f['monsters']]
    assert all(0 <= e[3] <= 100 for q in d['quadros'] for e in q['e'])
    E = d['entidades']
    assert [e['nome'] for e in E if e['tipo'] == 'monstro'] == F['species'] and [e['nome'] for e in E if e.get('lider')] == [F['leader_name']]
    m = d['mapas'][0]
    assert m['z'] is None and (m['h'], m['w']) == (len(F['map']), len(F['map'][0]))


def test_every_spell_is_on_the_board():
    fx = [x for q in replay.film(R)['quadros'] for x in q.get('fx', [])]
    words = sorted(w for x in fx if x['tipo'] == 'texto' for w in x['texto'].split(' + '))
    names = {p['name'] for p in F['players']}
    assert words == sorted(c['spell'] for c in F['casts'] if c['kind'] in ('attack', 'healing') and c['who'] in names)
    assert {x['cor'] for x in fx if x['tipo'] == 'area'} <= {*replay.COLOURS.values(), 'monstro'}


def test_damage_per_second_agrees_with_the_metrics():
    p = [q['p']['dps'] for q in replay.film(R)['quadros'] if 'dps' in q.get('p', {})]
    for i, who in enumerate(F['players']):
        whole = (F['frames'][-1]['damage'][i] - F['frames'][0]['damage'][i]) / 60
        assert sum(q[who['name']] for q in p) / len(p) == pytest.approx(whole, rel=.35)


def test_on_a_recorded_map():
    """Same people, another corner, another start; who is not in the recording gets a new number."""
    m = replay.ground(['#' * 300] * 300)
    who = replay.people(F)
    on = {'map': m, 'dx': 3, 'dy': 5, 'people': [who[1] | {'id': 'Somebody', 'nome': 'Somebody'}], 'names': {who[1]['id']: 'Somebody'}, 'start': 100., 'me': 'Somebody'}
    d = replay.film(R, 'x', on)
    assert d['quadros'][0]['t'] == 100 and d['entidades'][0]['nome'] == 'Somebody' and len(d['entidades']) == len(who)
    x, y = F['frames'][0]['players'][1][:2]
    assert next(e for e in d['quadros'][0]['e'] if e[0] == 0)[1:3] == [x + 3, y + 5]


def test_page(tmp_path):
    p, d = tmp_path / 'r.html', replay.film(R)
    assert replay.write(d, p) == p.stat().st_size
    t = p.read_text('utf-8')
    assert not re.search(r'https?://|<link|src=|@import|fetch\(', t) and '{{' not in t and '/*REPLAY*/' not in t
    assert json.loads(re.search(r'const REPLAY = (.*);\n', t)[1]) == json.loads(json.dumps(d))
    many = replay.page({'titulo': '</script><b>', 'versoes': [{'nome': 'a', 'replay': d}]})
    assert many.count('</script>') == t.count('</script>'), 'a name can not end the script'


def test_needs_a_recording():
    with pytest.raises(ValueError, match='record'):
        replay.film(run(load('solo-loop'), 1, 1))


def test_the_board_knows_the_vocations():
    assert set(board.PAPEL) >= {p['vocation'] for p in F['players']}
