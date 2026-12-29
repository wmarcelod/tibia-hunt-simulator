"""Open a recorded hunt: a file of tibia-vod-reader (JSON Lines), or the hunt folder that ``tibia-vod tables`` makes from it (nine tables, Parquet or CSV).

Both become the same ``from_reading.Reading``: the tables of one screen are turned into the records of the file, so there is one set of rules for both.
A hunt can have more than one screen: the one with the most pictures is the main one, the others fill holes (``joined``).  What a panel or the log of the game
says about the party (damage, healing, kills) is in ``Reading.numbers``, and every rate has the time in which it could be read: silence is not zero.

Only numpy is needed; Parquet files need pyarrow."""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import from_reading as fr

NEEDED = {'sources': ('source', 'kind', 'viewer', 'offset_err_ms'), 'people': ('entity', 'person', 'role', 'party'), 'entities': ('entity', 'kind', 'species'),
          'frames': ('frame', 'source', 't_ms', 'client', 'view', 'x', 'y', 'z', 'place', 'place_err', 'segment'),
          'positions': ('frame', 'source', 'entity', 'dx', 'dy', 'hp_pct', 'obs', 'conf'),
          'vitals': ('t_ms', 'source', 'entity', 'hp', 'hp_max', 'hp_pct', 'mana', 'mana_max', 'mana_pct', 'via', 'conf'),
          'events': ('kind', 't_ms', 'source', 'actor', 'name', 'target', 'value', 'conf'),
          'counters': ('t_ms', 'source', 'panel', 'name', 'entity', 'value', 'conf'), 'coverage': ('entity', 'channel', 'source', 't0_ms', 't1_ms', 'state')}
TEXT = {'kind', 'person', 'role', 'species', 'place', 'obs', 'via', 'name', 'panel', 'channel', 'state'}
LEAST_MS = 400                                                       # more than 2 pictures per second give nothing here and take time
PANEL_S = 12.                                                        # an open Party Hunt panel gives a line at least every 10 s
XP_S = 90.                                                           # the XP panel is read about once in a minute
PAIR_S = 2.5                                                         # two readings of a bar in a row
PIECE_S = 10.                                                        # the log is counted in pieces of this length
CLOCK_MS = 1000                                                      # a second screen with a larger error of its clock is not used
CLOCK_S = 60.                                                        # so far a wrong clock is looked for
APART = 1_000_000                                                    # numbers of the creatures of a second screen begin here
SURE_FROM, SURE = 30, .6                                             # both screens must show the same distance in so many pictures and in this share of them

Table = dict[str, list | np.ndarray]


@dataclass
class Numbers:
    """What bars, panels and the log say.  ``sums``: (what, member or '' for the party) -> pieces of time [(from, to, points)] in which it was read;
    what: damage, healing (by him), taken, healed (on him), xp, kills."""
    bars: dict[str, list[tuple[float, float | None, float | None]]] = field(default_factory=dict)       # time, health in %, mana in %
    sums: dict[tuple[str, str], list[tuple[float, float, float]]] = field(default_factory=dict)

    def rate(self, what: str, who: str = '', a: float = -1e9, b: float = 1e9, least: float = 30.) -> tuple[float | None, float]:
        """-> (per hour, seconds that were read) between two moments; None when less than ``least`` seconds were read."""
        S = [s for s in self.sums.get((what, who), ()) if a <= s[0] and s[1] <= b]
        t = sum(q - p for p, q, _ in S)
        return (3600 * sum(v for *_, v in S) / t if t >= least else None), t

    def lowest(self, who: str, a: float = -1e9, b: float = 1e9) -> tuple[float | None, int]:
        """Lowest health in % that two readings in a row show (one alone can be a wrong digit) between two moments, and how many readings there are."""
        V = [(t, h) for t, h, _ in self.bars.get(who, ()) if h is not None and a <= t <= b]
        return min((max(h, i) for (t, h), (u, i) in zip(V, V[1:]) if u - t <= PAIR_S), default=None), len(V)


# ---- the tables --------------------------------------------------------------------------------------------------------------

def is_folder(path: str | Path) -> bool:
    return Path(path).is_dir()


