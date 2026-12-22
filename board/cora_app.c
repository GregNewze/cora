/*
 * cora_app — o "osciloscópio com IA" rodando sozinho na LinkIt Smart 7688 + tela ST7793 400x240.
 *
 * Lê gravações já classificadas (arquivos .bin de cora/export_board.py) de um diretório,
 * toca o ECG em modo varredura e reage ao toque. Não usa a rede durante a reprodução.
 *
 * Toque (a tela só sabe "tocou / não tocou", não a posição):
 *   toque curto            pausa / continua (fecha a lupa)
 *   segurar ~1 s, rodando  próximo paciente
 *   segurar ~1 s, pausado  pula para o próximo batimento alterado e abre a lupa
 *
 * Uso:  cora_app [--dir /tmp/cora] [--touch-probe] [--no-touch]
 * Só aritmética inteira nos laços (o MT7688 não tem FPU).
 */
#include <dirent.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifndef SIM
#include <sys/mman.h>
#include <sys/resource.h>
#endif
#include <time.h>
#include <unistd.h>

#include "font.h"

#define W 400
#define H 240

/* ---------------- pinos (ver docs/tft-engenharia-reversa.md) ---------------- */
#define P_WR  (1u << 2)
#define P_RST (1u << 3)
#define P_RS  (1u << 4)
#define P_CS  (1u << 5)
#define P_D6  (1u << 18)
#define P_D7  (1u << 19)
#define DSHIFT 12
#define DMASK (0xFFu << DSHIFT)

static volatile uint32_t *gpio;
#define G_CTRL0 gpio[0x00 / 4]
#define G_DATA0 gpio[0x20 / 4]
#define G_SET0  gpio[0x30 / 4]
#define G_CLR0  gpio[0x40 / 4]

#ifdef SIM
static uint32_t fake_gpio[64];
static long sim_ms = 0;
static int sim_touch(long ms);
static void msleep(int ms) { sim_ms += ms; }
static long now_ms(void) { return sim_ms; }
#else
static void msleep(int ms) {
    struct timespec ts = { ms / 1000, (long)(ms % 1000) * 1000000L };
    nanosleep(&ts, NULL);
}
static long now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000L + ts.tv_nsec / 1000000L;
}
#endif
static void spin(int n) { for (volatile int i = 0; i < n; i++) {} }

static inline void bus_byte(uint32_t b) {
    G_CLR0 = DMASK | P_WR;
    G_SET0 = (b & 0xFF) << DSHIFT;
    G_SET0 = P_WR;
}
static inline void wr16(uint32_t v) { bus_byte(v >> 8); bus_byte(v); }
static void cmd(uint16_t r) { G_CLR0 = P_RS; wr16(r); G_SET0 = P_RS; }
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
    static const uint16_t c[][2] = {{0x0400, 0xE200}, {0x0001, 0x0100}, {0x0003, 0x1038}, {0x0007, 0x0100}};
    unsigned i;
    G_SET0 = P_RST; msleep(10); G_CLR0 = P_RST; msleep(30); G_SET0 = P_RST; msleep(60);
    for (i = 0; i < 4; i++) reg(0, 0);
    msleep(15);
    for (i = 0; i < sizeof a / sizeof a[0]; i++) reg(a[i][0], a[i][1]);
    msleep(50);
    for (i = 0; i < sizeof b / sizeof b[0]; i++) reg(b[i][0], b[i][1]);
    msleep(50);
    reg(0x0007, 0x0100);
    msleep(50);
    for (i = 0; i < 4; i++) reg(0, 0);
    for (i = 0; i < sizeof c / sizeof c[0]; i++) reg(c[i][0], c[i][1]);
}

#ifdef SIM
static int gpio_open(void) { gpio = fake_gpio; return 0; }
static void pins_setup(void) {}
#else
static int gpio_open(void) {
    int fd = open("/dev/mem", O_RDWR | O_SYNC);
    if (fd < 0) { perror("open /dev/mem"); return -1; }
    void *m = mmap(NULL, 0x1000, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0x10000000);
    if (m == MAP_FAILED) { perror("mmap"); return -1; }
    gpio = (volatile uint32_t *)((char *)m + 0x600);
    return 0;
}

static void pins_setup(void) {
    const char *g[] = {"spi_s", "i2s", "i2c", "pwm1", "uart0", "pwm0"};
    char buf[96];
    for (int i = 0; i < 6; i++) {
        snprintf(buf, sizeof buf, "mt7688_pinmux set %s gpio >/dev/null 2>&1", g[i]);
        if (system(buf) != 0) fprintf(stderr, "[cora] aviso: pinmux %s\n", g[i]);
    }
    G_CTRL0 = G_CTRL0 | DMASK | P_WR | P_RST | P_RS | P_CS;
    G_SET0 = P_WR | P_RST | P_RS | P_CS;
}
#endif

