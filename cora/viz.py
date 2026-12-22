"""Osciloscópio com IA no navegador: simula a tela 400x240 da LinkIt.

Toca uma gravação real do MIT-BIH (paciente de teste, DS2) e mostra, batimento a batimento,
o que a IA disse e o que os cardiologistas anotaram.

Uso:  python -m cora.viz [--model runs/baseline] [--port 8092]
Abra  http://localhost:8092/
"""
import argparse
import json
import os
import warnings
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import numpy as np
import torch

from .data import CLASSES, DS2, FS, bandpass, load_record
from .model import BeatCNN
from .train import predict, prep_rr

ROOT = "data/mitdb"
HERE = os.path.dirname(__file__)
STATE = {"model": None}


@lru_cache(maxsize=4)
def signal(rec: int) -> np.ndarray:
    import wfdb
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    r = wfdb.rdrecord(os.path.join(ROOT, str(rec)))
    lead = r.sig_name.index("MLII") if "MLII" in r.sig_name else 0
    return bandpass(r.p_signal[:, lead]).astype(np.float32)


@lru_cache(maxsize=8)
def beats(rec: int) -> list:
    b = load_record(rec, ROOT)
    prob = predict(STATE["model"], b.x, prep_rr(b.rr), "cpu")
    return [{"t": int(p), "truth": CLASSES[int(y)], "ai": CLASSES[int(pr.argmax())],
             "conf": round(float(pr.max()), 3)}
            for p, y, pr in zip(b.pos, b.y, prob)]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/":
                with open(os.path.join(HERE, "viz.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if u.path == "/api/records":
                return self._send(200, json.dumps({"records": DS2, "fs": FS}))
            if u.path == "/api/record":
                rec = int(q["rec"])
                if rec not in DS2:
                    return self._send(400, '{"erro":"só pacientes de teste (DS2)"}')
                sig = signal(rec)
                bt = beats(rec)
                # sinal em 8 bits relativos (envio leve): escala fixa em mV
                scaled = np.clip(np.round(sig * 60), -127, 127).astype(np.int8)
                return self._send(200, json.dumps({
                    "rec": rec, "fs": FS, "n": int(len(sig)), "scale": 60,
                    "sig": scaled.tolist(), "beats": bt}))
            return self._send(404, '{"erro":"não achei"}')
        except Exception as e:  # noqa: BLE001
            return self._send(500, json.dumps({"erro": str(e)}))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="runs/baseline")
    ap.add_argument("--port", type=int, default=8092)
    a = ap.parse_args(argv)
    m = BeatCNN()
    m.load_state_dict(torch.load(os.path.join(a.model, "model.pt"), map_location="cpu"))
    m.eval()
    STATE["model"] = m
    srv = ThreadingHTTPServer(("0.0.0.0", a.port), Handler)
    print(f"[cora] osciloscópio no ar: http://localhost:{a.port}/  (Ctrl+C para parar)")
    srv.serve_forever()


if __name__ == "__main__":
    main()
