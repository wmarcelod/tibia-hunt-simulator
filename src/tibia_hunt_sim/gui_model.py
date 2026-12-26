"""What the window knows without a window: the settings that a person can change, the command lines, and a result in plain words."""
from __future__ import annotations

import csv
import json
import os
import re
import shlex
from copy import deepcopy
from dataclasses import dataclass
from math import isfinite

from . import scenario as sc
from .experiment import number
from .gui_text import SAID, TEXT
from .stats import FEW

RULES = {'by_health': 'rate', 'by_count': 'count', 'by_time': 'seconds'}
ALL = 'all'                                                          # settings of the whole hunt, not of one player
AGAIN = 1001                                                         # first random world for a second look at a good result


# -- what can be changed -----------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Value:
    """One setting: where it is, what it is now, and what a person may write there."""
    key: str                                                         # of its texts: v_KEY and h_KEY
    path: str
    now: float | str
    kind: str = 'number'                                             # number | percent (100 = as it is) | word
    low: float = 0
    high: float = 1000
    step: float = 1
    whole: bool = False
    of: tuple = ()                                                   # values for its name
    about: tuple = ()                                                # values for its explanation
    hint: str = ''                                                   # another explanation than h_KEY

    def name(self, tr: dict) -> str:
        return tr[f'v_{self.key}'].format(*(tr.get(k, k) for k in self.of))

    def help(self, tr: dict) -> str:
        return tr[f'h_{self.hint or self.key}'].format(*(f'{v:g}' for v in self.about))

    def shown(self) -> str:
        return self.now if self.kind == 'word' else plain(100 if self.kind == 'percent' else self.now)

    def change(self, text: str) -> str | None:
        """What a person wrote -> a change for the command line, None when it is the value of now.  ValueError: (key of a message, its values)."""
        t = text.strip()
        if self.kind == 'word':
            return None if t == self.now else f'{self.path}={t}'
        try:
            v = float(t.replace(',', '.'))
            if not isfinite(v):
                raise ValueError
        except ValueError:
            raise ValueError('bad_number', self, t) from None
        if self.whole and v != int(v):
            raise ValueError('bad_whole', self, t)
        if not self.low <= v <= self.high:
            raise ValueError('bad_range', self, plain(self.low), plain(self.high))
        if self.kind == 'percent':
            return None if v == 100 else f'{self.path}*={plain(v / 100)}'
        return None if v == self.now else f'{self.path}={plain(v)}'


def plain(v: float) -> str:
    return f'{v:.10g}'


def dot(text: str, lang: str) -> str:
    """A number as people write it in this language -> with a decimal point.  1.000 is thousand in Portuguese, 1,000 is thousand in English; 0.125 never is."""
    t, (thousand, point) = text.strip(), ('.,' if lang == 'pt' else ',.')
    if re.fullmatch(rf'[+-]?[1-9]\d{{0,2}}(\{thousand}\d{{3}})+(\{point}\d*)?', t):
        t = t.replace(thousand, '')
    return t.replace(',', '.')


