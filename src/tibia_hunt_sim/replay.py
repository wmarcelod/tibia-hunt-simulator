"""The simulated hunt on the 2D board of ``hunt2d``: the page of the recorded hunt, and on its map when there is a recording.

A page can hold several hunts (``versoes``): the recorded one, the simulated one and changes of it.  The reader switches between them at the same instant."""
from __future__ import annotations

import json
from bisect import bisect_left
from html import escape
from pathlib import Path

import hunt2d
from hunt2d import replay as board

from .engine import Result
from .spells import spells

FPS = 5
DPS_S = 10.                                                          # the damage per second of the panel is the mean of so many seconds
COLOURS = {'fire': 'fogo', 'ice': 'gelo', 'energy': 'energia', 'earth': 'terra', 'holy': 'sagrado', 'death': 'morte', 'physical': 'fisico'}


def ground(rows: list[str]) -> dict:
    """The map of a scenario as a map of the board.  It has no place in the world of the game."""
    import numpy as np
    floor = np.array([[c != '#' for c in l.ljust(max(map(len, rows)), '#')] for l in rows])
    return {'x0': 0, 'y0': 0, 'w': floor.shape[1], 'h': floor.shape[0], 'z': None, 'trecho': 0, 'paredes': True,
            'atrito': board.b64((floor * 150).astype(np.uint8)), 'explorado': board.b64(np.packbits(np.ones(floor.shape, bool)))}


def people(f: dict) -> list[dict]:
    """The players and kinds of monsters of a film as the board lists them."""
    out = []
    for i, p in enumerate(f['players']):
        short, colour = board.PAPEL.get(p['vocation'], (None, board.SEM_PAPEL[i % len(board.SEM_PAPEL)]))
        out.append({'id': p['name'], 'nome': p['name'], 'tipo': 'jogador', 'cor': colour, 'papel': short})
    return out + [{'id': f'monstro:{k}', 'nome': k, 'tipo': 'monstro', 'cor': board.cor_de(i)} for i, k in enumerate(f['species'])]


def film(r: Result, title: str = '', on: dict | None = None) -> dict:
    """The recording of a run as a replay (format 2).  ``on``: the recorded hunt it lies on, see ``reproduce.onto``: map, corner, list of people, names, start."""
    f = r.record
    if not f:
        raise ValueError(f'the run needs record={FPS}')
    on = on or {'map': ground(f['map']), 'dx': 0, 'dy': 0, 'people': people(f), 'names': {}, 'start': 0., 'me': None}
    E = [dict(e) for e in on['people']]
    number = {e['id']: i for i, e in enumerate(E)}
    who = [on['names'].get(p['name'], p['name']) for p in f['players']]
    for e in people(f):                                              # somebody or something that the recorded part does not show
        n = on['names'].get(e['id'], e['id'])
        if n not in number:
            number[n] = len(E)
            E.append(e | {'id': n, 'nome': on['names'].get(e['nome'], e['nome'])})
    P, K = [number[n] for n in who], [number[f'monstro:{k}'] for k in f['species']]
    E[P[[p['name'] for p in f['players']].index(f.get('leader_name', f['players'][0]['name']))]]['lider'] = True
    w, h, dx, dy = on['map']['w'], on['map']['h'], on['dx'], on['dy']
    inside = lambda x, y: 0 <= x + dx < w and 0 <= y + dy < h
    full = [p['hp_max'] for p in f['players']]
    Q, T, last, back = [], [q['t'] for q in f['frames']], -9., 0
    for q in f['frames']:
        e = [[P[i], x + dx, y + dy, round(100 * hp / full[i], 1)] for i, (x, y, hp, _) in enumerate(q['players']) if inside(x, y)]
        e += [[K[m[4]], m[1] + dx, m[2] + dy, m[3]] for m in q['monsters'] if inside(m[1], m[2])]
        o = {'t': round(on['start'] + q['t'], 2), 'e': e}
        if q['t'] - last >= 1:
            last = q['t']
            while T[back] < q['t'] - DPS_S:
                back += 1
            s, b = q['t'] - T[back], f['frames'][back]
            o['p'] = {'vida': {}} | ({'dps': {n: round((v - u) / s) for n, u, v in zip(who, b['damage'], q['damage'])}} if s >= 2 else {})
        Q.append(o)
    names, S = {p['name']: i for i, p in enumerate(f['players'])}, spells()
    for c in f['casts']:
        k = min(bisect_left(T, c['t']), len(T) - 1)
        i, fx = names.get(c['who']), Q[k].setdefault('fx', [])
        at = lambda j: [f['frames'][k]['players'][j][0] + dx, f['frames'][k]['players'][j][1] + dy]
        if c['kind'] in ('attack', 'burst', 'monster area'):
            if tiles := [[x + dx, y + dy] for x, y in c['tiles'] if inside(x, y)]:
                fx.append({'tipo': 'area', 'cor': 'monstro' if i is None else COLOURS.get(S[c['spell']].type, 'fisico'), 'dur': .7, 'sqm': tiles})
        if c['kind'] in ('attack', 'healing') and i is not None:
            de = at(i)
            text = next((q for q in fx if q['tipo'] == 'texto' and q['de'] == de), None)
            if text:
                text['texto'] += ' + ' + c['spell']
            else:
                fx.append({'tipo': 'texto', 'de': de, 'texto': c['spell'], 'cor': 'texto', 'dur': .8})
            if c['kind'] == 'healing' and c['targets'] in names and c['targets'] != c['who']:
                fx.append({'tipo': 'linha', 'de': de, 'para': at(names[c['targets']]), 'cor': 'cura', 'dur': .6})
        if not fx:
            del Q[k]['fx']
    return {'versao': 2, 'titulo': title or f'{r.scenario} (simulada)', 'hz': f['fps'], 'fontes': {'dono': on['me'] or who[0], 'vistas': [f'simulação, semente {r.seed}']},
            'mapas': [on['map']], 'entidades': E, 'quadros': Q, 'marcas': [], 'anotacoes': []}


def page(what: dict) -> str:
    """The page as text.  ``what``: a replay, or {'titulo', 'versoes': [{'nome', 'replay'}, ...], 'hipoteses', 'numeros'}."""
    html = Path(hunt2d.__file__).with_name('pagina.html').read_text('utf-8')
    data = json.dumps(what, separators=(',', ':'), ensure_ascii=False, allow_nan=False).replace('</', '<\\/')
    return html.replace('{{TITULO}}', escape(what['titulo']), 1).replace('/*REPLAY*/null', data, 1)


def write(what: dict, path: str | Path) -> int:
    """Write the page; -> its size in bytes."""
    b = page(what).encode('utf-8')
    Path(path).write_bytes(b)
    return len(b)
