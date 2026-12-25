"""App 0: multi-stock daily percentage movement screener."""
from datetime import date,timedelta
from io import StringIO
from urllib.request import Request,urlopen
import re
import pandas as pd
import streamlit as st
import yfinance as yf
from core import clean_prices
from ui import add_calendar_labels,display_table,show_selected_candles

WATCHLIST="""AAPL MSFT NVDA AMZN GOOGL GOOG META TSLA AVGO AMD MU INTC QCOM ARM TSM ASML
ORCL IBM CRM NOW PLTR CRDO IREN COIN MSTR HOOD SOFI RKLB ASTS RDDT SMCI DELL HPE
ANET MRVL ALAB LITE COHR VRT NBIS CRWV WDC STX AMAT LRCX KLAC SNPS CDNS ADI TXN
NFLX DIS UBER LYFT ABNB DASH SHOP RBLX SNAP PINS SPOT APP DDOG NET PANW CRWD ZS
SNOW MDB INOD PATH RIVN LCID NIO BABA JD PDD BILI XPEV LI
JPM BAC WFC GS MS C V MA AXP BRK-B WMT COST TGT HD LOW NKE SBUX MCD
XOM CVX OXY SLB COP CAT DE GE RTX LMT BA NOC UNH LLY NVO JNJ PFE ABBV MRK
OKLO SMR LEU CEG VST NRG CCJ UEC CLS ON MP FCX NEM"""
SP500_SOURCE='https://datahub.io/core/s-and-p-500-companies/_r/-/data/constituents.csv'
COLUMNS=['Date','Ticker','Previous close','Open','High','Low','Close','Change (%)','Direction']

def parse_tickers(text):
    symbols=[x.upper() for x in re.split(r'[,;\s]+',text.strip()) if x]
    aliases={'BRK.B':'BRK-B','BRK.A':'BRK-A','BF.B':'BF-B','BF.A':'BF-A'}
    return list(dict.fromkeys(aliases.get(x,x) for x in symbols))

@st.cache_data(ttl=86400,show_spinner=False)
def sp500_tickers():
    req=Request(SP500_SOURCE,headers={'User-Agent':'Mozilla/5.0'})
    with urlopen(req,timeout=20) as response:
        frame=pd.read_csv(StringIO(response.read().decode('utf-8-sig')))
    return parse_tickers(' '.join(frame['Symbol'].dropna().astype(str)))

@st.cache_data(ttl=900,show_spinner=False)
def batch_prices(tickers,event,adjusted):
    raw=yf.download(list(tickers),start=str(event-timedelta(days=35)),
        end=str(event+timedelta(days=1)),interval='1d',auto_adjust=adjusted,
        group_by='ticker',multi_level_index=True,progress=False,threads=5,timeout=20)
    output={}
    if raw is None or raw.empty:
        return output
    for ticker in tickers:
        if isinstance(raw.columns,pd.MultiIndex):
            if ticker in raw.columns.get_level_values(0):
                subset=raw[ticker]
            elif ticker in raw.columns.get_level_values(1):
                subset=raw.xs(ticker,axis=1,level=1)
            else:
                continue
        elif len(tickers)==1:
            subset=raw
        else:
            continue
        try:
            p=clean_prices(subset)
            if not p.empty:
                output[ticker]=p
        except (KeyError,ValueError,TypeError):
            continue
    return output

def event_record(prices,ticker,event,basis):
    ts=pd.Timestamp(event)
    if ts not in prices.index:
        return None
    row=prices.loc[ts]
    prev=prices.loc[prices.index<ts]
    previous=float(prev.Close.iloc[-1]) if len(prev) else None
    ref=previous if basis=='Close to previous close' else float(row.Open)
    if ref is None or ref<=0:
        return None
    change=100*(float(row.Close)/ref-1)
    return {'Date':ts,'Ticker':ticker,'Previous close':previous,'Open':float(row.Open),
        'High':float(row.High),'Low':float(row.Low),'Close':float(row.Close),
        'Change (%)':change,'Direction':'Bullish' if change>0 else 'Bearish' if change<0 else 'Flat'}