def about(folder: Path) -> dict:
    """``hunt.json``: it is written last, so a folder without it is not complete."""
    try:
        d = json.loads((folder / 'hunt.json').read_text('utf-8-sig'))
        if not isinstance(d, dict) or d.get('format', 'hunt-tables') != 'hunt-tables':
            raise ValueError
    except FileNotFoundError:
        raise ValueError(f'{folder}: there is no hunt.json, so this is not a complete hunt folder of tibia-vod tables') from None
    except ValueError:
        raise ValueError(f'{folder}: hunt.json is not the file of a hunt folder') from None
    d = {k: d.get(k) for k in ('version', 'complete')}               # nothing else of it is used or kept
    if str(d['version'] or 1).split('.')[0] != '1':
        raise ValueError(f"{folder}: the tables have version {d['version']}, this program reads 1.x")
    return d


def table(folder: Path, name: str) -> Table:
    """The columns of one table that are used here: numbers with nan for null, texts with None."""
    want = NEEDED[name]
    if (p := folder / f'{name}.parquet').exists():
        try:
            import pyarrow.parquet as pq
        except ImportError:
            raise ValueError(f'{p}: Parquet files need the package pyarrow. Install it (pip install pyarrow), or write the folder with tibia-vod tables --csv') from None
        t = pq.read_table(p)
        if absent := [c for c in want if c not in t.column_names]:
            raise ValueError(f'{p}: there is no column {", ".join(absent)}')
        return {c: t[c].to_pylist() if c in TEXT else np.array(t[c].to_numpy(zero_copy_only=False), dtype=float) for c in want}
    p = folder / f'{name}.csv'
    try:
        with open(p, encoding='utf-8-sig', newline='') as f:
            R = csv.reader(f)
            head = next(R, [])
            C = dict(zip(head, zip(*R))) or dict.fromkeys(head, ())
    except FileNotFoundError:
        raise ValueError(f'{folder}: the table {name} is missing (neither {name}.parquet nor {name}.csv)') from None
    if absent := [c for c in want if c not in C]:
        raise ValueError(f'{p}: there is no column {", ".join(absent)}')
    words = {'': np.nan, 'true': 1., 'false': 0.}
    try:
        return {c: [v or None for v in C[c]] if c in TEXT else np.array([words[k] if (k := v.lower()) in words else float(v) for v in C[c]], float) for c in want}
    except ValueError as e:
        raise ValueError(f'{p}: {e}') from None


def pick(t: Table, which: np.ndarray) -> Table:
    I = np.flatnonzero(which) if which.dtype == bool else which
    return {c: [v[i] for i in I] if isinstance(v, list) else v[I] for c, v in t.items()}


def is_(t: Table, column: str, *values: str) -> np.ndarray:
    return np.array([v in values for v in t[column]], bool)


# ---- a folder as records -----------------------------------------------------------------------------------------------------

