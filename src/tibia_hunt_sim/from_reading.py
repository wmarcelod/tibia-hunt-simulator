"""From a video to a scenario: read a file of tibia-vod-reader and write a hunt like it for the simulator.

``build`` makes the map from the tiles where somebody stood, the route from the stops of the leader, the spawn tiles from the first sightings
of the monsters, and the habits of the own character from his casts.  What a video does not show (health, damage, the habits of players whose
spells were not read) comes from the scenario ``party-circuit``, and the report says so for every value.

To compare the scenario with the video, the simulation is written as a reading too (``export.records``, with missed monsters) and measured by
the same functions: a stop that is found too late in the video is found too late in the simulation.  But a real reading has more faults than the
written one: a monster that was lost comes back with a new number, and labels are a tile off.  With such faults added to 6 simulated hunts, the
values below changed by 4 % or less, only the deaths fell (89 to 77 per lap, 35 to 28).  So the deaths are shown and are not a check."""
from __future__ import annotations

import argparse
import bisect
import gzip
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from statistics import median
from typing import TYPE_CHECKING

import numpy as np

from . import export
from .engine import Result, run
from .experiment import low_priority, number, run_all, table
from .scenario import FOLDER, check
from .spells import DATA, spells

if TYPE_CHECKING:
    from . import hunt_data

LEAST = .5                                                           # records with a lower confidence are not used
VIEW_X, VIEW_Y = 7, 5
JUMP = 8                                                             # tiles: a longer way from one picture to the next is a teleport or a wrong place
STAND, UNSEEN = 4., 3.5                                              # a stop of the leader lasts 4 s or more; he may be hidden for so long in it
BOX_TILES, BOX_MONSTERS = 3, 3                                       # a stop is a box when so many monsters are so near
LIFE = 3.                                                            # s: monsters that were seen for a shorter time are mostly wrong readings
SAME = 3                                                             # tiles between two stops that count as the same place
FEW_PLACES = .7                                                      # the usual lap has fewer places than this part of a lap: the laps do not agree
NO_LAP_S = 300.                                                      # longest way that is used when nobody comes back to the same place
MISS = .3                                                            # share of the monsters that a reader misses in 1080p, from the README of tibia-vod-reader
PANEL_HEALS = .86                                                    # healing of the Party Hunt panel for each point of damage taken: .84 to .88 in four hunts that have both
VOCATIONS = 'knight', 'paladin', 'druid', 'sorcerer', 'monk'
ENDINGS = {'ico': 'knight', 'san': 'paladin', 'pug': 'monk', 'nia': 'monk', 'tio': 'monk'}      # last word of spells that only one vocation has

USED = 'meta', 'layout', 'frame', 'gap', 'cut', 'cast'                # kinds of records
LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'

Tile = tuple[int, int]


def far(a: Tile, b: Tile) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


# ---- the file ----------------------------------------------------------------------------------------------------------------

@dataclass(slots=True)
class Picture:
    t: float
    run: int                                                         # changes at every hole: nothing is measured across it
    place: Tile | None                                               # own tile
    players: dict[str, Tile]                                         # tiles on the map, with the own character
    monsters: list[tuple[int, str, Tile, float | None]]              # number, name, tile, health in %
    more: list[tuple[int, str, Tile, float | None]] = field(default_factory=list)      # those that only a second screen shows, see hunt_data.joined


@dataclass
class Reading:
    step: float                                                      # seconds from picture to picture
    me: str
    pictures: list[Picture]
    casts: list[tuple[float, str, str, str | None]]                  # time, who, words, target
    party: list[str]                                                 # names of the party list, or of the layout when there is no list
    hp: float | None = None                                          # full values of the own character
    mana: float | None = None
    on_map: bool = True                                              # False: places come from the movement of the picture and drift
    pixel: int = 1                                                   # tiles in one pixel of the minimap
    parts: list[tuple[int, int]] = field(default_factory=list)       # pictures (from, to) whose places can be compared; empty: all of them
    notes: list[str] = field(default_factory=list)
    roles: dict[str, str] = field(default_factory=dict)              # vocations that a hunt folder knows
    numbers: hunt_data.Numbers | None = None                         # bars, panels and log, see hunt_data

    @property
    def seconds(self) -> float:
        return len(self.pictures) * self.step

    @property
    def ground(self) -> Reading:
        """The longest part whose places can be compared: the map and the route come from it, habits from the whole reading."""
        return self.piece(*max(self.parts, key=lambda q: q[1] - q[0])) if self.parts else self

    def piece(self, a: int, b: int) -> Reading:
        """The pictures ``a`` to ``b`` and the spells of their time."""
        P, parts = self.pictures[a:b], [(max(x, a) - a, min(y, b) - a) for x, y in self.parts if x < b and y > a]
        return replace(self, pictures=P, parts=parts if len(parts) > 1 else [], casts=[c for c in self.casts if P[0].t - self.step < c[0] <= P[-1].t])


def rows_of(path: str | Path, used: tuple[str, ...] = USED) -> Iterator[dict]:
    """The records that are used here.  The reader learns new kinds, so others are skipped.  A broken last line is skipped too: a reader can be stopped
    at any moment.  The file can be packed with gzip."""
    with open(path, 'rb') as f:
        packed = f.read(2) == b'\x1f\x8b'
    with (gzip.open if packed else open)(path, 'rt', encoding='utf-8-sig', errors='replace') as f:
        rest = ((n, l) for n, l in enumerate(f, 1) if l.strip())
        for n, l in rest:
            try:
                r = json.loads(l)
                if r['type'] not in used:
                    continue
                r['t'] = float(r['t'])
            except (ValueError, KeyError, TypeError):
                if n > 1 and next(rest, None) is None:
                    return
                raise ValueError(f'{path}: line {n} is not a record of tibia-vod-reader') from None
            yield r


def sure(q: dict) -> bool:
    c = q.get('conf')
    return c is None or c >= LEAST


def spot(p: dict | None) -> dict | None:
    """A place with both numbers, or nothing."""
    return p if p and None not in (p.get('x'), p.get('y')) else None


def cast_of(r: dict) -> tuple[float, str, str, str | None]:
    words, _, target = r['spell'].partition(' "')
    return r['t'], r['who'], words.strip().lower(), target.rstrip('"') or None


def read(rows: Iterable[dict]) -> Reading:
    """Formats 1 and 2.  Keeps the floor and, when there is no map position, the screen layout with the most time.

    Every value of a record can be null, and fields that are not known here have no effect.  Left out: creatures without a name or a kind, those that the
    reader filled in (``seen`` false) or saw only once (``single``), and pictures of a frozen stream (``repeated``)."""
    meta, layouts, F, gaps, casts = {}, [], [], [], []
    for r in rows:
        k = r['type']
        if k == 'meta':
            meta = r
        elif k == 'layout':
            layouts.append(r)
        elif k == 'frame' and not r.get('repeated'):
            F.append(r)
        elif k == 'gap' or k == 'cut' and sure(r):
            gaps.append(r['t'])
        elif k == 'cast' and sure(r) and r.get('who') and r.get('spell'):
            casts.append(cast_of(r))
    if not F:
        raise ValueError('the reading has no pictures (records of type frame)')
    me = Counter(l['me'] for l in layouts if l.get('me')).most_common(1)
    if not me:
        raise ValueError('the reading does not know the own character (no layout record with me)')
    me, step, notes = me[0][0], 1 / float(meta.get('fps') or 2.), []
    gaps.sort()
    begin = [l['t'] for l in layouts]
    part = [max(0, bisect.bisect_right(begin, r['t'] + 1e-6) - 1) for r in F]
    fixed = [p if (p := spot(r.get('position'))) and sure(p) else None for r in F]
    track = [spot(r.get('track')) for r in F]
    on_map = sum(p is not None for p in fixed) >= max(3, .05 * len(F))
    if not on_map and not any(track):
        raise ValueError('the reading has no own place: neither a map position nor a track. Read the video again with the map files of your client, or with '
                         'tibia-vod-reader 0.2 or later')
    if not on_map:
        most = Counter(part).most_common(1)[0]
        notes.append('no map position: places come from the movement of the picture; errors add up, and laps can be missed' + (
            f'. Map and route come from the longest part without a break, {most[1] * step / 60:.1f} of {len(F) * step / 60:.1f} min' if most[1] < len(F) else ''))
    floors, z = [], None
    for r in F:
        z = z if (new := (r.get('position') or {}).get('z')) is None else new
        floors.append(z)
    count = Counter(floors)
    floor = count.most_common(1)[0][0]
    if len(count) > 1:
        called = lambda k: 'floor not known' if k is None else f'{k:g}'
        out = ', '.join(f'{called(k)} ({n * step:.0f} s)' for k, n in count.most_common()[1:])
        notes.append(f'more than one floor: only floor {called(floor)} was used ({count[floor] * step:.0f} s); left out: {out}')
    P: list[Picture] = []
    jump = JUMP * max(1., step / .5)                                 # with one picture per second he can go twice as far
    place = _places(fixed, track, part, jump) if on_map else [(w['x'], w['y']) if w else None for w in track]
    run, last, stood, begins, old = 0, None, None, [], int(meta.get('format') or 1) < 2       # format 1 says 100 % until a health bar was read: 100 is not known
    found = nameless = 0
    for r, at, z, k in zip(F, place, floors, part):
        if z != floor:
            continue
        if not on_map and (not begins or begins[-1][1] != k):        # each part counts its places from its own zero
            begins.append((len(P), k))
            run, stood = run + bool(P), None
        t = r['t']
        jumped = stood and at and far(at, stood.place) > jump * max(1, round((t - stood.t) / step))
        if last and (jumped or t - last.t > 2.2 * step + .01 or bisect.bisect_right(gaps, last.t) < bisect.bisect_right(gaps, t)):
            run += 1
        good = [c for c in r.get('creatures') or () if sure(c) and c.get('seen') is not False and not c.get('single') and spot(c)] if at else []
        found, nameless = found + len(good), nameless + sum(not c.get('name') or c.get('kind') in (None, 'unknown') for c in good)
        here = lambda c: (at[0] + c['x'], at[1] + c['y'])
        life = lambda c: None if old and c.get('hp') == 100 else c.get('hp')
        good = [c for c in good if c.get('name')]
        last = Picture(t, run, at, {c['name']: here(c) for c in good if c.get('kind') == 'player' and c['name'] != me} | ({me: at} if at else {}),
                       [(c['id'], c['name'], here(c), life(c)) for c in good if c.get('kind') == 'monster' and c.get('id') is not None])
        P.append(last)
        stood = last if at else stood
    if nameless > .05 * found:
        notes.append(f'{100 * nameless / found:.0f} % of the creatures have no name or no kind in the reading and were left out')
    names = list(dict.fromkeys(n for l in layouts for n in l.get('players') or () if n))
    whole = lambda n: next((k for k in names if k.startswith(n[:-3].rstrip())), n) if n.endswith('...') else n
    lists = Counter(whole(q['name']) for r in F for q in r.get('party_list') or () if q.get('name') and sure(q))
    if lists:
        party = [n for n, k in lists.most_common() if k >= .1 * max(lists.values())]
    else:
        party = [n for n in names if sum(n in p.players for p in P) >= .1 * len(P)]
    full = lambda k: max((v[k] for r in F if (v := r.get('self')) and v.get(k) and sure(v)), default=None)
    pixel = max((p.get('error') or 1 for p in fixed if p), default=1)
    if pixel > 1 and not any(track):
        notes.append(f'one pixel of the minimap is {pixel} tiles: the places are up to {pixel - 1} tile wrong')
    cuts = [n for n, _ in begins] + [len(P)]
    return Reading(step, me, P, casts, list(dict.fromkeys([me, *party])), full('hp_max'), full('mana_max'), on_map, pixel,
                   list(zip(cuts, cuts[1:])) if len(begins) > 1 else [], notes)


