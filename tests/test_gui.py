"""The window: the parts that work without one, the program that it starts, and one window that is never shown."""
import csv
import json
import os
import re
import shlex
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from tibia_hunt_sim import cli, from_reading, gui, gui_model as gm, supplies
from tibia_hunt_sim.experiment import compare
from tibia_hunt_sim.gui_text import LANGUAGES, TEXT
from tibia_hunt_sim.metrics import KEYS
from tibia_hunt_sim.players import WHEN
from tibia_hunt_sim.scenario import load, names, with_changes

PARTY = load('party-circuit')
ALL_VALUES = [(n, v) for n in names() for rule in ('', *gm.RULES) for who in (gm.ALL, *gm.players(load(n))) for v in gm.values(load(n), who, rule)]


# -- words

def test_every_text_is_in_both_languages():
    a, b = TEXT['en'], TEXT['pt']
    assert a.keys() == b.keys() and set(LANGUAGES) == {'en', 'pt'}
    for k in a:
        assert sorted(re.findall(r'\{\d\}', a[k])) == sorted(re.findall(r'\{\d\}', b[k])), k
        assert '\u2014' not in a[k] + b[k]
    assert {*gui.PARTS, *WHEN, *gm.RULES, *gm.METRICS} <= a.keys() and {k for k in gm.METRICS} <= KEYS.keys()


@pytest.mark.parametrize('lang', LANGUAGES)
def test_every_setting_has_a_name_and_an_explanation(lang):
    for _, v in ALL_VALUES:
        assert '{' not in v.name(TEXT[lang]) + v.help(TEXT[lang]) and len(v.help(TEXT[lang])) > 5
    assert 'exura sio on the leader' in ' '.join(v.name(TEXT['en']) for v in gm.values(PARTY, 'druid'))


# -- changes

def find(s, path):
    for k in re.findall(r'[^.\[\]]+', path):
        s = next(v for n, v in s.items() if n != 'help') if k == '*' else s[int(k)] if isinstance(s, list) else s[k]
    return s


def test_every_setting_changes_its_value():
    for n, v in ALL_VALUES:
        s = load(n)
        assert v.change(v.shown()) is None
        new = {'percent': 50, 'word': 'by_time' if v.now != 'by_time' else 'by_count'}.get(v.kind, v.low + 1 if v.now != v.low + 1 else v.low + 2)
        old, got = find(s, v.path), find(with_changes(s, v.change(str(new))), v.path)
        assert got == (pytest.approx(old / 2) if v.kind == 'percent' else new), v.path


def test_what_a_person_can_write():
    p, h = gm.values(PARTY)[0], gm.values(PARTY)[1]
    assert (p.key, p.change(' 150 '), h.change('112,5')) == ('points', 'monsters.points=150', 'species.*.hp*=1.125')
    for v, t, key in ((p, 'many', 'bad_number'), (p, 'nan', 'bad_number'), (p, 'inf', 'bad_number'), (p, '1.5', 'bad_whole'), (p, '100000', 'bad_range'), (h, '', 'bad_number'), (h, '-3', 'bad_range')):
        with pytest.raises(ValueError) as e:
            v.change(t)
        assert e.value.args[0] == key
        assert TEXT['pt'][key].format(*(a.name(TEXT['pt']) if isinstance(a, gm.Value) else a for a in e.value.args[1:]))


