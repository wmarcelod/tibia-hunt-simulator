"""Draw an invented cave: a winding ring with wider places, as text for ``tibia_hunt_sim.world``.

    python tools/make_cave.py party-circuit > src/tibia_hunt_sim/data/scenarios/party-circuit.txt

Nothing is taken from the game.  The same name gives the same cave; tries that break a rule (places too near, a short cut) are thrown away."""
from __future__ import annotations

import sys
from math import cos, pi, sin
from pathlib import Path
from random import Random

sys.path.insert(0, str(Path(__file__).parents[1] / 'src'))
from tibia_hunt_sim.world import World  # noqa: E402

# places, mean steps between them, allowed steps, radius of the corridor, radius of a place, marks for monsters
CAVES = {
    'party-circuit': dict(seed=12, places=10, mean=30, steps=(25, 35), corridor=(1.5, 2.9), room=(3.6, 4.8), marks=220),
    'solo-loop': dict(seed=7, places=7, mean=22, steps=(18, 27), corridor=(1.5, 2.6), room=(3.2, 4.2), marks=120),
}


def draw(rng: Random, places: int, mean: float, corridor, room, marks: int, **_) -> list[str]:
    waves = [(k, rng.uniform(.03, .13), rng.uniform(0, 2 * pi)) for k in (2, 3, 4, 5)]
    line = [(r * cos(a), r * sin(a)) for a in (2 * pi * q / 4000 for q in range(4000)) for r in [1 + sum(c * sin(k * a + f) for k, c, f in waves)]]
    step = [max(abs(x - u), abs(y - v)) for (x, y), (u, v) in zip(line, line[1:] + line[:1])]
    scale = places * mean / sum(step)                                # steps count max(|dx|, |dy|)
    line = [(x * scale, y * scale) for x, y in line]
    left, top = min(x for x, _ in line) - 8, min(y for _, y in line) - 8
    line = [(x - left, y - top) for x, y in line]
    floor: set[tuple[int, int]] = set()

    def disc(x: float, y: float, r: float) -> None:
        floor.update((i, j) for j in range(int(y - r), int(y + r) + 2) for i in range(int(x - r), int(x + r) + 2) if (i - x) ** 2 + (j - y) ** 2 <= r * r)

    at, wanted, P, r = 0., [(k + rng.uniform(-.1, .1)) * mean for k in range(1, places)], [line[0]], sum(corridor) / 2
    for (x, y), s in zip(line, step):                                # along the ring: a corridor that gets wider and narrower
        at += s * scale
        r = min(corridor[1], max(corridor[0], r + rng.uniform(-.06, .06)))
        disc(x, y, r)
        if wanted and at >= wanted[0]:
            wanted.pop(0)
            P.append((x, y))
    for x, y in P:
        disc(x, y, rng.uniform(*room))
        for _ in range(3):
            disc(x + rng.uniform(-2.5, 2.5), y + rng.uniform(-2.5, 2.5), rng.uniform(*room) - 1)
    names = {(round(x), round(y)): chr(65 + k) for k, (x, y) in enumerate(P)}
    free = sorted(floor)
    rng.shuffle(free)
    chosen: list[tuple[int, int]] = []
    for gap in (3, 2):                                               # marks for monsters: spread out, and not beside a box place
        for x, y in free:
            if len(chosen) < marks and all(max(abs(x - i), abs(y - j)) >= gap for i, j in chosen) and all(max(abs(x - i), abs(y - j)) >= 2 for i, j in names):
                chosen.append((x, y))
    C, X, Y = set(chosen), [x for x, _ in floor], [y for _, y in floor]
    letter = lambda t: names.get(t) or ('*' if t in C else '.' if t in floor else '#')
    return [''.join(letter((x, y)) for x in range(min(X) - 1, max(X) + 2)) for y in range(min(Y) - 1, max(Y) + 2)]


def problems(rows: list[str], steps, marks: int) -> str:
    w = World(rows)
    N = sorted(w.places)
    way = lambda a, b: w.field(w.places[N[b % len(N)]], 1, 250)[w.places[N[a]]]
    D = [way(a, a + 1) for a in range(len(N))]
    if not steps[0] <= min(D) <= max(D) <= steps[1]:
        return f'steps between places {D}'
    if min(way(a, a + 2) for a in range(len(N))) < 1.6 * steps[0]:
        return 'a short cut'
    return '' if len(w.births) == marks else f'only {len(w.births)} marks'


def make(name: str) -> list[str]:
    c = CAVES[name]
    for n in range(300):
        rows = draw(Random(c['seed'] * 10000 + n), **c)
        if not problems(rows, c['steps'], c['marks']):
            return rows
    raise SystemExit(f"{name}: no try passed the rules, last: {problems(rows, c['steps'], c['marks'])}")


if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in CAVES:
        raise SystemExit(f"usage: python tools/make_cave.py {'|'.join(CAVES)}")
    sys.stdout.reconfigure(newline='\n')
    print(f'; {sys.argv[1]}: an invented cave, made by tools/make_cave.py. # wall, . floor, * a monster can be born here, A-Z box places')
    print('\n'.join(make(sys.argv[1])))
