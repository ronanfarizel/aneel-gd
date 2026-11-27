"""Projeção da potência conectada por mês (modelo sazonal ingênuo).

Ideia: o mês M do próximo ano repete o mês M do último ano maduro, opcionalmente
multiplicado pela tendência recente (TREND_DAMPING). É simples, explicável e foi
conferida por backtest: o mesmo método é aplicado em datas passadas e o erro real
vira a faixa de incerteza.

Os últimos meses da base ficam subestimados (a distribuidora envia o cadastro com
atraso). Por isso eles são tratados como "provisórios": aparecem no gráfico, mas
não entram no ajuste do modelo.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import polars as pl

LAG_MONTHS = 3          # meses recentes considerados provisórios
HORIZON = 12            # meses projetados depois do último mês completo
BACKTEST_ORIGINS = 12   # quantas datas passadas usar no backtest
GROWTH_CLIP = (0.5, 1.5)
# 1 = aplica a tendência inteira; 0 = só repete o último ano maduro.
# Escolhido por backtest (27/11/2026): erro médio do total de 12 meses no Brasil
# 0 → 12,1% | 0,5 → 22,4% | 1 → 34,4%. A tendência piora porque o mercado
# mudou de regime em 2023 (Lei 14.300), e a tendência passada não se repete.
TREND_DAMPING = 0.0
BAND_QUANTILE = 0.8


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


@dataclass
class Forecast:
    table: pl.DataFrame       # month, kind (real/provisório/projeção), kw, lo, hi
    next12_kw: float          # total projetado para os próximos 12 meses
    next12_lo: float
    next12_hi: float
    growth: float             # tendência usada (1,10 = +10%)
    backtest_mape: float      # erro médio do total de 12 meses no backtest (%)


def _predict(hist: dict[date, float], end: date, steps: int) -> dict[date, float]:
    """Projeta `steps` meses depois de `end` usando só o histórico até `end`."""
    base = sum(hist.get(add_months(end, -i), 0.0) for i in range(12))
    prev = sum(hist.get(add_months(end, -i), 0.0) for i in range(12, 24))
    g = min(max(base / prev, GROWTH_CLIP[0]), GROWTH_CLIP[1]) if prev else 1.0
    g = g ** TREND_DAMPING
    known = {k: v for k, v in hist.items() if k <= end}
    out = {}
    for k in range(1, steps + 1):
        mth = add_months(end, k)
        ref = add_months(mth, -12)
        out[mth] = known.get(ref, out.get(ref, 0.0)) * g
    return out


def forecast(monthly: pl.DataFrame, last_full: date) -> Forecast | None:
    """`monthly` precisa ter as colunas month e kw (já filtradas)."""
    s = monthly.filter(pl.col('month') <= last_full).group_by('month').agg(pl.col('kw').sum())
    hist = dict(zip(s['month'].to_list(), s['kw'].to_list()))
    if not hist:
        return None
    start = min(hist)
    mature_end = add_months(last_full, -LAG_MONTHS)
    # Preenche meses sem conexão com zero
    m = start
    while m <= last_full:
        hist.setdefault(m, 0.0)
        m = add_months(m, 1)
    months_mature = sum(1 for k in hist if k <= mature_end)
    if months_mature < 24 + BACKTEST_ORIGINS + 12:
        return None

    # Backtest: erro do total de 12 meses e erro por mês
    total_err, month_err = [], []
    for i in range(12, 12 + BACKTEST_ORIGINS):
        origin = add_months(mature_end, -i)
        pred = _predict(hist, origin, 12)
        real_total = sum(hist[k] for k in pred)
        if real_total:
            total_err.append(abs(sum(pred.values()) / real_total - 1))
        month_err += [abs(v / hist[k] - 1) for k, v in pred.items() if hist[k]]
    month_err.sort()
    band = month_err[int(BAND_QUANTILE * (len(month_err) - 1))] if month_err else 0.0
    total_band = sorted(total_err)[int(BAND_QUANTILE * (len(total_err) - 1))] if total_err else 0.0

    steps = LAG_MONTHS + HORIZON
    pred = _predict(hist, mature_end, steps)
    base = sum(hist[add_months(mature_end, -i)] for i in range(12))
    prev = sum(hist[add_months(mature_end, -i)] for i in range(12, 24))
    growth = min(max(base / prev, GROWTH_CLIP[0]), GROWTH_CLIP[1]) if prev else 1.0

    rows = [(k, 'real', v, None, None) for k, v in sorted(hist.items()) if k <= mature_end]
    rows += [(k, 'provisório', hist[k], None, None) for k in sorted(hist) if k > mature_end]
    rows += [(k, 'projeção', v, v * (1 - band), v * (1 + band)) for k, v in sorted(pred.items())]
    table = pl.DataFrame(rows, orient='row', schema={
        'month': pl.Date, 'kind': pl.String, 'kw': pl.Float64, 'lo': pl.Float64, 'hi': pl.Float64})

    nxt = [v for k, v in pred.items() if k > last_full]
    total = sum(nxt)
    return Forecast(
        table=table,
        next12_kw=total,
        next12_lo=total * (1 - total_band),
        next12_hi=total * (1 + total_band),
        growth=growth,
        backtest_mape=100 * sum(total_err) / len(total_err) if total_err else float('nan'),
    )
