"""Painel de Geração Distribuída no Brasil (dados abertos ANEEL): visão geral."""
from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import polars as pl
import streamlit as st

from common import (ACCENT, BLUE, CLASS_COLORS, PALETTE, SOURCE_URL, UF_CODE, fmt_int, fmt_num, fmt_power, footer,
                    last_full_month, load, pick, uf_geojson)
from forecast import LAG_MONTHS, forecast

TOP_N = 15
MIN_POP_PER_CAPITA = 50_000

data = load()
monthly, detail, meta = data['monthly'], data['detail'], data['meta']
m = meta.row(0, named=True)
last_full = last_full_month(meta)
years = monthly.drop_nulls('month')['month'].dt.year()
y_min, y_max = int(years.min()), int(years.max())

# ---------- filtros ----------
with st.sidebar:
    st.header('Filtros')
    period = st.slider('Ano de conexão', y_min, y_max, (2018, y_max))
    ufs = st.multiselect('UF', sorted(UF_CODE), placeholder='Todas')
    sources = st.multiselect('Fonte', sorted(monthly['source'].unique().to_list()), placeholder='Todas')
    classes = st.multiselect('Classe de consumo', sorted(monthly['class'].unique().to_list()), placeholder='Todas')
    st.caption('A projeção e os cards de 12 meses usam UF, fonte e classe, mas ignoram o período, '
               'porque precisam do histórico completo.')


def apply(df: pl.DataFrame) -> pl.DataFrame:
    return pick(pick(pick(df, 'uf', ufs), 'source', sources), 'class', classes)


base = apply(monthly).drop_nulls('month')
in_period = base.filter(pl.col('month').dt.year().is_between(*period))
det = apply(detail).filter(pl.col('year').is_between(*period))
if base.is_empty():
    st.warning('Nenhum dado para os filtros escolhidos.')
    st.stop()

pop_uf = data['pop_uf']
population = pick(pop_uf, 'uf', ufs)['population'].sum()
fc = forecast(base, last_full)

# ---------- cabeçalho ----------
st.title('☀️ Geração Distribuída no Brasil')
st.markdown(
    'Usinas de micro e minigeração conectadas às distribuidoras: painéis solares em casas, comércios e '
    f'fazendas. Fonte: [ANEEL, dados abertos]({SOURCE_URL}), base de **{m["base_date"]:%d/%m/%Y}**. '
    'Na página **Detalhe** (menu lateral) dá para analisar uma distribuidora, um município ou um estado e '
    'exportar os dados.'
)

# ---------- cards ----------
cut_12 = last_full.replace(year=last_full.year - 1)
cut_24 = last_full.replace(year=last_full.year - 2)
kw_12 = base.filter((pl.col('month') > cut_12) & (pl.col('month') <= last_full))['kw'].sum()
kw_prev = base.filter((pl.col('month') > cut_24) & (pl.col('month') <= cut_12))['kw'].sum()
growth = (kw_12 / kw_prev - 1) * 100 if kw_prev else None

r1 = st.columns(3)
r1[0].metric('Usinas', fmt_int(in_period['plants'].sum()))
r1[1].metric('Potência instalada', fmt_power(in_period['kw'].sum()))
r1[2].metric('UCs com crédito', fmt_int(in_period['uc_credit'].sum()),
             help='Unidades consumidoras (contas de luz) que recebem os créditos da energia gerada')
r2 = st.columns(3)
r2[0].metric('Conectado nos últimos 12 meses', fmt_power(kw_12),
             delta=f'{fmt_num(growth)}% vs. 12 meses antes' if growth is not None else None,
             help=f'12 meses completos até {last_full:%m/%Y}. Os meses mais recentes ainda vão crescer '
                  '(cadastro com atraso).')
r2[1].metric('kW por mil habitantes', fmt_num(in_period['kw'].sum() / population * 1000),
             help='Potência instalada no período ÷ população estimada pelo IBGE das UFs filtradas')
if fc:
    r2[2].metric('Projeção: próximos 12 meses', fmt_power(fc.next12_kw),
                 help=f'Faixa provável: {fmt_power(fc.next12_lo)} a {fmt_power(fc.next12_hi)}. '
                      f'Erro médio no teste com dados passados: {fmt_num(fc.backtest_mape)}%.')
