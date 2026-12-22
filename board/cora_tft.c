/*
 * cora_tft — driver autoral da tela ST7793 400x240 da LinkIt Smart 7688 + servidor de quadros.
 *
 * Ligação (descoberta emulando o aegis_tft antigo, ver docs/tft-engenharia-reversa.md):
 *   D0..D7 = GPIO12..19 (barramento 8 bits, 8080)   WR = GPIO2   RST = GPIO3
 *   RS     = GPIO4 (0 = comando, 1 = dado)          CS = GPIO5
 * Registradores de 16 bits, enviados em 2 bytes (alto primeiro). Pixels RGB565.
 * Coordenadas de tela: x 0..399 (endereço "V" do controlador), y 0..239 (endereço "H").
 *
 * Protocolo TCP (porta 8093, um cliente por vez), mensagens binárias big-endian:
 *   'F' x:u16 y:u16 w:u16 h:u16 pixels[w*h]:u16   desenha retângulo (linha a linha, x mais rápido)
 *   'C' cor:u16                                    pinta a tela inteira
 *   'P'                                            ping -> responde 'K'
 *
 * Uso:  cora_tft [--test] [--port N]
 * Nada é gravado na flash; roda de /tmp. Para voltar ao Aegis: reiniciar a placa.
 */
#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#define W 400
#define H 240

#define P_WR  (1u << 2)
#define P_RST (1u << 3)
#define P_RS  (1u << 4)
#define P_CS  (1u << 5)
#define DSHIFT 12
#define DMASK (0xFFu << DSHIFT)

static volatile uint32_t *gpio;           /* base 0x10000600 */
#define G_CTRL0 gpio[0x00 / 4]
#define G_SET0  gpio[0x30 / 4]
#define G_CLR0  gpio[0x40 / 4]

static void msleep(int ms) {
    struct timespec ts = { ms / 1000, (long)(ms % 1000) * 1000000L };
    nanosleep(&ts, NULL);
}

static inline void bus_byte(uint32_t b) {
    G_CLR0 = DMASK | P_WR;                /* zera dados e baixa WR */
    G_SET0 = (b & 0xFF) << DSHIFT;        /* coloca o byte */
    G_SET0 = P_WR;                        /* sobe WR: o controlador lê */
}

static inline void wr16(uint32_t v) { bus_byte(v >> 8); bus_byte(v); }

static void cmd(uint16_t reg) { G_CLR0 = P_RS; wr16(reg); G_SET0 = P_RS; }

static void reg(uint16_t r, uint16_t v) { G_CLR0 = P_CS; cmd(r); wr16(v); G_SET0 = P_CS; }

static void lcd_init(void) {
    static const uint16_t a[][2] = {
        {0x0400, 0x6200}, {0x0008, 0x0808},
        {0x0300, 0x0C00}, {0x0301, 0x5A0B}, {0x0302, 0x0906}, {0x0303, 0x1017}, {0x0304, 0x2300},
        {0x0305, 0x1700}, {0x0306, 0x6309}, {0x0307, 0x0C09}, {0x0308, 0x100C}, {0x0309, 0x2232},
        {0x0010, 0x0016}, {0x0011, 0x0101}, {0x0012, 0x0000}, {0x0013, 0x0001},
        {0x0100, 0x0330}, {0x0101, 0x0237}, {0x0103, 0x0D00}, {0x0280, 0x6100}, {0x0102, 0xC1B0},
    };
    static const uint16_t b[][2] = {
        {0x0001, 0x0000}, {0x0002, 0x0100}, {0x0003, 0x1038}, {0x0009, 0x0001}, {0x000C, 0x0000},
        {0x0090, 0x8000}, {0x000F, 0x0000}, {0x0210, 0x0000}, {0x0211, 0x00EF}, {0x0212, 0x0000},
        {0x0213, 0x018F}, {0x0500, 0x0000}, {0x0501, 0x0000}, {0x0502, 0x005F}, {0x0401, 0x0001},
        {0x0404, 0x0000},
    };
    static const uint16_t c[][2] = {
        {0x0400, 0xE200}, {0x0001, 0x0100}, {0x0003, 0x1038}, {0x0007, 0x0100},
    };
    unsigned i;
    G_SET0 = P_RST; msleep(10);
    G_CLR0 = P_RST; msleep(30);
    G_SET0 = P_RST; msleep(60);
    for (i = 0; i < 4; i++) reg(0x0000, 0x0000);          /* sincronia do barramento */
    msleep(15);
    for (i = 0; i < sizeof a / sizeof a[0]; i++) reg(a[i][0], a[i][1]);
    msleep(50);
    for (i = 0; i < sizeof b / sizeof b[0]; i++) reg(b[i][0], b[i][1]);
    msleep(50);
    reg(0x0007, 0x0100);                                   /* liga a exibição */
    msleep(50);
    for (i = 0; i < 4; i++) reg(0x0000, 0x0000);
    for (i = 0; i < sizeof c / sizeof c[0]; i++) reg(c[i][0], c[i][1]);
}

/* abre a janela [x0..x1]x[y0..y1] e deixa pronto para receber pixels (CS baixo, RS=dado) */
static void win_begin(int x0, int y0, int x1, int y1) {
    reg(0x0210, y0); reg(0x0211, y1); reg(0x0212, x0); reg(0x0213, x1);
    reg(0x0200, y0); reg(0x0201, x0);
    G_CLR0 = P_CS; cmd(0x0202);
}
static void win_end(void) { G_SET0 = P_CS; }

