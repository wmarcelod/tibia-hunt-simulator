"""The board: walls, floor, named places, walking distance and line of sight.

A map is text, one letter for each tile: ``#`` or space = wall, ``.`` = floor, ``*`` = floor where a monster can be born, ``A``-``Z``
= floor with a name (the box places of the route).  Lines that start with ``;`` are comments.

Tiles are numbers (row * width + column) and the map gets a wide border of walls, so the inner loops can add an offset to a tile
without a check of the borders.  Distance is Chebyshev everywhere: max(|dx|, |dy|)."""
from __future__ import annotations

import math
from functools import lru_cache

PAD = 14                                                             # wider than the longest spell or view
FAR = 255                                                            # "no way within the limit" in a walking field


def step_ms(speed: float, ground: int = 150) -> int:
    """Time of one straight step.  Public formula of the Tibia wiki (page Formulae); servers work in steps of 50 ms."""
    c = max(1, math.floor(857.36 * math.log(speed + 261.29) - 4795.01 + .5))
    return 50 * math.ceil(math.floor(1000 * ground / c) / 50)


class World:
    def __init__(self, rows: list[str] | tuple[str, ...]):
        self.rows = rows = [r.rstrip('\n') for r in rows if r.strip() and not r.startswith(';')]
        if not rows:
            raise ValueError('the map is empty')
        self.width, self.height = max(map(len, rows)), len(rows)
        self.W = W = self.width + 2 * PAD
        self.size = n = W * (self.height + 2 * PAD)
        self.X, self.Y = [i % W - PAD for i in range(n)], [i // W - PAD for i in range(n)]
        self.floor, self.places, self.births = bytearray(n), {}, []
        for y, r in enumerate(rows):
            for x, c in enumerate(r):
                if c in '# ':
                    continue
                i = self.at(x, y)
                self.floor[i] = 1
                if c == '*':
                    self.births.append(i)
                elif 'A' <= c <= 'Z':
                    if c in self.places:
                        raise ValueError(f'the map has the place {c} twice')
                    self.places[c] = i
                elif c != '.':
                    raise ValueError(f'the map has the unknown letter {c!r} in line {y + 1}, column {x + 1}')
        f = self.floor
        none: tuple[int, ...] = ()
        self.straight = [tuple(j for j in (i - W, i + 1, i + W, i - 1) if f[j]) if f[i] else none for i in range(n)]
        self.diagonal = [tuple(j for j in (i - W + 1, i + W + 1, i + W - 1, i - W - 1) if f[j]) if f[i] else none for i in range(n)]
        self.around = [a + b for a, b in zip(self.straight, self.diagonal)]
        self._field: dict[tuple[int, int, int], bytearray] = {}
        self._sees: dict[int, bool] = {}
        self.areas: dict = {}                                        # filled by spells.area

    def at(self, x: int, y: int) -> int:
        return (y + PAD) * self.W + x + PAD

    def distance(self, a: int, b: int) -> int:
        return max(abs(self.X[a] - self.X[b]), abs(self.Y[a] - self.Y[b]))

    def field(self, goal: int, diagonal: int = 1, limit: int = 60) -> bytearray:
        """Walking cost from every tile to ``goal`` past the walls (creatures are not looked at); ``FAR`` beyond the limit.

        A diagonal step costs ``diagonal`` straight steps.  Made once for each goal and kept: monsters and players walk by going
        to a neighbour with a lower number."""
        k = goal, diagonal, limit
        F = self._field.get(k)
        if F is None:
            F = self._field[k] = bytearray(b'\xff') * self.size
            straight, slant = self.straight, self.diagonal
            B: list[list[int]] = [[] for _ in range(limit + diagonal + 1)]
            B[0].append(goal)
            F[goal] = 0
            for c in range(limit + 1):
                n = c + 1
                for i in B[c]:
                    if F[i] != c:
                        continue
                    if n <= limit:
                        for j in straight[i]:
                            if F[j] > n:
                                F[j] = n
                                B[n].append(j)
                    if c + diagonal <= limit:
                        for j in slant[i]:
                            if F[j] > c + diagonal:
                                F[j] = c + diagonal
                                B[c + diagonal].append(j)
        return F

    def sees(self, a: int, b: int) -> bool:
        """Is there no wall on the line between the two tiles?  The end tiles do not count."""
        if a > b:
            a, b = b, a
        k = a * self.size + b
        v = self._sees.get(k)
        if v is None:
            x, y, dx, dy = self.X[a], self.Y[a], self.X[b] - self.X[a], self.Y[b] - self.Y[a]
            n = max(abs(dx), abs(dy))
            v = self._sees[k] = all(self.floor[self.at(x + round(dx * s / n), y + round(dy * s / n))] for s in range(1, n))
        return v

    def step(self, i: int, goal: int, busy: bytearray, diagonal: int, limit: int = 60, beside: bool = False) -> int:
        """Next free tile on the way to ``goal`` (``beside``: to a tile beside it, for a monster), or 0 when there is none now."""
        F = self._field.get((goal, diagonal, limit)) or self.field(goal, diagonal, limit)
        here, best, b = F[i], 0, 999
        if beside and self.distance(i, goal) == 2:
            around = self.around[goal]
            for j in self.around[i]:                                 # straight tiles come first
                if j in around and not busy[j]:
                    return j
            for j in around:
                if not busy[j]:
                    return self._detour(i, F, 0, busy, around)
            return 0
        if here == FAR:
            return 0
        wide = abs(self.X[i] - self.X[goal]) >= abs(self.Y[i] - self.Y[goal])
        for j in self.straight[i]:
            c = F[j]
            if c < here and c <= b and not busy[j] and (c < b or (-2 < j - i < 2) == wide):
                b, best = c, j
        b += 1
        for j in self.diagonal[i]:
            c = F[j]
            if c < here and c + diagonal < b and not busy[j]:
                b, best = c + diagonal, j
        return best or self._detour(i, F, here, busy)

    def _detour(self, i: int, F: bytearray, here: int, busy: bytearray, wanted: tuple[int, ...] = (), most: int = 60) -> int:
        """First step of a short way around bodies: to a tile nearer than ``here``, or to one of the ``wanted`` tiles."""
        first, line = {i: 0}, [i]
        for k in line:
            for j in self.around[k]:
                if j not in first and not busy[j]:
                    first[j] = first[k] or j
                    if F[j] < here or j in wanted:
                        return first[j]
                    line.append(j)
            if len(line) > most:
                break
        return 0

    def nearest_place(self, i: int) -> str:
        """The named place with the shortest way to this tile."""
        return min(self.places, key=lambda p: (self.field(self.places[p], 1, 250)[i], p))


@lru_cache(maxsize=8)
def world_of(rows: tuple[str, ...]) -> World:
    """The same map is built once in a process; the walking fields are then shared by all runs."""
    return World(rows)
