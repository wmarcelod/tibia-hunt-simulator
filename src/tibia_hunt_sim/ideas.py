"""``hunt-sim ideas``: change one thing at a time in a recorded hunt, play every variant from many starts, and list what helped.

1. The recorded hunt becomes a scenario (``from-reading --fit``).
2. Every idea is played on the same seeds as the hunt of today.
3. The best ideas, and all of them together, are played again on NEW seeds: the best of many always had some luck in the first round.
4. They are played once more in four other worlds (monsters come back sooner or later, have more or less health), because a video does not show these
   values.  An idea that only helps in some of them depends on something nobody measured.

The page shows the recorded hunt, the simulated one and the best ideas on the same 2D board, all from the same instant."""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from . import from_reading as fr, hunt_data, replay, reproduce as rp
from .engine import run
from .experiment import _must_work, changed, low_priority, rows, run_all
from .scenario import ScenarioError, check, load
from .spells import shapes, spells

MAIN, TAKEN, ZERO = 'kills_per_h', 'damage_taken_per_h', 'zero_health_per_h'
WORLDS = {'monstros voltam em 70 % do tempo': 'monsters.respawn_s*=0.7', 'monstros voltam em 140 % do tempo': 'monsters.respawn_s*=1.4',
          'monstros com 15 % menos vida': 'species.*.hp*=0.85', 'monstros com 15 % mais vida': 'species.*.hp*=1.15'}
AREA = 5                                                             # a spell that can hit so many tiles is an area spell
FASTER_S = .1
MORE_PAIN = 5.                                                       # % more damage taken: the simulated party pays for the kills with its health
LEAST = .1                                                           # % : below this a gain is of no use, however sure it is


@dataclass
class Idea:
    key: str
    text: str
    sets: list[str]
    kind: str                                                        # habit | leader | route | gear | own


def comma(v: float, n: int = 1) -> str:
    return f'{v:.{n}f}'.rstrip('0').rstrip('.').replace('.', ',') if n else f'{v:.0f}'


def ideas(s: dict, m: dict[str, float], boxes: dict[str, float]) -> list[Idea]:
    """The list for this party.  ``s`` is complete (scenario.check).  ``m``: metrics of the hunt of today; ``boxes``: kills per second of each box with the way to it."""
    out: list[Idea] = []
    add = lambda *a: out.append(Idea(*a))
    plain = lambda k: {n: v for n, v in s[k].items() if n != 'help'}
    S, L = spells(plain('spells'), shapes(plain('shapes'))), s['leader']['who']
    for n, p in s['players'].items():
        if n == 'help':
            continue
        A = p['attack']
        d = p['delay']['median_s']
        if A and d > FASTER_S + .03:
            add(f'{n}.delay', f'{n}: ataque sai {comma(FASTER_S)} s depois de liberar (hoje {comma(d, 2)} s)', [f'players.{n}.delay.median_s={FASTER_S}'], 'habit')
        wide = [i for i, a in enumerate(A) if S[a['spell']].shape and reach(S[a['spell']].shape) >= AREA]
        far = [i for i in wide if (A[i].get('aim') or S[A[i]['spell']].aim) in ('target', 'leader') and S[A[i]['spell']].shape.kind == 'circle' and S[A[i]['spell']].range]
        if far:
            add(f'{n}.aim', f'{n}: mira no monstro com mais monstros em volta', [f'players.{n}.attack[{i}].aim=best' for i in far], 'habit')
        for by, word in ((2, '2 monstros a mais'), (-2, '2 monstros a menos')):
            if q := [i for i in wide if A[i]['min_targets'] + by >= 1]:
                add(f'{n}.min{by:+d}', f'{n}: magia de área só com {word} que hoje' if by > 0 else f'{n}: magia de área já com {word} que hoje',
                    [f'players.{n}.attack[{i}].min_targets={A[i]["min_targets"] + by}' for i in q], 'habit')
        worth = [m.get(f'{n}.{a["spell"]}.damage_per_cast') for a in A]
        if len(A) > 1 and sum(w is not None for w in worth) > 1:
            order = sorted(range(len(A)), key=lambda i: -(worth[i] or 0.))
            if order != list(range(len(A))):
                add(f'{n}.order', f'{n}: magias na ordem do dano que deram: ' + ', '.join(A[i]['spell'] for i in order[:3]), [f'players.{n}.attack={json.dumps([A[i] for i in order])}'], 'habit')
        if n != L:
            k = p['follow']['distance']
            for by, word in ((-1, 'mais perto'), (1, 'mais longe')):
                if 1 <= k + by <= 6:
                    add(f'{n}.stand{by:+d}', f'{n}: fica 1 tile {word} do líder na box ({k + by} em vez de {k})', [f'players.{n}.follow.distance={k + by}'], 'habit')
        if A:
            add(f'{n}.gear', f'{n}: 10 % mais dano (equipamento, charm, roda)', [f'players.{n}.damage*=1.1'], 'gear')
    if s['leader']['leave']['rule'] == 'by_health':
        add('leave+', f'{L}: sai da box antes, com mais monstros feridos', ['leader.leave.rate*=1.6', 'leader.leave.min_s*=0.8'], 'leader')
        add('leave-', f'{L}: fica na box até limpar mais', ['leader.leave.rate*=0.6'], 'leader')
    if s['leader']['wait']['max_s']:
        add('wait', f'{L}: não espera quem ficou para trás', ['leader.wait.max_s=0'], 'leader')
    R = s['route']
    if len(R) > 3:
        for b in sorted(boxes, key=boxes.get)[:2]:
            if (q := [x for x in R if x != b]) and len(q) > 2:
                add(f'skip.{b}', f'rota: pula a box {b}, que rende menos mortes por segundo', [f'route={json.dumps(q)}'], 'route')
        add('back', 'rota: a mesma volta no sentido contrário', [f'route={json.dumps(R[::-1])}'], 'route')
    good = []
    for i in out:
        try:
            check(changed(s, i.sets))
            good.append(i)
        except (ScenarioError, ValueError):                          # a value outside its range: no idea for this hunt
            pass
    return good


