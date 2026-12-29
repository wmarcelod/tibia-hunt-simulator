import json
import os
import subprocess
import sys
import time
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path

import pytest

from tibia_hunt_sim import engine, metrics
from tibia_hunt_sim.engine import Run, run
from tibia_hunt_sim.scenario import check, load, with_changes
from tibia_hunt_sim.spells import spells
from tibia_hunt_sim.validate import targets

PARTY = load('party-circuit')
ROOM = ['#' * 21, *['#' + '.' * 19 + '#'] * 3, '#...A..*.*.*....B...#', *['#' + '.' * 19 + '#'] * 3, '#' * 21]


def small(**more) -> dict:
    """One knight in a room with three beasts between two places; ``more`` replaces whole blocks."""
    return check({
        'format': 1, 'name': 'small', 'map': {'rows': ROOM}, 'route': ['A', 'B'],
        'species': {'Test Beast': {'hp': 5000, 'xp': 10, 'speed': 200, 'melee': 100}}, 'monsters': {'points': 3, 'respawn_s': 10},
        'leader': {'who': 'knight', 'leave': {'rule': 'by_count', 'count': 0, 'min_s': 1, 'max_s': 20}},
        'players': {'knight': {'vocation': 'knight', 'hp': 9000, 'mana': 1e6, 'step_ms': 100, 'auto': 'auto knight',
                               'attack': [{'spell': 'exori gran'}, {'spell': 'exori min'}]}}} | more)


def play(s: dict, seed: int = 1, minutes: float = 2., warmup: float = 0., each=None, every: int = 50) -> Run:
    """The whole hunt with a look at the state after every n-th event."""
    r = Run(check(s), seed, minutes, warmup)
    if each:
        at, n = r.at, [0]

        def counted(t, f, arg):
            n[0] += 1
            if n[0] % every == 0:
                each(r)
            at(t, f, arg)
        r.at = counted
    r.go()
    return r


@pytest.fixture(scope='module')
def party():
    return run(PARTY, seed=3, minutes=15, record=2)


# ---- the same seed, the same world -------------------------------------------------------------------------------------------

@pytest.mark.slow
def test_same_seed_same_result(party):
    again = run('party-circuit', seed=3, minutes=15)
    assert again.metrics == party.metrics and again.cycles == party.cycles and again.laps == party.laps, 'neither a second run nor the recording changes anything'
    assert run(PARTY, seed=4, minutes=3).metrics != run(PARTY, seed=5, minutes=3).metrics


@pytest.mark.slow
def test_same_result_in_another_process():
    code = "import json; from tibia_hunt_sim.engine import run; print(json.dumps(run('solo-loop', 7, 3).metrics))"
    src = str(Path(engine.__file__).parents[1])
    env = lambda h: os.environ | {'PYTHONPATH': src, 'PYTHONHASHSEED': h}
    out = [json.loads(subprocess.run([sys.executable, '-c', code], env=env(h), capture_output=True, text=True, check=True).stdout) for h in '12']
    assert out[0] == out[1] == run('solo-loop', 7, 3).metrics


def test_a_change_does_not_change_the_world():
    """A variant that casts other spells meets the same monster in life n of spawn point p, after the same rest, and draws the same leave levels."""
    def worlds(s):
        born, need, kinds = {}, {}, {}
        r = Run(s, 11, 6, 0)
        arrive, die = r.arrive, r.die

        def note(m, p):
            kinds[m.point, m.life] = m.kind.name
            at = r.at
            r.at = lambda t, f, who: (born.__setitem__(who, round(t - r.t, 6)), at(t, f, who))
            die(m, p)
            r.at = at

        def come():
            arrive()
            need[r.visit] = r.need
        r.die, r.arrive = note, come
        r.go()
        return kinds, born, need
    a, b = worlds(PARTY), worlds(with_changes(PARTY, ['players.paladin.attack[0].when=never', 'players.monk.delay.median_s=.05', 'damage_factor=1.2']))
    for one, two, least in zip(a, b, (150, 150, 10)):
        both = one.keys() & two.keys()
        assert len(both) >= least and all(one[k] == two[k] for k in both)


