"""Manda o osciloscópio com IA para a tela da LinkIt (programa board/cora_tft rodando na placa).

O PC toca uma gravação real do MIT-BIH (paciente de teste, DS2), a IA classifica cada batimento,
e a tela 400x240 é desenhada aqui e enviada para a placa — só o pedaço que mudou em cada quadro.
Modo "varredura", como monitor de hospital: a linha avança da esquerda para a direita e apaga a antiga.

Uso:  python -m cora.tft_stream [--host 192.168.1.3] [--rec 200] [--speed 1] [--preview arq.png]
"""
import argparse
import os
import socket
import struct
import time

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont

from . import viz
from .data import DS2
from .model import BeatCNN

W, H = 400, 240
TR = (6, 22, 388, 140)          # x, y, largura, altura do traçado
WIN_S = 3.0
GAP = 10                        # pixels apagados à frente da linha

COL = {"N": (56, 224, 123), "S": (242, 201, 76), "V": (255, 90, 90), "F": (210, 123, 255)}
NAME = {"N": "NORMAL", "S": "SUPRAVENTRIC.", "V": "VENTRICULAR", "F": "FUSAO"}
TRACE = (61, 255, 143)

FONT_DIR = "C:/Windows/Fonts"


def font(size, bold=False):
    for name in (("consolab.ttf" if bold else "consola.ttf"), "DejaVuSansMono.ttf"):
        p = os.path.join(FONT_DIR, name)
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


F9, F10, F11, F12B, F22B = font(9), font(10), font(11), font(12, True), font(22, True)


def grid_background():
    im = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(im)
    x0, y0, w, h = TR
    d.rectangle([x0, y0, x0 + w - 1, y0 + h - 1], fill=(6, 20, 13))
    px_s = w / WIN_S
    for i in range(int(WIN_S / 0.2) + 1):
        x = int(round(x0 + i * 0.2 * px_s))
        if x < x0 + w:
            d.line([x, y0, x, y0 + h - 1], fill=(18, 59, 38) if i % 5 == 0 else (11, 37, 24))
    for y in range(y0, y0 + h, 14):
        d.line([x0, y, x0 + w - 1, y], fill=(11, 37, 24))
    d.rectangle([0, y0 + h + 4, W, H], fill=(10, 15, 12))
    return im


