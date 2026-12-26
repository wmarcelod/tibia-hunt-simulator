# Simulation against recordings

`party-circuit` is meant to behave like six recorded party hunts on the official game (one party, one place, 93 full laps; see [DATA.md](DATA.md)). This page shows how well
it does, with everything that fails. **A little more than half of the checks that were not used for the fit pass.** Repeat it with

    hunt-sim validate                    # seeds 161-180, 30 minutes each; add --json for the numbers

## Rules

`src/tibia_hunt_sim/data/targets.json` has every compared value with the recorded range, the tolerance and the sample. The tolerances were written before the fit, and none was moved
after a result; a test checks that each tolerance follows from the rule of its kind:

| rule | tolerance |
|---|---|
| hunts | lowest and highest value of the single hunts, wider by half of that width on each side |
| stop | the same, but at least 1 s wider, because the moment of a stop is only known to 1 or 2 s |
| standing | the same, but at least 10 % of the middle wider, because where somebody stands is known to about 1 s and the cave is another one |
| pooled | one value for all hunts, 15 % up and down |

Values with "3 hunts" come from the three hunts in which all five players could be followed. Three hunts are often alike by chance, so the rule "hunts" gives some of them a narrow tolerance.

The values are in four lists:

* **Inputs.** The scenario was set from them. A pass proves nothing, a FAIL shows that a setting does not do what it should.
* **Fitted.** `tools/calibrate.py` moved six settings to meet them, on seeds 1 to 8: one damage factor for all players, the number of monsters, three numbers for how the leader waits, and one damage factor for all monsters.
* **Held-out.** Never used by the calibration.
* **The leave table.** The six rows of the rule by which the knight leaves a box, counted again in the simulation in the same way as in the recordings. They are inputs too; they have their own list because this is a check of the
  engine: a table that is read wrongly does not come out again. The last two rows are not the recorded ones: they were set lower on seeds 1 to 8 (step 5). The list was added before the second fit, with the rule "pooled".

## What was done, in order

1. The engine was written and corrected while its results were compared with recordings. Errors were searched where they did not agree. For example the challenge spell of the knight skipped the monsters that already looked at him,
   the areas of the monk were guesses (now they have the number of tiles of a public fan page, tibiamonk.com), and a monster that was left behind was counted again each time it was lost. So nobody should call the held-out list
   unseen: no number was fitted to it, but the model was corrected with it in view.
2. The recorded values and the tolerances were written down. They have not been changed since.
3. First fit on seeds 1 to 8 and a report on seeds 121 to 140: 19 of the 39 held-out checks passed.
4. A review of the engine found four errors, and all of them change results. The delay of a player was left out when he had waited for the cooldown of a spell. The cooldowns of the scenario were the shortest gaps between casts, which
   already contain that delay. The leave table was used as a chance at the present health, although it counts what happens within the next 2 seconds, so the knight left too early while many monsters were alive. And monsters
   attacked every 2.1 seconds in place of every 2. They were corrected; [DATA.md](DATA.md) says how the cooldowns and the table are used now.
5. New fit on seeds 1 to 8, with the same settings, values to try and tolerances. Result: damage factor 1.05, 135 monsters (`monsters.points`), and the knight waits while 2 monsters are more than 5 tiles behind, at most 8 seconds on
   one way. Two things changed: the number of monsters (it was 130), and the last two rows of the leave table, which were set lower by hand on the same seeds because they came out too high. The report on seeds 141 to 160 had 22 of the
   39 held-out checks.
6. A second review found errors in the healing. A heal was not one delay late as an attack is, somebody out of reach could keep the healer from healing at all, and a heal in a fixed rhythm held back the other heals and the potions.
   They were corrected. The review also found a recorded number in [DATA.md](DATA.md) that was in no list and did not agree at all: 34 % of the druid's heals came when the knight had 95 % health or more, in the simulator 82 %
   (seeds 1 to 8). The monsters did not hurt enough.
7. So this number went into the fitted list, with the rule "pooled", and the damage of the monsters was fitted to it on seeds 1 to 8: 1.9 times the values of the species, 33 % of the heals. The rule was to fit the other settings again
   only if one of the other fitted values left its tolerance. None did, so they stayed. To move the number of monsters as well would give 130 (score 1.36 in place of 1.92, lower is better).
8. The report below, on seeds 161 to 180, which were not used before. It was run once.

## Result

Inputs 9 of 10, leave table 4 of 6, fitted values 8 of 8, **held-out checks 21 of 39**.

### Inputs: 9 of 10 pass

