from types import SimpleNamespace

import pytest

from tibia_hunt_sim.rng import PURPOSES, stream
from tibia_hunt_sim.spells import area, chain, make_shape, shapes, spells
from tibia_hunt_sim.world import FAR, World, step_ms

ROOM = World(['#########', '#A......#', '#.......#', '#...B...#', '#.......#', '#......C#', '#########'])
WALL = World(['A.#..', '..#..', '....B'])


@pytest.mark.parametrize('speed, ground, ms', [(409, 150, 200), (609, 150, 150), (609, 100, 100), (195, 150, 350), (220, 150, 300)])
def test_step_time(speed, ground, ms):
    assert step_ms(speed, ground) == ms


def test_map_text():
    w = World(['; a comment', '#A*', '#..'])
    assert (w.width, w.height, sum(w.floor), list(w.places), len(w.births)) == (3, 2, 4, ['A'], 1)
    for rows, text in ((['A.A'], 'twice'), (['a'], 'unknown letter'), ([''], 'empty')):
        with pytest.raises(ValueError, match=text):
            World(rows)


def test_walking_field():
    a, b = ROOM.places['A'], ROOM.places['B']
    assert ROOM.field(b, 1)[a] == 3                                  # 3 right, 2 down: two of the steps are diagonal
    assert ROOM.field(b, 2)[a] == 5 and ROOM.field(b, 3)[a] == 5     # a diagonal step is as good as two straight ones, never better than them at 3
    assert ROOM.field(b, 1, 2)[a] == FAR
    assert WALL.field(WALL.places['B'], 1)[WALL.places['A']] == 4


def test_sight_and_area():
    a, b = WALL.places['A'], WALL.at(3, 0)
    assert not WALL.sees(a, b) and WALL.sees(a, WALL.at(1, 1))
    S = shapes()
    assert b not in area(WALL, S['circle-37'], a)
    c = ROOM.places['B']
    assert [len(area(ROOM, S[n], c)) for n in ('ring-8', 'circle-21', 'circle-37')] == [8, 21, 31]      # 37 without two rows of 3 tiles in the wall


def test_wave_turns_with_the_caster():
    s, i, X, Y = make_shape('w', {'kind': 'wave', 'widths': [1, 3]}), ROOM.at(4, 3), ROOM.X, ROOM.Y
    A = [{(X[j] - 4, Y[j] - 3) for j in area(ROOM, s, i, d)} for d in range(4)]
    assert A == [{(0, -1), (-1, -2), (0, -2), (1, -2)}, {(1, 0), (2, -1), (2, 0), (2, 1)}, {(0, 1), (-1, 2), (0, 2), (1, 2)}, {(-1, 0), (-2, -1), (-2, 0), (-2, 1)}]


def test_chain_goes_to_the_nearest():
    M = [SimpleNamespace(i=ROOM.at(x, 1)) for x in (1, 3, 5, 7)]
    s = lambda n, jump: make_shape('c', {'kind': 'chain', 'count': n, 'jump': jump})
    assert chain(ROOM, s(3, 2), M[0], M) == M[:3] and chain(ROOM, s(9, 2), M[0], M) == M and chain(ROOM, s(9, 1), M[0], M) == M[:1]


def test_step_goes_around_bodies():
    a, b, busy = ROOM.places['A'], ROOM.at(5, 1), bytearray(ROOM.size)
    assert ROOM.step(a, b, busy, 2) == ROOM.at(2, 1)
    busy[ROOM.at(2, 1)] = 1
    assert ROOM.step(a, b, busy, 2) == ROOM.at(2, 2)
    for x, y in ((2, 2), (1, 2)):
        busy[ROOM.at(x, y)] = 1
    assert ROOM.step(a, b, busy, 2) == 0


def test_wave_can_reach_the_sides():
    s, i = make_shape('w', {'kind': 'wave', 'widths': [3], 'beside': 2}), ROOM.at(4, 3)
    north, east = [{(ROOM.X[j] - 4, ROOM.Y[j] - 3) for j in area(ROOM, s, i, d)} for d in (0, 1)]
    assert north == {(-1, -1), (0, -1), (1, -1), (-2, 0), (-1, 0), (1, 0), (2, 0)}
    assert east == {(1, -1), (1, 0), (1, 1), (0, -2), (0, -1), (0, 1), (0, 2)}


def test_monster_stops_beside():
    goal, busy, i = ROOM.places['B'], bytearray(ROOM.size), ROOM.places['A']
    busy[goal] = 1
    for _ in range(9):
        if ROOM.distance(i, goal) == 1:
            break
        i = ROOM.step(i, goal, busy, 3, 60, True)
    assert ROOM.distance(i, goal) == 1


def test_streams_are_apart():
    assert stream(1, 'fight', 3, 4).random() == stream(1, 'fight', 3, 4).random()
    first = {stream(s, p, n, k).random() for s in (1, 2) for p in PURPOSES for n in range(5) for k in range(5)}
    assert len(first) == 2 * len(PURPOSES) * 25


def test_spell_table():
    A = spells()
    assert A['exori gran'].shape.name == 'ring-8' and A['exevo tempo mas san'].delay_s == 3
    assert all(s.source for s in A.values()), 'every number says where it comes from'
    assert all(s.damage > 0 and s.shape for s in A.values() if s.group != 'healing') and all(s.heal > 0 for s in A.values() if s.group == 'healing')
    changed = spells({'exori gran': {'damage': 1}, 'exori test': {'shape': 'one', 'damage': 5}})
    assert (changed['exori gran'].damage, changed['exori test'].damage, changed['exori gran'].cooldown_s) == (1, 5, A['exori gran'].cooldown_s)
    for extra, text in (({'x': {'shape': 'nose'}}, 'no shape'), ({'x': {'dmg': 1}}, 'not a field'),
                        ({'x': {'damage': 'a'}}, 'number'), ({'x': {'type': 'air'}}, 'not one of')):
        with pytest.raises(ValueError, match=text):
            spells(extra)
    with pytest.raises(ValueError, match='farther'):
        shapes({'big': {'kind': 'circle', 'r2': 900}})
    with pytest.raises(ValueError, match='missing'):
        shapes({'odd': {'kind': 'circle'}})
