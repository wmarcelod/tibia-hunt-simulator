# Where the numbers come from

Every number of the package is one of these:

* **official**: the spell library or the manual on tibia.com.
* **fan source**: a public fan page, named here.
* **measured**: counted in recorded party hunts, see below.
* **invented**: made up for this project. The cave, the names of the monsters and their round values.
* **assumed**: a round number without a measurement. Treat it as a guess.

## The recordings

Six party hunts of about an hour each (5.9 hours together) on the official game, on four days, always the same five vocations (knight, paladin, druid, sorcerer, monk) and nearly the same players,
characters of level 1200 to 1500, one hunting place. Together 93 full laps of ten boxes and 12,200 kills. Only sums, means and shares are published, rounded, without names, dates or worlds.

* **6 hunts** in the column n means all of them: kills, laps, the rhythm of the spells and the attacks of the paladin.
* **3 hunts** means three of them, on two days: 474 boxes, distances, monsters near each player, when the knight leaves, and the damage of all five.

Limits that hold for all of them:

* **One party and one place.** Another party, level, cave or monster gives other numbers. Nothing here is a rule for the game.
* **n is what was counted, not what is independent.** 2,817 samples from 3 hunts are 3 hunts, not 2,817 hunts. The column "range" shows the hunts where they are known one by one. The range of three hunts is narrow by
  chance: the next hunt will often be outside.
* The recordings contain what one member of the party could see, about 7 x 5 tiles around him. Damage and casts outside are missing.
* Damage messages were matched with casts by time. When two attacks land together, one of them can get monsters of the other. For area attacks of the knight we saw more messages than
  monsters that stood there (exori gran: 7.5 messages while 6.5 monsters were beside him, n = 449 casts), so "monsters hit" is probably too high for some spells.
* Places and moments are known to 1 to 2 seconds.

## Behaviour that the scenario uses (measured)

| value | what | n | range | limits |
|---|---|---|---|---|
| 0.85, 0.82, 0.70, 0.44, 0.14, 0.02 | one look per second from 4 s after the stop: share of the looks after which the knight left within 2 s, when the health of all monsters within 3 tiles adds up to at most 50, 100, 200, 300, 450 %, or more | 82, 154, 468, 655, 912 and 669 looks, 3 hunts | | one knight. The rule says how likely it was, not that it is good. How the simulator uses it: see below |
| 2.15 to 2.35 s | time between two attack spells (median of each vocation in each hunt), gaps above 5 s left out: knight 2.16, paladin 2.29 to 2.35, druid 2.19 to 2.20, sorcerer 2.16 to 2.20, monk 2.18 to 2.20 | 3,762 to 8,430 gaps for each vocation, 6 hunts | as given | sets `delay`: 2 s are the cooldown of the group, the rest (0.15 to 0.3 s) is the delay after the spell is ready, network included |
| 2.2 s | the knight's challenge spell comes again, gaps above 5 s left out | 3,070 gaps, 6 hunts | 10 to 90 %: 2.0 to 3.5 | a quarter of all gaps is longer than 5 s, the simulator has no such breaks. It turns the 5 nearest monsters. The number 5 is assumed |
| 1.2 s | the druid heals the knight in this rhythm, not as an answer to hits: 34 % of the casts came with his health at 95 % or more | 4,057 casts, 3 hunts | median 1.21, 10 to 90 %: 1.19 to 2.31 | one druid. The 34 % are the only number of the damage taken that was compared with the simulation, see `damage` below |
| 2, 4, 3 to 4, 2 tiles | distance to the knight in a box: paladin 2 in 61 %, druid 4 in 61 %, sorcerer 3 in 34 % and 4 in 35 %, monk 2 in 67 % | 3,312 to 3,373 samples each, 3 hunts | sorcerer 3 tiles: 26 to 40 % | sets `follow`: `nearer` and `farther` are the shares of one tile nearer and one tile farther |
| 2.2, 0.9, 1.3, 2.0 s | paladin, druid, sorcerer, monk leave a box so long after the knight | 451 boxes, 3 hunts | 10 to 90 %: paladin 0.9 to 4.1, monk 0.0 to 3.6 | known to about 1 s |
| 100 to 130 ms | time of a straight step of fast characters. Public video of a player of another party: 133 and 117 ms | 193 and 189 steps, one player | 10 to 90 %: 67 to 333 and 83 to 250 | the values of the other vocations are assumed near it |
| attack lists | the order of the spells, `min_targets`, and the limits (`below`, `hp_below`, `mana_below`) of heals and potions | | | **assumed**, not measured. Only that the ground spell waits for a new box comes from the row below |
| new box only | the paladin casts the delayed ground spell at the start of a box: 75 % of the casts in the first 2 s after the knight stopped | 217 casts, 3 hunts | | one paladin. The limits 1.5 s and 50 % health of `new_box` are assumed |