| value | recorded | tolerance | simulated | | sample of the recording |
|---|---|---|---|---|---|
| knight.attack_interval_s | 2.15 to 2.35 | 2.05 to 2.45 | 2.16 ± 0.0031 | pass | 6 hunts |
| paladin.attack_interval_s | 2.15 to 2.35 | 2.05 to 2.45 | 2.29 ± 0.0045 | pass | 6 hunts |
| druid.attack_interval_s | 2.15 to 2.35 | 2.05 to 2.45 | 2.18 ± 0.003 | pass | 6 hunts |
| sorcerer.attack_interval_s | 2.15 to 2.35 | 2.05 to 2.45 | 2.18 ± 0.0036 | pass | 6 hunts |
| monk.attack_interval_s | 2.15 to 2.35 | 2.05 to 2.45 | 2.18 ± 0.0025 | pass | 6 hunts |
| paladin.distance_2_pct | 61 | 51.9 to 70.2 | 66.0 ± 7.5 | pass | 3,373 samples, 3 hunts |
| monk.distance_2_pct | 67 | 57.0 to 77.0 | 69.8 ± 5 | pass | 3,356 samples, 3 hunts |
| druid.distance_4_pct | 61 | 51.9 to 70.2 | 56.2 ± 3.7 | pass | 3,334 samples, 3 hunts |
| sorcerer.distance_3_pct | 34 | 28.9 to 39.1 | 39.5 ± 5.2 | **FAIL** | 3,312 samples, 3 hunts |
| sorcerer.distance_4_pct | 35 | 29.8 to 40.2 | 36.1 ± 4.7 | pass | 3,312 samples, 3 hunts |

### Fitted: 8 of 8 pass

| value | recorded | tolerance | simulated | | sample of the recording |
|---|---|---|---|---|---|
| kills_per_lap | 122 to 127 | 120 to 130 | 128 ± 1.3 | pass | 93 full laps, 6 hunts |
| laps_per_h | 16.1 to 17.1 | 15.6 to 17.6 | 16.4 ± 0.18 | pass | 93 full laps, 6 hunts |
| kills_per_h | 2,038 to 2,146 | 1,984 to 2,200 | 2,100 ± 16 | pass | 93 full laps, 6 hunts |
| cycle_s | 21.1 to 22.3 | 20.5 to 22.9 | 21.9 ± 0.21 | pass | 930 boxes of 93 full laps, 6 hunts |
| travel_median_s | 11.9 to 12.3 | 10.9 to 13.3 | 12.2 ± 0.31 | pass | 474 boxes, 3 hunts |
| box_median_s | 8.1 to 9.3 | 7.1 to 10.3 | 10.1 ± 0.35 | pass | 474 boxes, 3 hunts |
| box_monsters | 12.2 to 12.7 | 11.9 to 12.9 | 12.8 ± 0.14 | pass | 956 boxes, 6 hunts |
| druid.exura sio.at_95_pct | 34 | 28.9 to 39.1 | 32.0 ± 1.8 | pass | 4,057 casts, 3 hunts |

### The leave table: 4 of 6 pass

| value | recorded | tolerance | simulated | | sample of the recording |
|---|---|---|---|---|---|
| knight.leave_50_pct | 84 | 71.4 to 96.6 | 88.6 ± 14 | pass | 82 looks, 3 hunts |
| knight.leave_100_pct | 82 | 69.7 to 94.3 | 80.5 ± 9 | pass | 154 looks, 3 hunts |
| knight.leave_200_pct | 70 | 59.5 to 80.5 | 70.2 ± 5.2 | pass | 468 looks, 3 hunts |
| knight.leave_300_pct | 44 | 37.4 to 50.6 | 47.4 ± 4.6 | pass | 655 looks, 3 hunts |
| knight.leave_450_pct | 14 | 11.9 to 16.1 | 18.4 ± 5.2 | **FAIL** | 912 looks, 3 hunts |
| knight.leave_more_pct | 1.9 | 1.62 to 2.19 | 3.01 ± 1.4 | **FAIL** | 669 looks, 3 hunts |

### Held-out: 21 of 39 pass

