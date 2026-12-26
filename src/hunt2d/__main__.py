"""Toca em 2D uma hunt lida pelo tibia-vod-reader.

    hunt2d PASTA_DA_HUNT -o hunt.html          pasta feita por "tibia-vod tables"
    hunt2d minha_hunt.jsonl -o hunt.html       saida de "tibia-vod run" (precisa do tibia-vod-reader instalado)
    hunt2d --exemplo -o exemplo.html           uma hunt inventada, para ver a tela
"""
import argparse
import html
import json
import os
import pathlib
import subprocess
import sys
import tempfile

from . import replay


def pagina(rep, saida):
    s = pathlib.Path(__file__).with_name('pagina.html').read_text(encoding='utf8')
    j = json.dumps(rep, ensure_ascii=False, separators=(',', ':'), allow_nan=False).replace('</', '<\\/') if rep else 'null'
    pathlib.Path(saida).write_text(s.replace('{{TITULO}}', html.escape(rep['titulo'] if rep else 'Hunt em 2D'), 1).replace('/*REPLAY*/null', j, 1),
                                   encoding='utf8', newline='\n')


def main(argv=None):
    a = argparse.ArgumentParser(prog='hunt2d', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('hunt', nargs='?', help='pasta com as tabelas da hunt, ou o arquivo .jsonl da leitura')
    a.add_argument('-o', '--saida', default='hunt.html', help='pagina a escrever (padrao: hunt.html)')
    a.add_argument('--titulo', help='titulo da pagina')
    a.add_argument('--anotacoes', metavar='ARQUIVO', help='anotacoes salvas pela pagina, para ja abrir com elas')
    a.add_argument('--fonte', type=int, help='numero da tela que a camera segue (padrao: a que tem mais imagens)')
    a.add_argument('--hz', type=float, default=5, help='quadros por segundo, no maximo (padrao: 5)')
    a.add_argument('--minimapa', default='auto', metavar='PASTA', help='pasta do minimapa do cliente (padrao: a do Tibia instalado)')
    a.add_argument('--sem-minimapa', action='store_const', const=None, dest='minimapa', help='chao so onde alguem foi visto')
    a.add_argument('--json', metavar='ARQUIVO', help='grava tambem o replay, para o botao "Abrir"')
    a.add_argument('--exemplo', action='store_true', help='pagina com uma hunt inventada')
    o = a.parse_args(argv)
    if o.exemplo:
        pagina(None, o.saida)
        return print(o.saida)
    if not o.hunt:
        a.error('diga a pasta da hunt')
    notas = json.loads(pathlib.Path(o.anotacoes).read_text(encoding='utf8'))['anotacoes'] if o.anotacoes else None
    with tempfile.TemporaryDirectory() as tmp:
        pasta = o.hunt
        if os.path.isfile(pasta):
            pasta = os.path.join(tmp, pathlib.Path(o.hunt).name.split('.')[0])
            if subprocess.run([sys.executable, '-m', 'tibia_vod_reader', 'tables', o.hunt, '-o', pasta]).returncode:
                raise SystemExit('Nao deu para fazer as tabelas. Instale o tibia-vod-reader ou use a pasta de "tibia-vod tables".')
        elif not os.path.isdir(pasta):
            raise SystemExit(f'{pasta}: nao existe.')
        r = replay.montar(pasta, o.fonte, o.hz, o.minimapa, o.titulo, notas)
    pagina(r, o.saida)
    if o.json:
        pathlib.Path(o.json).write_text(json.dumps(r, ensure_ascii=False, separators=(',', ':'), allow_nan=False), encoding='utf8')
    print(f"{o.saida}: {len(r['quadros'])} quadros, {r['hz']} por segundo, {len(r['mapas'])} lugares, {len(r['entidades'])} tipos e jogadores, "
          f"{os.path.getsize(o.saida) / 1e6:.1f} MB")


if __name__ == '__main__':
    main()
