"""A simulated hunt is written as a file and as a hunt folder: both must give the same reading, and a second screen must fill true places."""
import json
from collections import Counter

import numpy as np
import pytest
from hunt_folder import write

from tibia_hunt_sim import export, from_reading as fr, hunt_data as hd
from tibia_hunt_sim.engine import run
from tibia_hunt_sim.scenario import load


@pytest.fixture(scope='module')
def hunt():
    return run(load('party-circuit'), 7, 12, 3, record=export.FPS)


@pytest.fixture(scope='module')
def druid(hunt):
    return list(export.records(hunt, 'druid', .3))


@pytest.fixture(scope='module')
def sorcerer(hunt):
    return list(export.records(hunt, 'sorcerer', .3))


@pytest.fixture(scope='module')
def folder(druid, sorcerer, tmp_path_factory):
    return write(tmp_path_factory.mktemp('hunt') / 'two', druid, sorcerer)


def as_file(rows, path):
    path.write_text('\n'.join(map(json.dumps, rows)), 'utf-8')
    return path


def test_file_and_folder_are_the_same_reading(druid, tmp_path):
    a, b = hd.load(as_file(druid, tmp_path / 'r.jsonl')), hd.load(write(tmp_path / 'one', druid))
    name = lambda n: n.split()[-1].lower() + '-1'
    assert (b.me, b.party, b.hp, b.mana, b.on_map, b.step) == ('druid-1', [name(n) for n in a.party], a.hp, a.mana, True, a.step)
    assert [p.place for p in a.pictures] == [p.place for p in b.pictures]
    assert [{name(k): v for k, v in p.players.items()} for p in a.pictures] == [p.players for p in b.pictures]
    assert [sorted(m[1:] for m in p.monsters) for p in a.pictures] == [sorted(m[1:] for m in p.monsters) for p in b.pictures]
    assert [(t, name(w), s, q and name(q)) for t, w, s, q in a.casts] == b.casts
    assert b.roles == {f'{r}-1': r for r in ('knight', 'paladin', 'druid', 'sorcerer', 'monk')}
    M, N = fr.measure(a, 'Sim Knight'), fr.measure(b, 'knight-1')
    assert M == N and M['monsters_per_lap'][1] > 100
    assert {name(k): len(v) for k, v in a.numbers.bars.items()} == {k: len(v) for k, v in b.numbers.bars.items()}


def test_which_screen(folder, druid):
    assert hd.load(folder).me == 'druid-1' and hd.load(folder, 'sorcerer-1').me == hd.load(folder, 'sorcerer').me == hd.load(folder, '2').me == 'sorcerer-1'
    with pytest.raises(ValueError, match=r"no screen of 'knight-1' in this hunt. There are: druid-1 \(\d+ pictures\), sorcerer-1"):
        hd.load(folder, 'knight-1')


def test_a_file_has_one_screen(druid, tmp_path):
    with pytest.raises(ValueError, match='a file has one screen, and this one is of Sim Druid'):
        hd.load(as_file(druid[:60], tmp_path / 'r.jsonl'), 'Sim Knight')


@pytest.mark.parametrize('place', ('map', 'local'))
def test_a_second_screen_fills_true_places(hunt, druid, sorcerer, tmp_path, place):
    """Two places at different moments are compared with the film: also when each screen counts its steps from its own zero."""
    one = hd.load(write(tmp_path / 'one', druid, place=place))
    two = hd.load(write(tmp_path / 'two', druid, sorcerer, place=place))
    N = [p['name'] + '-1' for p in hunt.record['players']]
    truth = {f['t']: {n: tuple(q[:2]) for n, q in zip(N, f['players'])} for f in hunt.record['frames']}
    new = right = 0
    for p, q in zip(one.pictures, two.pictures):
        assert p.t == q.t and p.players.items() <= q.players.items() and p.monsters == q.monsters, 'what the first screen shows stays'
        T = truth[p.t]
        for n in q.players.keys() - p.players.keys():
            new += 1
            right += (q.players[n][0] - q.place[0], q.players[n][1] - q.place[1]) == (T[n][0] - T[two.me][0], T[n][1] - T[two.me][1])
    assert new == right > 50 and any(p.more for p in two.pictures)
    assert any('the screen of sorcerer-1 filled' in n for n in two.notes)