def test_more_points_only_add_monsters():
    a, b = Run(PARTY, 1, 1, 0), Run(with_changes(PARTY, 'monsters.points+=20'), 1, 1, 0)
    assert b.points[:len(a.points)] == a.points and len(b.points) == len(a.points) + 20


# ---- nothing gets lost -------------------------------------------------------------------------------------------------------

def test_board_and_health_add_up():
    looks = []

    def look(r):
        everybody = [p.i for p in r.players] + [m.i for D in (r.awake, r.asleep) for m in D.values()]
        assert len(set(everybody)) == len(everybody), 'two creatures on one tile'
        assert sorted(everybody) == [i for i, b in enumerate(r.busy) if b]
        assert all(r.monster_at[m.i] is m and m.hp > 0 and r.world.floor[m.i] for D in (r.awake, r.asleep) for m in D.values())
        assert sum(m is not None for m in r.monster_at) == len(everybody) - len(r.players)
        assert all(0 < p.hp <= p.hp_max and 0 <= p.mana <= p.mana_max for p in r.players)
        looks.append(r.t)
    dead = Counter()
    s = with_changes(PARTY, 'monsters.damage=3')
    r = Run(s, 5, 6, 0)
    r.die = lambda m, p: (dead.update([m.kind.name]), Run.die(r, m, p))
    r.go()
    look(r)
    hp = {k.name: k.hp for k in r.kinds}
    lost = sum(hp[k] * n for k, n in dead.items()) + sum(m.kind.hp - m.hp for D in (r.awake, r.asleep) for m in D.values())
    assert r.damage == pytest.approx(lost, rel=1e-9) and r.kills == sum(dead.values()) > 100
    assert r.damage == pytest.approx(sum(p.tally.damage for p in r.players))
    play(s, 6, 3, each=look, every=200)
    assert len(looks) > 50


def test_no_deadlock_behind_bodies_that_cannot_die():
    """A corridor one tile wide, full of monsters that take no damage: the watchdog must get the leader through."""
    s = small(map={'rows': ['#' * 21, '#A' + '.*' * 8 + '.B#', '#' * 21]}, monsters={'points': 8, 'respawn_s': 10}, damage_factor=0,
              leader={'who': 'knight', 'leave': {'rule': 'by_time', 'seconds': 1, 'min_s': 1}, 'stuck_s': 1})
    r = run(s, 1, 10, 0)
    assert len(r.laps) >= 2 and r.metrics['pushes_per_h'] > 0 and r.metrics['kills_per_h'] == 0


@pytest.mark.slow
def test_whole_party_never_stops():
    for seed in 21, 22:
        c = run(PARTY, seed, 15).cycles
        assert len(c) >= 30 and max(x['cycle_s'] for x in c) < 90


# ---- rules of the game -------------------------------------------------------------------------------------------------------

def test_cooldowns_groups_and_basic_attack(party):
    by, last = defaultdict(list), {}
    for c in party.record['casts']:
        by[c['who'], c['kind']].append((c['t'], c['spell']))
    P = {p.name: p for p in Run(PARTY, 1, 1, 0).players}
    for n, p in P.items():
        A = by[n, 'attack']
        assert len(A) > 100
        for (t, a), (u, b) in zip(A, A[1:]):
            q = next(x.spell for x in p.attacks if x.spell.words == a)
            assert u - t >= q.group_s
        for t, w in A:
            q = next(x.spell for x in p.attacks if x.spell.words == w)
            for k in {w, q.second_group} - {''}:
                assert t - last.get((n, k), -99) >= (p.cooldowns.get(w, q.cooldown_s * 1000) / 1000 if k == w else q.second_group_s) - 1e-6
                last[n, k] = t
        for t, _ in by[n, 'auto']:                                   # 2 s after the last basic attack and after the last attack spell
            assert all(not .001 < t - u < 1.999 for u, _ in by[n, 'auto']) and all(not .001 < t - u < 1.999 for u, _ in A)


def test_spells_of_one_second_group_block_each_other():
    beams = [{'spell': w} for w in ('exevo gran vis lux', 'exevo max mort')]
    s = small(leader={'who': 'sorcerer', 'leave': {'rule': 'by_time'}}, damage_factor=.01,
              players={'sorcerer': {'vocation': 'sorcerer', 'hp': 1e5, 'mana': 1e6, 'step_ms': 100, 'attack': beams}})
    C = [(c['t'], c['spell']) for c in run(s, 1, 3, 0, record=1).record['casts'] if c['kind'] == 'attack']
    assert len(C) > 15 and min(b[0] - a[0] for a, b in zip(C, C[1:])) >= 6


