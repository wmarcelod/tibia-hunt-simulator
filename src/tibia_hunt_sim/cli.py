"""The command ``hunt-sim``."""
from __future__ import annotations

import argparse
import json
import os
import sys
from importlib import import_module
from math import inf
from pathlib import Path
from statistics import mean, stdev

from . import __version__, scenario as sc
from .engine import Result, run
from .experiment import compare, compare_text, low_priority, number, run_all, seed_list, sweep, sweep_text, table
from .metrics import explain

SHORT = ('kills_per_h', 'xp_per_h', 'damage_per_h', 'damage_taken_per_h', 'laps_per_h', 'kills_per_lap', 'cycle_s', 'travel_s', 'box_s', 'box_monsters', 'alive_at_exit',
         'alive_health_pct', 'in_box_pct', 'left_behind_per_lap', 'potions_per_h', 'zero_health_per_h')
OF_PLAYER = ('damage_share_pct', 'kills_per_h', 'attack_interval_s', 'attacks_per_h', 'damage_taken_per_h', 'below_70_pct', 'potions_per_h')
OF_SPELL = ('casts_per_h', 'targets', 'targets_8', 'damage_per_cast', 'damage_per_hit')


OWN = {'from-reading': ('from_reading', 'make a scenario from a recorded hunt: a file or a hunt folder of tibia-vod-reader'),
       'reproduce': ('reproduce', 'the recorded hunt and a simulated one on the same 2D board, both from the same instant on'),
       'ideas': ('ideas', 'change one thing at a time in a recorded hunt and list what helped'),
       'check': ('check', 'make a scenario from the first half of a recorded hunt and compare it with the second half'),
       'supplies': ('supplies', 'from laps that were really played: how much to bring, when to leave, at which mana to use an expensive restore')}


class _Lines:
    """stderr for the window: it has no terminal, so every piece of progress becomes a line of its own."""
    def __init__(self, f):
        self.f = f

    def __getattr__(self, name: str):
        return getattr(self.f, name)

    def isatty(self) -> bool:
        return True

    def write(self, t: str) -> int:
        self.f.write(q + '\n' if t.startswith('\r') and (q := t.strip()) else '' if t.startswith('\r') else t)
        return len(t)


def _numbers(t: str) -> list[float]:
    try:
        return [float(v) for v in t.split(',')]
    except ValueError:
        raise argparse.ArgumentTypeError(f'{t!r} is not a list of numbers (use 2,3,4)') from None


def _percent(t: str) -> float:
    try:
        return float(t.replace('%', ''))
    except ValueError:
        raise argparse.ArgumentTypeError(f'{t!r} is not a number of percent') from None


