import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from tibia_hunt_sim.scenario import FOLDER, ScenarioError, check, load, names, with_changes
from tibia_hunt_sim.world import World

sys.path.insert(0, str(Path(__file__).parents[1] / 'tools'))
import make_cave  # noqa: E402

SMALL = {
    'format': 1, 'name': 'small', 'map': {'rows': ['#########', '#A..*..B#', '#..*.*..#', '#########']}, 'route': ['A', 'B'],
    'species': {'Test Beast': {'hp': 3000, 'xp': 10, 'speed': 200, 'melee': 100}}, 'monsters': {'points': 3, 'respawn_s': 5},
    'leader': {'who': 'knight', 'leave': {'rule': 'by_count', 'count': 0, 'min_s': 1}},
    'players': {'knight': {'vocation': 'knight', 'hp': 9000, 'mana': 5000, 'step_ms': 100,
                           'attack': [{'spell': 'exori gran'}], 'heal': [{'spell': 'exura med ico', 'below': 80}]}}}


def wrong(path: str, value) -> str:
    """The message after one change at ``path`` (keys with dots between them)."""
    d = deepcopy(SMALL)
    *way, last = path.split('.')
    b = d
    for k in way:
        b = b[int(k)] if isinstance(b, list) else b[k]
    b[int(last) if isinstance(b, list) else last] = value
    with pytest.raises(ScenarioError) as e:
        check(d)
    return str(e.value)


def test_shipped_scenarios():
    assert names() == ['party-circuit', 'solo-loop']
    for n in names():
        s = load(n)
        assert check(s) == s, 'a complete scenario stays the same'
        assert json.loads(json.dumps(s)) == s
        assert make_cave.make(n) == s['map']['rows'], 'the shipped map is the one that the tool makes'
    p = load('party-circuit')
    assert len(p['players']) == 6 and p['monsters']['points'] <= len(World(p['map']['rows']).births)
    kinds = [k for n, k in p['species'].items() if n != 'help']
    assert sum(k['hp'] for k in kinds) / 4 == 30000 and sum(k['xp'] for k in kinds) / 4 == 22000


def test_a_heal_for_the_caster_alone():
    d = deepcopy(SMALL)
    d['players']['druid'] = {'vocation': 'druid', 'hp': 9000, 'mana': 5000, 'step_ms': 100, 'heal': [{'spell': 'exura vita', 'who': 'druid', 'below': 80}, {'spell': 'exura sio', 'who': 'leader', 'below': 80}]}
    assert check(d)['players']['druid']['heal'][0]['who'] == 'druid'
    for who in 'leader', 'weakest', 'knight':
        d['players']['druid']['heal'][0]['who'] = who
        with pytest.raises(ScenarioError, match=r"players.druid.heal\[0\].who: 'exura vita' heals only the player who casts it"):
            check(d)
    d['spells'] = {'exura vita': {'range': 3}}
    assert check(d)


def test_defaults_are_written_out():
    s = check(SMALL)
    assert s['players']['knight']['attack'][0] == {'spell': 'exori gran', 'min_targets': 1, 'when': 'always', 'aim': None}
    assert s['leader']['wait']['max_s'] == 10 and s['damage_factor'] == 1 and s['monsters']['view'] == [8, 6]
    assert 'damage_factor' not in SMALL


@pytest.mark.parametrize('path, value, text', [
    ('damage_facto', 1, 'damage_facto: unknown name. Did you mean damage_factor?'),
    ('players.knight.attack.0.min_target', 2, 'players.knight.attack[0].min_target: unknown name. Did you mean min_targets?'),
    ('players.knight.attack.0.spell', 'exori grann', "Did you mean 'exori gran'?"),
    ('players.knight.attack.0.when', 'sometimes', "players.knight.attack[0].when: 'sometimes' is not one of always"),
    ('players.knight.attack.0.aim', 'direction', 'a circle cannot be aimed with'),
    ('players.knight.hp', '9000', "players.knight.hp: a number is needed, not '9000'"),
    ('players.knight.cooldowns', {'exori min': 3}, 'does not use this spell'),
    ('players.knight.follow', {'nearer': .6, 'farther': .6}, 'more than 1 together'),
    ('monsters.points', 30, 'the map has only 3 tiles'),
    ('monsters.points', 1.5, 'a whole number is needed'),
    ('monsters.respawn_jitter', 2, 'monsters.respawn_jitter: 2 is not between 0 and 1'),
    ('route', ['A', 'C'], "the map has no place 'C'"),
    ('route', ['A'], 'route: at least 2 needed'),
    ('map.rows', ['A#B', '*#*'], 'there is no way from A to B'),
    ('leader.who', 'druid', "there is no player 'druid'"),
    ('leader.leave.rule', 'by_mood', 'is not one of by_health'),
    ('leader.leave.table', [[50, 1.5], [None, .1]], 'leader.leave.table: rows of'),
    ('leader.leave.table', [[50, .5]], 'null in the last row'),
    ('species.Test Beast.factors', {'air': 1}, 'unknown damage type'),
    ('species.Test Beast.areas', [{'shape': 'chain-7', 'chance': .1, 'damage': 1}], 'is not a circle or wave'),
    ('spells', {'exori gran': {'shape': 'nose'}}, "there is no shape 'nose'")])