def values(s: dict, who: str = ALL, rule: str = '') -> list[Value]:
    """The settings that matter most, of the whole hunt or of one player.  ``rule``: how the leader leaves, when that was changed."""
    if who == ALL:
        room = sum(r.count('*') for r in s['map']['rows'])
        L = s['leader']['leave']
        rule = rule or L['rule']
        k = RULES[rule]
        about = {'rate': (), 'count': (L['tiles'], L['min_s'], L['max_s']), 'seconds': (L['min_s'], L['max_s'])}[k]
        return [Value('points', 'monsters.points', s['monsters']['points'], low=1, high=room, step=5, whole=True, about=(room,)),
                Value('hp', 'species.*.hp', 100, 'percent', 1, 1000, 10), Value('hits', 'monsters.damage', 100, 'percent', 0, 1000, 10),
                Value('respawn', 'monsters.respawn_s', s['monsters']['respawn_s'], high=100000, step=10),
                Value('damage', 'damage_factor', 100, 'percent', 0, 1000, 10),
                Value('wait', 'leader.wait.max_s', s['leader']['wait']['max_s'], high=600), Value('rule', 'leader.leave.rule', L['rule'], 'word'),
                Value(k, f'leader.leave.{k}', L[k], high=1000, step={'rate': .25, 'count': 1, 'seconds': 1}[k], whole=k == 'count', about=about)]
    p, at = s['players'][who], f'players.{who}'
    out = [] if who == s['leader']['who'] else [Value('distance', f'{at}.follow.distance', p['follow']['distance'], low=1, high=6, whole=True)]
    out += [Value('own', f'{at}.damage', 100, 'percent', 0, 1000, 10)]
    out += [Value('heal', f'{at}.heal[{i}].below', h['below'], high=101, step=5, of=(h['spell'], h['who']), about=(h['every_s'],), hint='rhythm' if h['every_s'] else '')
            for i, h in enumerate(p['heal'])]
    for i, q in enumerate(p['potions']):                             # health or mana below its limit is enough to drink it
        both = q['hp'] and q['mana']
        out += [Value(k, f'{at}.potions[{i}].{b}', q[b], high=101, step=5, of=(q['name'],), hint=f'{k}_both' if both else '')
                for k, a, b in (('potion', 'hp', 'hp_below'), ('potion_mana', 'mana', 'mana_below')) if q[a]]
    return out


def players(s: dict) -> list[str]:
    return [k for k in s['players'] if k != 'help']


class Changes:
    """Variant B: what a person wrote in the fields, without the window."""
    def __init__(self, s: dict):
        self.s = s
        self.text: dict[str, str] = {}                               # path -> what is written there
        self.attack = {p: deepcopy(s['players'][p]['attack']) for p in players(s)}
        self.other = ''

    def rule(self) -> str:
        return self.text.get('leader.leave.rule', '')

    def values(self) -> list[tuple[str, Value]]:
        return [(p, v) for p in (ALL, *players(self.s)) for v in values(self.s, p, self.rule())]

    def move(self, who: str, i: int, by: int) -> int:
        """Another place in the order of the attack spells; -> the new place."""
        A, j = self.attack[who], i + by
        if not 0 <= j < len(A):
            return i
        A[i], A[j] = A[j], A[i]
        return j

    def spells(self) -> list[tuple[str, int, dict, dict]]:
        """(player, line, as it was, as it is now) of every changed line."""
        return [(p, i, a, b) for p, A in self.attack.items() for i, (a, b) in enumerate(zip(self.s['players'][p]['attack'], A)) if a != b]

    def sets(self) -> list[str]:
        """The changes as ``--set`` takes them.  ValueError: (key of a message, its values)."""
        out = [c for _, v in self.values() if v.path in self.text and (c := v.change(self.text[v.path]))]
        out += [f'players.{p}.attack[{i}].{k}={json.dumps(v) if v is None else v}' for p, i, a, b in self.spells() for k, v in b.items() if v != a.get(k)]
        return out + [t.strip() for t in self.other.split(';') if t.strip()]

    def check(self) -> list[str]:
        """The changes, after the scenario was really changed with them."""
        c = self.sets()
        try:
            if sc.with_changes(self.s, c) == self.s and c:
                return []
        except ValueError as e:
            raise ValueError('bad_change', str(e)) if len(e.args) == 1 else e from None
        return c

    def words(self, tr: dict) -> list[str]:
        """One line for a person per change."""
        show = lambda v, t: tr.get(t, t) if v.kind == 'word' else plain(float(t.replace(',', '.'))).replace('.', tr['point'])      # the number that was understood
        who = lambda p: '' if p == ALL else f'{p}: '
        rule = lambda a: tr['c_rule'].format(a['spell'], a['min_targets'], tr[a['when']])
        out = [who(p) + tr['c_line'].format(v.name(tr), show(v, v.shown()), show(v, self.text[v.path])) for p, v in self.values()
               if v.path in self.text and v.change(self.text[v.path])]
        for p, i, a, b in self.spells():
            t = tr['c_spell'].format(p, i + 1, rule(a), rule(b))
            more = [(j, q) for j, q in enumerate(self.attack[p]) if j != i and q['spell'] == b['spell'] and q['when'] != 'never'] if a['spell'] == b['spell'] else []
            out.append(tr['c_twice'].format(t, more[0][0] + 1, rule(more[0][1])) if more else t)
        return out + [t.strip() for t in self.other.split(';') if t.strip()]


