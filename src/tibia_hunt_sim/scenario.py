"""Scenarios: one JSON file with the map, the monsters, the players and their habits.

``load`` gives a plain dict in which every default is written out and the map is inside, so it can be changed by path
(``players.paladin.attack[0].when=new_box``), copied and sent to another process.  ``check`` finds typing errors and says where they are.
A key ``help`` is allowed in every block and has no effect."""
from __future__ import annotations

import json
from copy import deepcopy
from difflib import get_close_matches
from pathlib import Path

from .experiment import changed
from .players import WHEN
from .spells import AIMS, DATA, TYPES, shapes, spells
from .start import problems
from .world import world_of

FOLDER = DATA / 'scenarios'
NEED = object()                                                      # "this key has no default"


class ScenarioError(ValueError):
    """All problems of a scenario, one per line."""


# ---- rules: each one looks at a value, notes problems and returns the value with its defaults ------------------------------------

class Num:
    def __init__(self, low: float, high: float, default=NEED, whole: bool = False, none: bool = False):
        self.low, self.high, self.default, self.whole, self.none = low, high, default, whole, none

    def look(self, v, path, bad):
        if v is None and self.none:
            return v
        if isinstance(v, bool) or not isinstance(v, (int, float)) or self.whole and v != int(v):
            bad.append(f"{path}: {'a whole number' if self.whole else 'a number'} is needed, not {v!r}")
        elif not self.low <= v <= self.high:
            bad.append(f'{path}: {v:g} is not between {self.low:g} and {self.high:g}')
        return int(v) if self.whole and isinstance(v, float) and v == int(v) else v


class Word:
    def __init__(self, *allowed: str, default=NEED, none: bool = False):
        self.allowed, self.default, self.none = allowed, default, none

    def look(self, v, path, bad):
        if v is None and self.none:
            return v
        if not isinstance(v, str):
            bad.append(f'{path}: a text is needed, not {v!r}')
        elif self.allowed and v not in self.allowed:
            bad.append(f"{path}: {v!r} is not one of {', '.join(self.allowed)}")
        return v


class Flag:
    def __init__(self, default=NEED):
        self.default = default

    def look(self, v, path, bad):
        if not isinstance(v, bool):
            bad.append(f'{path}: true or false is needed, not {v!r}')
        return v


class List:
    def __init__(self, rule, least: int = 0, default=NEED):
        self.rule, self.least, self.default = rule, least, default

    def look(self, v, path, bad):
        if not isinstance(v, list):
            bad.append(f'{path}: a list [...] is needed, not {v!r}')
            return v
        if len(v) < self.least:
            bad.append(f'{path}: at least {self.least} needed, there are {len(v)}')
        return [self.rule.look(x, f'{path}[{i}]', bad) for i, x in enumerate(v)]


class Each:
    """A block with free names: every value follows the same rule."""
    def __init__(self, rule, least: int = 0, default=NEED):
        self.rule, self.least, self.default = rule, least, default

    def look(self, v, path, bad):
        if not isinstance(v, dict):
            bad.append(f'{path}: a block {{...}} is needed, not {v!r}')
            return v
        if len([k for k in v if k != 'help']) < self.least:
            bad.append(f'{path}: at least {self.least} needed')
        return {k: x if k == 'help' else self.rule.look(x, f'{path}.{k}', bad) for k, x in v.items()}


class Block:
    def __init__(self, default=NEED, none: bool = False, **rules):
        self.default, self.none, self.rules = default, none, rules

    def look(self, v, path, bad):
        if v is None and self.none:
            return v
        if not isinstance(v, dict):
            bad.append(f'{path or "scenario"}: a block {{...}} is needed, not {v!r}')
            return v
        out, at = {}, f'{path}.' if path else ''
        for k in v:
            if k not in self.rules and k != 'help':
                near = get_close_matches(k, self.rules, 1)
                bad.append(f"{at}{k}: unknown name.{f' Did you mean {near[0]}?' if near else ''} Known here: {', '.join(self.rules)}")
        if 'help' in v:
            out['help'] = v['help']
        for k, r in self.rules.items():
            if k in v:
                out[k] = r.look(v[k], at + k, bad)
            elif r.default is NEED:
                bad.append(f'{at}{k}: missing')
            else:
                out[k] = r.look(deepcopy(r.default), at + k, bad)
        return out


