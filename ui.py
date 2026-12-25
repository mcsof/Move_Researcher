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
        selected=(symbol,choice.date(),adjusted)
        if st.button('Show candles below',type='primary',key='scan_show_candles'):
            st.session_state['scan_candle_selection']=selected
            st.session_state['viewer_symbol']=symbol; st.session_state['viewer_date']=choice.date(); st.session_state['viewer_adjusted']=adjusted
            st.session_state.pop('viewer_result',None)
        if st.session_state.get('scan_candle_selection')==selected:
            show_selected_candles(symbol,choice.date(),adjusted)
        elif 'scan_candle_selection' in st.session_state:
            st.caption('Click Show candles below to investigate the new date.')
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
    intraday_section(symbol,event,adjusted,prev.index[-1].date() if len(prev) else None,key_prefix='viewer')


# Intraday timestamps must never pass through clean_prices(), which normalizes
# dates and would discard all but one candle per trading session.
_INTRADAY_OHLC=['Open','High','Low','Close']

@st.cache_data(ttl=1800,show_spinner=False)
def download_intraday(symbol,session,interval,adjusted):
    raw=yf.Ticker(symbol).history(
        start=str(session),end=str(session+timedelta(days=1)),
        interval=interval,auto_adjust=adjusted,prepost=False,
        actions=False,raise_errors=True,timeout=20)
    if raw is None or raw.empty:
        return pd.DataFrame(columns=_INTRADAY_OHLC)
    data=raw[_INTRADAY_OHLC].apply(pd.to_numeric,errors='coerce').dropna()
    data.index=pd.DatetimeIndex(data.index)
    data=data.loc[data.index.date==session]
    data=data.loc[~data.index.duplicated(keep='last')].sort_index()
    return data.loc[(data>0).all(axis=1)&
                    (data.High>=data[['Open','Close','Low']].max(axis=1))&
                    (data.Low<=data[['Open','Close','High']].min(axis=1))]

def four_hour_candles(hourly):
    if hourly.empty:
        return hourly.copy()
    blocks=[]
    for _,day in hourly.groupby(hourly.index.date):
        # Anchor to the first returned regular-session hourly bar, not midnight.
        # Never combine bars across different trading dates.
        bars=day.resample('4h',origin=day.index[0],label='left',closed='left').agg(
            {'Open':'first','High':'max','Low':'min','Close':'last'}).dropna()
        blocks.append(bars)
    return pd.concat(blocks).sort_index()

def fetch_intraday_sessions(symbol,sessions,interval,adjusted):
    pieces=[]; missing=[]
    for session in sessions:
        try:
            data=download_intraday(symbol,session,interval,adjusted)
            if data.empty:
                missing.append(f'{session}: no data returned')
            else:
                pieces.append(data)
        except Exception as exc:
            missing.append(f'{session}: {str(exc)[:300]}')
    if not pieces:
        return pd.DataFrame(columns=_INTRADAY_OHLC),missing
    result=pd.concat(pieces).sort_index()
    return result.loc[~result.index.duplicated(keep='last')],missing

def intraday_chart(frame,title,key):
    if frame.empty:
        st.info('No historical candles available for this timeframe.')
        return
    tz=str(frame.index.tz) if frame.index.tz is not None else 'source time zone (unspecified)'
    labels=frame.index.strftime('%Y-%m-%d %H:%M').tolist()
    fig=go.Figure(go.Candlestick(
        x=labels,open=frame.Open,high=frame.High,low=frame.Low,close=frame.Close,
        increasing_line_color='#169b62',decreasing_line_color='#dc4545',
        name='OHLC'))
    fig.update_layout(title=title,height=450,
        margin=dict(l=12,r=12,t=52,b=12),
        xaxis=dict(type='category',rangeslider_visible=False,nticks=9,
                   title=f'Candle start ({tz}); non-trading gaps omitted'),
        yaxis_title='Price (quote currency)',showlegend=False)
    st.plotly_chart(fig,use_container_width=True,key=key)
    st.caption(f'{len(frame):,} candles. Times shown in {tz}.')
    st.download_button('Download '+title.split(' · ')[-1]+' (CSV)',
        frame.rename_axis('Candle start').to_csv(),
        file_name=key+'.csv',mime='text/csv',key=key+'_csv')

