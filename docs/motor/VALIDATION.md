# Validation

`party-circuit` compared with six recorded party hunts (one party, one place, 93 full laps, see [DATA.md](DATA.md)):

    hunt-sim validate                    # seeds 181-200, 30 minutes each; add --json for the numbers

| list | pass | meaning |
|---|---|---|
| inputs | 9 of 10 | the scenario was set from these values |
| leave table | 4 of 6 | also inputs: the rule by which the knight leaves a box, counted again in the simulation |
| fitted | 8 of 8 | `tools/calibrate.py` moved settings to meet them |
| held-out | 19 of 39 | not used for the fit. The engine was corrected while these values were in view |

Seeds 181 to 200 were not used for the fit. Version 0.2.0 had 21 of 39 held-out values, on seeds 161 to 180.

## Tolerances

`src/tibia_hunt_sim/data/targets.json` has every compared value with the recorded range, tolerance and sample. The tolerances were set before the fit and not
changed after a result. A test checks that each one follows from its rule:

| rule | tolerance |
|---|---|
| hunts | lowest and highest value of the single hunts, wider by half of that width on each side |
| stop | the same, at least 1 s wider: the moment of a stop is known to 1 or 2 s |
| standing | the same, at least 10 % of the middle wider: where somebody stands is known to about 1 s, and the cave is another one |
| pooled | one value for all hunts, 15 % up and down |

`3 hunts` are those in which all five players could be followed. ± is the standard deviation of single runs of 30 minutes.

## Fit

On seeds 1 to 8. Fitted settings of `party-circuit`:

| setting | value |
|---|---|
| `damage_factor` | 1.05 |
| `monsters.points` | 135 |
| `leader.wait` | `count` 2, `behind` 5, `max_s` 8 |
| `monsters.damage` | 1.9 |
| last two rows of `leader.leave.table` | 0.115 and 0.01, set by hand |