# -- the command line --------------------------------------------------------------------------------------------------------

def with_sets(sets: list[str]) -> list[str]:
    return [a for t in sets for a in ('--set', t)]


def compare_arguments(source: str, sets: list[str], runs: int, minutes: float, jobs: int, fresh: bool = False) -> list[str]:
    return ['compare', source, *with_sets(sets), '--seeds', f'{AGAIN}-{AGAIN + runs - 1}' if fresh else f'1-{runs}', '--minutes', plain(minutes), '-j', str(jobs)]


def replay_arguments(source: str, sets: list[str], world: int, minutes: float, page: str) -> list[str]:
    return ['replay', source, *with_sets(sets), '--seed', str(world), '--minutes', plain(minutes), '-o', page]


def reading_arguments(reading: str, to: str, roles: dict[str, str], leader: str = '', fit: bool = True, jobs: int = 2, replace: bool = False) -> list[str]:
    a = ['from-reading', reading, '-o', to, '-j', str(jobs)] + (['--fit'] if fit else []) + (['--leader', leader] if leader else [])
    return a + [q for n, v in roles.items() for q in ('--role', f'{n}={v}')] + (['--replace'] if replace else [])


def reproduce_arguments(hunt: str, page: str, roles: dict[str, str], leader: str = '', fit: bool = True, jobs: int = 2, start: str = '', scenario: str = '') -> list[str]:
    a = ['reproduce', hunt, '-o', page, '-j', str(jobs)] + (['--from', start] if start else []) + (['--leader', leader] if leader else [])
    return a + [q for n, v in roles.items() for q in ('--role', f'{n}={v}')] + (['--scenario', scenario] if scenario else [] if fit else ['--no-fit'])


def supplies_arguments(files: list[str], laps: int, have: str = '', lang: str = 'en', more: str = '') -> list[str]:
    """``have``: item=number between commas, ``more``: other options as on the command line.  ValueError: (key of a message, its values)."""
    out = ['supplies', 'plan', *files, '--laps', str(laps)]
    for t in re.split(r'[;,](?!\d{3}(?!\d))', have):                 # the comma of 1,000 belongs to the number
        if t.strip():
            k, eq, n = t.rpartition('=')
            out += ['--have', f'{k.strip()}={dot(n, lang)}' if eq else t.strip()]
    try:
        words = shlex.split(more.replace('\\', '\\\\'))
    except ValueError:
        raise ValueError('bad_quotes', more.strip()) from None
    return out + [t if t.startswith('--cuts') else re.sub(r'=([\d.,]+)$', lambda m: '=' + dot(m[1], lang), t) for t in words]      # mana potion=1.000


def quoted(a: str) -> str:
    """One word of a command for PowerShell and for the terminals of Linux and macOS.  They replace $ and ` inside double quotes, so a text with one gets single quotes."""
    if re.fullmatch(r'[\w.,:=/\\+-]+', a):                           # not with brackets: they are a pattern in zsh
        return a
    return "'" + a.replace("'", "''" if os.name == 'nt' else "'\\''") + "'" if '$' in a or '`' in a else '"' + a.replace('"', '\\"') + '"'


def line(args: list[str], program: str = 'hunt-sim') -> str:
    """The command as text."""
    return ' '.join([program, *map(quoted, args)])


def made_file(reading: str) -> str:
    """The scenario of a reading or of a hunt folder: beside it."""
    return (reading.rstrip('/\\') if os.path.isdir(reading) else os.path.splitext(reading)[0]) + '-hunt.json'


