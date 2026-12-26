"""Pasta de uma hunt (tabelas do tibia-vod-reader) -> replay em 2D.

Nada aqui depende do lugar da hunt nem de quem jogou: mapas, andares, jogadores, papeis e especies saem das tabelas. As paredes vem do
minimapa que o cliente do Tibia guarda no computador de quem converte. Onde ele nao existe, o chao sao os tiles em que alguem foi visto.
"""
import base64
import collections
import colorsys
import json
import os
import pathlib
import zlib

import numpy as np
import pandas as pd

PAPEL = {'knight': ('EK', '#2f5bd3'), 'paladin': ('RP', '#d4a017'), 'druid': ('ED', '#1f9d55'), 'sorcerer': ('MS', '#8e44c9'), 'monk': ('EM', '#e07a1f')}
SEM_PAPEL = ['#0097a7', '#7b5e57', '#c2407a', '#5c6bc0', '#7a8b1f', '#455a64']
ESPECIES = ['#d0343f', '#c2185b', '#8b5a2b', '#566779', '#00838f', '#5d4037', '#6a1b9a', '#ad8b00', '#2e7d32', '#ef6c00']
VISTA = 7, 5            # tiles da tela a partir do personagem
MARGEM = 14, 12         # tiles a mais em volta do caminho
MINIMO = 5              # imagens: um lugar com menos que isso e leitura errada ou passagem
ELEMENTO = (('exura', 'massa'), ('flam', 'fogo'), ('frigo', 'gelo'), ('vis', 'energia'), ('tera', 'terra'), ('san', 'sagrado'), ('mort', 'morte'),
            ('fire', 'fogo'), ('ice', 'gelo'), ('energy', 'energia'), ('earth', 'terra'))
LADO = {'N': (0, -1), 'S': (0, 1), 'E': (1, 0), 'W': (-1, 0)}


# ---------------------------------------------------------------- leitura
def tabela(pasta, nome):
    for fim, ler in (('.parquet', pd.read_parquet), ('.csv', pd.read_csv)):
        a = pathlib.Path(pasta, nome + fim)
        if a.exists():
            return ler(a)
    return None


def pasta_do_cliente():
    a = pathlib.Path(os.environ.get('LOCALAPPDATA', ''), 'Tibia/packages/Tibia/minimap')
    return str(a) if os.environ.get('LOCALAPPDATA') and a.is_dir() else None


def ler_areas():
    r = {}
    for l in pathlib.Path(__file__).with_name('areas.txt').read_text(encoding='utf8').splitlines():
        c = l.split('\t')
        if l.startswith('#') or len(c) < 3 or c[1] not in ('self', 'target', 'front') or not c[2].strip():
            continue
        fora, _, buraco = c[2].partition('-')
        mais = c[3] if len(c) > 3 else ''
        cor = next((v for k, v in ELEMENTO if k in c[0] + ' ' + mais), 'fisico')
        r[c[0]] = c[1], [int(n) for n in fora.split()], [int(n) for n in buraco.split()], cor
    return r


