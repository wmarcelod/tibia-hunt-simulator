"""Fit the few settings that ``data/targets.json`` allows, on its fit seeds: one setting after the other, all listed values, until nothing gets better.

    python tools/calibrate.py [PROCESSES [SETTING ...]]      prints every step and the best settings; the scenario file is changed by hand afterwards

With names of settings (monsters.damage) only these are moved, the others keep the value of the scenario.

Only the values of the list ``fitted`` are looked at.  The held-out checks are not printed here on purpose."""
from __future__ import annotations

import sys
from pathlib import Path
from statistics import mean

sys.path.insert(0, str(Path(__file__).parents[1] / 'src'))
from tibia_hunt_sim.engine import run  # noqa: E402
from tibia_hunt_sim.experiment import changed, run_all, seed_list  # noqa: E402
from tibia_hunt_sim.scenario import load  # noqa: E402
from tibia_hunt_sim.validate import score, targets  # noqa: E402


def get(s: dict, path: str):
    for k in path.split('.'):
        s = s[k]
    return s


def main() -> None:
    T, seen, j = targets(), {}, int(sys.argv[1]) if len(sys.argv) > 1 else 2
    base, seeds, keys = load(T['scenario']), seed_list(T['fit_seeds']), [q['key'] for q in T['fitted']]
    only = sys.argv[2:]
    grid = {k: v for k, v in T['fit'].items() if k != 'help' and (not only or k in only)}
    assert set(only) <= set(grid), f'choose from: {", ".join(k for k in T["fit"] if k != "help")}'
    now = {k: get(base, k) for k in grid}

    def look(tries: list[dict]) -> None:
        new = {tuple(t.values()): changed(base, [f'{k}={v}' for k, v in t.items()]) for t in tries if tuple(t.values()) not in seen}
        for k, R in (run_all(run, new, seeds, T['minutes'], j) if new else {}).items():
            M = [r['metrics'] for r in R.values()]
            m = {q: mean(x[q] for x in M) for q in keys}
            seen[k] = score(m)
            print(f'{seen[k]:7.2f}', dict(zip(grid, k)), {q: round(v, 1) for q, v in m.items()}, flush=True)
    look([now])
    while True:
        before = seen[tuple(now.values())]
        for k, values in grid.items():
            tries = [now | {k: v} for v in values]
            look(tries)
            now = min([now, *tries], key=lambda t: seen[tuple(t.values())])
        print(f'round done: {before:.2f} -> {seen[tuple(now.values())]:.2f}', now, flush=True)
        if seen[tuple(now.values())] >= before - .01:
            break
    print('best:', ' '.join(f'--set {k}={v}' for k, v in now.items()))


if __name__ == '__main__':
    main()
