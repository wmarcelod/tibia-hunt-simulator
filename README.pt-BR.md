# tibia-hunt-simulator

*[Read in English](README.md)*

Toca uma hunt gravada de Tibia em um tabuleiro 2D: o mapa, cada jogador e cada criatura no seu tile, vida, dano por segundo, magias e curas.
Dá para parar em qualquer instante, seguir o jogador, ver o lugar inteiro e escrever anotações no mapa.

![O tabuleiro, com uma hunt inventada](docs/board.png)

Os dados vêm do [tibia-vod-reader](https://github.com/wmarcelod/tibia-vod-reader), que lê um vídeo. Este programa não mexe no jogo, na
memória dele, no mouse nem no teclado, e não tem imagens nem arquivos do jogo.

**Esta primeira versão só reproduz.** O próximo passo é mudar algo na hunt e simular o resultado, no mesmo tabuleiro.

## Instalar

Você precisa do [Python](https://www.python.org/) 3.10 ou mais novo.

```
pip install git+https://github.com/wmarcelod/tibia-hunt-simulator
```

## Usar

```
tibia-vod run minha_hunt.mp4                    # lê o vídeo (tibia-vod-reader)
tibia-vod tables minha_hunt.jsonl               # grava a pasta minha_hunt.tables
hunt2d minha_hunt.tables -o minha_hunt.html     # faz a página; abra no navegador
```

O `hunt2d minha_hunt.jsonl` faz os dois últimos passos juntos quando o tibia-vod-reader está instalado. O `hunt2d --exemplo -o exemplo.html`
faz uma página com uma hunt inventada. A página é um arquivo só e funciona sem internet.

| Opção | O que faz |
|---|---|
| `--titulo TEXTO` | título da página |
| `--anotacoes ARQUIVO` | já abre com anotações salvas antes |
| `--fonte N` | qual tela a câmera segue, quando a hunt tem mais de uma |
| `--minimapa PASTA` | pasta do minimapa de outro cliente |
| `--sem-minimapa` | não usa o minimapa |
| `--json ARQUIVO` | grava também o replay, para o botão que abre arquivos |

## Qualquer lugar, qualquer jogador

Nada no programa depende de um lugar de hunt nem de uma party.

* **Mapa.** As paredes vêm do minimapa que o seu cliente do Tibia guarda no computador. Preto é parede, branco é chão, cinza é não explorado.
  Sem ele, ou onde você não explorou, o chão são só os tiles em que alguém foi visto.
* **Andares e viagens.** Cada andar e cada região distante é um mapa próprio, e o tabuleiro troca junto com o jogador. Trechos do vídeo sem
  posição no mapa são desenhados pelos passos do jogador.
* **Jogadores.** Nomes, papéis e party vêm das tabelas. Quem não teve o papel lido ganha um número e uma cor neutra. Quem está fora da party
  aparece como círculo cinza. Use `tibia-vod tables --anonymous` para mostrar a página a outras pessoas, e olhe antes a lista de criaturas:
  um nome lido errado pode estar nela.
* **Criaturas.** A lista e as cores vêm das espécies das tabelas.

## Anotações

Aperte **Anotar** e escolha um tile: box, escada, lure, porta. A anotação pode ficar no mapa ou aparecer só naquele instante. O navegador
guarda as anotações de cada hunt. **Salvar anotações** grava um arquivo que você pode abrir em outra hunt do mesmo lugar, porque elas usam
as coordenadas do mapa do jogo.

```json
{"anotacoes": [{"texto": "box", "x": 32000, "y": 31800, "z": 8}, {"texto": "lure", "x": 32010, "y": 31805, "z": 8, "t": 754.5}]}
```

## Limites

* O tabuleiro mostra o que o vídeo mostrou. Criatura fora da tela, ou que não foi lida, não aparece.
* A área é desenhada nas magias em volta de quem lança, e na frente dele quando a direção foi lida. Área em volta de um alvo ainda não.
* A criatura não tem identidade entre duas imagens, então ela pula de tile em tile. Os jogadores andam de forma contínua.
* Uma posição lida errada põe todos no tile errado naquele instante.

## Licença

MIT. Tibia é marca da CipSoft GmbH. Este projeto não tem ligação com a CipSoft.
