"""What one run says: a flat dict of numbers.  ``KEYS`` explains every name; a value that had no sample is left out, it is not zero."""
from __future__ import annotations

from statistics import mean, median, stdev

HEALTH = 50, 100, 200, 300, 450                                      # health of all monsters near the leader together, in %: the rows of the leave table

KEYS = {
    'kills_per_h': 'monsters killed per hour',
    'xp_per_h': 'experience of the killed monsters per hour, without any bonus and before it is shared',
    'damage_per_h': 'damage of all players per hour; the last hit counts only the health that was left',
    'damage_taken_per_h': 'damage that all players took per hour',
    'healed_per_h': 'health that all players got back per hour (spells, potions, leech), without the part above full health',
    'potions_per_h': 'potions of all players per hour',
    'zero_health_per_h': 'times per hour that a player reached zero health; nobody dies in the simulator, use it only to compare variants',
    'laps': 'full laps in the measured time',
    'laps_per_h': '3600 / mean seconds of a full lap',
    'kills_per_lap': 'mean over the full laps',
    'lap_variation_pct': 'standard deviation of the kills per hour of single laps, in % of their mean (3 laps or more)',
    'cycle_s': 'mean seconds from leaving a box to leaving the next one',
    'travel_s': 'mean seconds from leaving a box to stopping in the next one',
    'travel_median_s': 'median of the same',
    'box_s': 'mean seconds in a box',
    'box_median_s': 'median of the same',
    'box_monsters': 'most monsters within 5 tiles of the leader from 1 to 6 s after he stopped, mean over the boxes',
    'box_formed_s': 'median seconds from the stop to the first moment with the most monsters within 3 tiles (looked for in the first 6 s)',
    'alive_at_exit': 'monsters within 5 tiles when the leader leaves, mean over the boxes',
    'alive_health_pct': 'their mean health in %',
    'kills_per_cycle': 'mean kills from leaving a box to leaving the next one',
    'in_box_pct': 'share of the time that the leader stands in a box',
    'monsters_near': 'awake monsters within 7 tiles of the leader, mean over the time',
    'left_behind_per_lap': 'monsters that were awake and lost sight of all players, per lap (each one once per lap)',
    'pushes_per_h': 'times that the watchdog freed a player who was closed in by monsters',
    '<player>.damage_per_h': 'damage of this player per hour',
    '<player>.damage_share_pct': 'share of the damage of the party',
    '<player>.damage_taken_per_h': 'damage that this player took per hour, after his factor taken',
    '<player>.healed_per_h': 'health this player got back (spells of anybody, potions, leech)',
    '<player>.kills_per_h': 'last hits',
    '<player>.zero_health_per_h': 'see zero_health_per_h',
    '<player>.below_70_pct': 'share of the time with less than 70 % health',
    '<player>.below_50_pct': 'share of the time with less than 50 % health',
    '<player>.lowest_health_pct': 'lowest health of the whole run in %; a longer run goes lower, so compare only runs of the same length',
    '<player>.potions_per_h': 'potions of this player per hour',
    '<player>.mana_per_h': 'mana spent on spells',
    '<player>.attacks_per_h': 'attack spells per hour',
    '<player>.attack_interval_s': 'median time between two attack spells, gaps above 5 s left out',
    '<player>.adjacent': 'monsters beside the player, mean of one sample per second while the leader is in a box for 3 s or more',
    '<player>.near_3': 'monsters within 3 tiles of the player, mean of the same samples',
    '<player>.adjacent_8': 'monsters beside the player, only the samples with 8 or more monsters within 3 tiles of him',
    '<player>.circle21_8': 'monsters in the circle of 21 tiles around the player, same samples as adjacent_8',
    '<player>.circle37_8': 'monsters in the circle of 37 tiles around the player, same samples as adjacent_8',
    '<player>.distance_<n>_pct': 'share of the same samples in which the player is n tiles from the leader (n = 1 to 6)',
    '<player>.straight_pct': 'share of the same samples in the same row or column as the leader',
    '<player>.leave_50_pct': 'only the leader: the leave table, counted in the simulation. One look per second from 4 s after the stop; share of the looks with at '
                             'most 50 % health of all monsters within 3 tiles together after which he left within 2 s',
    **{f'<player>.leave_{b}_pct': f'the same for more than {a} and at most {b} % health' for a, b in zip(HEALTH, HEALTH[1:])},
    '<player>.leave_more_pct': f'the same for more than {HEALTH[-1]} % health',
    '<player>.<spell>.casts_per_h': 'casts per hour; auto knight, auto paladin and auto monk are the basic attacks',
    '<player>.<spell>.targets': 'monsters hit per cast',
    '<player>.<spell>.targets_8': 'monsters hit per cast, only casts with 8 or more monsters within 3 tiles of the caster (delayed spells: of the centre)',
    '<player>.<spell>.damage_per_cast': 'damage of one cast on all monsters together, capped by the health that was left',
    '<player>.<spell>.damage_per_hit': 'damage per monster hit, capped by the health that was left',
    '<player>.<spell>.at_95_pct': 'healing spells: share of the casts that came when the healed player had 95 % health or more',
}