class Free:
    """Checked somewhere else."""
    def __init__(self, default=NEED):
        self.default = default

    def look(self, v, path, bad):
        return v


TABLE = [[50, .85], [100, .82], [200, .7], [300, .44], [450, .115], [None, .01]]     # health near the leader in % -> chance to leave within 2 s; docs/DATA.md says why the last two are lower than recorded
DELAY = lambda median, spread: Block({}, median_s=Num(0, 10, median), spread=Num(0, 2, spread))
PLAYER = Block(
    vocation=Word('knight', 'paladin', 'druid', 'sorcerer', 'monk'), hp=Num(1, 1e6), mana=Num(0, 1e6),
    taken=Num(0, 10, 1.), damage=Num(0, 100, 1.), step_ms=Num(20, 5000, whole=True),
    delay=DELAY(.24, .4), heal_delay=DELAY(.24, .4),
    attack=List(Block(spell=Word(), min_targets=Num(1, 100, 1, True), when=Word(*WHEN, default='always'), aim=Word(*AIMS, default=None, none=True)), default=[]),
    auto=Word(default=None, none=True), auto_every_s=Num(.2, 60, 2.), cooldowns=Each(Num(0, 3600), default={}),
    heal=List(Block(spell=Word(), who=Word(default='self'), below=Num(0, 101), every_s=Num(0, 600, 0)), default=[]),
    potions=List(Block(name=Word(), hp=Num(0, 1e5, 0), mana=Num(0, 1e5, 0), hp_below=Num(0, 101, 0), mana_below=Num(0, 101, 0)), default=[]),
    leech=Block({}, life=Num(0, 100, 0), mana=Num(0, 100, 0)),
    follow=Block({}, distance=Num(1, 6, 2, True), nearer=Num(0, 1, 0.), farther=Num(0, 1, 0.), distance_weight=Num(0, 100, 1.),
                 straight=Num(-100, 100, 0.), avoid=Num(-100, 100, 0.), leave_delay_s=Num(0, 60, 1.), settle_every_s=Num(.1, 60, 1.)))
RULES = Block(
    format=Num(1, 1, whole=True), name=Word(), about=Free(''),
    map=Block(file=Word(default=''), rows=List(Word(), default=[]), ground=Num(10, 1000, 150),
              diagonal=Block({}, players=Num(1, 5, 2, True), monsters=Num(1, 5, 3, True))),
    route=List(Word(), 2),
    species=Each(Block(hp=Num(1, 1e8), xp=Num(0, 1e8), speed=Num(1, 5000), share=Num(0, 1e6, 1), melee=Num(0, 1e6),
                       melee_spread=Num(0, 1, .5), turn_s=Num(.1, 60, 2.),
                       areas=List(Block(shape=Word(), chance=Num(0, 1), damage=Num(0, 1e6), spread=Num(0, 1, .3),
                                        aim=Word('self', 'target', 'direction', default='self'), reach=Num(0, 10, None, none=True)), default=[]),
                       factors=Each(Num(0, 10), default={})), 1),
    monsters=Block(points=Num(1, 5000, whole=True), respawn_s=Num(0, 1e5), respawn_jitter=Num(0, 1, .25), blocked_by_players=Flag(False),
                   view=List(Num(1, 12, whole=True), 2, [8, 6]), way=Num(1, 50, 20, True), target_change=Num(0, 1, .05),
                   blocked_s=Num(0, 3600, 2.), forget_s=Num(0, 3600, 3.), damage=Num(0, 100, 1.)),
    leader=Block(who=Word(),
                 leave=Block({}, rule=Word('by_health', 'by_count', 'by_time', default='by_health'), tiles=Num(1, 10, 3, True),
                             min_s=Num(0, 600, 4.), max_s=Num(0, 3600, 45.), rate=Num(0, 1000, 1.), within_s=Num(.1, 60, 2.),
                             table=List(List(Num(0, 1e6, none=True), 2), 1, TABLE), count=Num(0, 100, 2, True), seconds=Num(0, 3600, 10.)),
                 wait=Block({}, behind=Num(0, 20, 4, True), count=Num(1, 100, 1, True), max_s=Num(0, 600, 10.), lost=Num(1, 14, 9, True)),
                 stuck_s=Num(.1, 600, 4.),
                 challenge=Block(None, True, every_s=Num(.1, 600), tiles=Num(1, 10, 3, True), count=Num(1, 100, 5, True), hold_s=Num(0, 600, 6.))),
    new_box=Block({}, age_s=Num(0, 600, 1.5), health=Num(0, 101, 50.)),
    damage_factor=Num(0, 100, 1.), players=Each(PLAYER, 1),
    start=Block(None, True, next=Num(0, 1000, 0, True), in_box_s=Num(0, 3600, None, none=True),
                players=Each(Block(x=Num(0, 5000, whole=True), y=Num(0, 5000, whole=True), hp=Num(0, 100, 100.), mana=Num(0, 100, 100.)), 1),
                monsters=List(Block(species=Word(), x=Num(0, 5000, whole=True), y=Num(0, 5000, whole=True), hp=Num(0, 100, 100.)), default=[]),
                later=List(List(Num(0, 1e5), 3), default=[])),
    spells=Each(Free(), default={}), shapes=Each(Free(), default={}))


