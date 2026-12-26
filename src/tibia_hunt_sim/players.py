"""Players: the leader who walks the route, the members who follow him, their attack order, healing and potions."""
from __future__ import annotations

import math
from dataclasses import dataclass

from .spells import Spell, area, chain
from .world import FAR

WHEN = 'always', 'new_box', 'old_box', 'walking', 'never'
BEAT_MS, RETRY_MS = 100, 150                                         # a player who stands, or has nothing to cast, looks again after this at the latest
WALK = 250                                                           # walking fields of players cover the whole map


@dataclass(frozen=True)
class Attack:
    spell: Spell
    min_targets: int
    when: str
    aim: str


@dataclass(frozen=True)
class Heal:
    spell: Spell
    who: str                                                         # self | leader | weakest | name of a player
    below: float                                                     # cast when that player has less health than this, in %
    every: int                                                       # ms from one cast of this line to the next; 0 = as soon as the limit and the cooldown allow


@dataclass(frozen=True)
class Potion:
    name: str
    hp: float
    mana: float
    hp_below: float
    mana_below: float


class Player:
    __slots__ = 'name', 'number', 'vocation', 'hp', 'hp_max', 'mana', 'mana_max', 'taken', 'factor', 'step', 'i', 'leader', \
        'attacks', 'heals', 'potions', 'auto', 'auto_every', 'cooldowns', 'life_leech', 'mana_leech', 'delay', 'heal_delay', \
        'distance', 'nearer', 'farther', 'wish', 'w_distance', 'w_straight', 'w_avoid', 'leave_delay', 'settle_every', \
        'ready', 'group_at', 'heal_at', 'potion_at', 'auto_at', 'target', 'goal', 'settle_at', 'heal_rng', 'delay_rng', 'heal_delay_rng', 'casts', 'down', 'tally', \
        'towards', 'shortest', 'progress', 'last_attack', 'beats', 'healing', 'drinking', 'carers'

    def __init__(self, **k):
        for n, v in k.items():
            setattr(self, n, v)
        self.hp, self.mana, self.i, self.target, self.goal, self.down = self.hp_max, self.mana_max, 0, None, 0, False
        self.ready, self.casts, self.last_attack, self.towards, self.shortest, self.progress = {}, 0, None, 0, FAR, 0
        self.wish = self.distance
        self.beats, self.healing, self.drinking = [0] * len(self.heals), False, False
        self.group_at = self.heal_at = self.potion_at = self.auto_at = self.settle_at = 0


def delay_ms(rng, d: tuple[float, float]) -> int:
    """One delay in ms: log-normal with this median (s) and spread (sigma of the logarithm)."""
    return round(1000 * d[0] * math.exp(d[1] * rng.gauss(0, 1)))


# ---- attack ------------------------------------------------------------------------------------------------------------------

def in_reach(run, p: Player, r: int) -> list:
    """Awake monsters at most ``r`` tiles away that the player sees, nearest first."""
    X, Y, x, y, sees, i = run.X, run.Y, run.X[p.i], run.Y[p.i], run.world.sees, p.i
    out = []
    for m in run.awake.values():
        dx, dy = X[m.i] - x, Y[m.i] - y
        dx, dy = (dx if dx > 0 else -dx), (dy if dy > 0 else -dy)
        d = dx if dx > dy else dy
        if d <= r and sees(i, m.i):
            out.append((d, dx + dy, m.id, m))
    out.sort()
    return [o[3] for o in out]


def aim(run, p: Player, s: Spell, how: str) -> tuple[list, tuple[int, ...], int]:
    """(monsters hit, tiles, centre) of this spell if it was cast now."""
    at, w, shape = run.monster_at, run.world, s.shape
    if how == 'self':
        A = area(w, shape, p.i)
        return [at[j] for j in A if at[j]], A, p.i
    if how == 'direction':
        best: tuple[list, tuple[int, ...], int] = [], (), p.i
        for turn in range(4):
            A = area(w, shape, p.i, turn)
            T = [at[j] for j in A if at[j]]
            if len(T) > len(best[0]):
                best = T, A, p.i
        return best
    if how == 'leader':
        c = run.leader.i
        if w.distance(p.i, c) > s.range or not w.sees(p.i, c):
            return [], (), c
        A = area(w, shape, c)
        return [at[j] for j in A if at[j]], A, c
    near = in_reach(run, p, s.range)
    if not near:
        return [], (), p.i
    if how == 'best' and shape.kind == 'circle':
        n, c, B = 0, near[0].i, ()
        for m in near:
            A = area(w, shape, m.i)
            k = 0
            for j in A:
                if at[j]:
                    k += 1
            if k > n:
                n, c, B = k, m.i, A
        return [at[j] for j in B if at[j]], B, c
    m = p.target if p.target in near else near[0]                    # keep the target as long as it lives and is in reach
    p.target = m
    if shape.kind == 'chain':
        T = chain(w, shape, m, in_reach(run, p, s.range + shape.jump))
        return T, tuple(o.i for o in T), m.i
    A = area(w, shape, m.i)
    return [at[j] for j in A if at[j]], A, m.i