def screen_page():
    st.title('0 · Multi-stock percentage screener')
    st.write('Find stocks that rose or fell within your percentage range on a particular trading date.')
    with st.form('screen_inputs'):
        c1,c2=st.columns(2)
        event=c1.date_input('Trading date',date.today()-timedelta(days=1),
            min_value=date(1900,1,1),max_value=date.today())
        universe=c2.selectbox('Stock universe',['Popular US watchlist','S&P 500 — current constituents','Custom ticker list'])
        custom=st.text_area('Additional or custom tickers (comma, space or newline separated)',
            placeholder='NVDA, TSLA, CRDO, IREN')
        a,b=st.columns(2)
        lo=a.number_input('Minimum absolute move (%)',min_value=0.01,value=3.0,step=.5)
        hi=b.number_input('Maximum absolute move (%)',min_value=0.01,value=5.0,step=.5)
        unlimited=st.checkbox('No upper limit')
        direction=st.radio('Direction',['Both','Bullish','Bearish'],horizontal=True)
        basis=st.radio('Daily percentage calculation',['Close to previous close','Open to close'],horizontal=True)
        adjusted=st.checkbox('Adjust prices for dividends as well as splits',value=False)
        submit=st.form_submit_button('Find matching stocks',type='primary')
    st.caption('The watchlist is a fixed selection, not the entire market. The S&P 500 list is based on current membership, not historical membership.')
    if submit:
        st.session_state.pop('screen_result',None)
        st.session_state.pop('screen_chart_selection',None)
        if not unlimited and lo>hi:
            st.error('Maximum percentage must be at least the minimum.')
            return
        try:
            if universe.startswith('S&P 500'):
                tickers=sp500_tickers()
            elif universe=='Popular US watchlist':
                tickers=parse_tickers(WATCHLIST)
            else:
                tickers=[]
            tickers=list(dict.fromkeys(tickers+parse_tickers(custom)))
        except Exception as exc:
            st.error(f'Could not load the stock universe: {exc}. Try the watchlist or a custom ticker list.')
            return
        if not tickers:
            st.warning('Enter at least one ticker.')
            return
        if len(tickers)>600:
            st.error('Please limit each scan to 600 tickers to reduce provider rate limits.')
            return
        records=[]; missing=[]; progress=st.progress(0,text='Downloading daily prices…')
        for i in range(0,len(tickers),40):
            group=tuple(tickers[i:i+40])
            try:
                downloaded=batch_prices(group,event,adjusted)
            except Exception:
                downloaded={}
            for ticker in group:
                record=event_record(downloaded[ticker],ticker,event,basis) if ticker in downloaded else None
                if record is None:
                    missing.append(ticker)
                else:
                    records.append(record)
            progress.progress(min(1,(i+len(group))/len(tickers)),text=f'Checked {i+len(group)} of {len(tickers)} tickers')
        progress.empty()
        all_rows=pd.DataFrame(records,columns=COLUMNS)
        change=all_rows['Change (%)']
        mask=change.abs()>=lo-1e-9
        if not unlimited:
            mask &= change.abs()<=hi+1e-9
        if direction=='Bullish':
            mask &= change>0
        elif direction=='Bearish':
            mask &= change<0
        matches=all_rows.loc[mask].sort_values('Change (%)',key=lambda x:x.abs(),ascending=False)
        st.session_state['screen_result']=(event,universe,len(tickers),len(records),missing,lo,None if unlimited else hi,direction,basis,adjusted,matches)
    if 'screen_result' not in st.session_state:
        return
    event,universe,total,covered,missing,lo,hi,direction,basis,adjusted,matches=st.session_state['screen_result']
    st.subheader(f'{event:%Y-%m-%d} ({event:%A}) — matching stocks')
    band=f'{lo:g}% and above' if hi is None else f'{lo:g}–{hi:g}%'
    st.caption(f'{universe} | {band} | {direction} | {basis}')
    if event==date.today():
        st.warning('Today’s daily candles may be incomplete while markets are open.')
    c=st.columns(4)
    c[0].metric('Stocks with data',f'{covered}/{total}')
    c[1].metric('Matching stocks',len(matches))
    c[2].metric('Bullish',int((matches.Direction=='Bullish').sum()))
    c[3].metric('Bearish',int((matches.Direction=='Bearish').sum()))
    if missing:
        st.warning(f'{len(missing)} tickers have no usable data for this exact date or the required previous close. Possible reasons include holidays, listing dates and provider limits.')
        with st.expander('Tickers without usable data'):
            st.write(', '.join(missing))
    if matches.empty:
        st.info('No matching stocks among the tickers with data. Verify the trading date or widen the percentage range.')
        return
    labeled=add_calendar_labels(matches,'Date')
    display_table(labeled)
    st.download_button('Download matching stocks (CSV)',labeled.to_csv(index=False,date_format='%Y-%m-%d'),
        file_name=f'stock_moves_{event}.csv',mime='text/csv')
    labels={row.Ticker:f'{row.Ticker} | {row["Change (%)"]:+.2f}%' for _,row in matches.iterrows()}
    choice=st.selectbox('Choose a matching stock to investigate',list(labels),format_func=labels.get,key='screen_stock')
    selected=(choice,event,adjusted)
    if st.button('Show candles below',key='screen_show_candles'):
        st.session_state['screen_chart_selection']=selected
    if st.session_state.get('screen_chart_selection')==selected:
        show_selected_candles(*selected,key_prefix='screen',show_move=True)
    if universe.startswith('S&P 500'):
        st.caption('Constituent data: [DataHub](https://datahub.io/core/s-and-p-500-companies), derived from [Wikipedia](https://en.wikipedia.org/wiki/List_of_S%26P_500_companies) under CC BY-SA 4.0. Historical prices: Yahoo Finance.')

if __name__=='__main__':
    st.set_page_config(page_title='Multi-stock screener',layout='wide')
    screen_page()