| value | recorded | tolerance | simulated | | sample of the recording |
|---|---|---|---|---|---|
| alive_at_exit | 6.3 to 6.5 | 6.2 to 6.6 | 6.04 ± 0.33 | **FAIL** | 474 boxes, 3 hunts |
| alive_health_pct | 32 to 36 | 30 to 38 | 28.7 ± 0.86 | **FAIL** | 474 boxes, 3 hunts |
| box_formed_s | 3 to 3.7 | 2 to 4.7 | 3.2 ± 0.17 | pass | 474 boxes, 3 hunts |
| lap_variation_pct | 2.3 to 4.9 | 1 to 6.2 | 3.66 ± 1.3 | pass | 93 full laps, 6 hunts |
| left_behind_per_lap | 1.5 to 2.2 | 1.15 to 2.55 | 7.97 ± 1.1 | **FAIL** | 47 laps, 3 hunts |
| paladin.damage_share_pct | 26.5 to 27.4 | 26.1 to 27.9 | 28.4 ± 0.24 | **FAIL** | 3 hunts |
| knight.adjacent | 4.9 to 5.1 | 4.4 to 5.6 | 5.97 ± 0.097 | **FAIL** | 2,817 samples, 3 hunts |
| paladin.adjacent | 2.1 to 2.3 | 1.88 to 2.52 | 2.73 ± 0.16 | **FAIL** | 2,817 samples, 3 hunts |
| monk.adjacent | 2.3 to 2.4 | 2.07 to 2.64 | 2.93 ± 0.14 | **FAIL** | 2,811 samples, 3 hunts |
| druid.adjacent | 0.46 to 0.49 | 0.41 to 0.54 | 0.594 ± 0.054 | **FAIL** | 2,796 samples, 3 hunts |
| sorcerer.adjacent | 0.32 to 0.81 | 0.08 to 1.06 | 0.663 ± 0.056 | pass | 2,782 samples, 3 hunts |
| knight.near_3 | 8.6 to 8.8 | 7.73 to 9.67 | 9.58 ± 0.16 | pass | 2,817 samples, 3 hunts |
| druid.near_3 | 4.1 to 4.3 | 3.68 to 4.72 | 4.75 ± 0.16 | **FAIL** | 2,796 samples, 3 hunts |
| knight.adjacent_8 | 6 to 6.2 | 5.39 to 6.81 | 6.67 ± 0.056 | pass | 1,841 samples, 3 hunts |
| knight.circle37_8 | 9.7 to 10 | 8.72 to 11.0 | 10.7 ± 0.099 | pass | 1,841 samples, 3 hunts |
| paladin.circle21_8 | 5.6 to 5.8 | 5.03 to 6.37 | 6.19 ± 0.17 | pass | 1,439 samples, 3 hunts |
| paladin.circle37_8 | 8.7 to 8.9 | 7.82 to 9.78 | 9.17 ± 0.11 | pass | 1,439 samples, 3 hunts |
| monk.circle21_8 | 5.4 to 5.6 | 4.85 to 6.15 | 6.61 ± 0.15 | **FAIL** | 1,441 samples, 3 hunts |
| monk.circle37_8 | 8.4 to 8.6 | 7.55 to 9.45 | 9.54 ± 0.14 | **FAIL** | 1,441 samples, 3 hunts |
| paladin.exevo mas san.targets_8 | 8.5 | 7.23 to 9.78 | 8.88 ± 0.16 | pass | 673 casts, 6 hunts |
| paladin.exori dir moe.targets_8 | 8.5 | 7.23 to 9.78 | 8.97 ± 0.14 | pass | 1,082 casts, 6 hunts |
| paladin.exori dir san.targets_8 | 6.9 | 5.87 to 7.94 | 10 | **FAIL** | 101 casts, 6 hunts |
| paladin.auto paladin.targets_8 | 6.6 | 5.61 to 7.59 | 5.8 ± 0.18 | pass | 2,105 shots, 6 hunts |
| paladin.auto paladin.targets | 3.9 to 4.1 | 3.8 to 4.2 | 4.16 ± 0.078 | pass | 7,835 shots, 6 hunts, everywhere and not only in a crowd |
| knight.exori amp kor.targets_8 | 5.2 | 4.42 to 5.98 | 5.82 ± 0.35 | pass | 176 casts, 3 hunts |
| knight.exori gran.targets_8 | 7.4 | 6.29 to 8.51 | 6.05 ± 0.081 | **FAIL** | 485 casts, 3 hunts |
| knight.exori mas.targets_8 | 11.1 | 9.44 to 12.8 | 10.2 ± 0.2 | pass | 461 casts, 3 hunts |
| knight.exori min.targets_8 | 5.3 | 4.51 to 6.1 | 3.96 ± 0.088 | **FAIL** | 420 casts, 3 hunts |
| druid.exevo fur tera.targets_8 | 6.6 | 5.61 to 7.59 | 6.74 ± 0.1 | pass | 66 casts, 3 hunts |
| druid.exevo tera hur.targets_8 | 5.9 | 5.02 to 6.79 | 4.67 ± 0.19 | **FAIL** | 68 casts, 3 hunts |
| sorcerer.exevo gran flam hur.targets_8 | 7.1 | 6.04 to 8.17 | 4.91 ± 0.18 | **FAIL** | 61 casts, 3 hunts |
| sorcerer.exevo gran mas flam.targets_8 | 11.9 | 10.1 to 13.7 | 10.3 ± 0.32 | pass | 39 casts, 3 hunts |
| sorcerer.exevo mort ora.targets_8 | 8.7 | 7.4 to 10.0 | 8.23 ± 0.3 | pass | 45 casts, 3 hunts |
| monk.exori gran mas nia.targets_8 | 8.1 | 6.89 to 9.32 | 7.38 ± 0.15 | pass | 105 casts, 3 hunts |
| monk.exori mas nia.targets_8 | 9.1 | 7.74 to 10.5 | 6.33 ± 0.18 | **FAIL** | 117 casts, 3 hunts |
| monk.exori gran mas pug.targets_8 | 7.4 | 6.29 to 8.51 | 5.93 ± 0.13 | **FAIL** | 267 casts, 3 hunts |
| monk.exori mas amp pug.targets_8 | 8.1 | 6.89 to 9.32 | 8.96 ± 0.22 | pass | 126 casts, 3 hunts |
| monk.exori mas pug.targets_8 | 5.1 | 4.34 to 5.87 | 5.71 ± 0.3 | pass | 109 casts, 3 hunts |
| monk.exori med pug.targets_8 | 6.4 | 5.44 to 7.36 | 5.83 ± 0.083 | pass | 444 casts, 3 hunts |