/* ---------------- toque: mesma leitura do driver antigo ---------------- */
static uint32_t tr_r1, tr_r2;
static int touch_raw(void) {
    uint32_t r1, r2;
    G_SET0 = P_WR | P_RST | P_CS;
    G_CLR0 = P_D6 | P_D7 | P_RS;
    G_CTRL0 = G_CTRL0 | P_D6 | P_D7 | P_WR | P_RST | P_RS | P_CS;
    spin(180);
    G_CTRL0 = G_CTRL0 & ~(P_D6 | P_RS);          /* solta D6 e RS: lê a camada */
    spin(950);
    r1 = G_DATA0;
    G_SET0 = P_WR | P_RST | P_CS;
    G_CLR0 = P_D6 | P_D7 | P_RS;
    G_CTRL0 = G_CTRL0 | P_D6 | P_D7 | P_WR | P_RST | P_RS | P_CS;
    spin(180);
    G_CTRL0 = G_CTRL0 & ~P_D7;                   /* solta D7 */
    spin(800);
    r2 = G_DATA0;
    G_SET0 = P_WR | P_RST | P_RS | P_CS;          /* devolve os pinos para a tela */
    G_CTRL0 = G_CTRL0 | DMASK | P_WR | P_RST | P_RS | P_CS;
    spin(120);
    tr_r1 = r1; tr_r2 = r2;
    return (!(r1 & P_D6) ? 1 : 0) | (!(r1 & P_RS) ? 2 : 0) | (!(r2 & P_D7) ? 4 : 0);
}

static int touch_base = 0, touch_mask = 7;
static long dbg_raw_nz = 0, dbg_down = 0;
static int touch_dot = 0;
static long dbg_b = 0, dbg_c = 0, mid_hit = 0;
static void touch_calibrate(void) {
    int seen_or = 0, seen_and = 7;
    for (int i = 0; i < 40; i++) { int r = touch_raw(); seen_or |= r; seen_and &= r; msleep(5); }
    touch_base = seen_and;
    touch_mask = 7 & ~(seen_or ^ seen_and);       /* ignora bits instáveis em repouso */
    printf("[cora] toque calibrado: base=0x%x mascara=0x%x\n", touch_base, touch_mask); fflush(stdout);
}
#ifdef SIM
static int touched(void) { return sim_touch(now_ms()); }
#else
static int touched(void) {
    int hits = 0;
    for (int i = 0; i < 3; i++) {
        int r = touch_raw();
        if (r) dbg_raw_nz++;
        if (((r ^ touch_base) & touch_mask) != 0) hits++;
    }
    return hits >= 1;                             /* o sinal da película é intermitente: 1 de 3 basta */
}
#endif

/* ---------------- framebuffer + desenho ---------------- */
static uint16_t fb[H][W];
static int dx0 = W, dy0 = H, dx1 = -1, dy1 = -1;   /* retângulo sujo */

static void dirty(int x, int y, int w, int h) {
    if (w <= 0 || h <= 0) return;
    if (x < dx0) dx0 = x;
    if (y < dy0) dy0 = y;
    if (x + w - 1 > dx1) dx1 = x + w - 1;
    if (y + h - 1 > dy1) dy1 = y + h - 1;
}
static void flush_rect(int x0, int y0, int x1, int y1) {
    if (x0 < 0) x0 = 0;
    if (y0 < 0) y0 = 0;
    if (x1 >= W) x1 = W - 1;
    if (y1 >= H) y1 = H - 1;
    if (x1 < x0 || y1 < y0) return;
    reg(0x0210, y0); reg(0x0211, y1); reg(0x0212, x0); reg(0x0213, x1);
    reg(0x0200, y0); reg(0x0201, x0);
    G_CLR0 = P_CS; cmd(0x0202);
    for (int y = y0; y <= y1; y++)
        for (int x = x0; x <= x1; x++) wr16(fb[y][x]);
    G_SET0 = P_CS;
}
static void save_ppm(const char *name) {
    FILE *f = fopen(name, "wb");
    fprintf(f, "P6 %d %d 255\n", W, H);
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
        uint16_t v = fb[y][x];
        fputc((v >> 11) << 3, f); fputc(((v >> 5) & 63) << 2, f); fputc((v & 31) << 3, f);
    }
    fclose(f);
}
#ifdef SIM
#endif
static void flush(void) {
    if (dx1 >= 0) flush_rect(dx0, dy0, dx1, dy1);
    dx0 = W; dy0 = H; dx1 = dy1 = -1;
}

#define RGB(r, g, b) ((uint16_t)((((r) & 0xF8) << 8) | (((g) & 0xFC) << 3) | ((b) >> 3)))

static void rect(int x, int y, int w, int h, uint16_t c) {
    if (x < 0) { w += x; x = 0; }
    if (y < 0) { h += y; y = 0; }
    if (x + w > W) w = W - x;
    if (y + h > H) h = H - y;
    for (int j = 0; j < h; j++)
        for (int i = 0; i < w; i++) fb[y + j][x + i] = c;
    dirty(x, y, w, h);
}

static uint16_t blend(uint16_t bg, uint16_t fg, int a /*0..15*/) {
    int r = ((fg >> 11) * a + (bg >> 11) * (15 - a)) / 15;
    int g = (((fg >> 5) & 63) * a + ((bg >> 5) & 63) * (15 - a)) / 15;
    int b = ((fg & 31) * a + (bg & 31) * (15 - a)) / 15;
    return (uint16_t)(r << 11 | g << 5 | b);
}

