"""Gera as figuras do README: docs/img/banner.svg e docs/img/fluxo.svg.

O traçado do banner é um trecho real do paciente 200 (MIT-BIH), lido de board/dados/200.bin
(gerado por cora.export_board). As ilustrações da placa e da tela são desenhadas aqui, e a tela
mostra uma captura real do app (docs/img/monitor.png).

Uso:  python tools/make_diagrams.py
"""
import base64
import os
import struct

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG = os.path.join(ROOT, "docs", "img")

BG = "#07100b"
PANEL = "#0c1912"
GRID = "#11291b"
GRID5 = "#1a3d28"
TRACE = "#3ee08a"
TXT = "#d5e6dc"
MUTE = "#7fa892"
DIM = "#4d6b5a"
AMBER = "#f2c94c"
RED = "#ff6b6b"
PURPLE = "#d27bff"
FONT = "font-family=\"'IBM Plex Mono','JetBrains Mono',ui-monospace,SFMono-Regular,Menlo,Consolas,monospace\""


def load(rec):
    d = open(os.path.join(ROOT, "board", "dados", f"{rec}.bin"), "rb").read()
    _, fs, ns, nb = struct.unpack("<HHII", d[5:17])
    s = np.frombuffer(d[17:17 + ns], np.int8).astype(float)
    b = np.frombuffer(d[17 + ns:17 + ns + nb * 8],
                      dtype=[("t", "<u4"), ("ai", "u1"), ("tr", "u1"), ("c", "u1"), ("p", "u1")])
    return fs, s, b


def grid(x, y, w, h, step):
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{PANEL}"/>']
    for i, gx in enumerate(np.arange(x, x + w + 0.1, step)):
        out.append(f'<line x1="{gx:.1f}" y1="{y}" x2="{gx:.1f}" y2="{y + h}" stroke="{GRID5 if i % 5 == 0 else GRID}" stroke-width="1"/>')
    for i, gy in enumerate(np.arange(y, y + h + 0.1, step)):
        out.append(f'<line x1="{x}" y1="{gy:.1f}" x2="{x + w}" y2="{gy:.1f}" stroke="{GRID5 if i % 5 == 0 else GRID}" stroke-width="1"/>')
    return "\n".join(out)


def banner():
    W, H = 1280, 400
    fs, s, b = load(200)
    centro = 108533                                   # um ventricular que a IA acertou
    a0, a1 = centro - int(2.1 * fs), centro + int(2.1 * fs)
    seg = s[a0:a1]
    gx, gy, gw, gh = 0, 0, W, H
    ybase, esc = 250, 1.15
    pts = " ".join(f"{gx + i * gw / len(seg):.1f},{ybase - v * esc:.1f}" for i, v in enumerate(seg))
    letras = []
    cor = {0: TRACE, 1: AMBER, 2: RED, 3: PURPLE}
    nome = "NSVF"
    for bb in b[(b["t"] > a0 + 20) & (b["t"] < a1 - 20)]:
        x = gx + (bb["t"] - a0) * gw / len(seg)
        c = cor[int(bb["ai"])]
        letras.append(f'<text x="{x:.1f}" y="{ybase - 120}" fill="{c}" font-size="20" font-weight="700" text-anchor="middle" {FONT}>{nome[bb["ai"]]}</text>')
        if bb["ai"]:
            letras.append(f'<rect x="{x - 26:.1f}" y="{ybase - 150}" width="52" height="5" rx="2" fill="{c}"/>')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
<defs>
  <clipPath id="r"><rect width="{W}" height="{H}" rx="18"/></clipPath>
  <linearGradient id="fade" x1="0" x2="1" y1="0" y2="0">
    <stop offset="0" stop-color="{BG}" stop-opacity="1"/>
    <stop offset="0.42" stop-color="{BG}" stop-opacity="0.55"/>
    <stop offset="0.62" stop-color="{BG}" stop-opacity="0"/>
  </linearGradient>
  <filter id="glow" x="-5%" y="-20%" width="110%" height="140%">
    <feGaussianBlur stdDeviation="3.5" result="b"/>
    <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
  </filter>
