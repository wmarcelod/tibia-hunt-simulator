"""The simulator: a queue of timed events on a board.  ``run(scenario, seed, minutes)`` plays one hunt and measures it.

Time is in ms.  The queue holds (time, order, function, argument); every creature puts its own next turn there.  All chance comes
from ``rng.stream``, so two variants with the same seed meet the same monsters with the same luck as long as they meet at all."""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass, field
from heapq import heappop, heappush
from math import inf, log

from . import metrics, monsters as mo, players as pl, start
from .rng import stream
from .scenario import check, load
from .spells import area, shapes, spells
from .world import FAR, step_ms, world_of

LAP_MS = 120000                                                     # a monster that is lost twice in less time was lost in the same lap
LOOK_MS = 6000                                                       # the most monsters of a box are looked for in this time after the stop


@dataclass
class Result:
    """``metrics``: name -> number, see ``metrics.KEYS``; a value that could not be measured is not there.

    ``cycles``: one dict for each box cycle (from the moment the leader leaves a box to the moment he leaves the next one):
    lap (index in ``laps``, None outside of a full lap), box (letter), start, end, cycle_s, travel_s, box_s, monsters, formed_s, alive, alive_health, kills, xp;
    monsters = most within 5 tiles from 1 to 6 s after the stop, formed_s = first moment with the most monsters within 3 tiles in the first 6 s.
    ``laps``: one dict for each full lap (from leaving the first box of the route to leaving it again): start, end, seconds, kills, xp, damage, boxes.
    Times are seconds after the warm-up.
    ``record``: None, or with ``run(..., record=5)`` (pictures per second) a dict with all that a replay needs:
      fps, map (rows of text), players [{name, vocation, hp_max, mana_max}], species [name],
      frames [{t, leader ('box' or 'walking'), players [[x, y, hp, mana]], monsters [[id, x, y, health in %, species number]]}] with the monsters
        within 12 x 9 tiles of a player, awake or not; players and species are in the order of the lists above,
      casts [{t, who, spell, kind (attack | auto | healing | potion | burst | monster area), x, y (caster), tiles [[x, y]], targets}];
        ``burst`` is the later explosion of a delayed spell, ``targets`` the number of monsters hit (for healing: the name of the healed player)."""
    metrics: dict[str, float]
    cycles: list[dict]
    laps: list[dict]
    scenario: str = ''
    seed: int = 0
    minutes: float = 0.
    warmup: float = 0.
    record: dict | None = None


@dataclass
class Tally:
    """Counters of one player, filled only after the warm-up."""
    damage: float = 0.
    taken: float = 0.
    healed: float = 0.
    mana_used: float = 0.
    attacks: int = 0
    kills: int = 0
    zero: int = 0
    intervals: list[int] = field(default_factory=list)
    spells: dict[str, list[float]] = field(default_factory=dict)     # words -> [casts, targets, damage, casts with 8+ monsters near, their targets]
    healthy: dict[str, int] = field(default_factory=dict)            # healing spell -> casts for somebody with 95 % health or more
    potions: dict[str, int] = field(default_factory=dict)
    distance: dict[int, int] = field(default_factory=dict)           # tiles to the leader in a box -> samples
    straight: int = 0
    adjacent: int = 0
    near3: int = 0
    crowd: list[int] = field(default_factory=lambda: [0, 0, 0, 0])   # samples with 8+ monsters within 3 tiles: number, beside, in 21 tiles, in 37 tiles
    below70: int = 0
    below50: int = 0
    lowest: float = 1.                                               # lowest health, as a share of the full health


