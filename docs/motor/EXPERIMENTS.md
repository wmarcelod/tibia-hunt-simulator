# Worked examples

Six questions, asked to the simulator with the commands that are printed here. All runs: scenario `party-circuit`, seeds 201 to 230 (not used for the fit or the validation), 30 minutes that count after 5 minutes of warm-up,
version 0.1.0. The same command gives the same numbers on your computer; each command takes some minutes.

How to read the tables: `change` is the mean difference of the 30 pairs, the range covers 95 % by drawing whole pairs again and again, `up/down/same` counts the pairs. The commands print the values of the party; add for example `--metric "druid.*"`
for the values of one player.

"No effect shown (these runs would probably find x % or more)" means: a real effect of x % in the simulator would be found by 80 % of such comparisons. A smaller one can still be there, and in one case out of five even one of this size
stays hidden.

**These are results about an invented cave with one kind of party.** Read [VALIDATION.md](VALIDATION.md) first: 18 of the 39 checks against recorded hunts that were not used for the fit fail, among them waves,
front attacks, the number of monsters beside a player and the monsters that are left behind. How much damage is taken was not checked at all, except for one number that was fitted.

## 1. The leader leaves a box earlier or later

`leader.leave.rate` multiplies the chance per second that the knight leaves. With 2 he stays 9.2 seconds in a box in place of 10.2, with 0.5 he stays 11.9.

    hunt-sim compare party-circuit --seeds 201-230 --set leader.leave.rate=2

| | base | new | change | 95 % range | up/down/same | |
|---|---|---|---|---|---|---|
| kills_per_h | 2,105 | 2,118 | +0.6 % | +0.3 to +1.0 % | 20/9/1 | higher |
| laps_per_h | 16.5 | 16.6 | +1.0 % | +0.4 to +1.5 % | 20/10/0 | higher |
| kills_per_lap | 128 | 127 | -0.2 % | -0.7 to +0.3 % | 14/14/2 | no effect shown (these runs would probably find 0.7 % or more) |
| box_s | 10.2 | 9.2 | -10.2 % | -10.9 to -9.5 % | 0/30/0 | lower |
| travel_s | 11.6 | 12.4 | +7.1 % | +5.9 to +8.3 % | 30/0/0 | higher |
| alive_at_exit | 5.91 | 7.33 | +24.1 % | +22.4 to +25.9 % | 30/0/0 | higher |
| damage_taken_per_h | 8,250,510 | 8,137,935 | -1.4 % | -2.3 to -0.4 % | 7/23/0 | lower |

    hunt-sim compare party-circuit --seeds 201-230 --set leader.leave.rate=0.5

| | base | new | change | 95 % range | up/down/same | |
|---|---|---|---|---|---|---|
| kills_per_h | 2,105 | 2,056 | -2.3 % | -2.6 to -2.0 % | 0/30/0 | lower |
| laps_per_h | 16.5 | 16.0 | -2.9 % | -3.4 to -2.4 % | 0/30/0 | lower |
| kills_per_lap | 128 | 128 | +0.6 % | +0.2 to +0.9 % | 23/7/0 | higher |
| box_s | 10.2 | 11.9 | +15.9 % | +15.0 to +16.9 % | 30/0/0 | higher |
| travel_s | 11.6 | 10.6 | -8.6 % | -9.5 to -7.7 % | 0/30/0 | lower |
| alive_at_exit | 5.91 | 4.24 | -28.3 % | -29.7 to -26.8 % | 0/30/0 | lower |
| damage_taken_per_h | 8,250,510 | 8,279,625 | +0.4 % | -0.4 to +1.1 % | 19/11/0 | no effect shown (these runs would probably find 1.1 % or more) |