def _places(fixed: list[dict | None], track: list[dict | None], part: list[int], jump: float) -> list[Tile | None]:
    """Own tile of every picture.  The map gives it; the movement of the picture (``track``) fills the holes and finds the tile inside a map
    pixel of 2 tiles.  A place far away that is gone again in the next pictures was a wrong reading."""
    P = [(p['x'], p['y']) if p else None for p in fixed]
    good = None
    for i, p in enumerate(P):
        if p and good and far(p, good) > jump and any(q and far(q, good) <= jump for q in P[i + 1:i + 4]):
            P[i] = p = None
        good = p or good
    out, x, y, before = [], None, None, None
    for w, p, f, k in zip(track, P, fixed, part):
        if k != before:                                              # the track starts again with every layout
            x, before = None, k
        if p and w:
            e, dx, dy = (f.get('error') or 1) - 1, p[0] - w['x'], p[1] - w['y']
            x, y = (dx, dy) if x is None else (min(max(x, dx), dx + e), min(max(y, dy), dy + e))
            p = w['x'] + x, w['y'] + y
        elif w and x is not None:
            p = w['x'] + x, w['y'] + y
        out.append(p)
    for i in range(1, len(out) - 1):                                 # one hole while he stands
        if out[i] is None and out[i - 1] and out[i - 1] == next((q for q in out[i + 1:i + 4] if q), None):
            out[i] = out[i - 1]
    return out


# ---- the map -----------------------------------------------------------------------------------------------------------------

@dataclass
class Board:
    seen: set[Tile]                                                  # somebody stood there
    filled: set[Tile]                                                # unknown tiles with floor on two sides or nearly all around
    joined: set[Tile]                                                # straight line between two pictures of a fast walk
    away: int = 0                                                    # seen tiles without a known way from the route

    @property
    def floor(self) -> set[Tile]:
        return self.seen | self.filled | self.joined


def board(r: Reading, places: Iterable[Tile] = ()) -> Board:
    """Floor = where a player or a monster stood.  The own place is sure; the label of a creature can be one tile off, above all while the picture
    moves, so its tile needs two sightings, or three when they were all made while walking.  ``places``: tiles where the leader stopped.

    Every step of the own character must be possible on the map: a fast one makes 4 steps between two pictures, and where the tiles between are not known
    they become floor.  It is not enough that both ends are connected, because on a round the connection can be the long way round."""
    w: Counter[Tile] = Counter()
    before = None
    for p in r.pictures:
        if p.place:
            still = before == p.place
            for n, q in p.players.items():
                w[q] += 6 if n == r.me else 3 if still else 2
            for _, _, q, _ in (*p.monsters, *p.more):
                w[q] += 3 if still else 2
        before = p.place
    seen = {q for q, v in w.items() if v >= 6} | set(places)
    way = [p for p in r.pictures if p.place]
    known = seen | _holes(seen)
    joined: set[Tile] = set()
    for n, a, b in sorted({(far(a.place, b.place), a.place, b.place) for a, b in zip(way, way[1:]) if a.run == b.run}):
        if n > 1 and not (known >= (line := _line(a, b)) or b in _steps(known, a, n + 3)):
            joined |= line - known
            known |= line
    main = _main(known, way)
    for q in places:                                                 # the leader stood here, and the own character saw it from the way
        if q not in main:
            line = _line(q, min(main, key=lambda m: (far(m, q), m)))
            joined |= line - known
            known |= line
    filled = _holes(seen | joined)
    main = _main(seen | joined | filled, way)
    return Board(seen & main, filled & main, joined & main, len(seen - main))


def _line(a: Tile, b: Tile) -> set[Tile]:
    """The tiles between two tiles."""
    n = far(a, b)
    return {(a[0] + round((b[0] - a[0]) * k / n), a[1] + round((b[1] - a[1]) * k / n)) for k in range(1, n)}


def _holes(known: set[Tile]) -> set[Tile]:
    """Unknown tiles between two known ones, then every tile with five or more known ones around it, until there is none.  A wall of two tiles stays."""
    floor = known | {(x + 1, y) for x, y in known if (x + 2, y) in known} | {(x, y + 1) for x, y in known if (x, y + 2) in known}
    new = floor
    while new:
        near = Counter((x + a, y + b) for x, y in floor for a in (-1, 0, 1) for b in (-1, 0, 1))
        floor = floor | (new := {q for q, n in near.items() if n >= 5 and q not in floor})
    return floor - known