def test_changes_become_a_command_line():
    c = gm.Changes(PARTY)
    assert c.check() == [] and c.words(TEXT['en']) == []
    c.text = {'monsters.points': '150', 'leader.leave.rate': '3', 'leader.leave.rule': 'by_count', 'leader.leave.count': '4', 'players.druid.follow.distance': '4'}
    assert c.move('paladin', 0, -1) == 0 and c.move('paladin', 0, 1) == 1 and c.move('knight', 5, 1) == 5
    c.attack['druid'][0]['min_targets'], c.attack['monk'][1]['when'] = 5, 'never'
    c.other = ' new_box.age_s=2 ; players.monk.damage*=1.1'
    sets = c.check()
    assert 'monsters.points=150' in sets and 'leader.leave.count=4' in sets and not any('rate' in t or 'distance' in t for t in sets)      # not used, not changed
    s = with_changes(PARTY, sets)
    assert {p: s['players'][p]['attack'] for p in c.attack} == c.attack and s['new_box']['age_s'] == 2
    assert [q['spell'] for q in s['players']['paladin']['attack'][:2]] == ['exevo mas san', 'exevo tempo mas san']
    for k in LANGUAGES:
        assert len(c.words(TEXT[k])) == 3 + 4 + 2 and 'by_count' not in ' '.join(c.words(TEXT[k]))
    c.other = 'monsters.pionts=3'
    with pytest.raises(ValueError, match='bad_change') as e:
        c.check()
    assert 'pionts' in e.value.args[1]


def test_the_command_line_accepts_the_arguments_of_the_window(tmp_path, capsys):
    sets = ['players.paladin.attack[0].spell=exevo mas san', 'species.*.hp*=1.2', 'monsters.points=150']
    args = gm.compare_arguments('my hunt.json', sets, 20, 30, 4)
    assert (t := gm.line(args)).startswith('hunt-sim compare "my hunt.json" --set "players.paladin') and '--set monsters.points=150' in t and shlex.split(t)[1:] == args
    a = cli._arguments(args)
    assert (a.scenario, a.sets, a.seeds, a.minutes, a.j) == ('my hunt.json', sets, '1-20', 30, 4)
    assert cli._arguments(gm.compare_arguments('solo-loop', sets, 5, 10, 1, True)).seeds == '1001-1005'
    a = cli._arguments(gm.replay_arguments('solo-loop', sets, 7, 2.5, 'x.html'))
    assert (a.command, a.seed, a.minutes, a.output, a.sets) == ('replay', 7, 2.5, 'x.html', sets)
    # these two read their own arguments: a wrong name would end with SystemExit, a missing file with a sentence and 2
    lost = str(tmp_path / 'lost.jsonl')
    assert cli.main(gm.reading_arguments(lost, str(tmp_path / 'x.json'), {'Some Druid': 'druid', 'A B': 'none'}, 'Some Knight', True, 2, True)) == 2
    assert 'lost.jsonl' in capsys.readouterr().err
    for more in ({'fit': False}, {'scenario': 'x.json'}, {'start': '12:30'}):
        assert cli.main(gm.reproduce_arguments(lost, str(tmp_path / 'x.html'), {'Some Druid': 'druid'}, 'Some Knight', **more)) == 2
        assert 'lost.jsonl' in capsys.readouterr().err
    assert cli.main(gm.supplies_arguments([lost], 12, 'mana potion = 600, health=80')) == 2 and 'lost.jsonl' in capsys.readouterr().err
    assert gm.supplies_arguments(['a.csv'], 12, 'mana potion = 600,')[-2:] == ['--have', 'mana potion=600']


def test_time_and_files():
    assert gm.estimate(PARTY, 20, 30, 1) > 3 * gm.estimate(PARTY, 20, 30, 4) > 3 * gm.estimate(load('solo-loop'), 20, 30, 4)
    assert gm.made_file('v/hunt.a.jsonl') == 'v/hunt.a-hunt.json'


# -- what the program says

def test_messages_become_progress():
    assert gm.progress('3/12 runs') == ('runs_done', ('3', '12'), .25)
    assert gm.progress('health, run 1 of 2')[:2] == ('m_health', ('1', '2')) and gm.progress('fit, round 2 of 6')[:2] == ('m_fit', ('2', '6'))
    assert gm.progress('3 runs with new seeds')[0] == 'm_check' and gm.progress('something new') == ('working', (), None)