Leaving earlier gains 0.6 % kills, leaving later loses 2.3 %. What the knight saves by leaving early he mostly loses by waiting on the way: of the 1.0 seconds that are saved in the box, 0.8 are lost again, because he then waits
longer for the monsters that follow him. The damage of the party changes the pace much more (example 2). The gain is too small to see it in one evening: with 4 % between laps a test needs 699 laps with the change and
699 without (`hunt-sim power --sd 4 --effect 0.6`).

## 2. The whole party deals 10 % more damage

    hunt-sim compare party-circuit --seeds 201-230 --set "damage_factor*=1.1"

| | base | new | change | 95 % range | up/down/same | |
|---|---|---|---|---|---|---|
| kills_per_h | 2,105 | 2,233 | +6.1 % | +5.7 to +6.5 % | 30/0/0 | higher |
| laps_per_h | 16.5 | 17.6 | +6.5 % | +6.0 to +7.1 % | 30/0/0 | higher |
| kills_per_lap | 128 | 127 | -0.2 % | -0.6 to +0.3 % | 14/16/0 | no effect shown (these runs would probably find 0.6 % or more) |
| box_s | 10.2 | 9.35 | -8.8 % | -9.5 to -8.0 % | 0/30/0 | lower |
| travel_s | 11.6 | 11.1 | -4.0 % | -5.1 to -2.9 % | 4/26/0 | lower |
| damage_taken_per_h | 8,250,510 | 7,910,415 | -4.1 % | -5.0 to -3.2 % | 3/27/0 | lower |
| potions_per_h | 4,400 | 4,057 | -7.8 % | -8.4 to -7.2 % | 0/30/0 | lower |

10 % more damage gives 6.1 % more kills, not 10 %. The boxes end 8.8 % sooner, but more than half of a round is the way between the boxes, and that part gets only 4.0 % shorter.

## 3. A shorter delay after the spell is ready

The delay runs from the moment when an attack spell can be cast to the cast, and network delay is part of it. Here its median goes to 0.05 seconds. First only for the druid, who has 0.18 seconds in the scenario:

    hunt-sim compare party-circuit --seeds 201-230 --set players.druid.delay.median_s=0.05

| | base | new | change | 95 % range | up/down/same | |
|---|---|---|---|---|---|---|
| druid.attacks_per_h | 1,632 | 1,746 | +7.0 % | +6.9 to +7.1 % | 30/0/0 | higher |
| druid.damage_per_h | 10,448,461 | 11,152,464 | +6.7 % | +6.1 to +7.4 % | 30/0/0 | higher |
| knight.damage_per_h | 10,200,651 | 10,227,059 | +0.3 % | -0.2 to +0.7 % | 17/13/0 | no effect shown (these runs would probably find 0.6 % or more) |
| paladin.damage_per_h | 17,939,152 | 17,889,489 | -0.3 % | -0.8 to +0.2 % | 12/18/0 | no effect shown (these runs would probably find 0.7 % or more) |
| sorcerer.damage_per_h | 12,318,155 | 12,304,197 | -0.1 % | -0.9 to +0.6 % | 17/13/0 | no effect shown (these runs would probably find 1.0 % or more) |
| monk.damage_per_h | 12,238,448 | 12,187,989 | -0.4 % | -0.9 to +0.1 % | 11/19/0 | no effect shown (these runs would probably find 0.7 % or more) |
| damage_per_h | 63,144,866 | 63,761,198 | +1.0 % | +0.7 to +1.3 % | 25/5/0 | higher |
| kills_per_h | 2,105 | 2,123 | +0.9 % | +0.6 to +1.2 % | 25/5/0 | higher |

The druid attacks 7.0 % more often and deals 6.7 % more damage. The party gets 1.0 % more damage and 0.9 % more kills from it, because the druid deals about a sixth of the damage. Each spell can be cast again a little sooner,
and the delay comes after each wait, also after the wait for the own cooldown of a spell.

For all five at once (medians of 0.15 to 0.29 go to 0.05):

    hunt-sim compare party-circuit --seeds 201-230 --set "players.*.delay.median_s=0.05"

