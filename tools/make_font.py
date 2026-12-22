"""Gera board/font.h: glifos ASCII 32..126 com alfa de 4 bits, a partir da IBM Plex Mono (SIL OFL 1.1, tools/fonts).

Uso:  python tools/make_font.py board/font.h
"""
import os
import sys
from PIL import Image, ImageDraw, ImageFont

FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
SIZES = [("f10", "IBMPlexMono-Regular.ttf", 10), ("f12b", "IBMPlexMono-Bold.ttf", 12), ("f22b", "IBMPlexMono-Bold.ttf", 21)]
out = ["/* gerado por tools/make_font.py a partir da IBM Plex Mono (SIL Open Font License 1.1, ver tools/fonts/OFL.txt) — não editar */", "#include <stdint.h>",
       "typedef struct { uint8_t w, h, adv; int8_t top; const uint8_t *a; } font_t; /* a: alfa 0..15 por pixel */"]
for name, file, size in SIZES:
    f = ImageFont.truetype(os.path.join(FONTS, file), size)
    asc, desc = f.getmetrics()
    H = asc + desc
    adv = int(round(f.getlength("M")))
    data = []
    for ch in range(32, 127):
        im = Image.new("L", (adv, H), 0)
        ImageDraw.Draw(im).text((0, 0), chr(ch), font=f, fill=255)
        data += [v >> 4 for v in im.getdata()]
    packed = [(data[i] << 4) | (data[i + 1] if i + 1 < len(data) else 0) for i in range(0, len(data), 2)]
    out.append(f"static const uint8_t {name}_a[] = {{" + ",".join(map(str, packed)) + "};")
    out.append(f"static const font_t {name} = {{ {adv}, {H}, {adv}, {asc}, {name}_a }};")
open(sys.argv[1], "w").write("\n".join(out) + "\n")
print("ok", [s[2] for s in SIZES])
