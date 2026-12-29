# Scenario file

JSON file with the map, the monsters and the players.

    hunt-sim new my-party.json                      # writes my-party.json and my-party.txt (the map)
    hunt-sim run my-party.json --seeds 1-8

`--from solo-loop` starts from the smaller example. Keys with a default can be left out. Unknown names, wrong types and impossible values stop the program with a
message for each. Every block may have a text in `help`, which is ignored.

Changes without editing the file:

    --set players.paladin.attack[0].when=new_box    set a value (JSON or plain text)
    --set damage_factor*=1.1                        multiply
    --set monsters.respawn_s+=10                    add
    --set "players.*.damage*=1.1"                   all items of a group
    --set "+players.druid.cooldowns.exevo tera hur=5"    a leading + allows a name that is not there yet

In `compare`, `--set` changes one of the two variants and `--both PATH=VALUE` changes both.

Units: seconds in keys that end in `_s`, milliseconds in `step_ms`, tiles for distances (a diagonal step counts as one), percent for health and mana limits.

## Top level

| key | default | meaning |
|---|---|---|
| `format` | needed | always 1 |
| `name`, `about` | name needed | shown in the output |
| `map` | needed | [map](#map) |
| `route` | needed | names of the box places in the order of the leader's round, which starts again after the last one |
| `species` | needed | kinds of monsters |
| `monsters` | needed | number, respawn and movement of the monsters |
| `leader` | needed | who leads, when he leaves a box, when he waits |
| `new_box` | see below | meaning of `when: new_box` |
| `damage_factor` | 1 | factor for the damage of all players |
| `players` | needed | one block for each player, named like the player |
| `spells`, `shapes` | none | own or changed spells and areas |
| `start` | none | begin in the middle of a hunt, see [start](#start) |

## map

| key | default | meaning |
|---|---|---|
| `file` | | text file beside the scenario, or the name of a map of the package |
| `rows` | | the map as a list of lines, in place of `file` |
| `ground` | 150 | friction of the floor; with the speed of a monster it gives the time of a step |
| `diagonal.players`, `diagonal.monsters` | 2, 3 | cost of a diagonal step in straight steps. Public sources do not agree on 2 or 3 |

`#` or a space is wall, `.` floor, `*` floor where a monster can be born, `A` to `Z` a box place. Lines that begin with `;` are comments. `tools/make_cave.py`
draws invented caves. Do not put maps of the game into a public scenario.

## species

One block for each kind of monster. Names and values of the package are invented.

| key | default | meaning |
|---|---|---|
| `hp`, `xp` | needed | health, and experience for its death |
| `speed` | needed | gives the step time together with `map.ground` |
| `share` | 1 | how common it is, relative to the others |
| `melee`, `melee_spread` | needed, 0.5 | mean damage of a hit to a player beside it, uniform from 1 - spread to 1 + spread |
| `turn_s` | 2 | seconds between two hits, and between two chances for an area attack |
| `areas` | none | list of area attacks: `shape`, `chance` for each turn, `damage` (mean), `spread` (0.3), `aim` (`self`, `target`, `direction`), `reach` (most tiles to the target) |
| `factors` | 1 | factor for each damage type (`physical`, `holy`, `fire`, `energy`, `earth`, `ice`, `death`), relative to the average recorded monster |

## monsters

| key | default | meaning |
|---|---|---|
| `points` | needed | how many of the tiles with `*` are used. A higher number adds monsters, the others stay |
| `respawn_s`, `respawn_jitter` | needed, 0.25 | seconds from the death to the next life, plus or minus this share |
| `blocked_by_players` | false | true: no birth while a player can see the tile |
| `view`, `way` | [8, 6], 20 | a monster wakes when a player is within this many tiles (x, y) and at most `way` steps away |
| `target_change` | 0.05 | chance per second to follow another player. Assumed; sources go from 0.025 to 0.6 |
| `blocked_s` | 2 | after this time without a free way to its target it takes the nearest player |
| `forget_s` | 3 | after this time without a player in view it stands still until somebody comes back |
| `damage` | 1 | factor for all damage of the monsters. `party-circuit` has a fitted 1.9, see [DATA.md](DATA.md) |

## leader

| key | default | meaning |
|---|---|---|
| `who` | needed | name of the player who walks the route; the others follow him |
| `leave.rule` | `by_health` | `by_health`, `by_count` or `by_time` |
| `leave.tiles` | 3 | monsters within this distance count for the rule |
| `leave.table` | table of `party-circuit` | `by_health`: rows of [sum of the health in % up to, chance to be gone `within_s` seconds later]. The sum 300 is three healthy monsters or ten with 30 % |
| `leave.within_s` | 2 | seconds of the table. The simulator uses the health of half this time ago |
| `leave.rate` | 1 | multiplies the chance per second: 2 leaves earlier, 0.5 later |
| `leave.count` | 2 | `by_count`: leave when so many monsters or fewer are left |
| `leave.seconds` | 10 | `by_time`: leave after this time |
| `leave.min_s`, `leave.max_s` | 4, 45 | never before, always after |
| `wait.behind`, `wait.count` | 4, 1 | on the way he stops while `count` monsters that follow him are more than `behind` tiles away |
| `wait.max_s`, `wait.lost` | 10, 9 | longest wait on one way; monsters farther away than `lost` do not count |
| `challenge` | none | every `every_s` seconds the `count` (5) nearest monsters within `tiles` (3) turn to him for `hold_s` (6) seconds |
| `stuck_s` | 4 | a player who is closed in so long changes places with a creature, counted by the metric `pushes_per_h` |

To count a `leave.table` in a hunt: one look per second, note the health and whether he had left 2 seconds later. The metrics `knight.leave_50_pct` to
`knight.leave_more_pct` count it in a run. The last two rows of the default table are lower than recorded ([DATA.md](DATA.md)).

## new_box

`age_s` (1.5) and `health` (50): the box is new when the leader stopped at most `age_s` ago, or when the monsters within 3 tiles of him have `health` % or more
on average.

## players

| key | default | meaning |
|---|---|---|
| `vocation` | needed | `knight`, `paladin`, `druid`, `sorcerer`, `monk`; sets the colour of the replay |
| `hp`, `mana` | needed | full values |
| `taken` | 1 | part of a hit that gets through: armour, shield and resistances together |
| `damage` | 1 | factor for his damage |
| `step_ms` | needed | time of one straight step |
| `delay` | 0.24, 0.4 | `median_s` and `spread` (sigma of the logarithm) of the log-normal delay from the moment when an attack spell can be cast to the cast, network included. A cast that waited for monsters comes up to 0.15 s later |
| `heal_delay` | 0.24, 0.4 | the same for a heal and for a potion, each on its own |
| `attack` | none | ordered list, see below |
| `auto`, `auto_every_s` | none, 2 | basic attack: `auto knight`, `auto paladin`, `auto monk`. Its clock starts again with every attack spell |
| `cooldowns` | from the spell | own cooldowns in seconds, by the words of the spell, without the `delay` |
| `heal` | none | ordered list, see below |
| `potions` | none | list of `name`, `hp`, `mana`, `hp_below`, `mana_below` (in %); one potion per second |
| `leech.life`, `leech.mana` | 0 | % of the damage that comes back, with the public formula for area hits. The last hit of a monster counts only the health that it had left |
| `follow` | | see below |

When `--set` replaces a spell that has an own cooldown, the cooldown is removed with it. Give the new one with `--set "+players.knight.cooldowns.exori mas=6"`.

### attack

The first line that is ready, allowed and reaches enough monsters is cast. The same spell may be there twice with other limits.

| key | default | meaning |
|---|---|---|
| `spell` | needed | words of the spell |
| `min_targets` | 1 | fewest monsters in the area |
| `when` | `always` | `always`, `new_box`, `old_box`, `walking`, `never` |
| `aim` | from the spell | `self` (circle around the player), `best` (the monster around which most others stand), `target` (his current target), `leader` (tile of the leader), `direction` (the best of the four) |

### heal

The first line that is ready and helps somebody is cast.

| key | default | meaning |
|---|---|---|
| `spell` | needed | words of the spell |
| `who` | `self` | `self`, `leader`, the name of a player, or `weakest` (lowest health in % within reach, himself included) |
| `below` | needed | cast when that player has less health than this, in %. 100: as soon as anything is missing. 101: always |
| `every_s` | 0 | fixed rhythm: again so many seconds after its last cast, without a delay. If the cooldown is blocked or nobody needs the heal then, it comes later and with the delay |

A mass heal reaches the players in its circle, but not behind a wall. A single heal needs only the range. A heal without range and shape (exura vita, exura gran
san) is only for the caster.

### follow

| key | default | meaning |
|---|---|---|
| `distance` | 2 | wished tiles to the leader |
| `nearer`, `farther` | 0 | share of the boxes in which he stands one tile nearer or farther |
| `settle_every_s` | 1 | how often he looks for a better tile in a box |
| `distance_weight` | 1 | weight of the wished distance |
| `straight` | 0 | positive: same row or column as the leader |
| `avoid` | 0 | positive: few monsters beside him |
| `leave_delay_s` | 1 | he starts so long after the leader |

## spells and shapes

The known spells are in `src/tibia_hunt_sim/data/spells.json`. Change or add:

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
| `heal_self` | 0 | health for the caster of an attack spell, or when he heals another player. In a mass heal it replaces `heal` for him |
| `heal_other` | 0 | health for one more member in reach, the one who misses most |
| `type` | `physical` | damage type, for the `factors` of a species |
| `delay_s` | 0 | the spell hits this long after the cast, on the tiles chosen at the cast |
| `shape`, `aim` | none, `self` | area and default aim |

| shape | fields |
|---|---|
| `circle` | `r2`: all tiles with dx² + dy² up to this number; `hole: true` without the centre |
| `wave` | `widths`: width of each row in front of the player; `beside`: tiles on each side of him |
| `chain` | `count`: monsters; `jump`: tiles from one to the next |

`tibia_hunt_sim.formulas` has the public damage formulas to calculate `damage` for a character.

## start

`hunt-sim reproduce` writes this block from a recorded hunt. The run begins at the described instant, without warm-up. Without the block the leader begins on the
last place of the route, everybody has full health, every spawn point has its monster, and the first 5 minutes are not counted.

| key | default | meaning |
|---|---|---|
| `next` | 0 | place where the leader goes to or stands, as a number in `route` (0 is the first one) |
| `in_box_s` | null | he stands there since so many seconds; null: he is on his way |
| `players.NAME.x`, `.y` | needed for the leader | tile of the map, from its top left corner. A player without a line begins beside the leader |
| `players.NAME.hp`, `.mana` | 100 | in % |
| `monsters` | none | list of `{"species", "x", "y", "hp"}`, health in %. Each one replaces the monster of the nearest spawn point |
| `later` | none | list of `[x, y, seconds]`: this spawn point is empty and gets its monster after so many seconds |

All other spawn points have their monster, asleep until a player comes near.

## Seeds

* The simulator is a queue of events in milliseconds.
* Respawn and species of each spawn point and life, damage of each cast, delays of each player and the patience of the leader at each box have their own random
  streams. Two variants on the same seed have the same start and drift apart later, so a small difference needs many runs ([EXPERIMENTS.md](EXPERIMENTS.md)).
* The same scenario, seed and version give the same numbers on every computer. Other versions can give other numbers.
