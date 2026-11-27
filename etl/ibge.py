"""Baixa as bases de referência do IBGE usadas no painel.

- População estimada por município (agregado 6579, variável 9324, período mais recente)
- Malha dos estados em GeoJSON (qualidade mínima, para o mapa coroplético)

São arquivos pequenos e mudam uma vez por ano, por isso ficam versionados em data/ref/.
"""
from __future__ import annotations

from pathlib import Path

import polars as pl
import requests

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / 'data' / 'ref'
API = 'https://servicodados.ibge.gov.br/api/v3'
POP_AGG, POP_VAR = 6579, 9324


def latest_period() -> str:
    r = requests.get(f'{API}/agregados/{POP_AGG}/periodos', timeout=60)
    r.raise_for_status()
    return max(r.json(), key=lambda p: int(p['id']))['id']


def population(period: str) -> pl.DataFrame:
    url = f'{API}/agregados/{POP_AGG}/periodos/{period}/variaveis/{POP_VAR}'
    r = requests.get(url, params={'localidades': 'N6[all]'}, timeout=120)
    r.raise_for_status()
    series = r.json()[0]['resultados'][0]['series']
    return pl.DataFrame({
        'ibge': [int(s['localidade']['id']) for s in series],
        'population': [int(s['serie'][period]) for s in series],
    }).with_columns(pl.lit(int(period)).alias('pop_year'))


def uf_geojson() -> bytes:
    r = requests.get(f'{API}/malhas/paises/BR', timeout=120, params={
        'formato': 'application/vnd.geo+json', 'qualidade': 'minima', 'intrarregiao': 'UF'})
    r.raise_for_status()
    return r.content


def main() -> None:
    REF.mkdir(parents=True, exist_ok=True)
    period = latest_period()
    pop = population(period)
    pop.write_parquet(REF / 'population.parquet')
    print(f'  data/ref/population.parquet: {pop.height:,} municípios, ano {period}, '
          f'total {pop["population"].sum():,} habitantes')
    geo = uf_geojson()
    (REF / 'uf.geojson').write_bytes(geo)
    print(f'  data/ref/uf.geojson: {len(geo) / 1e3:.0f} KB')


if __name__ == '__main__':
    main()
