<p align="center">
  <img src="docs/img/banner.svg" alt="Cora: osciloscópio de ECG com IA numa LinkIt Smart 7688" width="100%">
</p>

<p align="center">
  <a href="#a-tela">A tela</a> ·
  <a href="#como-funciona">Como funciona</a> ·
  <a href="#quanto-a-ia-acerta">Quanto a IA acerta</a> ·
  <a href="#hardware">Hardware</a> ·
  <a href="#rodar">Rodar</a>
</p>

<p align="center">
  <img src="docs/img/demo.gif" alt="o app rodando na tela da LinkIt" width="640">
  <br>
  <sub>Gravado na própria placa: cada quadro é o framebuffer do app, salvo pela LinkIt.</sub>
</p>

O Cora toca gravações reais de eletrocardiograma numa tela de toque de 3,5". Em cada batimento, ele mostra o que uma rede neural respondeu e o que os cardiologistas anotaram. Os pacientes da tela ficaram fora do treino, então os acertos e erros que aparecem são os que a rede teria com gente nova.

Tudo roda na placa, sem PC por perto. A varredura, a fonte, a lupa e a leitura do toque estão num único programa em C, que desenha na tela acionando os pinos de GPIO diretamente.

> [!WARNING]
> Projeto educacional. Não é dispositivo médico e não serve para diagnóstico.

<br>

## A tela

<table>
  <tr>
    <td width="50%"><img src="docs/img/monitor.png" alt="monitor"></td>
    <td width="50%"><img src="docs/img/pausa.png" alt="pausa"></td>
  </tr>
  <tr>
    <td><b>Correndo.</b> Em cima de cada batimento, a letra da IA. Embaixo, a do médico.</td>
    <td><b>Pausado.</b> Um <b>x</b> marca onde a IA discordou do médico.</td>
  </tr>
</table>

| Área | O que mostra |
|---|---|
| Topo | paciente, tempo da gravação, frequência cardíaca (média dos últimos 10 batimentos) |
| Traçado | varredura de 3 s sobre quadriculado de papel de ECG, como num monitor de hospital |
| Rodapé | classe do último batimento, confiança da IA, anotação do médico e placar do paciente |

| Letra | Cor | Batimento |
|:---:|---|---|
| **N** | verde | normal |
| **S** | amarelo | supraventricular: batimento extra que nasce no átrio |
| **V** | vermelho | ventricular: batimento extra que nasce no ventrículo |
| **F** | roxo | fusão de um normal com um ventricular |

### Lupa

Pausado, segure o dedo: a tela pula para o próximo batimento alterado e abre a lupa. Ela mostra a janela de 0,7 s que a IA analisou, a resposta dela com a confiança e a anotação do médico.

<table>
  <tr>
    <td width="33%"><img src="docs/img/lupa-acertou.png" alt="IA acertou"></td>
    <td width="33%"><img src="docs/img/lupa-errou-s.png" alt="IA errou um supraventricular"></td>
    <td width="33%"><img src="docs/img/lupa-errou-v.png" alt="IA viu ventricular onde era normal"></td>
  </tr>
  <tr>
    <td>Ventricular. A IA acertou.</td>
    <td>Supraventricular que a IA chamou de normal. É o erro mais comum dela.</td>
    <td>Normal que a IA chamou de ventricular, com só 51% de confiança.</td>
  </tr>
</table>

### Toque

A película só diz <i>se</i> foi tocada, não <i>onde</i>. Então a interface funciona como um botão só:

| Gesto | Correndo | Pausado | Lupa aberta |
|---|---|---|---|
| toque curto | pausa | continua | fecha e continua |
| segurar ~1 s | próximo paciente | próximo alterado, com lupa | próximo alterado |

Uma bolinha verde acende no topo enquanto o app sente o toque.

<br>

## Como funciona

<p align="center">
  <img src="docs/img/fluxo.svg" alt="do MIT-BIH até a tela da LinkIt" width="100%">
</p>

A classificação ainda é feita no PC e vai junto no arquivo de cada paciente. Rodar a rede na própria placa é a próxima etapa.

<details>
<summary><b>A rede, em detalhe</b></summary>
<br>

