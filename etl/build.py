"""ETL da base de Geração Distribuída (GD) da ANEEL.

Lê o Parquet cru (~4,7 milhões de usinas), limpa e padroniza, remove dados
pessoais (CPF/CNPJ, nome do titular, CEP) e grava agregados pequenos em
data/processed/, que o dashboard lê.

Saídas:
- monthly.parquet       mês × UF × fonte × classe × porte × modalidade
- detail.parquet       ano × município × distribuidora × fonte × classe × porte × modalidade
- meta.parquet          data da base e totais para validação
"""
from __future__ import annotations

import time
import traceback
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / 'data' / 'raw' / 'gd.parquet'
OUT = ROOT / 'data' / 'processed'

# Datas antes disso são marcadores de "sem data" (ex.: 1900-01-01)
MIN_VALID_DATE = pl.date(2000, 1, 1)

SOURCE_MAP = {
    'UFV': 'Solar',
    'EOL': 'Eólica',
    'CGH': 'Hídrica',
    'UTE': 'Térmica',
}

CLASS_MAP = {
    'RE': 'Residencial',
    'REBR': 'Residencial baixa renda',
    'CO': 'Comercial',
    'RU': 'Rural',
    'IN': 'Industrial',
    'PP': 'Poder público',
    'SP': 'Serviço público',
    'IP': 'Iluminação pública',
    'CPR': 'Consumo próprio',
}

MODALITY_MAP = {
    'Geracao na propria UC': 'Na própria unidade',
    'Auto consumo remoto': 'Autoconsumo remoto',
    'Compartilhada': 'Geração compartilhada',
    'Condomínio': 'Condomínio',
}

METRICS = [
    pl.len().alias('plants'),
    pl.col('kw').sum().alias('kw'),
    pl.col('uc_credit').sum().alias('uc_credit'),
]


def load() -> pl.LazyFrame:
    """Lê o cru, padroniza e já descarta as colunas com dado pessoal."""
    lf = pl.scan_parquet(RAW)
    date = pl.col('DthAtualizaCadastralEmpreend')
    return lf.select(
        pl.col('DatGeracaoConjuntoDados').alias('base_date'),
        pl.col('CodEmpreendimento').alias('plant_id'),
        pl.when(date >= MIN_VALID_DATE).then(date).otherwise(None).alias('date'),
        pl.col('SigUF').alias('uf'),
        pl.col('NomRegiao').alias('region'),
        pl.col('CodMunicipioIbge').alias('ibge'),
        pl.col('NomMunicipio').alias('municipality'),
        pl.col('SigAgente').alias('utility'),
        pl.col('NomAgente').alias('utility_name'),
        pl.col('SigTipoGeracao').replace_strict(SOURCE_MAP, default='Não informado').alias('source'),
        pl.col('CodClasseConsumo').str.strip_chars().replace_strict(CLASS_MAP, default='Não informado').alias('class'),
        pl.col('DscPorte').replace_strict(
            {'Microgeracao': 'Micro (até 75 kW)', 'Minigeracao': 'Mini (75 kW a 5 MW)'}, default='Não informado'
        ).alias('size'),
        pl.col('DscModalidadeHabilitado').replace_strict(MODALITY_MAP, default='Não informado').alias('modality'),
        pl.col('SigTipoConsumidor').fill_null('Não informado').alias('consumer_type'),
        pl.col('MdaPotenciaInstaladaKW').alias('kw'),
        pl.col('QtdUCRecebeCredito').fill_null(0).alias('uc_credit'),
    ).unique(subset='plant_id', keep='first')


def save(df: pl.DataFrame, name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    df.write_parquet(path, compression='zstd')
    print(f'  {path.relative_to(ROOT)}: {df.height:,} linhas, {path.stat().st_size / 1e6:.2f} MB')


def build_monthly(lf: pl.LazyFrame) -> pl.DataFrame:
    return (
        lf.with_columns(pl.col('date').dt.truncate('1mo').alias('month'))
        .group_by('month', 'uf', 'region', 'source', 'class', 'size', 'modality', 'consumer_type')
        .agg(METRICS)
        .sort('month', 'uf')
        .collect()
    )


def build_detail(lf: pl.LazyFrame) -> pl.DataFrame:
    """Base da página de detalhe: ano × município × distribuidora × categorias."""
    return (
        lf.with_columns(pl.col('date').dt.year().alias('year'))
        .group_by('year', 'uf', 'ibge', 'municipality', 'utility', 'utility_name',
                  'source', 'class', 'size', 'modality')
        .agg(METRICS)
        .sort('year', 'uf', 'municipality')
        .collect()
    )


def build_meta(lf: pl.LazyFrame) -> pl.DataFrame:
    return lf.select(
        pl.col('base_date').max(),
        pl.col('date').max().alias('last_connection'),
        pl.len().alias('plants'),
        pl.col('kw').sum(),
        pl.col('uc_credit').sum(),
        pl.col('date').null_count().alias('plants_without_date'),
    ).collect()


def main() -> None:
    t0 = time.perf_counter()
    if not RAW.exists():
        raise FileNotFoundError(f'{RAW} não existe. Rode antes: python etl/download.py')
    lf = load().cache()
    steps = {
        'monthly.parquet': build_monthly,
        'detail.parquet': build_detail,
        'meta.parquet': build_meta,
    }
    failed = []
    for name, fn in steps.items():
        try:
            save(fn(lf), name)
        except Exception:
            traceback.print_exc()
            failed.append(name)
    print(f'Tempo: {time.perf_counter() - t0:.1f} s')
    if failed:
        raise RuntimeError(f'Falharam: {", ".join(failed)}')


if __name__ == '__main__':
    main()
