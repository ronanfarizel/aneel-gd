"""Baixa a versão mais recente da base de Geração Distribuída da ANEEL.

Consulta a API CKAN do portal de dados abertos, acha o recurso em Parquet
e só baixa de novo se o arquivo local estiver desatualizado.
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import requests

API = 'https://dadosabertos.aneel.gov.br/api/3/action/package_show'
DATASET_ID = 'relacao-de-empreendimentos-de-geracao-distribuida'
RAW = Path(__file__).resolve().parents[1] / 'data' / 'raw' / 'gd.parquet'
CHUNK = 1 << 20


def find_parquet() -> dict:
    """Retorna o recurso Parquet do dataset (url, size, last_modified)."""
    r = requests.get(API, params={'id': DATASET_ID}, timeout=60)
    r.raise_for_status()
    for res in r.json()['result']['resources']:
        if (res.get('format') or '').upper() == 'PARQUET':
            return res
    raise RuntimeError('Recurso Parquet não encontrado no dataset da ANEEL')


def is_current(res: dict) -> bool:
    if not RAW.exists():
        return False
    remote = datetime.fromisoformat(res['last_modified'])
    local = datetime.fromtimestamp(RAW.stat().st_mtime)
    return RAW.stat().st_size == int(res['size']) and local >= remote


def download(res: dict) -> None:
    RAW.parent.mkdir(parents=True, exist_ok=True)
    tmp = RAW.with_suffix('.part')
    with requests.get(res['url'], stream=True, timeout=300) as r:
        r.raise_for_status()
        with open(tmp, 'wb') as f:
            for chunk in r.iter_content(CHUNK):
                f.write(chunk)
    if tmp.stat().st_size != int(res['size']):
        raise RuntimeError(f'Tamanho baixado {tmp.stat().st_size} != esperado {res["size"]}')
    tmp.replace(RAW)


def main() -> None:
    res = find_parquet()
    print(f'ANEEL: {res["name"]} | {int(res["size"]) / 1e6:.1f} MB | atualizado em {res["last_modified"][:10]}')
    if is_current(res) and '--force' not in sys.argv:
        print(f'Já está atualizado: {RAW}')
        return
    download(res)
    print(f'Salvo: {RAW} ({RAW.stat().st_size:,} bytes)')


if __name__ == '__main__':
    main()
