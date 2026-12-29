# Examples

Six comparisons with `party-circuit`, version 0.2.0: seeds 201 to 230 (not used for the fit or the validation), 30 minutes after 5 minutes of warm-up. They are
results of an invented cave with one kind of party. In that version 18 of the 39 checks against recorded hunts that were not used for the fit fail (now 20, [VALIDATION.md](VALIDATION.md)), and damage
taken was not checked. The examples were not run again with version 0.3.0, where the party takes about 2.5 times the damage.

Tables: mean difference of the 30 pairs against the base, 95 % range in brackets. `ns` (no effect shown) is followed by the smallest effect that 80 % of such
comparisons would find. The commands also print the new value, the pairs up, down and same, and all party metrics. `--metric "druid.*"` adds the values of one
player.

## 1. Leave rate of the leader

`leader.leave.rate` multiplies the chance per second that the knight leaves a box.

    hunt-sim compare party-circuit --seeds 201-230 --set leader.leave.rate=2
    hunt-sim compare party-circuit --seeds 201-230 --set leader.leave.rate=0.5

| metric | base | rate 2 | rate 0.5 |
|---|---|---|---|
| kills_per_h | 2,105 | +0.6 % (+0.3 to +1.0) | -2.3 % (-2.6 to -2.0) |
| laps_per_h | 16.5 | +1.0 % (+0.4 to +1.5) | -2.9 % (-3.4 to -2.4) |
| kills_per_lap | 128 | -0.2 % (-0.7 to +0.3), ns 0.7 % | +0.6 % (+0.2 to +0.9) |
| box_s | 10.2 | -10.2 % (-10.9 to -9.5) | +15.9 % (+15.0 to +16.9) |
| travel_s | 11.6 | +7.1 % (+5.9 to +8.3) | -8.6 % (-9.5 to -7.7) |
| alive_at_exit | 5.91 | +24.1 % (+22.4 to +25.9) | -28.3 % (-29.7 to -26.8) |
| damage_taken_per_h | 8,250,510 | -1.4 % (-2.3 to -0.4) | +0.4 % (-0.4 to +1.1), ns 1.1 % |

With rate 2, 0.8 of the 1.0 seconds saved in a box are lost again by waiting for the monsters that follow. To see 0.6 % in the game with 4 % variation between
laps, 699 laps with and 699 without the change are needed (`hunt-sim power --sd 4 --effect 0.6`).

## 2. Damage of the party +10 %

    hunt-sim compare party-circuit --seeds 201-230 --set "damage_factor*=1.1"

| metric | base | change |
|---|---|---|
| kills_per_h | 2,105 | +6.1 % (+5.7 to +6.5) |
| laps_per_h | 16.5 | +6.5 % (+6.0 to +7.1) |
| kills_per_lap | 128 | -0.2 % (-0.6 to +0.3), ns 0.6 % |
| box_s | 10.2 | -8.8 % (-9.5 to -8.0) |
| travel_s | 11.6 | -4.0 % (-5.1 to -2.9) |
| damage_taken_per_h | 8,250,510 | -4.1 % (-5.0 to -3.2) |
| potions_per_h | 4,400 | -7.8 % (-8.4 to -7.2) |

More than half of a round is the way between the boxes, which gets only 4.0 % shorter.

## 3. Delay of the attack spells

Median of `delay` set to 0.05 s, for the druid (0.18 s in the scenario) and for all five (0.15 to 0.29 s). Network delay is part of it, so this is a limit.

    hunt-sim compare party-circuit --seeds 201-230 --set players.druid.delay.median_s=0.05
    hunt-sim compare party-circuit --seeds 201-230 --set "players.*.delay.median_s=0.05"