enum { AL_L, AL_C, AL_R };
/* desenha texto com a linha de base em y; devolve a largura */
static int text(const font_t *f, int x, int y, const char *s, uint16_t c, int align) {
    int n = (int)strlen(s), wpx = n * f->adv;
    if (align == AL_C) x -= wpx / 2;
    else if (align == AL_R) x -= wpx;
    int top = y - f->top;
    for (int k = 0; k < n; k++) {
        int ch = (unsigned char)s[k];
        if (ch < 32 || ch > 126) ch = '?';
        long base = (long)(ch - 32) * f->w * f->h;
        for (int j = 0; j < f->h; j++) {
            int yy = top + j;
            if (yy < 0 || yy >= H) continue;
            for (int i = 0; i < f->w; i++) {
                int xx = x + k * f->adv + i;
                if (xx < 0 || xx >= W) continue;
                long idx = base + (long)j * f->w + i;
                int a = (idx & 1) ? (f->a[idx >> 1] & 15) : (f->a[idx >> 1] >> 4);
                if (a) fb[yy][xx] = a >= 15 ? c : blend(fb[yy][xx], c, a);
            }
        }
    }
    dirty(x, top, wpx, f->h);
    return wpx;
}

/* ---------------- dados ---------------- */
typedef struct { uint32_t t; uint8_t ai, truth, conf, pad; } beat_t;
typedef struct {
    int rec, fs;
    uint32_t n, nb;
    int8_t *sig;
    beat_t *b;
} record_t;

#define MAXREC 16
static record_t recs[MAXREC];
static int nrecs;

static int cmp_int(const void *a, const void *b) { return *(const int *)a - *(const int *)b; }

static int load_dir(const char *dir) {
    DIR *d = opendir(dir);
    if (!d) { perror(dir); return 0; }
    int ids[MAXREC], k = 0;
    struct dirent *e;
    while ((e = readdir(d)) && k < MAXREC) {
        int id;
        if (sscanf(e->d_name, "%d.bin", &id) == 1 && strstr(e->d_name, ".bin")) ids[k++] = id;
    }
    closedir(d);
    qsort(ids, k, sizeof(int), cmp_int);
    for (int i = 0; i < k; i++) {
        char p[256];
        snprintf(p, sizeof p, "%s/%d.bin", dir, ids[i]);
        FILE *f = fopen(p, "rb");
        if (!f) continue;
        char mg[5];
        uint16_t rec, fs;
        uint32_t n, nb;
        if (fread(mg, 1, 5, f) != 5 || memcmp(mg, "CORA1", 5) || fread(&rec, 2, 1, f) != 1 ||
            fread(&fs, 2, 1, f) != 1 || fread(&n, 4, 1, f) != 1 || fread(&nb, 4, 1, f) != 1) {
            fclose(f); fprintf(stderr, "[cora] arquivo inválido %s\n", p); continue;
        }
        record_t *r = &recs[nrecs];
        r->rec = rec; r->fs = fs; r->n = n; r->nb = nb;
        r->sig = malloc(n); r->b = malloc(sizeof(beat_t) * nb);
        if (!r->sig || !r->b || fread(r->sig, 1, n, f) != n || fread(r->b, sizeof(beat_t), nb, f) != nb) {
            fclose(f); fprintf(stderr, "[cora] leitura falhou %s\n", p); continue;
        }
        fclose(f);
        printf("[cora] paciente %d: %u amostras, %u batimentos\n", rec, n, nb);
        nrecs++;
    }
    fflush(stdout);
    return nrecs;
}

/* ---------------- interface ---------------- */
#define TX 6
#define TY 22
#define TW 388
#define TH 140
#define FY (TY + TH + 4)
#define WIN_MS 3000
#define GAP 10

static const char *CL = "NSVF";
static const char *NAME[] = {"NORMAL", "SUPRAVENTRIC.", "VENTRICULAR", "FUSAO"};
static uint16_t COLC[4], C_TRACE, C_BG, C_GRID, C_GRID5, C_FOOT, C_TXT, C_MUTE, C_WARN, C_BPM, C_OK, C_BAD;
static uint16_t bgcol[TW][TH];   /* fundo quadriculado pré-calculado por coluna */

static record_t *R;
static int cur = 0;
static long t;                   /* amostra atual */
static int wsamp;                /* amostras por tela */
static int paused = 0;
static int inspect = -1;         /* índice do batimento na lupa */
static int last_p = -1;          /* última coluna desenhada */
static long last_sweep = -1;
static uint32_t bi = 0;          /* próximo batimento ainda não visto */
static int n_seen, n_alt, n_agree;
static char last_hdr[64], last_foot[160];

