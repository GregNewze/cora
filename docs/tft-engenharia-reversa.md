# Tela ST7793 da LinkIt — engenharia reversa (2026-12-22)

Sem código-fonte do `aegis_tft` (binário MIPS estático, sem símbolos). Método: rodar o binário
no emulador Unicorn no PC (`tools/emu.py`), fingindo `/dev/mem`, e gravar todo acesso aos
registradores GPIO do MT7688. `tools/decode2.py` transforma o log em escritas de registrador;
`tools/render.py` reconstrói a imagem (ver `resultados/aegis_tft_teste_reconstruido.png`).

## Ligação
| Sinal | Pino |
|---|---|
| D0..D7 (barramento 8 bits, 8080) | GPIO12..GPIO19 |
| WR (sobe = latch) | GPIO2 |
| RST | GPIO3 |
| RS (0 comando, 1 dado) | GPIO4 |
| CS | GPIO5 |

Registradores GPIO (base 0x10000600): CTRL0 +0x00 (direção), DATA0 +0x20, SET0 +0x30, CLR0 +0x40.
Pinmux antes: `mt7688_pinmux set {spi_s,i2s,i2c,pwm1,uart0,pwm0} gpio` (uart0 vira GPIO: o console
serial deixa de funcionar enquanto a tela estiver em uso — o driver antigo fazia o mesmo).

## Protocolo do controlador
Registrador 16 bits + dado 16 bits, cada um em 2 bytes (alto primeiro). Sequência de init
completa em `board/cora_tft.c` (idêntica à do original, conferida no emulador).
Janela: R0210/R0211 = y0/y1 (0..239), R0212/R0213 = x0/x1 (0..399); R0200 = y, R0201 = x;
R0202 = escrever pixels RGB565, x mais rápido. Tela cheia = 192000 bytes.

## Medido na placa
- Tela cheia em **38 ms** com o driver autoral (`cora_tft --test`).
- **Travamento:** transmitindo quadros sem pausa pelo TCP (vários segundos de bit-bang contínuo +
  rede), a placa parou de responder até ping. Precisou desligar/ligar. Hipótese: o laço apertado
  de escrita em /dev/mem sem pausas estrangula o sistema. Próxima tentativa: prioridade baixa (nice),
  pausas entre linhas, poucos quadros/s, e ping monitorando.
