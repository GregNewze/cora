"""Métricas no padrão AAMI: sensibilidade (Se) e valor preditivo positivo (+P) por classe,
mais a visão binária "normal vs. alterado"."""
import numpy as np

from .data import CLASSES


def confusion(y_true, y_pred, k: int = len(CLASSES)) -> np.ndarray:
    m = np.zeros((k, k), dtype=int)
    for t, p in zip(y_true, y_pred):
        m[t, p] += 1
    return m


def report(y_true, y_pred) -> dict:
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    m = confusion(y_true, y_pred)
    per = {}
    for i, c in enumerate(CLASSES):
        tp = m[i, i]
        se = tp / m[i].sum() if m[i].sum() else float("nan")
        pp = tp / m[:, i].sum() if m[:, i].sum() else float("nan")
        per[c] = {"Se": float(se), "+P": float(pp), "n": int(m[i].sum())}
    bt, bp = y_true != 0, y_pred != 0          # alterado = qualquer coisa que não N
    tp = int((bt & bp).sum()); tn = int((~bt & ~bp).sum())
    fp = int((~bt & bp).sum()); fn = int((bt & ~bp).sum())
    return {
        "accuracy": float((y_true == y_pred).mean()),
        "per_class": per,
        "binary": {
            "accuracy": (tp + tn) / len(y_true),
            "sensitivity": tp / (tp + fn) if tp + fn else float("nan"),
            "specificity": tn / (tn + fp) if tn + fp else float("nan"),
            "ppv": tp / (tp + fp) if tp + fp else float("nan"),
        },
        "confusion": m.tolist(),
    }


def format_report(r: dict) -> str:
    lines = [f"acurácia (4 classes): {r['accuracy']:.3f}"]
    b = r["binary"]
    lines.append(f"normal vs. alterado: acurácia {b['accuracy']:.3f} | sensibilidade {b['sensitivity']:.3f}"
                 f" | especificidade {b['specificity']:.3f} | VPP {b['ppv']:.3f}")
    for c, v in r["per_class"].items():
        lines.append(f"  {c}: Se {v['Se']:.3f}  +P {v['+P']:.3f}  (n={v['n']})")
    lines.append("matriz de confusão (linha = verdade, coluna = previsto, ordem N S V F):")
    for row in r["confusion"]:
        lines.append("  " + " ".join(f"{x:6d}" for x in row))
    return "\n".join(lines)