static void colors(void) {
    COLC[0] = RGB(56, 224, 123); COLC[1] = RGB(242, 201, 76); COLC[2] = RGB(255, 90, 90); COLC[3] = RGB(210, 123, 255);
    C_TRACE = RGB(61, 255, 143); C_BG = RGB(6, 20, 13); C_GRID = RGB(11, 37, 24); C_GRID5 = RGB(18, 59, 38);
    C_FOOT = RGB(10, 15, 12); C_TXT = RGB(184, 200, 192); C_MUTE = RGB(119, 170, 136); C_WARN = RGB(107, 90, 58);
    C_BPM = RGB(255, 122, 122); C_OK = RGB(102, 204, 136); C_BAD = RGB(238, 136, 136);
    for (int c = 0; c < TW; c++) {
        int ms = c * WIN_MS / TW, ms_next = (c + 1) * WIN_MS / TW;
        int vline = (ms / 200) != (ms_next / 200) || c == 0;
        int strong = vline && ((ms_next / 200) % 5 == 0 || c == 0);
        for (int y = 0; y < TH; y++) {
            uint16_t v = C_BG;
            if (y % 14 == 0) v = C_GRID;
            if (vline) v = strong ? C_GRID5 : C_GRID;
            bgcol[c][y] = v;
        }
    }
}

static int y_of(int v) {
    int y = TY + TH * 58 / 100 - v * TH / 260;
    if (y < TY + 16) y = TY + 16;
    if (y > TY + TH - 15) y = TY + TH - 15;
    return y;
}

static long sweep_start(void) { return t - (t % wsamp); }
static int sweep_pos(void) { return (int)((t % wsamp) * TW / wsamp); }

/* desenha as colunas [c0..c1] do traçado conforme a varredura atual */
static void draw_cols(int c0, int c1) {
    long st = sweep_start();
    int p = sweep_pos();
    if (c0 < 0) c0 = 0;
    if (c1 >= TW) c1 = TW - 1;
    for (int c = c0; c <= c1; c++) {
        for (int y = 0; y < TH; y++) fb[TY + y][TX + c] = bgcol[c][y];
        int vis = (c <= p) || (c > p + GAP);
        long base = c <= p ? st : st - wsamp;
        long a = base + (long)c * wsamp / TW, b = base + (long)(c + 1) * wsamp / TW;
        if (!vis || a < 0 || b > (long)R->n) continue;
        if (c <= p && a > t) continue;
        int lo = 127, hi = -128;
        for (long i = a; i < b && i <= t; i++) { int v = R->sig[i]; if (v < lo) lo = v; if (v > hi) hi = v; }
        if (lo > hi) continue;
        int y0 = y_of(hi), y1 = y_of(lo);
        /* liga com a coluna anterior */
        if (c > 0 && (c - 1 <= p || c - 1 > p + GAP)) {
            long pa = base + (long)(c - 1) * wsamp / TW;
            if (pa >= 0 && pa < (long)R->n) {
                int py = y_of(R->sig[pa]);
                if (py < y0) y0 = py;
                if (py > y1) y1 = py;
            }
        }
        for (int y = y0; y <= y1; y++) fb[y][TX + c] = C_TRACE;
    }
    dirty(TX + c0, TY, c1 - c0 + 1, TH);
}

static uint32_t beat_index_at(long tt) {            /* 1º batimento com t > tt */
    uint32_t lo = 0, hi = R->nb;
    while (lo < hi) { uint32_t m = (lo + hi) / 2; if ((long)R->b[m].t <= tt) lo = m + 1; else hi = m; }
    return lo;
}

static void draw_labels(int c0, int c1) {
    long st = sweep_start();
    int p = sweep_pos();
    uint32_t i0 = beat_index_at(st - wsamp - 1), i1 = beat_index_at(t);
    char s[2] = {0, 0};
    for (uint32_t i = i0; i < i1; i++) {
        beat_t *b = &R->b[i];
        int cur_sweep = (long)b->t >= st;
        long base = cur_sweep ? st : st - wsamp;
        int c = (int)(((long)b->t - base) * TW / wsamp);
        if (cur_sweep ? c > p : c <= p + GAP) continue;   /* cada varredura só no seu trecho */
        if (c < c0 - 10 || c > c1 + 10) continue;
        int x = TX + c;
        if (b->ai) rect(x - 12, TY, 25, 3, COLC[b->ai]);
        s[0] = CL[b->ai];
        text(&f12b, x, TY + 15, s, COLC[b->ai], AL_C);
        s[0] = CL[b->truth];
        text(&f10, x, TY + TH - 4, s, COLC[b->truth], AL_C);
        if (b->ai != b->truth) text(&f10, x + 10, TY + 13, "x", RGB(255, 255, 255), AL_C);
    }
}

static void draw_trace_full(void) {
    draw_cols(0, TW - 1);
    draw_labels(0, TW - 1);
    last_p = sweep_pos();
    last_sweep = sweep_start();
}

