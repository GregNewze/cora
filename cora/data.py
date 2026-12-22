"""Leitura do MIT-BIH e recorte de batimentos.

Contrato do sinal (o que a placa vai consumir depois):
- derivação MLII, 360 Hz, filtrada passa-faixa 0.5-40 Hz;
- cada batimento = janela de WIN amostras em volta do pico R (PRE antes, POST depois),
  normalizada (média 0, desvio 1);
- mais 4 medidas de ritmo (RR) relativas ao ritmo local do próprio paciente.

Classes seguem o padrão AAMI (EC57), o usado na literatura:
  N = normal (e bloqueios de ramo), S = supraventricular, V = ventricular, F = fusão.
"normal vs. alterado" = N vs. (S, V, F).
"""
from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np
from scipy.signal import butter, filtfilt

FS = 360
PRE, POST = 90, 166          # 0,25 s antes do R e 0,46 s depois
WIN = PRE + POST             # 256 amostras
CLASSES = ["N", "S", "V", "F"]

# símbolo de anotação do MIT-BIH -> classe AAMI
AAMI = {
    "N": "N", "L": "N", "R": "N", "e": "N", "j": "N",
    "A": "S", "a": "S", "J": "S", "S": "S",
    "V": "V", "E": "V",
    "F": "F",
}

# Divisão inter-paciente de de Chazal (2004). Pacientes com marca-passo (102, 104, 107, 217)
# ficam de fora, como manda a AAMI.
DS1 = [101, 106, 108, 109, 112, 114, 115, 116, 118, 119, 122, 124, 201, 203, 205, 207,
       208, 209, 215, 220, 223, 230]
DS2 = [100, 103, 105, 111, 113, 117, 121, 123, 200, 202, 210, 212, 213, 214, 219, 221,
       222, 228, 231, 232, 233, 234]


def bandpass(sig: np.ndarray, fs: int = FS, lo: float = 0.5, hi: float = 40.0) -> np.ndarray:
    b, a = butter(3, [lo / (fs / 2), hi / (fs / 2)], btype="band")
    return filtfilt(b, a, sig)


def normalize_beat(beat: np.ndarray) -> np.ndarray:
    return (beat - beat.mean()) / (beat.std() + 1e-6)


def rr_features(r_peaks: np.ndarray, fs: int = FS, local_n: int = 10) -> np.ndarray:
    """Para cada pico R: [pré-RR/local, pós-RR/local, pré-RR (s), pós-RR (s)].

    'local' = média dos últimos `local_n` intervalos RR, o que torna as medidas relativas
    ao ritmo do próprio paciente (essencial para generalizar entre pessoas).
    Primeiro/último batimento não têm vizinho: recebem NaN e são descartados.
    """
    r = np.asarray(r_peaks, dtype=float)
    rr = np.diff(r) / fs
    n = len(r)
    pre = np.full(n, np.nan)
    post = np.full(n, np.nan)
    pre[1:] = rr
    post[:-1] = rr
    local = np.full(n, np.nan)
    for i in range(1, n):
        lo = max(0, i - local_n)
        local[i] = rr[lo:i].mean()
    return np.stack([pre / local, post / local, pre, post], axis=1)


@dataclass
class Beats:
    x: np.ndarray        # (n, WIN) float32
    rr: np.ndarray       # (n, 4) float32
    y: np.ndarray        # (n,) int64, índice em CLASSES
    record: np.ndarray   # (n,) int, número do paciente
    pos: np.ndarray      # (n,) int, amostra do pico R na gravação


def segment(sig: np.ndarray, r_peaks, symbols) -> Beats:
    """Recorta batimentos de um sinal já filtrado. Ignora símbolos fora da AAMI."""
    r_peaks = np.asarray(r_peaks)
    keep = np.array([s in AAMI for s in symbols])
    r_peaks, symbols = r_peaks[keep], [s for s, k in zip(symbols, keep) if k]
    feats = rr_features(r_peaks)
    xs, rrs, ys, ps = [], [], [], []
    for i, (p, s) in enumerate(zip(r_peaks, symbols)):
        if p - PRE < 0 or p + POST > len(sig) or np.isnan(feats[i]).any():
            continue
        xs.append(normalize_beat(sig[p - PRE:p + POST]))
        rrs.append(feats[i])
        ys.append(CLASSES.index(AAMI[s]))
        ps.append(p)
    return Beats(
        x=np.asarray(xs, dtype=np.float32).reshape(-1, WIN),
        rr=np.asarray(rrs, dtype=np.float32).reshape(-1, 4),
        y=np.asarray(ys, dtype=np.int64),
        record=np.zeros(len(ys), dtype=int),
        pos=np.asarray(ps, dtype=int),
    )


def load_record(rec: int, root: str = "data/mitdb") -> Beats:
    import warnings
    import wfdb
    warnings.filterwarnings("ignore", category=DeprecationWarning, module="cora.data")
    path = os.path.join(root, str(rec))
    r = wfdb.rdrecord(path)
    lead = r.sig_name.index("MLII") if "MLII" in r.sig_name else 0
    sig = bandpass(r.p_signal[:, lead])
    ann = wfdb.rdann(path, "atr")
    b = segment(sig, ann.sample, ann.symbol)
    b.record[:] = rec
    return b


def concat(parts: list[Beats]) -> Beats:
    return Beats(*(np.concatenate([getattr(p, f) for p in parts])
                   for f in ("x", "rr", "y", "record", "pos")))


def load_split(records, root: str = "data/mitdb", cache: str | None = "data/cache") -> Beats:
    parts = []
    for rec in records:
        f = os.path.join(cache, f"{rec}.npz") if cache else None
        if f and os.path.exists(f):
            d = np.load(f)
            parts.append(Beats(d["x"], d["rr"], d["y"], d["record"], d["pos"]))
            continue
        b = load_record(rec, root)
        if f:
            os.makedirs(cache, exist_ok=True)
            np.savez(f, x=b.x, rr=b.rr, y=b.y, record=b.record, pos=b.pos)
        parts.append(b)
    return concat(parts)