def intraday_section(symbol,event,adjusted,prior,key_prefix):
    st.subheader('Intraday candles')
    scope=st.radio('Trading sessions to display',
        ['Previous trading day + selected day','Previous trading day only','Selected day only'],
        horizontal=True,key=key_prefix+'_intraday_scope')
    sessions=[]
    if scope!='Selected day only' and prior is not None:
        sessions.append(prior)
    if scope!='Previous trading day only':
        sessions.append(event)
    if not sessions:
        st.warning('No previous trading session was found.')
        return
    st.caption(f'Sessions: {", ".join(str(x) for x in sessions)}. Regular trading hours only. '
               'Selected-day candles show what happened during the move, not information available before it.')
    with st.spinner('Downloading hourly historical candles…'):
        hourly,hour_errors=fetch_intraday_sessions(symbol,sessions,'60m',adjusted)
    st.markdown('#### 4-hour candles')
    st.caption('Aggregated from 1-hour data, starting with the first returned hourly candle of each session. '
               'The last block may be shorter than four hours; missing hourly data may affect the aggregation.')
    intraday_chart(four_hour_candles(hourly),f'{symbol} · 4-hour candles',key_prefix+'_4h')
    st.markdown('#### 1-hour candles')
    intraday_chart(hourly,f'{symbol} · 1-hour candles',key_prefix+'_1h')
    if hour_errors:
        st.warning('Hourly data missing for one or more sessions. Yahoo Finance limits historical intraday coverage.')
        with st.expander('Hourly data details'):
            for msg in hour_errors: st.write(msg)
    st.markdown('#### 1-minute candles')
    if st.checkbox('Load 1-minute candles',value=True,key=key_prefix+'_load_1m'):
        with st.spinner('Downloading 1-minute historical candles…'):
            minute,minute_errors=fetch_intraday_sessions(symbol,sessions,'1m',adjusted)
        intraday_chart(minute,f'{symbol} · 1-minute candles',key_prefix+'_1m')
        if minute_errors:
            st.warning('1-minute candles are unavailable for one or more requested sessions. '
                       'Yahoo Finance only retains a limited recent minute-level history.')
            with st.expander('Minute data details'):
                for msg in minute_errors: st.write(msg)
    st.caption('Historical intraday availability depends on Yahoo Finance. No candles are fabricated or substituted. '
               'An ongoing session may have incomplete candles.')

def show_selected_candles(symbol,event,adjusted):
    st.divider()
    st.header(f'{symbol} — Candle analysis for {event}')
    c1,c2=st.columns(2)
    days=c1.number_input('Previous daily candles',1,60,3,key='scan_daily_count')
    weeks=c2.number_input('Previous weekly candles',1,52,3,key='scan_weekly_count')
    mode=st.radio('Weekly candle definition',
        ['Completed calendar weeks','Rolling 5-session blocks'],key='scan_week_mode')
    p=get_prices(symbol,event-timedelta(days=max(100,int(weeks)*9+40,int(days)*3+40)),event,adjusted)
    if p is None: return
    if pd.Timestamp(event) not in p.index:
        st.warning('No daily candle for this date.')
        return
    daily,weekly=previous(p,event,int(days),int(weeks),mode)
    prior=p.loc[p.index<pd.Timestamp(event)]
    row=p.loc[pd.Timestamp(event)]
    c1,c2=st.columns(2)
    if len(prior):
        c1.metric('Selected day: close-to-close',f'{100*(row.Close/prior.Close.iloc[-1]-1):+.2f}%')
    c2.metric('Selected day: open-to-close',f'{100*(row.Close/row.Open-1):+.2f}%')
    st.subheader('Daily candles')
    chart(daily,f'{symbol} — {days} daily candles before {event}')
    if not daily.empty:
        display_table(describe(daily))
    st.subheader('Weekly candles')
    chart(weekly,f'{symbol} — {weeks} weekly candles before {event}')
    if not weekly.empty:
        display_table(describe(weekly))
    st.subheader('Selected day — daily candle')
    event_frame=p.loc[[pd.Timestamp(event)]].copy()
    event_frame['Start']=event_frame.index
    event_frame['End']=event_frame.index
    chart(event_frame,f'{symbol} — event day {event}')
    intraday_section(symbol,event,adjusted,prior.index[-1].date() if len(prior) else None,key_prefix='scan')
