"""Uma hunt inventada: dois andares, um trecho sem posicao no mapa, um papel nao lido, um estranho e uma especie desconhecida."""
import base64
import json
import pathlib
import re
import shutil
import subprocess
import zlib

import numpy as np
import pandas as pd
import pytest

from hunt2d import __main__, replay

PAGINA = pathlib.Path(replay.__file__).with_name('pagina.html').read_text(encoding='utf8')


@pytest.fixture
def hunt(tmp_path):
    F, P, frame = [], [], 0
    for k in range(60):
        z, x, y, seg, lugar = (8, 1000 + k % 10, 2000, 0, 'map') if k < 25 else (9, 1000 + k % 10, 2001, 1, 'map') if k < 45 else (None, k - 45, 0, 2, 'local')
        frame += 1
        F.append(dict(frame=frame, source=1, t_ms=k * 500, x=x, y=y, z=z, place=lugar, segment=seg))
        for e, dx, hp in ((1, 0, 100), (2, 1, 50), (3, 2, None), (1000, -1, 30), (1001, -2, 80), (1002, 3, None)):
            P.append(dict(frame=frame, source=1, t_ms=k * 500, entity=e, x=x + dx, y=y, z=z, hp_pct=hp))
    F.append(dict(frame=frame + 1, source=1, t_ms=30000, x=5000, y=5000, z=8, place='map', segment=3))        # leitura errada: sozinha, longe
    pd.DataFrame(F).to_csv(tmp_path / 'frames.csv', index=False)
    pd.DataFrame(P).to_csv(tmp_path / 'positions.csv', index=False)
    pd.DataFrame([dict(entity=1, person='druid-1', role='druid', party=1, own_source=1), dict(entity=2, person='player-2', role=None, party=1, own_source=None),
                  dict(entity=3, person='player-3', role=None, party=0, own_source=None)]).to_csv(tmp_path / 'people.csv', index=False)
    pd.DataFrame([dict(entity=1, kind='person', species=None), dict(entity=2, kind='person', species=None), dict(entity=3, kind='person', species=None),
                  dict(entity=1000, kind='monster', species='Rat'), dict(entity=1001, kind='monster', species=None),
                  dict(entity=1002, kind='unknown', species=None)]).to_csv(tmp_path / 'entities.csv', index=False)
    pd.DataFrame([dict(kind='cast', t_ms=5000, source=1, actor=1, name='exura sio', target=2, detail='{}'),
                  dict(kind='cast', t_ms=6000, source=1, actor=1, name='exevo tera hur', target=None, detail='{}'),
                  dict(kind='result', t_ms=6000, source=1, actor=1, name='exevo tera hur', target=None, detail='{"dir": "E"}'),
                  dict(kind='cast', t_ms=7000, source=1, actor=1, name='exura gran mas res', target=None, detail='{}')]).to_csv(tmp_path / 'events.csv', index=False)
    return tmp_path


def mapa(m, qual):
    b = np.frombuffer(zlib.decompress(base64.b64decode(m[qual])), np.uint8)
    return (np.unpackbits(b)[:m['w'] * m['h']] if qual == 'explorado' else b).reshape(m['h'], m['w'])


def test_andares_e_trechos(hunt):
    r = replay.montar(hunt, mapa=None)
    assert [m['z'] for m in r['mapas']] == [8, 9, None]
    assert [q.get('m', 0) for q in r['quadros']] == [0] * 25 + [1] * 20 + [2] * 15            # a leitura sozinha longe saiu
    assert [m['texto'] for m in r['marcas']] == ['andar 9', 'fora do mapa lido']
    for q in r['quadros']:
        m = r['mapas'][q.get('m', 0)]
        assert all(0 <= x < m['w'] and 0 <= y < m['h'] for _, x, y, _ in q['e'])


def test_quem_aparece_sai_das_tabelas(hunt):
    r = replay.montar(hunt, mapa=None)
    e = {i['nome']: (i['tipo'], i.get('papel')) for i in r['entidades']}
    assert e == {'druid-1': ('jogador', 'ED'), 'player-2': ('jogador', None), 'Outro jogador': ('outro', None), 'Rat': ('monstro', None),
                 'Monstro (espécie não lida)': ('monstro', None), 'Criatura não identificada': ('monstro', None)}
    assert r['fontes']['dono'] == 'druid-1'