Cada batimento entra como uma janela de 256 amostras: 90 antes do pico R e 166 depois, normalizadas. Junto vão quatro números de ritmo:
- o intervalo até o batimento anterior e até o seguinte, em segundos;
- os mesmos dois intervalos, divididos pela média dos últimos 10.

Esses números importam porque um batimento supraventricular quase sempre tem formato normal. O que o denuncia é chegar cedo.

A rede é uma CNN 1D com 16.708 parâmetros. Ela tem 4 blocos de convolução de 16 canais, uma média no tempo, a junção com os números de ritmo e duas camadas densas. O treino leva 5 minutos em CPU: 12 épocas, AdamW e perda ponderada por classe.

Código: [`cora/data.py`](cora/data.py), [`cora/model.py`](cora/model.py), [`cora/train.py`](cora/train.py).

</details>

<details>
<summary><b>O formato do arquivo que vai para a placa</b></summary>
<br>

```
"CORA1" | paciente u16 | fs u16 | amostras u32 | batimentos u32
sinal:       int8 por amostra (mV × 60, já filtrado)
batimentos:  t u32 | classe da IA u8 | classe do médico u8 | confiança 0..100 u8 | 0 u8
```

São uns 650 KB por paciente. Gerado por [`cora/export_board.py`](cora/export_board.py).

</details>

<br>

## Quanto a IA acerta

A avaliação segue a divisão por paciente de de Chazal et al. (2004):
- 22 gravações para treino e outras 22 para teste;
- nenhum paciente aparece nos dois lados;
- as 4 gravações com marca-passo ficam de fora.

Sortear batimentos misturando pacientes daria números bem mais altos e enganosos.

Resultado nos 49.661 batimentos de teste:

| Classe | Batimentos | Sensibilidade | Valor preditivo positivo |
|---|--:|--:|--:|
| N | 44.218 | 92,2% | 97,1% |
| S | 1.836 | **9,3%** | 12,8% |
| V | 3.219 | **92,0%** | 51,6% |
| F | 388 | 0,5% | 0,3% |

Normal contra alterado: acurácia de 90,6%, sensibilidade de 77,7% e especificidade de 92,2%.

Ela acha bem os ventriculares. Já os supraventriculares quase não acha: confunde metade deles com ventricular (930 de 1.836). A fusão ela praticamente não reconhece. Melhorar os supraventriculares é o próximo trabalho.

Log completo: [`docs/resultados/fase0-baseline.log`](docs/resultados/fase0-baseline.log).

<br>

## Hardware

| | |
|---|---|
| Placa | LinkIt Smart 7688: MT7688, MIPS 24KEc a 580 MHz, sem FPU, 128 MB de RAM, OpenWrt com kernel 3.18 |
| Tela | 3,5", controlador ST7793, 400×240, barramento paralelo de 8 bits |
| Toque | película resistiva de 4 fios, nos mesmos pinos da tela |

O sistema não tinha driver de tela, só um binário fechado que desenhava nela. Para descobrir a pinagem e o protocolo, rodei esse binário num emulador no PC e registrei cada acesso aos pinos. A partir do log, reconstruí a imagem que ele desenhava e escrevi um driver próprio.

O toque também deu trabalho. O sinal da película é intermitente: mesmo com o dedo parado, só parte das leituras pega o toque. O app lê três vezes por quadro e só considera o dedo solto depois de 200 ms sem sinal.

O processo inteiro, com a tabela de pinos e as medições do toque, está em **[docs/tft-engenharia-reversa.md](docs/tft-engenharia-reversa.md)**.

| No app da placa | |
|---|---|
| quadros por segundo | 22 |
| carga de CPU | ~0,3 |
| tela cheia | 38 ms (a varredura redesenha só o retângulo que mudou) |
| matemática | só inteiros |
| fonte | IBM Plex Mono em 3 tamanhos, com 16 níveis de transparência |

<br>

## Rodar

<details open>
<summary><b>No PC</b></summary>
<br>

```bash
pip install -r requirements.txt
python -c "import wfdb; wfdb.dl_database('mitdb', 'data/mitdb')"    # 90 MB
python -m cora.train                                                # treina e avalia, ~5 min
python -m unittest discover -s tests -t .
```

