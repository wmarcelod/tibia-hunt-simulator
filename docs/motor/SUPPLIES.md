# Supplies

`hunt-sim supplies` calculates from played laps how much to bring, when to leave and at which mana to use a full restore. It does not use the simulated cave.
Input is a CSV file or a reading of [tibia-vod-reader](https://github.com/wmarcelod/tibia-vod-reader). `python -m tibia_hunt_sim.supplies` is the same command.

## plan

One line for each lap and item. The laps `in` and `back` are the ways to and from the cave. Invented numbers:

```
lap,item,used
1,mana potion,61
1,fire bomb rune,4
2,mana potion,74
2,fire bomb rune,0
3,mana potion,58
3,fire bomb rune,7
4,mana potion,90
4,fire bomb rune,
in,mana potion,12
back,mana potion,9
```

An empty cell or a missing line is not measured, and the lap is left out for this item. 0 means that nothing was used.

```
> hunt-sim supplies plan laps.csv --laps 8 --have mana=600 --have rune=60

item            laps  mean lap  bad lap  most  way in  way back  keep  leave below  for 8 laps  if all are bad  you have  laps if mean  laps if bad
mana potion        4      70.8     97.5    90      12         9     0          107         705             801       600             8  5
fire bomb rune     3       3.7     11.3     7       -         -     0           12          66              91        60            16  5
```

| column | meaning |
|---|---|
| `bad lap` | about 9 of 10 further laps need less. Needs three measured laps, better ten |
| `leave below` | go home when a lap ends with less: one bad lap, the way back and `--keep` |
| `for 8 laps` | enough when good and bad laps mix |
| `if all are bad` | enough when every lap is bad |
| `-` | not measured |

### Reading as input

```
hunt-sim supplies plan reading.jsonl --name "1/4=mana potion"
```

* A lap ends when the character comes back to the same place in the same direction. `--cuts 130,390,655` sets the laps in seconds, `--cuts "130,390;900,1160"`
  with a break. `--every 5` takes pieces of 5 minutes.
* Uses come from the message "Using one of ..." or from the number on the action bar, whichever covers the lap.
* `1/4` is slot 4 of bar 1. The program lists the slots that changed. With several videos: `--name "a.jsonl:1/4=mana potion" --name "b.jsonl:2/6=mana potion"`.
* Laps with a covered bar are not measured, and the program says how many. If it is unknown in which lap something was used, all these laps are not measured.

## restore

Plays a recorded mana curve again with another limit for the restore. Input is a reading or a CSV with the columns `t` (seconds), `mana` (% or points) and, if
known, `potions` (used since the line before) and `restore` (1 where it was used).

| option | meaning |
|---|---|
| `--cooldown` | needed: cooldown of the item in seconds |
| `--at` | limits to try, in % of the mana |
| `--full` | full mana, when `mana` is in points |
| `--price`, `--potion-price` | show the cost per hour |

Invented player who uses it below 55 %, notes below the table shortened:

```
> hunt-sim supplies restore mana.csv --cooldown 420 --at 20,30,40,50

use it below  used  per hour  lowest mana  s below 30 %  s below 10 %  s empty  potions  s guessed
as recorded      8      8.00          5 %           512            31        0       +0  0
never            0      0.00          5 %           590            94        0     +262  68
20 %             3      3.00         20 %           103             0        0     +113  0
30 %             4      4.00         23 %            38             0        0      +93  0
40 %             5      5.00          5 %           470            24        0      +78  1
50 %             7      7.00          5 %           483            26        0      +12  0

Fewest restores with the mana always above 10 %: use it below 20 %.
If every loss of mana were 25 % larger, the lowest mana with this rule would be about 0 %.
```

`as recorded` must show the real number of restores. One recording depends on luck: here 40 % and 50 % are worse than 30 %, because the restore was not ready in
the worst moment. Damage, heals and spells stay as recorded, so the result says nothing about deaths.

## Accuracy

Tested with invented laps and players only, never with real hunts.

| number | tested case | result |
|---|---|---|
| bad lap | seven kinds of laps, 3 to 40 laps, 2,000 draws each | the next lap stayed below in 83 to 98 % (wanted: 90) |
| for 10 laps | the same | enough in 80 to 91 %; in 54 to 88 % when the use is very uneven, for example an item that one lap in five needs |
| lowest mana of the advised limit | two players, 160 hunts of one hour, potions known | within 5 points in 137 of 158, up to 19 too high and 13 too low |
| lowest mana with 25 % larger losses | the same | within 10 points in 114 of 158, up to 20 too high and 21 too low |

Two of the 160 hunts got no advice. With prices only one case was tested, a restore that costs as much as 100 potions: 135 and 108 of 158. Unknown potions and
other values of `--harder`, `--floor` or `--gives` were not tested, and the output says so. `python tests/test_supplies.py` repeats the last two rows.