class Scope:
    def __init__(self, rec):
        self.load(rec)
        self.bg = grid_background()

    def load(self, rec):
        self.rec = rec
        self.sig = viz.signal(rec)
        self.beats = viz.beats(rec)
        self.bt = np.array([b["t"] for b in self.beats])
        self.fs = 360
        self.wsamp = int(WIN_S * self.fs)

    def y_of(self, v):
        x0, y0, w, h = TR
        mid = y0 + h * 0.58
        return int(np.clip(mid - v * 60 * (h / 260), y0 + 1, y0 + h - 2))

    def render(self, t):
        x0, y0, w, h = TR
        im = self.bg.copy()
        d = ImageDraw.Draw(im)
        start = t - (t % self.wsamp)                 # início da varredura atual
        p = int((t % self.wsamp) * w / self.wsamp)   # posição da linha
        cols = np.arange(w)
        base = np.where(cols <= p, start, start - self.wsamp)
        t_col = base + (cols * self.wsamp) // w
        visible = (cols <= p) | (cols > p + GAP)
        prev_y = None
        for c in range(w):
            tc = t_col[c]
            if not visible[c] or tc < 0:
                prev_y = None
                continue
            a, b = tc, min(len(self.sig), tc + max(1, self.wsamp // w))
            seg = self.sig[a:b]
            ylo, yhi = self.y_of(seg.max()), self.y_of(seg.min())
            if prev_y is not None:
                ylo, yhi = min(ylo, prev_y), max(yhi, prev_y)
            d.line([x0 + c, ylo, x0 + c, yhi], fill=TRACE)
            prev_y = (ylo + yhi) // 2
        # batimentos visíveis
        lo_t, hi_t = start - self.wsamp, t
        i0, i1 = np.searchsorted(self.bt, lo_t), np.searchsorted(self.bt, hi_t, side="right")
        for b in self.beats[i0:i1]:
            bb = b["t"]
            sweep_start = start if bb >= start else start - self.wsamp
            c = int((bb - sweep_start) * w / self.wsamp)
            if not (c <= p or c > p + GAP):
                continue
            x = x0 + c
            if b["ai"] != "N":
                d.rectangle([x - 13, y0, x + 13, y0 + 3], fill=COL[b["ai"]])
            d.text((x, y0 + 5), b["ai"], font=F12B, fill=COL[b["ai"]], anchor="mt")
            d.rectangle([x - 5, y0 + h - 13, x + 5, y0 + h - 2], fill=(0, 0, 0))
            d.text((x, y0 + h - 3), b["truth"], font=F9, fill=COL[b["truth"]], anchor="mb")
            if b["ai"] != b["truth"]:
                d.text((x + 9, y0 + 5), "x", font=F9, fill=(255, 255, 255), anchor="mt")
        # cabeçalho
        k = np.searchsorted(self.bt, t, side="right")
        bpm = None
        if k >= 3:
            j = max(0, k - 9)
            span = self.bt[k - 1] - self.bt[j]
            if span > 0:
                bpm = round(60 * self.fs * (k - 1 - j) / span)
        d.text((6, 3), "CORA", font=F12B, fill=TRACE)
        d.text((52, 4), f"PAC {self.rec}", font=F11, fill=(204, 238, 221))
        secs = t // self.fs
        d.text((122, 5), f"{secs // 60:02d}:{secs % 60:02d}", font=F10, fill=(119, 170, 136))
        d.text((394, 3), f"{bpm or '--'} BPM", font=F12B, fill=(255, 122, 122), anchor="ra")
        # rodapé
        fy = y0 + h + 4
        if k:
            b = self.beats[k - 1]
            alt = b["ai"] != "N"
            d.text((8, fy + 4), "ALTERADO" if alt else "NORMAL", font=F22B, fill=COL[b["ai"]])
            d.text((8, fy + 30), (f"{NAME[b['ai']]}  {round(b['conf'] * 100)}%" if alt
                                  else f"confianca {round(b['conf'] * 100)}%"), font=F11, fill=(184, 200, 192))
            med = "normal" if b["truth"] == "N" else f"alterado ({b['truth']})"
            d.text((8, fy + 45), f"medico: {med}", font=F10,
                   fill=(102, 204, 136) if b["ai"] == b["truth"] else (238, 136, 136))
        seen = self.beats[:k]
        n = len(seen)
        alt_n = sum(1 for b in seen if b["ai"] != "N")
        agree = sum(1 for b in seen if (b["ai"] == "N") == (b["truth"] == "N"))
        for i, s in enumerate([f"batimentos {n}", f"alterados {alt_n}",
                               f"concorda c/ medico {round(100 * agree / n) if n else 0}%"]):
            d.text((392, fy + 6 + 14 * i), s, font=F10, fill=(184, 200, 192), anchor="ra")
        d.text((200, H - 2), "EDUCACIONAL - NAO E DIAGNOSTICO", font=F9, fill=(107, 90, 58), anchor="mb")
        return im


def to565(im):
    a = np.asarray(im, dtype=np.uint16)
    return ((a[..., 0] & 0xF8) << 8) | ((a[..., 1] & 0xFC) << 3) | (a[..., 2] >> 3)


def dirty_rects(new, old, bands=((0, 20), (20, 164), (164, 240))):
    """Retângulos que mudaram, por faixa (cabeçalho / traçado / rodapé)."""
    if old is None:
        return [(0, 0, W, H)]
    out = []
    diff = new != old
    for y0, y1 in bands:
        sub = diff[y0:y1]
        if not sub.any():
            continue
        cols = np.where(sub.any(0))[0]
        rows = np.where(sub.any(1))[0]
        out.append((int(cols[0]), y0 + int(rows[0]), int(cols[-1] - cols[0] + 1), int(rows[-1] - rows[0] + 1)))
    return out


class Board:
    def __init__(self, host, port=8093):
        self.s = socket.create_connection((host, port), timeout=5)
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def blit(self, px, x, y, w, h):
        hdr = b"F" + struct.pack(">HHHH", x, y, w, h)
        self.s.sendall(hdr + px[y:y + h, x:x + w].astype(">u2").tobytes())

    def ping(self):
        self.s.sendall(b"P")
        return self.s.recv(1) == b"K"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="192.168.1.3")
    ap.add_argument("--model", default="runs/baseline")
    ap.add_argument("--rec", type=int, default=200)
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--start", type=float, default=0.0, help="segundo da gravação onde começar")
    ap.add_argument("--fps", type=float, default=15)
    ap.add_argument("--preview", help="só salva um quadro em PNG (não conecta na placa)")
    a = ap.parse_args(argv)

    m = BeatCNN()
    m.load_state_dict(torch.load(os.path.join(a.model, "model.pt"), map_location="cpu"))
    m.eval()
    viz.STATE["model"] = m
    if a.rec not in DS2:
        raise SystemExit("use um paciente de teste (DS2): " + ", ".join(map(str, DS2)))
    sc = Scope(a.rec)
    t0_sig = int(a.start * 360) + sc.wsamp + 10

    if a.preview:
        sc.render(t0_sig + 2 * 360).resize((W * 2, H * 2), Image.NEAREST).save(a.preview)
        print("prévia salva em", a.preview)
        return

    board = Board(a.host)
    print(f"[cora] conectado na placa {a.host} | paciente {a.rec} | Ctrl+C para parar")
    old = None
    t_wall0 = time.time()
    frames, sent, tstat = 0, 0, time.time()
    try:
        while True:
            t = t0_sig + int((time.time() - t_wall0) * 360 * a.speed)
            if t >= len(sc.sig) - 1:
                t_wall0 = time.time(); t = t0_sig; old = None
            px = to565(sc.render(t))
            for (x, y, w, h) in dirty_rects(px, old):
                board.blit(px, x, y, w, h)
                sent += w * h * 2
            old = px
            frames += 1
            if time.time() - tstat > 5:
                dt = time.time() - tstat
                print(f"[cora] {frames / dt:.1f} quadros/s, {sent / dt / 1024:.0f} KB/s")
                frames, sent, tstat = 0, 0, time.time()
            time.sleep(max(0, 1 / a.fps - 0.002))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