| metric | base | druid | all five |
|---|---|---|---|
| kills_per_h | 2,105 | +0.9 % (+0.6 to +1.2) | +4.8 % (+4.4 to +5.2) |
| damage_per_h | 63,144,866 | +1.0 % (+0.7 to +1.3) | +4.8 % (+4.5 to +5.2) |
| laps_per_h | 16.5 | | +4.9 % (+4.4 to +5.4) |
| druid.damage_per_h | 10,448,461 | +6.7 % (+6.1 to +7.4) | |
| druid.attacks_per_h | 1,632 | +7.0 % (+6.9 to +7.1) | +6.8 % (+6.8 to +6.9) |
| knight.attacks_per_h | 1,620 | | +5.4 % (+5.2 to +5.6) |
| paladin.attacks_per_h | 1,548 | | +12.6 % (+12.5 to +12.8) |
| sorcerer.attacks_per_h | 1,559 | | +6.3 % (+6.1 to +6.4) |
| monk.attacks_per_h | 1,620 | | +6.7 % (+6.5 to +6.8) |

The druid deals about a sixth of the damage of the party. With the change for the druid only, no effect on the damage of the other four is shown (ns 0.6 to 1.0 %).

## 4. Delayed ground spell

`exevo tempo mas san` only in a new box (base), always or never. Its damage was not measured ([DATA.md](DATA.md)), so the comparison is made with 1,500 (assumed)
and 2,100 per monster.

    hunt-sim compare party-circuit --seeds 201-230 --set "players.paladin.attack[0].when=always"
    hunt-sim compare party-circuit --seeds 201-230 --set "players.paladin.attack[0].when=never"
    hunt-sim compare party-circuit --seeds 201-230 --both "+spells.exevo tempo mas san.damage=2100" --set "players.paladin.attack[0].when=always"
    hunt-sim compare party-circuit --seeds 201-230 --both "+spells.exevo tempo mas san.damage=2100" --set "players.paladin.attack[0].when=never"

| metric | damage | base | always | never |
|---|---|---|---|---|
| kills_per_h | 1,500 | 2,105 | -0.3 % (-0.7 to +0.1), ns 0.6 % | -0.4 % (-0.7 to +0.0), ns 0.5 % |
| kills_per_h | 2,100 | 2,115 | -0.3 % (-0.6 to +0.1), ns 0.5 % | -0.9 % (-1.1 to -0.5) |
| damage_per_h | 1,500 | 63,144,866 | -0.3 % (-0.7 to +0.1), ns 0.5 % | -0.3 % (-0.6 to -0.0) |
| paladin.damage_per_h | 1,500 | 17,939,152 | -1.5 % (-2.1 to -0.9) | -1.7 % (-2.1 to -1.2) |
| paladin.damage_per_h | 2,100 | 18,566,564 | -1.9 % (-2.5 to -1.4) | -5.0 % (-5.4 to -4.5) |
| casts of the spell per hour | 1,500 | 144 | +14.5 % (+12.8 to +16.2) | |
| monsters hit by the spell | 1,500 | 7.74 | -29.4 % (-31.5 to -27.4) | |

The result for the party depends on the assumed damage. For the damage of the paladin, "only in a new box" is best with both values.

## 5. Distance of the paladin

Base: 2 tiles. The share of boxes with one tile nearer or farther is switched off in both variants. Command for distance 1; 3 and 4 in the same way:

    hunt-sim compare party-circuit --seeds 201-230 --both players.paladin.follow.nearer=0 --both players.paladin.follow.farther=0 --set players.paladin.follow.distance=1

| metric | base | distance 1 | distance 3 | distance 4 |
|---|---|---|---|---|
| kills_per_h | 2,105 | -0.3 % (-0.8 to +0.1), ns 0.6 % | -1.3 % (-1.7 to -1.0) | -2.6 % (-2.9 to -2.3) |
| paladin.damage_per_h | 18,005,791 | +1.7 % (+1.2 to +2.2) | -5.7 % (-6.2 to -5.1) | -9.7 % (-10.2 to -9.2) |
| paladin.adjacent | 3.04 | +20.5 % (+18.8 to +22.3) | -64.7 % (-65.9 to -63.6) | -69.0 % (-70.2 to -67.8) |
| paladin.damage_taken_per_h | 1,208,902 | +9.6 % (+7.5 to +11.8) | -16.1 % (-18.7 to -13.4) | -12.1 % (-14.8 to -9.1) |
| paladin.potions_per_h | 584 | +7.7 % (+5.7 to +9.8) | -11.3 % (-13.8 to -8.6) | -4.9 % (-7.8 to -1.7) |
| knight.adjacent | 6.01 | -6.5 % (-7.0 to -6.0) | | |
| knight.damage_per_h | 10,225,738 | -1.9 % (-2.5 to -1.3) | | |

