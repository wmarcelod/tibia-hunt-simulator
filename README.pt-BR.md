# tibia-hunt-simulator

*[Read in English](README.md)*

Reproduz uma hunt gravada de Tibia em um tabuleiro 2D: mapa, jogadores e criaturas nas suas casas, vida, dano por segundo, magias e curas.
Também simula a hunt com mudanças e lista as que dão mais mortes por hora.

![O tabuleiro, com uma hunt inventada](docs/board.png)

A entrada é a saída do [tibia-vod-reader](https://github.com/wmarcelod/tibia-vod-reader), que lê um vídeo. Não interage com o jogo e não
inclui arquivos dele.

## Instalação

Requer [Python](https://www.python.org/) 3.10 ou mais novo.

```
pip install git+https://github.com/wmarcelod/tibia-hunt-simulator
```

## Tabuleiro

```
tibia-vod run minha_hunt.mp4                    # lê o vídeo (tibia-vod-reader)
tibia-vod tables minha_hunt.jsonl               # grava a pasta minha_hunt.tables
hunt2d minha_hunt.tables -o minha_hunt.html     # gera a página
```

Com o tibia-vod-reader instalado, `hunt2d minha_hunt.jsonl` faz os dois últimos passos. `hunt2d --exemplo -o exemplo.html` usa uma hunt
inventada. A página é um arquivo só e funciona sem internet.

| Opção | Função |
|---|---|
| `--titulo TEXTO` | título da página |
| `--anotacoes ARQUIVO` | anotações salvas antes |
| `--fonte N` | tela que a câmera segue, quando a hunt tem mais de uma |
| `--minimapa PASTA` | pasta do minimapa de outro cliente |
| `--sem-minimapa` | não usa o minimapa |
| `--json ARQUIVO` | grava também o replay, para o botão que abre arquivos |

- As paredes vêm do minimapa do cliente de Tibia instalado: preto é parede, branco é chão, cinza é não explorado. Sem ele, o chão são só as
  casas em que alguém foi visto.
- Cada andar e cada região distante é um mapa separado. Trechos do vídeo sem posição no mapa são desenhados pelos passos do jogador.
- Jogadores fora da party são círculos cinza. Quem não teve o papel lido recebe um número e uma cor neutra.
- Para mostrar a página a outras pessoas, use `tibia-vod tables --anonymous` e confira a lista de criaturas: um nome de jogador lido errado pode
  estar nela.

### Anotações

Aperte **Anotar** e escolha uma casa. A anotação fica no mapa ou aparece só naquele momento. O navegador guarda as anotações de cada hunt.
**Salvar anotações** grava um arquivo para outras hunts no mesmo lugar, em coordenadas do mapa:

```json
{"anotacoes": [{"texto": "box", "x": 32000, "y": 31800, "z": 8}, {"texto": "lure", "x": 32010, "y": 31805, "z": 8, "t": 754.5}]}
```

## Simulação

```
hunt-sim ideas minha_hunt.tables -o ideias.html
```

Monta um cenário a partir da hunt gravada (mapa, rota, monstros, hábitos de cada jogador), muda um valor por vez e roda cada mudança a partir de
vários começos. A lista pronta tem cerca de 40 mudanças: tempo de reação, mira, número de monstros para usar magia de área, ordem das magias,
distância do líder, quando o líder sai, rota, equipamento. As melhores rodam de novo com outros começos e outros valores para o que o vídeo não
mostra (tempo de respawn e vida dos monstros). Leva alguns minutos.

A página mostra a hunt gravada, a simulada e as melhores mudanças no mesmo tabuleiro. Uma tabela compara os valores da gravada e da simulada.

| Comando | Função |
|---|---|
| `hunt-sim reproduce minha_hunt.tables --from 12:30 --minutes 5` | a hunt gravada e uma simulada |
| `... --set players.druid.follow.distance=3` | o mesmo, com uma mudança |
| `hunt-sim ideas minha_hunt.tables --idea "druid mais perto: players.druid.follow.distance=3"` | testa mudanças suas |
| `hunt-sim from-reading minha_hunt.tables --fit` | grava um arquivo de cenário para editar |
| `hunt-sim check minha_hunt.tables` | compara a simulação com a hunt gravada |
| `hunt-sim gui` | janela para tudo isso, menos o `ideas` |

Documentação (em inglês): [valores do cenário](docs/motor/SCENARIOS.md), [cenário a partir de um vídeo](docs/motor/FROM-VIDEO.md),
[exemplos](docs/motor/EXPERIMENTS.md), [fontes dos dados](docs/motor/DATA.md), [validação](docs/motor/VALIDATION.md).

## Limites

- A simulação é uma estimativa. 19 de 39 valores batem com hunts gravadas ([validação](docs/motor/VALIDATION.md)). Quando os valores da gravada e
  da simulada ficam longe na sua hunt, a lista não é confiável.
- A medida é mortes por hora, não experiência nem lucro.
- A vida simulada cai demais. Menor vida, mortes de jogador e poções não são confiáveis.
- Criatura fora da tela, ou que não foi lida, não aparece no tabuleiro.
- A área é desenhada nas magias em volta de quem lança e, quando a direção foi lida, na frente. Área em volta de um alvo não é desenhada.
- As criaturas não têm identidade entre duas imagens, então pulam de casa em casa.
- Uma posição lida errada põe todos na casa errada naquele momento.

## Licença

[MIT](LICENSE). Tibia é marca registrada da CipSoft GmbH. Este projeto não tem ligação com a CipSoft.
