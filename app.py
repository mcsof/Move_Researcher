import streamlit as st
from ui import scan_page, viewer_page
from app0 import screen_page

st.set_page_config(page_title='Stock Move Research',layout='wide')
page=st.sidebar.radio('Choose application',[
    'App 0 — Stock percentage screener',
    'App 1 — Movement dates',
    'App 2 — Candle viewer'])
if page.startswith('App 0'):
    screen_page()
elif page.startswith('App 1'):
    scan_page(combined=True)
else:
    viewer_page()
