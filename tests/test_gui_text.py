"""The words of the window: what the program says in English, numbers as people write them, and the command that can be copied."""
import json
import shlex

import pytest

from tibia_hunt_sim import cli, gui_model as gm
from tibia_hunt_sim.experiment import changed
from tibia_hunt_sim.gui_text import SAID, TEXT
from tibia_hunt_sim.scenario import load, with_changes

PARTY, SOLO = load('party-circuit'), load('solo-loop')


# -- numbers

@pytest.mark.parametrize('lang, text, number', [
    ('pt', '1.000', '1000'), ('pt', ' 12.500 ', '12500'), ('pt', '1.000.000,5', '1000000.5'), ('pt', '1,5', '1.5'), ('pt', '1.5', '1.5'), ('pt', '0.125', '0.125'), ('pt', '-2,25', '-2.25'),
    ('en', '1,000', '1000'), ('en', '1,000,000.5', '1000000.5'), ('en', '1,5', '1.5'), ('en', '1.000', '1.000'), ('en', '1000', '1000'), ('en', 'many', 'many')])
def test_a_number_as_people_write_it(lang, text, number):
    assert gm.dot(text, lang) == number


def test_the_list_of_changes_shows_the_number_that_was_understood():
    c = gm.Changes(PARTY)
    v = next(v for v in gm.values(PARTY) if v.kind == 'percent')
    c.text = {v.path: '112.50'}
    assert '112,5' in c.words(TEXT['pt'])[0] and '112.5' in c.words(TEXT['en'])[0] and '112,50' not in c.words(TEXT['pt'])[0]


def test_items_in_the_backpack():
    f = lambda t, lang='en', more='': gm.supplies_arguments(['a.csv'], 9, t, lang, more)[5:]
    assert f('mana potion=1.000, health potion=80', 'pt') == ['--have', 'mana potion=1000', '--have', 'health potion=80']
    assert f('mana potion=1,000; health potion=80') == ['--have', 'mana potion=1000', '--have', 'health potion=80']
    assert f('mana potion') == ['--have', 'mana potion']             # the program says what is missing
    assert f('', more='--every 10 --way-in "mana potion=30" --name C:\\v\\a=b') == ['--every', '10', '--way-in', 'mana potion=30', '--name', 'C:\\v\\a=b']
    assert f('', 'pt', '--keep "mana potion=1.000" --cuts=130,390') == ['--keep', 'mana potion=1000', '--cuts=130,390']
    with pytest.raises(ValueError) as e:
        f('', more='--way-in "mana potion=30')
    assert e.value.args[0] == 'bad_quotes'


# -- potions, and spells that are there twice

def test_zero_is_never_only_when_it_is():
    """A potion that gives mana too is still used when the mana is low, so "0 = never" would be wrong for it."""
    seen = set()
    for s in (PARTY, SOLO):
        for p in gm.players(s):
            V = {v.path: v for v in gm.values(s, p)}
            for i, q in enumerate(s['players'][p]['potions']):
                at = f'players.{p}.potions[{i}]'
                assert (f'{at}.hp_below' in V, f'{at}.mana_below' in V) == (bool(q['hp']), bool(q['mana'])), at
                both = bool(q['hp'] and q['mana'])
                seen.add(both)
                for k in ('hp_below', 'mana_below'):
                    if v := V.get(f'{at}.{k}'):
                        for lang, never in (('en', '0 = never'), ('pt', '0 = nunca')):
                            assert (never in v.help(TEXT[lang])) != both
    assert seen == {True, False}


def test_a_spell_that_is_there_twice_is_named_with_its_other_line():
    p, i, j = next((p, i, j) for p in gm.players(PARTY) for i, a in enumerate(PARTY['players'][p]['attack']) for j, b in enumerate(PARTY['players'][p]['attack']) if i < j and a['spell'] == b['spell'])
    c = gm.Changes(PARTY)
    c.attack[p][i]['when'] = 'never'
    for lang in TEXT:
        t, = c.words(TEXT[lang])
        assert TEXT[lang]['never'] in t and (f'line {j + 1}' if lang == 'en' else f'linha {j + 1}') in t
    c.attack[p][j]['when'] = 'never'
    assert len(c.words(TEXT['en'])) == 2 and not any('also in line' in t for t in c.words(TEXT['en']))
    assert 'every line' in TEXT['en']['h_spells'] and 'todas as linhas' in TEXT['pt']['h_spells']


def test_the_examples_for_other_changes_work():
    for lang in TEXT:
        c = gm.Changes(PARTY)
        c.other = TEXT[lang]['h_other'].split('\n')[1].split(': ', 1)[1]
        assert len(c.check()) == 5, lang


# -- the command

def test_the_copied_command_keeps_a_dollar_sign(monkeypatch):
    A = ['compare', "it's $5/a hunt.json", '--set', 'players.knight.attack[0].spell=exori mas', '--name', 'a`b', '-o', 'x$HOME.html', 'plain']
    monkeypatch.setattr(gm.os, 'name', 'posix')
    posix = gm.line(A)
    monkeypatch.setattr(gm.os, 'name', 'nt')
    windows = gm.line(A)
    monkeypatch.undo()
    assert shlex.split(posix) == ['hunt-sim', *A]
    assert windows == """hunt-sim compare 'it''s $5/a hunt.json' --set "players.knight.attack[0].spell=exori mas" --name 'a`b' -o 'x$HOME.html' plain"""
    assert gm.line(['compare', 'players[0].hp=1']) == 'hunt-sim compare "players[0].hp=1"' and gm.line(['gui'], '& "C:/a b/hunt-sim.exe"') == '& "C:/a b/hunt-sim.exe" gui'


