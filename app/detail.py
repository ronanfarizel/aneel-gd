"""Página de detalhe: uma distribuidora, um município ou um estado, com exportação."""
from __future__ import annotations

import plotly.express as px
import polars as pl
import streamlit as st

from common import CLASS_COLORS, PALETTE, fmt_int, fmt_num, fmt_power, footer, load

data = load()
detail, meta = data['detail'], data['meta']
pop_mun = data['population'].select('ibge', 'population')
pop_uf = data['pop_uf']
y_min = int(detail['year'].drop_nulls().min())
y_max = int(detail['year'].drop_nulls().max())

st.title('🔎 Detalhe')

# ---------- escolha ----------
c1, c2, c3 = st.columns([1, 2, 2])
level = c1.radio('Analisar por', ['Distribuidora', 'Município', 'Estado'])
period = c3.slider('Ano de conexão', y_min, y_max, (y_min, y_max))
det = detail.filter(pl.col('year').is_between(*period) | (pl.col('year').is_null() & (period == (y_min, y_max))))

if level == 'Distribuidora':
    opts = (detail.group_by('utility', 'utility_name').agg(pl.col('kw').sum()).sort('kw', descending=True)
            .with_columns((pl.col('utility') + ' · ' + pl.col('utility_name').str.to_titlecase()).alias('label')))
    choice = c2.selectbox('Distribuidora (ordenadas por potência)', opts['label'].to_list())
    key = opts.filter(pl.col('label') == choice)['utility'][0]
    sel = det.filter(pl.col('utility') == key)
    population = None
elif level == 'Município':
    opts = (detail.group_by('ibge', 'municipality', 'uf').agg(pl.col('kw').sum()).sort('kw', descending=True)
            .with_columns((pl.col('municipality') + ' (' + pl.col('uf') + ')').alias('label')))
    choice = c2.selectbox('Município (ordenados por potência; digite para buscar)', opts['label'].to_list())
    key = opts.filter(pl.col('label') == choice)['ibge'][0]
    sel = det.filter(pl.col('ibge') == key)
    population = pop_mun.filter(pl.col('ibge') == key)['population'].sum()
else:
    opts = detail.group_by('uf').agg(pl.col('kw').sum()).sort('kw', descending=True)
    choice = c2.selectbox('Estado (ordenados por potência)', opts['uf'].to_list())
    key = choice
    sel = det.filter(pl.col('uf') == key)
    population = pop_uf.filter(pl.col('uf') == key)['population'].sum()

if sel.is_empty():
    st.warning('Sem usinas nesse período.')
    st.stop()

# ---------- cards ----------
kw, plants = sel['kw'].sum(), sel['plants'].sum()
k = st.columns(5)
k[0].metric('Usinas', fmt_int(plants))
k[1].metric('Potência instalada', fmt_power(kw))
k[2].metric('UCs com crédito', fmt_int(sel['uc_credit'].sum()))
k[3].metric('Potência média por usina', f'{fmt_num(kw / plants)} kW')
if population:
    per_cap = kw / population * 1000
    if level == 'Município':
        all_mun = (det.group_by('ibge').agg(pl.col('kw').sum()).join(pop_mun, on='ibge')
                   .with_columns((pl.col('kw') / pl.col('population') * 1000).alias('pc')))
        rank = all_mun.filter(pl.col('pc') > per_cap).height + 1
        k[4].metric('kW por mil habitantes', fmt_num(per_cap),
                    help=f'{fmt_int(population)} habitantes (IBGE). Posição no Brasil: '
                         f'{fmt_int(rank)}º de {fmt_int(all_mun.height)} municípios.')
    else:
        k[4].metric('kW por mil habitantes', fmt_num(per_cap), help=f'{fmt_int(population)} habitantes (IBGE)')
else:
    k[4].metric('Municípios atendidos com GD', fmt_int(sel['ibge'].n_unique()))

# ---------- evolução por ano e classe ----------
st.subheader('Potência conectada por ano e classe de consumo')
ev = (sel.drop_nulls('year').group_by('year', 'class').agg((pl.col('kw').sum() / 1e3).alias('MW'))
      .sort('year').to_pandas())
fe = px.bar(ev, x='year', y='MW', color='class', color_discrete_map=CLASS_COLORS,
            category_orders={'class': list(CLASS_COLORS)}, labels={'year': '', 'class': 'Classe'})
fe.update_layout(height=400, margin=dict(l=0, r=0, t=10, b=0), legend=dict(orientation='h', y=1.15, title=''),
                 yaxis=dict(tickformat=',.0f'), xaxis=dict(dtick=1))
st.plotly_chart(fe, use_container_width=True)

left, right = st.columns(2)
for col, field, title in ((left, 'modality', 'Por modalidade'), (right, 'source', 'Por fonte')):
    with col:
        st.subheader(title)
        d = sel.group_by(field).agg((pl.col('kw').sum() / 1e3).alias('MW')).sort('MW', descending=True).to_pandas()
        f = px.pie(d, names=field, values='MW', hole=0.55, color_discrete_sequence=PALETTE)
        f.update_layout(height=320, margin=dict(l=0, r=0, t=0, b=0))
        st.plotly_chart(f, use_container_width=True)

# ---------- tabela + exportação ----------
if level == 'Município':
    st.subheader('Distribuidoras que atendem o município')
    group = ['utility', 'utility_name']
else:
    st.subheader('Municípios')
    group = ['ibge', 'municipality', 'uf']
table = (sel.group_by(group).agg(pl.col('plants').sum().alias('usinas'), (pl.col('kw').sum() / 1e3).alias('MW'),
                                 pl.col('uc_credit').sum().alias('ucs_com_credito'))
         .sort('MW', descending=True))
if 'ibge' in group:
    table = (table.join(pop_mun, on='ibge', how='left')
             .with_columns((pl.col('MW') * 1e6 / pl.col('population')).round(1).alias('kw_por_mil_hab'))
             .rename({'population': 'habitantes'}))
table = table.with_columns(pl.col('MW').round(2)).rename({
    k: v for k, v in {
        'utility': 'Sigla', 'utility_name': 'Distribuidora', 'ibge': 'Código IBGE', 'municipality': 'Município',
        'uf': 'UF', 'usinas': 'Usinas', 'ucs_com_credito': 'UCs com crédito', 'habitantes': 'Habitantes',
        'kw_por_mil_hab': 'kW por mil hab.'}.items() if k in table.columns})
st.dataframe(table, use_container_width=True, hide_index=True, height=min(400, 38 + 35 * table.height))

safe = str(key).replace(' ', '_')
d1, d2 = st.columns(2)
d1.download_button('⬇️ Baixar esta tabela (CSV)', table.write_csv(separator=';').encode('utf-8-sig'),
                   file_name=f'gd_{level.lower()}_{safe}_resumo.csv', mime='text/csv')
d2.download_button('⬇️ Baixar dados detalhados (CSV)',
                   sel.with_columns(pl.col('kw').round(2)).write_csv(separator=';').encode('utf-8-sig'),
                   file_name=f'gd_{level.lower()}_{safe}_detalhado.csv', mime='text/csv',
                   help='Por ano, município, distribuidora, fonte, classe, porte e modalidade')

footer(meta)