static void fill(int x, int y, int w, int h, uint16_t color) {
    long n = (long)w * h;
    win_begin(x, y, x + w - 1, y + h - 1);
    while (n--) wr16(color);
    win_end();
}

static int gpio_open(void) {
    int fd = open("/dev/mem", O_RDWR | O_SYNC);
    if (fd < 0) { perror("open /dev/mem"); return -1; }
    void *m = mmap(NULL, 0x1000, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0x10000000);
    if (m == MAP_FAILED) { perror("mmap"); return -1; }
    gpio = (volatile uint32_t *)((char *)m + 0x600);
    return 0;
}

static void pins_setup(void) {
    /* mesmos comandos do driver antigo: libera os pinos como GPIO */
    const char *groups[] = {"spi_s", "i2s", "i2c", "pwm1", "uart0", "pwm0"};
    char buf[96];
    unsigned i;
    for (i = 0; i < 6; i++) {
        snprintf(buf, sizeof buf, "mt7688_pinmux set %s gpio >/dev/null 2>&1", groups[i]);
        if (system(buf) != 0) fprintf(stderr, "[cora-tft] aviso: pinmux %s\n", groups[i]);
    }
    G_CTRL0 = G_CTRL0 | DMASK | P_WR | P_RST | P_RS | P_CS;   /* saídas */
    G_SET0 = P_WR | P_RST | P_RS | P_CS;
}

static uint16_t rgb(int r, int g, int b) { return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3); }

static void test_pattern(void) {
    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    fill(0, 0, W, H, rgb(8, 10, 12));
    clock_gettime(CLOCK_MONOTONIC, &t1);
    fill(20, 20, 110, 60, rgb(255, 40, 60));
    fill(145, 20, 110, 60, rgb(0, 230, 90));
    fill(270, 20, 110, 60, rgb(60, 120, 255));
    for (int x = 0; x < W; x += 20) fill(x, 100, 1, 120, rgb(20, 70, 40));
    for (int i = 0; i < 360; i++) {                         /* uma "onda" para ver o sentido */
        int y = 160 - (i % 60 < 4 ? (i % 60) * 12 : 0);
        fill(20 + i, y, 1, 3, rgb(60, 255, 140));
    }
    long ms = (t1.tv_sec - t0.tv_sec) * 1000 + (t1.tv_nsec - t0.tv_nsec) / 1000000;
    printf("[cora-tft] tela cheia em %ld ms\n", ms);
}

static int read_full(int fd, void *buf, size_t n) {
    char *p = buf;
    while (n) {
        ssize_t r = read(fd, p, n);
        if (r <= 0) return -1;
        p += r; n -= (size_t)r;
    }
    return 0;
}

static void serve(int port) {
    static uint8_t row[W * 2];
    int s = socket(AF_INET, SOCK_STREAM, 0), one = 1;
    setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    struct sockaddr_in a = {0};
    a.sin_family = AF_INET; a.sin_port = htons(port); a.sin_addr.s_addr = INADDR_ANY;
    if (bind(s, (struct sockaddr *)&a, sizeof a) < 0 || listen(s, 1) < 0) { perror("bind"); exit(1); }
    printf("[cora-tft] esperando o PC na porta %d\n", port); fflush(stdout);
    for (;;) {
        int c = accept(s, NULL, NULL);
        if (c < 0) continue;
        setsockopt(c, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
        printf("[cora-tft] PC conectado\n"); fflush(stdout);
        for (;;) {
            uint8_t op;
            if (read_full(c, &op, 1)) break;
            if (op == 'P') { if (write(c, "K", 1) != 1) break; continue; }
            if (op == 'C') {
                uint8_t v[2];
                if (read_full(c, v, 2)) break;
                fill(0, 0, W, H, (uint16_t)(v[0] << 8 | v[1]));
                continue;
            }
            if (op != 'F') { fprintf(stderr, "[cora-tft] mensagem inválida %d\n", op); break; }
            uint8_t hd[8];
            if (read_full(c, hd, 8)) break;
            int x = hd[0] << 8 | hd[1], y = hd[2] << 8 | hd[3], w = hd[4] << 8 | hd[5], h = hd[6] << 8 | hd[7];
            if (w < 1 || h < 1 || x + w > W || y + h > H) { fprintf(stderr, "[cora-tft] retângulo inválido\n"); break; }
            win_begin(x, y, x + w - 1, y + h - 1);
            int ok = 1;
            for (int j = 0; j < h; j++) {
                if (read_full(c, row, (size_t)w * 2)) { ok = 0; break; }
                for (int i = 0; i < w * 2; i++) bus_byte(row[i]);
            }
            win_end();
            if (!ok) break;
        }
        close(c);
        printf("[cora-tft] PC desconectou\n"); fflush(stdout);
    }
}

int main(int argc, char **argv) {
    int test = 0, port = 8093;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--test")) test = 1;
        else if (!strcmp(argv[i], "--port") && i + 1 < argc) port = atoi(argv[++i]);
    }
    signal(SIGPIPE, SIG_IGN);
    if (gpio_open()) return 1;
    pins_setup();
    lcd_init();
    test_pattern();
    if (test) return 0;
    serve(port);
    return 0;
}