| | base | new | change | 95 % range | up/down/same | |
|---|---|---|---|---|---|---|
| kills_per_h | 2,105 | 2,205 | +4.8 % | +4.4 to +5.2 % | 30/0/0 | higher |
| damage_per_h | 63,144,866 | 66,204,211 | +4.8 % | +4.5 to +5.2 % | 30/0/0 | higher |
| laps_per_h | 16.5 | 17.3 | +4.9 % | +4.4 to +5.4 % | 30/0/0 | higher |
| knight.attacks_per_h | 1,620 | 1,708 | +5.4 % | +5.2 to +5.6 % | 30/0/0 | higher |
| paladin.attacks_per_h | 1,548 | 1,743 | +12.6 % | +12.5 to +12.8 % | 30/0/0 | higher |
| druid.attacks_per_h | 1,632 | 1,744 | +6.8 % | +6.8 to +6.9 % | 30/0/0 | higher |
| sorcerer.attacks_per_h | 1,559 | 1,656 | +6.3 % | +6.1 to +6.4 % | 30/0/0 | higher |
| monk.attacks_per_h | 1,620 | 1,728 | +6.7 % | +6.5 to +6.8 % | 30/0/0 | higher |
| paladin.attack_interval_s | 2.29 | 2.05 | -10.5 % | -10.5 to -10.4 % | 0/30/0 | lower |
| druid.attack_interval_s | 2.18 | 2.05 | -6.0 % | -6.0 to -5.9 % | 0/30/0 | lower |

The party kills 4.8 % more. The paladin gains most (12.6 % more attacks), because he had the longest delay; the others attack 5.4 to 6.8 % more often. It is a limit, to see how much the delay costs, not an advice:
the delay of the network is a part of it.

## 4. A question that hangs on an assumed number: the delayed ground spell

Should the paladin cast exevo tempo mas san only in a new box, always, or never? **Nobody measured the damage of this spell here.** The scenario assumes 1,500 per monster (see [DATA.md](DATA.md)). So the question is asked twice,
with 1,500 and with 2,100, to see whether the answer depends on the guess. "New box" means that the knight stopped at most 1.5 seconds ago, or that the monsters near him have 50 % health or more on average.

Always in place of only in a new box, 1,500 assumed:

    hunt-sim compare party-circuit --seeds 201-230 --set "players.paladin.attack[0].when=always"

| | base | new | change | 95 % range | up/down/same | |
|---|---|---|---|---|---|---|
| kills_per_h | 2,105 | 2,099 | -0.3 % | -0.7 to +0.1 % | 12/17/1 | no effect shown (these runs would probably find 0.6 % or more) |
| damage_per_h | 63,144,866 | 62,966,593 | -0.3 % | -0.7 to +0.1 % | 13/17/0 | no effect shown (these runs would probably find 0.5 % or more) |
| paladin.damage_per_h | 17,939,152 | 17,663,035 | -1.5 % | -2.1 to -0.9 % | 7/23/0 | lower |
| paladin.exevo tempo mas san.casts_per_h | 144 | 164 | +14.5 % | +12.8 to +16.2 % | 30/0/0 | higher |
| paladin.exevo tempo mas san.targets | 7.74 | 5.46 | -29.4 % | -31.5 to -27.4 % | 0/30/0 | lower |

Never:

    hunt-sim compare party-circuit --seeds 201-230 --set "players.paladin.attack[0].when=never"

| | base | new | change | 95 % range | up/down/same | |
|---|---|---|---|---|---|---|
| kills_per_h | 2,105 | 2,097 | -0.4 % | -0.7 to +0.0 % | 9/19/2 | no effect shown (these runs would probably find 0.5 % or more) |
| damage_per_h | 63,144,866 | 62,945,490 | -0.3 % | -0.6 to -0.0 % | 13/17/0 | lower |
| paladin.damage_per_h | 17,939,152 | 17,640,462 | -1.7 % | -2.1 to -1.2 % | 2/28/0 | lower |

