"""Ponto de entrada do painel: configura a página e define a navegação."""
import streamlit as st

from common import setup_page

setup_page('Geração Distribuída no Brasil')
nav = st.navigation([
    st.Page('overview.py', title='Visão geral', icon='☀️', default=True),
    st.Page('detail.py', title='Detalhe', icon='🔎'),
])
nav.run()
