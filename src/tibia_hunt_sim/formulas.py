"""Public damage and movement formulas, for people who want to enter their own character.

No official page was found that gives base powers, the damage formula or step times.  So most of this is fan knowledge: ``SOURCES`` says for
every function what kind of source it has.  Nothing here was measured by this project.  Read in December 2026; balance updates change the constants.

One hit on one monster, from start to end::

    average = spell(level=500, stat=120, power=50)                   # magic level 120, a spell of base power 50
    average = average * crit_value(.05, .10)                         # criticals, spread over all hits
    on_creature({'fire': average}, {'fire': 1.1}, mitigation=2.)     # a monster that takes 110 % fire damage
"""
from __future__ import annotations

from bisect import bisect_left
from math import ceil, floor, log, sqrt

TOOL = 'https://github.com/kik-tibia/tibiatools'                     # calculator that is checked in the game by its author; only the maths was used
WIKI = 'https://tibia.fandom.com/wiki/Formulae'
EMULATOR = 'https://github.com/opentibiabr/canary'                   # server emulator: a good source for old engine rules, not for new spell damage
MANUAL = 'https://www.tibia.com/gameguides/?subtopic=manual'
NEWS = 'https://tibiaroute.com/news/Vocation-Adjustments-Release-State-8833-E95k'              # fan copy of the official text of June 2026

SOURCES = {                                                          # function -> (official | official, fan copy | fan knowledge | emulator, where)
    'level_term': ('fan knowledge', TOOL), 'auto_attack': ('fan knowledge', TOOL), 'spell': ('fan knowledge', TOOL), 'spell_range': ('fan knowledge', TOOL),
    'crit_value': ('fan knowledge', TOOL), 'leech_factor': ('fan knowledge', WIKI), 'armour_block': ('fan knowledge', TOOL), 'after_armour': ('fan knowledge', TOOL),
    'after_protections': ('fan knowledge', WIKI), 'with_pierce': ('fan knowledge', TOOL), 'on_creature': ('fan knowledge', TOOL),
    'player_speed': ('fan knowledge', WIKI), 'hasted': ('fan knowledge', WIKI), 'step_ms': ('fan knowledge', WIKI), 'speed_for': ('fan knowledge', WIKI),
    'shared_xp': ('official, fan copy', NEWS), 'total_xp': ('fan knowledge', 'https://tibia.fandom.com/wiki/Experience_Formula'), 'level_gains': ('official', MANUAL)}

SCALE = {'magic': 25, 'weapon': 1000, 'shield': 1000}                # base power / this * magic level | skill * attack | shielding * shield defence
VOCATION_BONUS = {1: .20, 2: .35, 3: .70, 4: 1.}                     # shared experience by number of different vocations; 4 stands for "4 or more"


def level_term(level: int) -> int:
    """The part of every hit and heal that only depends on the level.  Up to level 500 it is level / 5, then it grows more slowly."""
    s = floor((sqrt(2 * level + 2025) + 5) / 10)
    return (level + 1000) // s + 50 * s - 450


