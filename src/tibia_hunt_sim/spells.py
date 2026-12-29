"""Spells and areas: which tiles a spell reaches and which monsters stand there.  The numbers are in ``data/spells.json``."""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .world import PAD, World

DATA = Path(__file__).parent / 'data'
AIMS = 'self', 'best', 'target', 'leader', 'direction'
TYPES = 'physical', 'holy', 'fire', 'energy', 'earth', 'ice', 'death'


@dataclass(frozen=True, eq=False)
class Shape:
    """Offsets of the tiles around a centre, one list for each of the four directions (all the same for a circle)."""
    name: str
    kind: str                                                        # circle | wave | chain
    tiles: tuple[tuple[tuple[int, int], ...], ...] = ()
    count: int = 0                                                   # chain: at most so many monsters
    jump: int = 0                                                    # chain: tiles from one monster to the next

    @property
    def reach(self) -> int:
        """Largest distance from the centre."""
        return max((max(abs(x), abs(y)) for x, y in self.tiles[0]), default=0) if self.tiles else 0


def make_shape(name: str, d: dict) -> Shape:
    return _shape(name, json.dumps(d, sort_keys=True))


@lru_cache(maxsize=None)
def _shape(name: str, text: str) -> Shape:
    """One object for one drawing: the areas that a world keeps are found by this object, also in the next run."""
    d = json.loads(text)
    k = d.get('kind')
    try:
        s = _draw(name, k, d)
    except (KeyError, TypeError) as e:
        raise ValueError(f'shape {name}: {e} is missing or wrong') from None
    if max(s.reach, s.jump) > PAD:
        raise ValueError(f'shape {name}: it reaches farther than {PAD} tiles')
    return s


def _draw(name: str, k: str | None, d: dict) -> Shape:
    if k == 'circle':
        r = int(d['r2'] ** .5) + 1
        t = tuple((x, y) for y in range(-r, r + 1) for x in range(-r, r + 1) if x * x + y * y <= d['r2'] and (x or y or not d.get('hole')))
        return Shape(name, k, (t,) * 4)
    if k == 'wave':                                                  # row 1 is in front of the caster; drawn to the north, then turned
        t = [(s, -f) for f, w in enumerate(d['widths'], 1) for s in range(-(w // 2), w // 2 + 1)]
        t += [(s, 0) for n in range(1, d.get('beside', 0) + 1) for s in (-n, n)]
        return Shape(name, k, tuple(tuple(turn(x, y) for x, y in t) for turn in
                                    (lambda x, y: (x, y), lambda x, y: (-y, x), lambda x, y: (-x, -y), lambda x, y: (y, -x))))
    if k == 'chain':
        return Shape(name, k, count=d['count'], jump=d['jump'])
    raise ValueError(f'shape {name}: the kind {k!r} is not one of circle, wave, chain')


@dataclass(frozen=True)
class Spell:
    words: str
    name: str = ''
    vocation: str = ''
    group: str = 'attack'                                            # attack | healing | auto
    cooldown_s: float = 0.
    group_s: float = 2.
    mana: int = 0
    shape: Shape | None = None
    aim: str = 'self'
    range: int = 0
    damage: float = 0.                                               # mean for each monster hit
    heal: float = 0.
    heal_self: float = 0.                                            # for the caster: with an attack, or when he heals another one
    heal_other: float = 0.                                           # for one more member in reach, the caster too: the one who misses most
    spread: float = .3
    type: str = 'physical'
    delay_s: float = 0.
    second_group: str = ''                                           # spells with the same second group block each other
    second_group_s: float = 0.
    source: str = ''
    note: str = ''

    def __post_init__(self):
        for f, allowed in (('group', ('attack', 'healing', 'auto')), ('aim', AIMS), ('type', TYPES)):
            if getattr(self, f) not in allowed:
                raise ValueError(f"spells.{self.words}.{f}: {getattr(self, f)!r} is not one of {', '.join(allowed)}")
        for f in 'cooldown_s', 'group_s', 'mana', 'range', 'damage', 'heal', 'heal_self', 'heal_other', 'spread', 'delay_s', 'second_group_s':
            v = getattr(self, f)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                raise ValueError(f'spells.{self.words}.{f}: a number from 0 is needed, not {v!r}')
        if self.range > PAD or self.spread > 1:
            raise ValueError(f'spells.{self.words}: the range is at most {PAD} tiles and the spread at most 1')


@lru_cache(maxsize=1)
def tables() -> dict:
    return json.loads((DATA / 'spells.json').read_text('utf-8'))


def shapes(extra: dict | None = None) -> dict[str, Shape]:
    return {n: make_shape(n, d) for n, d in (tables()['shapes'] | (extra or {})).items()}


def spells(extra: dict | None = None, S: dict[str, Shape] | None = None) -> dict[str, Spell]:
    """All known spells.  ``extra`` = {words: {field: value}} changes or adds spells (block ``spells`` of a scenario)."""
    S, D, out = S or shapes(), tables()['spells'], {}
    for w in [*D, *(k for k in extra or {} if k not in D)]:
        d = D.get(w, {}) | (extra or {}).get(w, {})
        d.setdefault('group_s', 1. if d.get('group') == 'healing' else 2.)
        try:
            shape = S[d['shape']] if d.get('shape') else None
            out[w] = Spell(w, **{k: v for k, v in d.items() if k not in ('shape', 'help')}, shape=shape)
        except KeyError as e:
            raise ValueError(f'spells.{w}.shape: there is no shape {e.args[0]!r}. Known: {", ".join(S)}') from None
        except TypeError as e:
            raise ValueError(f'spells.{w}: {str(e).split("argument")[-1].strip()} is not a field of a spell') from None
    return out


def area(w: World, s: Shape, centre: int, direction: int = 0) -> tuple[int, ...]:
    """Floor tiles of the shape at this centre that the centre sees past the walls.  Kept in the world: it never changes."""
    k = s, centre, direction if s.kind == 'wave' else 0
    A = w.areas.get(k)
    if A is None:
        W, f = w.W, w.floor
        A = w.areas[k] = tuple(j for j in (centre + dy * W + dx for dx, dy in s.tiles[direction]) if f[j] and (j == centre or w.sees(centre, j)))
    return A


def chain(w: World, s: Shape, first, near: list) -> list:
    """Monsters hit by a chain: the first one, then always the nearest one that was not hit, at most ``jump`` tiles away."""
    X, Y, hit, rest, m = w.X, w.Y, [first], [m for m in near if m is not first], first
    while len(hit) < s.count and rest:
        x, y, best, b = X[m.i], Y[m.i], None, (s.jump + 1, 0)
        for o in rest:
            dx, dy = X[o.i] - x, Y[o.i] - y
            dx, dy = (dx if dx > 0 else -dx), (dy if dy > 0 else -dy)
            k = (dx if dx > dy else dy), dx + dy
            if k < b:
                b, best = k, o
        if best is None:
            break
        rest.remove(best)
        hit.append(best)
        m = best
    return hit