± is the standard deviation of single runs of 30 minutes. A value without ± was seen in one run only: the paladin cast exori dir san one time in 20 runs with 8 or more monsters near him, so this FAIL says little.

Some passes prove little: `lap_variation_pct`, `box_formed_s` and `sorcerer.adjacent` have wide tolerances because the recordings differ or are not exact enough.
21 values FAIL in all lists together, 18 of them held-out. Six of the 21 are outside by less than 4 % of the limit: `sorcerer.distance_3_pct`, `alive_at_exit`, `paladin.damage_share_pct`, `druid.near_3`, `monk.circle37_8` and
`knight.exori gran.targets_8`. They stay FAIL. The correction of the healing and the stronger monsters did not bring the held-out list nearer to the recordings: it was 22 of 39 before and is 21 now.

## What fails, and the likely reason

**Too many monsters near the players** (`adjacent` of knight, paladin, monk and druid, `near_3` of the druid, both circles of the monk). In the recordings the number of
monsters beside the knight falls during a box, from 6.7 after 3 seconds (n = 328 samples) to 3.5 after 10 seconds (n = 182), while 7.0 are still within 3 tiles. The tiles beside him are free (8.0 of 8 are no wall,
0.3 have a player). So monsters in the game often do not take a free tile beside their target. In the simulator a monster two tiles away always steps into the gap. We do not know the rule of the game, so nothing was
invented for it.

**Knight spells hit fewer monsters** (`exori gran`, `exori min`). The recorded value is probably too high. For exori gran we counted 7.5 damage messages when 6.5 monsters stood beside the knight (n = 449 casts), and 27 % of the
casts of exori min had more than 6 messages, more than its area has tiles (n = 382). The matching gives some messages of other attacks to the spell. The tolerance was not changed for that.

**Waves and front attacks hit fewer monsters** (`exevo tera hur`, `exevo gran flam hur`, `exori mas nia`, `exori gran mas pug`). Three things can add up: the same
error of the messages; our areas are drawings, not official data; and a player takes a step to get more monsters into a wave, while the players of the simulator choose their tile by the distance to the knight and only turn.
Do not use this version to compare waves with round areas.

**Fewer monsters are alive when the knight leaves, and with less health** (`alive_at_exit`, 6.0 in place of 6.3 to 6.5; `alive_health_pct`, 29 % in place of 32 to 36 %). A part is where they stand: in the recordings 0.4 of
them are 4 or 5 tiles away (n = 474 boxes), where the leave rule does not see them, in the simulator 0.2 (n = 494 boxes, seeds 1 to 6). The rest has no known reason. The tolerance is narrow, because the three hunts are nearly equal.

**The knight still leaves full boxes a little too often** (`knight.leave_450_pct`, 18 % in place of 14 %; `knight.leave_more_pct`, 3.0 % in place of 1.9 %). These two rows were set on seeds 1 to 8, where they come out as 15 and 2.3 %; on
the new seeds they are higher. The other four rows pass.

