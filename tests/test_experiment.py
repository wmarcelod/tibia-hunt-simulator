import json
import multiprocessing
import os
import subprocess
import sys
import time
from types import SimpleNamespace

import numpy as np
import pytest

from tibia_hunt_sim import experiment as ex

SCENARIO = {'help': 'a tiny one', 'gain': 0., 'noise': 0.,
            'players': {'help': 'five', 'knight': {'damage': 10}, 'paladin': {'damage': 20, 'attack': [{'spell': 'a', 'when': 'always'}, {'spell': 'b'}]}},
            'species': [{'name': 'Mud Thing', 'hp': 100}, {'name': 'Ash Thing', 'hp': 300}]}


def fake(scenario, seed, minutes):
    """Stands for the simulator: a lucky or unlucky world for each seed, a known gain, and noise that depends on the variant."""
    if scenario.get('broken') in (seed, 'all'):
        raise ZeroDivisionError('the cave is empty')
    world = np.random.default_rng([seed, 1]).normal(1000, 150)
    own = np.random.default_rng([seed, 2, int(1000 * scenario['noise'])]).normal(0, 30) if scenario['noise'] else 0
    return SimpleNamespace(metrics={'kills_per_h': world * (1 + scenario['gain']) + own, 'damage': {'knight': 5. * minutes, 'note': 'text'},
                                    'zero_health': int(seed % 5 == 0 and scenario['gain'] > 0), 'deaths': None if seed == 2 else 1, 'when': 'today'})


def row(r, metric):
    return next(q for q in r if q['metric'] == metric)


# --- changes

def test_changes():
    c = lambda *s: ex.changed(SCENARIO, s)
    assert c('players.paladin.attack[0].when=new_box')['players']['paladin']['attack'][0]['when'] == 'new_box'
    assert c('players.paladin.attack[1]={"spell": "c", "min_targets": 3}')['players']['paladin']['attack'][1]['min_targets'] == 3
    assert [p['damage'] for k, p in c('players.*.damage*=1.5')['players'].items() if k != 'help'] == [15, 30]
    assert [s['hp'] for s in c('species[*].hp+=50')['species']] == [150, 350] and c('species.Ash Thing.hp=1')['species'][1]['hp'] == 1
    assert c('gain=0.5', 'gain*=2')['gain'] == 1 and c('players.*=1')['players'] == {'help': 'five', 'knight': 1, 'paladin': 1}
    assert c('+players.knight.cooldowns.exori mas=6.3')['players']['knight']['cooldowns'] == {'exori mas': 6.3}
    assert [c(f'gain={v}')['gain'] for v in ('.03', '-.5', '+2', '1e3', '7', '5.')] == [.03, -.5, 2, 1000, 7, 5]
    assert SCENARIO['players']['knight'] == {'damage': 10}           # the original stays


@pytest.mark.parametrize('bad, hint', [
    ('players.paladn.damage=1', 'knight, paladin'), ('players.knight.dmg=1', r'write \+ before'), ('species.Fire Thing.hp=1', 'Mud Thing'), ('gain', 'path=value'),
    ('species[7].hp=1', 'Mud Thing'), ('players.paladin.attack[0].when*=2', 'must be a number'), ('gain.more=1', 'plain value'),
    ('gain*=fast', 'must be a number'), ('gain=0,5', 'must be a number')])
def test_typing_errors_are_not_silent(bad, hint):
    with pytest.raises(ValueError, match=hint):
        ex.changed(SCENARIO, bad)


def test_seed_lists():
    assert ex.seed_list(3) == ex.seed_list('3') == [1, 2, 3] and ex.seed_list('101-103, 7') == [101, 102, 103, 7] and ex.seed_list([5]) == [5] and ex.seed_list('4-4') == [4]
    for bad in ('a', '3,', 0, '5,5', '9-4'):
        with pytest.raises(ValueError):
            ex.seed_list(bad)


# --- compare

