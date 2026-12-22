# Cora — osciloscópio com IA (ECG) na LinkIt

Projeto educacional e de portfólio. **Não é dispositivo médico; não serve para diagnóstico.**

Design: `docs/2026-12-22-cora-design.md`.

## Rodar
```
pip install -r requirements.txt          # torch pode ser a versão só-CPU
python -c "import wfdb; wfdb.dl_database('mitdb','data/mitdb')"   # ~90 MB
python -m cora.train                     # Fase 0: treina em DS1, testa em DS2 (~5 min CPU)
python -m cora.viz                       # osciloscópio no navegador: http://localhost:8092/
python -m unittest discover -s tests -t .
```

## Estado
- Fase 0 (baseline CNN+RR): ver `docs/resultados/`.
- Visualização: simulação da tela 400x240 da LinkIt no navegador (`cora/viz.html`),
  base para o desenho que vai para o ST7793.