static void draw_header(int force) {
    char buf[64];
    uint32_t k = beat_index_at(t);
    int bpm = 0;
    if (k >= 3) {
        uint32_t j = k > 9 ? k - 9 : 0;
        long span = (long)R->b[k - 1].t - R->b[j].t;
        if (span > 0) bpm = (int)(60L * R->fs * (long)(k - 1 - j) / span);
    }
    long secs = t / R->fs;
    snprintf(buf, sizeof buf, "%d|%ld|%d|%d", R->rec, secs, bpm, paused);
    if (!force && !strcmp(buf, last_hdr)) return;
    strcpy(last_hdr, buf);
    rect(0, 0, W, TY - 1, RGB(0, 0, 0));
    text(&f12b, 6, 14, "CORA", C_TRACE, AL_L);
    snprintf(buf, sizeof buf, "PAC %d", R->rec);
    text(&f10, 52, 14, buf, RGB(204, 238, 221), AL_L);
    snprintf(buf, sizeof buf, "%02ld:%02ld", secs / 60, secs % 60);
    text(&f10, 122, 14, buf, C_MUTE, AL_L);
    if (paused) text(&f12b, 250, 14, "PAUSA", RGB(255, 255, 255), AL_C);
    if (bpm) snprintf(buf, sizeof buf, "%d BPM", bpm); else snprintf(buf, sizeof buf, "-- BPM");
    text(&f12b, 394, 14, buf, C_BPM, AL_R);
}

static void draw_footer(int force) {
    char key[160], buf[64];
    uint32_t k = beat_index_at(t);
    snprintf(key, sizeof key, "%u|%d|%d|%d|%d", k, n_seen, n_alt, paused, inspect);
    if (!force && !strcmp(key, last_foot)) return;
    strcpy(last_foot, key);
    rect(0, FY, W, H - FY, C_FOOT);
    if (k) {
        beat_t *b = &R->b[k - 1];
        int alt = b->ai != 0;
        text(&f22b, 8, FY + 24, alt ? "ALTERADO" : "NORMAL", COLC[b->ai], AL_L);
        if (alt) snprintf(buf, sizeof buf, "%s  %d%%", NAME[b->ai], b->conf);
        else snprintf(buf, sizeof buf, "confianca %d%%", b->conf);
        text(&f10, 8, FY + 40, buf, C_TXT, AL_L);
        if (b->truth) snprintf(buf, sizeof buf, "medico: alterado (%c)", CL[b->truth]);
        else snprintf(buf, sizeof buf, "medico: normal");
        text(&f10, 8, FY + 54, buf, b->ai == b->truth ? C_OK : C_BAD, AL_L);
    }
    snprintf(buf, sizeof buf, "batimentos %d", n_seen);        text(&f10, 392, FY + 14, buf, C_TXT, AL_R);
    snprintf(buf, sizeof buf, "alterados %d", n_alt);          text(&f10, 392, FY + 28, buf, C_TXT, AL_R);
    snprintf(buf, sizeof buf, "concorda c/ medico %d%%", n_seen ? 100 * n_agree / n_seen : 0);
    text(&f10, 392, FY + 42, buf, C_TXT, AL_R);
    text(&f10, 392, FY + 56, paused ? "segure: prox. alterado" : "toque: pausa  segure: paciente",
         C_MUTE, AL_R);
    text(&f10, 200, H - 2, "EDUCACIONAL - NAO E DIAGNOSTICO", C_WARN, AL_C);
}

static void draw_inspect(void) {
    if (inspect < 0) return;
    beat_t *b = &R->b[inspect];
    int bx = 70, by = TY + 6, bw = 260, bh = TH - 12;
    rect(bx, by, bw, bh, RGB(0, 0, 0));
    uint16_t edge = RGB(58, 74, 66);
    rect(bx, by, bw, 1, edge); rect(bx, by + bh - 1, bw, 1, edge);
    rect(bx, by, 1, bh, edge); rect(bx + bw - 1, by, 1, bh, edge);
    long a0 = (long)b->t - 90;                    /* a mesma janela de 256 amostras que a IA viu */
    int py = -1;
    for (int i = 0; i < bw - 20; i++) {
        long s = a0 + (long)i * 256 / (bw - 20);
        int v = (s >= 0 && s < (long)R->n) ? R->sig[s] : 0;
        int y = by + 70 - v * 38 / 100;
        if (y < by + 18) y = by + 18;
        if (y > by + bh - 26) y = by + bh - 26;
        int y0 = py < 0 ? y : (py < y ? py : y), y1 = py < 0 ? y : (py > y ? py : y);
        for (int yy = y0; yy <= y1; yy++) fb[yy][bx + 10 + i] = COLC[b->ai];
        py = y;
    }
    char buf[64];
    text(&f10, bx + 8, by + 13, "LUPA - o que a IA viu", RGB(153, 170, 187), AL_L);
    snprintf(buf, sizeof buf, "IA: %s %d%%", NAME[b->ai], b->conf);
    text(&f12b, bx + 8, by + bh - 18, buf, COLC[b->ai], AL_L);
    snprintf(buf, sizeof buf, "medico: %s", NAME[b->truth]);
    text(&f10, bx + 8, by + bh - 5, buf, COLC[b->truth], AL_L);
    int ok = b->ai == b->truth;                   /* veredito: a IA bateu com o médico? */
    text(&f12b, bx + bw - 8, by + bh - 18, ok ? "IA ACERTOU" : "IA ERROU", ok ? C_OK : C_BAD, AL_R);
}