def _laps(t: str) -> tuple[int, ...]:
    if not all(v.isdigit() and int(v) for v in t.split(',')):
        raise argparse.ArgumentTypeError(f'{t!r} is not a list of numbers of laps (use 3 or 3,10)')
    return tuple(map(int, t.split(',')))


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser('hunt-sim', description='Simulate a party hunt in an invented cave and test one change, both variants from the same start. '
                                'Without a command a simple window opens.')
    p.add_argument('--version', action='version', version=f'hunt-sim {__version__}')
    s = p.add_subparsers(dest='command', required=True, metavar='command')

    def command(name: str, text: str, *use: str) -> argparse.ArgumentParser:
        q = s.add_parser(name, help=text, description=text)
        if 'scenario' in use:
            q.add_argument('scenario', help=f"a file, or one of: {', '.join(sc.names())}")
        if 'sets' in use:
            q.add_argument('--set', dest='sets', action='append', default=[], metavar='PATH=VALUE',
                           help='change a setting: players.paladin.attack[0].when=new_box, damage_factor*=1.1; can be repeated')
        if 'runs' in use:
            q.add_argument('--minutes', type=float, default=30., help='simulated minutes that count, after 5 minutes of warm-up (default 30)')
            q.add_argument('-j', type=int, default=2, help='processes (default 2)')
        if 'json' in use:
            q.add_argument('--json', action='store_true', help='print JSON and not text')
        return q
    q = command('run', 'simulate a scenario and print what happened', 'scenario', 'sets', 'runs', 'json')
    q.add_argument('--seeds', '--seed', default='1', help='1-20 or 3,5,8 (default: only seed 1)')
    q.add_argument('--all', action='store_true', help='every metric with its explanation')
    q = command('compare', 'the scenario against the same scenario with the changes of --set, on the same seeds', 'scenario', 'sets', 'runs', 'json')
    q.add_argument('--seeds', default='20', help='number of seeds, or 101-120 (default 20)')
    q.add_argument('--metric', action='append', help="only these metrics, for example 'paladin.*'; can be repeated")
    q.add_argument('--both', action='append', default=[], metavar='PATH=VALUE', help='a change of both variants, to compare under another assumption; can be repeated')
    q = command('sweep', 'try several values of one setting, then run the best one again on new seeds', 'scenario', 'sets', 'runs', 'json')
    q.add_argument('--path', required=True, help='the setting, for example leader.leave.rate; add * at the end to multiply')
    q.add_argument('--values', required=True, help='separated by commas')
    q.add_argument('--metric', default='kills_per_h', help='what must be best (default kills_per_h)')
    q.add_argument('--least', action='store_true', help='the lowest value is the best')
    q.add_argument('--seeds', default='12', help='seeds of the search (default 12)')
    q.add_argument('--proof', help='seeds of the proof (default: as many new ones)')
    q = command('power', 'how many laps in the real game show a change, and how often a few laps fool you', 'json')
    q.add_argument('--sd', type=_percent, required=True, help='variation from lap to lap in %% (2 to 5 was measured for kills per hour)')
    q.add_argument('--effect', type=_percent, required=True, help='size of the change in %%')
    q.add_argument('--laps', type=_laps, default=(3,), help='what a few laps are worth: 3 or 3,10 (default 3)')
    q.add_argument('--hunt-sd', type=_percent, default=0., help='variation between whole hunts in %%')
    q.add_argument('--laps-per-hunt', type=int, default=0, help='with --hunt-sd: count hunts, each with one variant')
    q.add_argument('--alike', type=float, default=0., help='correlation of the two laps of a pair, 0 to below 1 (default 0)')
    q.add_argument('--tries', type=int, default=5, help='how many changes are tried until one looks good (default 5)')
    q = command('cycle', 'basic attacks and spells per hour for a delay after they are ready', 'json')
    q.add_argument('--delay', type=_numbers, default=[.2], help='seconds from the shot to the spell; more numbers are used as measured values (default 0.2)')
    q.add_argument('--wait', type=_numbers, default=[.04], help='seconds from "shot possible" to the shot; more numbers are used as measured values (default 0.04)')
    q.add_argument('--late', type=float, default=.1, help='share of shots that come later: target dead, hidden or too far (default 0.1)')
    q.add_argument('--late-by', type=float, default=.6, help='mean seconds of these (default 0.6)')
    q.add_argument('--limit', type=float, default=inf, help='cast the spell at the latest so many seconds after "shot possible" (default: always wait for the shot)')
    q.add_argument('--spells', type=float, default=1., help='share of cycles with an attack spell (default 1)')
    q.add_argument('--shot', type=float, default=0., help='damage of one basic attack, all targets together')
    q.add_argument('--spell', type=float, default=0., help='damage of one spell, all targets together')
    q = command('replay', 'write one HTML file that shows the hunt on a board', 'scenario', 'sets')
    q.add_argument('--seed', type=int, default=1)
    q.add_argument('--minutes', type=float, default=3.)
    q.add_argument('-o', '--output', default='replay.html')
    q = command('export', 'write the hunt as tibia-vod-reader would read it from a video of one player', 'scenario', 'sets')
    q.add_argument('--as-seen-by', required=True, metavar='PLAYER')
    q.add_argument('--seed', type=int, default=1)
    q.add_argument('--minutes', type=float, default=30.)
    q.add_argument('--miss', type=float, default=0., help='share of the monsters that a video reader would not find, 0 to below 1')
    q.add_argument('-o', '--output', default='sim.jsonl')
    q = command('validate', 'compare the calibrated scenario with the recorded party hunts', 'json')
    q.add_argument('--seeds', help='default: the report seeds of targets.json')
    q.add_argument('--minutes', type=float)
    q.add_argument('-j', type=int, default=2, help='processes (default 2)')
    q = command('new', 'write a scenario with explanations, to be changed by you')
    q.add_argument('file')
    q.add_argument('--from', dest='source', default='party-circuit', help=f"start from one of: {', '.join(sc.names())} (default party-circuit)")
    for name, (_, text) in OWN.items():                              # they read their own arguments: hunt-sim NAME --help
        command(name, text)
    command('gui', 'open a simple window for all of this')
    return p