### Cooldowns of the characters

Some spells were cast sooner than the table of the official library allows. The shortest gaps between two casts say that the characters have upgrades, but they are not the cooldown: each gap also has the delay after the spell is ready.
Spells with a known cooldown show how much. exevo tera hur has 4 s, and its gaps have a 6th percentile of 4.2 s; exori gran has 6 s, and its 6th percentile is 6.3 s. So the scenario does not use the shortest gaps. It uses the public
value, and the `delay` of the player does the rest. The check is in the last two columns: the 6th percentile of the gaps in the recordings and in the simulation (seeds 1 to 6).

| spell | official | scenario | where the value comes from | gaps, 6 hunts | recorded | simulated |
|---|---|---|---|---|---|---|
| exevo tera hur | 4 s | 4 s | no upgrade | 2,192 | 4.2 s | 4.2 s |
| exori gran | 6 s | 6 s | no upgrade | 1,299 | 6.3 s | 6.3 s |
| exori min | 6 s | 6 s | no upgrade | 1,126 | 6.3 s | 6.3 s |
| exori mas | 8 s | 6 s | public upgrade, 2 s shorter | 1,285 | 6.2 s | 6.3 s |
| exori amp kor | 18 s | 14 s | public upgrade, second of three stages (18, 14, 10 s) | 924 | 15.8 s | 15.2 s |
| exevo tempo mas san | 26 s | 20 s | public upgrade, second of three stages (26, 20, 14 s) | 504 | 18.3 s | 20.4 s |
| exevo fur tera | 6 s | 4 s | public upgrade, 2 s shorter | 2,407 | 4.2 s | 4.2 s |
| exevo mort ora | 6 s | 4 s | public upgrade, 2 s shorter | 1,612 | 4.3 s | 4.2 s |
| exevo gran mas flam | 40 s | 36 s | public upgrade, 4 s shorter, see below | 94 | 34.8 s | 36.7 s |
| exori gran mas nia | 24 s | 24 s | official; needs charges | 642 | 22.1 s | 24.1 s |
| exori mas nia | 8 s | 22 s | needs charges, set to the usual gap | 641 | 13.9 s | 22.1 s |
| exori gran mas pug | 16 s | 7.5 s | **no public value**, set to the recorded gaps | 1,227 | 7.9 s | 8.6 s |

Official values: spell library on tibia.com. Upgrades: pages Wheel of Destiny/Conviction Perks and Wheel of Destiny/Revelation Perks of tibia.fandom.com, read in December 2026. That the recorded characters have these upgrades is a conclusion from
the gaps, it was not checked. What does not fit:

* exevo tempo mas san: 73 of 504 gaps are shorter than 20 s, 49 of them between 18 and 20 s. exori amp kor: 1 % is shorter than 14 s. A public item effect (Momentum) shortens running cooldowns by 2 s now and then; the simulator does not have it.
* exevo gran mas flam: the page says that the upgrade takes 4 s off the cooldown that the focus spells share. That it also shortens the own cooldown of 40 s is our reading. 6 of 94 gaps are shorter than 36 s.
* exori gran mas pug: no public upgrade was found for gaps this short. 7.5 s is a measured number with the delay taken off, and the weakest one in the table.
* The two nia spells need charges that the simulator does not have. 24 and 22 s give their usual gaps: median 25.7 and 25.0 s in the recordings (642 and 641 gaps), 25.7 and 24.4 s in the simulation.

The attack interval was compared too (median, gaps above 5 s left out, seeds 1 to 6):

| | recorded (6 hunts) | simulated |
|---|---|---|
| knight | 2.15 to 2.16 s | 2.16 s |
| paladin | 2.29 to 2.35 s | 2.29 s |
| druid | 2.19 to 2.20 s | 2.18 s |
| sorcerer | 2.16 to 2.20 s | 2.18 s |
| monk | 2.18 to 2.20 s | 2.18 s |

### When the knight leaves

The table says how many looks were followed by a leave within 2 seconds. That is not the chance at the health of the look: in these 2 seconds the health falls, and the chance grows with it. A simulator that takes the row of the
health of now leaves too often. So this one takes the row of the health 1 second ago, half of the 2 seconds, and turns the chance p of the row into a rate of -ln(1 - p) / 2 per second.