static void count_until(long tt) {
    uint32_t k = beat_index_at(tt);
    while (bi < k) {
        beat_t *b = &R->b[bi++];
        n_seen++;
        if (b->ai) n_alt++;
        if ((b->ai == 0) == (b->truth == 0)) n_agree++;
    }
}

static void open_record(int idx) {
    cur = (idx % nrecs + nrecs) % nrecs;
    R = &recs[cur];
    wsamp = WIN_MS * R->fs / 1000;
    t = wsamp + 10;
    bi = beat_index_at(0);
    n_seen = n_alt = n_agree = 0;
    inspect = -1;
    last_hdr[0] = last_foot[0] = 0;
    count_until(t);
    rect(0, 0, W, H, RGB(0, 0, 0));
    draw_header(1);
    draw_trace_full();
    draw_footer(1);
    flush();
}

static void jump_next_altered(void) {
    uint32_t k = inspect >= 0 ? (uint32_t)inspect + 1 : beat_index_at(t - wsamp / 3);
    for (; k < R->nb; k++) if (R->b[k].ai || R->b[k].truth) break;
    if (k >= R->nb) return;
    t = R->b[k].t + R->fs;                        /* o batimento fica ~1 s antes da linha */
    if (t >= (long)R->n) t = R->n - 1;
    count_until(t);
    inspect = (int)k;
    draw_trace_full();
    draw_inspect();
}


/* gestos: toque curto e toque longo */
static void gesture_tap(void) {
    if (inspect >= 0) { inspect = -1; paused = 0; draw_trace_full(); }
    else paused = !paused;
    draw_header(1); draw_footer(1);
}
static int gesture_hold(void) {                   /* devolve 1 se trocou de paciente */
    if (paused) { jump_next_altered(); draw_header(1); draw_footer(1); return 0; }
    open_record(cur + 1);
    return 1;
}

/* comandos por arquivo (/tmp/cora.cmd): "toque", "segura", "foto ARQ", "pac N", "vel N".
   Servem para demonstração remota e para tirar as capturas do README. */
static int speed_x = 1;
static char film_dir[96]; static int film_left = 0, film_n = 0, film_ms = 250; static long film_next = 0;
static void poll_cmd(void) {
    FILE *f = fopen("/tmp/cora.cmd", "r");
    if (!f) return;
    char line[128];
    while (fgets(line, sizeof line, f)) {
        char arg[96] = "";
        line[strcspn(line, "\r\n")] = 0;
        if (!strcmp(line, "toque")) gesture_tap();
        else if (!strcmp(line, "segura")) gesture_hold();
        else if (sscanf(line, "foto %95s", arg) == 1) { flush(); save_ppm(arg); }
        else if (sscanf(line, "pac %95s", arg) == 1) {
            paused = 0;
            for (int i = 0; i < nrecs; i++) if (recs[i].rec == atoi(arg)) open_record(i);
        } else if (sscanf(line, "filme %95s %d %d", arg, &film_left, &film_ms) == 3) {
            strcpy(film_dir, arg); film_n = 0; film_next = 0;
        } else if (sscanf(line, "vel %95s", arg) == 1) { speed_x = atoi(arg); if (speed_x < 1) speed_x = 1; }
    }
    fclose(f);
    remove("/tmp/cora.cmd");
}

/* ---------------- modos ---------------- */
static long probe_ms = 0;
static void touch_probe(void) {
    printf("[cora] sonda de toque: mostra a leitura crua (3 bits). Ctrl+C para sair.\n"); fflush(stdout);
    int last = -1;
    long t0 = now_ms();
    for (;;) {
        int r = touch_raw();
        long t = now_ms() - t0;
        if (r != last || t % 2000 < 20) { printf("%6ld ms  raw=0x%x r1=%08x r2=%08x\n", t, r, (unsigned)tr_r1, (unsigned)tr_r2); fflush(stdout); last = r; }
        if (probe_ms && t > probe_ms) return;
        msleep(20);
    }
}


/* teste A/B: com o dedo pressionado o tempo todo, mede em que situação a leitura enxerga o toque */
static void touch_ab(void) {
    static const char *nome[5] = {"so leitura", "apos tela cheia", "apos retangulo", "3 seguidas", "apos reg()"};
    long tot[5] = {0}, nz[5] = {0};
    long t0 = now_ms();
    int ph_last = -1;
    char buf[64];
    for (;;) {
        long t = now_ms() - t0;
        if (t > 90000) break;
        int ph = (int)((t / 2000) % 5);
        if (ph != ph_last) {
            rect(0, 0, W, 60, RGB(0, 0, 0));
            snprintf(buf, sizeof buf, "SEGURE O DEDO  %lds", (90000 - t) / 1000);
            text(&f22b, 200, 40, buf, C_OK, AL_C);
            flush();
            ph_last = ph;
        }
        int r;
        switch (ph) {
        case 0: r = touch_raw(); break;
        case 1: dirty(0, 0, W, H); flush(); r = touch_raw(); break;
        case 2: dirty(100, 100, 50, 50); flush(); r = touch_raw(); break;
        case 3: r = touch_raw(); r |= touch_raw(); r |= touch_raw(); break;
        default: reg(0x0200, 0); r = touch_raw(); break;
        }
        tot[ph]++; if (r) nz[ph]++;
        msleep(20);
    }
    for (int i = 0; i < 5; i++) printf("[ab] %-16s %ld/%ld leituras com toque\n", nome[i], nz[i], tot[i]);
    fflush(stdout);
}