def _arguments(argv: list[str]) -> argparse.Namespace:
    p = _parser()
    a = p.parse_args(argv)
    if getattr(a, 'minutes', None) is not None and a.minutes <= 0:
        p.error('--minutes must be above 0')
    if getattr(a, 'j', 1) < 1:
        p.error('-j must be 1 or more')
    return a


def _scenario(a: argparse.Namespace) -> dict:
    s = sc.load(a.scenario)
    return sc.with_changes(s, a.sets) if a.sets else s


def _json(d) -> str:
    return json.dumps(d, indent=1, ensure_ascii=False, default=str)


# --- the commands ----------------------------------------------------------------------------------------------------------------------------------

def _run(a, say) -> str:
    seeds = seed_list(a.seeds)
    if a.seeds.isdigit():
        seeds = [int(a.seeds)]                                       # here a single number is a seed, not a count
    s = _scenario(a)
    R = run_all(run, {'base': s}, seeds, a.minutes, min(a.j, len(seeds)), say if len(seeds) > 1 else None)['base']
    if bad := [f"seed {k}: {r['error']}" for k, r in R.items() if 'error' in r]:
        raise RuntimeError('; '.join(bad))
    M = {k: r['metrics'] for k, r in R.items()}
    if a.json:
        return _json({'scenario': s['name'], 'changes': a.sets, 'minutes': a.minutes, 'runs': M})
    names = dict.fromkeys(k for m in M.values() for k in m)
    S = {k: [m[k] for m in M.values() if k in m] for k in names}
    out = [f"{s['name']}{' with ' + ', '.join(a.sets) if a.sets else ''}, {a.minutes:g} min, " +
           (f'seed {seeds[0]}' if len(seeds) == 1 else f'mean of {len(seeds)} runs (seeds {seeds[0]} to {seeds[-1]}), +- standard deviation of the runs'), '']
    show = lambda k: '-' if k not in S else number(mean(S[k])) + (f' +- {number(stdev(S[k]))}' if len(S[k]) > 1 else '')
    if a.all:
        return '\n'.join(out + [table(['metric', 'value', 'what'], [[k, show(k), explain(k)] for k in names])])
    P = [k for k in s['players'] if k != 'help']
    out += [table(['whole party', 'value', 'what'], [[k, show(k), explain(k)] for k in SHORT if k in S]), '']
    out += [table(['player', *OF_PLAYER], [[p, *(show(f'{p}.{k}') for k in OF_PLAYER)] for p in P]), '']
    used = [(p, k.split('.')[1]) for p in P for k in names if k.startswith(p + '.') and k.endswith('.casts_per_h')]
    out += [table(['spell', *OF_SPELL], [[f'{p} {w}', *(show(f'{p}.{w}.{k}') for k in OF_SPELL)] for p, w in used])]
    return '\n'.join(out + ['', 'targets_8: only casts with 8 or more monsters within 3 tiles. --all explains every number.'])


def _compare(a, say) -> str:
    s = sc.load(a.scenario)
    s = sc.with_changes(s, a.both) if a.both else s
    sc.with_changes(s, a.sets)                                       # a wrong change is said before the runs
    r = {'both': a.both} | compare(run, s, a.sets, a.seeds, a.minutes, a.j, a.metric, say)
    return _json(r) if a.json else (f"both variants with: {', '.join(a.both)}\n" if a.both else '') + compare_text(r)


def _sweep(a, say) -> str:
    s = _scenario(a)
    for v in _split(a.values):
        sc.with_changes(s, f'{a.path}={v}')
    r = sweep(run, s, a.path, _split(a.values), a.metric, a.seeds, a.proof, a.minutes, a.j, a.least, say)
    return _json(r) if a.json else sweep_text(r)


def _split(t: str) -> list[str]:
    """Values between commas; a comma inside brackets belongs to the value."""
    out, deep = [''], 0
    for c in t:
        deep += (c in '[{') - (c in ']}')
        if c == ',' and not deep:
            out.append('')
        else:
            out[-1] += c
    return [v.strip() for v in out if v.strip()]