Always, 2,100 assumed:

    hunt-sim compare party-circuit --seeds 201-230 --both "+spells.exevo tempo mas san.damage=2100" --set "players.paladin.attack[0].when=always"

| | base | new | change | 95 % range | up/down/same | |
|---|---|---|---|---|---|---|
| kills_per_h | 2,115 | 2,109 | -0.3 % | -0.6 to +0.1 % | 11/18/1 | no effect shown (these runs would probably find 0.5 % or more) |
| paladin.damage_per_h | 18,566,564 | 18,205,988 | -1.9 % | -2.5 to -1.4 % | 2/28/0 | lower |

Never, 2,100 assumed (`never` in place of `always` in the same command):

| | base | new | change | 95 % range | up/down/same | |
|---|---|---|---|---|---|---|
| kills_per_h | 2,115 | 2,097 | -0.9 % | -1.1 to -0.5 % | 2/28/0 | lower |
| paladin.damage_per_h | 18,566,564 | 17,640,462 | -5.0 % | -5.4 to -4.5 % | 0/30/0 | lower |

The answer for the party depends on the guess. With 1,500 no effect on the kills is shown, not even for leaving the spell out. With 2,100, never casting it costs 0.9 % of the kills. For casting it always no effect on the kills is shown with 2,100 either (-0.3 %, range -0.6 to +0.1 %).
What stays the same with both guesses: the rule "only in a new box" is the best of the three for the damage of the paladin himself, by 2 to 5 %. Cast at any time the spell hits 5.46 monsters in place of 7.74:
later in the box and on the way fewer are near, and some die or walk away in the 3 seconds before it explodes. Without a measured damage this is no advice for the game.

## 5. The paladin stands at distance 1, 2, 3 or 4

In the scenario the paladin wants 2 tiles, and stands one tile nearer or farther in a third of the boxes. For a clean comparison that share is switched off in both variants. Everything is compared with distance 2.

    hunt-sim compare party-circuit --seeds 201-230 --both players.paladin.follow.nearer=0 --both players.paladin.follow.farther=0 --set players.paladin.follow.distance=1

| | base | new | change | 95 % range | up/down/same | |
|---|---|---|---|---|---|---|
| kills_per_h | 2,105 | 2,099 | -0.3 % | -0.8 to +0.1 % | 14/16/0 | no effect shown (these runs would probably find 0.6 % or more) |
| paladin.damage_per_h | 18,005,791 | 18,309,363 | +1.7 % | +1.2 to +2.2 % | 26/4/0 | higher |
| paladin.adjacent | 3.04 | 3.66 | +20.5 % | +18.8 to +22.3 % | 30/0/0 | higher |
| paladin.damage_taken_per_h | 1,208,902 | 1,325,060 | +9.6 % | +7.5 to +11.8 % | 29/1/0 | higher |
| paladin.potions_per_h | 584 | 629 | +7.7 % | +5.7 to +9.8 % | 28/2/0 | higher |
| knight.adjacent | 6.01 | 5.62 | -6.5 % | -7.0 to -6.0 % | 0/30/0 | lower |
| knight.damage_per_h | 10,225,738 | 10,032,237 | -1.9 % | -2.5 to -1.3 % | 4/26/0 | lower |

Distance 3 (`--set players.paladin.follow.distance=3`):

| | base | new | change | 95 % range | up/down/same | |
|---|---|---|---|---|---|---|
| kills_per_h | 2,105 | 2,077 | -1.3 % | -1.7 to -1.0 % | 3/27/0 | lower |
| paladin.damage_per_h | 18,005,791 | 16,985,668 | -5.7 % | -6.2 to -5.1 % | 0/30/0 | lower |
| paladin.adjacent | 3.04 | 1.07 | -64.7 % | -65.9 to -63.6 % | 0/30/0 | lower |
| paladin.damage_taken_per_h | 1,208,902 | 1,014,319 | -16.1 % | -18.7 to -13.4 % | 1/29/0 | lower |
| paladin.potions_per_h | 584 | 518 | -11.3 % | -13.8 to -8.6 % | 2/28/0 | lower |

