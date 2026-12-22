# Cora

**Um osciloscópio de ECG com IA numa LinkIt Smart 7688.**

![Cora rodando na tela da LinkIt](docs/img/demo.gif)

O Cora toca gravações reais de eletrocardiograma numa tela de toque de 3,5" e mostra, batimento por batimento, o que uma rede neural acha de cada um e o que os cardiologistas anotaram. Os pacientes da tela nunca foram vistos no treino, então os acertos e os erros que aparecem são os que a IA teria com gente nova.

Tudo roda na placa, sem PC por perto: a varredura, a fonte, a lupa e a leitura do toque estão num único programa em C, que desenha na tela por bit-bang de GPIO.

> Projeto educacional. Não é dispositivo médico e não serve para diagnóstico.

## A tela

| | |
|---|---|
| ![monitor](docs/img/monitor.png) | ![pausa](docs/img/pausa.png) |
| Paciente 200 correndo. Em cima de cada batimento, a letra da IA; embaixo, a do médico. | Pausado. Um **x** marca onde a IA discordou do médico. |

- **Topo:** paciente, tempo da gravação e frequência cardíaca (média dos últimos 10 batimentos).
- **Traçado:** varredura de 3 s, como num monitor de hospital, sobre quadriculado de papel de ECG.
- **Rodapé:** a classe do batimento que acabou de passar, a confiança da IA, a anotação do médico e o placar do paciente (batimentos, alterados, concordância com o médico).

As cores das letras:

| Letra | Cor | Batimento |
|---|---|---|
| N | verde | normal |
| S | amarelo | supraventricular: extra que nasce no átrio |
| V | vermelho | ventricular: extra que nasce no ventrículo |
| F | roxo | fusão de um normal com um ventricular |

### Lupa

Com a tela pausada, segurar o dedo pula para o próximo batimento alterado e abre a lupa. Ela mostra exatamente a janela de 256 amostras (0,7 s) que a IA recebeu, a resposta dela com a confiança e a do médico.

| | | |
|---|---|---|
| ![acertou](docs/img/lupa-acertou.png) | ![errou s](docs/img/lupa-errou-s.png) | ![errou v](docs/img/lupa-errou-v.png) |
| Ventricular, e a IA acertou. | Supraventricular que a IA chamou de normal. É o erro mais comum dela. | Batimento normal que a IA chamou de ventricular, com 51%. |

## Toque