def test_errors_are_a_sentence():
    assert gm.error_text(['1/2 runs', 'hunt-sim: a.json: this is not JSON']) == 'a.json: this is not JSON'
    assert gm.error_text(['hunt-sim from-reading: one', '  two']) == 'one\n  two'
    assert gm.error_text(['usage: hunt-sim supplies', 'hunt-sim supplies plan: error: argument --laps: no']) == 'argument --laps: no'
    assert gm.error_text(['Traceback', 'MemoryError', '']) == 'MemoryError' and gm.error_text([]) == '?'


def test_the_questions_about_a_video_are_understood():
    """The words come from from_reading.py: this test fails when they change."""
    party = ['Some Knight', "Some D'ruid", 'Some Monk']
    r = from_reading.Reading(.5, 'Some Knight', [], [], party)
    with pytest.raises(ValueError) as e:
        from_reading.roles(r, None, {})
    assert gm.questions(str(e.value)) == (party, {})
    with pytest.raises(ValueError) as e:
        from_reading.roles(r, 'Some Knight', {'Some Monk': 'monk'})
    lead, ask = gm.questions(str(e.value))
    assert not lead and list(ask) == party[:2] and all(ask.values())
    assert gm.questions('no lap was found') == ([], {})


def fake(s, seed, minutes):
    """A run without a simulation: kills follow the damage, the other values do not."""
    d, luck = s['damage_factor'], (seed * 37 % 11 - 5) / 100
    return SimpleNamespace(metrics={'kills_per_h': 2000 * (d / 1.05 + luck), 'xp_per_h': 0., 'damage_per_h': 6e7 * (1 + luck), 'laps_per_h': 16.5, 'box_s': 10 / d + luck,
                                    'damage_taken_per_h': 4e6 * d, 'zero_health_per_h': 2 * d + luck, 'druid': {'lowest_health_pct': 40 - 9 * d + luck}})


def result(change: str, seeds=10) -> dict:
    return json.loads(json.dumps(compare(fake, PARTY, change, seeds, 5, 1)))


def test_the_result_in_plain_words(tmp_path):
    r = result('damage_factor*=1.1')
    T = {q['metric']: q for q in gm.rows(r, 'en')}
    assert [T[k]['result'] for k in ('kills_per_h', 'damage_per_h', 'laps_per_h', 'box_s', 'damage_taken_per_h', 'zero_health_per_h', 'druid.lowest_health_pct')] == \
        ['B is better', 'the same', 'the same', 'shorter in B', 'B is worse', 'B is worse', 'B is worse'] and 'xp_per_h' not in T
    q = T['druid.lowest_health_pct']
    assert '%' not in q['difference'] + q['range'] and q['difference'] == '-0.9'                                        # points of health, not % of %
    assert T['kills_per_h']['difference'] == '+10.0 %' and re.fullmatch(r'\+\d+\.\d to \+\d+\.\d %', T['kills_per_h']['range'])
    assert gm.headline(r, 'en').startswith('B is better: +10.0 % monsters per hour (+') and TEXT['en']['but_deaths'] in gm.headline(r, 'en')
    assert 'B é melhor: +10,0 %' in gm.headline(r, 'pt') and T['damage_per_h']['a'].count(',') == 2 and gm.rows(r, 'pt')[1]['a'].count('.') == 2
    assert gm.headline(result('damage_factor*=.9'), 'en').startswith('B is worse: -10.0 %')
    assert gm.headline(result('new_box.age_s=2'), 'en') == TEXT['en']['head_equal']
    assert gm.headline(result('damage_factor*=1.1', 3), 'en') == 'Only 3 pairs of runs. For a conclusion use 6 or more.'
    noise = result('damage_factor*=1.0001')
    k = next(q for q in noise['rows'] if q['metric'] == 'kills_per_h')
    k.update(verdict='open', pct_low=-1.2, pct_high=1.3, sees_pct=2.)
    assert 'No clear difference' in gm.headline(noise, 'en') and '(-1.2 to +1.3 %)' in gm.headline(noise, 'en') and '2.0 % or more' in gm.headline(noise, 'en')
    r['rows'] = [q for q in r['rows'] if q['metric'] != 'kills_per_h']
    assert gm.headline(r, 'en') == TEXT['en']['head_none']