@pytest.mark.parametrize('delay, gap', [(.5, 4.5), (1.5, 5.5)])
def test_the_delay_comes_after_every_wait(delay, gap):
    """One spell with a cooldown of 4 s: the next cast comes 4 s and one delay later, not at the end of the cooldown."""
    s = small(leader={'who': 'druid', 'leave': {'rule': 'by_time', 'seconds': 60, 'max_s': 60}}, damage_factor=0,
              players={'druid': {'vocation': 'druid', 'hp': 1e6, 'mana': 1e6, 'step_ms': 100, 'attack': [{'spell': 'exevo tera hur'}], 'delay': {'median_s': delay, 'spread': 0}}})
    t = [c['t'] for c in run(s, 1, 3, 0, record=1).record['casts'] if c['kind'] == 'attack' and c['t'] > 65]
    assert len(t) > 15 and sum(abs(b - a - gap) < .002 for a, b in zip(t, t[1:])) > .85 * (len(t) - 1), 'some looks fall into the walk to the next place'


def test_a_monster_keeps_its_turn():
    """One beast beside one player for 20 minutes, one turn in 2 s: 600 hits and 600 area attacks."""
    beast = {'hp': 5000, 'xp': 10, 'speed': 200, 'melee': 100, 'turn_s': 2, 'areas': [{'shape': 'circle-37', 'aim': 'self', 'chance': 1, 'damage': 1}]}
    s = small(map={'rows': ['#####', '#AB*#', '#####']}, species={'Test Beast': beast}, monsters={'points': 1, 'respawn_s': 10}, damage_factor=0)
    r, hits = Run(s, 1, 20, 0), []
    r.arrive()                                                       # he starts beside it and stays
    r.wants_to_leave = lambda: False
    r.hurt = lambda p, d: hits.append((d > 10, r.t))
    r.go()
    for kind in True, False:
        t = [t for k, t in hits if k is kind]
        assert 598 <= len(t) <= 600 and {b - a for a, b in zip(t, t[1:])} == {2000}


def test_attack_waits_for_enough_monsters(party):
    least = min(a['min_targets'] for a in PARTY['players']['paladin']['attack'] if a['spell'] == 'exevo mas san')
    n = [c['targets'] for c in party.record['casts'] if c['spell'] == 'exevo mas san']
    assert len(n) > 50 and min(n) >= least - 1 and sum(k < least for k in n) < 3      # one monster can die in the same moment, by the basic attack


def test_delayed_spell_hits_what_is_there_three_seconds_later(party):
    C = [c for c in party.record['casts'] if c['spell'] == 'exevo tempo mas san']
    cast, burst = [c for c in C if c['kind'] == 'attack'], [c for c in C if c['kind'] == 'burst']
    assert len(cast) > 5 and all(any(abs(b['t'] - c['t'] - 3) < .01 and b['tiles'] == c['tiles'] for b in burst) for c in cast if c['t'] < 890)
    assert any(b['targets'] != c['targets'] for c in cast for b in burst if abs(b['t'] - c['t'] - 3) < .01)
    assert max(b['targets'] for b in burst) > 4
    frames = {f['t']: f['leader'] for f in party.record['frames']}
    assert all('box' in (frames[int(c['t'] * 2) / 2], frames[int(c['t'] * 2) / 2 + .5]) for c in cast), 'when: new_box is only cast in a box'


@pytest.mark.slow
def test_when_words():
    s = lambda w: with_changes(PARTY, f'players.paladin.attack[0].when={w}')
    n = {w: run(s(w), 2, m).metrics.get('paladin.exevo tempo mas san.casts_per_h', 0) for w, m in (('always', 12), ('new_box', 12), ('never', 2))}
    assert n['always'] > n['new_box'] > n['never'] == 0


# ---- healing: small worlds with a known answer --------------------------------------------------------------------------------

