"""``hunt-sim reproduce``: the recorded hunt and a simulated one on the same 2D board, from the same instant on, and with ``--set`` a changed one too.

The simulation begins with what one picture of the recording showed (places and health of the members and of the monsters) and goes on alone.  So the
two sides are equal at the start only.  It shows whether the simulated party hunts in the same way; it does not say what would have happened."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import numpy as np
from hunt2d import replay as board

from . import export, from_reading as fr, hunt_data, replay
from .engine import Result, run
from .experiment import changed, low_priority, number, table
from .scenario import load

NEAR = 3                                                             # tiles around the leader
OLD_S = 10.                                                          # a bar that was read so long ago still counts as the health of now
SEARCH_S = 30.                                                       # the start moves by up to this, to a picture that shows the leader
Counted = dict[str, tuple[float | None, int]]


# ---- the same numbers for both sides -----------------------------------------------------------------------------------------

def few(r: fr.Reading, names: dict[str, str]) -> Counted:
    """name -> (value, n) of a reading, recorded or simulated.  ``names``: member of the reading -> his name in the scenario; the first one leads.

    Nothing here is 0 because it was not seen: a value without a source is None."""
    P, L = r.pictures, next(iter(names))
    a, b = P[0].t - r.step, P[-1].t
    minutes = r.seconds / 60
    near = [sum(fr.far(x, p.players[L]) <= NEAR for _, _, x, _ in p.monsters) for p in P if L in p.players]
    own = [w for _, who, w, _ in r.casts if who == r.me]
    V = [k for k in fr.lives(r) if P[k.last].t - P[k.first].t >= fr.LIFE]
    dead = sum(fr.died(r, k) for k in V)
    out: Counted = {'near_leader': (float(np.mean(near)) if near else None, len(near)), 'casts_per_min': (len(own) / minutes if own else None, len(own)),
                    'attacks_per_min': ((n := sum(map(fr.is_attack, own))) / minutes if own else None, n), 'gone_per_h': (60 * dead / minutes if V else None, dead)}
    if r.numbers:
        for n, k in names.items():
            out[f'{k}.lowest'] = r.numbers.lowest(n, a, b)
        rate, seconds = r.numbers.rate('kills', '', a, b)
        out['kills_per_h'] = rate, round(seconds)
    return out


def seen(film: Result, me: str, miss: float, names: list[str]) -> tuple[fr.Reading, dict[str, str]]:
    """The simulated hunt as a reading of the same player's screen, with the names of ``few``."""
    r = hunt_data.of_rows(export.records(film, me, miss))
    return r, {export.shown(n): n for n in names}


# ---- the first instant -------------------------------------------------------------------------------------------------------

def moment(r: fr.Reading, leader: str, t: float) -> int:
    """The picture at ``t``, or the next one that shows the leader and the own place."""
    T = [p.t for p in r.pictures]
    i = bisect_left(T, t - 1e-6)
    for k in range(i, bisect_right(T, t + SEARCH_S)):
        if r.pictures[k].place and leader in r.pictures[k].players:
            return k
    raise ValueError(f'from {fr.clock(t)} on there is no picture for {SEARCH_S:g} s that shows the leader and a known place: take another --from')


def step_of(r: fr.Reading, leader: str, i: int, places: list[fr.Tile]) -> tuple[int, float | None, str]:
    """-> (number in the route where the leader goes to or stands, seconds that he stands there or None, how it is known)."""
    S = [(s, [k for k, q in enumerate(places) if fr.far(q, s.place) <= fr.SAME]) for s in fr.stops(r, leader)]
    now = next((k for k, (s, _) in enumerate(S) if s.first <= i <= s.last), None)
    later = [k for k, (s, w) in enumerate(S) if (k == now or s.first > i) and w]
    if later:
        order = later[:4]                                            # a place can be there twice in a lap: the stops after it decide
        good = lambda c: sum((c + n) % len(places) in S[k][1] for n, k in enumerate(order))
        next_ = max(S[later[0]][1], key=lambda c: (good(c), -c))
        stands = later[0] == now
        return next_, r.pictures[i].t - r.pictures[S[now][0].first].t if stands else None, 'he stands there' if stands else 'his next stop in the recording'
    q = r.pictures[i].players[leader]
    return min(range(len(places)), key=lambda k: (fr.far(places[k], q), k)), None, 'the nearest one, because no later stop was read'


