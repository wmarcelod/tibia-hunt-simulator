"""Write an invented hunt as a hunt folder: hunt.json and the nine tables of tibia-vod tables, as CSV.  The names of the columns are those of format 1.0.0."""
import csv
import json
from pathlib import Path

COLUMNS = {
    'sources': 'source kind viewer t0_ms t1_ms step_ms offset_ms offset_err_ms delay_ms made_by',
    'people': 'entity person role level party own_source',
    'entities': 'entity kind species id_scope',
    'frames': 'frame source t_ms client view x y z place place_err segment',
    'positions': 'frame source t_ms entity x y z dx dy hp_pct facing obs conf known_ms',
    'vitals': 't_ms source entity hp hp_max hp_pct mana mana_max mana_pct via conf known_ms',
    'events': 'event kind t_ms lo_ms hi_ms known_ms source actor name group target value x y origin conf detail',
    'counters': 't_ms source panel name entity value text conf known_ms',
    'coverage': 'entity channel source t0_ms t1_ms state miss known_ms'}
ROLES = 'knight', 'paladin', 'druid', 'sorcerer', 'monk'


def person(name: str) -> str:
    """``Sim Druid`` -> ``druid-1``."""
    return name.split()[-1].lower() + '-1'


def write(folder: Path, *screens: list[dict], place: str = 'map', segment=lambda t: 0, about: dict | None = None, **more: list[dict]) -> Path:
    """``screens``: the records of each screen, as export.records gives them; the first one is source 1.  ``place``: map, or local for own steps only,
    counted from the start of each ``segment`` (time -> number).  ``more``: rows for a table that no picture gives, such as events of a log."""
    T: dict[str, list[dict]] = {k: [] for k in COLUMNS}
    layout = next(q for q in screens[0] if q['type'] == 'layout')
    number = {n: i + 1 for i, n in enumerate(layout['players'])}
    kinds: dict[int, str] = {}
    frame = 0
    for s, rows in enumerate(screens, 1):
        me = next(q for q in rows if q['type'] == 'layout')['me']
        t = [round(1000 * q['t']) for q in rows if q['type'] == 'frame']
        T['sources'].append({'source': s, 'kind': 'video', 'viewer': number[me], 't0_ms': t[0], 't1_ms': t[-1], 'step_ms': 500, 'offset_ms': 0, 'offset_err_ms': 0,
                             'made_by': 'test'})
        zero: dict[int, tuple[int, int]] = {}
        for q in rows:
            ms = round(1000 * q['t'])
            if q['type'] == 'frame':
                frame += 1
                x, y, k = q['position']['x'], q['position']['y'], segment(q['t'])
                a, b = zero.setdefault(k, (x, y) if place == 'local' else (0, 0))
                at = {'x': x - a, 'y': y - b, 'z': '' if place == 'local' else q['position']['z']}
                T['frames'].append(at | {'frame': frame, 'source': s, 't_ms': ms, 'client': 1, 'view': 1, 'place': place, 'place_err': 0, 'segment': k})
                for c in q['creatures']:
                    e = number[c['name']] if c['kind'] == 'player' else 1000 + c['id']
                    if e >= 1000:
                        kinds[e] = c['name']
                    T['positions'].append({'frame': frame, 'source': s, 't_ms': ms, 'entity': e, 'x': at['x'] + c['x'], 'y': at['y'] + c['y'], 'z': at['z'],
                                           'dx': c['x'], 'dy': c['y'], 'hp_pct': c['hp'], 'obs': 'seen', 'conf': c['conf'], 'known_ms': ms})
                own = q.get('self') or {}
                if own:
                    T['vitals'].append({'t_ms': ms, 'source': s, 'entity': number[me], 'via': 'own_bar', 'conf': .99, 'known_ms': ms} |
                                       {k: own[k] for k in ('hp', 'hp_max', 'hp_pct', 'mana', 'mana_max', 'mana_pct')})
                T['vitals'] += [{'t_ms': ms, 'source': s, 'entity': number[p['name']], 'hp_pct': p['hp'], 'mana_pct': p['mana'], 'via': 'party_list', 'conf': .99,
                                 'known_ms': ms} for p in q.get('party_list', ())]
            elif q['type'] == 'cast':
                words, _, whom = q['spell'].partition(' "')
                T['events'].append({'kind': 'cast', 't_ms': ms, 'lo_ms': ms - 500, 'hi_ms': ms, 'known_ms': ms, 'source': s, 'actor': number[q['who']], 'name': words,
                                    'target': number.get(whom.rstrip('"'), ''), 'origin': 'observed', 'conf': .99})
    T['people'] = [{'entity': e, 'person': person(n), 'role': r if (r := person(n)[:-2]) in ROLES else '', 'party': 1} for n, e in number.items()]
    T['entities'] = [{'entity': e, 'kind': 'person', 'id_scope': 'creature'} for e in number.values()]
    T['entities'] += [{'entity': e, 'kind': 'monster', 'species': n, 'id_scope': 'track'} for e, n in kinds.items()]
    for k, rows in more.items():
        T[k] += rows
    folder.mkdir(parents=True, exist_ok=True)
    for k, columns in COLUMNS.items():
        with open(folder / f'{k}.csv', 'w', encoding='utf-8', newline='') as f:
            W = csv.DictWriter(f, columns.split(), restval='', lineterminator='\n')
            W.writeheader()
            W.writerows(T[k])
    (folder / 'hunt.json').write_text(json.dumps({'format': 'hunt-tables', 'version': '1.0.0', 'hunt': 'invented'} | (about or {})), 'utf-8')
    return folder
