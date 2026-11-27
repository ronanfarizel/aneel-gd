"""Confere os agregados de data/processed contra a base crua.

Todos os totais precisam bater com diferença zero. Também lista quantas
linhas caíram em "Não informado" em cada categoria mapeada.
"""
from __future__ import annotations

from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / 'data' / 'raw' / 'gd.parquet'
PROC = ROOT / 'data' / 'processed'
TOL_KW = 1e-3


def main() -> None:
    raw = pl.scan_parquet(RAW)
    valid = raw.filter(pl.col('DthAtualizaCadastralEmpreend') >= pl.date(2000, 1, 1))
    ref = {
        'plants_all': raw.select(pl.len()).collect().item(),
        'kw_all': raw.select(pl.col('MdaPotenciaInstaladaKW').sum()).collect().item(),
        'plants_dated': valid.select(pl.len()).collect().item(),
        'kw_dated': valid.select(pl.col('MdaPotenciaInstaladaKW').sum()).collect().item(),
    }
    meta = pl.read_parquet(PROC / 'meta.parquet').row(0, named=True)
    monthly = pl.read_parquet(PROC / 'monthly.parquet').drop_nulls('month')
    checks = {
        'meta.plants = cru': (meta['plants'], ref['plants_all']),
        'meta.kw = cru': (meta['kw'], ref['kw_all']),
        'monthly.plants = cru com data': (monthly['plants'].sum(), ref['plants_dated']),
        'monthly.kw = cru com data': (monthly['kw'].sum(), ref['kw_dated']),
    }
    detail = pl.read_parquet(PROC / 'detail.parquet')
    checks['detail.plants = cru'] = (detail['plants'].sum(), ref['plants_all'])
    checks['detail.kw = cru'] = (detail['kw'].sum(), ref['kw_all'])
    # População: todo município da ANEEL precisa ter população do IBGE
    pop = pl.read_parquet(ROOT / 'data' / 'ref' / 'population.parquet')
    missing = detail.select('ibge').unique().join(pop, on='ibge', how='anti').height
    checks['municípios sem população IBGE'] = (missing, 0)

    failed = []
    for name, (got, exp) in checks.items():
        ok = abs(got - exp) <= TOL_KW
        print(f'{"OK " if ok else "ERRO"} {name}: {got:,.2f} x {exp:,.2f}')
        if not ok:
            failed.append(name)

    all_months = pl.read_parquet(PROC / 'monthly.parquet')
    for col in ('source', 'class', 'size', 'modality'):
        n = all_months.filter(pl.col(col) == 'Não informado')['plants'].sum()
        print(f'Não informado em {col}: {n:,}')
    if failed:
        raise RuntimeError(f'Validação falhou: {failed}')
    print('Tudo bate.')


if __name__ == '__main__':
    main()