def start_of(r: fr.Reading, d: fr.Draft, s: dict, names: dict[str, str], t: float) -> tuple[dict, float, list[str]]:
    """The block ``start`` of the scenario from the picture at ``t``; -> (block, time of the picture, what was taken and what was assumed)."""
    L = next(iter(names))
    G = r.ground
    i = moment(G, L, t)
    p, (x0, y0) = G.pictures[i], d.corner
    kinds = [k for k in s['species'] if k != 'help']
    out = lambda q: (q[0] - x0, q[1] - y0)

    def floor(q: fr.Tile) -> fr.Tile | None:
        """The tile, or the nearest floor within 3 tiles: a label can be one tile off."""
        return min((f for f in ((q[0] + a, q[1] + b) for a in range(-3, 4) for b in range(-3, 4)) if f in d.floor),
                   key=lambda f: ((f[0] - q[0]) ** 2 + (f[1] - q[1]) ** 2, f), default=None)

    def bars(n: str) -> tuple[float | None, float | None]:
        """Health and mana that were read nearest to this picture."""
        V = sorted((v for v in (r.numbers.bars.get(n, ()) if r.numbers else ()) if p.t - OLD_S <= v[0] <= p.t + r.step), key=lambda v: (abs(v[0] - p.t), v[0]))
        return next((h for _, h, _ in V if h is not None), None), next((m for *_, m in V if m is not None), None)
    players, full, absent, empty, old, moved = {}, [], [], [], [], 0
    for n, k in names.items():
        q = p.players.get(n)
        if not q and (w := next((w for w in reversed(G.pictures[max(0, i - 4):i]) if w.run == p.run and n in w.players), None)):
            q = w.players[n]
            old.append(f'{k} ({p.t - w.t:g} s before)')
        h, m = bars(n)
        if h is None:
            full.append(k)
        if m is None:
            empty.append(k)
        if q and (at := floor(q)):
            moved += at != q
            players[k] = dict(zip('xy', out(at))) | {'hp': 100. if h is None else round(float(h), 1), 'mana': 100. if m is None else round(float(m), 1)}
        else:
            absent.append(k)
    if names[L] not in players:
        raise ValueError(f'at {fr.clock(p.t)} the leader is not on the floor of the map: take another --from')
    monsters, lost, unread = [], 0, 0
    for _, name, q, h in sorted((*p.monsters, *p.more), key=lambda m: (fr.far(m[2], p.players[L]), m[0])):
        at = floor(q)
        if name not in kinds or not at or len(monsters) == s['monsters']['points']:
            lost += 1
            continue
        unread += h is None
        moved += at != q
        monsters.append({'species': name} | dict(zip('xy', out(at))) | {'hp': 100. if h is None else round(float(h), 1)})
    # spawn points that are empty now: one for each monster that was seen before and is gone, and those that the picture shows without a monster
    respawn, P = float(s['monsters']['respawn_s']), G.pictures
    points = [(x + x0, y + y0) for y, l in enumerate(s['map']['rows']) for x, c in enumerate(l) if c == '*']
    later: dict[fr.Tile, float] = {}
    for k in sorted((k for k in fr.lives(replace(G, pictures=P[:i + 1], parts=[])) if 0 <= p.t - P[k.last].t < respawn and k.last < i), key=lambda k: -k.last):
        if fr.died(G, k) and (free := [q for q in points if q not in later and fr.far(q, k.born) <= 8]):
            later[min(free, key=lambda q: (fr.far(q, k.born), q))] = round(respawn - (p.t - P[k.last].t), 1)
    gone, half = len(later), 0
    for q in points:
        if q not in later and abs(q[0] - p.place[0]) <= export.VIEW_X and abs(q[1] - p.place[1]) <= export.VIEW_Y:
            later[q] = round(respawn / 2, 1)
            half += 1
    next_, stands, how = step_of(G, L, i, d.places)
    many = lambda n, one: f'{n} {one}{"s" * (n != 1)}'
    was = [d.letters[q] for q in d.places]
    if s['route'] != was:                                            # a changed route: the same box, or the next one of the hunt that is still in it
        letter = next(b for b in [*was[next_:], *was[:next_]] if b in s['route'])
        next_, stands = s['route'].index(letter), stands if letter == was[next_] else None
    letter = s['route'][next_]
    said = [f"taken from the picture at {fr.clock(p.t)}: the places of {', '.join(players)}, and {many(len(monsters), 'monster')} with place and health",
            f'taken from the recording around it: the leader goes to box {letter} ({how})' if stands is None else
            f'taken from the recording around it: the leader stands in box {letter} since {stands:.0f} s']
    if old:
        said.append(f"hidden in this picture, so the last place that was read: {', '.join(old)}")
    if gone:
        said.append(f'taken from the {respawn:g} s before: {many(gone, "spawn point")} whose monster died, empty until the respawn time is over')
    said += [f'assumed: {t}' for t in (
        f"{', '.join(absent)}: not in the picture, so beside the leader" if absent else '',
        f"full health of {', '.join(full)}: no bar was read in the {OLD_S:g} s before" if full else '',
        f"full mana of {', '.join(empty)}: no bar was read" if empty else '',
        f'full health of {many(unread, "monster")} without a bar' if unread else '',
        f'{many(moved, "label")} of the picture stood on a tile that is a wall on the map: moved to the nearest floor' if moved else '',
        f'{many(half, "spawn point")} in the picture without a monster: the next one comes after half of the respawn time' if half else '',
        'all other spawn points have a monster that sleeps: what stood outside the picture is not known',
        'all spells and potions are ready') if t]
    if lost:
        said.append(f'left out: {many(lost, "monster")} of the picture (a rare name, or no floor of the map near it)')
    return {'next': next_, 'in_box_s': None if stands is None else round(stands, 1), 'players': players, 'monsters': monsters,
            'later': [[*out(q), t] for q, t in later.items() if t > 0]}, p.t, said


