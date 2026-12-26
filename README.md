# tibia-hunt-simulator

*[Leia em português](README.pt-BR.md)*

Plays a recorded Tibia hunt as a 2D board: the map, each player and creature on its tile, health, damage per second, spells and heals.
You can stop at any moment, follow the player, look at the whole place and write notes on the map.

![The board, with an invented hunt](docs/board.png)

The data comes from [tibia-vod-reader](https://github.com/wmarcelod/tibia-vod-reader), which reads a video. This program does not touch the
game, its memory, the mouse or the keyboard, and it has no pictures or files of the game.

It can also simulate the hunt with changes and tell which ones could make it better.

## Install

You need [Python](https://www.python.org/) 3.10 or newer.

```
pip install git+https://github.com/wmarcelod/tibia-hunt-simulator
```

## Use

```
tibia-vod run my_hunt.mp4                    # read the video (tibia-vod-reader)
tibia-vod tables my_hunt.jsonl               # write the folder my_hunt.tables
hunt2d my_hunt.tables -o my_hunt.html        # make the page; open it with a browser
```

`hunt2d my_hunt.jsonl` does the last two steps together when tibia-vod-reader is installed. `hunt2d --exemplo -o example.html` makes a page
with an invented hunt. The page is one file and works without the internet. Its text is in Portuguese.

| Option | What it does |
|---|---|
| `--titulo TEXT` | title of the page |
| `--anotacoes FILE` | open with notes that you saved before |
| `--fonte N` | which screen the camera follows, when the hunt has more than one |
| `--minimapa FOLDER` | folder of the minimap of another client |
| `--sem-minimapa` | do not use the minimap |
| `--json FILE` | also write the replay, for the button that opens files |

## Simulate changes

```
hunt-sim ideas my_hunt.tables -o ideas.html
```

This command makes a simulation from the recorded hunt (map, route, monsters, habits of each player), changes one thing at a time, plays each
change from many starts, and lists what gave more kills per hour. The ready list has about 40 ideas: reaction time, aim, number of monsters for
an area spell, order of the spells, distance to the leader, when the leader leaves, route, equipment. The best ones are played again on new
starts and with other guesses of what a video does not show (how soon monsters come back, their health). It takes some minutes.

The page shows the recorded hunt, the simulated one and the best ideas on the same board, at the same moment: choose with the buttons on top.

| You want | Command |
|---|---|
| only the recorded hunt and a simulated one | `hunt-sim reproduce my_hunt.tables --from 12:30 --minutes 5` |
| to see one change | add `--set players.druid.follow.distance=3` |
| to test ideas of your own | `hunt-sim ideas my_hunt.tables --idea "druid closer: players.druid.follow.distance=3"` |
| a scenario file that you can edit | `hunt-sim from-reading my_hunt.tables --fit` |
| to know how near the simulation is to your hunt | `hunt-sim check my_hunt.tables` |
| a window for all of this except `ideas` | `hunt-sim gui` |

More: [scenario values](docs/motor/SCENARIOS.md), [from a video](docs/motor/FROM-VIDEO.md), [examples](docs/motor/EXPERIMENTS.md).

**It helps you to choose what to try in the game; it does not prove a gain.** The page has a table with recorded and simulated values: when they
are far apart, do not trust the list. Of 39 values that were checked against recorded hunts, 21 agree ([validation](docs/motor/VALIDATION.md)).
The measure is kills per hour, not experience or profit.

## Any place, any player

Nothing in the program depends on one hunting place or on one party.

* **Map.** Walls come from the minimap that your own Tibia client keeps on your computer. Black is wall, white is floor, grey is not
  explored. Without it, or where you did not explore, the floor is only the tiles where somebody was seen.
* **Floors and trips.** Each floor and each distant area is a map of its own, and the board changes with the player. Parts of the video
  without a place on the map are drawn with the steps of the player.
* **Players.** Names, roles and party come from the tables. A player without a known role gets a number and a neutral color. Players outside
  the party are grey circles. Use `tibia-vod tables --anonymous` if you want to show the page to other people, and look at the list of
  creatures first: a name that was read wrong can be there.
* **Creatures.** The list and the colors come from the species in the tables.

## Notes

Press **Anotar** and choose a tile: box, stairs, lure, door. A note can stay on the map or show only at that moment. The browser keeps the
notes of each hunt. **Salvar anotações** writes a file that you can open in another hunt of the same place, because the notes use the
coordinates of the game map.

```json
{"anotacoes": [{"texto": "box", "x": 32000, "y": 31800, "z": 8}, {"texto": "lure", "x": 32010, "y": 31805, "z": 8, "t": 754.5}]}
```

## Limits

* The board shows what the video showed. A creature outside the screen, or that was not read, is not there.
* Areas are drawn for spells around the caster, and in front of him when the direction was read. Areas around a target are not drawn yet.
* A creature has no identity between two pictures, so creatures jump from tile to tile. Players move smoothly.
* A place that was read wrong puts everybody on the wrong tile for that moment.

## License

MIT. Tibia is a trademark of CipSoft GmbH. This project has no connection with CipSoft.