@pytest.mark.parametrize('lang, mark, point', [('en', ',', '.'), ('pt', ';', ',')])
def test_table_for_a_spreadsheet(tmp_path, lang, mark, point):
    p = tmp_path / 't.csv'
    gm.write_csv(result('damage_factor*=1.1'), str(p), lang)
    T = list(csv.DictReader(p.open(encoding='utf-8-sig', newline=''), delimiter=mark))
    k = T[0]
    assert k['metric'] == 'kills_per_h' and float(k['B'].replace(point, '.')) / float(k['A'].replace(point, '.')) == pytest.approx(1.1, abs=.001)
    assert (k['pairs'], k['seeds'], k['changes'], k['result']) == ('10', '1-10', 'damage_factor*=1.1', TEXT[lang]['better']) and point in k['difference_pct']


# -- the program in another process

def wait(job) -> tuple[list[str], int, str]:
    lines = []
    while isinstance(q := job.lines.get(timeout=300), str):
        lines.append(q)
    return lines, *q


@pytest.mark.slow
def test_a_job_tells_its_progress_and_its_result():
    lines, code, out = wait(gui.Job([*gm.compare_arguments('solo-loop', ['damage_factor=1.3'], 2, 1, 1), '--json']))
    assert code == 0 and lines == [f'{k}/4 runs' for k in range(1, 5)] and json.loads(out)['sets'] == ['damage_factor=1.3']
    lines, code, out = wait(gui.Job(['compare', 'lost.json', '--set', 'a=1']))
    assert code == 2 and 'lost.json' in gm.error_text(lines) and not out


@pytest.mark.slow
def test_stop_ends_a_job():
    j = gui.Job([*gm.compare_arguments('party-circuit', ['damage_factor=1.3'], 100, 600, 2), '--json'])
    assert j.p.poll() is None
    j.stop()
    assert wait(j)[1] != 0 and j.p.poll() is not None


@pytest.mark.slow
@pytest.mark.skipif(os.name != 'nt', reason='job objects are a part of Windows')
def test_a_killed_window_does_not_leave_its_program_behind():
    args = gm.compare_arguments('solo-loop', ['damage_factor=1.3'], 100, 600, 1)
    code = f'from tibia_hunt_sim import gui; j = gui.Job({args!r}); print(j.p.pid, flush=True); j.p.wait()'
    k = {'text': True, 'errors': 'replace', 'creationflags': subprocess.CREATE_NO_WINDOW}
    w = subprocess.Popen([sys.executable, '-c', code], stdout=subprocess.PIPE, env={**os.environ, 'PYTHONPATH': os.path.dirname(os.path.dirname(gui.__file__))}, **k)
    pid = w.stdout.readline().strip()
    there = lambda: pid in subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/NH'], capture_output=True, **k).stdout
    assert pid and there()
    w.kill()
    w.wait()
    for _ in range(50):
        if not there():
            break
        time.sleep(.1)
    assert not there()


# -- the window

@pytest.fixture
def app(monkeypatch):
    """A window that is built but never shown."""
    for again in (True, True, False):                                # Tcl sometimes cannot read its own files on Windows, and can a moment later
        try:
            root = gui.window()
            break
        except RuntimeError as e:
            if not again or '.tcl' not in str(e):
                pytest.skip(str(e))
    root.withdraw()
    a = gui.App(root, 'en')
    a.unexpected = []                                                # a wrong field is a ValueError with the name of a message; everything else is a mistake of the window
    root.report_callback_exception = lambda k, e, t: (isinstance(e, ValueError) and e.args and e.args[0] in TEXT['en'] or a.unexpected.append(e), a.broken(k, e, t))
    yield a
    assert root.state() == 'withdrawn'
    root.destroy()
    assert not a.unexpected, a.unexpected


def finish(a) -> None:
    while a.job:
        a.root.update()
        time.sleep(.02)