# ---- the page ----------------------------------------------------------------------------------------------------------------

ROWS = {'kills_per_h': 'kills per hour', 'gone_per_h': 'monsters that vanished with little health in the picture, per hour (a lower limit of the kills)',
        'casts_per_min': 'spells of {me} per minute', 'attacks_per_min': 'of these attack spells', 'near_leader': f'monsters within {NEAR} tiles of the leader, mean'}


def numbers(left: Counted, right: Counted, me: str, names: list[str]) -> list[list[str]]:
    """[what, recorded, simulated] as texts; what the recording does not show is ``not in the data``."""
    say = lambda D, k: 'not in the data' if D.get(k, (None, 0))[0] is None else number(D[k][0])
    return [[t.format(me=me), say(left, k), say(right, k)] for k, t in ROWS.items()] + [
        [f'lowest health of {n}, % (in two readings in a row)', say(left, f'{n}.lowest'), say(right, f'{n}.lowest')] for n in names]


def scenario_of(r: fr.Reading, scenario: str | Path | None = None, **more) -> tuple[dict, fr.Draft, dict]:
    """-> (scenario, draft, report) of the hunt.  ``scenario``: a file that from-reading made from this hunt before, perhaps changed by you; its map must be the
    map of the hunt.  ``more``: the arguments of from_reading.make."""
    if not scenario:
        s, _, report, d = fr.make(r, **more)
        return s, d, report
    s = load(scenario)
    keep = {k: v for k, v in more.items() if k in ('leader', 'health', 'xp', 'miss')}
    d, report = fr.draft(r, keep.get('leader'), more.get('role'), keep.get('health'), keep.get('xp'), 'my-hunt', keep.get('miss', fr.MISS))
    rows, m = s['map']['rows'], report['map']
    if (max(map(len, rows)), len(rows)) != (m['width'], m['height']):
        raise ValueError(f"{scenario}: its map has {max(map(len, rows))} x {len(rows)} tiles and the map of this hunt {m['width']} x {m['height']}. "
                         'Use a scenario that from-reading made from the same hunt, with the same --screen and --leader')
    if lost := [n for n in report['roles'].values() if n not in s['players']]:
        raise ValueError(f"{scenario}: there is no player {', '.join(lost)}, but the hunt has one")
    return s, d, report