</defs>
<g clip-path="url(#r)">
  {grid(gx, gy, gw, gh, 16)}
  <polyline points="{pts}" fill="none" stroke="{TRACE}" stroke-width="2.6" stroke-linejoin="round" filter="url(#glow)"/>
  {''.join(letras)}
  <rect width="{W}" height="{H}" fill="url(#fade)"/>
  <text x="64" y="150" fill="{TXT}" font-size="92" font-weight="700" letter-spacing="6" {FONT}>CORA</text>
  <text x="68" y="200" fill="{MUTE}" font-size="25" {FONT}>osciloscópio de ECG com IA</text>
  <text x="68" y="234" fill="{MUTE}" font-size="25" {FONT}>numa LinkIt Smart 7688</text>
  <g {FONT} font-size="15">
    <rect x="68" y="282" width="138" height="34" rx="17" fill="none" stroke="{GRID5}" stroke-width="1.5"/>
    <text x="137" y="304" fill="{TXT}" text-anchor="middle">C na placa</text>
    <rect x="216" y="282" width="150" height="34" rx="17" fill="none" stroke="{GRID5}" stroke-width="1.5"/>
    <text x="291" y="304" fill="{TXT}" text-anchor="middle">PyTorch no PC</text>
    <rect x="376" y="282" width="122" height="34" rx="17" fill="none" stroke="{GRID5}" stroke-width="1.5"/>
    <text x="437" y="304" fill="{TXT}" text-anchor="middle">MIT-BIH</text>
  </g>
  <text x="{W - 30}" y="{H - 26}" fill="{DIM}" font-size="14" text-anchor="end" {FONT}>paciente 200 · MIT-BIH · 4 s · a letra é a resposta da IA</text>
</g>
</svg>
'''


def png_b64(name):
    return base64.b64encode(open(os.path.join(IMG, name), "rb").read()).decode()


def card(x, y, w, h, n, titulo, linhas, icone):
    t = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{PANEL}" stroke="{GRID5}" stroke-width="1.5"/>',
         f'<circle cx="{x + 26}" cy="{y + 28}" r="13" fill="none" stroke="{TRACE}" stroke-width="1.5"/>',
         f'<text x="{x + 26}" y="{y + 33}" fill="{TRACE}" font-size="14" font-weight="700" text-anchor="middle" {FONT}>{n}</text>',
         f'<text x="{x + 50}" y="{y + 34}" fill="{TXT}" font-size="21" font-weight="700" {FONT}>{titulo}</text>',
         icone]
    for i, l in enumerate(linhas):
        t.append(f'<text x="{x + 20}" y="{y + 162 + i * 26}" fill="{MUTE}" font-size="17" {FONT}>{l}</text>')
    return "\n".join(t)


def seta(x1, y1, x2, y2, rotulo="", ry=-10, cor=TRACE):
    t = [f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{cor}" stroke-width="2" marker-end="url(#ponta)"/>']
    if rotulo:
        t.append(f'<text x="{(x1 + x2) / 2}" y="{(y1 + y2) / 2 + ry}" fill="{MUTE}" font-size="15" text-anchor="middle" {FONT}>{rotulo}</text>')
    return "\n".join(t)


def icone_banco(cx, cy):
    return f'''<g fill="none" stroke="{TRACE}" stroke-width="2">
  <ellipse cx="{cx}" cy="{cy - 22}" rx="34" ry="10"/>
  <path d="M{cx - 34} {cy - 22} v44 a34 10 0 0 0 68 0 v-44"/>
  <path d="M{cx - 34} {cy} a34 10 0 0 0 68 0"/>
  <polyline points="{cx - 22},{cy + 34} {cx - 12},{cy + 34} {cx - 6},{cy + 20} {cx},{cy + 46} {cx + 6},{cy + 30} {cx + 22},{cy + 30}" stroke="{TRACE}" stroke-width="1.6"/>
</g>'''


def icone_rede(cx, cy):
    camadas = [3, 5, 5, 2]
    out = ['<g>']
    xs = [cx - 54 + i * 36 for i in range(4)]
    pos = [[(xs[i], cy - (n - 1) * 11 + k * 22) for k in range(n)] for i, n in enumerate(camadas)]
    for i in range(3):
        for (x1, y1) in pos[i]:
            for (x2, y2) in pos[i + 1]:
                out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{GRID5}" stroke-width="1"/>')
    for i, camada in enumerate(pos):
        for (x, y) in camada:
            c = RED if (i == 3 and y > cy) else TRACE
            out.append(f'<circle cx="{x}" cy="{y}" r="5.5" fill="{PANEL}" stroke="{c}" stroke-width="2"/>')
    out.append('</g>')
    return "\n".join(out)


def icone_arquivo(cx, cy):
    return f'''<g fill="none" stroke="{TRACE}" stroke-width="2">
  <path d="M{cx - 28} {cy - 40} h38 l18 18 v62 h-56 z"/>
  <path d="M{cx + 10} {cy - 40} v18 h18"/>
  <polyline points="{cx - 20},{cy + 8} {cx - 10},{cy + 8} {cx - 5},{cy - 6} {cx},{cy + 22} {cx + 5},{cy + 2} {cx + 20},{cy + 2}" stroke-width="1.6"/>
  <text x="{cx}" y="{cy + 34}" fill="{MUTE}" stroke="none" font-size="11" text-anchor="middle" {FONT}>.bin</text>
