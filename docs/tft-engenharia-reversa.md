# Tela ST7793 e toque da LinkIt

A placa veio com um painel de 3,5" (controlador ST7793, 400x240) e um único programa que desenhava nele: `aegis_tft`, um binário MIPS estático, sem símbolos e sem código-fonte. Para escrever uma interface própria foi preciso descobrir como esse programa falava com a tela.

## Método

Em vez de ligar fios e medir, o binário rodou no PC dentro do emulador Unicorn (`tools/emu.py`):

- carrega os segmentos ELF e emula as chamadas de sistema que ele usa (open, mmap, nanosleep, write);
- devolve um `/dev/mem` falso, e todo acesso à faixa dos registradores GPIO do MT7688 vai para um log;
- a instrução `rdhwr $29` do musl, que lê o ponteiro de TLS, é tratada à parte (o Unicorn não a implementa).

`tools/decode2.py` transforma as ~800 mil escritas de GPIO em comandos para o controlador e `tools/render.py` reconstrói a imagem que o programa teria desenhado. A tela de teste reconstruída saiu igual à da placa:

![tela de teste reconstruída a partir do log do emulador](resultados/aegis_tft_teste_reconstruido.png)

O emulador precisa do binário original, que não está no repositório.

## Ligação

| Sinal | Pino |
|---|---|
| D0..D7 (barramento 8 bits, modo 8080) | GPIO12..GPIO19 |
| WR (o dado é lido na subida) | GPIO2 |
| RST | GPIO3 |
| RS (0 = comando, 1 = dado) | GPIO4 |
| CS | GPIO5 |

Registradores GPIO (base 0x10000600): CTRL0 +0x00 (direção), DATA0 +0x20, SET0 +0x30, CLR0 +0x40.

Antes de usar os pinos é preciso tirá-los das funções originais:

```
mt7688_pinmux set spi_s gpio   (e o mesmo para i2s, i2c, pwm1, uart0, pwm0)
```

Com isso a uart0 vira GPIO e o console serial para de funcionar enquanto a tela está em uso. O programa original fazia o mesmo.

## Protocolo

Cada acesso é um registrador de 16 bits seguido de um dado de 16 bits, os dois mandados em dois bytes, o mais alto primeiro. A sequência de inicialização está em `board/cora_tft.c` e é a mesma do original, conferida byte a byte no emulador.

| Registrador | Uso |
|---|---|
| R0210 / R0211 | janela: y inicial / final (0..239) |
| R0212 / R0213 | janela: x inicial / final (0..399) |
| R0200 / R0201 | cursor: y / x |
| R0202 | escrever pixels RGB565, x varia mais rápido |

Tela cheia são 192.000 bytes. Por bit-bang em `/dev/mem` ela é desenhada em **38 ms**.

## Rede caindo

A primeira versão desenhava os quadros no PC e mandava os pixels pela rede (`cora/tft_stream.py`, cerca de 1 MB/s). Depois de alguns segundos a placa parou de responder até ao ping. O uptime mostrou depois que ela nunca reiniciou: o Wi-Fi caiu sob carga e voltou sozinho minutos depois.

Por isso o app atual (`board/cora_app.c`) desenha tudo na própria placa. As gravações são enviadas uma vez, a 100 KB/s, e durante o uso a rede fica parada.

## Toque

A película é resistiva de 4 fios e divide os pinos com a tela: RS, D6 e D7. Como o MT7688 não tem conversor analógico, só dá para saber se houve toque, não onde.

A leitura do programa original, reproduzida em `touch_raw()`:

1. põe D6, D7 e RS em 0;
2. solta D6 e RS e lê os dois; um toque liga a camada X à Y, que está em 0, e puxa o pino para baixo;
3. põe tudo em 0 de novo, solta D7 e lê.

Em repouso os três pinos leem 1.

Para medir o sinal, `cora_app --touch-scan` alterna 10 s sem toque e 10 s com o dedo apertado e testa 8 combinações de pinos presos e soltos:

| Leitura | Pino em 0, sem toque | Pino em 0, apertando |
|---|---|---|
| D6/RS soltos, D7 em 0 | 0% | 20% |
| D7 solto, D6 e RS em 0 | 2% | 39% |
| CS solto (qualquer combinação) | 0% | 0% |

Conclusões:

- O CS não faz parte da película.
- Prender os pinos de outro jeito não deu sinal mais forte.
- O sinal é intermitente: mesmo com o dedo parado, só uma parte das leituras pega o toque.

O app lida com isso assim:

- lê três vezes por quadro: antes de desenhar, logo depois de desenhar e no meio da pausa;
- uma leitura positiva basta para contar como toque;
- o dedo só conta como solto depois de 200 ms seguidos sem sinal.

Com essas regras, um toque longo de 2 s foi registrado inteiro, sem interrupção.

Modos de diagnóstico do app: `--touch-probe` (leitura crua a cada 20 ms), `--touch-ab` e `--touch-scan`.