def test_magias(hunt):
    r = replay.montar(hunt, mapa=None)
    fx = {f['texto']: q['fx'] for q in r['quadros'] for f in q.get('fx', ()) if f['tipo'] == 'texto'}
    assert [f['tipo'] for f in fx['exura sio']] == ['texto', 'linha']
    onda = next(f for f in fx['exevo tera hur'] if f['tipo'] == 'area')
    x, y = onda and fx['exevo tera hur'][0]['de']
    assert all(a > x for a, _ in onda['sqm']) and onda['cor'] == 'terra'
    assert next(f for f in fx['exura gran mas res'] if f['tipo'] == 'area')['cor'] == 'massa'


def test_formas():
    a = replay.ler_areas()
    assert len(replay.tiles(a['exevo mas san'], 0, 0)) == 37 and len(replay.tiles(a['exori'], 5, 5)) == 9
    assert sorted(replay.tiles(a['exevo vis lux'], 0, 0, 'N')) == [[0, -d] for d in range(5, 0, -1)]
    assert replay.tiles(a['exevo vis lux'], 0, 0) == []                                        # sem a direcao, nada e desenhado


def test_minimapa_do_cliente(hunt, tmp_path):
    from PIL import Image
    pasta = tmp_path / 'minimap'; pasta.mkdir()
    a = np.zeros((256, 256, 3), np.uint8); a[:] = 150                                          # chao
    x0, y0 = 1000 // 256 * 256, 2000 // 256 * 256
    a[1999 - y0, :] = 255, 255, 0                                                              # parede
    a[2003 - y0, :] = 255, 0, 255                                                              # nao explorado
    Image.fromarray(a).save(pasta / f'Minimap_WaypointCost_{x0}_{y0}_8.png')
    m = replay.montar(hunt, mapa=str(pasta))['mapas']
    at, ex = mapa(m[0], 'atrito'), mapa(m[0], 'explorado')
    x, y = 1000 - m[0]['x0'], 2000 - m[0]['y0']
    assert (at[y, x], at[y - 1, x], ex[y + 3, x]) == (150, 0, 0)
    assert m[0]['paredes'] and not m[1]['paredes'] and mapa(m[1], 'explorado').any()           # andar sem arquivo: chao onde alguem foi visto


def test_pagina_inteira(hunt, tmp_path):
    notas = {'anotacoes': [{'texto': 'box </script>', 'x': 1003, 'y': 2000, 'z': 8}]}
    (tmp_path / 'n.json').write_text(json.dumps(notas), encoding='utf8')
    __main__.main([str(hunt), '-o', str(tmp_path / 'h.html'), '--anotacoes', str(tmp_path / 'n.json'), '--sem-minimapa', '--json', str(tmp_path / 'r.json')])
    s = (tmp_path / 'h.html').read_text(encoding='utf8')
    assert s.count('</script>') == 1 and json.loads((tmp_path / 'r.json').read_text(encoding='utf8'))['anotacoes'] == notas['anotacoes']


def test_sem_tela(tmp_path):
    pd.DataFrame(columns=['frame', 'source', 't_ms', 'x', 'y', 'z', 'segment']).to_csv(tmp_path / 'frames.csv', index=False)
    with pytest.raises(SystemExit, match='nao tem imagens'):
        replay.montar(tmp_path, mapa=None)


def test_pagina_sem_nomes_nem_enderecos():
    assert not re.search(r'https?://|<link|@import', PAGINA)
    nomes = re.findall(r"nome: '([^']+)'", PAGINA)
    assert nomes and all(re.fullmatch(r'(paladin|knight|druid|sorcerer|monk)-\d|Monstro [A-C]', n) for n in nomes)


@pytest.mark.skipif(not shutil.which('node'), reason='sem node')
def test_script_da_pagina(tmp_path):
    (tmp_path / 'p.js').write_text(re.search(r'<script>(.*)</script>', PAGINA, re.S)[1], encoding='utf8')
    assert subprocess.run(['node', '--check', str(tmp_path / 'p.js')]).returncode == 0
