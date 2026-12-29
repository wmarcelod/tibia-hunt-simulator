# Scenario from a video

| step | command | output |
|---|---|---|
| read the video | `tibia-vod run hunt.mp4 -o hunt.jsonl` | a reading: one file |
| tables, optional | `tibia-vod tables hunt.jsonl -o hunt-folder` | a hunt folder: `hunt.json` and nine tables |
| scenario | `hunt-sim from-reading hunt.jsonl --fit` or `... hunt-folder --fit` | `my-hunt.json` and its map, for `run`, `compare`, `sweep`, `replay` |
| ideas | `hunt-sim ideas hunt-folder --scenario my-hunt.json` | `ideas.html` |
| recorded and simulated hunt on one page | `hunt-sim reproduce hunt-folder --scenario my-hunt.json` | `reproduce.html` |
| difference from the recording | `hunt-sim check hunt-folder` | a table |

Do not publish the scenario and the map: they show the hunting place and the names of the monsters. Players are written as roles, but `--json` and the question
for a missing role print their names.

## Input

A file of [tibia-vod-reader](https://github.com/wmarcelod/tibia-vod-reader) (`tibia-vod run`, also packed as `.jsonl.gz`) or a hunt folder (`tibia-vod tables`).
Both give the same scenario. Unknown records and fields are ignored, values may be missing, and creatures that the reader only filled in do not count.

* About 30 minutes on one floor, with 3 full laps or more. Of several floors only the one with the longest time is used.
* The own place is needed: the position on the map, or the movement of the picture (`track`), where the errors of the steps add up. When the laps then do not
  agree, the route is the one lap nearest to the usual time.
* Without laps the leader walks there and back between the visited box places, and nothing is compared per lap.
* 1080p. For 720p use `--miss 0.7` (not tested).
* Vocations come from the spells that were read. When one is missing, the program stops and prints the `--role` lines to add.

### Hunt folder

* Tables in Parquet or CSV (`tibia-vod tables --csv`). Vocations come from `people.role`.
* With more than one screen, the one with the most pictures is the main one. The others add members that it does not show, and floor for the map. A second screen
  is used when both show the same distance between the two players in 60 % or more of at least 30 pictures; a clock that is wrong by up to a minute is corrected.
  Otherwise the notes say that it was not used. They also say when only another screen has the place on the map.
* Kills, damage, damage taken and experience are read when the hunt has a log of the game, an open Party Hunt panel or an open XP panel, and only for the time in
  `coverage`. Everything else is "not in the data".

## Options

| option | meaning |
|---|---|
| `-o` | scenario file (default `my-hunt.json`); the map is written beside it as `.txt` |
| `--fit` | also fit the number of monsters, how early the leader leaves a box, and kills and damage taken when the hunt has them ([below](#kills-and-damage-taken)). Recommended |
| `--screen druid-1` | main screen of a folder with more than one |
| `--leader NAME` | the player who walks in front (default: the knight, or the one who gets most of the heals) |
| `--role "Some Knight=knight"` | vocation of a player; `none` leaves him out |
| `--health SPECIES=NUMBER` | health of a monster; the damage of the party is then set and not the health. 10 species are in `src/tibia_hunt_sim/data/monsters.json` |
| `--xp SPECIES=NUMBER` | experience of a monster (default: `monsters.json`, else 0) |
| `--miss` | share of the monsters that the reader did not find (default 0.3) |

`reproduce` and `check` fit by default; `--no-fit` switches it off. All options: `hunt-sim from-reading --help`.

## Example

The reading is synthetic, made from the invented scenario `solo-loop`. Lines were left out at `...`.

```
$ hunt-sim export solo-loop --as-seen-by paladin --miss 0.3 --minutes 30 --seed 7 -o reading.jsonl
$ hunt-sim from-reading reading.jsonl -o my-hunt.json --fit
Measured in the video
  30.0 min, one picture per 0.5 s, seen by the paladin. The paladin leads (alone)
  map: 58 x 66 tiles; 592 floor tiles were seen, 42 holes were filled, 0 tiles come from fast walks. Where nobody stood there is a wall
  full laps: 15, 9 of them with exactly this order of stops; 6 stops at other places
  ...
Set by runs of the simulator (14 runs of 10 min), not seen in the video
  health of the monsters: 9,200 for each, so that the damage of the party kills the new monsters of the video
  damage_factor: 1.05 (default)
  monsters.points: 52, so that a box and a lap have as many as in the video
  leader.leave.rate: 0.32 (default 1), so that a box lasts as long as in the video
  ...
Video and simulation, both measured in the same way (3 runs of 10 min, seeds 101 to 103, 30 % of the monsters hidden as a reader misses them)
value             video    n        simulated  difference      fitted  what
lap_s               116   15      109 +- 7.26        -6 %          no  seconds of a lap (median)
boxes_per_lap      7.44  116   7.18 +- 0.0467        -4 %          no  stops of 4 s or more with 3 or more monsters near
box_s              10.0  115    9.63 +- 0.823        -4 %  leave.rate  mean seconds of such a stop
box_monsters       5.27  116     5.43 +- 0.27        +3 %      points  most monsters within 3 tiles that were read at one time, mean
monsters_per_lap   42.6  664     41.1 +- 2.71        -4 %      points  new monsters per lap, seen for 3 s or more
deaths_per_lap     31.9  497     28.5 +- 1.73           -    no check  monsters that disappeared with 35 % health or less, per lap: in a video a lower limit
attack_s           2.35  774  2.41 +- 0.00837        +2 %          no  time between two attack spells of the own character (median)
```

`+-` is the standard deviation of the runs. Only health divided by damage has a meaning: both can be wrong by the same factor. The map is a text file and can be
corrected by hand.

## reproduce

```
hunt-sim reproduce hunt-folder --scenario my-hunt.json --from 12:30 --minutes 5
```

One page with the 2D board of the recorded and of the simulated hunt, on the same map and from the same instant.

| option | meaning |
|---|---|
| `--set PATH=VALUE` | adds a third hunt with this change |
| `--from` | start (default: where the lap of the route begins) |
| `--scenario` | without it the scenario is made first, which takes some minutes |
| `--seed` | luck after the first instant |

The output lists what the first instant was taken from, what was assumed, and the recorded and simulated values of the time shown:

* Taken from the picture: places of the players, and monsters with place and health. From the recording around it: where the leader stands and since when. From the
  90 s before: spawn points whose monster died.
* Assumed: a visible spawn point without a monster gets the next one after half of the respawn time, all other spawn points have a sleeping monster, all spells and
  potions are ready.

It is one run with one seed, equal to the recording at the start only.

## check

```
hunt-sim check hunt-folder --runs 5
```

Makes the scenario from the first half of the hunt and compares it with the second half. Extract for a synthetic hunt of `party-circuit` (30 minutes seen by the
druid), from an earlier version:

```
value                          recorded                           simulated  difference       own parts       inside  what
lap_s                               216                    226 (219 to 231)        +4 %      215 to 220           no  seconds of a lap (median)
boxes_per_lap                      11.8                 14.1 (13.1 to 15.1)       +20 %    11.7 to 12.3           no  stops of 4 s or more with 3 or more monsters near
box_s                              9.73                 8.78 (8.03 to 9.39)       -10 %     9.2 to 9.64  no (fitted)  mean seconds of such a stop
near_leader                        4.45                  4.27 (4.14 to 4.4)        -4 %    4.26 to 4.49          yes  monsters within 3 tiles of the leader, mean over the time
gone_per_h                        1,443              1,524 (1,454 to 1,594)        +6 %  1,397 to 1,500     no check  monsters that vanished with little health in the picture
kills_per_h                not measured              2,084 (2,051 to 2,107)           -    not measured            -  kills in the log of the game
```

| column | meaning |
|---|---|
| `simulated` | mean of the runs, lowest and highest run in brackets |
| `own parts` | lowest and highest of 3 equal parts of the recording |
| `inside` | whether the simulation is inside that range. The range is narrow, so read it together with `difference` |
| `not measured` | not in the data |

Kills, damage and damage taken of the simulation come from the simulator itself, all other numbers through one screen on which 30 % of the monsters are missed. In
this synthetic hunt, the best case, 4 of 15 values that were not fitted are inside.

## Source of the values

| from the video | set by runs of the simulator | default of `party-circuit` |
|---|---|---|
| floor, order and place of the boxes, kinds of monsters and their shares, where they appear | health of the monsters, or the damage when the health is known | damage, areas and habits of the others, their spells |
| who leads, distances to him, how late each one follows | number of monsters, more exact with `--fit` | speed, hits and areas of the monsters, respawn time (at most two thirds of a lap) |
| own attack order, own cooldowns, pause between attacks, rhythm of the heals | with `--fit`: how early the leader leaves a box | when the leader waits; XP of species that are not in `monsters.json` |

Monsters that did not walk in the video are left out.

### Kills and damage taken

With `--fit`, and only when the hunt has the data:

| value | from the log of the game | without a log |
|---|---|---|
| kills per hour | kills | damage of the Party Hunt panel / health of the monsters, when it is known for 90 % of them. In four hunts with both: 2 to 10 % more than the log |
| damage taken | of each member | healing of the panel / 0.86, for the party. In the same four hunts: 0.84 to 0.88 |
| damage share of each member | damage | damage of the panel |

Without these data the monsters hit 1.9 times as hard as in the table of `party-circuit`, a factor fitted to one party with a healer, or 1 time when no player of the
video heals another one. Lowest health, deaths and potions are not reliable in any case ([Recorded hunts](#recorded-hunts)).

## Accuracy

### Synthetic hunts

15 simulated hunts of 30 minutes (10 of a party, 5 of a player alone) were written as readings with 30 % of the monsters hidden and errors like those of a real
reader. The scenario made from each one with `--fit` was compared with its original (3 runs of 20 minutes), with an earlier version:

| difference from the truth | median size | all 15 hunts |
|---|---|---|
| kills per hour | 4 % | -6 to +11 % |
| kills per lap | 5 % | -10 to +17 % |
| laps per hour | 4 % | -19 to +9 % |
| seconds in a box | 6 % | -14 to +15 % |
| monsters in a box | 3 % | -12 to +3 % |
| seconds between two boxes | 8 % | -11 to +53 % |
| damage per hour | 4 % | -17 to +52 % |
| monsters alive when the leader leaves | 24 % | -61 to +77 % |

* Without `--fit`: kills per hour 29 to 34 % too low for the 5 hunts alone, within 8 % for the 10 party hunts.
* Player alone: damage 39 to 52 % too high.
* Map: 0.5 to 2.4 % of the floor wrong, 13 to 27 % of the true floor missing because nobody stood there. 11 of 15 hunts had exactly the right box places, 4 had one
  too many.
* 81 to 97 % of the true `*` tiles have one within 2 tiles; random floor reaches 73 to 77 %.
* 4 readings of 7 to 11 minutes: kills per hour -21 to -3 %, laps per hour -28 to -2 %.
* Own attack order (45 readings): right in 25 of 26 with two or three attack spells, in 8 of 19 with four to six. A note named every wrong pair in 11 of 12 wrong
  ones. "from 3" in the order is a rough guess.
* Own cooldowns: 4 and 6 s were right. Longer ones are upper limits: 16 s found for 14 s, 10.5 s for 7.5 s, 20.5 s for 20 s. A spell with charges gets its usual
  gap (22 s in 6 of 6 readings of a monk).

### Recorded hunts

Version 0.3.0, six hunts: `from-reading --fit` on the whole hunt, then the scenario with other seeds against the same hunt. Kills and damage taken are fitted, so these
two columns show that the fit works and not how well another hunt is predicted. Hunts A and B gave the heals and the size of the hits.

| hunt | source | kills per hour, recorded and simulated | damage taken per hour, million | knight below 70 % health, % of the time | druid below 70 % |
|---|---|---|---|---|---|
| A | log | 2,058, 2,192 (+7 %) | 22.1, 22.9 (+3 %) | 11, 17 | 11, 12 |
| B | log | 2,065, 2,092 (+1 %) | 22.5, 22.9 (+2 %) | 9, 23 | 11, 14 |
| C | log | 1,895, 1,959 (+3 %) | 19.9, 20.6 (+3 %) | 9, 13 | 12, 13 |
| D | log | 2,107, 2,194 (+4 %) | 24.3, 23.6 (-3 %) | 13, 21 | 12, 17 |
| E | panel | 2,146, 2,260 (+5 %) | 23.4, 23.3 (-1 %) | 12, 22 | 12, 13 |
| F | panel | 1,947, 1,933 (-1 %) | 22.5, 22.4 (-1 %) | 4, 22 | 9, 15 |

* Hunts with a log: damage share of each member within 1 point, damage taken of each member within 7 %.
* The health falls too often. A player reaches zero 32 to 60 times per hour (all five together), in the recordings never.

#### Earlier version, 25 hunts

`check` with 25 recorded party hunts of 10 minutes to 2 hours that have the place on the map (3 runs, 27 to 81 s for each check). 23 could be compared: one is too
short, and in one the leader is never in the picture. n counts hunts, or members of all hunts together. Measured with an earlier version, whose monsters did about
half of the damage and which read the attack order in another way, so the lines about kills, damage share, health and damage taken do not hold for this version.

| difference from the second half | n | half of them within | mean | all | inside the range of the hunt's own parts |
|---|---|---|---|---|---|
| seconds of a lap | 23 | 3 % | 0 % | -24 to +45 % | 14 of 23 |
| stops with a box per lap | 23 | 13 % | +26 % | -8 to +163 % | 6 of 23 |
| seconds in a box | 21 | 7 % | +1 % | -33 to +36 % | fitted |
| monsters in a box | 23 | 6 % | 0 % | -23 to +10 % | fitted |
| new monsters per hour | 23 | 4 % | -1 % | -9 to +14 % | fitted |
| monsters near the leader, mean | 23 | 12 % | -2 % | -38 to +43 % | 5 of 23 |
| seconds between two attack spells | 23 | 2 % | +4 % | -5 to +33 % | 7 of 23 |
| attack spells per minute | 23 | 17 % | +12 % | -14 to +28 % | 2 of 23 |
| distance of a member to the leader | 83 | 12 % | -12 % | -70 to +15 % | 5 of 81 |
| share of a member in the damage | 82 | 15 % | +1 % | -33 to +70 % | 13 of 82 |
| kills per hour, log against simulator | 8 | 23 % | +25 % | -1 to +59 % | 1 of 8 |
| health that a member is under 5 % of the time | 108 | 38 % | +38 % | -30 to +297 % | 1 of 105 |
| damage that a member takes | 24 | 79 % | -78 % | -87 to -60 % | 0 of 24 |

* Stops per lap: +12 % on average with 7 laps or more in the first half (18 hunts), +75 % with 3 or 4 laps (5 hunts).
* Results are also worse when the notes say that the leader is seldom in the picture.
* Kills per hour are too high: a monster that the reader loses for a long time counts twice. Still so for a hunt without a log and without a panel.

When a value that was not fitted is far off in your own report, do not use the scenario for questions about it.