def possible(run, p: Player):
    """The first spell of the order that is ready, allowed now and reaches enough monsters, with what it would hit; None = nothing can be cast now."""
    if not run.awake:
        return None
    t, phase = run.t, ''
    for a in p.attacks:
        s = a.spell
        if p.ready.get(s.words, 0) > t or s.second_group and p.ready.get(s.second_group, 0) > t or p.mana < s.mana or a.when == 'never':
            continue
        if a.when != 'always':
            phase = phase or run.phase()
            if phase != a.when:
                continue
        T, A, c = aim(run, p, s, a.aim)
        if len(T) >= a.min_targets:
            return s, T, A, c
    return None


def attack(run, p: Player) -> None:
    """Look whether an attack spell can be cast.  The cast comes one delay after the moment when it became possible, no matter what he waited for:
    the cooldown of the group, the cooldown of the spell, or monsters."""
    t = run.t
    if possible(run, p):
        run.at(t + delay_ms(p.delay_rng, p.delay), strike, p)
    else:                                                            # the end of a cooldown is not missed by a late look
        run.at(min([t + RETRY_MS, *(r for r in p.ready.values() if r > t)]), attack, p)


def strike(run, p: Player) -> None:
    """The delay is over: cast what comes first in the order now."""
    if q := possible(run, p):
        s, T, A, c = q
        if p.auto and p.auto_at <= run.t:                            # a shot that is due now leaves before the spell restarts its clock
            shoot(run, p)
            T = [m for m in T if m.hp > 0]
        run.cast(p, s, T, A, c)
        run.at(p.group_at, attack, p)
    else:                                                            # the monsters are gone, he looks again
        run.at(run.t + RETRY_MS, attack, p)


def shoot(run, p: Player) -> bool:
    T, A, c = aim(run, p, p.auto, p.auto.aim)
    if T:
        p.auto_at = run.t + p.auto_every
        run.cast(p, p.auto, T, A, c)
    return bool(T)


def auto(run, p: Player) -> None:
    """The basic attack comes by itself.  Its clock restarts with every attack spell (``Run.cast``)."""
    if run.t >= p.auto_at and not (run.awake and shoot(run, p)):
        run.at(run.t + BEAT_MS, auto, p)
    else:
        run.at(p.auto_at, auto, p)


# ---- healing -----------------------------------------------------------------------------------------------------------------

def patient(run, p: Player, h: Heal) -> Player | None:
    """The player whom this line would heal now: only players whom the spell reaches count, and the one it helps has less health than its limit."""
    s = h.spell
    Q = [p] if h.who == 'self' else run.players if h.who == 'weakest' else [run.leader if h.who == 'leader' else run.by_name[h.who]]
    if s.shape:
        A = area(run.world, s.shape, p.i)
        Q = [q for q in Q if q.i in A]
    else:                                                            # without a range only the caster himself
        Q = [q for q in Q if q is p or run.world.distance(p.i, q.i) <= s.range]
    q = min(Q, key=lambda q: q.hp / q.hp_max, default=None)
    return q if q and 100 * q.hp < h.below * q.hp_max else None


def treatment(run, p: Player) -> tuple[int, Heal, Player] | None:
    """The first line of his list that is ready and helps somebody now.  A line that waits for its beat holds back only itself."""
    t = run.t
    if p.heal_at <= t:
        for n, h in enumerate(p.heals):
            if p.beats[n] <= t and p.ready.get(h.spell.words, 0) <= t and p.mana >= h.spell.mana and (q := patient(run, p, h)):
                return n, h, q
    return None


def thirst(run, p: Player) -> Potion | None:
    """The first potion that he wants now."""
    if p.potion_at > run.t:
        return None
    return next((q for q in p.potions if 100 * p.hp < q.hp_below * p.hp_max or 100 * p.mana < q.mana_below * p.mana_max), None)


def care(run, p: Player) -> None:
    """Is a heal or a potion possible now?  Each of the two comes one delay later, no matter what he waited for: a hit, a cooldown, mana, or somebody
    who was out of range.  Only a fixed rhythm needs no delay: a spell that is possible on its beat comes on the beat."""
    if not p.healing and (q := treatment(run, p)):
        p.healing = True
        run.at(run.t if q[1].every and p.beats[q[0]] == run.t else run.t + delay_ms(p.heal_delay_rng, p.heal_delay), mend, p)
    if not p.drinking and thirst(run, p):
        p.drinking = True
        run.at(run.t + delay_ms(p.heal_delay_rng, p.heal_delay), drink, p)


