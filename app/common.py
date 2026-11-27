"""Funções e constantes compartilhadas pelas páginas do painel."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import plotly.graph_objects as go
import plotly.io as pio
import polars as pl
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data' / 'processed'
REF = ROOT / 'data' / 'ref'
SOURCE_URL = 'https://dadosabertos.aneel.gov.br/dataset/relacao-de-empreendimentos-de-geracao-distribuida'
ACCENT = '#F5A524'
BLUE = '#3B82F6'
PALETTE = [ACCENT, BLUE, '#10B981', '#8B5CF6', '#EF4444', '#94A3B8']
# Cores fixas por classe, para a mesma classe ter a mesma cor em todos os gráficos
CLASS_COLORS = {
    'Residencial': '#10B981', 'Residencial baixa renda': '#6EE7B7', 'Comercial': ACCENT,
    'Rural': '#EF4444', 'Industrial': '#64748B', 'Poder público': BLUE, 'Serviço público': '#8B5CF6',
    'Iluminação pública': '#EAB308', 'Consumo próprio': '#EC4899', 'Não informado': '#CBD5E1',
}

UF_CODE = {
    'RO': 11, 'AC': 12, 'AM': 13, 'RR': 14, 'PA': 15, 'AP': 16, 'TO': 17, 'MA': 21, 'PI': 22,
    'CE': 23, 'RN': 24, 'PB': 25, 'PE': 26, 'AL': 27, 'SE': 28, 'BA': 29, 'MG': 31, 'ES': 32,
    'RJ': 33, 'SP': 35, 'PR': 41, 'SC': 42, 'RS': 43, 'MS': 50, 'MT': 51, 'GO': 52, 'DF': 53,
}


def setup_page(title: str) -> None:
    st.set_page_config(page_title=title, page_icon='☀️', layout='wide')
    # Números no padrão brasileiro (1.234,5) em todos os gráficos
    tpl = go.layout.Template(pio.templates['plotly'])
    tpl.layout.separators = ',.'
    pio.templates['br'] = tpl
    pio.templates.default = 'plotly+br'


@st.cache_data
def load() -> dict[str, pl.DataFrame]:
    data = {n: pl.read_parquet(DATA / f'{n}.parquet') for n in ('monthly', 'detail', 'meta')}
    pop = pl.read_parquet(REF / 'population.parquet')
    data['population'] = pop
    data['pop_uf'] = (
        pop.with_columns((pl.col('ibge') // 100_000).alias('uf_code'))
        .group_by('uf_code').agg(pl.col('population').sum())
        .join(pl.DataFrame({'uf': list(UF_CODE), 'uf_code': list(UF_CODE.values())}), on='uf_code')
    )
    return data


@st.cache_data
def uf_geojson() -> dict:
    """Malha das UFs do IBGE com os anéis invertidos.

    O IBGE segue a RFC 7946 (contorno externo no sentido anti-horário), mas o
    Plotly/d3-geo espera o sentido horário; sem inverter, o mapa pinta o
    "mundo menos o Brasil".
    """
    import json
    geo = json.loads((REF / 'uf.geojson').read_text(encoding='utf-8'))
    for feat in geo['features']:
        g = feat['geometry']
        polys = g['coordinates'] if g['type'] == 'MultiPolygon' else [g['coordinates']]
        for poly in polys:
            for ring in poly:
                ring.reverse()
    return geo


def last_full_month(meta: pl.DataFrame) -> date:
    """Último mês completo: o mês da última conexão registrada ainda está pela metade."""
    last = meta['last_connection'][0]
    return (last.replace(day=1) - timedelta(days=1)).replace(day=1)


def pick(df: pl.DataFrame, col: str, chosen: list) -> pl.DataFrame:
    return df.filter(pl.col(col).is_in(chosen)) if chosen else df


def _br(x: str) -> str:
    return x.replace(',', 'X').replace('.', ',').replace('X', '.')


def fmt_int(x: float) -> str:
    return _br(f'{x:,.0f}')


def fmt_num(x: float, d: int = 1) -> str:
    return _br(f'{x:,.{d}f}')


def fmt_power(kw: float) -> str:
    if abs(kw) >= 1e6:
        return _br(f'{kw / 1e6:,.2f} GW')
    if abs(kw) >= 1e3:
        return _br(f'{kw / 1e3:,.1f} MW')
    return _br(f'{kw:,.0f} kW')


def footer(meta: pl.DataFrame) -> None:
    m = meta.row(0, named=True)
    st.caption(
        f'Fonte: [ANEEL, dados abertos]({SOURCE_URL}), base de {m["base_date"]:%d/%m/%Y}; população: IBGE. '
        f'{fmt_int(m["plants_without_date"])} usinas sem data de conexão válida ficam fora dos filtros por período. '
        'Dados pessoais (CPF/CNPJ, nome do titular e CEP) foram removidos no ETL.'
    )