@pytest.mark.slow
def test_the_window(app, monkeypatch, tmp_path):
    a, opened = app, []
    monkeypatch.setattr(gui, 'show_file', opened.append)
    body = lambda w: w.get('1.0', 'end').strip()
    for lang in ('pt', 'en'):
        a.set_language(lang)
        for p in gui.PARTS:
            a.show(p)
            a.root.update_idletasks()
        assert a.root.title() == TEXT[lang]['title'] and 'knight' in body(a.w_hunt) and body(a.w_changes) == TEXT[lang]['no_changes']
    a.compare()                                                      # nothing is changed: a sentence, and no run
    assert a.status[0] == 'same' and not a.job
    field = next(w for w in a.f_all.winfo_children() if w.winfo_class() == 'TSpinbox')
    field.set('150')
    assert a.sets() == ['monsters.points=150'] and '--set monsters.points=150' in body(a.w_changes)
    field.set('many')
    assert a.sets() is None and a.status[0] == 'bad_number' and 'not a number' in body(a.w_changes)
    a.reset()
    a.c_player.set('druid')
    a.fill_player()
    a.spell_moved(1)
    a.v_least.set('7')
    first, second = (f'players.druid.attack[{i}]' for i in (0, 1))
    assert a.sets() == [f'{first}.spell=exevo fur tera', f'{first}.min_targets=2', f'{second}.spell=exevo tera hur', f'{second}.min_targets=7']
    a.c_example.current(names().index('solo-loop'))
    a.kind()
    assert a.source == 'solo-loop' and a.sets() == []
    a.v_other.set('damage_factor=1.3')
    a.v_runs.set('2'), a.v_minutes.set('1'), a.v_jobs.set('1')
    a.compare()
    assert a.job and str(a.b_start['state']) == 'disabled'
    finish(a)
    assert a.status[0] == 'done' and len(a.t_result.get_children()) >= 6 and 'Only 2 pairs' in a.l_head['text'] and 'damage_factor=1.3' in a.l_what['text'] and not opened
    a.set_language('pt')
    assert 'Só 2 pares' in a.l_head['text']
    a.v_length.set('1')
    a.watch()
    finish(a)
    assert opened == [a.page] and open(a.page, encoding='utf-8').read().rstrip().endswith('</html>')
    os.remove(a.page)
    p = tmp_path / 'laps.csv'
    p.write_text('lap,item,used\n' + ''.join(f'{i},mana potion,{50 + i}\n' for i in range(1, 6)))
    a.v_laps.set(str(p))
    a.supplies()
    finish(a)
    assert 'mana potion' in body(a.w_supplies)
    a.v_laps.set(str(tmp_path / 'lost.csv'))
    a.supplies()
    assert a.status[0] == 'no_file' and not a.job
    a.v_file.set(str(tmp_path / 'lost.json'))
    a.v_kind.set('file')
    a.kind()
    assert a.status[0] == 'failed' and a.source == 'solo-loop'       # the hunt from before stays


def test_a_hunt_folder_and_the_button_reproduce(app, monkeypatch, tmp_path):
    """The folder goes to the program; the page of reproduce opens; a scenario that was made from this hunt is used again."""
    a, sent, opened = app, [], []
    monkeypatch.setattr(gui, 'Job', lambda args: sent.append(args) or SimpleNamespace(lines=gui.queue.Queue(), stop=lambda: None))
    monkeypatch.setattr(gui, 'show_file', opened.append)
    p = tmp_path / 'my.hunt'
    a.v_kind.set('folder')
    a.v_folder.set(str(p))
    a.reproduce()
    assert a.status == ('no_folder', (str(p),)) and not sent
    p.mkdir()
    a.v_from.set('twelve')
    a.reproduce()
    assert a.status == ('bad_time', ('twelve',)) and not sent
    a.v_from.set('12:30')
    a.reproduce()
    assert sent[-1][:2] == ['reproduce', str(p)] and sent[-1][sent[-1].index('--from') + 1] == '12:30' and '--scenario' not in sent[-1]
    a.job.lines.put((0, 'the numbers'))
    finish(a)
    assert opened == [a.next_page] and a.w_hunt.get('1.0', 'end').strip() == 'the numbers' and str(a.b_reproduce['state']) == 'normal'
    assert gm.made_file(str(p)) == str(p) + '-hunt.json', 'a point in the name of a folder is no ending'
    cli.main(['new', gm.made_file(str(p)), '--from', 'solo-loop'])
    monkeypatch.setattr('tkinter.messagebox.askyesno', lambda *q: True)
    a.make()
    assert sent[-1][:2] == ['from-reading', str(p)] and a.v_kind.get() == 'folder'
    a.job.lines.put((0, 'the report'))
    finish(a)
    a.reproduce()
    assert sent[-1][-2:] == ['--scenario', gm.made_file(str(p))] and a.v_kind.get() == 'folder'
    a.job.lines.put((2, ''))
    a.job.lines.put('')
    finish(a)