def mend(run, p: Player) -> None:
    """The delay is over: the first heal of the list that is possible now, if any still is."""
    p.healing = False
    if q := treatment(run, p):
        n, h, who = q
        run.heal(p, h.spell, who)
        p.beats[n] = run.t + h.every
        for t in p.heal_at, p.ready[h.spell.words], p.beats[n]:
            run.at(t, care, p)
        care(run, p)                                                 # the spell cost mana


def drink(run, p: Player) -> None:
    p.drinking = False
    if q := thirst(run, p):
        p.potion_at = run.t + 1000
        run.drink(p, q)
        run.at(p.potion_at, care, p)
        care(run, p)                                                 # there is mana for a spell again


def heal(run, p: Player) -> None:
    """The engine calls ``care`` after each hit and each attack spell, and the end of a cooldown is not missed.  This look finds the rest: somebody
    who comes into range, or mana that comes back."""
    care(run, p)
    run.at(run.t + RETRY_MS, heal, p)


# ---- walking -----------------------------------------------------------------------------------------------------------------

def walk(run, p: Player, goal: int, watchdog: bool) -> int:
    """One step towards the goal; -> time until he can step again.

    Steps that lead around bodies can go to and fro for ever, so what counts for the watchdog is a new shortest way to the same
    goal: without one for ``stuck_ms`` the player changes places with the creature in front of him."""
    t, i = run.t, p.i
    F = run.world.field(goal, run.player_diagonal, WALK)
    if goal != p.towards:
        p.towards, p.shortest, p.progress = goal, FAR, t
    if F[i] < p.shortest:
        p.shortest, p.progress = F[i], t
    if watchdog and t - p.progress > run.stuck_ms and run.push(p, F):
        p.progress = t
        return p.step
    j = run.world.step(i, goal, run.busy, run.player_diagonal, WALK)
    if not j:
        return BEAT_MS
    run.busy[i], run.busy[j] = 0, 1
    p.i = j
    run.wake_near(p)
    return p.step * run.player_diagonal if run.X[i] != run.X[j] and run.Y[i] != run.Y[j] else p.step


def settle(run, p: Player) -> int:
    """The tile where this member wants to stand in a box: right distance, straight line to the leader, few monsters beside it."""
    w, c, at, X, Y = run.world, run.leader.i, run.monster_at, run.X, run.Y
    x, y, best, b = X[p.i], Y[p.i], p.i, 1e9
    for j, d, straight in run.stand_tiles(c, p.wish):
        if run.busy[j] and j != p.i:
            continue
        v = p.w_distance * abs(d - p.wish) - p.w_straight * straight + .05 * max(abs(X[j] - x), abs(Y[j] - y))
        if v >= b:
            continue
        if p.w_avoid:
            for k in w.around[j]:
                if at[k]:
                    v += p.w_avoid
        if j == p.i:
            v -= .25                                                 # no step for a small gain
        if v < b:
            b, best = v, j
    return best


def follow(run, p: Player) -> None:
    """Stand well in a box; leave some time after the leader and then stay at the wanted distance behind him."""
    t, L, w = run.t, run.leader, run.world
    d = w.distance(p.i, L.i)
    if run.in_box:
        near = d <= p.wish + 2
        if near and t >= p.settle_at:
            p.settle_at = t + p.settle_every
            p.goal = settle(run, p)
        goal = p.goal if near else L.i
    elif t < run.left_at + p.leave_delay:
        run.at(t + BEAT_MS, follow, p)
        return
    else:
        goal = L.i if d > p.distance else p.i
    run.at(t + (walk(run, p, goal, d > p.distance + 2) if goal != p.i else BEAT_MS), follow, p)


def lead(run, p: Player) -> None:
    """The leader: walk to the next box place, wait on the way for the monsters that follow, stay in the box until the rule says go."""
    t = run.t
    if run.in_box:
        if run.wants_to_leave():
            run.leave()
        run.at(t + BEAT_MS, lead, p)
        return
    goal = run.goal
    if p.i == goal or run.world.distance(p.i, goal) == 1 and run.busy[goal]:
        run.arrive()
        run.at(t + BEAT_MS, lead, p)
        return
    if run.waited < run.wait_max and run.behind() >= run.wait_count:
        run.waited += BEAT_MS
        p.progress += BEAT_MS
        run.at(t + BEAT_MS, lead, p)
        return
    run.at(t + walk(run, p, goal, True), lead, p)