def ward(players: dict, places: dict, rows: list[str] | None = None, seed: int = 1, minutes: float = 1.) -> Run:
    """Players who stand still on these tiles of a room with one harmless beast far away.  Health is given in %, mana does not run out."""
    P = {n: {'vocation': 'druid', 'hp': 10000, 'mana': 1e6, 'step_ms': 100, 'heal_delay': {'median_s': .3, 'spread': 0}} | p for n, p in players.items()}
    s = small(map={'rows': rows or ['#' * 30, *['#' + '.' * 28 + '#'] * 9, '#AB' + '.' * 25 + '*#', '#' * 30]}, monsters={'points': 1, 'respawn_s': 10}, players=P,
              species={'Test Beast': {'hp': 5000, 'xp': 10, 'speed': 1, 'melee': 0}}, leader={'who': next(iter(P)), 'leave': {'rule': 'by_time'}})
    r = Run(s, seed, minutes, 0, record=1)
    r.queue = [q for q in r.queue if q[2] not in (engine.pl.lead, engine.pl.follow)]
    for p in r.players:
        r.busy[p.i] = 0
    for n, (x, y, health) in places.items():
        p = r.by_name[n]
        p.i, p.hp = r.world.at(x, y), health * p.hp_max / 100
        r.busy[p.i] = 1
    return r


def nursed(r: Run) -> list[tuple[float, str, str]]:
    r.go()
    return [(round(c['t'], 3), c['spell'], c['targets']) for c in r.film['casts'] if c['kind'] in ('healing', 'potion')]


SELF, BREW = {'spell': 'exura vita', 'who': 'self', 'below': 70}, {'name': 'brew', 'hp': 10, 'hp_below': 70}


@pytest.mark.parametrize('delay', [.3, 1.])
def test_heal_and_potion_come_one_delay_after_the_hit(delay):
    for seed in range(20):
        r = ward({'druid': {'heal': [SELF], 'potions': [BREW], 'heal_delay': {'median_s': delay, 'spread': 0}}}, {'druid': (5, 5, 100)}, seed=seed)
        hit = 20000 + 137 * seed
        r.at(hit, lambda run_, _: run_.hurt(run_.leader, 6000), None)
        first = nursed(r)[:2]
        assert {w for _, w, _ in first} == {'exura vita', 'brew'} and all(t == pytest.approx(hit / 1000 + delay) for t, _, _ in first)


def test_the_heal_delay_comes_after_every_cooldown():
    """Always in need: the next heal and the next potion come one second of cooldown and one delay later."""
    C = nursed(ward({'druid': {'hp': 1e6, 'heal': [SELF], 'potions': [BREW]}}, {'druid': (5, 5, 10)}))
    for word in 'exura vita', 'brew':
        t = [t for t, w, _ in C if w == word]
        assert len(t) > 40 and all(b - a == pytest.approx(1.3) for a, b in zip(t, t[1:]))


def test_weakest_is_the_weakest_in_reach():
    """The monk has less health than the knight.  Too far away he does not count; for a mass heal only its circle counts."""
    party = lambda spell: {'knight': {'hp': 1e6}, 'druid': {'heal': [{'spell': spell, 'who': 'weakest', 'below': 90}]}, 'monk': {'hp': 1e6}}
    for spell, monk, healed in (('exura sio', 5, 'monk'), ('exura sio', 15, 'knight'), ('exura gran mas res', 7, 'monk'), ('exura gran mas res', 9, 'knight')):
        C = nursed(ward(party(spell), {'knight': (4, 5, 60), 'druid': (5, 5, 100), 'monk': (monk, 5, 40)}))
        assert len(C) > 20 and {q for _, _, q in C} == {healed}, (spell, monk)
    assert not nursed(ward(party('exura gran mas res'), {'knight': (4, 5, 95), 'druid': (5, 5, 100), 'monk': (9, 5, 40)})), 'nobody in the circle needs it'


def test_a_friend_heal_also_heals_the_caster_and_one_more():
    """exura sio: the target, the caster, and the one who misses most of the others; never somebody out of reach."""
    spell = spells()['exura sio']
    r = ward({'knight': {'hp': 1e5}, 'druid': {'hp': 1e5}, 'monk': {'hp': 1e5}, 'paladin': {'hp': 1e5}},
             {'knight': (4, 5, 50), 'druid': (5, 5, 90), 'monk': (6, 5, 60), 'paladin': (20, 5, 10)})
    P = r.by_name
    r.heal(P['druid'], spell, P['knight'])
    got = {n: p.hp - h for (n, p), h in zip(P.items(), (5e4, 9e4, 6e4, 1e4))}
    assert abs(got['knight'] / spell.heal - 1) <= spell.spread and got['druid'] == spell.heal_self > 0 and got['monk'] == spell.heal_other > 0 and got['paladin'] == 0


