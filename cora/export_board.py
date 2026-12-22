"""Exporta gravações de teste (DS2) já classificadas pela IA para o formato que a placa lê.

Formato .bin (little-endian):
  "CORA1" | rec:u16 | fs:u16 | nsamp:u32 | nbeats:u32
  amostras: int8[nsamp]  (mV * 60, já filtradas)
  batimentos: nbeats x (t:u32, ia:u8, medico:u8, confianca:u8 0..100, pad:u8)   classes 0=N 1=S 2=V 3=F

Uso:  python -m cora.export_board [--recs 200 232 233 213 100] [--out board/dados]
"""
import argparse
import os
import struct

import numpy as np
import torch

from . import viz
from .data import CLASSES
from .model import BeatCNN


def export(rec: int, path: str) -> int:
    sig = viz.signal(rec)
    bt = viz.beats(rec)
    s8 = np.clip(np.round(sig * 60), -127, 127).astype(np.int8)
    with open(path, "wb") as f:
        f.write(b"CORA1" + struct.pack("<HHII", rec, 360, len(s8), len(bt)))
        f.write(s8.tobytes())
        for b in bt:
            f.write(struct.pack("<IBBBB", b["t"], CLASSES.index(b["ai"]), CLASSES.index(b["truth"]),
                                int(round(b["conf"] * 100)), 0))
    return os.path.getsize(path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--recs", type=int, nargs="+", default=[200, 232, 233, 213, 100])
    ap.add_argument("--model", default="runs/baseline")
    ap.add_argument("--out", default="board/dados")
    a = ap.parse_args(argv)
    m = BeatCNN()
    m.load_state_dict(torch.load(os.path.join(a.model, "model.pt"), map_location="cpu"))
    m.eval()
    viz.STATE["model"] = m
    os.makedirs(a.out, exist_ok=True)
    for r in a.recs:
        n = export(r, os.path.join(a.out, f"{r}.bin"))
        print(f"{r}.bin  {n / 1024:.0f} KB")


if __name__ == "__main__":
    main()