@dataclass
class Folder:
    path: Path
    T: dict[str, Table]
    names: dict[int, str]                                            # entity -> pseudonym of a person
    screens: dict[int, tuple[str, int]]                              # source -> (whose screen, pictures); most pictures first

    @classmethod
    def open(cls, path: str | Path) -> Folder:
        p = Path(path)
        about(p)
        T = {n: table(p, n) for n in NEEDED}
        names = {int(e): n or f'player-{int(e)}' for e, n in zip(T['people']['entity'], T['people']['person'])}
        F, count = T['frames'], Counter()
        for s, v in zip(F['source'], F['view']):
            count[int(s)] += v != 0
        S = {int(s): (names.get(int(v)), count[int(s)]) for s, v in zip(T['sources']['source'], T['sources']['viewer']) if v == v and count[int(s)]}
        if not S:
            raise ValueError(f'{p}: no source of this hunt has pictures (table frames), so nobody has a place')
        return cls(p, T, names, dict(sorted(S.items(), key=lambda q: (-q[1][1], q[0]))))

    def choose(self, screen: str | None) -> int:
        if screen is None:
            return next(iter(self.screens))
        role = {n: r for n, r in zip(self.names.values(), self.T['people']['role'])}
        for look in (lambda s, n: n == screen, lambda s, n: role.get(n) == screen, lambda s, n: str(s) == screen):
            if S := [s for s, (n, _) in self.screens.items() if look(s, n)]:
                return S[0]
        raise ValueError(f"there is no screen of {screen!r} in this hunt. There are: {', '.join(f'{n} ({k} pictures)' for n, k in self.screens.values())}")

    def records(self, source: int) -> Iterator[dict]:
        """The pictures of one screen as records of tibia-vod-reader, format 2."""
        T, me = self.T, self.screens[source][0]
        F = pick(T['frames'], T['frames']['source'] == source)
        F = pick(F, np.argsort(F['t_ms'], kind='stable'))
        F = pick(F, (F['view'] != 0) & (F['client'] != 0))
        t = F['t_ms']
        step = float(np.median(np.diff(t))) if len(t) > 1 else 500.
        if step < LEAST_MS:                                          # the last picture of each half second
            F = pick(F, np.r_[t[1:] // 500 != t[:-1] // 500, True])
            t, step = F['t_ms'], 500.
        fixed = is_(F, 'place', 'map', 'carried')
        yield {'type': 'meta', 't': 0., 'format': 2, 'fps': 1000 / step}
        players, before = list(self.names.values()), None
        kind = {int(e): (k, s) for e, k, s in zip(T['entities']['entity'], T['entities']['kind'], T['entities']['species'])}
        P = pick(T['positions'], (T['positions']['source'] == source) & ~is_(T['positions'], 'obs', 'listed'))
        P = pick(P, np.argsort(P['frame'], kind='stable'))
        first, last = np.searchsorted(P['frame'], F['frame']), np.searchsorted(P['frame'], F['frame'], 'right')
        E, X, Y, H, C, O = (P[c] if isinstance(P[c], list) else P[c].tolist() for c in ('entity', 'dx', 'dy', 'hp_pct', 'conf', 'obs'))
        none = lambda v: None if v != v else v
        bars = self._bars(source, t)
        for i, (ms, x, y, z, err, seg) in enumerate(zip(*(F[c].tolist() for c in ('t_ms', 'x', 'y', 'z', 'place_err', 'segment')))):
            if before is None or seg != before and not (fixed[i] and fixed[i - 1]):      # own steps are counted from the start of a segment
                yield {'type': 'layout', 't': ms / 1000, 'me': me, 'players': players}
            before = seg
            q = {'type': 'frame', 't': ms / 1000, 'creatures': []} | bars.get(i, {})
            if x == x and y == y:
                here = {'x': int(x), 'y': int(y)}
                if fixed[i]:
                    q['position'] = here | {'z': none(z), 'error': 1 + int(none(err) or 0)}
                else:
                    q['track'] = here
            for k in range(first[i], last[i]):
                e = int(E[k])
                what, species = ('player', self.names[e]) if e in self.names else kind.get(e, ('unknown', None))
                if what == 'summon' or X[k] != X[k] or Y[k] != Y[k]:
                    continue
                q['creatures'].append({'id': e, 'name': species, 'kind': what, 'x': int(X[k]), 'y': int(Y[k]), 'hp': none(H[k]), 'conf': none(C[k]), 'seen': O[k] == 'seen'})
            yield q

    def _bars(self, source: int, t: np.ndarray) -> dict[int, dict]:
        """number of the picture -> {self, party_list}: the last reading since the picture before it."""
        V, me = pick(self.T['vitals'], self.T['vitals']['source'] == source), self.screens[source][0]
        out: dict[int, dict] = defaultdict(dict)
        good = ~(V['conf'] < fr.LEAST)
        V = pick(V, good)
        full = {e: (_full(V['hp'][w], V['hp_max'][w]), _full(V['mana'][w], V['mana_max'][w])) for e in set(V['entity'].tolist()) if (w := V['entity'] == e).any()}
        at = np.searchsorted(t, V['t_ms'] - 1)                       # the first picture that is not earlier
        for i, ms, e, hp, hp_, mana, mana_, via in zip(at.tolist(), *(V[c].tolist() for c in ('t_ms', 'entity', 'hp', 'hp_pct', 'mana', 'mana_pct')), V['via']):
            if i == len(t) or t[i] - ms > 1000:
                continue
            most, more = full[e]
            pct = lambda p, v, top: p if p == p else round(min(100., 100 * v / top), 1) if v == v and top else None
            h, m, n = pct(hp_, hp, most), pct(mana_, mana, more), self.names.get(int(e))
            if n == me:
                q = out[i].setdefault('self', {'hp_pct': None, 'mana_pct': None, 'hp_max': most, 'mana_max': more})
                q |= {k: v for k, v in (('hp_pct', h), ('mana_pct', m)) if v is not None}
            elif n and via != 'log':
                out[i].setdefault('party_list', []).append({'name': n, 'hp': h, 'mana': m})
        return out

    def casts(self, source: int, clocks: dict[int, float]) -> Iterator[dict]:
        """The spells as records.  Those of the other members come from their own screen, or from the log of the game, when these have more of them.

        ``clocks``: the other screens that can be used -> seconds that their clock is ahead of the one of ``source``."""
        E = self.T['events']
        E = pick(E, is_(E, 'kind', 'cast') & (E['actor'] == E['actor']) & ~(E['conf'] < fr.LEAST) & np.array([bool(n) for n in E['name']], bool))
        count, own = Counter(zip(E['actor'].tolist(), E['source'].tolist())), {n: s for s, (n, _) in self.screens.items()}
        rows = []
        for e in dict.fromkeys(E['actor'].tolist()):
            n = self.names.get(int(e))
            S = [s for (a, s) in count if a == e and (s == source or s in clocks or s not in self.screens)]
            if not n or not S or n == self.screens[source][0] and source not in S:
                continue
            s = source if n == self.screens[source][0] else own[n] if own.get(n) in S else max(S, key=lambda s: (count[e, s], -s))
            for i in np.flatnonzero((E['actor'] == e) & (E['source'] == s)).tolist():
                q, w = float(E['target'][i]), E['name'][i]
                whom = self.names.get(int(q)) if q == q else None
                rows.append((float(E['t_ms'][i]) / 1000 - clocks.get(s, 0.), i, {'who': n, 'spell': w.partition(' "')[0] + (f' "{whom}"' if whom and whom != n else '')}))
        yield from ({'type': 'cast', 't': t} | q for t, _, q in sorted(rows, key=lambda r: r[:2]))      # the order of one picture stays

    def numbers(self) -> dict[tuple[str, str], list[tuple[float, float, float]]]:
        """Damage and healing of the Party Hunt panel, experience of the XP panel; else, and for all others, the lines of the log where ``coverage`` says that they
        were read."""
        out, C, E, G = {}, self.T['counters'], self.T['events'], self.T['coverage']
        own = pick(C, is_(C, 'name', 'XP Gain') & (C['value'] == C['value']) & ~(C['conf'] < fr.LEAST))
        C = pick(C, np.array(['party' in (p or '').lower() for p in C['panel']], bool) & (C['entity'] == C['entity']) & (C['value'] == C['value']) & ~(C['conf'] < fr.LEAST))
        for what in ('damage', 'healing'):
            for e in set(C['entity'].tolist()):
                Q = pick(C, (C['entity'] == e) & is_(C, 'name', what))
                if int(e) in self.names and len(Q['t_ms']):
                    s = Counter(Q['source'].tolist()).most_common(1)[0][0]
                    Q = pick(Q, Q['source'] == s)
                    out[what, self.names[int(e)]] = grown(sorted(zip((Q['t_ms'] / 1000).tolist(), Q['value'].tolist())))
        read = {k: pick(G, is_(G, 'state', 'read') & is_(G, 'channel', k)) for k in ('hit', 'heal', 'xp', 'death')}
        rows = {k: pick(E, is_(E, 'kind', k)) for k in read}
        person = lambda v: np.array([e == e and int(e) in self.names for e in v.tolist()], bool)
        for what, kind, by in (('damage', 'hit', 'actor'), ('taken', 'hit', 'target'), ('healing', 'heal', 'actor'), ('healed', 'heal', 'target'),
                               ('xp', 'xp', 'actor'), ('kills', 'death', None)):
            R = rows[kind]
            if not len(R['t_ms']):
                continue
            other = person(R['target' if by != 'target' else 'actor'])
            for e, n in self.names.items() if by else ((np.nan, ''),):
                I = pick(read[kind], (read[kind]['entity'] == e) if by else np.isnan(read[kind]['entity']))
                if (what, n) in out or not len(I['t0_ms']):
                    continue
                s = Counter(I['source'].tolist()).most_common(1)[0][0]
                w = R['source'] == s
                w &= ~other if kind in ('hit', 'death') else True             # hits between members do not count; a kill is a creature
                if by:
                    w &= R[by] == e
                Q, I = pick(R, w), pick(I, I['source'] == s)
                out[what, n] = pieces(list(zip(I['t0_ms'] / 1000, I['t1_ms'] / 1000)), Q['t_ms'] / 1000, np.nan_to_num(Q['value']) if by else np.ones(len(Q['t_ms'])))
        for s, (n, _) in self.screens.items():                       # the panel stands on the screen of one member and counts for him
            Q = pick(own, own['source'] == s)
            if ('xp', n) not in out and (V := grown(sorted(set(zip((Q['t_ms'] / 1000).tolist(), Q['value'].tolist()))), XP_S)):
                out['xp', n] = V
        return out


def _full(v: np.ndarray, most: np.ndarray) -> int | None:
    """Full health or mana: as it was read, or the highest value that was seen three times."""
    if (m := most[most == most]).size:
        return round(float(m.max()))
    u, n = np.unique(v[v == v], return_counts=True)
    return round(float(u[n >= 3].max())) if (n >= 3).any() else None


def grown(V: list[tuple[float, float]], longest: float = PANEL_S) -> list[tuple[float, float, float]]:
    """A total that only grows -> how much came in each piece.  A smaller value is a reset, a long pause a closed panel: nothing is known about these pieces."""
    return [(a, b, w - v) for (a, v), (b, w) in zip(V, V[1:]) if 0 < b - a <= longest and w >= v]


def pieces(read: list[tuple[float, float]], t: np.ndarray, v: np.ndarray) -> list[tuple[float, float, float]]:
    """Sum of ``v`` in short pieces of the time that was read (from < t <= to)."""
    o = np.argsort(t, kind='stable')
    t, total = t[o], np.r_[0., np.cumsum(v[o])]
    cuts = [c for a, b in sorted(read) for c in zip(*(lambda e: (e, e[1:]))([a, *np.arange(PIECE_S * (a // PIECE_S + 1), b, PIECE_S), b])) if c[1] > c[0]]
    if not cuts:
        return []
    A, B = np.array(cuts, float).T
    S = total[np.searchsorted(t, B, 'right')] - total[np.searchsorted(t, A, 'right')]
    return list(zip(A.tolist(), B.tolist(), S.tolist()))


# ---- both kinds of input -----------------------------------------------------------------------------------------------------

def bars_of(rows: list[dict], me: str) -> dict[str, list[tuple[float, float | None, float | None]]]:
    """Health and mana of every member: own bars, party list, and the bar over the head."""
    out = defaultdict(list)
    for r in rows:
        if r['type'] != 'frame' or r.get('repeated'):
            continue
        t, seen = r['t'], set()
        own = r.get('self') or {}
        h = own.get('hp_pct') if fr.sure({'conf': own.get('hp_conf', own.get('conf'))}) else None
        m = own.get('mana_pct') if fr.sure({'conf': own.get('mana_conf', own.get('conf'))}) else None
        if h is not None or m is not None:
            out[me].append((t, h, m))
            seen.add(me)
        for q in r.get('party_list') or ():
            if q.get('name') and fr.sure(q) and (q.get('hp') is not None or q.get('mana') is not None):
                out[q['name']].append((t, q.get('hp'), q.get('mana')))
                seen.add(q['name'])
        for c in r.get('creatures') or ():
            if c.get('kind') == 'player' and c.get('name') and c['name'] not in seen and c.get('hp') is not None and fr.sure(c) and c.get('seen') is not False:
                out[c['name']].append((t, c['hp'], None))
    return dict(out)


def of_rows(records: Iterable[dict]) -> fr.Reading:
    """Records of tibia-vod-reader -> reading with bars and the totals of the Party Hunt panel (records ``member``).

    The log lines of a video are not counted: some pass between two pictures, and the file does not say where all of them were seen."""
    rows, sums = [], defaultdict(list)
    for q in records:
        if q['type'] != 'member':
            rows.append(q)
        elif q.get('name') and fr.sure(q):
            for k in ('damage', 'healing'):
                if q.get(k) is not None:
                    sums[k, q['name']].append((q['t'], float(q[k])))
    r = fr.read(rows)
    bars = bars_of(rows, r.me)

    def whole(n: str) -> str:
        """A panel cuts long names: ``Some Kni...``."""
        return next((p for p in r.party if n.endswith('...') and p.startswith(n[:-3].rstrip())), n)
    r.numbers = Numbers({whole(n): V for n, V in bars.items()}, {(k, whole(n)): grown(sorted(V)) for (k, n), V in sums.items()})
    return r


def load(path: str | Path, screen: str | None = None) -> fr.Reading:
    """A file or a folder -> the reading of one screen, with roles, bars and numbers when they are in the data.  Without monsters that never walk: the simulator
    has none, and a party does not kill them for a box."""
    r = _load(path, screen)
    names = {n for p in r.pictures for _, n, *_ in p.monsters}
    if (still := set(fr.fixed_ones(r, names))) and names - still:
        for p in r.pictures:
            p.monsters, p.more = ([m for m in V if m[1] not in still] for V in (p.monsters, p.more))
        r.notes.append(f"{', '.join(sorted(still))}: did not walk in the video. The simulator has no monsters that stand still, so they were left out")
    return r


def _load(path: str | Path, screen: str | None = None) -> fr.Reading:
    if not is_folder(path):
        r = of_rows(fr.rows_of(path, (*fr.USED, 'member')))
        if screen and screen != r.me:
            raise ValueError(f'a file has one screen, and this one is of {r.me}')
        return r
    f = Folder.open(path)
    s = f.choose(screen)
    rows = list(f.records(s))
    r = fr.read(rows)
    P, clocks = f.T['people'], {}
    r.roles = {f.names[int(e)]: v for e, v in zip(P['entity'], P['role']) if v in fr.VOCATIONS}
    if party := [f.names[int(e)] for e, v in zip(P['entity'], P['party']) if v == 1]:
        r.party = list(dict.fromkeys([r.me, *party]))
    r.numbers = Numbers(bars_of(rows, r.me), f.numbers())
    if about(f.path).get('complete') is False:
        r.notes.append('the reader was stopped before the end of the video')
    others = []
    for o, (n, _) in f.screens.items():
        err = f.T['sources']['offset_err_ms'][list(f.T['sources']['source']).index(o)]
        if o == s or n == r.me:
            continue
        if err > CLOCK_MS:
            r.notes.append(f'the screen of {n} was not used: the error of its clock is {err / 1000:g} s')
            continue
        more = list(f.records(o))
        b = fr.read(more)
        note, ahead = clock_of(r, b)
        if note:
            r.notes.append(note)
        if ahead is None:                                            # bars and spells at a wrong time are worse than none
            continue
        others.append((b, ahead))
        clocks[o] = ahead
        for k, V in bars_of(more, n).items():
            r.numbers.bars[k] = sorted(r.numbers.bars.get(k, []) + [(t - ahead, *v) for t, *v in V], key=lambda q: q[0])
    if not r.on_map and (b := next((b for b, _ in others if b.on_map), None)):
        r.notes.append(f'the screen of {b.me} knows its place on the map ({len(b.pictures)} pictures) and this one does not: try --screen {b.me} too, it can find more laps')
    for b, ahead in others:
        if note := joined(r, b, ahead):
            r.notes.append(note)
    r.casts = [fr.cast_of(q) for q in f.casts(s, clocks)]
    return r


def clock_of(a: fr.Reading, b: fr.Reading) -> tuple[str, float | None]:
    """-> (a sentence, seconds that the clock of the second screen is ahead; None: do not use it).  At the right shift A sees B on the other side of where B sees A."""
    T, away = np.array([p.t for p in b.pictures]), 1e6
    see = lambda r, n: np.array([(p.players[n][0] - p.place[0], p.players[n][1] - p.place[1]) if p.place and n in p.players else (away, away) for p in r.pictures])
    A, B, t = see(a, b.me), see(b, a.me), np.array([p.t for p in a.pictures])
    A, t = A[A[:, 0] < away], t[A[:, 0] < away]

    def agree(shift: float) -> tuple[float, int]:
        """-> (share of the pictures in which both show the same distance, pictures in which both see each other)"""
        i = np.minimum(np.searchsorted(T, t + shift - .5 * b.step - 1e-6), len(T) - 1)
        w = (np.abs(T[i] - t - shift) <= .5 * b.step + 1e-6) & (B[i, 0] < away)
        return (float((np.abs(A + B[i])[w].max(1) <= 1).mean()) if w.any() else 0.), int(w.sum())

    def best(most: float, least: int) -> float:
        for k in range(int(2 * most) + 1):
            for s in {-k / 2, k / 2} - Q.keys():
                Q[s] = agree(s)
        return max(Q, key=lambda s: (Q[s][0] if Q[s][1] >= least else 0., -abs(s)))
    Q: dict[float, tuple[float, int]] = {}
    shift = best(3., SURE_FROM)
    if Q[0.][0] > Q[shift][0] - .05:                                 # no small gain moves a clock
        shift = 0.
    if Q[shift][1] >= SURE_FROM and Q[shift][0] < SURE:              # a clock that is far off: only with a clear peak
        far_ = best(CLOCK_S, 2 * SURE_FROM)
        if Q[far_][0] - max(q for s, (q, _) in Q.items() if abs(s - far_) > 2) >= .2:
            shift = far_
    share, n = Q[shift]
    if n < SURE_FROM:
        return f'the clock of the screen of {b.me} could not be tested: the two screens show each other in {n} pictures only', 0.
    if share < SURE:
        return f'the screen of {b.me} was not used: both show the same distance in only {100 * share:.0f} % of {n} pictures, so one of the clocks is wrong', None
    return f"the clock of the screen of {b.me} was {abs(shift):g} s {'ahead' if shift > 0 else 'behind'}, that was corrected" if shift else '', shift


def joined(a: fr.Reading, b: fr.Reading, shift: float) -> str:
    """Fill the holes of ``a`` with the pictures of a second screen, whose clock is ``shift`` s ahead; -> a sentence about it.

    Where one of the two sees the other, this distance puts both on one map, so it also works when each screen has its own zero.  Members that A does not show
    get their place from B.  Monsters that only B shows go to ``Picture.more``: they are shown and they make floor, but they are not counted, because a simulated
    reading has one screen."""
    T, filled, members = np.array([p.t for p in b.pictures]), 0, 0
    for p in a.pictures:
        i = int(np.searchsorted(T, p.t + shift - .5 * b.step - 1e-6))
        q = b.pictures[i] if i < len(T) and abs(T[i] - p.t - shift) <= .5 * b.step + 1e-6 else None
        if not p.place or not q or not q.place:
            continue
        there = p.players.get(b.me)
        if not there and a.me in q.players:                          # B sees A: B stands on the other side
            there = p.place[0] + q.place[0] - q.players[a.me][0], p.place[1] + q.place[1] - q.players[a.me][1]
        if not there and a.on_map and b.on_map:
            there = q.place
        if not there:
            continue
        dx, dy = there[0] - q.place[0], there[1] - q.place[1]
        for k, (x, y) in q.players.items():
            if k not in p.players:
                p.players[k] = x + dx, y + dy
                members += 1
        free = [(k, x) for _, k, x, _ in p.monsters]
        for m, k, (x, y), hp in q.monsters:
            at = x + dx, y + dy
            if twin := next((f for f in sorted(free, key=lambda f: fr.far(f[1], at)) if f[0] == k and fr.far(f[1], at) <= 1), None):
                free.remove(twin)
            else:
                p.more.append((APART + m, k, at, hp))
                filled += 1
    if members or filled:
        return f'the screen of {b.me} filled {members} places of members and {filled} of monsters'
    return ''