**Four to five times as many monsters are left behind** (`left_behind_per_lap`, 8.0 in place of 1.5 to 2.2). The two are not counted in the same way: the recordings count a monster that was seen, left and met alive one lap later,
the simulator counts it when it loses sight of all players. How much of the difference comes from that was not measured.

**The paladin has too large a part of the damage** (`paladin.damage_share_pct`, 28.4 % in place of 26.5 to 27.4 %). The recordings miss damage of the others outside his view, so his true part is smaller still, and the
error is larger than the table shows.

**The sorcerer stands at 3 tiles slightly too often** (`sorcerer.distance_3_pct`, an input). The recorded sorcerer was at other distances than 3 and 4 for 31 % of the time, the simulated one for 24 %. The setting
"one tile nearer or farther" does not allow more.

## What was not checked: damage taken

One number of the damage taken is fitted, the share of the druid's heals that find the knight with 95 % health or more (recorded 34 %, simulated 32 %). Nothing else of it was compared with a recording:

* how much damage each player takes, and how much of it comes from hits and how much from areas;
* how often the health is low. In these 20 runs the knight had less than 50 % health for 1.6 % of the time, his lowest health was 31 % in the mean of the runs, and nobody reached zero. These numbers were not compared with the recorded hunts;
* how many potions are used, and how much mana the heals cost.

The full health of the players, their protection, the strength of most heals, the leech and the hits of the monsters are round assumptions, and one factor cannot make all of them right. Use the difference between two variants. Do not
use the level, and do not plan with the lowest health or with the potions of a run.

## The same hunt through the video analysis

`hunt-sim export` writes a run as one player sees it, and `tibia-vod analyse` (tibia-vod-reader 0.2.0) measures it like a video. The simulator knows the truth, so this tests the export and the analysis.

    hunt-sim export party-circuit --as-seen-by druid --seed 161 -o sim.jsonl
    hunt-sim export party-circuit --as-seen-by druid --seed 161 --miss 0.3 -o sim-miss.jsonl
    tibia-vod analyse sim.jsonl

One run of 30 minutes (3,601 pictures, 6,520 spell texts, 80 boxes in the simulator, 103 stops found by the analysis):

| value | simulator | analysis | analysis, 30 % of the monsters missed |
|---|---|---|---|
| exura sio, exevo tera hur of the druid (own screen), casts per hour | 2,534 and 816 | 2,533 and 816 | the same |
| potions of the druid per hour | 1,074 | 1,074 | the same |
| exori gran, exori dir moe, exevo mort ora, exori med pug of the others, casts per hour | 502, 672, 506, 470 | 465 to 514, 638 to 676, 491 to 547, 452 to 473 | the same |
| seconds between attacks: knight, paladin, druid, sorcerer, monk | 2.16, 2.29, 2.18, 2.18, 2.19 | 2.13, 2.34, 2.16, 2.15, 2.17 | the same |
| laps per hour | 16.2 | 16.0 | the same |
| time at the usual distance: paladin 2, druid 4, sorcerer 3, monk 2 tiles | 57, 55, 40, 67 % | 59, 57, 47, 66 % | the same |
| seconds in a box (median) | 9.9 | 9.2 | 9.2 |
| seconds from one leave to the next (median) | 22.5 | 18.2 | 18.3 |
| most monsters in a box (median) | 13 | 12 | 9 |
| alive when the leader leaves (median) | 5 | 6 | 4 |
| their health together (one full monster = 100 %, median) | 147 % | 165 % | 110 % |
| kills per hour | 2,110 | 1,706 (a lower bound) | 1,592 |

Own casts, intervals and laps come back within 3 %, distances within 7 points. For the spells of other players there are two estimates. In this run the truth of the four spells is between them, but they are not strict limits.

The analysis finds more stops than there are boxes, because the leader also stops on the way to wait. So the time from one leave to the next comes out too short. The simulator counts within 5 tiles of the leader, and the druid
sees only a part of that. **If a reader misses 30 % of the monsters, the counts in a box are 25 to 33 % lower than with all of them, and nothing in the report shows it.** Compare monsters between two videos only
when both were read equally well.

## What this means for you

* 18 of the 39 held-out checks fail, so the numbers of the simulator are not the numbers of a real hunt. Trust a difference between two variants more than a single number, and only if it does not depend on a check that fails.
* The pace of the round (laps, kills, time in a box) was fitted, so it agrees by construction. Circles around the paladin and the knight, the time until a box is full and the variation from lap to lap agree without a fit.
  Waves, front attacks, monsters beside a player, monsters left behind and the parts of the damage do not.
* The damage taken has one fitted number and no other check, see above.
* It is one party. If your hunt is different, put your own numbers into a scenario and compare `hunt-sim run` with your own hunt first.
