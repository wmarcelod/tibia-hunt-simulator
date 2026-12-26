# A scenario from your own video

`from-reading` makes a scenario from a recorded hunt: your map, your route, your monsters, your habits. Then you can ask the simulator about your own hunt. `reproduce` shows the recorded hunt and a simulated one on the same board, and `check` says how near they are. The way from the video to there:

| step | command | gives |
|---|---|---|
| read the video | `tibia-vod run hunt.mp4 -o hunt.jsonl` | a reading: one file |
| as tables, when you want them | `tibia-vod tables hunt.jsonl -o hunt-folder` | a hunt folder: `hunt.json` and nine tables |
| scenario | `hunt-sim from-reading hunt.jsonl --fit` or `... hunt-folder --fit` | `my-hunt.json` and its map, for `run`, `compare`, `sweep`, `replay` |
| what could be better | `hunt-sim ideas hunt-folder --scenario my-hunt.json` | `ideas.html` |
| both hunts on one page | `hunt-sim reproduce hunt-folder --scenario my-hunt.json` | `reproduce.html` |
| how near | `hunt-sim check hunt-folder` | a table |

 **The files are private.** The scenario and the map show where you hunt, with the names of the monsters. Do not publish them. Players are written as roles, but `--json` and the question for a missing role print their names.

## What goes in