@pytest.mark.parametrize('beat', [1.2, 5, 10])
def test_a_rhythm_holds_back_only_its_own_line(beat):
    """A drop of his own health between two beats is answered after one delay, later only when the last heal was less than a second ago.  The beats
    themselves have no delay."""
    for seed in range(20):
        r = ward({'knight': {}, 'druid': {'heal': [SELF, {'spell': 'exura sio', 'who': 'leader', 'below': 101, 'every_s': beat}], 'potions': [BREW]}},
                 {'knight': (4, 5, 100), 'druid': (5, 5, 100)}, seed=seed)
        hit = 20 + .617 * seed
        r.at(1000 * hit, lambda run_, _: run_.hurt(run_.by_name['druid'], 7000), None)
        C = nursed(r)
        sio = [t for t, w, _ in C if w == 'exura sio' and t < hit]
        assert len(sio) > 1 and all(b - a == pytest.approx(beat) for a, b in zip(sio, sio[1:]))
        assert next(t for t, w, _ in C if w == 'brew') == pytest.approx(hit + .3)
        assert next(t for t, w, _ in C if w == 'exura vita') == pytest.approx(max(hit, sio[-1] + 1) + .3)


@pytest.mark.parametrize('below, health, heals', [(100, 100, False), (80, 80, False), (80, 79.9, True), (101, 100, True)])
def test_below_means_less_than(below, health, heals):
    assert bool(nursed(ward({'druid': {'heal': [SELF | {'below': below}]}}, {'druid': (5, 5, health)}))) is heals


def test_single_heals_pass_walls_and_mass_heals_do_not():
    rows = ['#' * 30, *['#' + '.' * 28 + '#'] * 3, '#' + '.' * 9 + '#' * 5 + '.' * 14 + '#', '#AB' + '.' * 25 + '*#', '#' * 30]
    for spell, passes in ('exura sio', True), ('exura gran mas res', False):
        C = nursed(ward({'knight': {}, 'druid': {'heal': [{'spell': spell, 'who': 'leader', 'below': 90}]}}, {'knight': (12, 3, 50), 'druid': (12, 5, 100)}, rows))
        assert bool(C) is passes


def test_leech_counts_the_damage_that_was_dealt():
    """10 % life leech, one monster hit: a beast with 100 health gives 10 back, however hard the hit is."""
    for hp in 100, 1e6:
        s = small(species={'Test Beast': {'hp': hp, 'xp': 1, 'speed': 200, 'melee': 0}},
                  players={'knight': {'vocation': 'knight', 'hp': 9000, 'mana': 1e6, 'step_ms': 100, 'attack': [{'spell': 'exori gran'}], 'leech': {'life': 10}}})
        r = Run(s, 1, 1, 0)
        k, r.leader.hp = r.leader, 5000
        r.hit(k, k.attacks[0].spell, [next(iter(r.asleep.values()))], engine.stream(1, 'damage'))
        assert k.hp - 5000 == pytest.approx(r.damage / 10) and (r.damage == 100 or hp > 100 and r.damage > 900)


def test_healer_keeps_the_rhythm(party):
    t = [c['t'] for c in party.record['casts'] if c['spell'] == 'exura sio']
    gaps = [b - a for a, b in zip(t, t[1:])]
    assert min(gaps) >= 1.2 - 1e-6 and sum(g < 1.21 for g in gaps) / len(gaps) > .7


def test_no_death_but_counted():
    m = run(with_changes(PARTY, ['monsters.damage=12', 'players.druid.heal[1].below=1']), 1, 3).metrics
    assert m['zero_health_per_h'] > 0 and m['knight.below_50_pct'] > 0
    assert min(m[f'{p}.lowest_health_pct'] for p in PARTY['players'] if p != 'help') == 0


