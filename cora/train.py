"""Treina o baseline em DS1 e avalia em DS2 (pacientes que o modelo nunca viu).

Honestidade: DS2 não é usado para nada durante o treino (nem para escolher época).
Uso:  python -m cora.train [--epochs 12] [--out runs/baseline]
Roda no processador do PC ou no Colab (usa GPU se houver).
"""
import argparse
import json
import os
import time

import numpy as np
import torch
from torch import nn

from .data import CLASSES, DS1, DS2, FS, POST, PRE, WIN, load_split
from .metrics import format_report, report
from .model import BeatCNN, n_params


def prep_rr(rr: np.ndarray) -> np.ndarray:
    return np.clip(rr, 0, 3).astype(np.float32)


def augment(x: torch.Tensor) -> torch.Tensor:
    """Variações realistas: amplitude, ruído e pequeno deslocamento do pico."""
    b = x.shape[0]
    x = x * (0.8 + 0.4 * torch.rand(b, 1))
    x = x + 0.05 * torch.randn_like(x)
    shift = int(torch.randint(-5, 6, (1,)))
    return torch.roll(x, shift, dims=1)


def predict(model, x, rr, device, bs=2048):
    model.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(x), bs):
            xb = torch.from_numpy(x[i:i + bs]).to(device)
            rb = torch.from_numpy(rr[i:i + bs]).to(device)
            out.append(torch.softmax(model(xb, rb), 1).cpu().numpy())
    return np.concatenate(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--bs", type=int, default=256)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default="runs/baseline")
    a = ap.parse_args(argv)

    torch.manual_seed(a.seed); np.random.seed(a.seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    torch.set_num_threads(os.cpu_count() or 4)

    t0 = time.time()
    tr, te = load_split(DS1), load_split(DS2)
    print(f"dados: treino {len(tr.y)} batimentos (DS1), teste {len(te.y)} (DS2) "
          f"| {time.time() - t0:.1f}s")
    print("  treino por classe:", dict(zip(CLASSES, np.bincount(tr.y, minlength=4).tolist())))
    print("  teste  por classe:", dict(zip(CLASSES, np.bincount(te.y, minlength=4).tolist())))

    xtr, rtr, ytr = tr.x, prep_rr(tr.rr), tr.y
    xte, rte = te.x, prep_rr(te.rr)

    model = BeatCNN().to(device)
    print(f"modelo: {n_params(model)} parâmetros | dispositivo: {device}")

    counts = np.bincount(ytr, minlength=4).astype(float)
    w = (counts.sum() / np.maximum(counts, 1)) ** 0.5        # peso ~ 1/sqrt(frequência)
    loss_fn = nn.CrossEntropyLoss(weight=torch.tensor(w / w.mean(), dtype=torch.float32).to(device))
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=1e-3)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=a.lr, total_steps=a.epochs * ((len(ytr) + a.bs - 1) // a.bs))

    for ep in range(a.epochs):
        model.train()
        perm = np.random.permutation(len(ytr))
        tot, t1 = 0.0, time.time()
        for i in range(0, len(perm), a.bs):
            idx = perm[i:i + a.bs]
            xb = augment(torch.from_numpy(xtr[idx])).to(device)
            rb = torch.from_numpy(rtr[idx]).to(device)
            yb = torch.from_numpy(ytr[idx]).to(device)
            loss = loss_fn(model(xb, rb), yb)
            opt.zero_grad(); loss.backward(); opt.step(); sched.step()
            tot += loss.item() * len(idx)
        print(f"época {ep + 1:2d}/{a.epochs}  perda {tot / len(ytr):.4f}  ({time.time() - t1:.1f}s)")

    prob = predict(model, xte, rte, device)
    r = report(te.y, prob.argmax(1))
    print("\n=== TESTE em DS2 (pacientes nunca vistos) ===")
    print(format_report(r))

    os.makedirs(a.out, exist_ok=True)
    torch.save(model.state_dict(), os.path.join(a.out, "model.pt"))
    contract = {"fs": FS, "pre": PRE, "post": POST, "win": WIN, "classes": CLASSES,
                "lead": "MLII", "bandpass_hz": [0.5, 40.0], "beat_norm": "zscore",
                "rr_features": ["pre/local", "post/local", "pre_s", "post_s"],
                "rr_clip": [0, 3], "params": n_params(model)}
    with open(os.path.join(a.out, "contract.json"), "w", encoding="utf-8") as f:
        json.dump(contract, f, indent=2)
    with open(os.path.join(a.out, "report.json"), "w", encoding="utf-8") as f:
        json.dump({"args": vars(a), "test_DS2": r}, f, indent=2)
    print(f"\nsalvo em {a.out}/ (model.pt, contract.json, report.json) | total {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
