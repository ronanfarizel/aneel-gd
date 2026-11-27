# ☀️ Geração Distribuída no Brasil: ETL, Dashboard e Projeção

Painel interativo sobre as **4,7 milhões de usinas de micro e minigeração distribuída** (principalmente painéis solares em casas, comércios e fazendas) conectadas às distribuidoras de energia do Brasil. Ele cruza os dados abertos da ANEEL com a população do IBGE e projeta os próximos 12 meses.

**[▶ Abrir o painel online](https://gd-brasil.streamlit.app)** · Dados: [ANEEL](https://dadosabertos.aneel.gov.br/dataset/relacao-de-empreendimentos-de-geracao-distribuida) e [IBGE](https://servicodados.ibge.gov.br/api/docs/agregados)

![Visão geral](docs/prints/01-visao-geral.jpg)

## Perguntas que o painel responde
- Quanto a geração distribuída já soma no país, e quanto deve entrar nos próximos 12 meses?
- Onde ela está mais presente **em relação à população** (kW por mil habitantes), e onde ainda há espaço?
- Quais municípios e distribuidoras concentram mais usinas?
- Quem está gerando (residências, comércios, área rural, indústria) e como usa o crédito (na própria unidade, em autoconsumo remoto ou em geração compartilhada)?
- Para uma distribuidora, município ou estado específico: como evoluiu e quais são os números? A página **Detalhe** responde isso e permite exportar em CSV.

## Páginas
| Página | Conteúdo |
|---|---|
| **Visão geral** | Cards, evolução mensal com projeção, mapa por estado (potência ou per capita), classes, top municípios (total ou per capita), top distribuidoras, modalidade e porte. Filtros de período, UF, fonte e classe. |
| **Detalhe** | Escolha uma distribuidora, um município ou um estado: cards (com kW por habitante e posição no ranking nacional), evolução por ano e classe, modalidade, fonte, tabela e **exportação em CSV**. |

![Mapa e classes](docs/prints/02-mapa-classes.jpg)
![Detalhe](docs/prints/03-detalhe.jpg)

## Arquitetura
```
API CKAN ANEEL ──► etl/download.py ──► data/raw/gd.parquet (≈108 MB, 4,7 mi linhas)
API IBGE ───────► etl/ibge.py ──────► data/ref/ (população por município, malha das UFs)
                                             │
                                             ▼
                                      etl/build.py  (Polars, modo lazy)
                     limpeza · padronização · remoção de dados pessoais · agregação
                                             │
                                             ▼
                           data/processed/*.parquet (≈2 MB no total)
                                             │
                     ┌───────────────────────┼─────────────────────────┐
                     ▼                       ▼                         ▼
          app/ (Streamlit + Plotly)   app/forecast.py          etl/validate.py
            2 páginas, filtros      projeção + backtest   totais = base crua (diferença zero)
```

### Destaques técnicos
- **Download incremental:** consulta a API CKAN e só baixa de novo quando a ANEEL publica uma versão nova. Confere o tamanho do arquivo baixado.
- **ETL em Polars (modo lazy):** processa 4,7 milhões de registros em cerca de 15 segundos num notebook comum. Ele:
  - trata as datas inválidas (marcadores como 01/01/1900);
  - padroniza os códigos de classe;
  - traduz as siglas de fonte;
  - remove duplicados.
- **LGPD:** CPF/CNPJ, nome do titular e CEP são descartados já na leitura. Nenhum dado pessoal vai para os agregados nem para o painel.
- **Cruzamento com o IBGE:** 100% dos municípios da ANEEL casam com a população estimada pelo IBGE, e isso é conferido no `validate.py`.
- **Validação automática:** usinas e potência de todos os agregados batem com a base crua, com diferença zero.
- **Painel leve:** lê cerca de 2 MB de agregados, abre na hora e pode ser hospedado de graça.

## Como a projeção funciona
1. **Meses provisórios:** as distribuidoras enviam parte dos cadastros com atraso, então os **3 meses mais recentes** ficam subestimados. Eles aparecem no gráfico como "provisórios" e não entram no ajuste.
2. **Modelo sazonal ingênuo:** cada mês projetado repete o mesmo mês do último ano completo. É simples, explicável e respeita a sazonalidade.
3. **Escolha por backtest:** o modelo foi aplicado em 12 datas passadas e comparado com o que de fato aconteceu. Erro médio do total de 12 meses no Brasil:

   | Variante | Erro médio |
   |---|---|
   | Repete o último ano (escolhida) | **12,1%** |
   | Com metade da tendência recente | 22,4% |
   | Com a tendência recente inteira | 34,4% |

   Aplicar a tendência piora o resultado porque o mercado mudou de regime em 2023 (Lei 14.300). Isso mostra que o modelo mais simples, quando testado, pode ser o melhor.
4. **Faixa provável:** vem do erro real observado no backtest (percentil 80), e não de uma suposição estatística.

A projeção respeita os filtros de UF, fonte e classe, e o backtest roda de novo para cada combinação.

## Como rodar
```bash
python -m venv .venv
.venv\Scripts\activate          # Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt

python etl/download.py          # base mais recente da ANEEL
python etl/ibge.py              # população e malha do IBGE
python etl/build.py             # gera data/processed/
python etl/validate.py          # confere os números
streamlit run app/streamlit_app.py
```

## Observações sobre os dados
- A data usada é a de conexão ou atualização cadastral informada pela distribuidora. **69 usinas** não têm data válida e ficam fora dos filtros por período, mas entram nos totais gerais.
- A população é a estimativa mais recente do IBGE (agregado 6579).

## Tecnologias
Python · Polars · Parquet · Streamlit · Plotly · APIs CKAN (ANEEL) e IBGE

---
Projeto de portfólio de **Ronan Farizel**: pipelines de dados, automação e dashboards. [LinkedIn](https://www.linkedin.com/in/ronan-farizel-150060249/) · [Workana](https://www.workana.com/freelancer/c19c6a152585b8f8b28140e07f2552ec)