def test_compare_on_the_same_seeds():
    r = ex.compare(fake, SCENARIO, 'gain=.03', seeds=20, minutes=10, j=1)
    k = row(r['rows'], 'kills_per_h')
    assert k['pct'] == pytest.approx(3) and k['pct_low'] == pytest.approx(3) and k['up'] == 20 and k['verdict'] == 'up'        # 15 % between seeds, but not inside a pair
    assert row(r['rows'], 'damage.knight')['verdict'] == 'equal' and row(r['rows'], 'deaths')['n'] == 19                       # not measured in seed 2
    assert row(r['rows'], 'zero_health')['pct'] is None and row(r['rows'], 'zero_health')['diff'] == .2
    assert {q['metric'] for q in r['rows']} == {'kills_per_h', 'damage.knight', 'zero_health', 'deaths'}
    json.dumps(r)
    t = ex.compare_text(r)
    assert '20 pairs of runs (seeds 1-20), 10 min each' in t and '+3.0 %' in t and 'equal in every seed' in t and '20/0/0' in t
    assert 'damage.knight' not in t and 'that are not shown: 1' in t
    r = ex.compare(fake, SCENARIO, 'gain=.03', seeds=6, j=1, metrics=['damage.*', 'deaths'])
    assert [q['metric'] for q in r['rows']] == ['damage.knight', 'deaths'] and 'damage.knight' in ex.compare_text(r)


def test_no_effect_is_reported_with_its_size():
    r = ex.compare(fake, SCENARIO, 'noise=1', seeds=20, j=1, metrics=['kills_per_h'])
    q, = r['rows']
    assert q['verdict'] == 'open' and q['pct_low'] < 0 < q['pct_high'] and 1 < q['sees_pct'] < 4
    assert f"no effect shown (these runs would probably find {q['sees_pct']:.1f} % or more)" in ex.compare_text(r)


@pytest.mark.slow
def test_processes_give_the_same_numbers():
    said = []
    a, b = [ex.compare(fake, SCENARIO, ['gain=.01', 'noise=2'], seeds='11-14', minutes=5, j=j, say=said.append) for j in (1, 2)]
    assert a == b and a['failed'] == [] and said[-1] == '8/8 runs' and len(said) == 16


def slow(scenario, seed, minutes):
    """A run that takes a minute, but for the first seed."""
    time.sleep(0 if seed == 1 else 60)
    return SimpleNamespace(metrics={'kills_per_h': 1.})


@pytest.mark.slow
def test_ctrl_c_ends_the_runs_at_once():
    """Python shows Ctrl+C as an exception in this process.  Before, it waited for the runs that had begun."""
    def stop(text):
        began.append(time.monotonic())
        raise KeyboardInterrupt
    began = []
    with pytest.raises(KeyboardInterrupt):
        ex.run_all(slow, {'a': {}, 'b': {}}, [1, 2, 3], 1, 3, stop)
    assert time.monotonic() - began[0] < 10 and not multiprocessing.active_children()


@pytest.mark.slow
@pytest.mark.skipif(os.name != 'nt', reason='the console of Windows')
def test_a_real_ctrl_c_in_a_console():
    """A program in a console that nobody sees gets a real Ctrl+C, like all its processes."""
    code = """import ctypes, subprocess, sys, time
k = ctypes.windll.kernel32
k.SetConsoleCtrlHandler(None, False)
p = subprocess.Popen(sys.argv[1:], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
while '1/40' not in (line := p.stdout.readline()):
    assert line, 'no run came to an end'
k.SetConsoleCtrlHandler(None, True)
t = time.monotonic()
k.GenerateConsoleCtrlEvent(0, 0)
rest = p.stdout.read()
print(p.wait(), time.monotonic() - t, repr(rest))"""
    command = [sys.executable, '-m', 'tibia_hunt_sim', 'compare', 'solo-loop', '--set', 'damage_factor=1.3', '--seeds', '20', '--minutes', '20', '-j', '2']
    p = subprocess.run([sys.executable, '-c', code, *command], capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=280,
                       env={**os.environ, 'PYTHONPATH': os.path.dirname(os.path.dirname(ex.__file__)), 'PYTHONUNBUFFERED': '1', 'HUNT_SIM_PROGRESS': '1'})
    code, seconds, rest = p.stdout.split(' ', 2)
    assert code == '130' and float(seconds) < 15 and 'Traceback' not in rest and 'stopped' in rest, p.stdout + p.stderr