def test_a_video_with_unknown_players(app, monkeypatch, tmp_path):
    """The program asks, the window shows the questions, and the answers go back to the program."""
    a, sent = app, []
    monkeypatch.setattr(gui, 'Job', lambda args: sent.append(args) or SimpleNamespace(lines=gui.queue.Queue(), stop=lambda: None))
    p = tmp_path / 'hunt.jsonl'
    p.write_text('')
    a.make()
    assert a.status[0] == 'no_reading' and not sent
    a.v_reading.set(str(p))

    def answer(code, *lines, out=''):
        a.make()
        for t in (*lines, (code, out)):
            a.job.lines.put(t)
        finish(a)
    answer(2, 'hunt-sim from-reading: who walks in front? Say it with --leader NAME. There are: Some Knight, Some Druid')
    assert a.status[0] == 'ask_leader' and a.ask_who[0] == ['Some Knight', 'Some Druid']
    a.v_leader.set('Some Knight')
    answer(2, 'hunt-sim from-reading: the vocation of these players is not known:', '  Some Knight: leader', '  Some Druid: usually 4 tiles from Some Knight (n = 90)',
           'Say it for each of them: --role "Some Knight=ROLE" --role "Some Druid=ROLE"')
    assert a.status[0] == 'ask_role' and a.ask_who[1]['Some Druid'].startswith('usually 4') and a.v_leader.get() == 'Some Knight'
    a.v_roles['Some Knight'].set('knight'), a.v_roles['Some Druid'].set('druid')
    cli.main(['new', gm.made_file(str(p)), '--from', 'solo-loop'])   # what the program would write
    monkeypatch.setattr('tkinter.messagebox.askyesno', lambda *q: True)
    answer(0, out='the report')
    assert sent[-1][-1] == '--replace' and ['--leader', 'Some Knight', '--role', 'Some Knight=knight', '--role', 'Some Druid=druid'] == sent[-1][7:13]
    assert a.status[0] == 'made' and a.source == gm.made_file(str(p)) and a.w_hunt.get('1.0', 'end').strip().endswith('\n\nthe report') and a.ask_who == ([], {})


def body(w) -> str:
    return w.get('1.0', 'end').strip()


def fields(f) -> list:
    return [w for w in f.winfo_children() if w.winfo_class() == 'TSpinbox']


@pytest.fixture
def no_program(monkeypatch):
    """Commands are kept in a list and never started."""
    sent = []
    monkeypatch.setattr(gui, 'Job', lambda args: sent.append(args) or SimpleNamespace(lines=gui.queue.Queue(), stop=lambda: None))
    return sent