The result was counted again in the simulation in the same way as in the recordings (one look per second, seeds 1 to 8). With the recorded rows the first four came back within 2 points, but the last two were too high: 0.19 for 0.14 and
0.043 for 0.019. When many monsters are alive the health falls fastest, and then half of the time is not enough. So these two rows are set lower in the scenario, 0.115 and 0.01, and come out as 0.15 and 0.023 on the
same seeds. They are fitted numbers, all others in the table are the recorded ones. A scenario without its own table gets the same rows. On the new seeds of [VALIDATION.md](VALIDATION.md) the last two rows come out as 0.18 and
0.03: still too high, and marked as FAIL there.

## Damage per monster hit (measured)

Damage of a cast divided by the monsters that it hit, mean over all casts. Critical hits are inside. The last hit of a monster counts only the health that it had left, so the values are a
little low. The resistances of the recorded monsters are inside too, so the `factors` of a species mean "compared with an average monster of these hunts". The scenario multiplies all of
them with one fitted number, `damage_factor` (see [VALIDATION.md](VALIDATION.md)).

| spell | damage per monster | casts (3 hunts) | range of the hunts |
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

Not in the table: **exevo tempo mas san** (the delayed ground spell) has 1500 per monster in `spells.json`. Its damage comes 3 seconds after the words, and only 24 of 510 casts could be
matched with a damage message. So this number is **assumed**. Experiment 4 in [EXPERIMENTS.md](EXPERIMENTS.md) shows what changes with a higher value.

One heal is measured: exura gran san, about 1300. All other heals, the potions, the life and mana of the players, `taken` and `leech` are assumed. The damage of the monsters is fitted on
top of these guesses, see [World](#world).

## Spells: words, cooldowns, areas

* Words, group, cooldown and mana: official library, read in December 2026.
* `group_s` 4 of exevo gran mas flam: fan tools, not checked on the official page.
* The official library does not publish areas. Circles of 21 and 37 tiles, the ring of 8 and the waves are our own drawings of what is seen in the game.
* Areas of the monk (14, 15 and 9 tiles, 5 targets, 21 tiles) and of the delayed ground spell (21 tiles, range 7, 3 s): tibiamonk.com, read in December 2026. How the tiles of the
  monk lie is a guess. The chain of exori med pug has 6 targets in the simulator: 5, and one more with the upgrade.
* The same site lists fewer tiles for some waves than we use (exevo tera hur 11 against our 17, exevo gran flam hur 17 against 22, exori min 3 against 6). Our shapes were kept because the
  recordings show more monsters hit, but part of that is the error of the messages described above.

## World

| value | kind | note |
|---|---|---|
| cave, box places, spawn tiles | invented | drawn by `tools/make_cave.py` with a fixed seed |
| health 26,000 to 34,000 and XP 19,000 to 25,000 of the monsters, their names, speeds and area attacks | invented | round values, in the size of what a party of this level hunts |
| time of a monster step | fan source | formula of the wiki (tibia.fandom.com, Formulae), from speed and floor |
| diagonal step of a monster 3 x, of a player 2 x | sources do not agree | parameter `map.diagonal` |
| respawn 90 s | assumed | in the recordings a place was full again when the party came back: 190 to 200 s after it had left +0.2 ± 0.2 new monsters against the mean of the place (n = 64 visits), 200 to 225 s 0.0 ± 0.1 (n = 348). The shortest absence was 184 s, so the true time is only known to be shorter than that |
| `target_change` 0.05 per second | assumed | sources go from 0.025 to 0.6 |
| `damage` 1.9, a factor for all hits and areas of the monsters | fitted | on seeds 1 to 8, so that as many of the druid's heals find the knight with 95 % health or more as in the recordings: 33 % for 34 % (4,057 casts, 3 hunts). With 1 it was 82 %. The factor also makes up for the assumed health, protection and heals of the players, so it says nothing about real monsters. How much damage is taken, how often the health is low and how many potions are used was not compared. Only the difference between two variants has a meaning. `from-reading` uses 1 when no player of the video heals another one, because the factor was fitted to a party with a healer |

## Public formulas

`tibia_hunt_sim.formulas` has the public damage formulas, and the table `formulas.SOURCES` says for each if it is official or fan knowledge. The simulator itself uses
only the step time and the leech of area hits from there.

## What was compared, not used

The values in `src/tibia_hunt_sim/data/targets.json` have their own `source` and `n`. [VALIDATION.md](VALIDATION.md) shows them next to the simulation.