def explain(key: str) -> str:
    """The text of ``KEYS`` for a real name such as ``paladin.exori dir moe.targets``."""
    if key in KEYS:
        return KEYS[key]
    p = key.split('.')
    if len(p) == 3:
        return KEYS.get(f'<player>.<spell>.{p[2]}', '')
    last = p[-1]
    return KEYS.get('<player>.distance_<n>_pct' if last.startswith('distance_') else f'<player>.{last}', '')


def summary(r) -> dict[str, float]:
    h = (r.end - r.warm) / 3.6e6
    out: dict[str, float | None] = {}
    P = [(p.name, p.tally) for p in r.players]
    per = lambda v: v / h
    out |= {'kills_per_h': per(r.kills), 'xp_per_h': per(r.xp), 'damage_per_h': per(r.damage), 'damage_taken_per_h': per(sum(y.taken for _, y in P)),
            'healed_per_h': per(sum(y.healed for _, y in P)), 'potions_per_h': per(sum(sum(y.potions.values()) for _, y in P)),
            'zero_health_per_h': per(sum(y.zero for _, y in P)), 'laps': len(r.laps)}
    if L := r.laps:
        k = [3600 * a['kills'] / a['seconds'] for a in L]
        out |= {'laps_per_h': 3600 / mean(a['seconds'] for a in L), 'kills_per_lap': mean(a['kills'] for a in L)}
        if len(L) >= 3 and mean(k):
            out['lap_variation_pct'] = 100 * stdev(k) / mean(k)
    if C := r.cycles:
        out |= {k: mean(c[k] for c in C) for k in ('cycle_s', 'travel_s', 'box_s')}
        out |= {k: mean(c[n] for c in C) for k, n in (('box_monsters', 'monsters'), ('alive_at_exit', 'alive'), ('kills_per_cycle', 'kills'))}
        out |= {'travel_median_s': median(c['travel_s'] for c in C), 'box_median_s': median(c['box_s'] for c in C)}
        if F := [c['formed_s'] for c in C if c['formed_s'] is not None]:
            out['box_formed_s'] = median(F)
        if H := [(c['alive'], c['alive_health']) for c in C if c['alive']]:
            out['alive_health_pct'] = sum(n * v for n, v in H) / sum(n for n, _ in H)
        out['in_box_pct'] = 100 * sum(c['box_s'] for c in C) / sum(c['cycle_s'] for c in C)
    if r.samples:
        out['monsters_near'] = r.near_sum / r.samples
    if L:
        out['left_behind_per_lap'] = r.lost / (h * out['laps_per_h'])
    out['pushes_per_h'] = per(r.pushes)
    for n, y in P:
        q = {'damage_per_h': per(y.damage), 'damage_share_pct': 100 * y.damage / r.damage if r.damage else None,
             'damage_taken_per_h': per(y.taken), 'healed_per_h': per(y.healed), 'kills_per_h': per(y.kills), 'zero_health_per_h': per(y.zero), 'lowest_health_pct': 100 * y.lowest,
             'potions_per_h': per(sum(y.potions.values())), 'mana_per_h': per(y.mana_used), 'attacks_per_h': per(y.attacks)}
        if r.samples:
            q |= {'below_70_pct': 100 * y.below70 / r.samples, 'below_50_pct': 100 * y.below50 / r.samples}
        if I := [i for i in y.intervals if i <= 5000]:
            q['attack_interval_s'] = median(I) / 1000
        if B := r.box_samples:
            q |= {'adjacent': y.adjacent / B, 'near_3': y.near3 / B}
            if y.crowd[0]:
                q |= {k: v / y.crowd[0] for k, v in zip(('adjacent_8', 'circle21_8', 'circle37_8'), y.crowd[1:])}
            if n != r.leader.name:
                q |= {f'distance_{d}_pct': 100 * y.distance.get(d, 0) / B for d in range(1, 7)}
                q['straight_pct'] = 100 * y.straight / B
        if n == r.leader.name:
            q |= {f'leave_{b}_pct': 100 * gone / k for b, (gone, k) in zip((*HEALTH, 'more'), r.looks) if k}
        for w, (casts, targets, damage, casts8, targets8) in y.spells.items():
            q[f'{w}.casts_per_h'] = per(casts)
            if casts and w in y.healthy:
                q[f'{w}.at_95_pct'] = 100 * y.healthy[w] / casts
            if damage or targets:
                q[f'{w}.targets'] = targets / casts if casts else None
                q[f'{w}.damage_per_cast'] = damage / casts if casts else None
                q[f'{w}.damage_per_hit'] = damage / targets if targets else None
                q[f'{w}.targets_8'] = targets8 / casts8 if casts8 else None
        out |= {f'{n}.{k}': v for k, v in q.items()}
    return {k: float(v) for k, v in out.items() if v is not None}