def test_challenge_takes_the_nearest_ones():
    """Three beasts stand 1, 3 and 5 tiles away: one is taken when count is 1, two when the count is larger, never the far one."""
    for count, taken in ((1, 1), (5, 2)):
        r = Run(small(leader={'who': 'knight', 'leave': {'rule': 'by_time'}, 'challenge': {'every_s': 2, 'tiles': 3, 'count': count, 'hold_s': 6}}), 1, 1, 0)
        M = sorted([*r.asleep.values(), *r.awake.values()], key=lambda m: m.id)
        for m in M:
            r.monster_at[m.i] = None
        for m, d in zip(M, (1, 3, 5)):
            m.i, m.target, m.held, m.awake = r.leader.i + d, None, 0, True
            r.monster_at[m.i], r.awake[m.id] = m, m
        for _ in range(2):                                           # the second time the same ones are the nearest again
            r.challenge_turn(None)
            assert [m.held > r.t for m in M] == [n < taken for n in range(3)]
            assert all(m.target is r.leader for m in M[:taken])


def test_members_keep_their_distance(party):
    m = party.metrics
    assert m['paladin.distance_2_pct'] > 45 and m['druid.distance_4_pct'] > 40 and m['druid.adjacent'] < 1 < m['paladin.adjacent']
    far = run(with_changes(PARTY, ['players.paladin.follow.distance=4', 'players.paladin.follow.nearer=0', 'players.paladin.follow.farther=0']), 3, 5).metrics
    assert far['paladin.distance_4_pct'] > 75 and far['paladin.adjacent'] < m['paladin.adjacent']


def test_members_leave_after_their_delay():
    r, moved = Run(with_changes(PARTY, 'players.monk.follow.leave_delay_s=2'), 1, 5, 0), []
    monk = r.by_name['monk']
    follow = engine.pl.follow

    def watch(run_, p):
        i = p.i
        follow(run_, p)
        if p is monk and not run_.in_box and run_.left_at and p.i != i:
            moved.append(run_.t - run_.left_at)
    engine.pl.follow = watch
    try:
        r.queue = [(t, n, watch if f is follow else f, a) for t, n, f, a in r.queue]
        r.go()
    finally:
        engine.pl.follow = follow
    assert moved and min(moved) >= 2000


# ---- when the leader leaves --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('health, chance', [([40], .85), ([90, 60], .7), ([90] * 3, .44), ([90] * 4, .115), ([100] * 8, .01)])
def test_leave_by_health_follows_the_table(health, chance):
    r = Run(PARTY, 1, 1, 0)
    r.health_near = lambda c, tiles: health
    gone, n = 0, 3000
    for visit in range(n):
        r.visit, r.t = visit, 0
        r.arrive()
        r.t = 4000
        gone += any(r.wants_to_leave() for _ in range(20))           # 20 looks of 0.1 s
    assert gone / n == pytest.approx(chance, abs=.03)


@pytest.mark.slow
def test_leave_table_measured_like_a_recording():
    """How often was he gone 2 s after a look with this much health?  Counted in the simulation as in the recordings, the recorded table must come
    out, although the health falls during the 2 s."""
    n = [[0, 0]] * 6
    for seed in range(41, 45):
        r = Run(PARTY, seed, 20, 1)
        r.go()
        n = [[a + c, b + d] for (a, b), (c, d) in zip(n, r.looks)]
    assert [top for top, _ in PARTY['leader']['leave']['table'][:-1]] == list(metrics.HEALTH) and all(b > 10 for _, b in n)
    for q, (gone, looks) in zip(targets()['leave_table'], n):
        chance = q['recorded'] / 100
        assert gone / looks == pytest.approx(chance, abs=.03 + 3 * (chance * (1 - chance) / looks) ** .5), q['key']


def test_other_leave_rules():
    boxes = lambda **k: [c['box_s'] for c in run(small(leader={'who': 'knight', 'leave': k}), 1, 4, 0).cycles]
    assert set(boxes(rule='by_time', seconds=7, min_s=1)) == {7.}
    assert max(boxes(rule='by_count', count=0, min_s=1, max_s=6)) <= 6.1 and min(boxes(rule='by_count', count=100, min_s=3)) == 3
    rate = {k: run(with_changes(PARTY, f'leader.leave.rate={k}'), 1, 6).metrics['box_s'] for k in (.3, 3)}
    assert rate[.3] > rate[3] + 2


