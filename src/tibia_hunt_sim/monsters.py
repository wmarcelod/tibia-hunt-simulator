"""Monsters: when they wake, whom they follow, how they walk and hit.

A simple model that has what matters for a pull: they see 8 x 6 tiles, walk slower than players (a diagonal step costs three
straight ones), stand on one tile each, and keep their target most of the time."""
from __future__ import annotations

from dataclasses import dataclass, field

from .spells import Shape, area
from .world import FAR

CHASE = 45                                                           # longest way (in straight steps) that a monster follows
LOOK_MS, BLOCKED_MS = 300, 450                                       # a monster that stands looks again after this, or earlier when its next attack turn is due


@dataclass(frozen=True)
class AreaAttack:
    shape: Shape
    chance: float                                                    # for each attack turn
    damage: float
    spread: float
    aim: str                                                         # self | target | direction
    reach: int


@dataclass(frozen=True)
class Species:
    name: str
    number: int
    hp: float
    xp: float
    step: int                                                        # ms of a straight step
    melee: float
    melee_spread: float
    every: int                                                       # ms between attack turns
    areas: tuple[AreaAttack, ...] = ()
    factors: dict = field(default_factory=dict)                      # damage type -> factor, 1 = average monster


class Monster:
    __slots__ = 'id', 'point', 'life', 'kind', 'i', 'hp', 'target', 'awake', 'near', 'think', 'melee_at', 'area_at', 'held', 'blocked', \
        'saw', 'fight', 'mind'

    def __init__(self, point: int, life: int, kind: Species, i: int, near: bytearray, fight, mind):
        self.id, self.point, self.life, self.kind, self.i, self.hp = point * 1000 + life, point, life, kind, i, kind.hp
        self.target, self.awake, self.near = None, False, near       # near: tiles from which a player wakes it
        self.think = self.melee_at = self.area_at = self.held = self.blocked = self.saw = 0
        self.fight, self.mind = fight, mind


def choose(run, m: Monster):
    """The player to follow: the same one as before, except for the small chance to change; the nearest one at the start."""
    X, Y, i, seen, best, b = run.X, run.Y, m.i, [], None, 99
    x, y = X[i], Y[i]
    for p in run.players:
        dx, dy = abs(X[p.i] - x), abs(Y[p.i] - y)
        if dx <= run.view_x and dy <= run.view_y and run.world.field(p.i, run.monster_diagonal, CHASE)[i] != FAR:
            seen.append(p)
            if (dx if dx > dy else dy) < b:
                b, best = dx if dx > dy else dy, p
    p = m.target
    if p not in seen:
        return best
    if m.held > run.t:
        return p
    if m.mind.random() < run.target_change and len(seen) > 1:
        seen.remove(p)
        return seen[int(m.mind.random() * len(seen))]
    if m.blocked and run.t - m.blocked >= run.blocked_ms and best is not p:
        m.blocked = 0
        return best
    return p


def act(run, m: Monster) -> None:
    """One turn: once a second look for the target, hit when it is time, take one step when the target is not beside."""
    if m.hp <= 0 or not m.awake:
        return
    t = run.t
    if t >= m.think:
        m.think = t + 1000
        m.target = choose(run, m)
        if m.target:
            m.saw = t
        elif t - m.saw >= run.forget_ms:
            run.sleep(m)
            return
    p = m.target
    if p is None:
        run.at(m.think, act, m)
        return
    i, pi, k, X, Y = m.i, p.i, m.kind, run.X, run.Y
    dx, dy = X[pi] - X[i], Y[pi] - Y[i]
    dx, dy = (dx if dx > 0 else -dx), (dy if dy > 0 else -dy)
    d = dx if dx > dy else dy
    if t >= m.melee_at and d == 1:
        m.melee_at = t + k.every
        run.hurt(p, k.melee * (1 + k.melee_spread * (2 * m.fight.random() - 1)))
    if t >= m.area_at:                                               # the beat goes on while it walks, so a late step does not make the turns rarer
        m.area_at += k.every * int((t - m.area_at) // k.every + 1)
        for a in k.areas:
            if m.fight.random() < a.chance and d <= a.reach:
                strike_area(run, m, a, p)
    if d <= 1:
        m.blocked = 0
        run.at(min(t + LOOK_MS, m.melee_at, m.area_at), act, m)
        return
    j = run.world.step(i, pi, run.busy, run.monster_diagonal, CHASE, True)
    if not j:
        m.blocked = m.blocked or t
        run.at(min(t + BLOCKED_MS, m.area_at), act, m)
        return
    m.blocked = 0
    run.monster_at[i], run.busy[i] = None, 0
    run.monster_at[j], run.busy[j] = m, 1
    m.i = j
    run.at(t + (k.step * run.monster_diagonal if X[i] != X[j] and Y[i] != Y[j] else k.step), act, m)


def strike_area(run, m: Monster, a: AreaAttack, p) -> None:
    centre, turn, w = m.i, 0, run.world
    if a.aim == 'target':
        centre = p.i
        if not w.sees(m.i, centre):
            return
    elif a.aim == 'direction':
        dx, dy = run.X[p.i] - run.X[m.i], run.Y[p.i] - run.Y[m.i]
        turn = (1 if dx > 0 else 3) if abs(dx) > abs(dy) else (2 if dy > 0 else 0)
    A = area(w, a.shape, centre, turn)
    for q in run.players:
        if q.i in A:
            run.hurt(q, a.damage * (1 + a.spread * (2 * m.fight.random() - 1)))
    run.show(m.kind.name, 'monster area', A, m.i)