def own(text: str) -> Idea:
    """An idea of the reader: ``what it is: path=value; path*=value``."""
    name, _, sets = text.partition(':')
    S = [q.strip() for q in sets.split(';') if q.strip()]
    if not name.strip() or not S or not all('=' in q for q in S):
        raise argparse.ArgumentTypeError(f"{text!r}: write it as 'what it is: path=value; path*=value', for example 'druid atrás: players.druid.follow.distance=5'")
    return Idea(f'own.{name.strip()}', name.strip(), S, 'own')


def reach(shape) -> int:
    """How many monsters the shape can hit at most."""
    return shape.count if shape.kind == 'chain' else len(shape.tiles[0])


def hurts(taken: dict | None) -> bool:
    """The party surely takes more damage, and not only a little."""
    return bool(taken and taken['low'] is not None and taken['low'] > 0 and (taken['pct'] or 0) > MORE_PAIN)


def together(found: list[tuple[Idea, dict, dict | None]]) -> Idea | None:
    """All ideas that surely helped and do not hurt, the best first; two that move the same value do not fit together."""
    taken, sets, names = set(), [], []
    for i, r, pain in found:
        paths = {q.split('=')[0].rstrip('*+').split('[')[0] for q in i.sets}
        if i.kind != 'gear' and r['low'] is not None and r['low'] > 0 and not hurts(pain) and not paths & taken:
            taken |= paths
            sets += i.sets
            names.append(i.text.split(' (')[0])
    return Idea('all', f'as {len(names)} melhores juntas: ' + '; '.join(names), sets, 'habit') if len(names) > 1 else None