FITS = {'circle': ('self', 'best', 'target', 'leader'), 'wave': ('direction',), 'chain': ('target',)}      # aims for each kind of shape


def names() -> list[str]:
    """Scenarios that come with the package."""
    return sorted(p.stem for p in FOLDER.glob('*.json'))


def load(name: str | Path) -> dict:
    """A scenario by name (``party-circuit``) or from a JSON file, checked and complete."""
    p = Path(name)
    if not p.suffix and not p.exists():
        p = FOLDER / f'{name}.json'
        if not p.exists():
            raise ScenarioError(f"there is no scenario {str(name)!r}. Known: {', '.join(names())}, or give a file")
    try:
        d = json.loads(p.read_text('utf-8'))
    except OSError as e:
        raise ScenarioError(f'{p}: cannot be read ({e.strerror})') from None
    except ValueError as e:
        raise ScenarioError(f'{p}: this is not JSON: {e}') from None
    if not isinstance(d, dict) or not {'format', 'map', 'players'} & d.keys():      # one sentence, not a line for each part that is missing
        raise ScenarioError(f'{p}: this file is not a scenario of hunt-sim. Start from one with: hunt-sim new FILE')
    return check(d, p.parent)


def check(d: dict, folder: Path | None = None) -> dict:
    """-> a complete copy: defaults written out, map file read.  Raises ``ScenarioError`` with every problem that was found."""
    bad: list[str] = []
    s = RULES.look(d, '', bad)
    if bad:
        raise ScenarioError('\n'.join(bad))
    m = s['map']
    if not m['rows']:
        m['rows'] = _map(m['file'], folder)
    try:
        w = world_of(tuple(m['rows']))
    except ValueError as e:
        raise ScenarioError(f'map: {e}') from None
    try:
        S = shapes(_plain(s['shapes']))
        known = spells(_plain(s['spells']), S)
    except (ValueError, KeyError, TypeError) as e:
        raise ScenarioError(e.args[0] if isinstance(e, ValueError) else f'shapes: {e} is missing or wrong') from None
    for i, p in enumerate(s['route']):
        if p not in w.places:
            bad.append(f"route[{i}]: the map has no place {p!r}. There are: {', '.join(sorted(w.places)) or 'none'}")
    for i, (a, b) in enumerate(zip(s['route'], s['route'][1:] + s['route'][:1])):
        if a == b:
            bad.append(f'route[{i}]: {a} comes twice in a row')
        elif a in w.places and b in w.places and w.field(w.places[b], 2, 250)[w.places[a]] == 255:
            bad.append(f'route[{i}]: there is no way from {a} to {b} (or it is longer than 250 steps)')
    if len(w.births) < s['monsters']['points']:
        bad.append(f"monsters.points: {s['monsters']['points']} wanted, but the map has only {len(w.births)} tiles marked with *")
    T = s['leader']['leave']['table']
    tops = [row[0] for row in T]
    if any(len(row) != 2 or row[1] is None or row[1] > 1 for row in T) or tops[-1] is not None or None in tops[:-1] or tops[:-1] != sorted(tops[:-1]):
        bad.append('leader.leave.table: rows of [health in % up to, chance from 0 to 1] are needed, the health goes up and is null in the last row')
    P = [k for k in s['players'] if k != 'help']
    if s['leader']['who'] not in P:
        bad.append(f"leader.who: there is no player {s['leader']['who']!r}. There are: {', '.join(P)}")
    for n, k in s['species'].items():
        if n == 'help':
            continue
        for i, a in enumerate(k['areas']):
            if a['shape'] not in S or S[a['shape']].kind == 'chain':
                bad.append(f"species.{n}.areas[{i}].shape: {a['shape']!r} is not a circle or wave of data/spells.json or of this scenario")
        bad += [f"species.{n}.factors.{t}: unknown damage type. Known: {', '.join(TYPES)}" for t in k['factors'] if t not in TYPES and t != 'help']
    if not any(k['share'] > 0 for n, k in s['species'].items() if n != 'help'):
        bad.append('species: at least one species needs a share above 0')
    for n in P:
        p, at = s['players'][n], f'players.{n}'
        if p['follow']['nearer'] + p['follow']['farther'] > 1:
            bad.append(f'{at}.follow: nearer and farther are more than 1 together')
        used = [(f'{at}.attack[{i}]', a['spell'], 'attack', a['aim']) for i, a in enumerate(p['attack'])]
        used += [(f'{at}.heal[{i}]', h['spell'], 'healing', None) for i, h in enumerate(p['heal'])]
        used += [(f'{at}.auto', p['auto'], 'auto', None)] if p['auto'] else []
        for where, words, group, how in used:
            q = known.get(words)
            if not q or q.group != group:
                near = get_close_matches(words, [w for w, x in known.items() if x.group == group], 1)
                bad.append(f"{where}: {words!r} is not a known {group} spell{f'. Did you mean {near[0]!r}?' if near else ''}")
            elif group != 'healing' and not q.shape:
                bad.append(f'{where}: {words!r} has no shape')
            elif group != 'healing' and (how or q.aim) not in FITS[q.shape.kind]:
                bad.append(f'{where}: a {q.shape.kind} cannot be aimed with {how or q.aim!r}')
        bad += [f'{at}.cooldowns.{c}: this player does not use this spell' for c in p['cooldowns'] if c != 'help' and c not in [u[1] for u in used]]
        bad += [f"{at}.heal[{i}].who: {h['who']!r} is not self, leader, weakest or a player" for i, h in enumerate(p['heal'])
                if h['who'] not in ('self', 'leader', 'weakest', *P)]
        me = 'self', n, 'leader' if n == s['leader']['who'] else 'self'
        bad += [f"{at}.heal[{i}].who: {h['spell']!r} heals only the player who casts it, so {h['who']!r} is not possible. A spell for others has a range or a shape"
                for i, h in enumerate(p['heal']) if h['who'] not in me and (q := known.get(h['spell'])) and q.group == 'healing' and not q.shape and not q.range]
    if s['start']:
        bad += problems(s, w)
    if bad:
        raise ScenarioError('\n'.join(bad))
    return s


def with_changes(scenario: dict, sets: str | list[str]) -> dict:
    """A changed and checked copy; ``sets`` as in ``experiment.change`` (``path=value``, ``path*=factor``, ``path+=number``)."""
    return check(changed(scenario, sets))


def _plain(d: dict) -> dict:
    return {k: v for k, v in d.items() if k != 'help'}


def _map(name: str, folder: Path | None) -> list[str]:
    if not name:
        raise ScenarioError('map: give a file, or the lines in rows')
    for p in [*([folder / name] if folder else []), Path(name), FOLDER / name]:
        if p.is_file():
            return [r for r in p.read_text('utf-8').splitlines() if r.strip() and not r.startswith(';')]
    raise ScenarioError(f'map.file: {name} is not beside the scenario and not in the package')
