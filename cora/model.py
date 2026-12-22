"""Modelo baseline: rede convolucional 1D pequena + medidas de ritmo (RR).

A forma da onda entra na CNN; as 4 medidas RR entram direto na camada final.
(As extrassístoles supraventriculares têm forma quase normal: quem as entrega é o ritmo.)
Pequena de propósito: é o ponto de partida para o modelo que vai caber na LinkIt.
"""
import torch
from torch import nn

from .data import CLASSES, WIN


class BeatCNN(nn.Module):
    def __init__(self, n_classes: int = len(CLASSES), n_rr: int = 4, width: int = 16):
        super().__init__()
        w = width

        def block(cin, cout, k):
            return nn.Sequential(
                nn.Conv1d(cin, cout, k, padding=k // 2), nn.BatchNorm1d(cout), nn.ReLU(),
                nn.MaxPool1d(2))

        self.features = nn.Sequential(
            block(1, w, 7), block(w, w * 2, 5), block(w * 2, w * 2, 5), block(w * 2, w * 4, 3),
            nn.AdaptiveAvgPool1d(1), nn.Flatten())
        self.head = nn.Sequential(
            nn.Linear(w * 4 + n_rr, 32), nn.ReLU(), nn.Dropout(0.3), nn.Linear(32, n_classes))

    def forward(self, x, rr):
        # x: (batch, WIN)  rr: (batch, 4)
        z = self.features(x.unsqueeze(1))
        return self.head(torch.cat([z, rr], dim=1))


def n_params(m: nn.Module) -> int:
    return sum(p.numel() for p in m.parameters())


assert WIN == 256
