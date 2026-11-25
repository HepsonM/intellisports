"""Motor de avaliação (Fase 3): backtest com margem real, CLV, calibração, walk-forward, pré-registro e N.

Regra de ouro do pacote: nenhum modelo vê o futuro. O motor entrega a cada modelo só o que existia antes do apito
(`engine.py`), liquida as apostas pelo placar (`settlement.py`) e mede contra o próprio mercado (`metrics.py`).
"""