def test_leader_waits_for_the_pull():
    a, b = (run(with_changes(PARTY, f'leader.wait.max_s={k}'), 1, 10).metrics for k in (10, 0))
    assert b['travel_s'] < a['travel_s'] / 2 and b['left_behind_per_lap'] > 3 * a['left_behind_per_lap']


# ---- what comes out ----------------------------------------------------------------------------------------------------------

def test_every_metric_is_explained(party):
    for r in party, run('solo-loop', 1, 3):
        assert all(metrics.explain(k) for k in r.metrics), [k for k in r.metrics if not metrics.explain(k)]
        assert all(isinstance(v, float) and v == v for v in r.metrics.values())
    assert metrics.explain('druid.nonsense') == metrics.explain('nonsense') == ''


def test_missing_is_not_zero():
    m = run(small(), 1, .2, 0).metrics
    assert 'laps_per_h' not in m and 'lap_variation_pct' not in m and m['laps'] == 0
    assert 'exevo mas san' not in ' '.join(m)


def test_cycles_and_laps_agree(party):
    assert len(party.laps) >= 2
    for n, a in enumerate(party.laps):
        C = [c for c in party.cycles if c['lap'] == n]
        assert len(C) == 10 and {c['box'] for c in C} == set(PARTY['route'])
        assert sum(c['cycle_s'] for c in C) == pytest.approx(a['seconds']) and sum(c['kills'] for c in C) == a['kills'] and sum(c['xp'] for c in C) == a['xp']
    m = party.metrics
    assert m['laps_per_h'] == pytest.approx(3600 * len(party.laps) / sum(a['seconds'] for a in party.laps))
    assert all(c['cycle_s'] == pytest.approx(c['travel_s'] + c['box_s']) and 0 <= c['formed_s'] <= 6 for c in party.cycles)
    assert sum(v for k, v in m.items() if k.endswith('.damage_share_pct')) == pytest.approx(100)
    assert sum(v for k, v in m.items() if k.count('.') == 1 and k.endswith('.kills_per_h')) == pytest.approx(m['kills_per_h'])


def test_warmup_is_not_counted():
    s = small()
    a, b = run(s, 1, 4, 0), run(s, 1, 2, 2)
    assert (b.minutes, b.warmup) == (2, 2) and b.metrics['kills_per_h'] * 2 < a.metrics['kills_per_h'] * 4
    assert min(c['start'] for c in b.cycles) >= 0
    for wrong in ((0, 1), (1, -1)):
        with pytest.raises(ValueError):
            run(s, 1, *wrong)


def test_recording(party):
    f = party.record
    assert json.loads(json.dumps(f)) == f
    assert (f['fps'], len(f['frames']), f['map']) == (2, 1801, PARTY['map']['rows'])
    assert [p['name'] for p in f['players']] == ['knight', 'paladin', 'druid', 'sorcerer', 'monk']
    assert [a['t'] for a in f['frames'][:3]] == [0, .5, 1] and {a['leader'] for a in f['frames']} == {'box', 'walking'}
    for a in f['frames'][::50]:
        places = [tuple(p[:2]) for p in a['players']] + [tuple(m[1:3]) for m in a['monsters']]
        assert len(set(places)) == len(places) and all(f['map'][y][x] != '#' for x, y in places)
        assert all(0 < m[3] <= 100 and m[4] < len(f['species']) for m in a['monsters'])
    assert {c['kind'] for c in f['casts']} == {'attack', 'auto', 'healing', 'potion', 'burst', 'monster area'}
    assert run('solo-loop', 1, 1).record is None


def test_the_cave_is_full_again_after_a_lap(party):
    a, b = (l['kills'] for l in party.laps[:2])
    assert abs(a - b) < .1 * a and a > .85 * PARTY['monsters']['points']


def test_speed():
    """The aim is 30 minutes in 25 s of one core; here 10 minutes with much room for a slow computer."""
    t = time.process_time()
    run(PARTY, 1, 10)
    assert time.process_time() - t < 12


def test_scenario_is_not_changed():
    s = deepcopy(PARTY)
    run(s, 1, .5, 0)
    assert s == PARTY