</g>'''


def linkit(x, y):
    """LinkIt Smart 7688 desenhada: placa estreita com duas fileiras de pinos, blindagem do MT7688,
    micro-USB numa ponta e antena na outra."""
    w, h = 300, 112
    t = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="7" fill="#1b2433" stroke="#33415a" stroke-width="1.5"/>']
    for i in range(15):                               # pinos
        px = x + 34 + i * 16
        for py in (y + 8, y + h - 18):
            t.append(f'<rect x="{px}" y="{py}" width="10" height="10" rx="2" fill="#0d1118" stroke="#c9a54a" stroke-width="1.4"/>')
            t.append(f'<circle cx="{px + 5}" cy="{py + 5}" r="1.8" fill="#c9a54a"/>')
    t.append(f'<rect x="{x + 92}" y="{y + 30}" width="96" height="52" rx="4" fill="#aeb7c2" stroke="#8a94a1" stroke-width="1.5"/>')
    t.append(f'<text x="{x + 140}" y="{y + 61}" fill="#3a4350" font-size="13" font-weight="700" text-anchor="middle" {FONT}>MT7688</text>')
    t.append(f'<rect x="{x + 200}" y="{y + 38}" width="36" height="22" rx="2" fill="#11161f" stroke="#3b465a"/>')
    t.append(f'<rect x="{x + 200}" y="{y + 64}" width="22" height="14" rx="2" fill="#11161f" stroke="#3b465a"/>')
    t.append(f'<rect x="{x - 6}" y="{y + 42}" width="26" height="28" rx="3" fill="#c7ced6" stroke="#8a94a1"/>')
    t.append(f'<rect x="{x + 250}" y="{y + 36}" width="36" height="40" rx="3" fill="#2b3446" stroke="#4a5670"/>')
    t.append(f'<path d="M{x + 256} {y + 46} h24 v6 h-24 v6 h24 v6 h-24" fill="none" stroke="#c9a54a" stroke-width="1.6"/>')
    t.append(f'<circle cx="{x + 44}" cy="{y + 56}" r="4" fill="{TRACE}"/>')
    t.append(f'<circle cx="{x + 60}" cy="{y + 56}" r="4" fill="{AMBER}" opacity="0.8"/>')
    return "\n".join(t)


def tela(x, y):
    """Painel de 3,5" desenhado, com uma captura real do app na área útil."""
    sw, sh = 400, 240
    pad = 18
    t = [f'<rect x="{x}" y="{y}" width="{sw + 2 * pad}" height="{sh + 2 * pad + 22}" rx="14" fill="#101418" stroke="#2c343c" stroke-width="2"/>',
         f'<image x="{x + pad}" y="{y + pad}" width="{sw}" height="{sh}" href="data:image/png;base64,{png_b64("monitor.png")}" preserveAspectRatio="none"/>',
         f'<rect x="{x + pad}" y="{y + pad}" width="{sw}" height="{sh}" fill="none" stroke="#000" stroke-width="2"/>',
         f'<text x="{x + pad + sw / 2}" y="{y + sh + 2 * pad + 8}" fill="{MUTE}" font-size="15" text-anchor="middle" {FONT}>ST7793 · 400×240 · toque resistivo</text>']
    return "\n".join(t)


def fluxo():
    W, H = 1200, 830
    o = [f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
<defs>
  <marker id="ponta" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
    <path d="M0 0 L10 5 L0 10 z" fill="{TRACE}"/>
  </marker>
  <marker id="pontaA" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
    <path d="M0 0 L10 5 L0 10 z" fill="{AMBER}"/>
  </marker>
</defs>
<rect width="{W}" height="{H}" rx="18" fill="{BG}"/>''']
    o.append(f'<text x="40" y="52" fill="{MUTE}" font-size="15" letter-spacing="3" {FONT}>NO PC · UMA VEZ</text>')
    o.append(f'<line x1="200" y1="47" x2="{W - 40}" y2="47" stroke="{GRID}" stroke-width="1.5"/>')
    cw, ch, cy = 330, 280, 76
    xs = [40, 435, 830]
    o.append(card(xs[0], cy, cw, ch, 1, "MIT-BIH",
                  ["48 ECGs de meia hora", "360 amostras por segundo", "cada batimento anotado por", "cardiologistas"], icone_banco(xs[0] + cw / 2, cy + 92)))
    o.append(card(xs[1], cy, cw, ch, 2, "Treino",
                  ["filtro 0,5–40 Hz, recorte", "CNN 1D + ritmo (RR)", "16.708 parâmetros", "treina em 22 pacientes"], icone_rede(xs[1] + cw / 2, cy + 92)))
    o.append(card(xs[2], cy, cw, ch, 3, "Exporta",
                  ["classifica os outros 22", "1 arquivo por paciente:", "sinal + resposta da IA", "+ anotação do médico"], icone_arquivo(xs[2] + cw / 2, cy + 90)))
    o.append(seta(xs[0] + cw + 8, cy + 92, xs[1] - 10, cy + 92, "DS1"))
    o.append(seta(xs[1] + cw + 8, cy + 92, xs[2] - 10, cy + 92, "DS2"))
    # descida até a placa
    o.append(f'<path d="M{xs[2] + cw / 2} {cy + ch + 6} V{cy + ch + 46} H{300} V{cy + ch + 116}" fill="none" stroke="{TRACE}" stroke-width="2" stroke-dasharray="7 6" marker-end="url(#ponta)"/>')
    o.append(f'<rect x="{(xs[2] + cw / 2 + 300) / 2 - 150}" y="{cy + ch + 33}" width="300" height="26" rx="13" fill="{BG}"/>')
    o.append(f'<text x="{(xs[2] + cw / 2 + 300) / 2}" y="{cy + ch + 51}" fill="{MUTE}" font-size="16" text-anchor="middle" {FONT}>ssh pelo Wi-Fi · 100 KB/s · /tmp</text>')
    y2 = 476
    o.append(f'<text x="40" y="{y2 - 14}" fill="{MUTE}" font-size="15" letter-spacing="3" {FONT}>NA PLACA · SEM PC</text>')
    o.append(f'<line x1="232" y1="{y2 - 19}" x2="{W - 40}" y2="{y2 - 19}" stroke="{GRID}" stroke-width="1.5"/>')
    lx, ly = 66, y2 + 36
    o.append(linkit(lx, ly))
    o.append(f'<text x="{lx}" y="{ly + 146}" fill="{TXT}" font-size="18" font-weight="700" {FONT}>LinkIt Smart 7688</text>')
    o.append(f'<text x="{lx}" y="{ly + 174}" fill="{MUTE}" font-size="16" {FONT}>MIPS 580 MHz · 128 MB · OpenWrt</text>')
    o.append(f'<text x="{lx}" y="{ly + 200}" fill="{MUTE}" font-size="16" {FONT}>cora_app: C, só inteiros</text>')
    o.append(f'<text x="{lx}" y="{ly + 226}" fill="{MUTE}" font-size="16" {FONT}>22 quadros/s, CPU ~0,3</text>')
    tx, ty = 690, y2 - 2
    o.append(tela(tx, ty))
    # setas placa <-> tela
    ax1, ax2 = lx + 310, tx - 12
    o.append(seta(ax1, ly + 34, ax2, ly + 34, "pixels: GPIO 8 bits", ry=-12))
    o.append(f'<line x1="{ax2}" y1="{ly + 84}" x2="{ax1}" y2="{ly + 84}" stroke="{AMBER}" stroke-width="2" marker-end="url(#pontaA)"/>')
    o.append(f'<text x="{(ax1 + ax2) / 2}" y="{ly + 108}" fill="{MUTE}" font-size="15" text-anchor="middle" {FONT}>toque: RS, D6, D7</text>')
    o.append("</svg>")
    return "\n".join(o)


if __name__ == "__main__":
    open(os.path.join(IMG, "banner.svg"), "w", encoding="utf-8").write(banner())
    open(os.path.join(IMG, "fluxo.svg"), "w", encoding="utf-8").write(fluxo())
    print("ok")