At distance 3 and 4 the circle around the paladin (exevo mas san) reaches fewer monsters. At distance 1 the paladin takes a tile beside the knight.

The damage taken depends on the invented monsters: with more distance fewer areas and more melee hits reach the paladin. Per hour, seeds 201 to 210:

| distance | from melee hits | from areas | monsters that chose him, mean in a box |
|---|---|---|---|
| 2 | 320,000 | 903,000 | 0.55 |
| 3 | 471,000 | 564,000 | 0.79 |
| 4 | 624,000 | 460,000 | 1.00 |

With areas a quarter as often and melee hits twice as hard (`--both "species.*.areas[0].chance*=0.25" --both "species.*.melee*=2"`), distance 3 gives 21 % more
damage taken and 24 % more potions than distance 2, 1.7 % fewer kills and 6.2 % less damage dealt.

The simulator has too many monsters beside the knight, the paladin, the monk and the druid, which also affects this comparison.

## 6. No waiting on the way

    hunt-sim compare party-circuit --seeds 201-230 --set leader.wait.max_s=0

| metric | base | change |
|---|---|---|
| kills_per_h | 2,105 | -0.2 % (-0.6 to +0.2), ns 0.6 % |
| laps_per_h | 16.5 | +32.1 % (+30.8 to +33.5) |
| kills_per_lap | 128 | -24.5 % (-25.4 to -23.7) |
| box_monsters | 12.8 | -13.3 % (-13.9 to -12.7) |
| left_behind_per_lap | 7.94 | +386.1 % (+368.1 to +406.1) |
| damage_taken_per_h | 8,250,510 | +23.3 % (+22.1 to +24.6) |

Respawn time (90 s) and speed of the monsters (195 to 215) are not measured. The same comparison with other values in both variants:

    hunt-sim compare party-circuit --seeds 201-230 --both monsters.respawn_s=145 --set leader.wait.max_s=0
    hunt-sim compare party-circuit --seeds 201-230 --both "species.*.speed*=0.8" --set leader.wait.max_s=0

| in both variants | laps_per_h | kills_per_lap | kills_per_h | damage_taken_per_h |
|---|---|---|---|---|
| respawn 60 or 90 s | +32.1 % | -24.5 % | -0.2 % (-0.6 to +0.2) | +23.3 % (+22.1 to +24.6) |
| respawn 145 s | +71.5 % | -58.5 % | -28.4 % (-28.9 to -27.8) | -14.9 % (-15.8 to -14.0) |
| respawn 90 s, monsters 20 % slower | +35.1 % | -24.7 % | +1.7 % (+1.1 to +2.2) | +25.5 % (+24.6 to +26.5) |

Without waiting a lap takes 165 seconds. More laps, fewer kills per lap and more monsters left behind hold in every variant; kills per hour and damage taken depend
on the two values. The recordings only show that the respawn is shorter than 184 seconds ([DATA.md](DATA.md)). Monsters left behind do not agree with the
recordings.

## Statistics

* The number of runs makes a small effect visible. Pairs on the same seed help little: the correlation of `kills_per_h` within a pair was -0.06 to +0.50 in 13
  comparisons (median 0.25). Without pairs the median comparison needs 1.3 times as many runs.
* `hunt-sim compare` prints 23 to 25 ranges here, and each one misses the true value about once in 20. Choose the metric before the run; here it was `kills_per_h`.
* Do not use the two ranges that end at zero (`never` with 1,500 in example 4).