def members(report: dict) -> dict[str, str]:
    """Name in the hunt -> name in the scenario, the leader first."""
    return dict(sorted(report['roles'].items(), key=lambda q: q[1] != report['leader']))


def play(r: fr.Reading, s: dict, d: fr.Draft, report: dict, start: float | None, minutes: float, seed: int, fps: int) -> tuple[Result, float, float, list[str]]:
    """One simulated hunt that begins with a picture of the recording; -> (hunt, time of the picture, minutes, what was taken and assumed)."""
    if minutes <= 0:
        raise ValueError('--minutes must be above 0')
    P = r.ground.pictures
    first, last = P[0].t, P[-1].t
    if start is None:
        start = (report['way'] or report['single'] or (first,))[0]     # the places of the route are surest there
    if not first - r.step <= start < last:
        raise ValueError(f'--from must be between {fr.clock(first)} and {fr.clock(last)}: ' + ('that is the part of the hunt that gave the map' if r.parts else 'the hunt has pictures there'))
    s = json.loads(json.dumps(s))
    s['start'], t, said = start_of(r, d, s, members(report), start)
    minutes = min(minutes, (last - t) / 60)
    if minutes < .25:
        raise ValueError(f'after {fr.clock(t)} there are only {60 * minutes:.0f} s of the hunt: take an earlier --from')
    return run(s, seed, minutes, 0., record=fps), t, minutes, said


def measured(r: fr.Reading, s: dict, d: fr.Draft, report: dict, start: float | None = None, minutes: float = 10., seed: int = 1) -> dict:
    """The same numbers for the recorded and the simulated hunt, both as one screen shows them."""
    film, t, minutes, said = play(r, s, d, report, start, minutes, seed, export.FPS)
    G, names = r.ground, members(report)
    T = [p.t for p in G.pictures]
    part = G.piece(bisect_left(T, t - 1e-6), bisect_right(T, t + 60 * minutes))
    sim, shown = seen(film, report['me'], report['miss'], list(names.values()))
    A, B = few(part, names), few(sim, shown)
    B['kills_per_h'] = film.metrics['kills_per_h'], round(60 * minutes)  # the simulator counts them all
    unknown = 100 * (1 - len(part.pictures) * r.step / (60 * minutes))
    return {'from': fr.clock(t), 'start': t, 'seconds': 60 * minutes, 'seed': seed, 'numbers': numbers(A, B, report['me'], list(names.values())), 'said': said,
            'notes': report['notes'], 'miss': report['miss'], 'holes_pct': max(0., round(unknown, 1)), 'values': {'recorded': A, 'simulated': B}}


# ---- the board ---------------------------------------------------------------------------------------------------------------

@contextmanager
def opened(hunt: str | Path) -> Iterator[Path]:
    """The hunt folder.  A file of ``tibia-vod run`` becomes one with ``tibia-vod tables``, for as long as it is needed."""
    if Path(hunt).is_dir() or not Path(hunt).is_file():
        yield Path(hunt)
        return
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp, Path(hunt).name.split('.')[0])
        if subprocess.run([sys.executable, '-m', 'tibia_vod_reader', 'tables', str(hunt), '-o', str(out)], capture_output=True).returncode:
            raise ValueError(f'{hunt}: the board needs a hunt folder. Make it with: tibia-vod tables {hunt} -o FOLDER')
        yield out


