# Supplies: how much to bring, when to leave, when to use a restore

`hunt-sim supplies` answers three questions from laps that were really played. It does not use the simulated cave. It only reads files: a table that you write, or readings of [tibia-vod-reader](https://github.com/wmarcelod/tibia-vod-reader). `python -m tibia_hunt_sim.supplies` is the same command.

## How many potions for 8 laps, and when do I leave?

Write one line for each lap and item in a spreadsheet and save it as CSV. The laps `in` and `back` are the ways to and from the cave. All numbers here are invented.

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

In lap 4 nobody counted the runes. An empty cell or a missing line is **not measured**, and the program leaves this lap out for this item. Write 0 only when nothing was used.

```
> hunt-sim supplies plan laps.csv --laps 8 --have mana=600 --have rune=60

item            laps  mean lap  bad lap  most  way in  way back  keep  leave below  for 8 laps  if all are bad  you have  laps if mean  laps if bad
mana potion        4      70.8     97.5    90      12         9     0          107         705             801       600             8  5
fire bomb rune     3       3.7     11.3     7       -         -     0           12          66              91        60            16  5
```

* **bad lap**: about 9 of 10 further laps need less. **leave below**: go home when a lap ends with less than this. It is enough for one more bad lap, the way back and what `--keep` asks for.
* **for 8 laps** is enough when good and bad laps mix. **if all are bad** is for an evening that stays bad. The truth is between them.
* `-` is not measured. A bad lap needs three measured laps; ten or more are better. Notes below the table say what ends first and what is missing.

## From a video

`hunt-sim supplies plan reading.jsonl --name "1/4=mana potion"` makes the same table from a reading.

* **Laps** are found by the place: the character comes back to it in the same direction. Long laps stay in, because the bad laps are the reason for this table. If the laps are wrong, give the seconds yourself: `--cuts 130,390,655`, after a break `--cuts "130,390;900,1160"`. `--every 5` takes pieces of 5 minutes and no laps.
* **Uses** come from the message "Using one of ..." or from the number on the action bar, whichever covers the lap. `1/4` is slot 4 of bar 1. The program lists the slots that changed, and you give them a name.
* **A bar that was covered is not measured.** The program says in how many laps, and does not count them as 0. When it can not know in which lap something was used, all these laps are not measured.
* **Several videos**: a slot belongs to its video, so give each one its name: `--name "a.jsonl:1/4=mana potion" --name "b.jsonl:2/6=mana potion"`.

## At which mana does an expensive full restore pay?

`restore` takes a recorded mana curve and plays it again with another rule. The CSV has the columns `t` (seconds), `mana` (% or points) and, if known, `potions` (used since the line before). A reading works too. `--cooldown` is necessary: read it on the item. With mana in points give the full mana with `--full`. This hour belongs to an invented player who uses it below 55 % (the notes below the table are shortened here):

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

Check first if **as recorded** has the right number of restores. Then look at the lowest mana, not only at the advice: here 40 % and 50 % are worse than 30 %, because the restore was not ready in the worst moment. That is luck of one hour. Use several recordings, and do not trust a limit when its neighbours are bad. `--price` and `--potion-price` show the cost per hour. **It can not show** what else would change. Damage, heals and spells stay as recorded, so it says nothing about deaths.

## How good are the numbers?

All of them were tested with invented laps and invented players only, where the truth is known. No test with real hunts was made.

| number | tested case | result |
|---|---|---|
| bad lap | seven kinds of laps, 3 to 40 laps, 2,000 draws each | the next lap stayed below in 83 to 98 % (wanted: 90) |
| for 10 laps | the same | enough in 80 to 91 %, but in 54 to 88 % when the use is very uneven, for example an item that one lap in five needs |
| lowest mana of the advised limit | two players, 160 hunts of one hour, potions known | within 5 points in 137 of 158, up to 19 too high and 13 too low |
| lowest mana with 25 % larger losses | the same | within 10 points in 114 of 158, up to 20 too high and 21 too low |

Two hunts of the 160 got no advice. With prices one case was tested, a restore that costs as much as 100 potions: 135 and 108 of 158. Without known potions, or with another `--harder`, `--floor` or `--gives`,
nothing was tested, and the output says so. `python tests/test_supplies.py` repeats the last two rows.