def test_a_second_screen_with_another_clock(druid, sorcerer, tmp_path):
    """A wrong clock is found and corrected, also for bars and spells.  One that is wrong by minutes is not used at all."""
    late = lambda s: [q | {'t': q['t'] + s} for q in sorcerer]
    good, one = hd.load(write(tmp_path / 'good', druid, sorcerer)), hd.load(write(tmp_path / 'one', druid))
    his = lambda r: [(round(t, 3), w) for t, n, w, _ in r.casts if n == 'sorcerer-1']
    bars = lambda r: [(round(t, 3), h, m) for t, h, m in r.numbers.bars['sorcerer-1']]
    for wrong, words in ((1.5, '1.5 s ahead'), (-1, '1 s behind'), (21, '21 s ahead')):
        r = hd.load(write(tmp_path / str(wrong), druid, late(wrong)))
        assert any(f'the clock of the screen of sorcerer-1 was {words}, that was corrected' in n for n in r.notes), r.notes
        assert set(his(r)) == set(his(good)) != set() and set(bars(r)) == set(bars(good)) and len(bars(r)) > len(bars(one))
        assert [p.players for p in r.pictures] == [p.players for p in good.pictures]
    r = hd.load(write(tmp_path / 'b', druid, late(200.)))
    assert any('the screen of sorcerer-1 was not used' in n and 'one of the clocks is wrong' in n for n in r.notes) and not any(p.more for p in r.pictures)
    assert bars(r) == bars(one) and his(r) == his(one), 'nothing at a wrong time'


def test_a_second_screen_with_an_unknown_clock(druid, sorcerer, tmp_path):
    f = write(tmp_path / 'a', druid, sorcerer)
    text = (f / 'sources.csv').read_text('utf-8').splitlines()
    (f / 'sources.csv').write_text('\n'.join([*text[:2], text[2].replace(',500,0,0,', ',500,0,4000,')]), 'utf-8')
    assert any('the error of its clock is 4 s' in n for n in hd.load(f).notes)


def test_segments_of_own_steps_are_kept_apart(druid, tmp_path):
    """Each part counts from its own zero: the longest one gives the map, and no stop or lap goes over a break."""
    r = hd.load(write(tmp_path / 'a', druid, place='local', segment=lambda t: int(t > 240) + int(t > 700)))
    assert not r.on_map and len(r.parts) == 3 and sum(b - a for a, b in r.parts) == len(r.pictures)
    assert r.ground.pictures[0].t > 240 and r.ground.pictures[-1].t == 700
    S = fr.stops(r, 'knight-1')
    assert len(S) > 20 and all(any(a <= s.first and s.last < b for a, b in r.parts) for s in S)
    assert sorted(fr.lap_seconds(r)) == sorted(v for a, b in r.parts for v in fr.lap_seconds(r.piece(a, b)))
    assert any('longest part without a break, 7.7 of' in n for n in r.notes)


def test_holes_are_holes(druid, tmp_path):
    f = write(tmp_path / 'a', druid)
    T = (f / 'frames.csv').read_text('utf-8').splitlines()
    head = T[0].split(',')
    v = head.index('view')
    rows = [q.split(',') for q in T[1:]]
    for q in rows[100:140]:
        q[v] = '0'
    (f / 'frames.csv').write_text('\n'.join([T[0], *map(','.join, rows)]), 'utf-8')
    a = {p.t for p in hd.load(f).pictures}
    assert len(a) == len(rows) - 40 and not any(float(q[head.index('t_ms')]) / 1000 in a for q in rows[100:140])


def test_rates_only_where_it_was_read():
    n = hd.Numbers(sums={('kills', ''): hd.pieces([(0., 60.), (600., 660.)], np.array([5., 30., 300., 610.]), np.ones(4))})
    rate, seconds = n.rate('kills')
    assert seconds == 120 and rate == pytest.approx(3 * 3600 / 120), 'the kill at 300 s was in a time that was not read'
    assert n.rate('kills', '', 0, 60) == (pytest.approx(120.), 60.) and n.rate('kills', '', 100, 500) == (None, 0) and n.rate('damage', 'x') == (None, 0)
    assert hd.grown([(0, 10.), (10, 30.), (40, 90.), (50, 5.), (60, 25.)]) == [(0, 10, 20.), (50, 60, 20.)], 'a closed panel and a reset are not known'