Distance 4 (`--set players.paladin.follow.distance=4`):

| | base | new | change | 95 % range | up/down/same | |
|---|---|---|---|---|---|---|
| kills_per_h | 2,105 | 2,049 | -2.6 % | -2.9 to -2.3 % | 0/30/0 | lower |
| paladin.damage_per_h | 18,005,791 | 16,261,372 | -9.7 % | -10.2 to -9.2 % | 0/30/0 | lower |
| paladin.adjacent | 3.04 | 0.941 | -69.0 % | -70.2 to -67.8 % | 0/30/0 | lower |
| paladin.damage_taken_per_h | 1,208,902 | 1,062,842 | -12.1 % | -14.8 to -9.1 % | 1/29/0 | lower |
| paladin.potions_per_h | 584 | 555 | -4.9 % | -7.8 to -1.7 % | 6/23/1 | lower |

Distance 3 costs 1.3 % of the kills and distance 4 costs 2.6 %, because the circle around the paladin himself (exevo mas san) catches fewer monsters: he deals 5.7 and 9.7 % less damage. Between 1 and 2 tiles no effect on the kills is shown (-0.3 %, range -0.8 to +0.1 %).
At distance 1 he deals 1.7 % more, but he takes a tile beside the knight that a monster would use: the knight has 6.5 % fewer monsters beside him and deals 1.9 % less damage, and the paladin takes 9.6 % more.

**The damage that he takes depends on monsters that are invented.** With more distance fewer areas reach him, but more melee hits do, because more monsters choose him in place of the knight. On seeds 201 to 210 he took per hour

| distance | from melee hits | from areas | monsters that chose him, mean in a box |
|---|---|---|---|
| 2 | 320,000 | 903,000 | 0.55 |
| 3 | 471,000 | 564,000 | 0.79 |
| 4 | 624,000 | 460,000 | 1.00 |

So the areas fall, the melee hits rise, and the sum depends on how the monsters attack. Here it is lowest at 3, and the potions follow it. With areas a quarter as often and melee hits twice as hard in both variants
(`--both "species.*.areas[0].chance*=0.25" --both "species.*.melee*=2"`, the same 30 seeds) he takes 21 % more damage at distance 3 than at 2, not 16 % less, and uses 24 % more potions, not 11 % less. The kills and the damage that he deals do
not turn around: at distance 3 the party still kills 1.7 % less and he still deals 6.2 % less. So do not take from this example at which distance a paladin takes less damage.

This question also depends on the number of monsters beside the players, and there the simulator does not agree with the recordings (too many beside the knight, the paladin, the monk and the druid). Take the order as an idea for a
test, not as a result for the game.

## 6. The leader does not wait for the monsters that follow

    hunt-sim compare party-circuit --seeds 201-230 --set leader.wait.max_s=0

| | base | new | change | 95 % range | up/down/same | |
|---|---|---|---|---|---|---|
| kills_per_h | 2,105 | 2,100 | -0.2 % | -0.6 to +0.2 % | 12/16/2 | no effect shown (these runs would probably find 0.6 % or more) |
| laps_per_h | 16.5 | 21.8 | +32.1 % | +30.8 to +33.5 % | 30/0/0 | higher |
| kills_per_lap | 128 | 96.3 | -24.5 % | -25.4 to -23.7 % | 0/30/0 | lower |
| box_monsters | 12.8 | 11.1 | -13.3 % | -13.9 to -12.7 % | 0/30/0 | lower |
| left_behind_per_lap | 7.94 | 38.6 | +386.1 % | +368.1 to +406.1 % | 30/0/0 | higher |
| damage_taken_per_h | 8,250,510 | 10,171,477 | +23.3 % | +22.1 to +24.6 % | 30/0/0 | higher |