def test_errors_say_where_and_what(path, value, text):
    assert text in wrong(path, value)


def test_all_problems_at_once_and_missing_keys():
    d = deepcopy(SMALL)
    del d['players']['knight']['hp'], d['monsters']['respawn_s']
    with pytest.raises(ScenarioError) as e:
        check(d)
    assert set(str(e.value).split('\n')) == {'players.knight.hp: missing', 'monsters.respawn_s: missing'}


def test_change_by_path():
    p = load('party-circuit')
    q = with_changes(p, ['players.paladin.attack[0].when=always', 'damage_factor*=1.1', 'monsters.points+=5'])
    assert (q['players']['paladin']['attack'][0]['when'], q['damage_factor'], q['monsters']['points']) == ('always', pytest.approx(1.1 * p['damage_factor']), p['monsters']['points'] + 5)
    assert p['players']['paladin']['attack'][0]['when'] == 'new_box'
    with pytest.raises(ScenarioError, match='not one of always'):
        with_changes(p, 'players.paladin.attack[0].when=newbox')


def test_a_spell_with_an_own_cooldown_can_be_exchanged():
    """Its cooldown goes with it.  In a file the same is an error: there nobody asked for a change."""
    p, tried = load('party-circuit'), 0
    for n, q in p['players'].items():
        A = q['attack'] if n != 'help' else []
        for i, a in enumerate(A):
            if a['spell'] not in q['cooldowns'] or sum(a['spell'] == b['spell'] for b in A) > 1:
                continue
            new = next(b['spell'] for b in A if b['spell'] != a['spell'])
            k = with_changes(p, f'players.{n}.attack[{i}].spell={new}')['players'][n]
            assert k['attack'][i]['spell'] == new and k['cooldowns'] == {w: v for w, v in q['cooldowns'].items() if w != a['spell']}
            with pytest.raises(ScenarioError, match='does not use this spell'):      # a cooldown that somebody sets is never dropped in silence
                with_changes(p, [f'players.{n}.attack[{i}].spell={new}', f'players.{n}.cooldowns.{a["spell"]}=3'])
            d = deepcopy(p)
            d['players'][n]['attack'][i]['spell'] = new
            with pytest.raises(ScenarioError, match='does not use this spell'):
                check(d)
            tried += 1
    assert tried >= 3


def test_a_file_that_is_not_a_scenario(tmp_path):
    for t in ('{"a": 1}', '[1, 2]', '3'):
        (tmp_path / 'x.json').write_text(t)
        with pytest.raises(ScenarioError, match='x.json: this file is not a scenario of hunt-sim') as e:
            load(tmp_path / 'x.json')
        assert 'missing' not in str(e.value) and 'hunt-sim new' in str(e.value)


def test_files(tmp_path):
    (tmp_path / 'm.txt').write_text('\n'.join(['; mine', *SMALL['map']['rows']]))
    (tmp_path / 's.json').write_text(json.dumps(SMALL | {'map': {'file': 'm.txt'}}))
    assert load(tmp_path / 's.json')['map']['rows'] == SMALL['map']['rows']
    (tmp_path / 'broken.json').write_text('{"a": ')
    for name, text in ((tmp_path / 'broken.json', 'not JSON'), ('no-such', 'Known: party-circuit, solo-loop'), (tmp_path / 'none.json', 'cannot be read')):
        with pytest.raises(ScenarioError, match=text):
            load(name)
    (tmp_path / 's.json').write_text(json.dumps(SMALL | {'map': {'file': 'other.txt'}}))
    with pytest.raises(ScenarioError, match='other.txt is not beside the scenario'):
        load(tmp_path / 's.json')
    assert FOLDER.is_dir()
