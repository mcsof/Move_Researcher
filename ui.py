"""Streamlit pages for date scanning and independent candle inspection."""
from datetime import date,timedelta
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf
from core import clean_prices,scan,previous,describe

@st.cache_data(ttl=1800,show_spinner=False)
def download(symbol,start,end,adjusted=False):
    raw=yf.download(symbol,start=str(start),end=str(end+timedelta(days=1)),interval='1d',auto_adjust=adjusted,progress=False,threads=False,multi_level_index=False,timeout=25)
    return clean_prices(raw)


def get_prices(symbol,start,end,adjusted):
    try:
        with st.spinner('Downloading daily historical prices…'):
            p=download(symbol,start,end,adjusted)
    except Exception as e:
        st.error(f'Price download failed: {e}'); return None
    if p.empty:
        st.warning('No daily data returned. Verify the Yahoo Finance ticker and dates, or try again later.'); return None
    return p


def display_table(frame):
    st.dataframe(frame,hide_index=True,use_container_width=True,column_config={
        'Date':st.column_config.DateColumn(format='YYYY-MM-DD'),
        'Start':st.column_config.DateColumn(format='YYYY-MM-DD'),
        'End':st.column_config.DateColumn(format='YYYY-MM-DD'),
        'Change (%)':st.column_config.NumberColumn(format='%+.2f%%'),
        'Body change (%)':st.column_config.NumberColumn(format='%+.2f%%'),
        **{c:st.column_config.NumberColumn(format='%.4f') for c in ['Previous close','Open','High','Low','Close']}})


def scan_page(combined=False):
    st.title('1 · Large-move date finder')
    st.write('Find every daily upward or downward move within your selected percentage range.')
    with st.form('scan_inputs'):
        symbol=st.text_input('Yahoo Finance stock ticker', 'NVDA').strip().upper()
        c1,c2=st.columns(2)
        start=c1.date_input('From date',date.today()-timedelta(days=365*5),min_value=date(1900,1,1),max_value=date.today())
        end=c2.date_input('To date (inclusive)',date.today()-timedelta(days=1),min_value=date(1900,1,1),max_value=date.today())
        c1,c2=st.columns(2)
        lo=c1.number_input('Minimum absolute move (%)',min_value=0.01,value=3.,step=.5)
        hi=c2.number_input('Maximum absolute move (%)',min_value=0.01,value=5.,step=.5)
        no_max=st.checkbox('No upper limit')
        direction=st.radio('Direction',['Both','Bullish','Bearish'],horizontal=True)
        basis=st.radio('Daily percentage calculation',['Close to previous close','Open to close'],horizontal=True)
        adjusted=st.checkbox('Adjust prices for dividends as well as splits',value=False)
        submit=st.form_submit_button('Find movement dates',type='primary')
    if submit:
        st.session_state.pop('scan_result',None)
        if not symbol or start>end or (not no_max and lo>hi):
            st.error('Enter a ticker, a valid date range and a maximum at least as large as the minimum.')
        else:
            p=get_prices(symbol,start-timedelta(days=35),end,adjusted)
            if p is not None:
                result=scan(p,start,end,lo,None if no_max else hi,direction,basis)
                st.session_state['scan_result']=(symbol,start,end,lo,None if no_max else hi,direction,basis,adjusted,p.loc[(p.index>=pd.Timestamp(start))&(p.index<=pd.Timestamp(end))],result)
    if 'scan_result' not in st.session_state: return
    symbol,start,end,lo,hi,direction,basis,adjusted,coverage,result=st.session_state['scan_result']
    st.subheader(f'{symbol} · {start} to {end}')
    band=f'{lo:g}% and above' if hi is None else f'{lo:g}–{hi:g}%'
    st.caption(f'{band} | {direction} | {basis} | Dividend-adjusted: {adjusted}. Dates are exchange session dates. Prices in quote currency.')
    if end==date.today(): st.warning('Today’s candle may be incomplete until the exchange closes.')
    if coverage.empty: st.warning('No trading sessions in the requested date range.'); return
    st.caption(f'Retrieved {len(coverage):,} trading sessions: {coverage.index[0].date()} to {coverage.index[-1].date()}.')
    cols=st.columns(3)
    cols[0].metric('Matching days',len(result)); cols[1].metric('Bullish',int((result.Direction=='Bullish').sum())); cols[2].metric('Bearish',int((result.Direction=='Bearish').sum()))
    order=st.selectbox('Sort results',['Newest first','Oldest first','Largest absolute move'])
    if order=='Largest absolute move': result=result.sort_values('Change (%)',key=lambda x:x.abs(),ascending=False)
    else: result=result.sort_values('Date',ascending=order=='Oldest first')
    display_table(result)
    st.download_button('Download movement dates (CSV)',result.to_csv(index=False,date_format='%Y-%m-%d'),file_name=f'{symbol}_movement_dates.csv',mime='text/csv')
    if not result.empty and combined:
        choice=st.selectbox('Choose a matching date to investigate',result.Date.tolist(),format_func=lambda d:f'{d:%Y-%m-%d}  |  {result.loc[result.Date==d,"Change (%)"].iloc[0]:+.2f}%')
        if st.button('Use this date in the candle viewer'):
            st.session_state['viewer_symbol']=symbol; st.session_state['viewer_date']=choice.date(); st.session_state['viewer_adjusted']=adjusted
            st.session_state.pop('viewer_result',None)
            st.success(f'{symbol} — {choice.date()} selected. Open App 2 from the navigation menu and click Show candles.')
    elif result.empty: st.info('No dates matched your filters. Try a wider percentage range or longer history.')