def auto_attack(level: int, skill: int, attack: int) -> tuple[int, int, int]:
    """(low, average, high) of a melee or distance attack before the monster's defence; ``attack`` = weapon + ammunition.

    The high value is the top of a critical hit on one target; the range of normal hits ends in the middle of average and high.  Not for wands and rods (fixed damage),
    and not for the monk, where the source itself uses two different factors."""
    b, v = level_term(level), (6 * attack // 5) * (skill + 4) / 28    # 6/5: the former offensive mode, always on since June 2026
    return floor(b + v / 2), floor(b + v), floor(b + 2 * v)


def spell(level: int, stat: float, power: float, scale: str | float = 'magic') -> int:
    """Average damage of a spell or rune with base power ``power``.

    ``stat``: magic level, skill * weapon attack or shielding * shield defence.  Distance spells use the skill alone and a number of their own as
    ``scale`` (17.86 to 30.30).  Rounded down; the source rounds some spells to the nearest number, so 1 point can be missing."""
    return level_term(level) + floor(power / (SCALE[scale] if isinstance(scale, str) else scale) * stat + power / 4)


def spell_range(level: int, stat: float, power: float, spread: float, scale: str | float = 'magic') -> tuple[int, int]:
    """(low, high) of the same spell.  ``spread`` comes from the source's spell table, in points of base power (area runes 40 of 50)."""
    k = power / (SCALE[scale] if isinstance(scale, str) else scale) * stat + power / 4
    return tuple(level_term(level) + floor(k * (1 + s * spread / power / 2)) for s in (-1, 1))


def crit_value(chance: float = .05, extra: float = .10, fatal: float = 0.) -> float:
    """What criticals are worth on average: multiply a hit without criticals by this.  ``fatal``: chance of a fatal hit (+60 %, independent of the
    critical).  The defaults are what every character has since summer 2025 (wiki); imbuements, gems and weapons add to them."""
    chance = min(1., chance)
    return (1 - chance) * (1 - fatal) + chance * (1 - fatal) * (1 + extra) + (1 - chance) * fatal * 1.6 + chance * fatal * (1.6 + extra)


def leech_factor(targets: int) -> float:
    """Life or mana leech of an area hit on ``targets`` monsters, in units of the leech from one of them: 1 target 1.0, 6 targets 1.5, 9 targets 1.8.
    So each extra target adds a tenth, not a full share.  For equal hits: leech = damage per monster * leech % * this."""
    return .1 * targets + .9 if targets else 0.


def armour_block(armour: int) -> tuple[int, int]:
    """(least, most) physical damage that armour removes from a hit; every whole number between them is equally likely.  Armour 40 or 41: 20 to 39.
    (One wiki page gives 47.5 to 95 % of the armour in place of this.)"""
    return armour // 2, max(0, armour // 2 * 2 - 1)


def after_armour(low: int, high: int, armour: int) -> float:
    """Average physical damage that is left when a hit between ``low`` and ``high`` meets this armour; a hit never becomes negative."""
    a, b = armour_block(armour)
    return sum(max(0, d - x) for d in range(low, high + 1) for x in range(a, b + 1)) / (high - low + 1) / (b - a + 1)


def after_protections(hit: float, *percent: float) -> int:
    """A hit on a player after his protections, item by item and rounded down each time: 10 % and 10 % give 19 %, not 20 %."""
    for p in percent:
        hit = floor(round(hit * (100 - p) / 100, 6))
    return int(hit)


def with_pierce(factor: float, pierce: float) -> float:
    """Damage factor of a monster after elemental pierce: it counts in full up to 100 %, by half above, and can at most double the factor."""
    if factor <= 0:
        return 0.
    full = min(pierce, max(0., 1 - factor))
    return min(2 * factor, factor + full + (pierce - full) / 2)


def on_creature(damage: dict[str, float], factors: dict[str, float], mitigation: float = 0., armour: int = 0, bonus: float = 0., pierce: float = 0.) -> float:
    """Average damage that a monster takes from one hit.  ``damage``: type -> average ("physical" may be a pair (low, high), then armour is exact);
    ``factors``: type -> factor (1.1 = takes 110 %); ``mitigation`` in %; ``bonus``: bestiary bonus, as a fraction."""
    total = 0.
    for kind, d in damage.items():
        f = with_pierce(factors.get(kind, 1.), pierce)
        if kind == 'physical':
            low, high = (round(x * f) for x in (d if isinstance(d, tuple) else (d, d)))
            total += after_armour(low, high, armour)
        else:
            total += d * f
    return total * (1 - mitigation / 100) * (1 + bonus)


def player_speed(level: int, bonus: int = 0) -> int:
    """Speed without a haste spell; ``bonus``: boots, mount and so on."""
    return 109 + level + bonus


def hasted(speed: int, factor: float) -> int:
    """Speed under a haste spell, before item and mount bonus: factor 1.3 for the first haste spell, 1.7 for the strong one."""
    return int((speed - 40) * factor + 40)


def step_ms(speed: float, ground: int = 150) -> int:
    """Time of one straight step in ms, always a multiple of 50.  ``ground``: friction of the tile (100 fast, 150 usual, 200 slow).
    A diagonal step costs more: an emulator uses 3 times this, recorded videos of players fit 2 times, so it is a parameter in the simulator."""
    c = max(1, floor(857.36 * log(speed + 261.29) - 4795.01 + .5))
    return 50 * ceil(floor(1000 * ground / c) / 50)


def speed_for(ms: int, ground: int = 150, most: int = 20000) -> int | None:
    """The lowest speed whose step takes ``ms`` or less; None when even ``most`` is too slow."""
    s = bisect_left(range(most + 1), -ms, key=lambda v: -step_ms(v, ground))
    return s if s <= most else None


def shared_xp(xp: int, members: int, vocations: int) -> int:
    """Experience of each member for one monster.  35 % and 70 % for 2 and 3 vocations are the values of June 2026; the online manual still shows 30 and 60 %."""
    return ceil(round(xp * (1 + VOCATION_BONUS[min(4, vocations)]) / members, 6)) if members > 1 else xp


def total_xp(level: int) -> int:
    """Experience needed for a level: 50 / 3 * (L^3 - 6 L^2 + 17 L - 12)."""
    return 50 * (level ** 3 - 6 * level ** 2 + 17 * level - 12) // 3


def level_gains(vocation: str) -> tuple[int, int, int]:
    """(health, mana, capacity) per level after level 8."""
    return {'knight': (15, 5, 25), 'paladin': (10, 15, 20), 'monk': (10, 10, 25), 'sorcerer': (5, 30, 10), 'druid': (5, 30, 10)}[vocation]
