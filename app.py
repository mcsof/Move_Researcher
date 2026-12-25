import streamlit as st
from ui import scan_page, viewer_page

st.set_page_config(page_title='Stock Move Research',layout='wide')
page=st.sidebar.radio('Choose application',['App 1 — Movement dates','App 2 — Candle viewer'])
if page.startswith('App 1'):
    scan_page(combined=True)
else:
    viewer_page()