def test_one_wrong_digit_is_not_the_lowest_health():
    n = hd.Numbers(bars={'x': [(1, 90., None), (2, 9., None), (3, 88., None), (4, 60., 5.), (5, 55., None), (30, 20., None)]})
    assert n.lowest('x') == (60., 6) and n.lowest('x', 0, 2.5) == (90., 2) and n.lowest('x', 25) == (None, 1) and n.lowest('y') == (None, 0)


def test_log_and_panel_of_a_folder(druid, tmp_path):
    """Hits and kills count where coverage says that the log was read; a panel wins over the log; hits between members do not count."""
    base = {'source': 1, 'origin': 'observed', 'conf': .99}
    hits = [base | {'kind': 'hit', 't_ms': 1000 * t, 'actor': 1, 'target': 1100, 'value': 50} for t in range(1, 121)]
    hits += [base | {'kind': 'hit', 't_ms': 5000, 'actor': 1, 'target': 2, 'value': 9999}, base | {'kind': 'hit', 't_ms': 6000, 'actor': 1100, 'target': 1, 'value': 100}]
    dead = [base | {'kind': 'death', 't_ms': 1000 * t, 'target': 1100} for t in range(10, 101, 10)]
    read = [{'entity': 1, 'channel': 'hit', 'source': 1, 't0_ms': 0, 't1_ms': 60000, 'state': 'read'},
            {'entity': '', 'channel': 'death', 'source': 1, 't0_ms': 0, 't1_ms': 60000, 'state': 'read'},
            {'entity': '', 'channel': 'death', 'source': 1, 't0_ms': 60000, 't1_ms': 120000, 'state': 'not_read'}]
    panel = [{'t_ms': 1000 * t, 'source': 1, 'panel': 'party_hunt', 'name': 'damage', 'entity': 3, 'value': 40 * t, 'conf': .99} for t in range(0, 101, 5)]
    n = hd.load(write(tmp_path / 'a', druid, events=hits + dead, coverage=read, counters=panel)).numbers
    assert n.rate('damage', 'knight-1') == (pytest.approx(180000), 60) and n.rate('taken', 'knight-1')[0] == pytest.approx(6000)
    assert n.rate('kills') == (pytest.approx(360), 60) and n.rate('damage', 'druid-1') == (pytest.approx(144000), 100)
    assert n.rate('damage', 'monk-1') == (None, 0), 'no line is not zero'
    assert n.rate('xp', 'druid-1') == (None, 0)


def test_experience_of_the_log_and_of_the_panel(druid, tmp_path):
    """Each member has his own lines in the log; the XP panel counts for the member whose screen it is on, and is used when there is no log of him."""
    base = {'source': 1, 'origin': 'observed', 'conf': .99}
    lines = [base | {'kind': 'xp', 't_ms': 1000 * t, 'actor': 1, 'value': 200} for t in range(1, 121)]
    read = [{'entity': 1, 'channel': 'xp', 'source': 1, 't0_ms': 0, 't1_ms': 60000, 'state': 'read'}]
    panel = [{'t_ms': 1000 * t, 'source': 1, 'panel': p, 'name': 'XP Gain', 'entity': '', 'value': 100 * t, 'conf': .99}
             for t in (*range(0, 321, 32), 600) for p in ('xp_analyser', 'hunt_analyser')]
    n = hd.load(write(tmp_path / 'a', druid, events=lines, coverage=read, counters=panel)).numbers
    assert n.rate('xp', 'knight-1') == (pytest.approx(720000), 60)
    assert n.rate('xp', 'druid-1') == (pytest.approx(360000), 320), 'one panel is counted once, and a long hole is not known'
    assert n.rate('xp', 'monk-1') == (None, 0)