else:
    r2[2].metric('Projeção: próximos 12 meses', '—', help='Histórico insuficiente para projetar com esses filtros')

# ---------- evolução e projeção ----------
st.subheader('Evolução e projeção da potência conectada')
tab_month, tab_cum = st.tabs(['Por mês + projeção', 'Acumulado'])
with tab_month:
    fig = go.Figure()
    if fc:
        t = fc.table.filter(pl.col('month').dt.year() >= period[0])
        real = t.filter(pl.col('kind') == 'real').to_pandas()
        prov = t.filter(pl.col('kind') == 'provisório').to_pandas()
        proj = t.filter(pl.col('kind') == 'projeção').to_pandas()
        fig.add_bar(x=real['month'], y=real['kw'] / 1e3, name='Conectado (MW)', marker_color=ACCENT)
        fig.add_bar(x=prov['month'], y=prov['kw'] / 1e3, name='Provisório (cadastro incompleto)',
                    marker_color=ACCENT, opacity=0.35)
        fig.add_scatter(x=list(proj['month']) + list(proj['month'][::-1]),
                        y=list(proj['hi'] / 1e3) + list(proj['lo'][::-1] / 1e3),
                        fill='toself', fillcolor='rgba(59,130,246,0.15)', line=dict(width=0),
                        name='Faixa provável', hoverinfo='skip')
        fig.add_scatter(x=proj['month'], y=proj['kw'] / 1e3, name='Projeção (MW)',
                        line=dict(color=BLUE, width=3, dash='dash'))
    else:
        ev = in_period.group_by('month').agg(pl.col('kw').sum()).sort('month').to_pandas()
        fig.add_bar(x=ev['month'], y=ev['kw'] / 1e3, name='Conectado (MW)', marker_color=ACCENT)
    fig.update_layout(height=400, margin=dict(l=0, r=0, t=10, b=0), legend=dict(orientation='h', y=1.1),
                      yaxis=dict(title='MW por mês', tickformat=',.0f'), hovermode='x unified', barmode='overlay')
    st.plotly_chart(fig, use_container_width=True)
    st.caption(f'Os últimos {LAG_MONTHS} meses aparecem como provisórios: as distribuidoras enviam parte dos '
               'cadastros à ANEEL com atraso. A projeção repete o padrão do último ano completo, modelo escolhido '
               'por teste com dados passados (ver README).')
with tab_cum:
    ev = base.group_by('month').agg(pl.col('kw').sum()).sort('month').with_columns(
        (pl.col('kw').cum_sum() / 1e3).alias('MW'))
    ev = ev.filter(pl.col('month').dt.year().is_between(*period) & (pl.col('month') <= last_full)).to_pandas()
    fcum = px.area(ev, x='month', y='MW', color_discrete_sequence=[BLUE], labels={'month': '', 'MW': 'MW acumulado'})
    fcum.update_layout(height=400, margin=dict(l=0, r=0, t=10, b=0), yaxis=dict(tickformat=',.0f'))
    st.plotly_chart(fcum, use_container_width=True)

# ---------- mapa + classes ----------
left, right = st.columns([3, 2])
with left:
    st.subheader('Mapa por estado')
    metric = st.radio('Métrica', ['kW por mil habitantes', 'Potência (MW)', 'Usinas por mil habitantes'],
                      horizontal=True, label_visibility='collapsed')
    by_uf = (in_period.group_by('uf').agg(pl.col('kw').sum(), pl.col('plants').sum())
             .join(pop_uf, on='uf')
             .with_columns((pl.col('kw') / 1e3).alias('Potência (MW)'),
                           (pl.col('kw') / pl.col('population') * 1000).alias('kW por mil habitantes'),
                           (pl.col('plants') / pl.col('population') * 1000).alias('Usinas por mil habitantes'),
                           pl.col('uf_code').cast(pl.String).alias('code')).to_pandas())
    fmap = px.choropleth(by_uf, geojson=uf_geojson(), locations='code', featureidkey='properties.codarea',
                         color=metric, hover_name='uf', color_continuous_scale='YlOrBr',
                         hover_data={'code': False, 'Potência (MW)': ':,.0f', 'kW por mil habitantes': ':,.1f',
                                     'Usinas por mil habitantes': ':,.1f'})
    fmap.update_geos(fitbounds='locations', visible=False, bgcolor='rgba(0,0,0,0)')
    fmap.update_layout(height=480, margin=dict(l=0, r=0, t=0, b=0),
                       coloraxis_colorbar=dict(title='', tickformat=',.0f', len=0.7))
    st.plotly_chart(fmap, use_container_width=True, config={'scrollZoom': False})