def chart(frame,title):
    if frame.empty: st.warning('Not enough historical data for this chart.'); return
    labels=[pd.Timestamp(x).strftime('%Y-%m-%d') for x in frame.End]
    fig=go.Figure(go.Candlestick(x=labels,open=frame.Open,high=frame.High,low=frame.Low,close=frame.Close,increasing_line_color='#169b62',decreasing_line_color='#dc4545',name='OHLC'))
    fig.update_layout(title=title,height=430,margin=dict(l=12,r=12,t=52,b=12),xaxis=dict(type='category',rangeslider_visible=False,title='Trading session / block end'),yaxis_title='Price (quote currency)',showlegend=False)
    st.plotly_chart(fig,use_container_width=True)


def viewer_page():
    st.title('2 · Historical candle viewer')
    st.write('Choose any trading date. Examine the daily and weekly candles before that date, without the event day.')
    with st.form('viewer_inputs'):
        symbol=st.text_input('Yahoo Finance stock ticker',value='NVDA',key='viewer_symbol').strip().upper()
        event=st.date_input('Date to investigate',value=date.today()-timedelta(days=1),min_value=date(1900,1,1),max_value=date.today(),key='viewer_date')
        c1,c2=st.columns(2)
        days=c1.number_input('Previous trading days',min_value=1,max_value=60,value=3,step=1)
        weeks=c2.number_input('Previous weeks',min_value=1,max_value=52,value=3,step=1)
        mode=st.radio('Weekly candle definition',['Completed calendar weeks','Rolling 5-session blocks'],help='Completed calendar weeks end Friday and exclude the event week. Rolling blocks contain five trading sessions each and end just before the event date.')
        adjusted=st.checkbox('Adjust prices for dividends as well as splits',value=False,key='viewer_adjusted')
        submit=st.form_submit_button('Show candles',type='primary')
    if submit:
        st.session_state.pop('viewer_result',None)
        if not symbol: st.error('Enter a stock ticker.')
        else:
            p=get_prices(symbol,event-timedelta(days=max(100,int(weeks)*9+40,int(days)*3+40)),event,adjusted)
            if p is not None:
                if pd.Timestamp(event) not in p.index:
                    before=p.loc[p.index<pd.Timestamp(event)]
                    hint=f' Last available trading date: {before.index[-1].date()}.' if len(before) else ''
                    st.warning('No trading session found for the selected date. It may be a weekend, holiday or missing data.'+hint)
                    st.session_state.pop('viewer_result',None)
                else:
                    daily,weekly=previous(p,event,int(days),int(weeks),mode)
                    st.session_state['viewer_result']=(symbol,event,int(days),int(weeks),mode,adjusted,p,daily,weekly)
    if 'viewer_result' not in st.session_state: return
    symbol,event,days,weeks,mode,adjusted,p,daily,weekly=st.session_state['viewer_result']
    st.subheader(f'{symbol} · Event date {event}')
    if event==date.today(): st.warning('Today’s event candle may not yet be final.')
    row=p.loc[pd.Timestamp(event)]; prev=p.loc[p.index<pd.Timestamp(event)]
    move=100*(row.Close/prev.Close.iloc[-1]-1) if len(prev) else None
    c=st.columns(3); c[0].metric('Close-to-close move',f'{move:+.2f}%' if move is not None else 'N/A'); c[1].metric('Open-to-close move',f'{100*(row.Close/row.Open-1):+.2f}%'); c[2].metric('Event close',f'{row.Close:,.4f}')
    st.caption(f'Dividend-adjusted: {adjusted}. Event-day data are shown above only, not in preceding charts.')
    for name,frame,count in [('Daily',daily,days),('Weekly',weekly,weeks)]:
        st.subheader(f'{name} candles — preceding {count}')
        if name=='Weekly': st.caption(mode)
        if len(frame)<count: st.warning(f'Only {len(frame)} of {count} requested candles available.')
        chart(frame,f'{symbol} — {name.lower()} candles before {event}')
        if len(frame):
            table=describe(frame)
            st.write('Candle sequence: '+' → '.join(table.Shape))
            display_table(table)
            st.download_button(f'Download {name.lower()} candles (CSV)',table.to_csv(index=False,date_format='%Y-%m-%d'),file_name=f'{symbol}_{event}_{name.lower()}_candles.csv',mime='text/csv',key=f'{name}_csv')
    st.caption('Candle shape labels are simple OHLC geometry rules; a hammer-like or shooting-star-like shape does not establish a reversal pattern without trend context.')