def study(s: dict, *, minutes: float = 30., seeds: int = 8, proof: int = 12, keep: int = 6, j: int = 2, mine: list[Idea] | None = None, ready: bool = True,
          say: Callable[[str], None] | None = None) -> dict:
    """-> {'rows': one dict for each idea, best first; ...}.  ``s`` has no block ``start``.  ``mine``: ideas of the reader; ``ready``: also the list of this module."""
    tell = say or (lambda t: None)
    s = check(s)                                                      # with all defaults written out
    first = [run(s, k, minutes) for k in (1, 2)]
    m = {k: sum(r.metrics[k] for r in first) / 2 for k in first[0].metrics if k in first[1].metrics}
    C = [c for r in first for c in r.cycles]
    boxes = {b: sum(c['kills'] for c in C if c['box'] == b) / sum(c['cycle_s'] for c in C if c['box'] == b) for b in {c['box'] for c in C}}
    I = [*(mine or []), *(ideas(s, m, boxes) if ready else [])]
    if not I:
        raise ValueError('there is no idea to try: give one with --idea')
    W = {i.key: changed(s, i.sets) for i in I}
    R = run_all(run, {'base': s, **W}, range(1, seeds + 1), minutes, j, lambda t: tell(f'1/3 {len(I)} hipóteses: {t}'))
    _must_work('the hunt of today', R['base'])
    one = lambda A, B, k: rows(A, B, [k])[0] if any(k in r.get('metrics', {}) for r in A.values()) else None
    first_ = {i.key: one(R['base'], R[i.key], MAIN) for i in I}
    I.sort(key=lambda i: -(first_[i.key]['diff'] or 0.))
    best = [i for i in I if i.kind != 'gear' and (first_[i.key]['diff'] or 0) > 0][:keep]
    if all_ := together([(i, first_[i.key], one(R['base'], R[i.key], TAKEN)) for i in best]):
        best.append(all_)
        W['all'] = changed(s, all_.sets)
        I.insert(0, all_)
    P, there = {}, {i.key: {} for i in best}
    if best:
        arms = {'base': s, **{i.key: W[i.key] for i in best}}
        P = run_all(run, arms, range(1001, 1001 + proof), minutes, j, lambda t: tell(f'2/3 confirmação em sementes novas: {t}'))
        X = {(w, k): changed(a, q) for w, q in WORLDS.items() for k, a in arms.items()}
        Q = run_all(run, X, range(2001, 2001 + max(4, proof // 2)), minutes, j, lambda t: tell(f'3/3 outros mundos: {t}'))
        for i in best:
            there[i.key] = {w: one(Q[w, 'base'], Q[w, i.key], MAIN) for w in WORLDS}
    out = []
    for i in I:
        again = i in best
        A, B = (P['base'], P[i.key]) if again else (R['base'], R[i.key])
        r, t, z = one(A, B, MAIN), one(A, B, TAKEN), one(A, B, ZERO)
        worlds = there.get(i.key) or {}
        sure = r['low'] is not None and r['low'] > 0 and (r['pct'] or 0) >= LEAST
        v = 'equipamento' if i.kind == 'gear' else 'piora' if r['high'] is not None and r['high'] < 0 else 'sem efeito claro' if not again or not sure else \
            'arriscada' if hurts(t) else 'confirmada' if all((q['diff'] or 0) > 0 for q in worlds.values()) else 'depende'
        out.append({'key': i.key, 'text': i.text, 'kind': i.kind, 'sets': i.sets, 'verdict': v, 'new_seeds': again, 'kills': r, 'taken': t, 'zero': z,
                    'worlds': {w: q['pct'] for w, q in worlds.items()}})
    rank = {'confirmada': 0, 'depende': 1, 'arriscada': 2, 'sem efeito claro': 3, 'piora': 4, 'equipamento': 5}
    out.sort(key=lambda r: (rank[r['verdict']], -(r['kills']['pct'] or 0)))
    return {'rows': out, 'base': m, 'boxes': boxes, 'minutes': minutes, 'seeds': seeds, 'proof': proof if best else 0,
            'scenarios': {k: W[k] for k in W}, 'runs': (len(I) + 1) * seeds + (len(best) + 1) * (proof + 4 * max(4, proof // 2)) * bool(best)}


SHOWN = {'lap_s': 'volta, s', 'boxes_per_lap': 'boxes por volta', 'box_s': 'tempo na box, s', 'box_monsters': 'monstros na box', 'monsters_per_lap': 'monstros por volta',
         'monsters_per_h': 'monstros por hora', 'attack_s': 'entre dois ataques de quem gravou, s'}


TRUE = {'kills_per_h': ('kills_per_h', 'mortes por hora'), 'taken_per_h': ('damage_taken_per_h', 'dano recebido por hora, milhões')}


def trust(s: dict, report: dict, j: int = 2) -> list[list]:
    """[what, recorded, simulated, difference in %] of the hunt of today: how far the simulation is from the video."""
    if not report.get('simulated'):                                  # a scenario made before: from-reading did not play it now
        lap = report['reading']['lap_s'][0] or fr.NO_LAP_S
        R = run_all(partial(fr.eye, me=report['me'], miss=report['miss']), {'s': s}, range(101, 104), min(40., max(10., 3.5 * lap / 60)), j)['s']
        _must_work('the hunt of today', R)
        Q = [r['metrics'] for r in R.values()]
        report['simulated'] = {k: (sum(q[k] for q in Q) / len(Q) if all(k in q for q in Q) else None, None) for k in SHOWN}
        report['simulated_true'] = {k: sum(q[f'true.{k}'] for q in Q) / len(Q) for k, _ in TRUE.values()}
    out, H = [], report.get('truth', {})
    for k, (name, t) in TRUE.items():
        if H.get(k):
            a, b, by = H[k], report['simulated_true'][name], 1e6 if k == 'taken_per_h' else 1
            out.append([t, round(a / by, 1), round(b / by, 1), round(100 * (b / a - 1))])
    for k, t in SHOWN.items():
        if 'kills_per_h' in H and k.startswith('monsters_per'):      # a reader counts a monster again that it lost
            continue
        a, b = report['reading'].get(k, (None, 0))[0], (report.get('simulated') or {}).get(k, (None, None))[0]
        if a and b is not None:
            out.append([t, round(a, 1), round(b, 1), round(100 * (b / a - 1))])
    return out


def text(d: dict, t: list[list]) -> str:
    """What the command prints."""
    pct = lambda r, n=1: '-' if not r or r['pct'] is None else f'{r["pct"]:+.{n}f} %'.replace('.', ',')
    span = lambda r: '' if r['pct_low'] is None else f' ({r["pct_low"]:+.1f} a {r["pct_high"]:+.1f})'.replace('.', ',')
    L = ['Gravada x simulada (a hunt de hoje):', *(f'  {a}: {comma(b)} x {comma(c)} ({e:+d} %)' for a, b, c, e in t), '',
         f'{"mortes/h":>22}  {"dano recebido":>13}  veredito           hipótese']
    for r in d['rows']:
        L.append(f"{pct(r['kills']) + span(r['kills']):>22}  {pct(r['taken']):>13}  {r['verdict']:<17}  {r['text']}")
    return '\n'.join(L + ['', f"{d['runs']} hunts simuladas de {d['minutes']:g} min. Isto é uma simulação: serve para escolher o que testar no jogo, não prova o ganho."])


def main(argv: list[str] | None = None) -> int:
    a = argparse.ArgumentParser('hunt-sim ideas', description='Change one thing at a time in a recorded hunt, list what helped, and show the best ideas on the 2D board.')
    rp.arguments(a)
    a.set_defaults(j=max(2, (os.cpu_count() or 4) // 2))
    add = a.add_argument
    add('--scenario', metavar='FILE', help='a scenario that from-reading made from this hunt before: nothing is adjusted again')
    add('--from', dest='start', type=rp.seconds, metavar='MM:SS', help='instant of the hunt where the boards begin')
    add('--show', type=float, default=5., metavar='MINUTES', help='length of the boards (default 5)')
    add('--boards', type=int, default=4, help='how many ideas are shown on the board (default 4)')
    add('--idea', type=own, action='append', default=[], metavar="'TEXT: PATH=VALUE; ...'", help='an idea of yours. More than one is allowed; the names of the values are in docs/motor/SCENARIOS.md')
    add('--only-mine', dest='ready', action='store_false', help='only the ideas given with --idea, not the ready list')
    add('--minutes', type=float, default=30., help='length of every simulated hunt (default 30)')
    add('--seeds', type=int, default=8, help='runs of each idea in the first round (default 8)')
    add('--proof', type=int, default=12, help='runs on new seeds for the best ideas (default 12)')
    add('--minimap', default='auto', metavar='FOLDER', help='folder of the minimap of the game client (default: the one of the installed client)')
    add('-o', '--output', default='ideas.html', help='page (default ideas.html)')
    add('--json', metavar='FILE', help='write all numbers too')
    q = a.parse_args(argv)
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, 'reconfigure'):
            f.reconfigure(encoding='utf-8', errors='replace')
    low_priority()
    say = (lambda t: print(f'\r{t:<70}', end='', file=sys.stderr, flush=True)) if sys.stderr.isatty() else None
    try:
        if not Path(q.output).parent.is_dir():
            raise ValueError(f'there is no folder {Path(q.output).parent}')
        with rp.opened(q.hunt) as folder:
            r = hunt_data.load(folder, q.screen)
            s, d, report = rp.scenario_of(r, q.scenario, leader=q.leader, role=dict(q.role), health=dict(q.health), miss=q.miss, fit=q.fit, runs=3, j=max(1, q.j), say=say)
            D = study(s, minutes=q.minutes, seeds=q.seeds, proof=q.proof, j=max(1, q.j), mine=q.idea, ready=q.ready, say=say)
            shown = [x for x in D['rows'] if x['verdict'] in ('confirmada', 'depende')][:q.boards]
            more = [(x['text'], D['scenarios'][x['key']]) for x in shown]
            page = rp.boards(folder, r, s, d, report, more, start=q.start, minutes=q.show, minimap=None if q.minimap == 'none' else q.minimap)
        for i, x in enumerate(shown):
            x['board'] = i + 2                                       # after the recorded and the simulated hunt
        t = trust(s, report, max(1, q.j))
        page['numeros'] = t
        page['hipoteses'] = {'linhas': [{'texto': x['text'], 'veredito': x['verdict'], 'mortes': [x['kills'][k] for k in ('pct', 'pct_low', 'pct_high')], 'versao': x.get('board'),
                                         'dano': x['taken'] and x['taken']['pct'], 'mundos': [[w, v] for w, v in x['worlds'].items()]} for x in D['rows']],
                             'hunts': D['runs'], 'minutos': D['minutes']}
        size = replay.write(page, q.output)
        if q.json:
            Path(q.json).write_text(json.dumps({k: v for k, v in D.items() if k != 'scenarios'} | {'trust': t}, indent=1, ensure_ascii=False), 'utf-8')
        if say:
            print('\r' + ' ' * 70 + '\r', end='', file=sys.stderr)
        print(f'{text(D, t)}\n\n{q.output}: {size / 1e6:.1f} MB, open it in a browser')
    except (ValueError, OSError, RuntimeError) as e:
        print(f'hunt-sim ideas: {e}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
