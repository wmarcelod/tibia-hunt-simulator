# Data sources

| kind | meaning |
|---|---|
| official | spell library or manual on tibia.com |
| fan source | public fan page, named in the text |
| measured | counted in recorded party hunts |
| fitted | adjusted on seeds 1 to 8 until the simulation meets a recorded value |
| invented | made for this project: the cave, the monsters and their values |
| assumed | round number without a measurement |

## Recordings

Six party hunts of about one hour each (5.9 hours together) on the official game, on four days: 93 full laps of ten boxes, 12,200 kills. One hunting place,
the same five vocations (knight, paladin, druid, sorcerer, monk), nearly the same players, levels 1200 to 1500. Published are rounded sums, means and shares.

* `6 hunts` in the column n: kills, laps, rhythm of the spells, attacks of the paladin.
* `3 hunts` (two days): 474 boxes, distances, monsters near each player, when the knight leaves, damage of all five.

Limits:

* Another party, level, cave or monster gives other numbers.
* n counts samples. Samples of one hunt are not independent.
* Only about 7 x 5 tiles around one member are visible. Damage and casts outside are missing.
* Damage messages were matched with casts by time, so an attack can get monsters of another one. exori gran has 7.5 messages with 6.5 monsters beside the
  knight (n = 449 casts). "Monsters hit" is probably too high for some spells.
* Places and moments are known to 1 to 2 seconds.

## Behaviour

Measured, except where the table says assumed. Gaps above 5 s are left out of the intervals of the attack spells and the challenge spell.