Sem placa, dá para ver no navegador: `python -m cora.viz` abre uma simulação da tela em http://localhost:8092/.

<img src="docs/img/navegador.png" alt="simulação no navegador" width="560">

</details>

<details>
<summary><b>Na placa</b></summary>
<br>

O binário é compilado no PC com [Zig](https://ziglang.org), que já traz um compilador C e a biblioteca musl para MIPS:

```bash
cd board
zig cc -target mipsel-linux-musleabi -mcpu=mips32r2 -msoft-float -static -O2 -s -o cora_app cora_app.c
```

```bash
python -m cora.export_board              # board/dados/*.bin, pacientes 200, 232, 233, 213 e 100
python -m cora.deploy_board instalar     # envia para /tmp da placa e liga
python -m cora.deploy_board foto a.png   # salva o que está na tela
python -m cora.deploy_board cmd segura   # simula um gesto: toque, segura, pac 233, vel 2
```

A placa e a chave SSH vêm das variáveis `CORA_HOST` e `CORA_KEY`. Nada é gravado na flash: reiniciar a placa devolve a tela ao programa original.

</details>

<details>
<summary><b>Simulador</b></summary>
<br>

O mesmo `cora_app.c` compila para Windows ou Linux com `-DSIM`. O GPIO vira de mentira, os toques seguem um roteiro e os quadros são salvos em PPM. Foi assim que a interface foi testada antes de ir para a placa.

```bash
zig cc -DSIM -O2 -o sim.exe cora_app.c && ./sim.exe --dir dados
```

</details>

<details>
<summary><b>Estrutura do repositório</b></summary>
<br>

```
cora/
  data.py            leitura do MIT-BIH, filtro, recorte dos batimentos, intervalos RR
  model.py           a CNN
  train.py           treino em DS1, teste em DS2
  metrics.py         sensibilidade, VPP, matriz de confusão
  viz.py, viz.html   simulação da tela no navegador
  export_board.py    gera os .bin que a placa lê
  deploy_board.py    envia e controla o app na placa
  tft_stream.py      primeira versão, que mandava pixels pela rede (ficou como registro)
board/
  cora_app.c         o app da placa
  cora_tft.c         primeiro driver: padrão de teste e servidor de quadros
  font.h             fonte gerada
tools/
  emu.py             emula o binário original e registra o GPIO
  decode2.py         log de GPIO -> comandos do controlador
  render.py          comandos -> imagem
  make_font.py       gera font.h
  make_diagrams.py   gera o banner e o fluxograma deste README
  fonts/             IBM Plex Mono (OFL)
docs/
  tft-engenharia-reversa.md
  resultados/        log e relatório do treino
  img/               capturas, tiradas da própria placa
tests/
```

</details>

<br>

## Próximos passos

- [ ] Melhorar os supraventriculares, com mais contexto de ritmo e validação por paciente dentro do conjunto de treino.
- [ ] Treinar um modelo com atenção no Colab e destilar uma versão pequena para a placa, em C, só com inteiros.
- [ ] Classificar na própria LinkIt, sem resposta pronta no arquivo.

## Dados e referências

- Moody GB, Mark RG. *The impact of the MIT-BIH Arrhythmia Database.* IEEE Eng in Med and Biol 20(3):45-50, 2001.
- Goldberger A. et al. *PhysioBank, PhysioToolkit, and PhysioNet.* Circulation 101(23):e215-e220, 2000.
- de Chazal P., O'Dwyer M., Reilly R. B. *Automatic classification of heartbeats using ECG morphology and heartbeat interval features.* IEEE Trans Biomed Eng 51(7):1196-1206, 2004.
- Classes de batimento conforme a norma ANSI/AAMI EC57.

O MIT-BIH é distribuído pelo PhysioNet sob a licença ODC-By e não vem neste repositório. O segundo comando de [Rodar](#rodar) baixa os dados.

## Licença

O código está sob licença [MIT](LICENSE). A fonte da tela (`board/font.h` e `tools/fonts/`) vem da IBM Plex Mono e segue a SIL Open Font License 1.1.

<p align="center"><sub>Feito por Erico.</sub></p>