def tiles(area, x, y, lado=None):
    """Tiles de uma magia: em volta de (x, y) ou, para ``front``, a partir dele na direcao ``lado``."""
    onde, linhas, buraco, _ = area
    if onde == 'front':
        if lado not in LADO:
            return []
        fx, fy = LADO[lado]
        return [[x + fx * d + fy * a, y + fy * d + fx * a] for d, n in enumerate(linhas) for a in range(-(n // 2), n // 2 + 1) if n]
    def bola(ls):
        return {(x + a, y + i - len(ls) // 2) for i, n in enumerate(ls) for a in range(-(n // 2), n // 2 + 1)}
    return [list(p) for p in sorted(bola(linhas) - (bola(buraco) if buraco else set()))]


def minimapa(pasta, z, x0, y0, x1, y1):
    """Atrito (0 = parede) e o que ja foi explorado, dos arquivos do minimapa do cliente. None se nenhum arquivo cobre o lugar."""
    from PIL import Image
    at, ex, achou = np.zeros((y1 - y0, x1 - x0), np.uint8), np.zeros((y1 - y0, x1 - x0), bool), False
    for by in range(y0 // 256 * 256, y1, 256):
        for bx in range(x0 // 256 * 256, x1, 256):
            a = pathlib.Path(pasta, f'Minimap_WaypointCost_{bx}_{by}_{z}.png')
            if not a.exists():
                continue
            r, g, b = np.moveaxis(np.asarray(Image.open(a).convert('RGB')), 2, 0)
            achou, parede, fora = True, (r == 255) & (g == 255) & (b == 0), (r == 255) & (g == 0) & (b == 255)
            d = np.s_[max(y0, by) - y0:min(y1, by + 256) - y0, max(x0, bx) - x0:min(x1, bx + 256) - x0]
            o = np.s_[max(y0, by) - by:min(y1, by + 256) - by, max(x0, bx) - bx:min(x1, bx + 256) - bx]
            at[d], ex[d] = np.where(parede | fora, 0, r)[o], ~fora[o]
    return (at, ex) if achou else None


# ---------------------------------------------------------------- lugares
def lugares(T):
    """Numero do lugar de cada imagem: um andar de uma regiao, ou um trecho em que a posicao no mapa nao foi lida. -1 = descartada."""
    lugar, info = np.full(len(T), -1), []
    x, y, z, s = (T[c].to_numpy(float) for c in ('x', 'y', 'z', 'segment'))
    mapa = ~np.isnan(z)
    for a in np.unique(z[mapa]):
        qual = np.flatnonzero(mapa & (z == a))
        casa = collections.defaultdict(list)
        for i in qual:
            casa[int(x[i]) // 48, int(y[i]) // 48].append(i)
        while casa:                                                   # casas de 48 tiles que se tocam sao a mesma regiao
            fila, junto = [next(iter(casa))], []
            while fila:
                c = fila.pop()
                if c in casa:
                    junto += casa.pop(c)
                    fila += [(c[0] + i, c[1] + j) for i in (-1, 0, 1) for j in (-1, 0, 1)]
            if len(junto) >= MINIMO:
                lugar[junto] = len(info)
                info.append({'z': int(a)})
    for a in np.unique(s[~mapa & ~np.isnan(s)]):
        qual = np.flatnonzero(~mapa & (s == a))
        if len(qual) >= MINIMO:
            lugar[qual] = len(info)
            info.append({'z': None, 'trecho': int(a)})
    return lugar, info


def b64(a):
    return base64.b64encode(zlib.compress(np.ascontiguousarray(a).tobytes(), 9)).decode()


def cor_de(i, base=ESPECIES):
    if i < len(base):
        return base[i]
    r, g, b = colorsys.hls_to_rgb(i * .618 % 1, .4, .55)
    return '#%02x%02x%02x' % (int(r * 255), int(g * 255), int(b * 255))


def entidades(G, N, P):
    """Um numero para cada jogador da party; estranhos, invocacoes e monstros sao contados por especie, sem identidade."""
    lista, idx, nome = [], {}, {}
    vistos = collections.Counter(P.entity.tolist())
    if G is not None and len(G):
        pt = G.party.fillna(False).astype(bool)
        if not pt.any():
            pt = G.role.notna()
        if not pt.any():
            pt = G.entity.isin([e for e, _ in vistos.most_common() if e in set(G.entity)][:5])
        for p in G[pt | G.own_source.notna()].itertuples():
            papel, cor = PAPEL.get(p.role, (None, SEM_PAPEL[len(idx) % len(SEM_PAPEL)]))
            iguais = sum(e.get('papel') == papel for e in lista) if papel else 0
            for _ in range(iguais):                                   # dois do mesmo papel: tom mais claro
                cor = '#' + ''.join('%02x' % (int(cor[i:i + 2], 16) + (255 - int(cor[i:i + 2], 16)) * 2 // 5) for i in (1, 3, 5))
            idx[p.entity], nome[p.entity] = len(lista), str(p.person)
            lista.append({'id': str(p.person), 'nome': str(p.person), 'tipo': 'jogador', 'cor': cor, 'papel': papel})
    grupo, quem = {}, {}
    tipo, especie = dict(zip(N.entity, N.kind)), dict(zip(N.entity, N.species))
    def chave(e):
        t, s = tipo.get(e), especie.get(e)
        s = s if isinstance(s, str) and s else None
        return {'person': ('outro', 'Outro jogador'), 'npc': ('outro', s or 'NPC'), 'summon': ('monstro', f'{s or "criatura"} (invocação)'),
                'monster': ('monstro', s or 'Monstro (espécie não lida)')}.get(t, ('monstro', 'Criatura não identificada'))
    conta = collections.Counter()
    for e, n in vistos.items():
        if e not in idx:
            quem[e] = chave(e)
            conta[quem[e]] += n
    n = 0
    for c, _ in conta.most_common():
        grupo[c] = len(lista)
        neutro = c[0] == 'outro' or 'não' in c[1]
        lista.append({'id': c[0] + ':' + c[1], 'nome': c[1], 'tipo': c[0], 'cor': '#7d8794' if neutro else cor_de(n)})
        n += not neutro
    return lista, idx, nome, {e: grupo[c] for e, c in quem.items()}


# ---------------------------------------------------------------- replay
def montar(pasta, fonte=None, hz=5, mapa='auto', titulo=None, anotacoes=None):
    F, P, V, E, C, G, N = (tabela(pasta, n) for n in ('frames', 'positions', 'vitals', 'events', 'counters', 'people', 'entities'))
    if F is None or not len(F) or P is None or not len(P):
        raise SystemExit(f'{pasta}: esta hunt nao tem imagens da tela, nao da para tocar em 2D.')
    F = F[F.x.notna() & F.y.notna()].sort_values('t_ms', kind='stable')
    fonte = fonte or int(F.source.value_counts().index[0])
    T = F[F.source == fonte]
    T = T[~(T.t_ms // (1000 / hz)).duplicated()]
    lugar, info = lugares(T)
    T, lugar = T[lugar >= 0], lugar[lugar >= 0]
    if not len(T):
        raise SystemExit(f'{pasta}: nenhum lugar foi lido por tempo suficiente.')
    hz = round(1000 / float(np.median(np.diff(T.t_ms))), 1) if len(T) > 1 else hz
    lista, idx, nome, grupo = entidades(G, N, P)
    dono = next((nome[p.entity] for p in G.itertuples() if p.own_source == fonte and p.entity in nome), None) if G is not None else None
    P = P[P.x.notna() & P.y.notna()]
    qf = F.set_index('frame')
    P = P.assign(pz=P.frame.map(qf.z), ps=P.frame.map(qf.segment), px=P.frame.map(qf.x)); P = P[P.px.notna()]
    if mapa == 'auto':
        mapa = pasta_do_cliente()
    mapas = []
    for i, m in enumerate(info):
        t = T[lugar == i]
        x0, y0, x1, y1 = int(t.x.min()) - MARGEM[0], int(t.y.min()) - MARGEM[1], int(t.x.max()) + MARGEM[0] + 1, int(t.y.max()) + MARGEM[1] + 1
        w, h = x1 - x0, y1 - y0
        q = P[(P.pz == m['z']) if m['z'] is not None else (P.pz.isna() & (P.ps == m['trecho']))]
        q = q[q.x.between(x0, x1 - 1) & q.y.between(y0, y1 - 1)]
        pisado = np.zeros((h, w), bool)
        pisado[q.y.astype(int) - y0, q.x.astype(int) - x0] = True
        pisado[t.y.astype(int) - y0, t.x.astype(int) - x0] = True
        mm = minimapa(mapa, m['z'], x0, y0, x1, y1) if mapa and m['z'] is not None else None
        at, ex = mm or (np.zeros((h, w), np.uint8), np.zeros((h, w), bool))
        falta = pisado & ~ex                                           # o cliente nao explorou, mas alguem pisou ali
        at, ex = np.where(falta, 150, at).astype(np.uint8), ex | falta
        mapas.append({'x0': x0, 'y0': y0, 'w': w, 'h': h, **m, 'paredes': mm is not None, 'atrito': b64(at), 'explorado': b64(np.packbits(ex)), '_chao': at > 0})
    por = {s: dict(agrupar(g)) for s, g in P.groupby('source')}
    outras = {s: tuple(g[c].to_numpy() for c in ('t_ms', 'frame', 'z')) for s, g in F[F.source != fonte].groupby('source')}
    vida = series(V, 'hp_pct', idx, nome) if V is not None else {}
    def lida(n, t):
        a, b = vida.get(n, ((), ()))
        k = int(np.searchsorted(a, t, 'right')) - 1
        return round(float(b[k]), 1) if k >= 0 and t - a[k] < 3000 else None
    Q, onde = [], []
    for t, fr, ox, oy, i in zip(*(T[c].to_numpy() for c in ('t_ms', 'frame', 'x', 'y')), lugar):
        m, it, gente = mapas[i], [], {}
        for s in (fonte, *outras):
            if s != fonte:
                tt, ff, zz = outras[s]
                k = int(np.searchsorted(tt, t))
                k = min((j for j in (k - 1, k) if 0 <= j < len(tt)), key=lambda j: abs(tt[j] - t), default=None)
                if k is None or abs(tt[k] - t) > 400 or m['z'] is None or zz[k] != m['z']:
                    continue
                fr = ff[k]
            for e, x, y, v in por.get(s, {}).get(fr, ()):
                a, b = int(x) - m['x0'], int(y) - m['y0']
                if not (0 <= a < m['w'] and 0 <= b < m['h']):
                    continue
                v = None if v != v else round(max(0., min(100., v)), 1)
                if e in idx:
                    if e not in gente:
                        gente[e] = a, b
                        u = lida(nome[e], t)
                        it.append([idx[e], a, b, v if u is None else u])
                elif s == fonte or abs(x - ox) > VISTA[0] or abs(y - oy) > VISTA[1]:
                    it.append([grupo[e], a, b, v])
        q = {'t': round(t / 1000, 2), 'e': it}
        if i:
            q['m'] = int(i)
        Q.append(q); onde.append(gente)
    tq = T.t_ms.to_numpy()
    if E is not None and len(E):
        efeitos(E, Q, onde, tq, lugar, mapas, fonte, 2 / hz)
    paineis(Q, tq, vida, lida, series(C[(C.panel == 'party_hunt') & (C.name == 'damage')], 'value', idx, nome) if C is not None and len(C) else {})
    marcas = [{'t': Q[k]['t'], 'texto': nome_do_lugar(info[lugar[k]])} for k in np.flatnonzero(np.diff(lugar)) + 1]
    for m in mapas:
        del m['_chao']
    j = pathlib.Path(pasta, 'hunt.json')
    lugar_escrito = (json.loads(j.read_text(encoding='utf8')).get('place') if j.exists() else None) or 'Hunt'
    vistas = [next((nome[p.entity] for p in G.itertuples() if p.own_source == s and p.entity in nome), f'{s}') for s in (fonte, *outras)] if G is not None else []
    return {'versao': 2, 'titulo': titulo or f'{lugar_escrito} ({pathlib.Path(pasta).resolve().name})', 'hz': int(hz) if hz == int(hz) else hz,
            'fontes': {'dono': dono, 'vistas': ['tela de ' + v for v in vistas]}, 'mapas': mapas, 'entidades': lista, 'quadros': Q, 'marcas': marcas,
            'anotacoes': anotacoes or []}


def nome_do_lugar(m):
    return f"andar {m['z']}" if m['z'] is not None else 'fora do mapa lido'


def agrupar(g):
    g = g.sort_values('frame', kind='stable')
    f = g.frame.to_numpy()
    v = list(zip(g.entity.tolist(), g.x.tolist(), g.y.tolist(), g.hp_pct.tolist()))
    c = np.flatnonzero(np.r_[True, f[1:] != f[:-1]]) if len(f) else []
    return [(f[a], v[a:b]) for a, b in zip(c, [*c[1:], len(v)])]


def series(t, coluna, idx, nome):
    r = {}
    t = t[t[coluna].notna() & t.entity.isin(list(idx))].sort_values('t_ms', kind='stable')
    for e, g in t.groupby('entity'):
        if coluna == 'value':
            g = g[g.source == g.source.iloc[0]]                       # duas telas mostram o mesmo painel
        r[nome[e]] = g.t_ms.to_numpy(), g[coluna].to_numpy(float)
    return r


def efeitos(E, Q, onde, tq, lugar, mapas, fonte, curto):
    areas = ler_areas()
    def quadro(t):
        k = int(np.searchsorted(tq, t))
        k = min((j for j in (k - 1, k) if 0 <= j < len(tq)), key=lambda j: abs(tq[j] - t))
        return k if abs(tq[k] - t) < 1500 else None
    ditas = E[(E.kind == 'cast') & E.actor.notna() & E.name.notna()]
    if (ditas.source == fonte).any():
        ditas = ditas[ditas.source == fonte]
    feito = {}
    for c in E[(E.kind == 'result') & E.actor.notna()].itertuples():
        try:
            d = json.loads(c.detail) if isinstance(c.detail, str) else {}
        except ValueError:
            d = {}
        feito[int(c.actor), c.name, int(c.t_ms)] = d.get('dir'), c.target
    for c in ditas.itertuples():
        k = quadro(c.t_ms)
        p = None if k is None else onde[k].get(int(c.actor))
        if p is None:
            continue
        fx, m = Q[k].setdefault('fx', []), mapas[lugar[k]]
        junto = next((f for f in fx if f['tipo'] == 'texto' and f['de'] == p), None)
        if not junto:
            fx.append({'tipo': 'texto', 'de': p, 'texto': c.name, 'cor': 'texto', 'dur': max(.5, min(1, curto))})
        elif c.name not in junto['texto']:
            junto['texto'] += ' + ' + c.name
        lado, alvo = feito.get((int(c.actor), c.name, int(c.t_ms)), (None, None))
        a = None if c.target != c.target else onde[k].get(int(c.target))
        if a and a != p:
            fx.append({'tipo': 'linha', 'de': p, 'para': a, 'cor': 'cura', 'dur': .6})
        area = areas.get(c.name)
        if area and area[0] != 'target':                               # o tile do alvo nem sempre e conhecido: sem ele, sem area
            s = [q for q in tiles(area, *p, lado) if 0 <= q[0] < m['w'] and 0 <= q[1] < m['h'] and m['_chao'][q[1], q[0]]]
            if s:
                fx.append({'tipo': 'area', 'cor': area[3], 'dur': .7, 'sqm': s})


def paineis(Q, tq, vida, lida, dano):
    ultimo = -1e9
    for q, t in zip(Q, tq):
        if t - ultimo < 1000:
            continue
        ultimo, p = t, {'vida': {n: v for n in vida if (v := lida(n, t)) is not None}}
        d = {}
        for n, (a, b) in dano.items():
            j = int(np.searchsorted(a, t, 'right')) - 1
            i = min(int(np.searchsorted(a, t - 10500)), j - 1)         # 10 s, ou as duas leituras mais novas
            if 0 <= i < j and t - a[j] < 20000 and a[j] - a[i] < 30000 and b[j] >= b[i]:
                d[n] = round(1000 * (b[j] - b[i]) / (a[j] - a[i]))
        if d:
            p['dps'] = d
        q['p'] = p
