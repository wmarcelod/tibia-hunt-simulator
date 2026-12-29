# tibia-hunt-simulator

*[Leia em português](README.pt-BR.md)*

Plays a recorded Tibia hunt as a 2D board: map, players and creatures on their tiles, health, damage per second, spells and heals. It also
simulates the hunt with changes and lists the ones that give more kills per hour.

![The board, with an invented hunt](docs/board.png)

The input is the output of [tibia-vod-reader](https://github.com/wmarcelod/tibia-vod-reader), which reads a video. It does not interact with
the game and does not include game files.

## Install

Requires [Python](https://www.python.org/) 3.10 or newer.

```
pip install git+https://github.com/wmarcelod/tibia-hunt-simulator
```

## Board

```
tibia-vod run my_hunt.mp4                    # read the video (tibia-vod-reader)
tibia-vod tables my_hunt.jsonl               # write the folder my_hunt.tables
hunt2d my_hunt.tables -o my_hunt.html        # make the page
```

With tibia-vod-reader installed, `hunt2d my_hunt.jsonl` does the last two steps. `hunt2d --exemplo -o example.html` uses an invented hunt.
The page is a single file that works offline. Its text is in Portuguese.

| Option | Function |
|---|---|
| `--titulo TEXT` | title of the page |
| `--anotacoes FILE` | notes saved before |
| `--fonte N` | screen that the camera follows, when the hunt has more than one |
| `--minimapa FOLDER` | minimap folder of another client |
| `--sem-minimapa` | do not use the minimap |
| `--json FILE` | also write the replay, for the button that opens files |

- Walls come from the minimap of the installed Tibia client: black is wall, white is floor, grey is not explored. Without it, the floor is only
  the tiles where somebody was seen.
- Each floor and each distant area is a separate map. Parts of the video without a map position are drawn from the steps of the player.
- Players outside the party are grey circles. A player without a known role gets a number and a neutral color.
- To share the page, use `tibia-vod tables --anonymous` and check the list of creatures: a player name that was read wrong can be there.

### Notes

Press **Anotar** and choose a tile. A note stays on the map or shows only at that moment. The browser keeps the notes of each hunt.
**Salvar anotações** writes a file for other hunts in the same place, in map coordinates:

```json
{"anotacoes": [{"texto": "box", "x": 32000, "y": 31800, "z": 8}, {"texto": "lure", "x": 32010, "y": 31805, "z": 8, "t": 754.5}]}
```

## Simulation

```
hunt-sim ideas my_hunt.tables -o ideas.html
```

Builds a scenario from the recorded hunt (map, route, monsters, habits of each player), changes one value at a time and runs each change from
several starts. The built-in list has about 40 changes: reaction time, aim, number of monsters for an area spell, spell order, distance to the
leader, when the leader leaves, route, equipment. The best ones run again with new starts and with other values for what a video does not show
(respawn time and health of the monsters). It takes some minutes.

The page shows the recorded hunt, the simulated one and the best changes on the same board. A table compares the recorded and simulated
values.

| Command | Function |
|---|---|
| `hunt-sim reproduce my_hunt.tables --from 12:30 --minutes 5` | the recorded hunt and a simulated one |
| `... --set players.druid.follow.distance=3` | the same, with one change |
| `hunt-sim ideas my_hunt.tables --idea "druid closer: players.druid.follow.distance=3"` | test your own changes |
| `hunt-sim from-reading my_hunt.tables --fit` | write a scenario file to edit |
| `hunt-sim check my_hunt.tables` | compare the simulation with the recorded hunt |
| `hunt-sim gui` | window for all of this except `ideas` |

Documentation: [scenario values](docs/motor/SCENARIOS.md), [scenario from a video](docs/motor/FROM-VIDEO.md),
[examples](docs/motor/EXPERIMENTS.md), [data sources](docs/motor/DATA.md), [validation](docs/motor/VALIDATION.md).

## Limits

- The simulation is an estimate. 19 of 39 values agree with recorded hunts ([validation](docs/motor/VALIDATION.md)). When the recorded and
  simulated values of your hunt are far apart, the list is not reliable.
- The measure is kills per hour, not experience or profit.
- The simulated health falls too often. Lowest health, deaths and potions are not reliable.
- A creature outside the screen, or that was not read, is not on the board.
- Areas are drawn for spells around the caster, and in front of the caster when the direction was read. Areas around a target are not drawn.
- Creatures have no identity between two pictures, so they jump from tile to tile.
- A position that was read wrong puts everybody on the wrong tile at that moment.

## License

[MIT](LICENSE). Tibia is a trademark of CipSoft GmbH. This project has no connection with CipSoft.