A película só diz se foi tocada, não onde (detalhes em [Toque](docs/tft-engenharia-reversa.md#toque)). Então a interface é um botão só:

| Gesto | Correndo | Pausado | Lupa aberta |
|---|---|---|---|
| Toque curto | pausa | continua | fecha e continua |
| Segurar ~1 s | próximo paciente | próximo batimento alterado, com lupa | próximo alterado |

Uma bolinha verde no topo acende enquanto o toque está sendo sentido.

## Como funciona

```
 MIT-BIH (PhysioNet)
        │
        ▼
 PC: filtro 0,5–40 Hz, recorte de cada batimento, treino da rede      cora/data.py, cora/train.py
        │
        ▼
 PC: classifica os pacientes de teste e grava um .bin por paciente    cora/export_board.py
        │  (sinal em int8 + batimentos com classe da IA, do médico e confiança)
        ▼
 ssh a 100 KB/s para /tmp da placa                                     cora/deploy_board.py
        │
        ▼
 LinkIt: cora_app desenha a varredura, lê o toque, abre a lupa        board/cora_app.c
```

A classificação ainda é feita no PC e vai junto no arquivo. Rodar a rede na própria placa é a próxima etapa.

### A rede

Cada batimento entra como uma janela de 256 amostras (90 antes do pico R, 166 depois), normalizada, junto com quatro números de ritmo: o intervalo até o batimento anterior e até o seguinte, em segundos e em relação à média dos últimos 10. Esses números importam porque um batimento supraventricular quase sempre tem formato normal e só se denuncia por chegar cedo.

A rede é uma CNN 1D pequena: 4 blocos de convolução com 16 canais, média no tempo, concatenação com os números de ritmo e duas camadas densas. São 16.708 parâmetros. O treino leva 5 minutos em CPU (12 épocas, AdamW, perda ponderada por classe).

### Avaliação

A divisão é a de de Chazal et al. (2004), por paciente: 22 gravações para treino (DS1) e 22 para teste (DS2). Nenhum paciente aparece nos dois lados, e as 4 gravações com marca-passo ficam de fora. Assim o teste mede o que a rede faria com uma pessoa que nunca viu. Dividir os batimentos ao acaso, misturando pacientes, dá números muito mais altos e enganosos.

Resultado em DS2 (49.661 batimentos):

| Classe | Batimentos | Sensibilidade | Valor preditivo positivo |
|---|---|---|---|
| N | 44.218 | 92,2% | 97,1% |
| S | 1.836 | 9,3% | 12,8% |
| V | 3.219 | 92,0% | 51,6% |
| F | 388 | 0,5% | 0,3% |

Normal contra alterado: acurácia 90,6%, sensibilidade 77,7%, especificidade 92,2%.

- Ventriculares ela acha bem.
- Supraventriculares quase não acha: confunde metade deles com ventricular (930 de 1.836).
- Fusão praticamente não reconhece.

Log completo em [docs/resultados](docs/resultados/fase0-baseline.log).

## Hardware

- **LinkIt Smart 7688:** MT7688 (MIPS 24KEc, 580 MHz, sem FPU), 128 MB de RAM, OpenWrt com kernel 3.18.
- **Painel de 3,5":** controlador ST7793, 400x240, barramento paralelo de 8 bits, película resistiva de 4 fios.

Não havia driver de tela no sistema, só um binário fechado que desenhava nela. A pinagem e o protocolo foram descobertos rodando esse binário num emulador e registrando cada acesso aos pinos. O processo, a tabela de pinos e as medições do toque estão em [docs/tft-engenharia-reversa.md](docs/tft-engenharia-reversa.md).

Números do app na placa:

- 22 quadros por segundo;
- carga de CPU em torno de 0,3;
- tela cheia em 38 ms, mas a varredura só redesenha o retângulo que mudou;
- sem ponto flutuante: a placa não tem FPU, então todo o desenho usa inteiros;
- fonte embutida: IBM Plex Mono, rasterizada em 3 tamanhos com 16 níveis de transparência por `tools/make_font.py`.

## Rodar

### No PC

```
pip install -r requirements.txt
python -c "import wfdb; wfdb.dl_database('mitdb', 'data/mitdb')"    # 90 MB
python -m cora.train                                                # treina e avalia (~5 min)
python -m unittest discover -s tests -t .
```

Para ver no navegador, sem placa, rode `python -m cora.viz` e abra http://localhost:8092/. É uma simulação da tela 400x240 com os mesmos dados.

![simulação no navegador](docs/img/navegador.png)

### Na placa

O binário é compilado no PC com Zig, que traz o compilador C e a musl para MIPS:

```
cd board
zig cc -target mipsel-linux-musleabi -mcpu=mips32r2 -msoft-float -static -O2 -s -o cora_app cora_app.c
```

Depois:

```
python -m cora.export_board              # gera board/dados/*.bin (pacientes 200, 232, 233, 213, 100)
python -m cora.deploy_board instalar     # envia para /tmp da placa e liga
python -m cora.deploy_board foto a.png   # salva o que está na tela
python -m cora.deploy_board cmd segura   # simula um gesto (toque, segura, pac 233, vel 2)
```

A placa e a chave SSH vêm de `CORA_HOST` e `CORA_KEY`.

Tudo fica em `/tmp`, nada é gravado na flash. Reiniciar a placa devolve a tela ao programa original.

### Simulador

O mesmo `cora_app.c` compila para Windows ou Linux com `-DSIM`. O GPIO é trocado por um falso e os toques seguem um roteiro. O simulador salva quadros em PPM, e foi assim que a interface foi testada antes de ir para a placa:

```
zig cc -DSIM -O2 -o sim.exe cora_app.c && ./sim.exe --dir dados
```

## Estrutura

```
cora/
  data.py            leitura do MIT-BIH, filtro, recorte dos batimentos, intervalos RR
  model.py           a CNN
  train.py           treino em DS1, teste em DS2
  metrics.py         sensibilidade, VPP, matriz de confusão
  viz.py, viz.html   simulação da tela no navegador
  export_board.py    gera os .bin que a placa lê
  deploy_board.py    envia e controla o app na placa
  tft_stream.py      primeira versão (pixels pela rede); ficou como registro
board/
  cora_app.c         o app da placa
  cora_tft.c         primeiro driver: padrão de teste e servidor de quadros
  font.h             fonte gerada
tools/
  emu.py             emula o binário original no Unicorn e registra o GPIO
  decode2.py         log de GPIO -> comandos do controlador
  render.py          comandos -> imagem
  make_font.py       gera font.h
  fonts/             IBM Plex Mono (OFL)
docs/
  tft-engenharia-reversa.md
  resultados/        log e relatório do treino
  img/               capturas, tiradas da própria placa
tests/
```

## Próximos passos

- Melhorar os supraventriculares, que hoje são o ponto fraco. A ideia é dar mais contexto de ritmo à rede e validar por paciente dentro do DS1, sem olhar o DS2.
- Treinar um modelo com atenção no Colab e destilar uma versão pequena que rode na placa, em C e com aritmética inteira.

## Dados e referências

- Moody GB, Mark RG. *The impact of the MIT-BIH Arrhythmia Database.* IEEE Eng in Med and Biol 20(3):45-50 (2001).
- Goldberger A. et al. *PhysioBank, PhysioToolkit, and PhysioNet.* Circulation 101(23):e215-e220 (2000).
- de Chazal P., O'Dwyer M., Reilly R. B. *Automatic classification of heartbeats using ECG morphology and heartbeat interval features.* IEEE Trans Biomed Eng 51(7):1196-1206 (2004).
- Classes de batimento conforme a norma ANSI/AAMI EC57.

O MIT-BIH é distribuído pelo PhysioNet sob a licença ODC-By e não está incluído no repositório. O segundo comando de [Rodar](#no-pc) baixa os dados.

## Licença

MIT, para o código deste repositório. A fonte da tela (`board/font.h` e `tools/fonts/`) vem da IBM Plex Mono e segue a SIL Open Font License 1.1.