# -- what the program says

def fails(capsys, *args) -> str:
    """The message of a command that must fail, as the window gets it."""
    try:
        assert cli.main(list(args)) != 0
    except SystemExit as e:
        assert e.code
    return gm.error_text(capsys.readouterr().err.splitlines())


def test_frequent_errors_are_in_portuguese(capsys, tmp_path):
    w = lambda name, text: ((tmp_path / name).write_text(text, 'utf-8'), str(tmp_path / name))[1]
    lost, broken, other = str(tmp_path / 'lost.json'), w('broken.json', '{"a": \n 1,}'), w('other.json', '{"a": 1}')
    laps = w('laps.csv', 'lap,item,used\n1,mana potion,50\n2,mana potion,55\n3,mana potion,52\n')
    frame = json.dumps({'type': 'frame', 't': 0})
    few = w('few.jsonl', '\n'.join([json.dumps({'type': 'layout', 'me': 'Some Knight'}), frame]))
    c, t = ['compare', 'solo-loop', '--set'], ['from-reading']
    M = [fails(capsys, *a) for a in (
        ['run', lost], ['run', broken], ['run', other], ['run', 'nope'], [*c, 'monsters.pionts=3'], [*c, 'monsters.points'], [*c, 'species.Fire Thing.hp=1'], [*c, 'damage_factor=high'],
        [*c, 'players.paladin.hp=-3'], [*c, 'monsters.points=1.5'], [*c, 'monsters.points=9999'], [*c, 'leader.leave.rule=by_mood'], [*c, 'players.paladin.attack[0].spell=exevo mas sann'],
        [*c, 'damage_factor.more=1'], [*c, '+damage_facto=1'], [*t, lost, '-o', lost + 'x'], [*t, w('text.jsonl', 'hello'), '-o', lost], [*t, w('no.jsonl', ''), '-o', lost], [*t, few, '-o', lost],
        ['supplies', 'plan', laps, '--laps', '5', '--have', 'mana potion'], ['supplies', 'plan', laps, '--laps', '5', '--have', 'rope=5'], ['supplies', 'plan', laps, '--laps', '5', '--have', 'mana potion=-5'],
        ['supplies', 'plan', w('bad.csv', 'a,b\n1,2\n'), '--laps', '5'], ['supplies', 'plan', str(tmp_path / 'lost.csv'), '--laps', '5'], ['supplies', 'plan', few, '--laps', '5'])]
    for m in M:
        assert m and gm.said(m, 'en') == m
        for line in m.splitlines()[:1]:
            assert any(p.fullmatch(line) for p, _ in SAID), line
            assert gm.said(line, 'pt') != line and '{' not in gm.said(line, 'pt').replace('{...}', '')
    assert gm.said(M[0], 'pt') == f'{lost}: este arquivo não existe' and 'linha 2, coluna' in gm.said(M[1], 'pt') and 'não é um cenário' in gm.said(M[2], 'pt')
    assert gm.said('something new', 'pt') == 'something new'         # better in English than not at all
    assert gm.said('usually 4 tiles from Some Knight (n = 90)', 'pt') == 'normalmente a 4 sqm de Some Knight, n = 90'


# -- the answer

def answer(lap: float, laps: str, kills: str) -> dict:
    """A comparison that was made up: laps of B take ``lap`` seconds."""
    q = {'n': 10, 'sees_pct': 1., 'pct': -5., 'pct_low': -6., 'pct_high': -4.}
    return {'rows': [{'metric': 'kills_per_h', 'verdict': 'down', 'base': 1000., 'new': 950., **q}, {'metric': 'laps_per_h', 'verdict': laps, 'base': 25., 'new': 3600 / lap, **q},
                     {'metric': 'kills_per_lap', 'verdict': kills, 'base': 40., 'new': 30., **q}]}


def test_the_answer_says_when_the_laps_are_too_fast():
    b = with_changes(SOLO, 'monsters.respawn_s=100')
    last = 100 * (1 + b['monsters']['respawn_jitter'])
    for lang in TEXT:
        s = TEXT[lang]['but_laps']
        assert s in gm.headline(answer(last - 5, 'up', 'down'), lang, b)
        for r in (answer(last + 5, 'up', 'down'), answer(last - 5, 'open', 'down'), answer(last - 5, 'up', 'open')):
            assert s not in gm.headline(r, lang, b)
    assert TEXT['en']['but_laps'] == 'The laps are now faster than the monsters come back.'


def test_a_spell_with_an_own_cooldown_can_be_exchanged():
    p, i = next((p, i) for p, q in PARTY['players'].items() if p != 'help' for i, a in enumerate(q['attack']) if a['spell'] in q['cooldowns'] and sum(b['spell'] == a['spell'] for b in q['attack']) == 1)
    old = PARTY['players'][p]['attack'][i]['spell']
    new = next(a['spell'] for k, a in enumerate(PARTY['players'][p]['attack']) if k != i)
    assert old not in changed(PARTY, f'players.{p}.attack[{i}].spell={new}')['players'][p]['cooldowns']
    assert with_changes(PARTY, f'players.{p}.attack[{i}].spell={new}')['players'][p]['attack'][i]['spell'] == new
