# The scenario file

A scenario is one JSON file. Start from a copy with explanations:

    hunt-sim new my-party.json                      # writes my-party.json and my-party.txt (the map)
    hunt-sim run my-party.json --seeds 1-8

`--from solo-loop` starts from the smaller example. Every block may have a key `help` with a text; the simulator ignores it.
Unknown names, wrong types and impossible values stop the program with a message for each problem. A key with a default can be left out.

Change a value without editing the file:

    --set players.paladin.attack[0].when=new_box    set a value (JSON or plain text)
    --set damage_factor*=1.1                        multiply
    --set monsters.respawn_s+=10                    add
    --set "players.*.damage*=1.1"                   all items of a group
    --set "+players.druid.cooldowns.exevo tera hur=5"    a leading + allows a name that is not there yet

`compare` changes only one of the two variants with `--set`. `--both PATH=VALUE` changes both, to ask the same question under another assumption.

Items of a list can be addressed by number (`attack[0]`). `help` texts are never changed by `*`.

Units: seconds in keys that end in `_s`, milliseconds in `step_ms`, tiles for distances (a diagonal step counts as one), percent for health and mana limits.

## Top level

| key | default | meaning |
|---|---|---|
| `format` | needed | always 1 |
| `name`, `about` | name needed | shown in the output |
| `map` | needed | see below |
| `route` | needed | names of the box places, in the order of the leader's round; after the last one he goes to the first one again |
| `species` | needed | the monsters |
| `monsters` | needed | how many, how they come back, how they follow |
| `leader` | needed | who leads, when he leaves a box, when he waits |
| `new_box` | see below | what `when: new_box` means |
| `damage_factor` | 1 | factor for the damage of all players |
| `players` | needed | one block for each player, the name of the block is the name of the player |
| `spells`, `shapes` | none | your own or changed spells and areas |
| `start` | none | begin in the middle of a hunt, see [start](#start) |

## map

| key | default | meaning |
|---|---|---|
| `file` | | text file beside the scenario, or the name of a map of the package |
| `rows` | | the map itself as a list of lines, in place of `file` |
| `ground` | 150 | friction of the floor; with the speed of a monster it gives the time of a step |
| `diagonal.players`, `diagonal.monsters` | 2 and 3 | cost of a diagonal step in straight steps. Public sources do not agree on 2 or 3 |

Characters of a map: `#` or a space is wall, `.` is floor, `*` is floor where a monster can be born, a letter `A` to `Z` is a box place.
Lines that begin with `;` are comments. `tools/make_cave.py` draws new invented caves. Do not put maps of the game into a public scenario.

## species

One block for each kind of monster. The names and values of the package are invented.

| key | default | meaning |
|---|---|---|
| `hp`, `xp` | needed | health, and experience for its death |
| `speed` | needed | speed of the monster; the step time follows from it and `map.ground` |
| `share` | 1 | how common it is, relative to the others |
| `melee`, `melee_spread` | needed, 0.5 | mean damage of a hit to a player beside it, and spread (uniform from 1 - spread to 1 + spread) |
| `turn_s` | 2 | seconds between two hits, and between two chances for an area attack |
| `areas` | none | list of area attacks: `shape`, `chance` for each turn, `damage` (mean), `spread` (0.3), `aim` (`self`, `target`, `direction`), `reach` (most tiles to the target) |
| `factors` | 1 | factor for each damage type (`physical`, `holy`, `fire`, `energy`, `earth`, `ice`, `death`). 1 is the average monster, because the damage of a spell already contains the resistances of the recorded monsters |

## monsters

| key | default | meaning |
|---|---|---|
| `points` | needed | how many of the tiles with `*` are used. A higher number only adds monsters, the others stay |
| `respawn_s`, `respawn_jitter` | needed, 0.25 | seconds from the death to the next life, plus or minus this share |
| `blocked_by_players` | false | true: no birth while a player can see the tile |
| `view`, `way` | [8, 6], 20 | a monster wakes when a player is so many tiles away (x, y) and the way to him is not longer than `way` steps |
| `target_change` | 0.05 | chance per second to follow another player. No good measurement; sources go from 0.025 to 0.6 |
| `blocked_s` | 2 | after this time without a free way to its target it takes the nearest player |
| `forget_s` | 3 | after this time without a player in view it stands still until somebody comes back |
| `damage` | 1 | factor for all damage of the monsters. `party-circuit` has a fitted value, see [DATA.md](DATA.md) |

## leader

| key | default | meaning |
|---|---|---|
| `who` | needed | name of the player who walks the route; the others follow him |
| `leave.rule` | `by_health` | `by_health`, `by_count` or `by_time` |
| `leave.tiles` | 3 | monsters within this distance count for the rule |
| `leave.table`, `leave.within_s`, `leave.rate` | table of `party-circuit`, 2, 1 | `by_health`: rows of [sum of the health in % up to, chance to be gone `within_s` seconds later]. 300 can be three healthy monsters or ten with 30 %. Count it in a hunt like this: one look per second, note the health, and note whether he had left 2 seconds later. The health falls in these 2 seconds, so the simulator takes the health of half that time ago; the metrics `knight.leave_50_pct` to `knight.leave_more_pct` of a run count the table again in the simulation. The default is the recorded table with its last two rows set lower, because they came out too high in the simulation ([DATA.md](DATA.md)). `rate` multiplies the chance per second: 2 leaves earlier, 0.5 later |
| `leave.count` | 2 | `by_count`: leave when so many monsters or fewer are left |
| `leave.seconds` | 10 | `by_time`: leave after this time |
| `leave.min_s`, `leave.max_s` | 4, 45 | never before, always after |
| `wait.behind`, `wait.count` | 4, 1 | on the way he stops while `count` monsters that follow him are more than `behind` tiles away |
| `wait.max_s`, `wait.lost` | 10, 9 | he waits at most so long for one way; monsters farther away than `lost` do not count |
| `challenge` | none | every `every_s` seconds the `count` nearest monsters within `tiles` turn to him for `hold_s` seconds |
| `stuck_s` | 4 | a player who is closed in so long changes places with a creature. The metric `pushes_per_h` counts it |

## new_box

`age_s` (1.5) and `health` (50): the box is new when the leader stopped not longer than `age_s` ago, or when the monsters within 3 tiles of him have
`health` % or more on average. Attack rules with `when` use it.

## players

| key | default | meaning |
|---|---|---|
| `vocation` | needed | `knight`, `paladin`, `druid`, `sorcerer`, `monk` (for the colour of the replay; the spells do the rest) |
| `hp`, `mana` | needed | full values |
| `taken` | 1 | part of a hit that gets through: armour, shield and resistances together |
| `damage` | 1 | factor for his damage |
| `step_ms` | needed | time of one straight step |
| `delay` | 0.24, 0.4 | `median_s` and `spread` of the delay after the spell is ready: from the moment when an attack spell can be cast (cooldown of the group and of the spell are over, enough monsters are in its area) to the cast. Log-normal, spread = sigma of the logarithm. Network delay is inside. He looks for monsters about 7 times per second, so a cast that waited for more monsters comes up to 0.15 s later than this |
| `heal_delay` | 0.24, 0.4 | the same for a heal and for a potion, each on its own: from the moment when it is possible (somebody in reach has less health than the limit, the cooldown is over, there is mana for it) to the cast |
| `attack` | none | ordered list, see below |
| `auto`, `auto_every_s` | none, 2 | basic attack: `auto knight`, `auto paladin`, `auto monk`. Its clock starts again with every attack spell |
| `cooldowns` | table | own cooldowns in seconds, by the words of the spell. Give the cooldown itself, not the shortest gap between two casts that you see: the `delay` comes on top of it. When `--set` puts another spell in the place of one with an own cooldown, this cooldown goes with the old spell; give the new one with `--set "+players.knight.cooldowns.exori mas=6"` |
| `heal` | none | ordered list of `spell`, `who`, `below`, `every_s`, see below |
| `potions` | none | list of `name`, `hp`, `mana`, `hp_below`, `mana_below` (in %); one potion per second |
| `leech.life`, `leech.mana` | 0 | % of the damage that comes back, with the public formula for area hits. The last hit of a monster counts only the health that it had left |
| `follow` | | see below |

**attack.** The first line that is ready, allowed and reaches enough monsters is cast: `spell`, `min_targets` (1), `when` (`always`, `new_box`, `old_box`,
`walking`, `never`), `aim` (default: from the spell). The same spell may be there twice with other limits. Aims: `self` (circle around the player), `best` (the
monster around which most others stand), `target` (his current target), `leader` (the tile of the leader), `direction` (the best of the four directions).

**heal.** The first line that is ready and helps somebody is cast. `who` is `self`, `leader`, the name of a player, or `weakest`: the player with the lowest health in % among those whom the spell reaches, himself
included. `below`: only when that player has less health than this, in %; 101 = always, 100 = as soon as anything is missing. A mass heal reaches the players in its circle, but not behind a wall. A single heal needs only
the range, walls do not stop it. A heal without range and shape (exura vita, exura gran san) is only for the caster himself. `every_s` (0): a fixed rhythm. This line comes again so many seconds after its last cast, on the beat and
without a delay; between the beats the other lines and the potions go on as usual. If another heal still blocks the cooldown on the beat, or nobody needs the heal then, it comes later and with the delay.

**follow.** `distance` (2): wished tiles to the leader. `nearer`, `farther` (0): share of the boxes in which he stands one tile nearer or farther. In a box he looks
every `settle_every_s` (1) for a tile with a good sum of `distance_weight` (1), `straight` (0, positive: same row or column as the leader) and `avoid` (0, positive:
few monsters beside him). `leave_delay_s` (1): he starts so long after the leader.

## spells and shapes

`src/tibia_hunt_sim/data/spells.json` has the known spells with cooldown, mana, damage per monster and area. Change one, or add one:

    "shapes": {"my-line": {"kind": "wave", "widths": [1, 1, 1, 1]}},
    "spells": {"exori gran": {"damage": 1700},
               "my spell": {"cooldown_s": 6, "mana": 100, "damage": 900, "shape": "my-line", "aim": "direction"}}

| field | default | meaning |
|---|---|---|
| `group` | `attack` | `attack`, `healing` or `auto` |
| `cooldown_s`, `group_s` | 0, 2 (healing 1) | own cooldown, and cooldown of the group |
| `second_group`, `second_group_s` | none | spells with the same second group block each other |
| `mana`, `range` | 0 | cost, and most tiles to the target |
| `damage`, `heal`, `spread` | 0, 0, 0.3 | mean for each target, uniform from 1 - spread to 1 + spread |
| `type` | `physical` | damage type, for the `factors` of a species |
| `delay_s` | 0 | the spell hits this long after the cast, on the tiles chosen at the cast |
| `shape`, `aim` | none, `self` | area and default aim |

Shapes: `circle` with `r2` (all tiles with dx² + dy² up to this number; `hole: true` without the centre), `wave` with `widths` (width of each row in front of the player)
and `beside` (tiles on each side of him), `chain` with `count` and `jump` (monsters, and tiles from one to the next).

`tibia_hunt_sim.formulas` has the public damage formulas for people who want to calculate `damage` for their own character.

## start

Without this block the leader begins on the last place of the route, everybody has full health and every spawn point has its monster; the first 5 minutes are not counted. With the block the run begins with the instant that it describes, and there is no warm-up. `hunt-sim reproduce` writes it from a recorded hunt. Only the first instant comes from the block, then the simulator goes on by its own rules.

| key | default | meaning |
|---|---|---|
| `next` | 0 | the place where the leader goes to or stands, as a number in `route` (0 is the first one) |
| `in_box_s` | null | he stands there since so many seconds; null: he is on his way |
| `players.NAME.x`, `.y` | needed for the leader | tile of the map, from its top left corner. A player without a line begins beside the leader |
| `players.NAME.hp`, `.mana` | 100 | in % |
| `monsters` | none | list of `{"species", "x", "y", "hp"}`, health in %. Each one takes the place of the monster of the nearest spawn point, so the hunt has as many monsters as before |
| `later` | none | list of `[x, y, seconds]`: this spawn point is empty now and gets its monster after so many seconds |

All spawn points without a line have their monster, and it sleeps until a player comes near.

## How the clock and the luck work

* Everything happens on a queue of moments in milliseconds. The first 5 minutes are not counted (`warmup`).
* Every kind of luck has its own stream of random numbers: respawn and species of each spawn point and life, damage of each cast, delays of each player, the patience
  of the leader at each box. A change of the paladin does not change the random numbers of the others, so two variants on the same seed have the same start.
  Later the worlds drift apart, because other monsters are killed at other times. After half an hour two runs on the same seed are only a little more alike than two runs on different seeds
  (see [EXPERIMENTS.md](EXPERIMENTS.md)), so it is the number of runs that makes a small difference visible.
* The same scenario, seed and version give the same numbers on every computer. Results of different versions can differ.
