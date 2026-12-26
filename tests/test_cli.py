import json
from io import StringIO
from pathlib import Path

import pytest

from tibia_hunt_sim import cli, from_reading, gui, supplies
from tibia_hunt_sim.cli import main
from tibia_hunt_sim.scenario import load, names


def out(capsys, *argv) -> str:
    code = main(list(argv))
    t = capsys.readouterr()
    assert code == 0, t.err
    return t.out


def err(capsys, *argv) -> str:
    assert main(list(argv)) == 2
    return capsys.readouterr().err


def test_run(capsys):
    t = out(capsys, 'run', 'solo-loop', '--minutes', '3', '--set', 'damage_factor=1.1')
    assert 'solo-loop with damage_factor=1.1, 3 min, seed 1' in t and 'kills_per_h' in t and 'paladin' in t
    d = json.loads(out(capsys, 'run', 'solo-loop', '--minutes', '3', '--seeds', '4,6', '-j', '1', '--json'))
    assert set(d['runs']) == {'4', '6'} and d['runs']['4']['kills_per_h'] > 0
    assert 'standard deviation' in out(capsys, 'run', 'solo-loop', '--minutes', '3', '--seeds', '4,6', '-j', '1', '--all')


@pytest.mark.slow
def test_compare_and_sweep(capsys):
    t = out(capsys, 'compare', 'solo-loop', '--set', 'damage_factor*=1.3', '--seeds', '2', '--minutes', '3', '-j', '1')
    assert 'kills_per_h' in t and '%' in t
    d = json.loads(out(capsys, 'compare', 'solo-loop', '--set', 'damage_factor*=1.3', '--seeds', '2', '--minutes', '3', '-j', '1', '--json', '--metric', 'kills_per_h'))
    assert d['rows'][0]['metric'] == 'kills_per_h' and d['seeds'] == [1, 2]
    t = out(capsys, 'compare', 'solo-loop', '--both', 'damage_factor=.8', '--set', 'damage_factor=.9', '--seeds', '2', '--minutes', '3', '-j', '1')
    assert t.startswith('both variants with: damage_factor=.8\nchange: damage_factor=.9')
    t = out(capsys, 'sweep', 'solo-loop', '--path', 'damage_factor', '--values', '0.8,1.3', '--seeds', '2', '--minutes', '3', '-j', '1')
    assert '1.3' in t and 'seeds' in t


def test_power_and_cycle(capsys):
    assert 'laps with the change' in out(capsys, 'power', '--sd', '4', '--effect', '3%', '--laps', '3,10')
    assert json.loads(out(capsys, 'power', '--sd', '4', '--effect', '3', '--json'))['pairs'] > 5
    a = json.loads(out(capsys, 'cycle', '--delay', '0.1', '--late', '0', '--wait', '0', '--json'))
    assert a['now'][0]['shots_h'] == pytest.approx(3600 / 2.1)
    assert 'damage/h' in out(capsys, 'cycle', '--delay', '0.1,0.2,0.3', '--shot', '4000', '--spell', '9000')


def test_replay_and_export(capsys, tmp_path):
    r, x = tmp_path / 'r.html', tmp_path / 's.jsonl'
    assert 'MB' in out(capsys, 'replay', 'solo-loop', '--minutes', '1', '-o', str(r)) and r.stat().st_size > 20000
    assert '121 frame' in out(capsys, 'export', 'solo-loop', '--as-seen-by', 'paladin', '--minutes', '1', '-o', str(x)) and x.exists()
    assert 'There are: paladin' in err(capsys, 'export', 'solo-loop', '--as-seen-by', 'druid', '-o', str(tmp_path / 'no.jsonl'))
    assert not (tmp_path / 'no.jsonl').exists()


@pytest.mark.parametrize('name', names())
def test_new_scenario(capsys, tmp_path, name):
    p = tmp_path / 'mine.json'
    assert 'hunt-sim run' in out(capsys, 'new', str(p), '--from', name)
    a, b = load(name), load(p)
    assert b.pop('name') == 'mine' and a.pop('name') == name
    assert b['map'].pop('file') == 'mine.txt' and a['map'].pop('file') and a == b and '"help"' in p.read_text('utf-8')
    assert 'exists already' in err(capsys, 'new', str(p))


def test_errors_are_short(capsys):
    assert 'no scenario' in err(capsys, 'run', 'nope')
    assert "no 'damge_factor'" in err(capsys, 'run', 'solo-loop', '--set', 'damge_factor=2')
    assert 'no change' in err(capsys, 'compare', 'solo-loop')
    with pytest.raises(SystemExit):
        main(['run', 'solo-loop', '--minutes', '0'])
    with pytest.raises(SystemExit):
        main(['power', '--sd', 'much', '--effect', '3'])


# -- the commands with arguments of their own, and the window

@pytest.mark.parametrize('name, word', [('from-reading', '--leader'), ('supplies', 'plan')])
def test_commands_of_other_modules(capsys, name, word):
    with pytest.raises(SystemExit) as e:
        main([name, '--help'])
    assert e.value.code == 0 and word in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(['--help'])
    assert name in capsys.readouterr().out


def test_a_wrong_change_is_said_before_the_runs(monkeypatch, capsys):
    def never(*a, **k):
        raise AssertionError('a run began')
    monkeypatch.setattr(cli, 'compare', never)
    monkeypatch.setattr(cli, 'sweep', never)
    assert 'monsters.points: 4000 wanted' in err(capsys, 'compare', 'solo-loop', '--set', 'monsters.points=4000')
    assert 'not between' in err(capsys, 'sweep', 'solo-loop', '--path', 'monsters.respawn_jitter', '--values', '.1,7')


@pytest.mark.parametrize('args', [('run', 'solo-loop'), ('from-reading', 'x.jsonl'), ('supplies', 'plan', 'x.csv')])
def test_ctrl_c_is_no_traceback(monkeypatch, capsys, args):
    def stop(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(cli.sc, 'load', stop)
    monkeypatch.setattr(from_reading, 'main', stop)
    monkeypatch.setattr(supplies, 'main', stop)
    assert main(list(args)) == 130 and capsys.readouterr().err.strip() == 'stopped'


def test_without_arguments_a_window_or_the_help(monkeypatch, capsys):
    opened = []
    monkeypatch.setattr(gui, 'main', lambda: opened.append(1) or 0)
    assert main([]) == 0 and main(['gui']) == 0 and len(opened) == 2 and not capsys.readouterr().out

    def no_screen():
        raise RuntimeError('no window can be opened here')
    monkeypatch.undo()
    monkeypatch.setattr(gui, 'window', no_screen)
    assert main([]) == 0
    c = capsys.readouterr()
    assert 'usage: hunt-sim' in c.out and 'no window can be opened here' in c.err
    assert main(['gui']) == 1 and not capsys.readouterr().out       # it was asked for: this is an error


def test_progress_for_the_window_is_one_line_each():
    f = StringIO()
    w = cli._Lines(f)
    for t in ('\r1/2 runs   ', '\r2/2 runs   ', '\r' + ' ' * 60 + '\r', 'a message\n'):
        w.write(t)
    assert w.isatty() and f.getvalue() == '1/2 runs\n2/2 runs\na message\n'