class Run:
    def __init__(self, s: dict, seed: int, minutes: float, warmup: float, record: int | None = None):
        self.s, self.seed, self.t, self.order, self.queue = s, seed, 0, 0, []
        self.warm, self.end = round(warmup * 60000), round((warmup + minutes) * 60000)
        self.world = w = world_of(tuple(s['map']['rows']))
        self.X, self.Y = w.X, w.Y
        self.monster_at: list = [None] * w.size
        self.busy = bytearray(w.size)
        M, L = s['monsters'], s['leader']
        self.player_diagonal, self.monster_diagonal = s['map']['diagonal']['players'], s['map']['diagonal']['monsters']
        self.view_x, self.view_y = M['view']
        self.target_change, self.way, self.blocked_ms, self.forget_ms = M['target_change'], M['way'], M['blocked_s'] * 1000, M['forget_s'] * 1000
        self.monster_damage, self.damage_factor = M['damage'], s['damage_factor']
        self.stuck_ms = L['stuck_s'] * 1000
        self.wait_behind, self.wait_count, self.wait_max, self.wait_lost = L['wait']['behind'], L['wait']['count'], L['wait']['max_s'] * 1000, L['wait']['lost']
        self._monsters(M)
        self._players()
        # leader and laps
        self.route = [w.places[p] for p in s['route']]
        self.stop, self.goal, self.in_box, self.waited, self.visit, self.left_at, self.arrived_at = 0, self.route[0], False, 0, 0, 0, 0
        self.will, self.need = 0., 0.                                # pressure to leave so far, and how much it takes this time
        self.box_most, self.last_leave, self.lap_start = 0, None, None
        # measurements
        self.kills = self.xp = self.damage = self.born = self.lost = self.pushes = self.samples = self.box_samples = self.all_kills = 0
        self.cycles, self.laps, self.near_sum = [], [], 0
        self.looks, self.now_seen = [[0, 0] for _ in range(len(metrics.HEALTH) + 1)], []   # leave table: [he left soon after, looks]; looks of this box
        self.lost_at: dict[int, int] = {}
        self.film = {'fps': record, 'map': list(w.rows), 'leader': self.leader.i, 'leader_name': self.leader.name,
                     'players': [{'name': p.name, 'vocation': p.vocation, 'hp_max': p.hp_max, 'mana_max': p.mana_max} for p in self.players],
                     'species': [k.name for k in self.kinds], 'frames': [], 'casts': []} if record else None
        self._place()

    # ---- setup ---------------------------------------------------------------------------------------------------------------

    def _monsters(self, M: dict) -> None:
        s, w = self.s, self.world
        S = shapes({k: v for k, v in s['shapes'].items() if k != 'help'})
        self.shapes, self.kinds = S, []
        for n, k in s['species'].items():
            if n == 'help' or k['share'] <= 0:
                continue
            A = tuple(mo.AreaAttack(S[a['shape']], a['chance'], a['damage'], a['spread'], a['aim'],
                                    a['reach'] if a['reach'] is not None else 7 if a['aim'] == 'target' else S[a['shape']].reach) for a in k['areas'])
            self.kinds.append(mo.Species(n, len(self.kinds), k['hp'], k['xp'], step_ms(k['speed'], s['map']['ground']), k['melee'], k['melee_spread'],
                                         round(k['turn_s'] * 1000), A, {t: f for t, f in k['factors'].items() if t != 'help'}))
        total = sum(s['species'][k.name]['share'] for k in self.kinds)
        self.shares, c = [], 0.
        for k in self.kinds:
            c += s['species'][k.name]['share'] / total
            self.shares.append(c)
        # Which of the marked tiles are used: always the first ones of one fixed order, the same number near every place, so that more points only add monsters
        groups: dict[str, list[int]] = {p: [] for p in sorted(w.places)}
        for i in w.births:
            groups[w.nearest_place(i)].append(i)
        for n, g in enumerate(groups.values()):
            stream(0, 'points', n).shuffle(g)
        order = [g[r] for r in range(max(map(len, groups.values()), default=0)) for g in groups.values() if r < len(g)]
        self.points = order[:M['points']]
        self.respawn, self.jitter, self.blocked_by_players = M['respawn_s'] * 1000, M['respawn_jitter'], M['blocked_by_players']
        self.awake: dict[int, mo.Monster] = {}
        self.asleep: dict[int, mo.Monster] = {}

    def _players(self) -> None:
        s = self.s
        known = spells({k: v for k, v in s['spells'].items() if k != 'help'}, self.shapes)
        self.players: list[pl.Player] = []
        for n, p in s['players'].items():
            if n == 'help':
                continue
            f, D, R, N = p['follow'], p['delay'], p['heal_delay'], len(self.players)
            self.players.append(pl.Player(
                name=n, number=N, vocation=p['vocation'], hp_max=p['hp'], mana_max=p['mana'], taken=p['taken'], factor=p['damage'], step=p['step_ms'],
                leader=n == s['leader']['who'],
                attacks=[pl.Attack(known[a['spell']], a['min_targets'], a['when'], a['aim'] or known[a['spell']].aim) for a in p['attack']],
                heals=[pl.Heal(known[h['spell']], h['who'], h['below'], round(h['every_s'] * 1000)) for h in p['heal']],
                potions=[pl.Potion(q['name'], q['hp'], q['mana'], q['hp_below'], q['mana_below']) for q in p['potions']],
                auto=known[p['auto']] if p['auto'] else None, auto_every=round(p['auto_every_s'] * 1000),
                cooldowns={k: round(v * 1000) for k, v in p['cooldowns'].items() if k != 'help'},
                life_leech=p['leech']['life'] / 100, mana_leech=p['leech']['mana'] / 100, delay=(D['median_s'], D['spread']), heal_delay=(R['median_s'], R['spread']),
                distance=f['distance'], nearer=f['nearer'], farther=f['farther'], w_distance=f['distance_weight'], w_straight=f['straight'], w_avoid=f['avoid'],
                leave_delay=f['leave_delay_s'] * 1000, settle_every=f['settle_every_s'] * 1000, tally=Tally(), heal_rng=stream(self.seed, 'heal', N),
                delay_rng=stream(self.seed, 'attack delay', N), heal_delay_rng=stream(self.seed, 'heal delay', N)))
        self.by_name = {p.name: p for p in self.players}
        self.leader = self.by_name[s['leader']['who']]
        for q in self.players:                                       # who has to look when q is hit
            q.carers = [p for p in self.players if p is q and p.potions or any(
                h.who == 'weakest' or q is (p if h.who == 'self' else self.leader if h.who == 'leader' else self.by_name[h.who]) for h in p.heals)]

    def _place(self) -> None:
        """The leader starts on the last place of the route, the members around him; the cave is full.  With a block ``start`` everybody is where it says."""
        w = self.world
        if self.s['start']:
            start.place(self)
        else:
            F = w.field(self.route[-1], 1, 20)
            tiles = sorted((i for i in range(w.size) if F[i] != FAR), key=lambda i: (F[i], i))
            for p, i in zip([self.leader, *(p for p in self.players if p is not self.leader)], tiles):
                p.i, p.goal = i, i
                self.busy[i] = 1
            for n in range(len(self.points)):
                self.birth((n, 1))
        self.at(0, pl.lead, self.leader)
        for p in self.players:
            self.wake_near(p)
            phase = stream(self.seed, 'phase', p.number)
            if p is not self.leader:
                self.at(phase.randrange(200), pl.follow, p)
            if p.attacks:
                self.at(phase.randrange(1000), pl.attack, p)
            if p.auto:
                self.at(phase.randrange(1000), pl.auto, p)
            if p.heals or p.potions:
                self.at(phase.randrange(1000), pl.heal, p)
        if self.s['leader']['challenge']:
            self.at(1000, Run.challenge_turn, None)
        self.at(1000, Run.sample, None)
        if self.film and self.s['start']:
            self.picture(None)                                       # the block itself, before anybody moves
        elif self.film:
            self.at(self.warm, Run.picture, None)

    # ---- queue ---------------------------------------------------------------------------------------------------------------

    def at(self, t: float, f, arg) -> None:
        self.order += 1
        heappush(self.queue, (t, self.order, f, arg))

    def go(self) -> None:
        q, end, pop = self.queue, self.end, heappop
        while q:
            t, _, f, arg = pop(q)
            if t > end:
                break
            self.t = t
            f(self, arg)
        self.t = end
        for c in self.cycles:
            c['lap'] = next((n for n, a in enumerate(self.laps) if a['start'] <= c['start'] and c['end'] <= a['end']), None)

    # ---- monsters ------------------------------------------------------------------------------------------------------------

    def birth(self, who: tuple[int, int]) -> None:
        """Life number ``life`` of spawn point ``n``: species and luck depend only on (seed, point, life)."""
        n, life = who
        i, w = self.points[n], self.world
        if self.busy[i]:
            i = next((j for j in w.around[i] if not self.busy[j]), 0)
        in_view = lambda p: abs(self.X[p.i] - self.X[i]) <= self.view_x and abs(self.Y[p.i] - self.Y[i]) <= self.view_y
        if not i or self.blocked_by_players and any(map(in_view, self.players)):
            self.at(self.t + 1000, Run.birth, who)
            return
        u = stream(self.seed, 'species', n, life).random()
        kind = next(k for k, c in zip(self.kinds, self.shares) if u < c or c == self.shares[-1])
        m = mo.Monster(n, life, kind, i, w.field(i, 1, self.way), stream(self.seed, 'fight', n, life), stream(self.seed, 'target', n, life))
        self.monster_at[i], self.busy[i], self.asleep[m.id] = m, 1, m
        for p in self.players:
            if p.i and self.sees_player(m, p):
                self.wake(m)
                break

    def sees_player(self, m: mo.Monster, p: pl.Player) -> bool:
        return m.near[p.i] != FAR and abs(self.X[p.i] - self.X[m.i]) <= self.view_x and abs(self.Y[p.i] - self.Y[m.i]) <= self.view_y

    def wake_near(self, p: pl.Player) -> None:
        i = p.i
        for m in [m for m in self.asleep.values() if m.near[i] != FAR and self.sees_player(m, p)]:
            self.wake(m)

    def wake(self, m: mo.Monster) -> None:
        """The first turn comes a moment later, at a time that belongs to this monster; so they do not all move at once."""
        del self.asleep[m.id]
        self.awake[m.id] = m
        first = self.t + stream(self.seed, 'wake', m.point, m.life).randrange(100, 700)
        m.awake, m.saw, m.think, m.melee_at, m.area_at, m.blocked = True, self.t, first, first, first + 1000, 0
        self.at(first, mo.act, m)

    def sleep(self, m: mo.Monster) -> None:
        """No player in view for some time: it stays where it is until somebody comes back."""
        del self.awake[m.id]
        self.asleep[m.id] = m
        m.awake, m.target, m.near = False, None, self.world.field(m.i, 1, self.way)
        if self.t >= self.warm and self.t - self.lost_at.get(m.id, -LAP_MS) >= LAP_MS:
            self.lost += 1                                           # once per lap, even if it woke again for a moment
            self.lost_at[m.id] = self.t

    def die(self, m: mo.Monster, p: pl.Player) -> None:
        self.monster_at[m.i], self.busy[m.i] = None, 0
        (self.awake if m.awake else self.asleep).pop(m.id)
        m.awake = False
        self.all_kills += 1
        if self.t >= self.warm:
            self.kills += 1
            self.xp += m.kind.xp
            p.tally.kills += 1
        u = stream(self.seed, 'respawn', m.point, m.life + 1).random()
        self.at(self.t + self.respawn * (1 + self.jitter * (2 * u - 1)), Run.birth, (m.point, m.life + 1))

    # ---- damage and healing --------------------------------------------------------------------------------------------------

    def cast(self, p: pl.Player, s, T: list, A: tuple[int, ...], centre: int) -> None:
        """Pay for the spell, start its cooldowns, and hit now or after its delay."""
        t = self.t
        p.casts += 1
        if s.group != 'auto':
            p.mana -= s.mana
            p.ready[s.words] = t + p.cooldowns.get(s.words, s.cooldown_s * 1000)
            if s.second_group:
                p.ready[s.second_group] = t + s.second_group_s * 1000
            p.group_at = t + round(s.group_s * 1000)
            p.auto_at = t + p.auto_every                             # an attack spell restarts the clock of the basic attack
        if t >= self.warm:
            y = p.tally
            q = y.spells.setdefault(s.words, [0, 0, 0., 0, 0])
            q[0] += 1
            if s.group != 'auto':
                y.mana_used += s.mana
                y.attacks += 1
                if p.last_attack is not None:
                    y.intervals.append(t - p.last_attack)
                p.last_attack = t
            if not s.delay_s:
                q[1] += len(T)
                if self.count_near(p.i, 3) >= 8:
                    q[3] += 1
                    q[4] += len(T)
        if self.film and t >= self.warm:
            self.show(p.name, s.group, A, p.i, s.words, len(T))
        luck = stream(self.seed, 'damage', p.number, p.casts)
        if s.delay_s:
            self.at(t + round(s.delay_s * 1000), Run.burst, (p, s, A, luck, self.count_near(centre, 3) >= 8))
        else:
            self.hit(p, s, T, luck)
        if s.heal_self:
            self.give(p, s.heal_self)
            self.share(p, s, p)
        pl.care(self, p)                                             # the spell cost mana

    def burst(self, what: tuple) -> None:
        """A delayed spell hits what stands there now."""
        p, s, A, luck, crowded = what
        T = [self.monster_at[j] for j in A if self.monster_at[j]]
        if self.t >= self.warm:
            q = p.tally.spells.setdefault(s.words, [0, 0, 0., 0, 0])
            q[1] += len(T)
            if crowded:
                q[3] += 1
                q[4] += len(T)
        self.show(p.name, 'burst', A, p.i, s.words, len(T))
        self.hit(p, s, T, luck)

    def hit(self, p: pl.Player, s, T: list, luck) -> None:
        if not T:
            return
        base, kind, spread, done = s.damage * p.factor * self.damage_factor, s.type, s.spread, 0.
        for m in T:
            d = base * m.kind.factors.get(kind, 1.) * (1 + spread * (2 * luck.random() - 1))
            done += d if d < m.hp else m.hp
            m.hp -= d
            if m.hp <= 0:
                self.die(m, p)
            elif not m.awake:
                self.wake(m)
        if self.t >= self.warm:
            self.damage += done
            p.tally.damage += done
            p.tally.spells.setdefault(s.words, [0, 0, 0., 0, 0])[2] += done
        n = len(T)
        part = done * (.1 * n + .9) / n                              # leech of an area hit, public formula of the wiki
        if p.life_leech and p.hp < p.hp_max:
            self.give(p, part * p.life_leech)
        if p.mana_leech:
            p.mana = min(p.mana_max, p.mana + part * p.mana_leech)

    def hurt(self, p: pl.Player, d: float) -> None:
        d *= p.taken * self.monster_damage
        p.hp -= d
        if self.t >= self.warm:
            p.tally.taken += d
            p.tally.lowest = min(p.tally.lowest, max(0., p.hp / p.hp_max))
        if p.hp <= 0:                                                # nobody dies here: life stays at 1 and the moment is counted once
            p.hp = 1.
            if not p.down:
                p.down = True
                if self.t >= self.warm:
                    p.tally.zero += 1
        for q in p.carers:
            pl.care(self, q)

    def give(self, p: pl.Player, v: float) -> float:
        v = min(v, p.hp_max - p.hp)
        p.hp += v
        if p.down and p.hp > .3 * p.hp_max:
            p.down = False
        if self.t >= self.warm:
            p.tally.healed += v
        return v

    def heal(self, p: pl.Player, s, q: pl.Player) -> None:
        t = self.t
        p.mana -= s.mana
        p.ready[s.words] = t + p.cooldowns.get(s.words, s.cooldown_s * 1000)
        p.heal_at = t + round(s.group_s * 1000)
        if t >= self.warm:
            p.tally.healthy[s.words] = p.tally.healthy.get(s.words, 0) + (q.hp >= .95 * q.hp_max)
        Q = [o for o in self.players if o.i in area(self.world, s.shape, p.i)] if s.shape else [q]
        for o in Q:                                                  # with a value of his own the caster gets that one, also in the circle of a mass heal
            if not (o is p and s.shape and s.heal_self):
                self.give(o, s.heal * (1 + s.spread * (2 * p.heal_rng.random() - 1)))
        if s.heal_self and (s.shape or q is not p):
            self.give(p, s.heal_self)
        self.share(p, s, q)
        if t >= self.warm:
            y = p.tally
            y.mana_used += s.mana
            y.spells.setdefault(s.words, [0, 0, 0., 0, 0])[0] += 1
            self.show(p.name, 'healing', (), p.i, s.words, q.name)

    def share(self, p: pl.Player, s, q: pl.Player | None) -> None:
        """One more member in reach gets a heal too: the one who misses most, not the one that was healed just now."""
        if s.heal_other:
            O = [o for o in self.players if o is not q and o.hp < o.hp_max and self.world.distance(p.i, o.i) <= (s.range or 7)]
            if O:
                self.give(min(O, key=lambda o: o.hp / o.hp_max), s.heal_other)

    def drink(self, p: pl.Player, q: pl.Potion) -> None:
        self.give(p, q.hp)
        p.mana = min(p.mana_max, p.mana + q.mana)
        if self.t >= self.warm:
            p.tally.potions[q.name] = p.tally.potions.get(q.name, 0) + 1
            self.show(p.name, 'potion', (), p.i, q.name, p.name)

    # ---- leader --------------------------------------------------------------------------------------------------------------

    def count_near(self, c: int, r: int) -> int:
        X, Y, x, y, n = self.X, self.Y, self.X[c], self.Y[c], 0
        for m in self.awake.values():
            if -r <= X[m.i] - x <= r and -r <= Y[m.i] - y <= r:
                n += 1
        return n

    def health_near(self, c: int, r: int) -> list[float]:
        """Health in % of the monsters within ``r`` tiles."""
        X, Y, x, y = self.X, self.Y, self.X[c], self.Y[c]
        return [100 * m.hp / m.kind.hp for m in self.awake.values() if -r <= X[m.i] - x <= r and -r <= Y[m.i] - y <= r]

    def behind(self) -> int:
        """Monsters that follow and are farther than the leader wants, but not lost."""
        c, near, far = self.leader.i, self.wait_behind, self.wait_lost
        X, Y, x, y, n, home = self.X, self.Y, self.X[c], self.Y[c], 0, self.world.field(self.goal, self.player_diagonal, pl.WALK)
        here = home[c]
        for m in self.awake.values():
            if m.target is None:
                continue
            dx, dy = abs(X[m.i] - x), abs(Y[m.i] - y)
            if near < (dx if dx > dy else dy) <= far and home[m.i] > here:
                n += 1
        return n

    def phase(self) -> str:
        """new_box: the leader just stopped, or the monsters near him are still healthy; old_box: later; walking: on the way."""
        if not self.in_box:
            return 'walking'
        b = self.s['new_box']
        if self.t - self.arrived_at <= b['age_s'] * 1000:
            return 'new_box'
        H = self.health_near(self.leader.i, 3)
        return 'new_box' if H and sum(H) / len(H) >= b['health'] else 'old_box'

    def arrive(self) -> None:
        self.in_box, self.arrived_at, self.box_most = True, self.t, 0
        self.visit += 1
        self.will, self.need, self.grown, self.seen = 0., stream(self.seed, 'leave', self.visit).expovariate(1.), None, []
        for p in self.players:                                       # nobody stands exactly right: one tile nearer or farther in some boxes
            u = stream(self.seed, 'stand', p.number, self.visit).random()
            p.wish = max(1, p.distance - (u < p.nearer) + (u >= 1 - p.farther))

    def wants_to_leave(self) -> bool:
        """One look per 0.1 s.  The rule ``by_health`` is a rate: chance p to leave within T seconds -> -ln(1 - p) / T per second, added up until
        it passes a level that belongs to this box visit.  So a variant that kills faster leaves a little earlier, not at another random time.

        The table is made as one counts it in a hunt: with this much health at a look he was gone within T seconds in p of the cases.  The health
        falls during these T seconds, so a rate from the health of this moment would count the fall twice.  The looks that this moment
        belongs to lie 0 to T seconds back; the health in the middle of them, T / 2 ago, gives the rate."""
        r, age = self.s['leader']['leave'], self.t - self.arrived_at
        if age <= LOOK_MS:                                           # as in the recordings: the most monsters of the first seconds, and when they are there
            n = self.count_near(self.leader.i, 3)
            if not self.grown or n > self.grown[1]:
                self.grown = age, n
            if age >= 1000:
                self.box_most = max(self.box_most, self.count_near(self.leader.i, 5))
        if r['rule'] == 'by_health':
            self.seen.append(sum(self.health_near(self.leader.i, r['tiles'])))
        if age < r['min_s'] * 1000:
            return False
        if age >= r['max_s'] * 1000:
            return True
        if r['rule'] == 'by_time':
            return age >= r['seconds'] * 1000
        if r['rule'] == 'by_count':
            return self.count_near(self.leader.i, r['tiles']) <= r['count']
        h = self.seen[max(0, len(self.seen) - 1 - round(r['within_s'] * 500 / pl.BEAT_MS))]
        p = next((p for top, p in r['table'] if top is None or h <= top), r['table'][-1][1])
        self.will += (inf if p >= 1 else -log(1 - p) / r['within_s'] * r['rate']) * pl.BEAT_MS / 1000
        return self.will >= self.need

    def leave(self) -> None:
        t, c = self.t, self.leader.i
        now = dict(t=t, kills=self.kills, xp=self.xp, damage=self.damage)
        box = self.s['route'][self.stop]
        if self.last_leave and self.last_leave['t'] >= self.warm:
            b, H = self.last_leave, self.health_near(c, 5)
            self.cycles.append(dict(lap=None, box=box, start=self.sec(b['t']), end=self.sec(t), cycle_s=(t - b['t']) / 1000,
                                    travel_s=(self.arrived_at - b['t']) / 1000, box_s=(t - self.arrived_at) / 1000,
                                    monsters=self.box_most, formed_s=self.grown[0] / 1000 if self.grown and self.grown[1] else None,
                                    alive=len(H), alive_health=sum(H) / len(H) if H else None,
                                    kills=self.kills - b['kills'], xp=self.xp - b['xp']))
        self.last_leave = now
        for at, row in self.now_seen:
            self.looks[row][0] += t - at <= 2000
            self.looks[row][1] += 1
        self.now_seen = []
        if self.stop == 0:
            b = self.lap_start
            if b and b['t'] >= self.warm:
                self.laps.append(dict(start=self.sec(b['t']), end=self.sec(t), seconds=(t - b['t']) / 1000, kills=self.kills - b['kills'], xp=self.xp - b['xp'],
                                      damage=self.damage - b['damage'], boxes=len(self.route)))
            self.lap_start = now
        self.stop = (self.stop + 1) % len(self.route)
        self.goal, self.in_box, self.left_at, self.waited, self.leader.towards = self.route[self.stop], False, t, 0, 0

    def challenge_turn(self, _) -> None:
        """The nearest monsters turn to the leader.  The spell does not know who looks at him already, so it often takes the same ones again."""
        c = self.s['leader']['challenge']
        L, hold = self.leader, self.t + c['hold_s'] * 1000
        near = sorted((max(abs(self.X[m.i] - self.X[L.i]), abs(self.Y[m.i] - self.Y[L.i])), m.id, m) for m in self.awake.values())
        for d, _, m in near[:c['count']]:
            if d <= c['tiles']:
                m.target, m.held = L, hold
        self.at(self.t + c['every_s'] * 1000, Run.challenge_turn, None)

    def push(self, p: pl.Player, F: bytearray) -> bool:
        """Watchdog: a player who is closed in for too long changes places with the creature on his way (``F``: field of his goal).  Counted, should be rare."""
        i = p.i
        j = min((j for j in self.world.around[i] if self.busy[j]), key=lambda j: (F[j], j), default=0)
        if not j or F[j] >= F[i]:
            return False
        m = self.monster_at[j]
        if m:
            self.monster_at[i], self.monster_at[j], m.i = m, None, i
        else:
            next(q for q in self.players if q.i == j).i = i
        p.i = j
        if self.t >= self.warm:
            self.pushes += 1
        self.wake_near(p)
        return True

    def stand_tiles(self, c: int, distance: int) -> list[tuple[int, int, bool]]:
        """(tile, distance, on a straight or diagonal line) of the tiles near the leader that fit a member who likes this distance."""
        k = 'stand', c, distance
        T = self.world.areas.get(k)
        if T is None:
            w, x, y, T = self.world, self.X[c], self.Y[c], []
            F, r = w.field(c, 1, 20), distance + 2
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    d, j = max(abs(dx), abs(dy)), w.at(x + dx, y + dy)
                    if d and w.floor[j] and F[j] <= d + 3 and w.sees(c, j):
                        T.append((j, d, not dx or not dy))
            w.areas[k] = T
        return T

    # ---- measurements --------------------------------------------------------------------------------------------------------

    def sec(self, t: float) -> float:
        return round((t - self.warm) / 1000, 3)

    def sample(self, _) -> None:
        """Once a second: health, and where the members stand while the leader is in a box (from 3 s on)."""
        self.at(self.t + 1000, Run.sample, None)
        if self.t < self.warm:
            return
        self.samples += 1
        self.near_sum += self.count_near(self.leader.i, 7)
        box = self.in_box and self.t - self.arrived_at >= 3000
        self.box_samples += box
        if self.in_box and self.t - self.arrived_at >= 4000:
            self.now_seen.append((self.t, bisect_left(metrics.HEALTH, sum(self.health_near(self.leader.i, 3)))))
        c, w = self.leader.i, self.world
        for p in self.players:
            y = p.tally
            y.below70 += p.hp < .7 * p.hp_max
            y.below50 += p.hp < .5 * p.hp_max
            if box:
                near, x0, y0 = [0, 0, 0, 0], self.X[p.i], self.Y[p.i]
                for m in self.awake.values():
                    dx, dy = abs(self.X[m.i] - x0), abs(self.Y[m.i] - y0)
                    if dx <= 3 and dy <= 3:
                        near[0] += 1
                        near[1] += dx <= 1 and dy <= 1
                        near[2] += dx * dx + dy * dy <= 5
                        near[3] += dx * dx + dy * dy <= 10
                y.near3 += near[0]
                y.adjacent += near[1]
                if near[0] >= 8:
                    y.crowd = [a + b for a, b in zip(y.crowd, (1, *near[1:]))]
                if p is not self.leader:
                    d = w.distance(p.i, c)
                    y.distance[d] = y.distance.get(d, 0) + 1
                    y.straight += self.X[p.i] == self.X[c] or self.Y[p.i] == self.Y[c]

    def show(self, who: str, kind: str, A: tuple[int, ...], i: int, spell: str = '', targets: int | str = 0) -> None:
        if self.film and self.t >= self.warm:
            self.film['casts'].append(dict(t=self.sec(self.t), who=who, spell=spell, kind=kind, x=self.X[i], y=self.Y[i],
                                           tiles=[[self.X[j], self.Y[j]] for j in A], targets=targets))

    def picture(self, _) -> None:
        X, Y, P = self.X, self.Y, [(self.X[p.i], self.Y[p.i]) for p in self.players]
        M = [[m.id, X[m.i], Y[m.i], max(.1, round(100 * m.hp / m.kind.hp, 1)), m.kind.number] for D in (self.awake, self.asleep) for m in D.values()
             if any(abs(X[m.i] - x) <= 12 and abs(Y[m.i] - y) <= 9 for x, y in P)]
        self.film['frames'].append(dict(t=self.sec(self.t), leader='box' if self.in_box else 'walking',
                                        players=[[x, y, round(p.hp), round(p.mana)] for (x, y), p in zip(P, self.players)], monsters=M,
                                        damage=[round(p.tally.damage) for p in self.players]))
        n = len(self.film['frames'])
        self.at(self.warm + n * 1000 / self.film['fps'], Run.picture, None)


def run(scenario: dict | str, seed: int = 1, minutes: float = 30., warmup: float = 5., record: int | None = None) -> Result:
    """Play one hunt: ``warmup`` minutes that are not counted (the cave starts full, the first lap is not normal), then ``minutes`` that are.

    A scenario with a block ``start`` has no warm-up: the first instant is the one of the block.  ``scenario``: a name, or a dict from ``scenario.load``.
    ``record``: pictures per second for a replay or an export, None = no pictures."""
    s = check(scenario) if isinstance(scenario, dict) else load(scenario)
    if minutes <= 0 or warmup < 0:
        raise ValueError('minutes must be above 0 and warmup not below 0')
    if s['start']:
        warmup = 0.
    r = Run(s, seed, minutes, warmup, record)
    r.go()
    return Result(metrics.summary(r), r.cycles, r.laps, s['name'], seed, minutes, warmup, r.film)