def estimate(s: dict, runs: int, minutes: float, jobs: int) -> float:
    """Seconds of a comparison on a usual computer (measured with both examples on one: 0.14 and 0.03 s for each simulated minute)."""
    return 2. + 2 * runs * (minutes + 5) * 2e-4 * s['monsters']['points'] * (len(players(s)) + 1) / min(jobs, 2 * runs)


# -- what the program says ---------------------------------------------------------------------------------------------------

def progress(text: str) -> tuple[str, tuple, float | None]:
    """One message of the program -> (text key, values for it, part that is done or None when it is not known)."""
    if m := re.match(r'(\d+)/(\d+) runs', text):
        return 'runs_done', m.groups(), int(m[1]) / int(m[2])
    for key, what in (('m_health', r'health, run (\d+) of (\d+)'), ('m_fit', r'fit, round (\d+) of (\d+)')):
        if m := re.match(what, text):
            return key, m.groups(), None
    return ('m_check' if 'new seeds' in text else 'working'), (), None


def error_text(lines: list[str]) -> str:
    """The message of the program without its name, or the last line when it broke."""
    i = next((i for i, t in enumerate(lines) if re.match(r'hunt-sim[\w -]*: ', t)), None)
    return re.sub(r'^hunt-sim[\w -]*: (error: )?', '', '\n'.join(lines[i:])) if i is not None else next((t for t in reversed(lines) if t.strip()), '?')


def said(message: str, lang: str) -> str:
    """The message in the language of the window.  A line that is not in the list stays in English: that is better than nothing."""
    one = lambda t: next((pt.format(*m.groups()) for en, pt in SAID if (m := en.fullmatch(t))), t)
    return '\n'.join(map(one, message.split('\n'))) if lang == 'pt' else message


def questions(message: str) -> tuple[list[str], dict[str, str]]:
    """What ``from-reading`` wants to know: (who can lead, player whose vocation is missing -> where he usually stands)."""
    lead = m[1].split(', ') if '--leader NAME' in message and (m := re.search(r'There are: (.*)', message)) else []
    names = re.findall(r'--role "(.+?)=ROLE"', message)
    return [n.strip() for n in lead], {n: next((t.strip()[len(n) + 1:].strip() for t in message.splitlines() if t.strip().startswith(n + ':')), '') for n in names}


# value -> is more of it good (1), bad (-1), or only different (0)
METRICS = {'kills_per_h': 1, 'xp_per_h': 1, 'damage_per_h': 1, 'laps_per_h': 0, 'box_s': 0, 'damage_taken_per_h': -1, 'zero_health_per_h': -1}


def local(t: str, lang: str) -> str:
    """12,345.6 -> 12.345,6 in Portuguese."""
    return t.translate({44: '.', 46: ','}) if lang == 'pt' else t


def rows(r: dict, lang: str) -> list[dict]:
    """The table of a comparison: the answer of ``hunt-sim compare --json`` in plain words, one dict per line."""
    tr, out = TEXT[lang], []
    of = {q['metric']: q for q in r['rows']}
    lowest = [k for k in of if k.endswith('.lowest_health_pct')]
    for k in [*METRICS, *lowest]:
        q = of.get(k)
        if not q or k == 'xp_per_h' and not (q['base'] or q['new']):  # a scenario from a video has no XP when nobody gave it
            continue
        good, low = METRICS.get(k, 1), k in lowest
        part = q['pct_low'] is not None and not low                  # health in % is compared in points
        a, b, c = (q[f'pct{e}' if part else ('diff', 'low', 'high')[i]] for i, e in enumerate(('', '_low', '_high')))
        n = lambda v, unit='': '-' if v is None else local((f'{v:+.1f}' if part or low else ('+' if v > 0 else '') + number(v)), lang) + unit
        v = q['verdict']
        if v in ('up', 'down'):
            v = ('better' if (v == 'up') == (good > 0) else 'worse') if good else {'box_s': ('longer', 'shorter')}.get(k, ('higher', 'lower'))[v == 'down']
        out.append(dict(metric=k, what=tr['lowest'].format(k.split('.')[0]) if low else tr[k], a=local(number(q['base']), lang), b=local(number(q['new']), lang),
                        difference=n(a, ' %' if part else ''), range='-' if b is None or c is None else tr['to'].format(n(b), n(c, ' %' if part else '')),
                        result=tr[v], verdict=v, raw=q))
    return out


