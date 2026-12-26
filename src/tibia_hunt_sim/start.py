"""Begin in the middle of a hunt: the optional block ``start`` of a scenario says where everybody is, instead of a full cave and a leader on his last place.

Only the first instant comes from the block.  From then on the simulator goes on by its own rules and its own luck, as always."""
from __future__ import annotations

from .monsters import Monster
from .rng import stream
from .world import FAR, World


def problems(s: dict, w: World) -> list[str]:
    """What is wrong in the block, one text for each problem."""
    b, bad = s['start'], []
    P, K = ([k for k in s[n] if k != 'help'] for n in ('players', 'species'))
    floor = lambda x, y: 0 <= x < w.width and 0 <= y < w.height and w.floor[w.at(int(x), int(y))]
    if b['next'] >= len(s['route']):
        bad.append(f"start.next: the route has {len(s['route'])} places, so this is a number from 0 to {len(s['route']) - 1}")
    for n, q in b['players'].items():
        if n == 'help':
            continue
        if n not in P:
            bad.append(f"start.players.{n}: there is no such player. There are: {', '.join(P)}")
        elif not floor(q['x'], q['y']):
            bad.append(f"start.players.{n}: {q['x']},{q['y']} is not floor")
    if s['leader']['who'] not in b['players']:
        bad.append(f"start.players: the leader {s['leader']['who']} needs a place")
    for i, m in enumerate(b['monsters']):
        if m['species'] not in K:
            bad.append(f"start.monsters[{i}].species: there is no {m['species']!r}. There are: {', '.join(K)}")
        if not floor(m['x'], m['y']):
            bad.append(f"start.monsters[{i}]: {m['x']},{m['y']} is not floor")
    if len(b['monsters']) > s['monsters']['points']:
        bad.append(f"start.monsters: {len(b['monsters'])} monsters, but the hunt has only {s['monsters']['points']} (monsters.points)")
    if any(len(q) != 3 or not floor(*q[:2]) for q in b['later']):
        bad.append('start.later: rows of [x, y, seconds] with x,y on the floor are needed')
    return bad


def place(run) -> None:
    """Put everybody on the board of ``run`` (engine.Run) as the block says.

    A monster of the block is the first life of the nearest free spawn point, so the hunt has as many monsters as without the block and each one comes back
    where the map says.  The other spawn points have their monster, except those of ``later``, which get it after so many seconds."""
    b, w, X, Y = run.s['start'], run.world, run.X, run.Y

    def free(x: float, y: float) -> int:
        """This tile, or the nearest one that is free: two labels of a picture can lie on one tile."""
        c = w.at(int(x), int(y))
        if not run.busy[c]:
            return c
        F = w.field(c, 1, 60)
        return min((i for i in range(w.size) if F[i] != FAR and not run.busy[i]), key=lambda i: (F[i], i))
    L = b['players'][run.leader.name]
    for p in sorted(run.players, key=lambda p: (p is not run.leader, p.name not in b['players'], p.number)):
        q = b['players'].get(p.name) or {'x': L['x'], 'y': L['y'], 'hp': 100., 'mana': 100.}      # not in the picture: beside the leader
        p.i = p.goal = free(q['x'], q['y'])
        p.hp, p.mana = max(1., p.hp_max * q['hp'] / 100), p.mana_max * q['mana'] / 100
        run.busy[p.i] = 1
    kinds, points = {k.name: k for k in run.kinds}, set(range(len(run.points)))
    for m in b['monsters']:
        if m['species'] not in kinds:                                # a share of 0 takes a kind out of the hunt
            continue
        i = free(m['x'], m['y'])
        n = min(points, key=lambda n: (w.distance(run.points[n], i), n))
        points.discard(n)
        k = kinds[m['species']]
        o = Monster(n, 1, k, i, w.field(i, 1, run.way), stream(run.seed, 'fight', n, 1), stream(run.seed, 'target', n, 1))
        o.hp = max(1., k.hp * m['hp'] / 100)
        run.monster_at[i], run.busy[i], run.asleep[o.id] = o, 1, o
    later = {(int(x), int(y)): t for x, y, t in b['later']}
    for n in sorted(points):
        t = later.get((X[run.points[n]], Y[run.points[n]]), 0.)
        if t > 0:
            run.at(round(1000 * t), type(run).birth, (n, 1))
        else:
            run.birth((n, 1))
    run.stop = b['next']
    run.goal = run.route[run.stop]
    if b['in_box_s'] is not None:
        run.arrive()
        run.arrived_at = -round(1000 * b['in_box_s'])
    else:
        run.left_at = -600_000                                       # the leader is on his way since long enough: everybody follows