/* varre formas de ler a película: cada variante prende alguns pinos em 0/1 e solta outros */
#define TP_ALL (P_D6 | P_D7 | P_RS | P_CS)
static uint32_t tp_read(uint32_t lo, uint32_t hi, uint32_t fl, int charge) {
    G_SET0 = P_WR | P_RST | hi;
    G_CLR0 = lo;
    if (charge) G_SET0 = fl;                      /* carrega os pinos soltos em 1 antes */
    G_CTRL0 = G_CTRL0 | TP_ALL | P_WR | P_RST;
    spin(180);
    G_CTRL0 = G_CTRL0 & ~fl;
    spin(950);
    uint32_t r = G_DATA0;
    G_SET0 = P_WR | P_RST | P_RS | P_CS;
    G_CTRL0 = G_CTRL0 | DMASK | P_WR | P_RST | P_RS | P_CS;
    spin(120);
    return r;
}
static void touch_scan(void) {
    static const struct { const char *n; uint32_t lo, hi, fl; int ch; } V[] = {
        {"orig1  D7=0 CS=1 solta D6,RS", P_D7, P_CS, P_D6 | P_RS, 0},
        {"orig2  D6,RS=0 CS=1 solta D7", P_D6 | P_RS, P_CS, P_D7, 0},
        {"X=0 solta D7,CS",              P_D6 | P_RS, 0, P_D7 | P_CS, 0},
        {"Y=0 solta D6,RS",              P_D7 | P_CS, 0, P_D6 | P_RS, 0},
        {"X=0 carrega/solta D7,CS",      P_D6 | P_RS, 0, P_D7 | P_CS, 1},
        {"Y=0 carrega/solta D6,RS",      P_D7 | P_CS, 0, P_D6 | P_RS, 1},
        {"X=1 solta D7,CS",              0, P_D6 | P_RS, P_D7 | P_CS, 0},
        {"Y=1 solta D6,RS",              0, P_D7 | P_CS, P_D6 | P_RS, 0},
    };
    enum { NV = sizeof V / sizeof V[0] };
    static const uint32_t pins[4] = {P_D6, P_D7, P_RS, P_CS};
    static const char *pn[4] = {"D6", "D7", "RS", "CS"};
    long low[2][NV][4] = {{{0}}}, tot[2] = {0};
    long t0 = now_ms(); int ph_last = -1;
    for (;;) {
        long t = now_ms() - t0;
        if (t > 180000) break;
        int ph = (int)((t / 10000) % 2);
        if (ph != ph_last || (t % 1000) < 25) {
            rect(0, 0, W, H, RGB(0, 0, 0));
            text(&f22b, 200, 100, ph ? "SEGURE O DEDO" : "NAO TOQUE", ph ? C_OK : C_BAD, AL_C);
            char b[32]; snprintf(b, sizeof b, "%lds   (fim em %lds)", (10000 - t % 10000) / 1000, (180000 - t) / 1000);
            text(&f22b, 200, 140, b, C_TXT, AL_C);
            flush(); ph_last = ph;
        }
        for (int v = 0; v < NV; v++) {
            uint32_t r = tp_read(V[v].lo, V[v].hi, V[v].fl, V[v].ch);
            for (int k = 0; k < 4; k++) if (V[v].fl & pins[k]) if (!(r & pins[k])) low[ph][v][k]++;
        }
        tot[ph]++;
        msleep(15);
    }
    for (int v = 0; v < NV; v++) {
        printf("[scan] %-30s", V[v].n);
        for (int k = 0; k < 4; k++) if (V[v].fl & pins[k])
            printf("  %s baixo: solto %3ld%% / tocando %3ld%%", pn[k], 100 * low[0][v][k] / (tot[0] ? tot[0] : 1), 100 * low[1][v][k] / (tot[1] ? tot[1] : 1));
        printf("\n");
    }
    fflush(stdout);
}

static volatile int stop;
static void on_sig(int s) { (void)s; stop = 1; }

int main(int argc, char **argv) {
    const char *dir = "/tmp/cora";
    int probe = 0, use_touch = 1;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--dir") && i + 1 < argc) dir = argv[++i];
        else if (!strcmp(argv[i], "--touch-probe")) probe = 1;
        else if (!strcmp(argv[i], "--touch-ab")) probe = 2;
        else if (!strcmp(argv[i], "--touch-scan")) probe = 3;
        else if (!strcmp(argv[i], "--probe-ms") && i + 1 < argc) probe_ms = atol(argv[++i]);
        else if (!strcmp(argv[i], "--no-touch")) use_touch = 0;
    }
    signal(SIGINT, on_sig);
    signal(SIGTERM, on_sig);
#ifndef SIM
    setpriority(PRIO_PROCESS, 0, 5);