def outrun(r: dict, b: dict) -> bool:
    """Do the laps of B end before the monsters of the lap before are back, with fewer kills in each?  Then a stronger party can kill fewer monsters per hour."""
    lap, kills = ({q['metric']: q for q in r['rows']}.get(k) for k in ('laps_per_h', 'kills_per_lap'))
    return bool(lap and kills and (lap['verdict'], kills['verdict']) == ('up', 'down')
                and 3600 / lap['new'] < b['monsters']['respawn_s'] * (1 + b['monsters']['respawn_jitter']))


def headline(r: dict, lang: str, b: dict | None = None) -> str:
    """The answer in some sentences, from the kills per hour.  ``b``: the scenario of B."""
    tr, T = TEXT[lang], {q['metric']: q for q in rows(r, lang)}
    k = T.get('kills_per_h')
    if not k or k['verdict'] == 'not measured':
        return tr['head_none']
    q, name = k['raw'], {'better': 'head_better', 'worse': 'head_worse', 'open': 'head_open', 'equal': 'head_equal', 'too few': 'head_few'}[k['verdict']]
    sees = local(f"{q['sees_pct']:.1f} %" if q['sees_pct'] is not None else number(q['sees']), lang)
    s = tr[name].format(q['n'], FEW) if name == 'head_few' else tr[name].format(k['difference'], k['range'], sees)
    s += ' ' + tr['but_laps'] if b and outrun(r, b) else ''
    return s + (' ' + tr['but_deaths'] if T.get('zero_health_per_h', {}).get('verdict') == 'worse' else '')


def write_csv(r: dict, path: str, lang: str) -> None:
    """The table for a spreadsheet, every line with the changes and the runs it comes from.  Portuguese: ``;`` and decimal comma, as the spreadsheets there want it."""
    pt = lang == 'pt'
    f = lambda v: '' if v is None else str(v).replace('.', ',') if pt and isinstance(v, float) else v
    with open(path, 'w', encoding='utf-8-sig', newline='') as out:
        w = csv.writer(out, delimiter=';' if pt else ',')
        w.writerow(['metric', 'what', 'A', 'B', 'difference', 'low', 'high', 'difference_pct', 'low_pct', 'high_pct', 'result', 'pairs', 'seeds', 'minutes', 'changes'])
        for q in rows(r, lang):
            v = q['raw']
            w.writerow([q['metric'], q['what'], *(f(v[k]) for k in ('base', 'new', 'diff', 'low', 'high', 'pct', 'pct_low', 'pct_high')), q['result'], v['n'],
                        f"{r['seeds'][0]}-{r['seeds'][-1]}", f(r['minutes']), ' ; '.join(r['sets'])])


def describe(s: dict, tr: dict, lang: str) -> str:
    """The hunt in some lines."""
    n = lambda v: local(number(v), lang)
    L = [tr[f"d_{s['name']}"] if f"d_{s['name']}" in tr else str(s['about']), '']
    kinds = {k: v for k, v in s['species'].items() if k != 'help'}
    return '\n'.join(L[2 * (not L[0]):] + [f'{a}: {b}' for a, b in (
        (tr['d_players'], ', '.join(tr['d_leads'].format(p) if p == s['leader']['who'] else p for p in players(s))), (tr['d_monsters'], n(s['monsters']['points'])),
        (tr['d_kinds'], ', '.join(tr['d_kind'].format(k, n(v['hp'])) for k, v in kinds.items())), (tr['d_boxes'], str(len(s['route']))))])