def onto(folder: Path, r: fr.Reading, d: fr.Draft, report: dict, t: float, minutes: float, minimap: str | None = 'auto') -> tuple[dict, dict]:
    """-> (the recorded part as a replay, what ``replay.film`` needs to draw a simulated hunt on the same map)."""
    names = members(report)
    me = next(n for n, k in names.items() if k == report['me'])
    G = board.tabela(folder, 'people')
    own = [] if G is None else G[(G.person == me) & G.own_source.notna()].own_source.tolist()
    rep = board.montar(folder, int(own[0]) if own else None, replay.FPS, minimap)
    Q, number_ = rep['quadros'], {e['id']: i for i, e in enumerate(rep['entidades'])}
    T, off = [q['t'] for q in Q], Counter()
    for p in r.ground.pictures:                                      # where the places of the reading lie on the maps of the board
        k = min(bisect_left(T, p.t - .01), len(T) - 1)
        if p.place and t - 1 <= p.t <= t + 60 * minutes and abs(T[k] - p.t) < .3 and (e := next((e for e in Q[k]['e'] if e[0] == number_.get(me)), None)):
            off[Q[k].get('m', 0), e[1] - p.place[0], e[2] - p.place[1]] += 1
    if not off:
        raise ValueError(f'from {fr.clock(t)} on the board shows no place of {me}: take another --from')
    m, a, b = off.most_common(1)[0][0]
    rep |= {'mapas': [rep['mapas'][m]], 'marcas': [], 'quadros': [{k: v for k, v in q.items() if k != 'm'} for q in Q if q.get('m', 0) == m and t - .3 <= q['t'] <= t + 60 * minutes]}
    x0, y0 = d.corner
    return rep, {'map': rep['mapas'][0], 'dx': x0 + a, 'dy': y0 + b, 'people': rep['entidades'], 'names': {k: n for n, k in names.items()}, 'start': t, 'me': me}


def boards(folder: Path, r: fr.Reading, s: dict, d: fr.Draft, report: dict, more: list[tuple[str, dict]] = [], *, start: float | None = None, minutes: float = 10., seed: int = 1,
           minimap: str | None = 'auto') -> dict:
    """The page: the recorded hunt, the simulated one, and ``more`` = [(name, changed scenario), ...], all from the same instant."""
    film, t, minutes, _ = play(r, s, d, report, start, minutes, seed, replay.FPS)
    rep, on = onto(folder, r, d, report, t, minutes, minimap)
    title = rep['titulo']
    V = [{'nome': 'Gravada', 'replay': rep}, {'nome': 'Simulada', 'replay': replay.film(film, title, on)}]
    V += [{'nome': n, 'replay': replay.film(play(r, q, d, report, start, minutes, seed, replay.FPS)[0], title, on)} for n, q in more]
    return {'titulo': title, 'versoes': V}


def for_page(d: dict, me: str) -> list[list]:
    """[what, recorded, simulated, difference in %] of the values that both have, in the language of the page."""
    words = {'kills_per_h': 'mortes por hora', 'casts_per_min': f'magias de {me} por minuto', 'attacks_per_min': f'ataques de {me} por minuto', 'near_leader': 'monstros perto do líder'}
    A, B = d['values']['recorded'], d['values']['simulated']
    return [[t, round(A[k][0], 1), round(B[k][0], 1), round(100 * (B[k][0] / A[k][0] - 1))] for k, t in words.items() if A.get(k, (None,))[0] and B.get(k, (None,))[0] is not None]


def text(d: dict) -> str:
    """What the command prints."""
    return '\n'.join([f"from {d['from']} of the hunt, {d['seconds'] / 60:.1f} min, seed {d['seed']}; {d['holes_pct']:g} % of the time was not read", *(f'  {t}' for t in d['said']), '',
                      table(['value', 'recorded', 'simulated'], d['numbers']), '',
                      f"Both sides were measured in the same way: one screen, and {100 * d['miss']:.0f} % of the simulated monsters are hidden as a reader misses them.",
                      'The two sides are equal at the start only. This is one run with one seed, not a forecast of the hunt.'])


def seconds(t: str) -> float:
    """``12:30`` or ``1:02:30`` -> seconds."""
    if not re.fullmatch(r'(\d+:)?\d+:[0-5]\d', t):
        raise argparse.ArgumentTypeError(f'{t!r} is not a time of the hunt (use 12:30 or 1:02:30)')
    return float(sum(int(v) * 60 ** k for k, v in enumerate(reversed(t.split(':')))))