Version 0.3.0 changed the heals, the hits of the monsters, `taken` and the leech ([DATA.md](DATA.md#heals-and-damage-taken)). `monsters.damage` was then tried
again on seeds 1 to 6: 1.75, 1.9 and 2.05 give 37, 33 and 28 % for `druid.exura sio.at_95_pct` (recorded 34 %), so 1.9 stayed. The other settings were not fitted
again.

## Inputs

| value | recorded | tolerance | simulated | | sample |
|---|---|---|---|---|---|
| knight.attack_interval_s | 2.15 to 2.35 | 2.05 to 2.45 | 2.16 ± 0.0033 | pass | 6 hunts |
| paladin.attack_interval_s | 2.15 to 2.35 | 2.05 to 2.45 | 2.29 ± 0.0051 | pass | 6 hunts |
| druid.attack_interval_s | 2.15 to 2.35 | 2.05 to 2.45 | 2.18 ± 0.0031 | pass | 6 hunts |
| sorcerer.attack_interval_s | 2.15 to 2.35 | 2.05 to 2.45 | 2.18 ± 0.0026 | pass | 6 hunts |
| monk.attack_interval_s | 2.15 to 2.35 | 2.05 to 2.45 | 2.18 ± 0.0033 | pass | 6 hunts |
| paladin.distance_2_pct | 61 | 51.9 to 70.2 | 64.3 ± 4.5 | pass | 3,373 samples, 3 hunts |
| monk.distance_2_pct | 67 | 57.0 to 77.0 | 69.4 ± 6.6 | pass | 3,356 samples, 3 hunts |
| druid.distance_4_pct | 61 | 51.9 to 70.2 | 56.4 ± 4.2 | pass | 3,334 samples, 3 hunts |
| sorcerer.distance_3_pct | 34 | 28.9 to 39.1 | 41.5 ± 6.3 | FAIL | 3,312 samples, 3 hunts |
| sorcerer.distance_4_pct | 35 | 29.8 to 40.2 | 34.2 ± 5.3 | pass | 3,312 samples, 3 hunts |

## Leave table

| value | recorded | tolerance | simulated | | sample, 3 hunts |
|---|---|---|---|---|---|
| knight.leave_50_pct | 84 | 71.4 to 96.6 | 88.2 ± 13 | pass | 82 looks |
| knight.leave_100_pct | 82 | 69.7 to 94.3 | 84.3 ± 11 | pass | 154 looks |
| knight.leave_200_pct | 70 | 59.5 to 80.5 | 71.0 ± 5.5 | pass | 468 looks |
| knight.leave_300_pct | 44 | 37.4 to 50.6 | 44.8 ± 6 | pass | 655 looks |
| knight.leave_450_pct | 14 | 11.9 to 16.1 | 17.6 ± 2.9 | FAIL | 912 looks |
| knight.leave_more_pct | 1.9 | 1.62 to 2.19 | 3.18 ± 1.3 | FAIL | 669 looks |

## Fitted

| value | recorded | tolerance | simulated | | sample |
|---|---|---|---|---|---|
| kills_per_lap | 122 to 127 | 120 to 130 | 127 ± 1.1 | pass | 93 full laps, 6 hunts |
| laps_per_h | 16.1 to 17.1 | 15.6 to 17.6 | 16.5 ± 0.2 | pass | 93 full laps, 6 hunts |
| kills_per_h | 2,038 to 2,146 | 1,984 to 2,200 | 2,098 ± 15 | pass | 93 full laps, 6 hunts |
| cycle_s | 21.1 to 22.3 | 20.5 to 22.9 | 21.8 ± 0.25 | pass | 930 boxes, 6 hunts |
| travel_median_s | 11.9 to 12.3 | 10.9 to 13.3 | 12.1 ± 0.45 | pass | 474 boxes, 3 hunts |
| box_median_s | 8.1 to 9.3 | 7.1 to 10.3 | 10.2 ± 0.39 | pass | 474 boxes, 3 hunts |
| box_monsters | 12.2 to 12.7 | 11.9 to 12.9 | 12.7 ± 0.15 | pass | 956 boxes, 6 hunts |
| druid.exura sio.at_95_pct | 34 | 28.9 to 39.1 | 31.2 ± 1.4 | pass | 4,057 casts, 3 hunts |

## Held-out

Pass (numbers: `hunt-sim validate`):

* Party: `box_formed_s`, `lap_variation_pct`.
* Monsters near a player: `sorcerer.adjacent`, `knight.near_3`, `knight.adjacent_8`, `knight.circle37_8`, `paladin.circle21_8`, `paladin.circle37_8`.
* Paladin: `exevo mas san.targets_8`, `exori dir moe.targets_8`, `auto paladin.targets_8`, `auto paladin.targets`.
* Knight: `exori amp kor.targets_8`, `exori mas.targets_8`.
* Druid: `exevo fur tera.targets_8`.
* Sorcerer: `exevo mort ora.targets_8`.
* Monk: `exori gran mas nia.targets_8`, `exori mas amp pug.targets_8`, `exori med pug.targets_8`.

`lap_variation_pct`, `box_formed_s` and `sorcerer.adjacent` have wide tolerances, so their pass proves little.

FAIL:

| value | recorded | tolerance | simulated | sample, 3 hunts |
|---|---|---|---|---|
| alive_at_exit | 6.3 to 6.5 | 6.2 to 6.6 | 5.88 ± 0.28 | 474 boxes |
| alive_health_pct | 32 to 36 | 30 to 38 | 28.9 ± 0.92 | 474 boxes |
| left_behind_per_lap | 1.5 to 2.2 | 1.15 to 2.55 | 8.36 ± 1.1 | 47 laps |
| paladin.damage_share_pct | 26.5 to 27.4 | 26.1 to 27.9 | 28.4 ± 0.27 | |
| knight.adjacent | 4.9 to 5.1 | 4.4 to 5.6 | 5.99 ± 0.11 | 2,817 samples |
| paladin.adjacent | 2.1 to 2.3 | 1.88 to 2.52 | 2.71 ± 0.098 | 2,817 samples |
| monk.adjacent | 2.3 to 2.4 | 2.07 to 2.64 | 2.92 ± 0.17 | 2,811 samples |
| druid.adjacent | 0.46 to 0.49 | 0.41 to 0.54 | 0.560 ± 0.048 | 2,796 samples |
| druid.near_3 | 4.1 to 4.3 | 3.68 to 4.72 | 4.73 ± 0.14 | 2,796 samples |
| monk.circle21_8 | 5.4 to 5.6 | 4.85 to 6.15 | 6.53 ± 0.15 | 1,441 samples |
| monk.circle37_8 | 8.4 to 8.6 | 7.55 to 9.45 | 9.48 ± 0.13 | 1,441 samples |
| paladin.exori dir san.targets_8 | 6.9 | 5.87 to 7.94 | not cast with 8 or more monsters near | 101 casts, 6 hunts |
| knight.exori gran.targets_8 | 7.4 | 6.29 to 8.51 | 6.09 ± 0.069 | 485 casts |
| knight.exori min.targets_8 | 5.3 | 4.51 to 6.1 | 3.96 ± 0.049 | 420 casts |
| druid.exevo tera hur.targets_8 | 5.9 | 5.02 to 6.79 | 4.73 ± 0.19 | 68 casts |
| sorcerer.exevo gran flam hur.targets_8 | 7.1 | 6.04 to 8.17 | 4.80 ± 0.17 | 61 casts |
| sorcerer.exevo gran mas flam.targets_8 | 11.9 | 10.1 to 13.7 | 10.0 ± 0.37 | 39 casts |
| monk.exori mas nia.targets_8 | 9.1 | 7.74 to 10.5 | 6.30 ± 0.14 | 117 casts |
| monk.exori gran mas pug.targets_8 | 7.4 | 6.29 to 8.51 | 5.88 ± 0.13 | 267 casts |
| monk.exori mas pug.targets_8 | 5.1 | 4.34 to 5.87 | 5.92 ± 0.33 | 109 casts |

Outside by less than 4 % of the limit: `alive_health_pct`, `paladin.damage_share_pct`, `druid.adjacent`, `druid.near_3`, `monk.circle37_8`,
`knight.exori gran.targets_8`, `sorcerer.exevo gran mas flam.targets_8`, `monk.exori mas pug.targets_8`. The last two passed in version 0.2.0 and are 1.1 and 0.8 %
outside.

## Known differences

| difference | likely cause |
|---|---|
| too many monsters beside the players (`adjacent`, `druid.near_3`, circles of the monk) | in the simulator a monster two tiles away always steps into a free tile beside its target. In the recordings the monsters beside the knight fall from 6.7 after 3 s (n = 328) to 3.5 after 10 s (n = 182), while 7.0 are within 3 tiles and the tiles are free. The rule of the game is unknown |
| exori gran and exori min hit fewer monsters | the recorded value is probably too high: 7.5 damage messages with 6.5 monsters beside the knight for exori gran (n = 449 casts), more messages than tiles in 27 % of the casts of exori min (n = 382) |
| waves and front attacks hit fewer monsters (exevo tera hur, exevo gran flam hur, exori mas nia, exori gran mas pug) | the same error of the messages, areas that are not official, and simulated players only turn and do not step to reach more monsters |
| fewer monsters alive when the knight leaves, with less health | partly where they stand: 0.4 of them are 4 or 5 tiles away in the recordings (n = 474 boxes), 0.2 in the simulator (n = 494, seeds 1 to 6). The rest is unknown |
| the knight leaves full boxes too often (`leave_450_pct`, `leave_more_pct`) | the two rows were set on seeds 1 to 8, where they give 15 and 2.3 % |
| four to five times as many monsters left behind | partly the way of counting: the recordings count a monster that was met alive one lap later, the simulator one that lost sight of all players |
| damage share of the paladin too large | unknown. The recordings miss damage of the others outside his view, so the real difference is larger |
| sorcerer too often at 3 tiles | at other distances than 3 and 4 for 31 % of the time in the recordings, 24 % in the simulator. `nearer` and `farther` allow only one tile |

## Damage taken

`druid.exura sio.at_95_pct` is fitted. The other values were compared with the logs of four recorded hunts. They have no tolerance and are in no list. Two of the four
hunts gave the heals and `taken`.

| million per hour | recorded, 4 hunts | simulated, 20 runs |
|---|---|---|
| damage taken by the party | 19.9 to 24.3 | 20.7 |
| knight | 8.9 to 10.3 | 10.7 |
| druid | 2.5 to 2.9 | 2.2 |
| monk | 3.3 to 3.7 | 2.8 |
| paladin | 3.0 to 4.6 | 3.0 |
| sorcerer | 2.3 to 3.0 | 2.1 |

| % of the time below 70 % health | recorded, 4 hunts | simulated, 20 runs |
|---|---|---|
| knight | 9 to 13 | 12.3 |
| druid | 11 to 12 | 6.5 |
| monk | 8 to 9 | 3.4 |

A player reaches zero health 2.8 times per hour (all five together, most often the druid), in the recordings never. The simulator has no death: the run goes on.
Potions and mana for heals were not compared. Lowest health and potions of a run are not reliable. In scenarios made from a hunt the health falls more often:
[FROM-VIDEO.md](FROM-VIDEO.md#recorded-hunts).

## Export and analysis

`hunt-sim export` writes a run as one player sees it. `tibia-vod analyse` (tibia-vod-reader 0.2.0) measures it like a video.

    hunt-sim export party-circuit --as-seen-by druid --seed 161 -o sim.jsonl
    hunt-sim export party-circuit --as-seen-by druid --seed 161 --miss 0.3 -o sim-miss.jsonl
    tibia-vod analyse sim.jsonl

One run of 30 minutes with version 0.2.0 (3,601 pictures, 6,520 spell texts, 80 boxes in the simulator, 103 stops found by the analysis). The first six rows are the same with
`--miss 0.3`.

| value | simulator | analysis | with `--miss 0.3` |
|---|---|---|---|
| exura sio, exevo tera hur of the druid (own screen), casts per hour | 2,534, 816 | 2,533, 816 | |
| potions of the druid per hour | 1,074 | 1,074 | |
| exori gran, exori dir moe, exevo mort ora, exori med pug of the others, casts per hour | 502, 672, 506, 470 | 465 to 514, 638 to 676, 491 to 547, 452 to 473 | |
| seconds between attacks: knight, paladin, druid, sorcerer, monk | 2.16, 2.29, 2.18, 2.18, 2.19 | 2.13, 2.34, 2.16, 2.15, 2.17 | |
| laps per hour | 16.2 | 16.0 | |
| time at the usual distance: paladin 2, druid 4, sorcerer 3, monk 2 tiles | 57, 55, 40, 67 % | 59, 57, 47, 66 % | |
| seconds in a box (median) | 9.9 | 9.2 | 9.2 |
| seconds from one leave to the next (median) | 22.5 | 18.2 | 18.3 |
| most monsters in a box (median) | 13 | 12 | 9 |
| alive when the leader leaves (median) | 5 | 6 | 4 |
| their health together (one full monster = 100 %, median) | 147 % | 165 % | 110 % |
| kills per hour | 2,110 | 1,706 (a lower bound) | 1,592 |

* The analysis also counts stops on the way, so the time from one leave to the next is too short.
* The simulator counts within 5 tiles of the leader, and the druid sees only a part of that.
* With 30 % of the monsters missed, the counts in a box are 25 to 33 % lower, and the report does not show it. Compare monsters between two videos only when both
  were read equally well.

## Limits

* The numbers of the simulator are not those of a real hunt. Use the difference between two variants, and only where it does not depend on a check that fails.
* Agree by the fit: laps, kills, time in a box. Agree without a fit: circles around the paladin and the knight, time until a box is full, variation between laps.
  Do not agree: waves, front attacks, monsters beside a player, monsters left behind, damage shares.
* One party only. Compare `hunt-sim run` with your own hunt first.