def test_the_questions_come_to_an_end(app, no_program, tmp_path):
    """A person answers one player and tries again: the program asks only for the others, and every answer is sent with the next command."""
    a, p = app, tmp_path / 'hunt.jsonl'
    p.write_text('')
    a.v_reading.set(str(p))
    a.v_fit.set(False)
    party = {'Some Knight': 'knight', 'Some Druid': 'druid', 'Some Monk': 'monk'}
    r = from_reading.Reading(.5, 'Some Knight', [], [], list(party))
    roles = lambda: dict(t.split('=') for i, t in enumerate(no_program[-1]) if no_program[-1][i - 1] == '--role')
    for k in range(len(party)):
        a.make()
        assert roles() == dict(list(party.items())[:k])
        with pytest.raises(ValueError) as e:                         # the real question of the program
            from_reading.roles(r, 'Some Knight', roles())
        for t in ('hunt-sim from-reading: ' + str(e.value)).splitlines():
            a.job.lines.put(t)
        a.job.lines.put((2, ''))
        finish(a)
        assert list(a.ask_who[1]) == list(party), 'the players that have an answer stay, so it can be seen and changed'
        assert a.status[0] == 'ask_role'
        a.v_roles[list(party)[k]].set(list(party.values())[k])
    a.make()
    assert roles() == party
    a.job.lines.put((1, ''))
    finish(a)
    assert a.status[0] == 'failed'
    a.v_reading.set(str(tmp_path / 'other.jsonl'))
    assert a.ask_who == ([], {}) and not a.v_roles                   # another video has other players


@pytest.mark.parametrize('text, kind', [(json.dumps(load('solo-loop')), 'reading'), ('{', 'example')])
def test_the_button_shows_the_hunt_that_is_used(app, no_program, tmp_path, text, kind):
    """Another hunt can be chosen while a scenario is made.  The new one comes later, so it is the one of all parts then, if it can be read."""
    a, p = app, tmp_path / 'hunt.jsonl'
    p.write_text('')
    a.v_reading.set(str(p))
    a.make()
    a.v_kind.set('example')
    a.kind()
    with open(a.made, 'w', encoding='utf-8') as f:
        f.write(text)
    a.job.lines.put((0, 'text'))
    finish(a)
    assert a.v_kind.get() == a.active == kind and (a.source == a.made) == (kind == 'reading')


def test_the_name_of_a_file_in_the_field_is_the_hunt(app, tmp_path):
    """The field and the hunt of the other parts are the same thing."""
    a, p = app, tmp_path / 'mine.json'
    cli.main(['new', str(p), '--from', 'solo-loop'])
    assert a.source == 'party-circuit' and TEXT['en']['party-circuit'] in a.l_a['text']
    a.v_file.set(str(p))
    a.show('change')                                                 # nobody pressed a button for the file
    assert a.source == str(p) and a.v_kind.get() == 'file' and 'mine.json' in a.l_a['text'] and a.status[0] != 'failed'
    a.show('hunt')
    a.v_file.set(str(tmp_path / 'lost.json'))
    a.typed()
    assert a.status[0] == 'failed' and a.source == str(p) and a.v_kind.get() == 'file' and 'mine.json' in a.l_a['text']
    a.c_example.current(names().index('solo-loop'))
    a.v_kind.set('example')
    a.kind()
    a.say('ready')
    a.typed()                                                        # leaving the field again does not bring the old error back
    assert a.source == 'solo-loop' and a.status[0] == 'ready' and TEXT['en']['solo-loop'] in a.l_a['text']
    a.typed(True)                                                    # but Return does
    assert a.status[0] == 'failed' and a.source == 'solo-loop' and a.v_kind.get() == 'example'


def test_numbers_in_portuguese(app, no_program):
    a = app
    a.set_language('pt')
    V = gm.values(a.changes.s, gm.ALL, a.changes.rule())
    pick = lambda f: next((v, w) for v, w in zip([v for v in V if v.kind != 'word'], fields(a.f_all)) if f(v))
    v, w = pick(lambda v: v.high >= 1000 and v.kind != 'percent')
    w.set('1.000')
    assert a.sets() == [f'{v.path}=1000'] and '1000' in body(a.w_changes)
    a.v_runs.set('1.000')
    assert a.how_much()[0] == 1000
    a.reset()
    v, w = pick(lambda v: v.whole)
    w.set('30,5')
    assert '30,5' in body(a.w_changes) and '30.5' not in body(a.w_changes), 'the message shows the number as it was written'
    a.reset()
    v, w = pick(lambda v: v.kind == 'percent')
    w.set('112,5')
    assert a.sets() == [f'{v.path}*=1.125'] and '112,5' in body(a.w_changes)
    w.event_generate('<<Increment>>')
    assert w.get() == gm.plain(112.5 + v.step).replace('.', ',')
    w.event_generate('<<Decrement>>')
    assert w.get() == '112,5'
    a.set_language('en')
    assert next(q for q in fields(a.f_all) if q.get() == '112.5') and a.sets() == [f'{v.path}*=1.125']
    a.v_least.set('x')
    assert a.status[0] == 'bad_whole'
    a.v_least.set('500')
    assert a.status[0] == 'bad_range'