| value | what | n | range | notes |
|---|---|---|---|---|
| 0.85, 0.82, 0.70, 0.44, 0.14, 0.02 | chance that the knight leaves within 2 s when the health of all monsters within 3 tiles adds up to at most 50, 100, 200, 300, 450 %, or more; one look per second from 4 s after the stop | 82, 154, 468, 655, 912, 669 looks, 3 hunts | | one knight. See [Leave table](#leave-table) |
| 2.15 to 2.35 s | time between two attack spells, medians: knight 2.16, paladin 2.29 to 2.35, druid 2.19 to 2.20, sorcerer 2.16 to 2.20, monk 2.18 to 2.20 | 3,762 to 8,430 gaps for each vocation, 6 hunts | as given | sets `delay`: 2 s group cooldown + 0.15 to 0.3 s delay, network included |
| 2.2 s | interval of the knight's challenge spell | 3,070 gaps, 6 hunts | 10 to 90 %: 2.0 to 3.5 | a quarter of the gaps is longer than 5 s, which is not simulated. 5 monsters turned is assumed |
| 1.2 s | interval of the druid's heal on the knight. 34 % of the casts came with his health at 95 % or more | 4,057 casts, 3 hunts | median 1.21, 10 to 90 %: 1.19 to 2.31 | one druid |
| 2, 4, 3 to 4, 2 tiles | distance to the knight in a box: paladin 2 in 61 %, druid 4 in 61 %, sorcerer 3 in 34 % and 4 in 35 %, monk 2 in 67 % | 3,312 to 3,373 samples each, 3 hunts | sorcerer 3 tiles: 26 to 40 % | sets `follow` |
| 2.2, 0.9, 1.3, 2.0 s | delay of paladin, druid, sorcerer, monk after the knight leaves a box | 451 boxes, 3 hunts | 10 to 90 %: paladin 0.9 to 4.1, monk 0.0 to 3.6 | known to about 1 s |
| 100 to 130 ms | straight step of fast characters. Public video of another party: 133 and 117 ms | 193 and 189 steps, one player | 10 to 90 %: 67 to 333 and 83 to 250 | other vocations assumed |
| new box only | 75 % of the casts of the paladin's delayed ground spell come in the first 2 s after the stop | 217 casts, 3 hunts | | one paladin. The limits 1.5 s and 50 % health of `new_box` are assumed |
| attack lists | order of the spells, `min_targets`, and the limits `below`, `hp_below`, `mana_below` | | | assumed |

### Cooldowns

The scenario uses the public cooldown, with public upgrades where the recorded gaps are shorter than the official value. The `delay` of the player comes on top.
That the recorded characters have these upgrades is a conclusion from the gaps and was not checked. The last two columns are the 6th percentile of the gaps
between two casts (simulated: seeds 1 to 6). Attack intervals are compared in [VALIDATION.md](VALIDATION.md).

| spell | official | scenario | source of the value | gaps, 6 hunts | recorded | simulated |
|---|---|---|---|---|---|---|
| exevo tera hur | 4 s | 4 s | official | 2,192 | 4.2 s | 4.2 s |
| exori gran | 6 s | 6 s | official | 1,299 | 6.3 s | 6.3 s |
| exori min | 6 s | 6 s | official | 1,126 | 6.3 s | 6.3 s |
| exori mas | 8 s | 6 s | upgrade, 2 s shorter | 1,285 | 6.2 s | 6.3 s |
| exori amp kor | 18 s | 14 s | upgrade, second of three stages (18, 14, 10 s) | 924 | 15.8 s | 15.2 s |
| exevo tempo mas san | 26 s | 20 s | upgrade, second of three stages (26, 20, 14 s) | 504 | 18.3 s | 20.4 s |
| exevo fur tera | 6 s | 4 s | upgrade, 2 s shorter | 2,407 | 4.2 s | 4.2 s |
| exevo mort ora | 6 s | 4 s | upgrade, 2 s shorter | 1,612 | 4.3 s | 4.2 s |
| exevo gran mas flam | 40 s | 36 s | upgrade, 4 s shorter | 94 | 34.8 s | 36.7 s |
| exori gran mas nia | 24 s | 24 s | official; needs charges | 642 | 22.1 s | 24.1 s |
| exori mas nia | 8 s | 22 s | needs charges, set to the usual gap | 641 | 13.9 s | 22.1 s |
| exori gran mas pug | 16 s | 7.5 s | no public value, set to the recorded gaps minus the delay | 1,227 | 7.9 s | 8.6 s |

Official values: spell library on tibia.com. Upgrades: pages Wheel of Destiny/Conviction Perks and Wheel of Destiny/Revelation Perks of tibia.fandom.com, read
in December 2026.

Known differences:

* 73 of 504 gaps of exevo tempo mas san are shorter than 20 s (49 of them 18 to 20 s), and 1 % of exori amp kor is shorter than 14 s. The item effect Momentum
  (running cooldowns 2 s shorter) is not simulated.
* exevo gran mas flam: the page gives 4 s less for the shared cooldown of the focus spells. We apply it to the own cooldown too. 6 of 94 gaps are below 36 s.
* Charges are not simulated. Median gap of exori gran mas nia and exori mas nia: recorded 25.7 and 25.0 s, simulated 25.7 and 24.4 s.

### Leave table

The recorded shares count what happens within 2 seconds after a look, and the health falls during that time. The simulator therefore takes the row of the health
1 second ago and turns its chance p into a rate of -ln(1 - p) / 2 per second.

Counted again in the simulation (one look per second, seeds 1 to 8), the first four rows come back within 2 points. The last two came out too high, 0.19 for 0.14
and 0.043 for 0.019, so the scenario has 0.115 and 0.01 there, which give 0.15 and 0.023. These two rows are fitted, the other four are the recorded ones. A
scenario without its own table gets the same rows. On the seeds of [VALIDATION.md](VALIDATION.md) the last two rows give 0.18 and 0.03 and fail.

## Damage per monster hit

Measured. Damage of a cast divided by the monsters that it hit, mean over all casts, critical hits included. The last hit of a monster counts only the health that
it had left, so the values are a little low. The resistances of the recorded monsters are included: the `factors` of a species are relative to an average monster
of these hunts. The scenario multiplies all values with the fitted `damage_factor` ([VALIDATION.md](VALIDATION.md)).

| spell | damage per monster | casts, 3 hunts | range of the hunts |
|---|---|---|---|
| exevo mas san | 1100 | 845 | 1,090 to 1,122 |
| exori dir moe | 1180 | 2,067 | 1,170 to 1,195 |
| exori dir san | 990 | 804 | 970 to 999 |
| paladin basic attack with area ammunition | 990 | 3,480 | 983 to 997 |
| exori gran | 1450 | 639 | 1,326 to 1,528 |
| exori mas | 790 | 608 | 757 to 821 |
| exori min | 1410 | 534 | 1,308 to 1,474 |
| exori amp kor | 1720 | 449 | 1,613 to 1,787 |
| exevo fur tera | 1180 | 1,133 | 1,169 to 1,184 |
| exevo tera hur | 1360 | 1,008 | 1,337 to 1,399 |
| exevo gran flam hur | 1340 | 1,322 | 1,242 to 1,424 |
| exevo mort ora | 1080 | 801 | 1,011 to 1,119 |
| exevo max mort | 1630 | 356 | 1,590 to 1,658, 2 hunts |
| exevo gran vis lux | 1810 | 202 | 1 hunt |
| exevo gran mas flam | 2560 | 77 | 1 hunt with 10 casts or more |
| exori gran mas nia | 2700 | 305 | 2,466 to 2,872 |
| exori mas nia | 2370 | 291 | 2,162 to 2,557 |
| exori gran mas pug | 1140 | 596 | 1,053 to 1,194 |
| exori mas amp pug | 980 | 421 | 914 to 1,034 |
| exori mas pug | 880 | 276 | 812 to 925 |
| exori med pug | 950 | 1,310 | 862 to 1,020 |

exevo tempo mas san (delayed ground spell) has an assumed 1500 in `spells.json`: its damage comes 3 seconds after the words, and only 24 of 510 casts could be
matched. Example 4 in [EXPERIMENTS.md](EXPERIMENTS.md) repeats a comparison with 2,100.

## Heals and damage taken

Measured in the logs of four recorded party hunts of 1 to 2 hours (same party and place). Two of them gave the values, the other two were only compared with the result.

| spell | `heal` | note |
|---|---|---|
| exura sio | 2,600 | 640 for the druid (`heal_self`), and in 7 of 10 casts about 720 for one more member at any distance (`heal_other`) |
| exura med ico | 1,700 | |
| exura gran san | 1,300 | |
| exura gran mas res | 2,000 | |
| exura tio sio | 1,600 | 330 for the monk |
| exura mas nia | 2,800 | 935 for the monk |
| exura gran tio | 1,030 | |
| exura vita, exura max vita | 1,700, 2,300 | less exact: the usual heal of the two hunts is 1,500 and 1,000 |
| attack spells of the monk | | 290 to 300, or 780, for the monk and about 290 for one more member |

* `heal` is the upper quarter of the heals: the log shows only the health that was missing.
* Area attacks of a species: 330 to 410 in 55 % of the turns (version 0.2.0: 800 to 1,000 in 12 %). In the logs the hits on the four members who are not the knight
  have a mean of 700 to 860.
* `taken`: from the damage that each member took per hour.
* `leech.life`, 18 to 45 %: from the heals without a caster. The log does not tell potions, regeneration and leech apart.
* Assumed: potions and when they are used, the limits of the mass heals, full health of all but the druid. Hits, heals and health bars of the same moments give a full
  health near the assumed values, within a quarter.

`monsters.json` has health and experience of 10 species from public fan pages. In four hunts with a log, the damage of the Party Hunt panel divided by the mean health
gives 2 to 10 % more kills than the log.

## Spells

* Words, group, cooldown and mana: official library on tibia.com, read in December 2026.
* `group_s` 4 of exevo gran mas flam: fan tools, not checked on the official page.
* The official library does not publish areas. Circles of 21 and 37 tiles, the ring of 8 and the waves are our own drawings of what is seen in the game.
* Areas of the monk (14, 15 and 9 tiles, 5 targets, 21 tiles) and of the delayed ground spell (21 tiles, range 7, 3 s): tibiamonk.com, read in December 2026. How
  the tiles of the monk lie is a guess. The chain of exori med pug has 6 targets: 5, and one more with the upgrade.
* tibiamonk.com lists fewer tiles for some waves: exevo tera hur 11 (here 17), exevo gran flam hur 17 (22), exori min 3 (6). The larger shapes were kept because
  the recordings show more monsters hit, partly an error of the matched messages.

## World

| value | kind | note |
|---|---|---|
| cave, box places, spawn tiles | invented | drawn by `tools/make_cave.py` with a fixed seed |
| health 26,000 to 34,000, XP 19,000 to 25,000, names, speeds and area attacks of the monsters | invented | round values, in the size of what a party of this level hunts |
| time of a monster step | fan source | formula of tibia.fandom.com, Formulae, from speed and floor |
| diagonal step: monster 3 x, player 2 x | sources do not agree | `map.diagonal` |
| respawn 90 s | assumed | only known to be shorter than 184 s, the shortest recorded absence. New monsters against the mean of the place: +0.2 ± 0.2 after 190 to 200 s (n = 64 visits), 0.0 ± 0.1 after 200 to 225 s (n = 348) |
| `target_change` 0.05 per second | assumed | sources go from 0.025 to 0.6 |
| `damage` 1.9, factor for all hits and areas of the monsters | fitted | set on seeds 1 to 8 so that as many of the druid's heals find the knight with 95 % health or more as recorded: 33 % for 34 % (82 % with factor 1 in version 0.2.0). It also makes up for the assumed health and protection of the players. Damage taken: [VALIDATION.md](VALIDATION.md#damage-taken). `from-reading` uses 1 when no player of the video heals another one |

## Formulas

`tibia_hunt_sim.formulas` has the public damage formulas. `formulas.SOURCES` says for each one if it is official or fan knowledge. The simulator uses only the
step time and the leech of area hits from there.

The compared values are in `src/tibia_hunt_sim/data/targets.json`, each with `source` and `n`. [VALIDATION.md](VALIDATION.md) shows them next to the simulation.