A file of [tibia-vod-reader](https://github.com/wmarcelod/tibia-vod-reader), made with `tibia-vod run` from a video of one player, or a hunt folder made with `tibia-vod tables`. Both give the same scenario. The file can be packed with gzip (`.jsonl.gz`). Unknown records and fields are ignored, values may be missing, and creatures that the reader only filled in do not count.

* **30 minutes, on one floor.** Use 3 full laps or more; short readings give a thin map (see below). Of several floors only the one with the longest time is used.
* **The own place**: the position on the map, or the movement of the picture (`track`). Without both there is an error.
* **Laps.** When nobody comes back to the same place, the simulated leader walks there and back between the box places that were visited one after the other, and nothing is compared per lap. The report says so.
* **A place on the map** is better than the movement of the picture. Without it the errors of the steps add up. When the laps then do not agree about the places, the route is one single lap, the one nearest to the usual time, and the report names it.
* **1080p.** For 720p say `--miss 0.7`, because the reader finds fewer monsters there. This was not tested.
* Vocations come from the spells that were read. For the others the program stops and prints the lines to add: `--role "Some Knight=knight"`, or `none` to leave a player out.

### A hunt folder

The tables are read as Parquet, which needs the package `pyarrow` (`pip install pyarrow`), or as CSV without it (`tibia-vod tables --csv`). The programs of the Windows download read CSV only. A folder can hold more than a file:

* **More than one screen of the same hunt.** The one with the most pictures is the main one; `--screen druid-1` takes another. The others fill holes: members that the main screen does not show, and monsters that make floor for the map. For that both screens must see each other: a second screen is used when both show the same distance between the two players in 60 % or more of at least 30 pictures. A clock that is wrong by up to a minute is found in this way and corrected. Else the notes say that the screen was not used, and then its bars and spells are not used either. When a second screen knows its place on the map and the main one does not, the notes tell you to try it.
* **Vocations** come from `people.role`, so the program does not ask for them.
* **Kills, damage, damage taken and experience** when the hunt has a log of the game, an open Party Hunt panel or an open XP panel. They count only for the time that `coverage` gives as read. Everything else is "not in the data", never 0.

## Example

The reading here is synthetic: a simulated hunt of the invented scenario `solo-loop`, written as a reader would see it. Your own file takes the place of `reading.jsonl`. `...` stands for lines that were left out here.

```
$ hunt-sim export solo-loop --as-seen-by paladin --miss 0.3 --minutes 30 --seed 7 -o reading.jsonl
$ hunt-sim from-reading reading.jsonl -o my-hunt.json --fit
Measured in the video
  30.0 min, one picture per 0.5 s, seen by the paladin. The paladin leads (alone)
  map: 58 x 66 tiles; 592 floor tiles were seen, 42 holes were filled, 0 tiles come from fast walks. Where nobody stood there is a wall
  full laps: 15, 9 of them with exactly this order of stops; 6 stops at other places
  box  x,y on the map  in laps  median s  n
  A             54,30       15        11  15
  ... (B to F)
  G              37,8       15         9  15
  monsters (seen for 3 s or more): Dust Gnawer 455, Ember Shrike 209
  new monsters per lap: 42.6. One that the reader loses for a long time counts twice, one that it never sees is missing
  paladin: attack order: exevo mas san (from 3), exori dir moe (from 1), exori dir san (from 1), exevo mas san (from 1)
  paladin: casts: exori dir moe 355, exevo mas san 251, exori dir san 169

Set by runs of the simulator (14 runs of 10 min), not seen in the video
  health of the monsters: 9,000 for each, so that the damage of the party kills the new monsters of the video
  damage_factor: 1.05 (default)
  Only health divided by damage means something: both can be wrong by the same factor
  monsters.points: 54, so that a box and a lap have as many as in the video
  leader.leave.rate: 0.33 (default 1), so that a box lasts as long as in the video

  ...
Video and simulation, both measured in the same way (3 runs of 10 min, seeds 101 to 103, 30 % of the monsters hidden as a reader misses them)
value             video    n        simulated  difference      fitted  what
lap_s               116   15      108 +- 6.41        -6 %          no  seconds of a lap (median)
boxes_per_lap      7.44  116    7.56 +- 0.431        +2 %          no  stops of 4 s or more with 3 or more monsters near
box_s              10.0  115     9.3 +- 0.639        -7 %  leave.rate  mean seconds of such a stop
box_monsters       5.27  116    5.63 +- 0.395        +7 %      points  most monsters within 3 tiles that were read at one time, mean
monsters_per_lap   42.6  664     42.5 +- 3.47        -0 %      points  new monsters per lap, seen for 3 s or more
deaths_per_lap     31.9  497     31.2 +- 4.31           -    no check  monsters that disappeared with 35 % health or less, per lap: in a video a lower limit
attack_s           2.35  774  2.41 +- 0.00848        +2 %          no  time between two attack spells of the own character (median)
The simulator itself counts 43.3 kills per lap, 6.89 monsters in a box (within 5 tiles) and 1,458 kills per hour.
+- is the standard deviation of the runs.
A line with "no" was not fitted: it shows how good the scenario is. "no check": the simulated monsters are read better than real ones.
```

With an earlier version of this program the hunt behind this reading made 1,442 kills per hour and its copy 1,472 (4 runs of 30 minutes each), 2 % too many. `hunt-sim replay my-hunt.json` shows the board, and `run`, `compare` and `sweep` work as with every scenario. The map is a text file: correct it by hand where you know better.

## Reproduce: the recorded hunt and a simulated one

```
hunt-sim reproduce hunt-folder --scenario my-hunt.json --from 12:30 --minutes 5
```

writes one page with the 2D board of the recorded hunt. The buttons on top change to the simulated hunt, on the same map and at the same moment. The simulator begins with the same picture and goes on alone. With `--set PATH=VALUE` the page has a third hunt with this change. Without `--from` it begins where the lap of the route begins. Without `--scenario` the scenario is made first, which takes some minutes. The output for a synthetic hunt of `party-circuit` (30 minutes seen by the druid, seed 7, `--miss 0.3`, made into a folder with `tibia-vod tables`), made with an earlier version whose monsters did about half of the damage, so your numbers will differ:

```
from 12:30 of the hunt, 5.0 min, seed 1; 0 % of the time was not read
  taken from the picture at 12:30: the places of knight, druid, sorcerer, monk, paladin, and 5 monsters with place and health
  taken from the recording around it: the leader stands in box D since 10 s
  taken from the 90 s before: 35 spawn points whose monster died, empty until the respawn time is over
  assumed: 4 spawn points in the picture without a monster: the next one comes after half of the respawn time
  assumed: all other spawn points have a monster that sleeps: what stood outside the picture is not known
  assumed: all spells and potions are ready

value                                                                                                   recorded  simulated
kills per hour                                                                                   not in the data  1,920
monsters that vanished with little health in the picture, per hour (a lower limit of the kills)            1,354  1,450
spells of druid per minute                                                                                  76.7  76.9
of these attack spells                                                                                      27.2  27.0
monsters within 3 tiles of the leader, mean                                                                 4.29  4.25
lowest health of knight, % (in two readings in a row)                                                       88.9  91.8
lowest health of druid, % (in two readings in a row)                                                        65.7  70.1
lowest health of sorcerer, % (in two readings in a row)                                                     90.1  90.2
lowest health of monk, % (in two readings in a row)                                                         90.2  89.9
lowest health of paladin, % (in two readings in a row)                                                      90.2  90.3

Both sides were measured in the same way: one screen, and 30 % of the simulated monsters are hidden as a reader misses them.
The two sides are equal at the start only. This is one run with one seed, not a forecast of the hunt.
```

The lines at the top say exactly what the first instant of the simulation was taken from and what was assumed because the picture did not show it. The seed changes only the luck after that. So the page shows whether the simulated party hunts in the same way: it does not say what would have happened.

## Check: how near is it

```
hunt-sim check hunt-folder --runs 5
```

makes the scenario from the first half of the hunt (always with `--fit`, unless you say `--no-fit`) and compares it with the second half, which it has never seen. The last column but one says whether the simulation is inside the range of the recording's own parts: a simulation cannot be nearer to a hunt than the parts of the hunt are to each other. The same synthetic hunt and the same earlier version; the lines of the other members are left out here:

```
The scenario was made from the first 15.0 min of the hunt (4 full laps) and is compared with the 15.0 min after them.
simulated: mean of 5 runs of 15 min (seeds 201 to 205), in brackets the lowest and the highest run.
own parts: lowest and highest of 3 equal parts of the recording, 10.0 min each.

value                          recorded                           simulated  difference       own parts       inside  what
lap_s                               216                    226 (219 to 231)        +4 %      215 to 220           no  seconds of a lap (median)
boxes_per_lap                      11.8                 14.1 (13.1 to 15.1)       +20 %    11.7 to 12.3           no  stops of 4 s or more with 3 or more monsters near
box_s                              9.73                 8.78 (8.03 to 9.39)       -10 %     9.2 to 9.64  no (fitted)  mean seconds of such a stop
box_monsters                       8.53                 7.81 (7.42 to 8.04)        -8 %    8.26 to 8.81  no (fitted)  most monsters within 3 tiles at one time, mean of the stops
monsters_per_lap                    121                    125 (121 to 127)        +3 %      122 to 124  no (fitted)  new monsters per lap, seen for 3 s or more
monsters_per_h                    2,019              1,997 (1,958 to 2,022)        -1 %  2,014 to 2,070  no (fitted)  the same per hour
near_leader                        4.45                  4.27 (4.14 to 4.4)        -4 %    4.26 to 4.49          yes  monsters within 3 tiles of the leader, mean over the time
gone_per_h                        1,443              1,524 (1,454 to 1,594)        +6 %  1,397 to 1,500     no check  monsters that vanished with little health in the picture
kills_per_h                not measured              2,084 (2,051 to 2,107)           -    not measured            -  kills in the log of the game
xp_per_h                   not measured                        not measured           -    not measured            -  experience of druid as the game counts it; the simulator has it only before sharing and bonus
casts_per_min                      77.2                 76.4 (75.8 to 77.0)        -1 %    76.8 to 77.6           no  spells of druid
attacks_per_min                    27.3                 27.0 (26.6 to 27.2)        -1 %    27.1 to 27.3           no  attack spells of druid
attack_s                           2.17                 2.16 (2.14 to 2.16)        -1 %    2.17 to 2.17           no  time between two attack spells of druid (median)
knight.health_p5                   94.6                 94.6 (94.2 to 95.1)        -0 %      94.7 to 95           no  health of knight in %: 5 % of the time it is lower
knight.damage_share_pct    not measured                 16.5 (16.4 to 16.6)           -    not measured            -  share of knight in the damage
knight.taken_per_h         not measured  2,461,651 (2,372,670 to 2,538,596)           -    not measured            -  damage that knight took
druid.distance                     3.87                  3.83 (3.8 to 3.87)        -1 %    3.84 to 3.89           no  tiles from druid to the leader, mean
druid.health_p5                    75.5                 75.3 (74.6 to 75.7)        -0 %    75.6 to 75.9           no  health of druid in %: 5 % of the time it is lower
druid.damage_share_pct     not measured                 16.2 (16.1 to 16.5)           -    not measured            -  share of druid in the damage
druid.taken_per_h          not measured        371,357 (326,261 to 402,961)           -    not measured            -  damage that druid took
...

4 of 15 values that were not fitted are inside the range of the recording's own parts.
"not measured": it is not in the data, that does not mean 0.  Kills, damage and damage taken of the simulation come from the simulator itself, all other numbers through one screen on which 30 % of the monsters are missed.
This says how near the scenario is to this hunt. It does not say that a change in the scenario would have the same effect in the game.
```

Read "no" together with the difference. The range of three parts is narrow, so a value can be outside of it and still be near: here the spells per minute are 1 % away and outside. "not measured" means that the value is not in the data. Kills, damage shares and damage taken appear when the hunt has a log or a Party Hunt panel. A synthetic hunt is the best case, because the simulator made it.

## What comes from the video and what does not

| from the video | set by runs of the simulator | default of `party-circuit` |
|---|---|---|
| floor, order and place of the boxes, kinds of monsters and their shares, where they appear | health of the monsters (`--health` if you know it, then the damage is set) | damage, areas and habits of the others, their spells |
| who leads, distances to him, how late each one follows | number of monsters, with `--fit` more exactly | speed, hits and areas of the monsters, respawn time |
| own attack order, own cooldowns, pause between attacks, rhythm of the heals | with `--fit`: how early the leader leaves a box | when the leader waits; XP is 0 without `--xp` |

**Do not ask it about damage taken.** The monsters hit as in `party-circuit`: 1.9 times the values of its table, fitted to one party with a healer. When no player of the video heals another one, they hit with the values of the table. Both say nothing about
your monsters. The damage taken, the lowest health and the potions of the copy were not compared with anything.

## How good is it

Tested with a known truth: 15 simulated hunts of 30 minutes were written as readings, with 30 % of the monsters hidden and errors like those of a real reader added. Then a scenario was built from each and compared with the hunt it came from (3 runs of 20 minutes each). 10 were party hunts, 5 of a player alone. 5 of the parties differed from the default: faster or slower monsters, less damage, or a leader with other habits.

| with `--fit`, difference from the truth | median size | all 15 hunts |
|---|---|---|
| kills per hour | 4 % | -6 to +11 % |
| kills per lap | 5 % | -10 to +17 % |
| laps per hour | 4 % | -19 to +9 % |
| seconds in a box | 6 % | -14 to +15 % |
| monsters in a box | 3 % | -12 to +3 % |
| seconds between two boxes | 8 % | -11 to +53 % |
| damage per hour | 4 % | -17 to +52 % |
| monsters alive when the leader leaves | 24 % | -61 to +77 % |

* **Always use `--fit`.** Without it the 5 hunts alone had 29 to 34 % too few kills per hour, the 10 party hunts were within 8 %.
* The large errors come from players who differ from the default. For a player alone the damage was 39 to 52 % too high: his damage cannot be seen, only the balance with the health. XP per hour, and damage as a number, say nothing about your game.
* Map: 0.5 to 2.4 % of the floor was wrong, 13 to 27 % of the true floor was missing because nobody stood there. 11 of 15 hunts had exactly the right box places, 4 had one too many.
* The `*` tiles are weak: 81 to 97 % of the true ones have one within 2 tiles, but random floor reaches 73 to 77 %. "from 3" in the attack order is a rough guess. Deaths are only a lower limit.
* **Short readings are worse.** 4 readings of 7 to 11 minutes: kills per hour -21 to -3 %, laps per hour -28 to -2 %. Floor that was never seen is missing, so the laps become too long. A real video has more holes than these readings: expect larger errors.
* The own attack order was right in 25 of 26 readings with two or three attack spells, but only in 8 of 19 readings with four to six (45 readings with a known truth; most of them were also used to write this step). In 11 of the 12 wrong ones a note names every pair that is out of order, in one it did not. So read the notes, and when you know the order of the player, put his spells in it.
* A shorter cooldown is an upper limit, most of all a long one, because he can have waited for monsters or for another spell: 16 s were found where 14 s were true, 10.5 s where 7.5 s were true, and 20.5 s where 20 s were true. The cooldowns of 4 and 6 s were right. A spell with charges gets its usual gap as cooldown (22 s in 6 of 6 readings of a monk, as in the original), because the simulator has no charges.

The table and the first five points were measured with an earlier version: this engine, but before the order of the attacks was repaired and before hunt folders could be read. The last two points were measured with the repaired order and the engine before this one.

### With recorded hunts

`check` with 25 recorded party hunts of 10 minutes to 2 hours that have the place on the map. 23 could be compared. One is too short for two parts, and in one no picture shows the leader, so it has no route. Each scenario was made from the first half and compared with the second half (3 runs; one check took 27 to 81 s). n counts hunts, or members of all hunts together. The hunts are alike, so this says little about other kinds of hunts.

**Measured with an earlier version.** Its monsters did about half of the damage (`damage` 1, now 1.9 for a party with a healer), and it read the order of the attacks in another way. So the lines about health and damage taken do not hold for this version. They were not measured again.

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

* **Way, boxes and number of monsters come out near.** That is what the scenario takes from the video.
* **Few laps make a bad scenario.** With 7 laps or more in the first half (18 hunts) there were +12 % stops per lap on average, with 3 or 4 laps (5 hunts) +75 %. The other sign of trouble is the note that the leader is seldom in the picture.
* **Danger does not.** The monsters are those of `party-circuit`. In that version they hit much too weakly for these hunts: the simulated party had more health and took about a fifth of the damage (mean). Set `melee`, `areas` and the healing yourself before you ask anything about health, deaths or potions.
* **Damage shares are defaults too**: the share of one member can be far off.
* **Kills per hour are too high** where a log tells the truth: a reader that loses a monster for a long time counts it twice. Other values of `--miss` did not make it better (tried with one hunt).

Trust the comparison at the end of the report more than this table. When a line without a fit is far off, do not use the scenario for questions about it. Two variants of one scenario share its errors, so a difference between them should be safer than a single number. That was not measured.