def _steps(floor: set[Tile], a: Tile, most: float = 1e9) -> dict[Tile, int]:
    """tile -> steps from ``a`` on this floor, a diagonal one counts as one; tiles with more than ``most`` steps are missing."""
    steps, line = {a: 0}, [a]
    for x, y in line:
        n = steps[x, y] + 1
        if n > most:
            break
        for q in ((x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
            if q in floor and q not in steps:
                steps[q] = n
                line.append(q)
    return steps


def _main(floor: set[Tile], way: list[Picture]) -> set[Tile]:
    """The connected piece of floor in which the own character was most of the time."""
    count, part = Counter(p.place for p in way), {}
    while count:
        S = _steps(floor, next(iter(count)))
        part[sum(count.pop(q, 0) for q in S)] = set(S)
    return part[max(part)]


# ---- laps and boxes ----------------------------------------------------------------------------------------------------------

def lap_seconds(r: Reading, every: float = 5., least: float = 60., away: int = 25, back: int = 2) -> list[float]:
    """From a place every 5 s: how long until the character is there again and walks in the same direction, after he was 25 tiles away.
    The laps overlap: many of them do not mean many laps."""
    if r.parts:
        return [v for a, b in r.parts for v in lap_seconds(r.piece(a, b), every, least, away, back)]
    W = [p for p in r.pictures if p.place]
    t, P = np.array([p.t for p in W]), np.array([p.place for p in W], float)

    ahead = round(200 / r.step)                                      # pictures: he can stand in a box for so long

    def heading(i: int) -> np.ndarray | None:
        d = P[i:i + ahead] - P[i]
        k = int(np.argmax(np.abs(d).max(1) >= 8))
        return d[k] / np.hypot(*d[k]) if np.abs(d[k]).max() >= 8 else None
    out, last = [], -1e9
    for i in range(len(W)):
        if t[i] - last < every or (h := heading(i)) is None:
            continue
        last, j = t[i], i
        while j and np.abs(P[j - 1] - P[i]).max() <= back:           # he may stand here since a while: from arrival to arrival
            j -= 1
        d = np.abs(P[i:] - P[i]).max(1)
        for k in np.nonzero((d <= back) & (np.maximum.accumulate(d) >= away) & (t[i:] - t[i] >= least))[0]:
            g = heading(i + int(k))
            if g is not None and h @ g > .5:
                out.append(float(t[i + int(k)] - t[j]))
                break
    return out


@dataclass(slots=True)
class Stop:
    first: int                                                       # numbers of pictures
    last: int
    place: Tile
    came: bool                                                       # the leader was seen somewhere else just before, so the start is real
    left: bool                                                       # the same for the end
    most: int = 0                                                    # most monsters within 3 tiles that were read
    where: int = -1                                                  # number of the place, see route_of


def stops(r: Reading, leader: str) -> list[Stop]:
    """The leader stays within 1 tile of a place for 4 s or more and has 3 or more monsters within 3 tiles."""
    P = r.pictures
    seen = [i for i, p in enumerate(P) if leader in p.players]
    at = lambda k: P[seen[k]].players[leader]
    near = lambda a, b: P[seen[b]].run == P[seen[a]].run and P[seen[b]].t - P[seen[a]].t <= UNSEEN
    out: list[Stop] = []
    k = 0
    while k < len(seen):
        b = k
        while b + 1 < len(seen) and near(b, b + 1) and far(at(b + 1), at(k)) <= 1:
            b += 1
        if P[seen[b]].t - P[seen[k]].t < STAND:
            k += 1
            continue
        place = Counter(at(i) for i in range(k, b + 1)).most_common(1)[0][0]
        s = Stop(seen[k], seen[b], place, k > 0 and near(k - 1, k), b + 1 < len(seen) and near(b, b + 1))
        if out and P[out[-1].last].run == P[s.first].run and far(out[-1].place, place) <= 2 and P[s.first].t - P[out[-1].last].t < STAND:
            out[-1].last, out[-1].left = s.last, s.left              # one step aside is not a new stop
        else:
            out.append(s)
        k = b + 1
    for s in out:
        s.most = max(sum(far(m[2], s.place) <= BOX_TILES for m in P[i].monsters) for i in range(s.first, s.last + 1))
    return [s for s in out if s.most >= BOX_MONSTERS]


@dataclass
class Place:
    tile: Tile
    phase: float                                                     # median part of the lap at which he comes here
    visits: int                                                      # laps with a stop here
    seconds: list[float]                                             # of the stops whose start and end were seen


@dataclass
class Route:
    places: list[Place]                                              # in the order of the lap
    laps: list[tuple[float, float]]                                  # start and end
    exact: int                                                       # laps with exactly this order and nothing else
    other: int                                                       # stops at places that are not part of the usual lap
    left: int = 0                                                    # places of the usual lap above the limit of 26
    single: tuple[float, float] | None = None                        # the laps do not agree about the places: the route is this one lap
    way: tuple[float, float] | None = None                           # no lap: he goes there and back between the stops of this time


def number_places(S: list[Stop]) -> None:
    """The tile with the most stops around it takes them all."""
    rest, n = list(S), 0
    while rest:
        c = max((s.place for s in rest), key=lambda q: (sum(far(q, s.place) <= SAME for s in rest), q))
        for s in [s for s in rest if far(s.place, c) <= SAME]:
            s.where = n
            rest.remove(s)
        n += 1


def way_of(r: Reading, S: list[Stop], most: float) -> Route:
    """No lap was seen: the longest row of different box places that he walked without a hole and in at most ``most`` seconds.  The simulated leader
    goes there and back, so every way of the route was really walked."""
    P = r.pictures
    number_places(S)
    best: list[Stop] = []
    for i, a in enumerate(S):
        row = [a]
        for s in S[i + 1:]:
            if s.where in {q.where for q in row} or P[s.first].run != P[row[-1].last].run or P[s.last].t - P[a.first].t > most or len(row) == len(LETTERS):
                break
            row.append(s)
        best = max(best, row, key=len)
    at = lambda s: [q for q in S if q.where == s.where]
    places = [Place(s.place, 0., len(at(s)), [P[q.last].t - P[q.first].t for q in at(s) if q.came and q.left]) for s in best]
    return Route(places + places[-2:0:-1], [], 0, 0, way=(P[best[0].first].t, P[best[-1].last].t) if best else None)


def route_of(r: Reading, S: list[Stop], lap: float) -> Route:
    """The usual lap: cut the hunt at the place that he visits most regularly, then keep the places that belong to half of the laps or more, and to
    two laps when there are two, in the order of their usual moment in the lap.

    Places that come from the movement of the picture drift, so the laps can disagree about them and few places are left.  Then the route is one single
    lap, of those with the most stops the one nearest to the usual time: inside one lap the places fit together."""
    P = r.pictures
    number_places(S)
    begin: dict[int, list[float]] = defaultdict(list)
    for s in S:
        begin[s.where].append(P[s.first].t)
    turns = {w: [(a, b) for a, b in zip(T, T[1:]) if .6 * lap <= b - a <= 1.5 * lap] for w, T in begin.items()}
    cut = max(turns, key=lambda w: (len(turns[w]), -w), default=None)
    if cut is None or not turns[cut]:
        raise ValueError('no full lap was found: the leader must come back to the same box place, with the stops on the way. Use a longer part of the video')
    laps = turns[cut]
    stops_of = [[s for s in S if a <= P[s.first].t < b] for a, b in laps]
    each = [len({s.where for s in T}) for T in stops_of]
    places, usual = _usual(P, S, laps)
    single = None
    if len(laps) > 1 and len({p.tile for p in places}) < FEW_PLACES * median(each):
        single = min((q for q, k in zip(laps, each) if k >= .8 * max(each)), key=lambda q: abs(q[1] - q[0] - lap))
        places, usual = _usual(P, S, [single])
    places.sort(key=lambda p: p.phase)
    keep = set(list(dict.fromkeys(p.tile for p in sorted(places, key=lambda p: -p.visits)))[:len(LETTERS)])
    left = len({p.tile for p in places} - keep)                      # a map has 26 letters
    places = [p for p in places if p.tile in keep]
    places = [p for i, p in enumerate(places) if p.tile != places[i - 1].tile or len(places) == 1]      # one box that he left for a moment
    exact = sum([usual.get(id(s)) for s in T] == places for T in stops_of)
    known = lambda s: id(s) in usual or single and any(far(s.place, p.tile) <= SAME for p in places)
    return Route(places, laps, exact, sum(not known(s) for T in stops_of for s in T), left, single)


def _usual(P: list[Picture], S: list[Stop], laps: list[tuple[float, float]]) -> tuple[list[Place], dict[int, Place]]:
    """The places that belong to half of these laps or more, and id(stop) -> its place."""
    M: dict[int, list[tuple[float, int, Stop]]] = defaultdict(list)
    for n, (a, b) in enumerate(laps):
        for s in S:
            if a <= P[s.first].t < b:
                M[s.where].append(((P[s.first].t - a) / (b - a), n, s))
    places, usual = [], {}
    for w, V in M.items():
        V.sort(key=lambda q: q[0])
        groups = [[V[0]]]
        for q in V[1:]:                                              # the same place twice in one lap: two moments, two entries of the route
            if q[0] - groups[-1][-1][0] > .15:
                groups.append([])
            groups[-1].append(q)
        for g in groups:
            if len({n for _, n, _ in g}) >= max(min(2, len(laps)), .5 * len(laps)):
                tile = Counter(s.place for _, _, s in g).most_common(1)[0][0]
                p = Place(tile, median(q for q, _, _ in g), len({n for _, n, _ in g}), [P[s.last].t - P[s.first].t for _, _, s in g if s.came and s.left])
                places.append(p)
                usual |= {id(s): p for _, _, s in g}
    return places, usual


# ---- monsters ----------------------------------------------------------------------------------------------------------------

@dataclass(slots=True)
class Life:
    """One monster, put together from the pieces in which it was followed."""
    name: str
    first: int                                                       # numbers of pictures
    last: int
    born: Tile                                                       # where it was seen first
    tile: Tile                                                       # where it was seen last
    hp0: float | None                                                # first and last health that was read
    hp: float | None


def lives(r: Reading, wait: float = 15., speed: float = 3.) -> list[Life]:
    """A monster whose label was lost gets a new number from the reader.  A piece that begins is joined to the best one that ended up to 15 s before:
    same name, near enough for a monster of 3 tiles per second, and not more health than it had."""
    P, D = r.pictures, {}
    for i, p in enumerate(P):
        for k, name, q, hp in p.monsters:
            a = D.get(k)
            if a is None:
                D[k] = Life(name, i, i, q, q, hp, hp)
            else:
                a.last, a.tile, a.hp = i, q, a.hp if hp is None else hp
                a.hp0 = hp if a.hp0 is None else a.hp0
    out: list[Life] = []
    ended: dict[str, list[Life]] = defaultdict(list)                 # may still go on; the best fit is taken away
    for b in sorted(D.values(), key=lambda b: (b.first, b.last)):
        t, E = P[b.first].t, ended[b.name]
        E[:] = [a for a in E if t - P[a.last].t <= wait]
        fit = [a for a in E if a.last < b.first and far(a.tile, b.born) <= 2 + speed * (t - P[a.last].t)
               and (None in (a.hp, b.hp0) or -40 <= b.hp0 - a.hp <= 5)]
        if fit:
            a = min(fit, key=lambda a: (t - P[a.last].t + .5 * far(a.tile, b.born) +
                                        (0 if None in (a.hp, b.hp0) else .1 * abs(b.hp0 - a.hp)), a.first))
            a.last, a.tile, a.hp = b.last, b.tile, a.hp if b.hp is None else b.hp
        else:
            out.append(b)
            E.append(b)
    return out


def fixed_ones(r: Reading, names: Iterable[str]) -> list[str]:
    """Species that do not walk: in 50 or more cases of 1 s, less than 2 % moved two tiles, or less than .45 of the usual part: a reader mixes up two that
    stand near each other, so a totem seems to jump now and then."""
    k, before = round(1 / r.step), defaultdict(dict)
    n, moved = Counter(), Counter()
    for i, p in enumerate(r.pictures):
        for m, name, q, _ in p.monsters:
            if i - k in before[m]:
                n[name] += 1
                moved[name] += far(before[m][i - k], q) >= 2
            before[m][i] = q
    part = {x: moved[x] / n[x] for x in names if n[x] >= 50}
    return [x for x, v in part.items() if v < max(.02, .45 * median(part.values()))]


def died(r: Reading, k: Life, low: float = 35.) -> bool:
    """It had little health and is gone although its place could be seen for one more second.  Monsters that die from more health in one hit are missing."""
    if k.hp is None or k.hp > low:
        return False
    after = [p for p in r.pictures[k.last + 1:k.last + 1 + max(2, round(1 / r.step))] if p.run == r.pictures[k.last].run and p.place]
    return len(after) >= 2 and all(abs(k.tile[0] - p.place[0]) < VIEW_X and abs(k.tile[1] - p.place[1]) < VIEW_Y for p in after)


# ---- the numbers that are compared --------------------------------------------------------------------------------------------

def middle(V: list[float], step: float) -> float | None:
    """Median of values that are only known in steps: placed inside the step by how many values lie on each side."""
    if not V:
        return None
    m = median(sorted(V))
    below, same = sum(v < m - step / 4 for v in V), sum(abs(v - m) <= step / 4 for v in V)
    return m + step * ((len(V) / 2 - below) / same - .5) if same else m


def measure(r: Reading, leader: str) -> dict[str, tuple[float | None, int]]:
    """name -> (value, n).  Used for the reading and for the simulation, so both are measured in the same way."""
    L = lap_seconds(r)
    lap = median(L) if L else None
    S = stops(r, leader)
    P = r.pictures
    box = [P[s.last].t - P[s.first].t for s in S if s.came and s.left]
    V = [k for k in lives(r) if P[k.last].t - P[k.first].t >= LIFE]
    laps, dead = r.seconds / lap if lap else 0, sum(died(r, v) for v in V)
    own = sorted(t for t, who, words, _ in r.casts if who == r.me and is_attack(words))
    turn = [b - a for a, b in zip(own, own[1:]) if b - a <= 5]
    return {'lap_s': (lap, int(laps)), 'boxes_per_lap': (len(S) / laps if laps else None, len(S)),
            'box_s': (float(np.mean(box)) if box else None, len(box)),
            'box_monsters': (float(np.mean([s.most for s in S])) if S else None, len(S)),
            'monsters_per_lap': (len(V) / laps if laps else None, len(V)), 'monsters_per_h': (3600 * len(V) / r.seconds, len(V)), 'deaths_per_lap': (dead / laps if laps else None, dead),
            'attack_s': (middle(turn, r.step), len(turn))}


def is_attack(words: str) -> bool:
    """The attack spells of the game begin with these two words; the exceptions make food and ammunition."""
    return words.startswith(('exori', 'exevo')) and not words.startswith(('exevo pan', 'exevo con'))


# ---- players -----------------------------------------------------------------------------------------------------------------

def vocations(r: Reading) -> dict[str, str]:
    """From spells that only one vocation has: three casts or more, and 80 % of them agree."""
    known, votes = spells(), defaultdict(Counter)
    for _, who, words, _ in r.casts:
        v = known[words].vocation if words in known else ENDINGS.get(words.split()[-1], '')
        if v in VOCATIONS:
            votes[who][v] += 1
    best = {who: V.most_common(1)[0] for who, V in votes.items()}
    return {who: v for who, (v, n) in best.items() if n >= 3 and n >= .8 * sum(votes[who].values())}


def roles(r: Reading, leader: str | None, given: dict[str, str]) -> tuple[dict[str, str], str, str]:
    """-> (name -> vocation of every member, leader, how the leader was found).  What the casts do not show must be said by the person."""
    find = lambda n: next((k for k in r.party if k.lower() == n.lower()), None)
    if bad := [n for n in [*given, *([leader] if leader else [])] if not find(n)]:
        raise ValueError(f"not in this party: {', '.join(bad)}. There are: {', '.join(r.party)}")
    if bad := [v for v in given.values() if v not in (*VOCATIONS, 'none')]:
        raise ValueError(f"unknown role {bad[0]!r}. Roles are {', '.join(VOCATIONS)}, or none to leave a player out")
    who = {n: v for n, v in (vocations(r) | r.roles).items() if n in r.party} | {find(n): v for n, v in given.items()}
    out = [n for n, v in who.items() if v == 'none']
    members = [n for n in r.party if n not in out]
    if r.me in out:
        raise ValueError('the own character of the video cannot be left out')
    healed = Counter(q for _, w, _, q in r.casts if q in members and q != w).most_common(1)
    if leader:
        L, how = find(leader), 'given'
    elif len(members) == 1:
        L, how = r.me, 'alone'
    elif K := [n for n in members if who.get(n) == 'knight']:
        L, how = K[0], 'the knight'
    elif healed and healed[0][1] >= 10:
        L, how = healed[0][0], f'got most of the heals with a name ({healed[0][1]})'
    else:
        raise ValueError(f"who walks in front? Say it with --leader NAME. There are: {', '.join(members)}")
    if L in out:
        raise ValueError('the leader cannot be left out')
    if r.pictures and not any(L in p.players for p in r.pictures):
        raise ValueError(f'the leader is {L} ({how}), but no picture shows where he is, so there is no route. --leader {r.me} takes the way of the own character')
    if open_ := [n for n in members if n not in who]:
        def about(n: str) -> str:
            D = [far(p.players[n], p.players[L]) for p in r.pictures if n in p.players and L in p.players]
            place = f'usually {median(D):.0f} tiles from {L} (n = {len(D)})' if D else 'never seen together with the leader'
            return f"  {n}: {'leader' if n == L else place}"
        raise ValueError('the vocation of these players is not known, because their spells were not read:\n' + '\n'.join(map(about, open_)) +
                         '\nSay it for each of them: ' + ' '.join(f'--role "{n}=ROLE"' for n in open_) +
                         f"  (roles: {', '.join(VOCATIONS)}, none)")
    return {n: who[n] for n in members}, L, how


def habits(r: Reading, S: list[Stop], leader: str, n: str) -> dict:
    """Distance to the leader in a box (from 3 s after he stopped) and on the way, and how long after him this member leaves."""
    P, D, W, late, busy = r.pictures, Counter(), Counter(), [], set()
    for s in S:
        for i in range(s.first, s.last + 1):
            busy.add(i)
            q = P[i].players
            if P[i].t - P[s.first].t >= 3 and n in q and leader in q:
                D[far(q[n], q[leader])] += 1
        if s.left and (here := P[s.last].players.get(n)):
            go = next((i for i in range(s.last + 1, min(len(P), s.last + 1 + round(8 / r.step))) if P[i].run != P[s.last].run or
                       n in P[i].players and far(P[i].players[n], here) >= 2), None)
            if go and P[go].run == P[s.last].run:
                late.append(P[go].t - P[s.last].t - r.step)          # both moments lie up to one picture earlier than they were seen
    for i, p in enumerate(P):
        if i not in busy and n in p.players and leader in p.players:
            W[far(p.players[n], p.players[leader])] += 1
    return {'box': D, 'way': W, 'late': late}


def follow_of(h: dict) -> dict:
    """The part of ``follow`` that was measured: 50 pictures for the distance, 5 boxes for the delay."""
    out, D = {}, {d: n for d, n in h['box'].items() if d}
    if (n := sum(D.values())) >= 50:
        d = min(6, max(D, key=lambda k: (D[k], -k)))
        out |= {'distance': d, 'nearer': round(D.get(d - 1, 0) / n, 2), 'farther': round(D.get(d + 1, 0) / n, 2)}
    if len(h['late']) >= 5:
        out['leave_delay_s'] = round(max(0., float(np.mean(sorted(h['late'])[:round(.9 * len(h['late']))]))), 1)
    return out


def within(shape, at: Tile, M: list[Tile], reach: int) -> int:
    """Most monsters that this area gets from here, walls not looked at."""
    here = set(M)
    if shape.kind == 'wave':
        return max(sum((at[0] + x, at[1] + y) in here for x, y in T) for T in shape.tiles)
    if shape.kind == 'chain':
        return min(shape.count, sum(far(at, q) <= reach + shape.jump for q in M)) if any(far(at, q) <= reach for q in M) else 0
    centres = [q for q in M if far(at, q) <= reach] if reach else [at]
    return max((sum((c[0] + x, c[1] + y) in here for x, y in shape.tiles[0]) for c in centres), default=0)


def attack_order(r: Reading, miss: float) -> dict:
    """order: the attack list; cooldowns: those of this character; casts: of each spell; unknown: casts of attack spells that the simulator does not
    know; in_turn: all pairs whose order cannot be seen, because one was nearly never cast while the other was ready too, or as often the one first as the other.

    Order: a spell stands before another one when it was cast more often while both were ready than the other way round.  The other one counts as ready only
    0.3 s after its cooldown and with its usual number of monsters: a spell that waits for monsters would look like the last one otherwise.  A spell
    that never came back in twice its cooldown waits for something else, as charges: then its shortest gaps count.  And two beams block each other.
    min_targets: 9 of 10 casts had this many monsters in the area or more; the missed ones are added with the share ``miss``."""
    known, P, T = spells(), r.pictures, defaultdict(list)
    strange: Counter[str] = Counter()
    for t, who, words, _ in r.casts:
        if who == r.me and is_attack(words):
            if words in known and known[words].group == 'attack':
                T[words].append(t)
            else:
                strange[words] += 1
    T = {w: V for w, V in T.items() if len(V) >= 5}
    ready, cool = {}, {}
    for w, V in T.items():
        gaps = sorted(b - a for a, b in zip(V, V[1:]))
        ready[w] = known[w].cooldown_s
        if len(gaps) >= 12 and ((short := float(np.percentile(gaps, 6))) < ready[w] - r.step or       # an upgraded character casts it earlier than the table says
                                short > ready[w] + r.step and 'charges' in known[w].note):            # the simulator has no charges, so their usual gap stands for them
            ready[w] = cool[w] = max(2., int(2 * short + 1e-6) / 2)      # the half second below: a gap also has the delay after the spell is ready
    times = [p.t for p in P]

    def reached(w: str, t: float) -> float | None:
        """Monsters that this spell gets at t, from the last picture before the words; None when that was not read."""
        p, s = P[max(0, bisect.bisect_left(times, t - 1e-6) - 1)], known[w]
        return within(s.shape, p.place, [m[2] for m in p.monsters], s.range if s.aim != 'self' else 0) / (1 - miss) if p.place and 0 <= t - p.t <= 2.2 * r.step else None
    N = {w: [n for t in V if (n := reached(w, t)) is not None] for w, V in T.items()}
    usual = {w: max(1., min(float(np.percentile(V, 10)) + 1, median(V))) for w, V in N.items() if V}
    rest = {w: gap if len(V) > 12 and (gap := float(np.percentile(np.diff(V), 6))) >= 2 * ready[w] else ready[w] + .3 for w, V in T.items()}
    block = {w: sorted(t for v, V in T.items() if known[v].second_group == known[w].second_group for t in V) if known[w].second_group else [] for w in T}
    since = lambda V, t: t - V[k - 1] if (k := bisect.bisect_left(V, t)) else float('inf')
    before: Counter[tuple[str, str]] = Counter()
    for w, V in T.items():
        for t in V:
            for v in T:
                if v != w and since(T[v], t) >= rest[v] and since(block[v], t) >= known[v].second_group_s + .3 and (v not in usual or (reached(v, t) or 0) >= usual[v]):
                    before[w, v] += 1
    both = lambda a, b: before[a, b] + before[b, a]
    enough = lambda a, b: both(a, b) >= max(3, .05 * min(len(T[a]), len(T[b])))
    share = lambda a, b: before[a, b] / both(a, b) if enough(a, b) else .5
    clear = lambda a, b: enough(a, b) and before[a, b] - before[b, a] >= 2 * both(a, b) ** .5      # two standard deviations of a coin
    order = sorted(T, key=lambda w: (-sum(share(w, v) for v in T if v != w), known[w].cooldown_s, w))
    below: dict[str, set[str]] = {}
    for i, a in reversed(list(enumerate(order))):                    # what stands surely behind a: seen, or behind another one that stands surely behind a
        near = [b for b in order[i + 1:] if clear(a, b)]
        below[a] = {*near, *(c for b in near for c in below[b])}
    out = [{'spell': w, 'min_targets': min(8, max(1, int(np.percentile(N[w], 10) + .5))) if N[w] else 1} for w in order]
    return {'order': out + [{'spell': a['spell'], 'min_targets': 1} for a in out if a['min_targets'] > 1], 'cooldowns': cool,
            'casts': {w: len(V) for w, V in T.items()}, 'unknown': dict(strange.most_common()),
            'in_turn': [(a, b) for i, a in enumerate(order) for b in order[i + 1:] if b not in below[a]]}


# ---- the scenario ------------------------------------------------------------------------------------------------------------

HELP = {'map': 'From the video: floor = tiles where a player or a monster stood. diagonal and ground are defaults.',
        'species': 'From the video: names and shares. Defaults: speed, melee and areas. All have one hp when it was not given: only hp divided by the damage '
                   'of the party means something. xp is 0 when it was not given, then xp_per_h is 0 too.',
        'monsters': 'From the video: points (new monsters per lap, or more or less after --fit) and where they are born. To change the number, mark more '
                    'or fewer tiles with * in the map. '
                    'All others are defaults, but damage is 1 when no player heals another one: the default was fitted to a party with a healer.',
        'leader': 'Defaults, from recordings of one knight. --fit moves leave.rate until the boxes last as long as in the video.',
        'players': 'Names are roles. From the video: hp and mana, attack list, cooldowns, delay and rhythm of the heals of the own character, and follow of '
                   'those who were seen often enough. All other values are defaults of party-circuit: characters of level 1200 to 1500.'}


def origin(r: Reading, k: Life, most: float = 4.) -> tuple[float, float]:
    """Where the monster came from: it walks to the party as soon as a player is near, and the own character sees it later than the one in front.  So go
    back from the first sighting: 2 tiles per second away from the nearest player, as long as one was near enough to be seen."""
    x, y = k.born
    now, step, i, back = r.pictures[k.first].run, 2 * r.step, k.first - 1, 0.
    while i >= 0 and back < most and r.pictures[i].run == now:
        near = [q for q in r.pictures[i].players.values() if abs(q[0] - x) <= VIEW_X and abs(q[1] - y) <= VIEW_Y]
        if not near:
            break
        a, b = min(((x - q[0], y - q[1]) for q in near), key=lambda d: max(abs(d[0]), abs(d[1])))
        m = max(abs(a), abs(b))
        if not m:
            break
        x, y, back, i = x + step * a / m, y + step * b / m, back + step, i - 1
    return x, y


def spawn_tiles(r: Reading, V: list[Life], floor: set[Tile], taken: set[Tile], n: int) -> list[Tile]:
    """``n`` tiles that explain where the monsters came from.  Every tile takes the monsters nearest to it, as many as one spawn point gives in this
    video; so a corner with twice the monsters gets twice the tiles.  Only healthy monsters that were first seen away from the own character count:
    the others were found again in the middle of a fight."""
    P = r.pictures
    A = [k for k in V if (k.hp0 is None or k.hp0 >= 90) and (q := P[k.first].place) and (abs(k.born[0] - q[0]) >= 5 or abs(k.born[1] - q[1]) >= 4)]
    A = A if len(A) >= n else V
    B, free, out = np.round([origin(r, k) for k in A]).astype(int), floor - taken, []
    d = np.abs(B[:, None] - B[None]).max(2)
    near, left = (d <= 1) + .01 * (d <= 3), np.ones(len(B), bool)
    crowd = near.sum(1)
    while len(out) < n and left.any() and free:
        best = int(np.argmax(np.where(left, crowd, -1)))
        here = tuple(B[best].tolist())
        spot = min(free, key=lambda q: (far(q, here), q))
        free.discard(spot)
        out.append(spot)
        go = round(len(A) / n * len(out)) - int((~left).sum())
        if go > 0:
            gone = np.argsort(np.where(left, d[best], 9999), kind='stable')[:go]
            left[gone] = False
            crowd = crowd - near[:, gone].sum(1)
    return out


@dataclass(frozen=True)
class Values:
    """What the video does not show, or not well."""
    points: float
    health: float                                                    # of the monsters without a given health
    damage: float                                                    # damage_factor
    rate: float                                                      # leader.leave.rate
    damage_of: dict[str, float] = field(default_factory=dict)        # players.*.damage and players.*.taken; empty: as in the base
    taken_of: dict[str, float] = field(default_factory=dict)


@dataclass
class Draft:
    """All that was learned from the reading; ``scenario`` makes the file from it and the ``Values``."""
    base: dict                                                       # scenario without map, points, health
    floor: set[Tile]
    places: list[Tile]                                               # tiles of the route, in its order
    lives: list[Life]
    reading: Reading
    given: dict[str, float]                                          # health that the person knows
    comment: list[str]                                               # lines above the map

    @property
    def corner(self) -> Tile:
        """Tile of the reading that is 0,0 on the map of the scenario."""
        return min(x for x, _ in self.floor) - 1, min(y for _, y in self.floor) - 1

    @property
    def letters(self) -> dict[Tile, str]:
        """The name of each box on the map of the scenario."""
        return {q: LETTERS[i] for i, q in enumerate(dict.fromkeys(self.places))}

    def scenario(self, v: Values) -> tuple[dict, list[str]]:
        """-> (scenario with the map inside, lines of the map)."""
        letter = self.letters
        births = set(spawn_tiles(self.reading, self.lives, self.floor, set(letter), max(1, round(v.points))))
        x0, y0 = self.corner
        x1, y1 = max(x for x, _ in self.floor) + 1, max(y for _, y in self.floor) + 1
        rows = [''.join(letter.get(q) or ('*' if q in births else '.' if q in self.floor else '#') for q in ((x, y) for x in range(x0, x1 + 1)))
                for y in range(y0, y1 + 1)]
        s = json.loads(json.dumps(self.base))
        s['map'] = {'help': HELP['map'], 'rows': rows, **s['map']}
        s['route'] = [letter[q] for q in self.places]
        s['monsters']['points'] = len(births)
        s['leader']['leave']['rate'] = round(float(v.rate), 2)
        s['damage_factor'] = float(f'{v.damage:.3g}')
        for n, k in s['species'].items():
            if n != 'help':
                k['hp'] = round(self.given.get(n) or max(100, round(float(v.health), -2)))
        for key, of in ('damage', v.damage_of), ('taken', v.taken_of):
            for n, x in of.items():
                s['players'][n][key] = float(f'{x:.3g}')
        return s, [*(f'; {l}' for l in self.comment), *rows]


def draft(r: Reading, leader: str | None = None, given: dict[str, str] | None = None, health: dict[str, float] | None = None,
          xp: dict[str, float] | None = None, name: str = 'my-hunt', miss: float = MISS) -> tuple[Draft, dict]:
    """Everything that needs no simulation.  -> (draft, report so far)."""
    who, L, how = roles(r, leader, given or {})
    G, turns = r.ground, lap_seconds(r)
    S, W, why = stops(G, L), None, 'nobody comes back to the same place in the same direction'
    if turns:
        try:
            W = route_of(G, S, median(turns))
            why = f'only {len(W.places)} box place belongs to the usual lap'
        except ValueError as e:
            why = str(e)
    if not W or len({p.tile for p in W.places}) < 2:
        W = way_of(G, S, median(turns) if turns else NO_LAP_S)
        if len(W.places) < 2:
            raise ValueError(f'no route was found. No lap: {why}. And there are not two different box places one after the other: the leader must stand for '
                             f'{STAND:g} s or more with {BOX_MONSTERS} or more monsters near him. Use a longer part of the video')
        if not r.on_map:                                             # the errors of the own steps add up: the map comes from the time of this way only
            t = [p.t for p in G.pictures]
            G = G.piece(bisect.bisect_left(t, W.way[0] - 5), bisect.bisect_right(t, W.way[1] + 5))
            S = stops(G, L)
    B = board(G, [p.tile for p in W.places])
    floor = B.floor
    V = [k for k in lives(G) if G.pictures[k.last].t - G.pictures[k.first].t >= LIFE]
    names = Counter(k.name for k in V)
    rare = {n: k for n, k in names.items() if k < .02 * len(V)}
    kinds = {n: k for n, k in names.most_common() if n not in rare}
    if not kinds:
        raise ValueError('no monsters were read')
    fixed = {}
    for what, table_ in (('health', health or {}), ('xp', xp or {})):
        for n, v in table_.items():
            k = next((k for k in kinds if k.lower() == n.lower()), None)
            if not k:
                raise ValueError(f"--{what}: there is no {n!r} in the reading. There are: {', '.join(kinds)}")
            low, high = (1, 1e8) if what == 'health' else (0, 1e8)
            if not low <= v <= high:
                raise ValueError(f'--{what}: {n}={v:g} is not between {low} and {high:,.0f}')
            fixed[what, k] = v
    listed = {k.lower(): v for k, v in json.loads((DATA / 'monsters.json').read_text('utf-8')).items() if k != 'help'}
    public = [k for k in kinds if ('health', k) not in fixed and k.lower() in listed]
    for k in public:
        fixed['health', k] = listed[k.lower()]['hp']
        fixed.setdefault(('xp', k), listed[k.lower()]['xp'])
    base = json.loads((FOLDER / 'party-circuit.json').read_text('utf-8'))
    old = [k for n, k in base['species'].items() if n != 'help']
    usual = {k: round(sum(q[k] for q in old) / len(old)) for k in ('speed', 'melee')} | {k: old[0][k] for k in ('melee_spread', 'areas')}
    species = {'help': HELP['species']} | {n: {'share': round(k / len(V), 3), 'hp': 0, 'xp': fixed.get(('xp', n), 0)} | usual for n, k in kinds.items()}
    # players
    count, role = Counter(), {}
    for n in sorted(who, key=lambda n: n != L):
        count[who[n]] += 1
        role[n] = who[n] + (str(count[who[n]]) if count[who[n]] > 1 else '')
    players: dict = {'help': HELP['players']}
    everywhere = stops(r, L)
    held = {n: habits(r, everywhere, L, n) for n in who if n != L}
    cast = attack_order(r, miss)
    M = measure(r, L)
    M['lap_s'] = M['lap_s'][0], len(W.laps)
    if W.way:                                                        # without a lap nothing can be counted per lap
        M |= dict.fromkeys(('lap_s', 'boxes_per_lap', 'monsters_per_lap', 'deaths_per_lap'), (None, 0))
    rhythm = None
    for n in sorted(who, key=lambda n: n != L):
        p = json.loads(json.dumps(base['players'][who[n]]))
        if n == L:
            p.pop('follow', None)
            p['heal'] = [h for h in p['heal'] if h['who'] != 'leader']
        else:
            p['follow'] = p.get('follow', {}) | follow_of(held[n])
        if n == r.me:
            p |= {k: v for k, v in (('hp', r.hp), ('mana', r.mana)) if v}
            if cast['order']:
                p['attack'], p['cooldowns'] = cast['order'], cast['cooldowns']
            if M['attack_s'][1] >= 30 and r.step <= .5:
                p['delay']['median_s'] = round(min(3., max(.02, M['attack_s'][0] - 2)), 2)
            T = [t for t, w, words, q in r.casts if w == n and q == L]
            pauses = [b - a for a, b in zip(T, T[1:]) if b - a <= 4]
            if len(pauses) >= 20:
                rhythm = middle(pauses, r.step), len(pauses)
                for h in p['heal']:
                    if h['who'] == 'leader':
                        h['every_s'] = round(max(1., rhythm[0]), 2)
        players[role[n]] = p
    lead = {'help': HELP['leader']} | {k: v for k, v in base['leader'].items() if k != 'help'} | {'who': role[L]}
    if who[L] != 'knight':
        lead.pop('challenge')
    healed = any(h['who'] != 'self' for n, p in players.items() if n != 'help' for h in p['heal'])    # the default damage is fitted to a party with a healer
    s = {'format': 1, 'name': name,
         'about': 'Made from a recorded video by hunt-sim from-reading. The report of that command says what was measured and what is a default.',
         'map': {k: base['map'][k] for k in ('ground', 'diagonal')}, 'route': [], 'species': species,
         'monsters': base['monsters'] | {'help': HELP['monsters'], 'respawn_s': round(min(base['monsters']['respawn_s'], 2 / 3 * (M['lap_s'][0] or 1e9))),
                                         'damage': base['monsters']['damage'] if healed else 1.},
         'leader': lead, 'new_box': base['new_box'], 'damage_factor': base['damage_factor'], 'players': players}
    x0, y0 = min(x for x, _ in floor) - 1, min(y for _, y in floor) - 1      # Draft.corner
    out = lambda q: (q[0] - x0, q[1] - y0)
    spots = lambda T: ' '.join(f'{x},{y}' for x, y in sorted(map(out, T), key=lambda q: q[::-1]))
    comment = [f'{len(B.seen)} tiles where somebody stood, {len(B.filled)} filled holes, {len(B.joined)} tiles of fast walks',
               '# wall or not seen, . floor, * a monster is born, A-Z box places']
    comment += [f'filled holes (x,y from the corner of the map): {spots(B.filled)}'] if B.filled else []
    comment += [f'tiles of fast walks: {spots(B.joined)}'] if B.joined else []
    d = Draft(s, floor, [p.tile for p in W.places], V, G, {k: v for (w, k), v in fixed.items() if w == 'health'}, comment)
    letter = {q: LETTERS[i] for i, q in enumerate(dict.fromkeys(d.places))}
    ways = _ways(G, S, W, floor)
    wrong = lambda a, b, walked, short: short is None or short > 1.5 * (walked or far(a, b)) + 10
    label = lambda q: '{} ({},{})'.format(letter[q], *out(q))
    if lost := [f'from {label(a)} to {label(b)}' for a, b, walked, _, short in ways if wrong(a, b, walked, short) and (short or 999) > 120]:
        raise ValueError(f"nobody was seen walking {' and '.join(lost)} (box places, x,y from the corner of the map), so the map has no way there. There can "
                         'be stairs or a hole of the video in between, or the video is too short. Use a longer part in which the whole round is on one floor')
    report = {
        'minutes': r.seconds / 60, 'step': r.step, 'miss': miss, 'me': role[r.me], 'leader': role[L], 'leader_how': how, 'roles': {n: role[n] for n in who},
        'map': {'seen': len(B.seen), 'filled': len(B.filled), 'joined': len(B.joined), 'away': B.away,
                'width': max(x for x, _ in floor) - x0 + 2, 'height': max(y for _, y in floor) - y0 + 2},
        'laps': {'n': len(W.laps), 'exact': W.exact, 'other_stops': W.other}, 'way': W.way, 'single': W.single,
        'born': M['monsters_per_lap'][0] or max(5, sum(W.way[0] <= G.pictures[k.first].t <= W.way[1] for k in V)),
        'places': [{'place': letter[p.tile], 'tile': list(out(p.tile)), 'visits': p.visits, 'seconds': median(p.seconds) if p.seconds else None,
                    'n': len(p.seconds)} for p in dict((p.tile, p) for p in W.places).values()],
        'species': kinds, 'rare': rare,
        'follow': {role[n]: {'n': sum(h['box'].values()), 'box': dict(sorted(h['box'].items())), 'way': dict(sorted(h['way'].items())),
                             'leave_n': len(h['late']), 'used': follow_of(h)} for n, h in held.items()},
        'attack': cast, 'heal': rhythm, 'reading': M, 'health_given': d.given, 'health_public': public, 'notes': list(r.notes),
        'truth': truth(r, role, d.given, {n: k / len(V) for n, k in kinds.items()})}
    note = report['notes'].append
    if B.away:
        note(f'{B.away} tiles where monsters stood have no known way from the route and were left out')
    if rare:
        note(f"names with less than 2 % of the monsters were left out, most of them are wrong readings: {', '.join(rare)}")
    if cast['in_turn']:
        note('attack spells that were cast in turn, or each one first about equally often: which one is preferred when both are ready cannot be seen for ' +
             '; '.join(f'{a} and {b}' for a, b in cast['in_turn']))
    if cast['unknown']:
        note('attack spells that the simulator does not know were left out, so the others are cast more often: ' +
             ', '.join(f'{w} ({n})' for w, n in cast['unknown'].items()) + '. Add them in the blocks spells and players.*.attack')
    if (part := sum(L in p.players for p in r.pictures) / len(r.pictures)) < .6:
        note(f'the leader is in the picture only {100 * part:.0f} % of the time: stops and distances come from this part')
    if W.left:
        note(f'a map has 26 letters for box places: {W.left} places with the fewest visits were left out')
    if r.step > .5:
        note(f'one picture per {r.step:g} s: the pause between two attack spells is not known well enough, so the delay of the own character is a default')
    if W.way:
        note(f'no lap: {why}. So the simulated leader walks there and back between the box places that he visited from {clock(W.way[0])} to {clock(W.way[1])}, and '
             'nothing is compared per lap')
    elif W.single:
        note(f'the {len(W.laps)} laps do not agree about the places: the route is one of them, from {clock(W.single[0])} to {clock(W.single[1])}, and every stop in it became a box place')
    elif len(W.laps) < 3:
        note(f'only {len(W.laps)} full lap{"s" * (len(W.laps) > 1)}: ' + ('a box that he skipped in one of them is missing' if len(W.laps) > 1 else
             'every single stop became a box place, so there can be places too many') + '. Use a video with 3 laps or more')
    if W.laps and not W.single and W.exact < .5 * len(W.laps):
        note(f'only {W.exact} of {len(W.laps)} laps have exactly this order of stops: the route is the usual one')
    for a, b, walked, n, short in ways:
        if n >= 3 and walked > 1.5 * short + 10:
            note(f'from {letter[a]} to {letter[b]} the video shows about {walked:.0f} tiles, the shortest way on the map has {short}: '
                 'the simulated leader takes the short one')
        elif wrong(a, b, walked, short):
            real = f'the video shows about {walked:.0f}' if walked else f'the places are only {far(a, b)} tiles apart and nobody was seen walking between them'
            note(f'from {letter[a]} to {letter[b]} the way on the map has {short} tiles, but {real}: the map is wrong there. Open a way in its text file')
    return d, report


def clock(t: float) -> str:
    """12:05, minutes and seconds."""
    return f'{int(t // 60)}:{int(t % 60):02d}'


def _ways(r: Reading, S: list[Stop], W: Route, floor: set[Tile]) -> list[tuple[Tile, Tile, float | None, int, int | None]]:
    """For each two neighbours of the route: from, to, tiles that the own character walked (median), how often that was seen, shortest way on the map."""
    out, tile = [], {id(s): p.tile for p in W.places for s in S if far(s.place, p.tile) <= SAME}
    walked = defaultdict(list)
    for a, b in zip(S, S[1:]):
        if id(a) in tile and id(b) in tile:
            Q = [p for p in r.pictures[a.last:b.first + 1] if p.place]
            if len({p.run for p in Q}) == 1:
                walked[tile[id(a)], tile[id(b)]].append(sum(far(p.place, q.place) for p, q in zip(Q, Q[1:])))
    way = [p.tile for p in W.places]
    for a, b in dict.fromkeys(zip(way, way[1:] + way[:1])):
        D = walked[a, b]
        out.append((a, b, median(D) if D else None, len(D), _steps(floor, a).get(b)))
    return out


# ---- the simulation, seen through the same eye -------------------------------------------------------------------------------

def eye(scenario: dict, seed: int, minutes: float, me: str = '', miss: float = MISS) -> Result:
    """Play the scenario, write it as a reading of the player ``me``, and measure that reading.  Names with ``true.`` come from the simulator itself."""
    r = run(scenario, seed, minutes, 4., record=export.FPS)
    M = measure(read(export.records(r, me, miss)), export.shown(scenario['leader']['who']))
    return Result({k: v for k, (v, _) in M.items() if v is not None} | {f'true.{k}': v for k, v in r.metrics.items() if '.' not in k or k.endswith(OF_MEMBER)}, [], [])


OF_MEMBER = '.damage_share_pct', '.damage_taken_per_h'
KILLS = 'true.kills_per_h'
GOAL = 'box_monsters', 'monsters_per_lap', 'box_s'                    # the first two are answered by the number of monsters, the third by leave.rate; no lap: per hour
# How the logarithms of the mean of the first two and of the third answer to the logarithms of health, points and leave.rate.  Tried out on party-circuit and on
# a scenario from a video, few runs each: good enough to find the direction, the rounds do the rest
BY_HEALTH, BY_POINTS, BY_RATE = (.2, .9), (.9, .56), (0., -.3)


def truth(r: Reading, role: dict[str, str], health: dict[str, float], share: dict[str, float]) -> dict:
    """What the pictures do not show, but the log of the game or the Party Hunt panel does: kills per hour, the share of each member in the damage and the damage
    that they take.  A missing key is not in the data.  Kills: the log, else damage of the panel / health of the monsters, when that is known for 90 % of them."""
    N, out = r.numbers, {}
    if not N:
        return out
    a, b = r.pictures[0].t - r.step, r.pictures[-1].t
    dealt, taken, healing = ({k: N.rate(w, n, a, b)[0] for n, k in role.items()} for w in ('damage', 'taken', 'healing'))
    full = lambda D: sum(D.values()) if D and all(v is not None for v in D.values()) else 0.
    if total := full(dealt):
        out |= {'damage_per_h': total, 'share': {k: v / total for k, v in dealt.items()}}
    if kills := N.rate('kills', '', a, b)[0]:
        out |= {'kills_per_h': kills, 'kills_from': 'log'}
    elif total and (part := sum(share[n] for n in health)) >= .9 * sum(share.values()):
        out |= {'kills_per_h': total / (sum(h * share[n] for n, h in health.items()) / part), 'kills_from': 'panel'}
    if all_ := full(taken):
        out |= {'taken_per_h': all_, 'taken': taken, 'taken_from': 'log'}
    elif all_ := full(healing):
        out |= {'taken_per_h': all_ / PANEL_HEALS, 'taken_from': 'panel'}
    return out


def tune(d: Draft, report: dict, fit: bool, runs: int, j: int, say: Callable[[str], None] | None) -> tuple[dict, list[str]]:
    """Find the values that the video does not show; -> (scenario, lines of the map).

    The health follows from a balance: damage of the party per hour = health x new monsters per hour of the video.  When the health was given, the
    damage follows from it.  ``fit`` also moves the number of monsters, until a box and a lap have as many as in the video, and leave.rate of the
    leader, until a box lasts as long: at most six rounds of two short runs.  When the kills are known (``truth``) they are used in place of the new monsters:
    a reader counts a monster again that it lost.  In every run each member also gets his share of the damage and the damage that he takes, when these are
    known.  Nothing else is moved, so the other lines of the comparison are a test."""
    M, me, miss = {k: v for k, (v, _) in report['reading'].items()}, report['me'], report['miss']
    minutes = float(round(min(40., max(10., 3.5 * (M['lap_s'] or NO_LAP_S) / 60))))
    T, players = report['truth'], {n: p for n, p in d.base['players'].items() if n != 'help'}
    M[KILLS] = T.get('kills_per_h')
    goal = (GOAL[0], KILLS, GOAL[2]) if M[KILLS] else GOAL if M['lap_s'] else (GOAL[0], 'monsters_per_h', GOAL[2])
    per_h = M[KILLS] or M['monsters_per_h']
    share = {n: k['share'] for n, k in d.base['species'].items() if n != 'help'}
    known = sum(h * share[n] for n, h in d.given.items()) / sum(share[n] for n in d.given) if d.given else 30000.
    v = Values(max(5., report['born'] * per_h / M['monsters_per_h']), known, d.base['damage_factor'], d.base['leader']['leave']['rate'])

    def look(seeds: Iterable[int], what: str) -> list[dict[str, float]]:
        if say:
            say(what)
        R = run_all(partial(eye, me=me, miss=miss), {'s': d.scenario(v)[0]}, seeds, minutes, j)['s']
        if bad := [q['error'] for q in R.values() if 'error' in q]:
            raise RuntimeError(f'the simulation of this scenario failed: {bad[0]}')
        return [q['metrics'] for q in R.values()]
    average = lambda Q, k: sum(q[k] for q in Q) / len(Q) if all(k in q for q in Q) else None

    def balance(Q: list[dict[str, float]]) -> float:
        """Logarithm of the factor that the health needs (or 1 / factor for the damage)."""
        mean = sum(k * d.given.get(n, v.health) for n, k in share.items()) / sum(share.values())
        return float(np.log(max(1., average(Q, 'true.damage_per_h')) / per_h / mean))

    def move(x: float) -> Values:
        return replace(v, damage=min(100., max(.001, v.damage * np.exp(-x)))) if d.given else replace(v, health=min(1e7, max(100., v.health * np.exp(x))))

    def members(v: Values, Q: list[dict[str, float]], share: bool = True) -> Values:
        """Each member deals his share of the damage and takes as much as in the log, or all together as much as the healing of the panel says."""
        A, B = {n: v.damage_of.get(n, p['damage']) for n, p in players.items()}, {n: v.taken_of.get(n, p['taken']) for n, p in players.items()}
        near = lambda x, most: min(most, max(1 / most, x))
        if share and 'share' in T:
            A = {n: a * near(T['share'][n] / max(.001, average(Q, f'true.{n}.damage_share_pct') / 100), 1.6) for n, a in A.items()}
        took = {n: max(1., average(Q, f'true.{n}.damage_taken_per_h') or 0.) for n in B}
        if 'taken' in T:
            B = {n: min(10., b * near(T['taken'][n] / took[n], 4.)) for n, b in B.items()}
        elif 'taken_per_h' in T:
            B = {n: min(10., b * near(T['taken_per_h'] / sum(took.values()), 4.)) for n, b in B.items()}
        return replace(v, damage_of=A, taken_of=B)
    for n in range(2):
        Q = look([1], f'health, run {n + 1} of 2')
        v = members(move(balance(Q)), Q)
    rounds, best = [], None
    for n in range(6 if fit else 0):
        Q = look([2 * n + 1, 2 * n + 2], f'fit, round {n + 1} of 6')
        x = balance(Q)
        box, lap, long = (float(np.log(average(Q, k) / M[k])) if average(Q, k) and M[k] else 0. for k in goal)
        many = (box + lap) / 2
        rounds.append({k: x for k, x in vars(v).items() if not isinstance(x, dict)} | {k: average(Q, k) for k in goal})
        off = max(abs(x), abs(many), abs(long))
        best = min(best or (off, v, Q), (off, v, Q), key=lambda q: q[0])
        if off < .06:                                                # two runs with other seeds differ by as much
            break
        gain = 1 / (1 + n / 2)                                       # smaller steps later, so that the chance of single runs averages out
        x = gain * min(.5, max(-.5, x))
        p = gain * min(.4, max(-.4, -(many + BY_HEALTH[0] * x) / BY_POINTS[0]))
        r = gain * min(.9, max(-.9, -(long + BY_HEALTH[1] * x + BY_POINTS[1] * p) / BY_RATE[1]))
        v = replace(members(move(x), Q), points=min(4 * report['born'], max(5., v.points * np.exp(p))), rate=min(20., max(.02, v.rate * np.exp(r))))
    v = members(best[1], best[2], share=False) if best else v
    s, rows = d.scenario(v)
    report |= {'fit': rounds, 'set': {'points': s['monsters']['points'], 'health': None if set(d.given) >= set(share) else round(float(v.health) / 100) * 100,
                                      'damage_factor': s['damage_factor'], 'leave_rate': s['leader']['leave']['rate'], 'damage_of': v.damage_of, 'taken_of': v.taken_of,
                                      'leave_default': d.base['leader']['leave']['rate'], 'minutes': minutes}}
    if runs:
        Q = look(range(101, 101 + runs), f'{runs} runs with new seeds')
        spread = lambda k: float(np.std([q[k] for q in Q], ddof=1)) if runs > 1 and all(k in q for q in Q) else None
        report |= {'simulated': {k: (average(Q, k), spread(k)) for k in COMPARED},
                   'simulated_true': {k: average(Q, f'true.{k}') for k in ('kills_per_h', 'kills_per_lap', 'box_monsters', 'damage_taken_per_h', 'zero_health_per_h')},
                   'runs': {'n': runs, 'minutes': minutes, 'seeds': [101, 100 + runs]}}
        wrong = [k for k in ('lap_s', 'boxes_per_lap', 'box_s', 'box_monsters', goal[1]) if M[k] and abs((average(Q, k) or 0.) / M[k] - 1) > .2]
        if wrong:
            report['notes'].append(f"the simulation is more than 20 % away from the video in {', '.join(wrong)}: " +
                                   ('do not draw conclusions from these numbers of the scenario' if fit else 'try --fit'))
    return s, rows


def build(reading_path: str | Path, *, screen: str | None = None, leader: str | None = None, health: dict[str, float] | None = None, name: str | None = None,
          role: dict[str, str] | None = None, xp: dict[str, float] | None = None, fit: bool = False, miss: float = MISS, runs: int = 3, j: int = 1,
          say: Callable[[str], None] | None = None) -> tuple[dict, str, dict]:
    """-> (scenario with the map inside, text of the map file, report).  ``text`` makes sentences from the report.

    ``role``: name -> vocation for players whose spells were not read, ``none`` leaves one out.  ``miss``: share of the monsters that the reader did
    not find.  ``screen``: whose screen, when a hunt folder has more than one.  ``runs``: simulations on new seeds for the comparison with the reading, 0 for none."""
    from .hunt_data import load
    s, rows, report, _ = make(load(reading_path, screen), leader=leader, health=health, name=name, role=role, xp=xp, fit=fit, miss=miss, runs=runs, j=j, say=say)
    return s, rows, report


def make(r: Reading, *, leader: str | None = None, health: dict[str, float] | None = None, name: str | None = None, role: dict[str, str] | None = None,
         xp: dict[str, float] | None = None, fit: bool = False, miss: float = MISS, runs: int = 0, j: int = 1,
         say: Callable[[str], None] | None = None) -> tuple[dict, str, dict, Draft]:
    """``build`` for a reading that is open already, with the draft: it knows where the corner of the map is in the places of the reading."""
    if not 0 <= miss < 1:
        raise ValueError('miss is a share from 0 to below 1')
    d, report = draft(r, leader, role, health, xp, name or 'my-hunt', miss)
    check(d.scenario(Values(report['born'], 30000., 1., 1.))[0])      # problems of the map or the route come first
    s, rows = tune(d, report, fit, runs, j, say)
    check(s)
    return s, '\n'.join(rows) + '\n', report, d


# ---- text and files ----------------------------------------------------------------------------------------------------------

NO_CHECK = 'deaths_per_lap',                                        # the reader often does not see the last low health
COMPARED = {'lap_s': 'seconds of a lap (median)', 'boxes_per_lap': 'stops of 4 s or more with 3 or more monsters near', 'box_s': 'mean seconds of such a stop',
            'box_monsters': 'most monsters within 3 tiles that were read at one time, mean', 'monsters_per_lap': 'new monsters per lap, seen for 3 s or more',
            'monsters_per_h': 'new monsters per hour, seen for 3 s or more',
            'deaths_per_lap': 'monsters that disappeared with 35 % health or less, per lap: in a video a lower limit',
            'attack_s': 'time between two attack spells of the own character (median)'}


def text(r: dict) -> str:
    """The report for a person: what was measured, what was set by runs, what is a default, and the comparison."""
    n, me = number, r['me']
    m, a, M, S, sim = r['map'], r['attack'], r['reading'], r['set'], r.get('simulated')
    per = 'monsters_per_h' if r['way'] else 'monsters_per_lap'
    part = lambda D: ', '.join(f'{k}: {100 * v / sum(D.values()):.0f} %' for k, v in D.items() if v >= .05 * sum(D.values())) or '-'
    boxes = [[p['place'], '{},{}'.format(*p['tile']), str(p['visits']), n(p['seconds']), str(p['n'])] for p in r['places']]
    L = ['Measured in the video',
         f"  {r['minutes']:.1f} min, one picture per {r['step']:g} s, seen by the {me}. The {r['leader']} leads ({r['leader_how']})",
         f"  map: {m['width']} x {m['height']} tiles; {m['seen']} floor tiles were seen, {m['filled']} holes were filled, "
         f"{m['joined']} tiles come from fast walks. Where nobody stood there is a wall",
         f"  no full lap: the way from {clock(r['way'][0])} to {clock(r['way'][1])} is walked there and back" if r['way'] else
         f"  full laps: {r['laps']['n']}, {r['laps']['exact']} of them with exactly this order of stops; {r['laps']['other_stops']} stops at other places",
         '  ' + table(['box', 'x,y on the map', 'visits' if r['way'] else 'in laps', 'median s', 'n'], boxes).replace('\n', '\n  '),
         '  monsters (seen for 3 s or more): ' + ', '.join(f'{k} {v}' for k, v in r['species'].items()),
         f"  new monsters per {'hour' if r['way'] else 'lap'}: {n(M[per][0])}. One that the reader loses for a long time counts twice, one that it never sees is missing"]
    H = r['truth']
    if 'kills_per_h' in H:
        L.append(f"  kills per hour: {n(H['kills_per_h'])} (" + ('from the log of the game)' if H['kills_from'] == 'log' else 'damage of the Party Hunt panel / health of the monsters)'))
    if 'taken_per_h' in H:
        L.append(f"  damage that the party takes per hour: {n(H['taken_per_h'])} (" + ('from the log of the game)' if H['taken_from'] == 'log' else f'healing of the Party Hunt panel / {PANEL_HEALS:g})'))
    for k, h in r['follow'].items():
        u = h['used']
        leaves = (f"{u['leave_delay_s']:g} s after him" if 'leave_delay_s' in u else 'after him: default, too few cases') + f" (n = {h['leave_n']})"
        L.append(f"  {k}: tiles to the leader in a box: {part(h['box'])} (n = {h['n']}); on the way: {part(h['way'])}; leaves a box {leaves}" +
                 ('' if 'distance' in u else '. Distance: default, too few pictures'))
    if a['order']:
        L += [f"  {me}: attack order: {', '.join('{spell} (from {min_targets})'.format(**q) for q in a['order'])}",
              f"  {me}: casts: {', '.join(f'{k} {v}' for k, v in a['casts'].items())}"]
    else:
        L += [f'  {me}: attack order: default, no known attack spell was read 5 times']
    if a['cooldowns']:
        L.append(f"  {me}: cooldowns other than in the table: {', '.join(f'{k} {v:g} s' for k, v in a['cooldowns'].items())}. Upper limits, most of all the long ones: "
                 'he can have waited for monsters or for another spell')
    if r['heal']:
        L.append(f"  {me}: heals the leader every {r['heal'][0]:.2f} s (median, n = {r['heal'][1]})")
    goal = f", so that the damage of the party kills {'as many monsters as in the video' if 'kills_per_h' in H else 'the new monsters of the video'}"
    L += ['', f"Set by runs of the simulator ({2 + 2 * len(r['fit'])} runs of {S['minutes']:g} min), not seen in the video",
          f"  health of the monsters: {n(S['health'])} for each{' that you did not give' if r['health_given'] else goal}" if S['health']
          else '  health: ' + ('from data/monsters.json' if set(r['health_public']) >= set(r['health_given']) else 'as you gave it' + (', the others from data/monsters.json' if r['health_public'] else '')),
          f"  damage_factor: {S['damage_factor']:g}{goal if r['health_given'] else ' (default)'}",
          '  Only health divided by damage means something: both can be wrong by the same factor',
          *([f"  players.*.damage: {', '.join(f'{k} {v:.2f}' for k, v in S['damage_of'].items())}, so that each one has his share of the damage"] if 'share' in H else []),
          *([f"  players.*.taken: {', '.join(f'{k} {v:.2f}' for k, v in S['taken_of'].items())}, so that {'each one takes' if 'taken' in H else 'all together take'} as much damage as in the video"] if 'taken_per_h' in H else []),
          f"  monsters.points: {S['points']}, " + (f"so that a box and {'an hour' if r['way'] or 'kills_per_h' in H else 'a lap'} have as many as in the video" if r['fit']
                                                   else 'the new monsters of this way' if r['way'] else 'the new monsters per lap'),
          f"  leader.leave.rate: {S['leave_rate']:g} (default {S['leave_default']:g})" + (', so that a box lasts as long as in the video' if r['fit'] else ''),
          '', 'Defaults of party-circuit, not seen in the video',
          '  damage, areas and other habits of all players (characters of level 1200 to 1500); attack lists, health and mana of the others;',
          '  when the leader leaves a box; speed, hits and areas of the monsters, respawn time; XP is 0 when it was not given']
    if sim:
        fitted = dict.fromkeys(NO_CHECK, 'no check') | ({'box_monsters': 'points', 'box_s': 'leave.rate'} | ({} if 'kills_per_h' in H else {per: 'points'}) if r['fit'] else {})
        R, T = r['runs'], r['simulated_true']
        pct = lambda k, a, b: '-' if None in (a, b) or not a or k in NO_CHECK else f'{100 * (b / a - 1):+.0f} %'
        both = lambda v, spread: n(v) + ('' if spread is None else f' +- {n(spread)}')
        L += ['', f"Video and simulation, both measured in the same way ({R['n']} runs of {R['minutes']:g} min, seeds {R['seeds'][0]} to {R['seeds'][1]}, "
              f"{100 * r['miss']:.0f} % of the monsters hidden as a reader misses them)",
              table(['value', 'video', 'n', 'simulated', 'difference', 'fitted', 'what'],
                    [[k, n(M[k][0]), str(M[k][1]), both(*sim[k]), pct(k, M[k][0], sim[k][0]), fitted.get(k, 'no'), t] for k, t in COMPARED.items()
                     if (k == per or k != 'monsters_per_h') and not (r['way'] and k in ('lap_s', 'boxes_per_lap', 'monsters_per_lap', 'deaths_per_lap'))]),
              f"The simulator itself counts {n(T['kills_per_lap'])} kills per lap, {n(T['box_monsters'])} monsters in a box (within 5 tiles) and "
              f"{n(T['kills_per_h'])} kills per hour{', the video has ' + n(H['kills_per_h']) if 'kills_per_h' in H else ''}.",
              *([f"The party takes {n(T['damage_taken_per_h'])} damage per hour, in the video {n(H['taken_per_h'])}."] if 'taken_per_h' in H else []),
              *(['+- is the standard deviation of the runs.'] if R['n'] > 1 else []),
              'A line with "no" was not fitted: it shows how good the scenario is. "no check": the simulated monsters are read better than real ones.' +
              ('' if r['fit'] else ' --fit moves the number of monsters and one habit of the leader, so that the boxes are like those of the video.')]
    return '\n'.join(L + (['', 'Look at this:', *(f'  * {q}' for q in r['notes'])] if r['notes'] else []))


def lines(v, deep: int = 0) -> str:
    """JSON that a person can edit: a block that fits stays on one line."""
    one = json.dumps(v, ensure_ascii=False)
    if len(one) + deep <= 150 or not isinstance(v, (dict, list)):
        return one
    pad, keys = ' ' * (deep + 1), isinstance(v, dict)
    inner = [pad + (f'{json.dumps(k, ensure_ascii=False)}: {lines(v[k], deep + 1)}' if keys else lines(k, deep + 1)) for k in v]
    return ('{' if keys else '[') + '\n' + ',\n'.join(inner) + '\n' + ' ' * deep + ('}' if keys else ']')


def files(path: str | Path, replace: bool = False) -> tuple[Path, Path]:
    """Names of the scenario and of its map, checked: nothing is written over without ``replace``, and never a text file that is not a map."""
    p = Path(path)
    p = p if p.suffix == '.json' else p.with_name(p.name + '.json')
    m = p.with_suffix('.txt')
    if not p.parent.is_dir():
        raise ValueError(f'there is no folder {p.parent}')
    if not replace and (old := [str(q) for q in (p, m) if q.exists()]):
        raise ValueError(f"{' and '.join(old)} exists already (--replace writes over it)")
    if m.exists():
        T = [l.strip() for l in m.read_text('utf-8', 'replace').splitlines() if l.strip() and not l.startswith(';')]
        if T and not ('#' in T[0] and all(set(l) <= {*'#.* ', *LETTERS} for l in T)):
            raise ValueError(f'the map would be written to {m}, but this file is there and it is not a map. Take another name for the scenario')
    return p, m


def write(s: dict, rows: str, path: str | Path, replace: bool = False) -> tuple[Path, Path]:
    """The scenario and, beside it, the map as a text file."""
    p, m = files(path, replace)
    s = {k: v if k != 'map' else {'help': v.get('help', ''), 'file': m.name} | {a: b for a, b in v.items() if a not in ('help', 'rows')} for k, v in s.items()}
    m.write_text(rows, 'utf-8', newline='\n')
    p.write_text(lines(s) + '\n', 'utf-8', newline='\n')
    return p, m


def _pair(number_: bool) -> Callable[[str], tuple[str, str | float]]:
    def look(t: str):
        k, eq, v = t.rpartition('=')
        try:
            if not eq or not k.strip():
                raise ValueError
            return k.strip(), float(v) if number_ else v.strip().lower()
        except ValueError:
            raise argparse.ArgumentTypeError(f'{t!r} is not NAME={"NUMBER" if number_ else "ROLE"}') from None
    return look


def main(argv: list[str] | None = None) -> int:
    a = argparse.ArgumentParser('hunt-sim from-reading',
                                description='Make a scenario from a recorded hunt: your map, your route, your monsters, your habits.')
    add = a.add_argument
    add('hunt', help='output of tibia-vod run (a file with JSON lines), or a hunt folder of tibia-vod tables')
    add('-o', '--output', default='my-hunt.json', help='scenario; the map is written beside it as .txt (default my-hunt.json)')
    add('--screen', metavar='NAME', help='a folder with more than one screen: whose screen is the main one (default: the one with the most pictures)')
    add('--leader', metavar='NAME', help='the player who walks in front (default: the knight, or the one who gets most of the heals)')
    add('--role', action='append', default=[], type=_pair(False), metavar='NAME=ROLE',
        help='vocation of a player whose spells were not read; none leaves him out')
    add('--health', action='append', default=[], type=_pair(True), metavar='SPECIES=NUMBER',
        help='health of a monster; then the damage of the party is adjusted and not the health')
    add('--xp', action='append', default=[], type=_pair(True), metavar='SPECIES=NUMBER', help='experience of a monster')
    add('--fit', action='store_true', help='also move the number of monsters and one habit of the leader until the boxes are like in the video (recommended)')
    add('--miss', type=float, default=MISS, help=f'share of the monsters that the reader did not find (default {MISS:g}, 1080p; 0.7 for 720p)')
    add('--runs', type=int, default=3, help='simulations for the comparison with the video (default 3, 0 = none)')
    add('-j', type=int, default=2, help='processes (default 2)')
    add('--replace', action='store_true', help='write over an existing scenario and map')
    add('--json', action='store_true', help='print the report as JSON')
    q = a.parse_args(argv)
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, 'reconfigure'):
            f.reconfigure(encoding='utf-8', errors='replace')
    low_priority()
    say = (lambda t: print(f'\r{t}   ', end='', file=sys.stderr, flush=True)) if sys.stderr.isatty() else None
    try:
        p, _ = files(q.output, q.replace)                            # before the long part
        s, rows, report = build(q.hunt, screen=q.screen, leader=q.leader, health=dict(q.health), name=p.stem, role=dict(q.role), xp=dict(q.xp), fit=q.fit, miss=q.miss,
                                runs=max(0, q.runs), j=max(1, q.j), say=say)
        p, m = write(s, rows, p, q.replace)
        if say:
            print('\r' + ' ' * 60 + '\r', end='', file=sys.stderr)
        print(json.dumps(report, indent=1, ensure_ascii=False) if q.json else f'{text(report)}\n\n{p} and {m} (map). Try: hunt-sim replay {p}')
    except (ValueError, OSError, RuntimeError) as e:
        print(f'hunt-sim from-reading: {e}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