def _power(a, say) -> str:
    from .stats import plan, plan_text
    r = plan(a.sd, a.effect, a.laps, a.hunt_sd, a.laps_per_hunt, a.alike, a.tries)
    return _json(r) if a.json else plan_text(r)


def _cycle(a, say) -> str:
    from .cycle import Cycle, tables, tables_text
    one = lambda v: v[0] if len(v) == 1 else v
    r = tables(Cycle(one(a.delay), one(a.wait), a.late, a.late_by, a.limit, a.spells), shot=a.shot, spell=a.spell)
    return _json(r) if a.json else tables_text(r)


def _record(a, fps: int) -> Result:
    return run(_scenario(a), a.seed, a.minutes, record=fps)


def _replay(a, say) -> str:
    from . import replay
    return f'{a.output}: {replay.write(replay.film(_record(a, replay.FPS)), a.output) / 1e6:.1f} MB, open it in a browser'


def _export(a, say) -> str:
    from . import export
    s = _scenario(a)
    if a.as_seen_by not in s['players'] or a.as_seen_by == 'help':
        raise ValueError(f"there is no player {a.as_seen_by!r}. There are: {', '.join(k for k in s['players'] if k != 'help')}")
    n = export.write(_record(a, export.FPS), a.output, a.as_seen_by, a.miss)
    return f"{a.output}: {', '.join(f'{v} {k}' for k, v in n.items())}. Analyse it with: tibia-vod analyse {a.output}"


def _validate(a, say) -> str:
    from .validate import text, validate
    r = validate(None, a.seeds, a.minutes, a.j, say)
    return _json(r) if a.json else text(r)


def _new(a, say) -> str:
    p = Path(a.file)
    if p.exists():
        raise ValueError(f'{p} exists already')
    source = sc.FOLDER / f'{a.source}.json'
    if not source.exists():
        raise ValueError(f"there is no scenario {a.source!r}. Known: {', '.join(sc.names())}")
    d = json.loads(source.read_text('utf-8'))
    rows = sc.load(a.source)['map']['rows']
    old = f'"file": "{d["map"]["file"]}"'
    t = source.read_text('utf-8')
    m = p.with_suffix('.txt')
    if m.exists():
        raise ValueError(f'{m} exists already')
    if d['map'].get('file'):                                         # the map becomes a file of its own beside the scenario, so that it can be changed too
        assert t.count(old) == 1
        t = t.replace(old, f'"file": {json.dumps(m.name, ensure_ascii=False)}')
        m.write_text((sc.FOLDER / d['map']['file']).read_text('utf-8'), 'utf-8', newline='\n')
    p.write_text(t.replace(f'"name": "{d["name"]}"', f'"name": {json.dumps(p.stem, ensure_ascii=False)}'), 'utf-8', newline='\n')
    sc.load(p)
    return f"{p}{f' and {m} (map, {len(rows)} lines)' if d['map'].get('file') else ''}. Try: hunt-sim run {p}"


def _own(name: str, argv: list[str]) -> int:
    low_priority()
    try:
        return import_module(f'.{OWN[name][0]}', __package__).main(argv)
    except KeyboardInterrupt:
        return _stopped()


def _stopped() -> int:
    """The end after Ctrl+C."""
    print('\nstopped', file=sys.stderr)
    return 130


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if os.environ.get('HUNT_SIM_PROGRESS'):
        sys.stderr = _Lines(sys.stderr)
    if not argv or argv == ['gui']:
        from .gui import main as window
        if (code := window()) and not argv:                          # no screen: say what the command can do
            _parser().print_help()
            return 0
        return code
    if argv[0] in OWN:
        return _own(argv[0], argv[1:])
    a = _arguments(argv)
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, 'reconfigure'):
            f.reconfigure(encoding='utf-8', errors='replace')
    low_priority()
    say = (lambda t: print(f'\r{t}   ', end='', file=sys.stderr, flush=True)) if sys.stderr.isatty() else None
    try:
        t = {'run': _run, 'compare': _compare, 'sweep': _sweep, 'power': _power, 'cycle': _cycle, 'replay': _replay, 'export': _export, 'validate': _validate,
             'new': _new}[a.command](a, say)
        if say:
            print('\r' + ' ' * 60 + '\r', end='', file=sys.stderr)
        print(t)
    except (ValueError, OSError, RuntimeError) as e:                 # ScenarioError is a ValueError
        print(f'hunt-sim: {e}', file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return _stopped()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