with right:
    st.subheader('Por classe de consumo')
    by_class = in_period.group_by('class').agg((pl.col('kw').sum() / 1e3).alias('MW')).sort('MW').to_pandas()
    fcl = px.bar(by_class, x='MW', y='class', orientation='h', color='class', color_discrete_map=CLASS_COLORS,
                 labels={'class': ''})
    fcl.update_layout(showlegend=False, yaxis=dict(categoryorder='total ascending'))
    fcl.update_layout(height=520, margin=dict(l=0, r=0, t=0, b=0), xaxis=dict(tickformat=',.0f'))
    st.plotly_chart(fcl, use_container_width=True)

# ---------- rankings ----------
left, right = st.columns(2)
with left:
    st.subheader(f'Top {TOP_N} municípios')
    mode = st.radio('Ranking', ['Potência total', f'Por habitante (acima de {fmt_int(MIN_POP_PER_CAPITA)} hab.)'],
                    horizontal=True, label_visibility='collapsed')
    mu = (det.group_by('ibge', 'municipality', 'uf').agg(pl.col('kw').sum(), pl.col('plants').sum())
          .join(data['population'].select('ibge', 'population'), on='ibge', how='left')
          .with_columns((pl.col('municipality') + ' (' + pl.col('uf') + ')').alias('name'),
                        (pl.col('kw') / 1e3).alias('MW'),
                        (pl.col('kw') / pl.col('population') * 1000).alias('kW/mil hab.')))
    if mode == 'Potência total':
        col_x = 'MW'
    else:
        col_x = 'kW/mil hab.'
        mu = mu.filter(pl.col('population') >= MIN_POP_PER_CAPITA)
    top = mu.sort(col_x, descending=True).head(TOP_N).sort(col_x).to_pandas()
    f1 = px.bar(top, x=col_x, y='name', orientation='h', color_discrete_sequence=[BLUE],
                hover_data={'plants': ':,', 'population': ':,', 'MW': ':,.1f', 'kW/mil hab.': ':,.1f'},
                labels={'name': '', 'plants': 'usinas', 'population': 'habitantes'})
    f1.update_layout(height=500, margin=dict(l=0, r=0, t=0, b=0), xaxis=dict(tickformat=',.0f'))
    st.plotly_chart(f1, use_container_width=True)
with right:
    st.subheader(f'Top {TOP_N} distribuidoras')
    top_ut = (det.group_by('utility', 'utility_name').agg(pl.col('kw').sum(), pl.col('plants').sum())
              .sort('kw', descending=True).head(TOP_N).with_columns((pl.col('kw') / 1e3).alias('MW'))
              .sort('MW').to_pandas())
    f2 = px.bar(top_ut, x='MW', y='utility', orientation='h', color_discrete_sequence=[BLUE],
                hover_data={'utility_name': True, 'plants': ':,', 'MW': ':,.1f'},
                labels={'utility': '', 'utility_name': 'distribuidora', 'plants': 'usinas'})
    f2.update_layout(height=545, margin=dict(l=0, r=0, t=0, b=0), xaxis=dict(tickformat=',.0f'))
    st.plotly_chart(f2, use_container_width=True)

# ---------- modalidade e porte ----------
left, right = st.columns(2)
for col, field, title in ((left, 'modality', 'Potência por modalidade'), (right, 'size', 'Potência por porte')):
    with col:
        st.subheader(title)
        d = (in_period.group_by(field).agg((pl.col('kw').sum() / 1e3).alias('MW'))
             .sort('MW', descending=True).to_pandas())
        f = px.pie(d, names=field, values='MW', hole=0.55, color_discrete_sequence=PALETTE)
        f.update_layout(height=340, margin=dict(l=0, r=0, t=0, b=0))
        st.plotly_chart(f, use_container_width=True)

footer(meta)