The party walks 32.1 % more laps per hour and does not kill more: no effect on the kills is shown, and one of 0.6 % or more would probably have been found. It leaves 38.6 monsters behind on each lap in place of 7.94,
arrives with fewer, and takes 23 % more damage.

**But this result hangs on two values that nobody measured: how fast a dead monster comes back, and how fast the monsters walk.** The scenario assumes 90 seconds and speeds from 195 to 215. So the same question was asked with
other values in both variants, on the same 30 seeds:

    hunt-sim compare party-circuit --seeds 201-230 --both monsters.respawn_s=145 --set leader.wait.max_s=0
    hunt-sim compare party-circuit --seeds 201-230 --both "species.*.speed*=0.8" --set leader.wait.max_s=0

| assumed in both variants | laps_per_h | kills_per_lap | kills_per_h | damage_taken_per_h |
|---|---|---|---|---|
| respawn 60 s | +32.1 % | -24.5 % | -0.2 % (-0.6 to +0.2 %) | +23.3 % (+22.1 to +24.6 %) |
| respawn 90 s (the scenario) | +32.1 % | -24.5 % | -0.2 % (-0.6 to +0.2 %) | +23.3 % (+22.1 to +24.6 %) |
| respawn 145 s | +71.5 % | -58.5 % | -28.4 % (-28.9 to -27.8 %) | -14.9 % (-15.8 to -14.0 %) |
| respawn 90 s, monsters 20 % slower | +35.1 % | -24.7 % | +1.7 % (+1.1 to +2.2 %) | +25.5 % (+24.6 to +26.5 %) |

With 60 seconds every number is the same as with 90. Without waiting a lap takes 165 seconds, so in both cases every monster is back before the party comes again. With 145 seconds, plus or minus a quarter, many are not back yet, and
the party runs through half-empty boxes.

* **What holds in every variant:** more laps per hour, fewer kills per lap, more monsters left behind. So laps per hour alone would mislead: 32.1 to 71.5 % more laps, but at best 1.7 % more kills.
* **What depends on the two values:** the kills per hour, from +1.7 % to -28.4 %, and the damage taken, from +25.5 % to -14.9 %. The recordings do not decide it. With each of these values the
  scenario still meets all 8 fitted values of [VALIDATION.md](VALIDATION.md) (means of these 30 runs), and of the respawn we only know that it is shorter than 184 seconds ([DATA.md](DATA.md)).

Before you use this for your hunt, measure how fast the monsters come back there. The number of monsters that are left behind does not agree with the recordings, so the size of these changes is uncertain too.

## What the examples say about method

* The number of runs makes a small effect visible, not the pairs. Two runs on the same seed have the same start, but they drift apart: in the 13 comparisons with a full table the kills per hour of the two runs of a pair had a correlation
  of -0.06 to +0.50 (0.25 in the middle one, 30 pairs each). Without pairs the middle comparison would need 1.3 times as many runs. Pairs cost nothing, so use them, but do not expect much from them.
* There are 13 comparisons with a full table on this page, and each `kills_per_h` range misses the true value about once in 20. Two ranges end at zero, both for `never` with 1,500 in example 4: the kills (no effect shown) and the damage
  (lower). Do not build on those.
* Look at the result of the party, not of one player (example 5) and not of one stage of the round (examples 1 and 6).
* A result without an effect is a result. It says how large the effect could still be.
* When an answer needs a number that nobody measured, run it with other values too (examples 4 and 6). If the answer changes, measure first.
* The full table of `hunt-sim compare` has 23 to 25 ranges in these examples. About one of them is wrong by luck. Decide before the run which line counts; here it was `kills_per_h`.