def test_a_failed_seed_is_reported_and_left_out():
    r = ex.compare(fake, SCENARIO, ['+broken=3', 'gain=.1'], seeds=8, j=1)
    assert r['failed'] == [{'variant': 'new', 'seed': 3, 'error': 'ZeroDivisionError: the cave is empty'}] and row(r['rows'], 'kills_per_h')['n'] == 7
    assert 'failed runs (their pairs are left out): 1, first: new, seed 3: ZeroDivisionError' in ex.compare_text(r)
    with pytest.raises(RuntimeError, match='the variant failed'):
        ex.compare(fake, SCENARIO, '+broken=all', seeds=3, j=1)


def test_a_change_that_changes_nothing_is_refused():
    with pytest.raises(ValueError, match='as it is'):
        ex.compare(fake, SCENARIO, 'gain=0', seeds=2, j=1)
    with pytest.raises(ValueError, match='no run has the metric'):
        ex.compare(fake, SCENARIO, 'gain=1', seeds=2, j=1, metrics=['kils'])


# --- sweep

def test_sweep_finds_a_real_gain_and_proves_it_on_new_seeds():
    r = ex.sweep(fake, SCENARIO, 'gain', [-.05, 0, .02, .05], 'kills_per_h', seeds=8, j=1)
    assert r['best'] == '0.05' and r['same_as_base'] == ['0'] and [t['value'] for t in r['search']] == ['-0.05', '0.02', '0.05']
    assert r['proof_seeds'] == list(range(1001, 1009)) and r['proof']['pct'] == pytest.approx(5)
    q = ex.sweep(fake, {**SCENARIO, 'gain': .1}, 'gain*', [.5, 2], 'kills_per_h', seeds=6, j=1)
    assert q['best'] == '2' and q['proof']['pct'] == pytest.approx(100 * (1.2 / 1.1 - 1))                                   # a path that ends with * multiplies
    assert 'Trust the second number' in ex.sweep_text(r) and 'new seeds 1001-1008' in ex.sweep_text(r)
    assert ex.sweep(fake, SCENARIO, 'gain', [-.05, .02], 'kills_per_h', seeds=8, j=1, least=True)['best'] == '-0.05'
    json.dumps(r)


def test_the_best_of_many_useless_values_shrinks():
    first, second = [], []
    for k in range(25):
        r = ex.sweep(fake, {**SCENARIO, 'noise': 1}, 'noise', [2 + i for i in range(8)], 'kills_per_h',
                     seeds=range(100 * k + 1, 100 * k + 7), proof=range(9000 + 10 * k, 9006 + 10 * k), j=1)
        if r['best']:
            first.append(r['search'][int(r['best']) - 2]['pct']), second.append(r['proof']['pct'])
    assert len(first) >= 20 and np.mean(first) > 1 and abs(np.mean(second)) < 1                                             # nothing of it was real


def test_proof_seeds_must_be_new():
    with pytest.raises(ValueError, match='new seeds'):
        ex.sweep(fake, SCENARIO, 'gain', [.1], 'kills_per_h', seeds=8, proof='5-12', j=1)
    r = ex.sweep(fake, SCENARIO, 'gain', [.1], 'kills_per_h', seeds='1001-1006', proof='4', j=1)
    assert r['proof_seeds'] == [1007, 1008, 1009, 1010] and r['proof']['verdict'] == 'too few'


def test_nothing_better_than_the_base():
    r = ex.sweep(fake, SCENARIO, 'gain', ['-.1', '-.2'], 'kills_per_h', seeds=6, j=1)
    assert r['best'] is None and r['proof'] is None and r['failed'] == [] and 'nothing to prove' in ex.sweep_text(r)
    with pytest.raises(RuntimeError, match='all values failed'):
        ex.sweep(fake, {**SCENARIO, 'broken': 'no'}, 'broken', ['all'], 'kills_per_h', seeds=2, j=1)