def test_errors_are_never_silent(app, monkeypatch, tmp_path):
    a, p = app, tmp_path / 'hunt.jsonl'
    p.write_text('')
    a.v_reading.set(str(p))
    a.v_jobs.set('')
    a.b_make.invoke()
    a.root.update()
    assert a.status[0] == 'bad_whole' and not a.job and TEXT['en']['jobs'] in a.status[1]
    a.v_jobs.set('2')

    def lost(args):
        raise FileNotFoundError(2, 'not there')
    monkeypatch.setattr(gui, 'Job', lost)
    a.b_make.invoke()
    assert a.status[0] == 'no_program' and not a.job and str(a.b_make['state']) == 'normal'
    monkeypatch.setattr(gui, 'reading_arguments', lambda *q: 1 / 0)
    try:
        a.b_make.invoke()                                            # a mistake in the program
    except Exception as e:
        a.root.report_callback_exception(type(e), e, e.__traceback__)
    assert a.status[0] == 'failed' and 'ZeroDivisionError' in a.status[1][0] and len(a.unexpected) == 1
    a.unexpected.clear()


@pytest.mark.parametrize('lang', LANGUAGES)
def test_no_name_is_cut_off(app, lang):
    """The left column has a fixed width: every line of it must fit, for every player and every rule."""
    a = app
    a.set_language(lang)

    def fits(part, *what):
        a.root.update_idletasks()
        assert a.left[part].winfo_reqwidth() <= int(a.column['width']), (part, *what)
    for s in names():
        a.c_example.current(names().index(s))
        a.kind()
        for rule in gm.RULES:
            a.rows_of(a.f_all, gm.values(a.changes.s, gm.ALL, rule))
            fits('change', s, rule)
        for p in gm.players(a.changes.s):
            a.c_player.set(p)
            a.fill_player()
            fits('change', s, p)
    a.ask_who = ['Some Long Knight Name', "Some D'ruid"], {'Some Long Knight Name': 'leader', "Some D'ruid": 'usually 4 tiles from Some Long Knight Name (n = 90)'}
    a.ask_again()
    for p in gui.PARTS:
        fits(p)


def test_messages_and_options_in_the_window(app, no_program, tmp_path):
    a, p = app, tmp_path / 'laps.csv'
    p.write_text('lap,item,used\n')
    a.set_language('pt')
    a.v_laps.set(str(p))
    a.v_have.set('mana potion=1.000')
    a.v_more.set('--every 10')
    a.supplies()
    assert no_program[-1][-4:] == ['--have', 'mana potion=1000', '--every', '10']
    a.job.lines.put('hunt-sim supplies: there are no laps with a use')
    a.job.lines.put((2, ''))
    finish(a)
    assert 'nenhuma volta' in body(a.w_supplies) and 'nenhuma volta' in a.l_status['text']
    a.v_more.set('--way-in "mana')
    a.supplies()
    assert a.status[0] == 'bad_quotes' and not a.job
    a.v_other.set('monsters.pionts=3')
    assert 'aqui não existe' in body(a.w_changes) and a.sets() is None and 'aqui não existe' in a.l_status['text']
    a.v_other.set('')
    a.watch()
    assert no_program[-1][-2] == '-o'
    a.stop()
    a.job.lines.put((1, ''))
    finish(a)
