"""Write a simulated hunt as if one of the players had recorded his screen, in the format of tibia-vod-reader (JSON Lines, format 2).

So one analysis (``tibia-vod analyse``) measures a video and a simulation, and the true numbers of the simulation show how good the analysis is.
Only what a screen shows is written: creatures and spell texts within 7 x 5 tiles, the party list, own health and mana, own potions."""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator

from . import __version__
from .engine import Result
from .rng import stream

VIEW_X, VIEW_Y = 7, 5
FPS = 2
BLOCK = 3.                                                           # a missed monster is missed for this many seconds, as a hidden label is
GROUP_S = {'attack': 2., 'healing': 1.}
MONSTER_ID = 100                                                     # numbers below belong to the players


def shown(name: str) -> str:
    """``druid`` -> ``Sim Druid``: a name that nobody takes for a real character."""
    return 'Sim ' + name.title()


def records(r: Result, seen_by: str, miss: float = 0.) -> Iterator[dict]:
    """All records of the file.  ``r`` must be recorded with ``FPS`` pictures per second; ``miss``: share of the monsters that the reader does not find."""
    film = r.record
    if not film or film['fps'] != FPS:
        raise ValueError(f'the run needs record={FPS}')
    names = [p['name'] for p in film['players']]
    if seen_by not in names:
        raise ValueError(f"there is no player {seen_by!r}. There are: {', '.join(names)}")
    if not 0 <= miss < 1:
        raise ValueError('miss is a share from 0 to below 1')
    me, count, F = names.index(seen_by), Counter(), film['frames']
    end = F[-1]['t'] if F else 0.
    yield {'type': 'meta', 't': 0., 'format': 2, 'version': f'tibia-hunt-simulator {__version__}', 'fps': FPS, 'start': 0., 'end': end,
           'video': {'name': f'simulated: {r.scenario}, seed {r.seed}', 'width': 1920, 'height': 1080, 'fps': FPS}, 'simulated': True, 'miss': miss}
    yield {'type': 'layout', 't': 0., 'end': end, 'me': shown(seen_by), 'players': [shown(n) for n in names], 'monsters': film['species'], 'scale': [1., 1.],
           'blur': 0., 'available': {'game_window': True, 'minimap': True, 'hp': True, 'mana': True, 'cooldowns': True, 'party_list': len(names) > 1}}
    casts, k, first, until = film['casts'], 0, None, dict.fromkeys(GROUP_S, -1.)
    missed: dict[tuple[int, int], bool] = {}

    def lost(m: int, t: float) -> bool:
        b = m, int(t / BLOCK)
        if b not in missed:
            missed[b] = stream(r.seed, 'miss', *b).random() < miss
        return missed[b]
    for i, f in enumerate(F):
        t, P = f['t'], f['players']
        while k < len(casts) and casts[k]['t'] <= t:                 # what happened since the last picture
            if q := _event(casts[k], names, seen_by, F[max(0, i - 1)]['players'][me]):
                count[q['type']] += 1
                yield q | {'t': t}                                   # a reader sees the text in this picture, not at the moment of the cast
            if casts[k]['who'] == seen_by and casts[k]['kind'] in until:
                until[casts[k]['kind']] = casts[k]['t'] + GROUP_S[casts[k]['kind']]
            k += 1
        x, y, hp, mana = P[me]
        first = first or (x, y)
        own = film['players'][me]
        C = [{'id': n + 1, 'name': shown(names[n]), 'kind': 'player', 'x': q[0] - x, 'y': q[1] - y, 'hp': _pct(q[2], film['players'][n]['hp_max']), 'conf': .99}
             for n, q in enumerate(P) if _in_view(q[0] - x, q[1] - y)]
        C += [{'id': MONSTER_ID + m[0], 'name': film['species'][m[4]], 'kind': 'monster', 'x': m[1] - x, 'y': m[2] - y, 'hp': m[3], 'conf': .99}
              for m in f['monsters'] if _in_view(m[1] - x, m[2] - y) and not (miss and lost(m[0], t))]
        q = {'type': 'frame', 't': t,
             'self': {'hp': hp, 'hp_max': own['hp_max'], 'hp_pct': _pct(hp, own['hp_max']), 'mana': mana, 'mana_max': own['mana_max'],
                      'mana_pct': _pct(mana, own['mana_max']), 'conf': .99},
             'position': {'x': x, 'y': y, 'z': 7, 'conf': .99, 'error': 1}, 'track': {'x': x - first[0], 'y': y - first[1]}, 'creatures': C,
             'groups': [g for g, u in until.items() if u > t]}
        if i % FPS == 0 and len(names) > 1:
            q['party_list'] = [{'name': shown(names[n]), 'hp': _pct(o[2], film['players'][n]['hp_max']), 'mana': _pct(o[3], film['players'][n]['mana_max']), 'conf': .99}
                               for n, o in enumerate(P) if n != me]
        count['frame'] += 1
        yield q
    yield {'type': 'summary', 't': end, 'records': dict(count), 'seconds': 0., 'speed': 0.}


def _in_view(dx: int, dy: int) -> bool:
    return abs(dx) <= VIEW_X and abs(dy) <= VIEW_Y


def _pct(v: float, most: float) -> float:
    return round(100 * v / most, 1) if most else 0.


def _event(c: dict, names: list[str], seen_by: str, me: list) -> dict | None:
    """The record of one cast of the film: a spell text if its speaker is on the screen, or the message of an own potion."""
    if c['kind'] == 'potion':
        return {'type': 'use', 't': c['t'], 'item': c['spell'], 'left': None, 'count': 1, 'conf': .99} if c['who'] == seen_by else None
    if c['kind'] not in GROUP_S or c['who'] not in names:            # basic attacks, explosions and monsters have no text
        return None
    dx, dy = (0, 0) if c['who'] == seen_by else (c['x'] - me[0], c['y'] - me[1])
    if not _in_view(dx, dy):
        return None
    aimed = c['kind'] == 'healing' and c['targets'] != c['who'] and c['targets'] in names
    return {'type': 'cast', 't': c['t'], 'who': shown(c['who']), 'spell': c['spell'] + (f' "{shown(c["targets"])}"' if aimed else ''), 'x': dx, 'y': dy, 'seen': 6, 'conf': .99}


def write(r: Result, path: str, seen_by: str, miss: float = 0.) -> dict[str, int]:
    """Write the file; -> number of records of each type."""
    n: Counter = Counter()
    rows = list(records(r, seen_by, miss))                           # all wrong inputs are found before a file is made
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        for q in rows:
            n[q['type']] += 1
            f.write(json.dumps(q, ensure_ascii=False, separators=(',', ':')) + '\n')
    return dict(n)