def test_bars_without_a_full_value(druid, tmp_path):
    """A reader that sees only points: the full value is the highest one that was seen three times."""
    f = write(tmp_path / 'a', druid)
    T = [q.split(',') for q in (f / 'vitals.csv').read_text('utf-8').splitlines()]
    drop = [T[0].index(c) for c in ('hp_max', 'hp_pct', 'mana_max', 'mana_pct')]
    for q in T[1:]:
        if 'own_bar' in q:
            for i in drop:
                q[i] = ''
    (f / 'vitals.csv').write_text('\n'.join(map(','.join, T)), 'utf-8')
    a, b = hd.load(write(tmp_path / 'b', druid)), hd.load(f)
    assert 0 < b.hp <= a.hp and b.hp > .9 * a.hp and b.numbers.lowest(b.me)[0] == pytest.approx(a.numbers.lowest(a.me)[0], abs=8)


def test_what_is_wrong_is_said(druid, tmp_path):
    f = write(tmp_path / 'a', druid[:80])
    (f / 'hunt.json').unlink()
    with pytest.raises(ValueError, match='there is no hunt.json'):
        hd.load(f)
    (f / 'hunt.json').write_text('{"format": "hunt-tables", "version": "2.0"}', 'utf-8')
    with pytest.raises(ValueError, match='the tables have version 2.0, this program reads 1.x'):
        hd.load(f)
    f = write(tmp_path / 'b', druid[:80])
    (f / 'positions.csv').unlink()
    with pytest.raises(ValueError, match=r'the table positions is missing \(neither positions.parquet nor positions.csv\)'):
        hd.load(f)
    f = write(tmp_path / 'c', druid[:80])
    text = (f / 'frames.csv').read_text('utf-8')
    (f / 'frames.csv').write_text(text.replace('segment', 'part', 1), 'utf-8')
    with pytest.raises(ValueError, match='frames.csv: there is no column segment'):
        hd.load(f)
    (f / 'frames.csv').write_text(text.replace('\n1,1,', '\nx,1,', 1), 'utf-8')
    with pytest.raises(ValueError, match='frames.csv: could not convert'):
        hd.load(f)


def test_the_private_part_is_never_read(druid, tmp_path, capsys):
    r = hd.load(write(tmp_path / 'a', druid, about={'private': {'people': {'druid-1': 'Real Name'}, 'video': 'somewhere'}}))
    assert 'Real Name' not in repr(r) and 'somewhere' not in repr(r)


def test_parquet(druid, tmp_path, monkeypatch):
    """The same tables as Parquet; without pyarrow a sentence says what to do."""
    f = write(tmp_path / 'a', druid)
    pq, pa = pytest.importorskip('pyarrow.parquet'), pytest.importorskip('pyarrow')
    from pyarrow import csv as pc
    g = tmp_path / 'p'
    g.mkdir()
    (g / 'hunt.json').write_bytes((f / 'hunt.json').read_bytes())
    for k, want in hd.NEEDED.items():
        text = {c: pa.string() for c in want if c in hd.TEXT}
        pq.write_table(pc.read_csv(f / f'{k}.csv', convert_options=pc.ConvertOptions(column_types=text, null_values=[''], strings_can_be_null=True)), g / f'{k}.parquet')
    a, b = hd.load(f), hd.load(g)
    assert [(p.place, p.players, p.monsters) for p in a.pictures] == [(p.place, p.players, p.monsters) for p in b.pictures] and a.casts == b.casts
    import builtins
    real = builtins.__import__
    monkeypatch.setattr(builtins, '__import__', lambda n, *a, **k: (_ for _ in ()).throw(ImportError(n)) if n.startswith('pyarrow') else real(n, *a, **k))
    with pytest.raises(ValueError, match=r'need the package pyarrow. Install it \(pip install pyarrow\), or write the folder with tibia-vod tables --csv'):
        hd.load(g)


def test_folder_to_scenario(folder, tmp_path, capsys):
    out = tmp_path / 'my-hunt.json'
    assert fr.main([str(folder), '-o', str(out), '-j', '1', '--runs', '0']) == 0
    s = load(out)
    assert Counter(n for n in s['players'] if n != 'help') == Counter(('knight', 'paladin', 'druid', 'sorcerer', 'monk')) and s['leader']['who'] == 'knight'
    assert '-1' not in ''.join(s['players']) and 'full laps' in capsys.readouterr().out