def arguments(a: argparse.ArgumentParser) -> None:
    """The arguments that make a scenario from a hunt: the same as in from-reading."""
    add = a.add_argument
    add('hunt', help='output of tibia-vod run (a file with JSON lines), or a hunt folder of tibia-vod tables')
    add('--screen', metavar='NAME', help='a folder with more than one screen: whose screen is the main one (default: the one with the most pictures)')
    add('--leader', metavar='NAME', help='the player who walks in front (default: the knight, or the one who gets most of the heals)')
    add('--role', action='append', default=[], type=fr._pair(False), metavar='NAME=ROLE', help='vocation of a player whose spells were not read; none leaves him out')
    add('--health', action='append', default=[], type=fr._pair(True), metavar='SPECIES=NUMBER', help='health of a monster')
    add('--miss', type=float, default=fr.MISS, help=f'share of the monsters that the reader did not find (default {fr.MISS:g}, 1080p; 0.7 for 720p)')
    add('--no-fit', dest='fit', action='store_false', help='do not adjust the number of monsters and the leader to the boxes of the hunt: faster, less alike')
    add('-j', type=int, default=2, help='processes (default 2)')


def main(argv: list[str] | None = None) -> int:
    a = argparse.ArgumentParser('hunt-sim reproduce', description='One page with the 2D board: the recorded hunt, and a simulated one that begins with the same picture and goes on alone.')
    arguments(a)
    add = a.add_argument
    add('--from', dest='start', type=seconds, metavar='MM:SS', help='instant of the hunt where both begin (default: the beginning of the way or lap that gave the route, else of the hunt)')
    add('--minutes', type=float, default=10., help='length (default 10)')
    add('--seed', type=int, default=1)
    add('--scenario', metavar='FILE', help='a scenario that from-reading made from this hunt before, perhaps changed: nothing is adjusted again')
    add('--set', dest='sets', action='append', default=[], metavar='PATH=VALUE', help='a change of the simulated hunt; the page then has a third board with it. More than one is allowed')
    add('--minimap', default='auto', metavar='FOLDER', help='folder of the minimap of the game client (default: the one of the installed client; none: floor only where somebody was seen)')
    add('-o', '--output', default='reproduce.html', help='page (default reproduce.html)')
    add('--json', action='store_true', help='print the numbers as JSON')
    q = a.parse_args(argv)
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, 'reconfigure'):
            f.reconfigure(encoding='utf-8', errors='replace')
    low_priority()
    say = (lambda t: print(f'\r{t}   ', end='', file=sys.stderr, flush=True)) if sys.stderr.isatty() else None
    try:
        out = Path(q.output)
        if not out.parent.is_dir():
            raise ValueError(f'there is no folder {out.parent}')
        with opened(q.hunt) as folder:
            r = hunt_data.load(folder, q.screen)
            s, d, report = scenario_of(r, q.scenario, leader=q.leader, role=dict(q.role), health=dict(q.health), miss=q.miss, fit=q.fit, j=max(1, q.j), say=say)
            n = measured(r, s, d, report, q.start, q.minutes, q.seed)
            more = [('Com a mudança: ' + ', '.join(q.sets), changed(s, q.sets))] if q.sets else []
            page = boards(folder, r, s, d, report, more, start=q.start, minutes=q.minutes, seed=q.seed, minimap=None if q.minimap == 'none' else q.minimap)
        page['numeros'] = for_page(n, report['me'])
        size = replay.write(page, out)
        if say:
            print('\r' + ' ' * 60 + '\r', end='', file=sys.stderr)
        print(json.dumps({k: n[k] for k in ('from', 'start', 'seconds', 'seed', 'said', 'holes_pct', 'values', 'notes')}, indent=1) if q.json else
              f'{text(n)}\n\n{out}: {size / 1e6:.1f} MB, open it in a browser')
    except (ValueError, OSError, RuntimeError) as e:
        print(f'hunt-sim reproduce: {e}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