#endif              /* deixa folga para o resto do sistema */
    if (gpio_open()) return 1;
    pins_setup();
    lcd_init();
    colors();
    if (probe == 3) { touch_scan(); return 0; }
    if (probe == 2) { rect(0, 0, W, H, RGB(0, 0, 0)); flush(); touch_ab(); return 0; }
    if (probe) {
        rect(0, 0, W, H, RGB(0, 0, 0));
        text(&f22b, 200, 100, "TESTE DE TOQUE", C_OK, AL_C);
        text(&f12b, 200, 140, "toque e segure varias vezes", C_TXT, AL_C);
        flush();
        touch_probe();
        return 0;
    }
    if (!load_dir(dir)) {
        rect(0, 0, W, H, RGB(0, 0, 0));
        text(&f12b, 200, 120, "CORA: sem gravacoes em /tmp/cora", C_BAD, AL_C);
        flush();
        return 1;
    }
    if (use_touch) touch_calibrate();
    open_record(0);

    long last_ms = now_ms(), acc = 0, press_t0 = -1;
    int long_fired = 0, frames = 0;
    long stat_t = now_ms();
    while (!stop) {
        long nowv = now_ms(), dt = nowv - last_ms;
        last_ms = nowv;

        /* toque */
        if (use_touch) {
            static long last_hit = -100000;
            static int dot = -1;
            if (touched() || mid_hit) last_hit = nowv;
            mid_hit = 0;
            int down = nowv - last_hit < 200;      /* só solta após 200 ms sem sinal */
            if (down != dot) { if (!down) rect(282, 6, 12, 12, RGB(0, 0, 0)); dot = down; }
            touch_dot = down;
            if (down) dbg_down++;
            if (down && press_t0 < 0) { press_t0 = nowv; long_fired = 0; printf("[cora] toque: apertou\n"); fflush(stdout); }
            if (down && !long_fired && nowv - press_t0 >= 900) {
                long_fired = 1;
                if (gesture_hold()) continue;
            }
            if (!down && press_t0 >= 0) {
                long held = last_hit - press_t0;
                printf("[cora] toque: soltou apos %ld ms\n", held); fflush(stdout);
                press_t0 = -1;
                if (!long_fired) gesture_tap();
            }
        }

#ifndef SIM
        if ((frames & 3) == 0) poll_cmd();
#endif
        if (!paused) {
            acc += dt * R->fs * speed_x;                    /* avança em amostras, sem perder frações */
            long adv = acc / 1000;
            acc -= adv * 1000;
            t += adv;
            if (t >= (long)R->n - 1) { open_record(cur); continue; }
            count_until(t);
            int p = sweep_pos();
            if (sweep_start() != last_sweep || p < last_p) {
                draw_trace_full();
            } else if (p != last_p) {
                draw_cols(last_p - 1, p + GAP);
                draw_labels(last_p - 12, p + GAP);
                last_p = p;
            }
        } else {
            acc = 0;
        }
        draw_header(0);
        draw_footer(0);
        if (touch_dot) rect(282, 6, 12, 12, RGB(80, 255, 140));   /* bolinha: o toque foi sentido */
        flush();
        if (film_left > 0 && nowv >= film_next) {   /* sequência de quadros para animação */
            char nm[128]; snprintf(nm, sizeof nm, "%s/%03d.ppm", film_dir, film_n++);
            save_ppm(nm); film_left--; film_next = nowv + film_ms;
        }
#ifndef SIM
        if (use_touch && touch_raw()) { dbg_c++; mid_hit = 1; }   /* (c) logo após desenhar */
#endif
        frames++;
#ifdef SIM
        { static const long shots[] = {6000, 14100, 16500, 22000, 30000}; static int si = 0;
          if (si < 5 && nowv >= shots[si]) { char nm[32]; snprintf(nm, sizeof nm, "sim_%d.ppm", si); save_ppm(nm); si++; }
          if (nowv > 31000) break; }
#endif
        if (nowv - stat_t >= 10000) {
            printf("[cora] %d quadros/s  toque: a=%ld b=%ld c=%ld quadros_tocando=%ld\n", frames / 10, dbg_raw_nz, dbg_b, dbg_c, dbg_down); dbg_raw_nz = dbg_down = dbg_b = dbg_c = 0; fflush(stdout);
            frames = 0; stat_t = nowv;
        }
#ifndef SIM
        msleep(20);
        if (use_touch && touch_raw()) { dbg_b++; mid_hit = 1; }   /* (b) no meio da pausa */
        msleep(20);
#else
        msleep(40);
#endif
    }
    rect(0, 0, W, H, RGB(0, 0, 0));
    text(&f12b, 200, 124, "CORA parado", C_MUTE, AL_C);
    flush();
    return 0;
}

#ifdef SIM
/* roteiro: 13 s toque curto (pausa); 15-16.2 s segura (lupa); 20 s toque curto (fecha e continua);
   24-25.2 s segura rodando (próximo paciente) */
static int sim_touch(long ms) {
    return (ms >= 13000 && ms < 13150) || (ms >= 15000 && ms < 16200) || (ms >= 20000 && ms < 20150) ||
           (ms >= 24000 && ms < 25200);
}
#endif
