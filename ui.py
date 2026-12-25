"""Streamlit pages for date scanning and independent candle inspection."""
from datetime import date,timedelta
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf
from core import clean_prices,scan,previous,describe,aggregate

@st.cache_data(ttl=1800,show_spinner=False)
def download(symbol,start,end,adjusted=False):
    raw=yf.download(symbol,start=str(start),end=str(end+timedelta(days=1)),interval='1d',auto_adjust=adjusted,progress=False,threads=False,multi_level_index=False,timeout=25)
    return clean_prices(raw)


def get_prices(symbol,start,end,adjusted,optional=False):
    try:
        with st.spinner('Downloading daily historical prices…'):
            p=download(symbol,start,end,adjusted)
    except Exception as e:
        if not optional:
            st.error(f'Price download failed: {e}')
        return None
    if p.empty:
        if not optional:
            st.warning('No daily data returned. Verify the Yahoo Finance ticker and dates, or try again later.')
        return None
    return p


def add_calendar_labels(frame,date_col):
    """Add exchange-local weekday name and ISO calendar week to an export."""
    out=frame.copy()
    dates=pd.to_datetime(out[date_col])
    iso=dates.dt.isocalendar()
    loc=out.columns.get_loc(date_col)+1
    out.insert(loc,'Weekday',dates.dt.day_name())
    out.insert(loc+1,'Calendar week',iso.year.astype('string')+'-W'+iso.week.astype('string').str.zfill(2))
    return out


def add_weekly_labels(frame):
    """Keep actual start/end dates and identify both weeks for rolling blocks."""
    out=frame.copy()
    start=pd.to_datetime(out['Start'])
    end=pd.to_datetime(out['End'])
    start_iso=start.dt.isocalendar()
    end_iso=end.dt.isocalendar()
    start_week=start_iso.year.astype('string')+'-W'+start_iso.week.astype('string').str.zfill(2)
    end_week=end_iso.year.astype('string')+'-W'+end_iso.week.astype('string').str.zfill(2)
    out.insert(out.columns.get_loc('End')+1,'Start weekday',start.dt.day_name())
    out.insert(out.columns.get_loc('Start weekday')+1,'End weekday',end.dt.day_name())
    out.insert(out.columns.get_loc('End weekday')+1,'Calendar week',start_week.where(start_week==end_week,start_week+' / '+end_week))
    return out


def display_table(frame):
    st.dataframe(frame,hide_index=True,use_container_width=True,column_config={
        'Date':st.column_config.DateColumn(format='YYYY-MM-DD'),
        'Start':st.column_config.DateColumn(format='YYYY-MM-DD'),
        'End':st.column_config.DateColumn(format='YYYY-MM-DD'),
        'Change (%)':st.column_config.NumberColumn(format='%+.2f%%'),
        'Body change (%)':st.column_config.NumberColumn(format='%+.2f%%'),
        **{c:st.column_config.NumberColumn(format='%.4f') for c in ['Previous close','Open','High','Low','Close']}})


def weekday_statistics(prices,start,end,minimum,maximum,basis):
    # Calculate returns before restricting dates so the first selected session
    # can use the preceding close from the warm-up history.
    ref=prices.Close.shift(1) if basis=='Close to previous close' else prices.Open
    change=(100*(prices.Close/ref-1)).replace([float('inf'),float('-inf')],float('nan'))
    change=change.loc[(change.index>=pd.Timestamp(start))&(change.index<=pd.Timestamp(end))].dropna()
    band=change.abs()>=minimum-1e-9
    if maximum is not None:
        band &= change.abs()<=maximum+1e-9
    weekdays=['Monday','Tuesday','Wednesday','Thursday','Friday']
    for name in ['Saturday','Sunday']:
        if (change.index.day_name()==name).any():
            weekdays.append(name)
    records=[]
    for name in weekdays+['Total']:
        mask=(change.index.day_name()==name) if name!='Total' else pd.Series(True,index=change.index)
        values=change.loc[mask]
        hits=values.loc[band.reindex(values.index)]
        count=len(values)
        up=int((values>0).sum()); down=int((values<0).sum())
        records.append({'Weekday':name,'Trading days':count,'Bullish days':up,'Bearish days':down,
            'Flat days':count-up-down,'Bullish (%)':round(100*up/count,2) if count else None,
            'Bearish (%)':round(100*down/count,2) if count else None,
            'Bullish in range':int((hits>0).sum()),'Bearish in range':int((hits<0).sum())})
    return pd.DataFrame(records)


def show_weekday_statistics(prices,symbol,start,end,minimum,maximum,basis):
    stats=weekday_statistics(prices,start,end,minimum,maximum,basis)
    band=f'{minimum:g}% and above' if maximum is None else f'{minimum:g}–{maximum:g}%'
    st.subheader('Weekday bullish / bearish statistics')
    st.caption(f'{symbol} | {start} to {end} | {basis}. All trading days are counted, regardless of the direction filter. '
               f'The last two columns count only moves of {band}, in both directions. Flat sessions count in the denominator.')
    st.dataframe(stats,hide_index=True,use_container_width=True,column_config={
        'Bullish (%)':st.column_config.NumberColumn(format='%.2f%%'),
        'Bearish (%)':st.column_config.NumberColumn(format='%.2f%%')})
    st.download_button('Download weekday statistics (CSV)',stats.to_csv(index=False),
        file_name=f'{symbol}_{start}_{end}_weekday_statistics.csv',mime='text/csv',key='scan_weekday_csv')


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
        st.session_state.pop('scan_statistics_prices',None)
        if not symbol or start>end or (not no_max and lo>hi):
            st.error('Enter a ticker, a valid date range and a maximum at least as large as the minimum.')
        else:
            p=get_prices(symbol,start-timedelta(days=35),end,adjusted)
            if p is not None:
                result=scan(p,start,end,lo,None if no_max else hi,direction,basis)
                st.session_state['scan_statistics_prices']=p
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
    if not result.empty and combined:
        choice=st.selectbox('Choose a matching date to investigate',result.Date.tolist(),format_func=lambda d:f'{d:%Y-%m-%d} ({d:%A})  |  {result.loc[result.Date==d,"Change (%)"].iloc[0]:+.2f}%')
        selected=(symbol,choice.date(),adjusted)
        if st.button('Show candles below',type='primary',key='scan_show_candles'):
            st.session_state['scan_candle_selection']=selected
            st.session_state['viewer_symbol']=symbol; st.session_state['viewer_date']=choice.date(); st.session_state['viewer_adjusted']=adjusted
            st.session_state.pop('viewer_result',None)
            st.session_state.pop('viewer_direct_selection',None)
        if st.session_state.get('scan_candle_selection')==selected:
            show_selected_candles(symbol,choice.date(),adjusted)
        elif 'scan_candle_selection' in st.session_state:
            st.caption('Click Show candles below to investigate the new date.')
    elif result.empty: st.info('No dates matched your filters. Try a wider percentage range or longer history.')
    st.divider()
    stats_prices=st.session_state.get('scan_statistics_prices')
    if stats_prices is None:
        stats_prices=get_prices(symbol,start-timedelta(days=35),end,adjusted)
    if stats_prices is not None:
        show_weekday_statistics(stats_prices,symbol,start,end,lo,hi,basis)
    st.subheader('Matching movement dates')
    labeled_result=add_calendar_labels(result,'Date')
    display_table(labeled_result)
    st.download_button('Download movement dates (CSV)',labeled_result.to_csv(index=False,date_format='%Y-%m-%d'),file_name=f'{symbol}_movement_dates.csv',mime='text/csv')


def chart(frame,title,event_label=None,event_position=None):
    if frame.empty: st.warning('Not enough historical data for this chart.'); return
    labels=[pd.Timestamp(x).strftime('%Y-%m-%d') for x in frame.End]
    fig=go.Figure(go.Candlestick(x=labels,open=frame.Open,high=frame.High,low=frame.Low,close=frame.Close,increasing_line_color='#169b62',decreasing_line_color='#dc4545',name='OHLC'))
    fig.update_layout(title=title,height=430,margin=dict(l=12,r=12,t=52,b=12),xaxis=dict(type='category',rangeslider_visible=False,title='Trading session / block end'),yaxis_title='Price (quote currency)',showlegend=False)
    if event_label:
        pos=len(labels)-1 if event_position is None else event_position
        fig.add_annotation(x=labels[pos],y=1.01,yref='paper',text=event_label,
            showarrow=False,yanchor='bottom',font=dict(color='#d97706',size=13))
        fig.update_layout(margin=dict(l=12,r=12,t=85,b=12))
    st.plotly_chart(fig,use_container_width=True)


def event_candle_frames(p,event,daily,weekly,mode,full_week,future,next_days,next_weeks):
    event_ts=pd.Timestamp(event)
    future=future.loc[future.index>event_ts].sort_index()
    all_prices=pd.concat([p.loc[p.index<=event_ts],future]).sort_index()
    all_prices=all_prices.loc[~all_prices.index.duplicated(keep='last')]
    event_daily=p.loc[[event_ts]].copy()
    event_daily['Start']=event_daily.index
    event_daily['End']=event_daily.index
    following_daily=future.head(next_days).copy()
    following_daily['Start']=following_daily.index
    following_daily['End']=following_daily.index
    daily_all=pd.concat([daily,event_daily,following_daily])
    if mode=='Completed calendar weeks':
        week=event_ts.to_period('W-FRI')
        current=all_prices.loc[all_prices.index.to_period('W-FRI')==week]
        after=all_prices.loc[all_prices.index.to_period('W-FRI')>week]
        next_blocks=[aggregate(block) for _,block in after.groupby(after.index.to_period('W-FRI'))][:next_weeks]
    else:
        all_from_event=all_prices.loc[all_prices.index>=event_ts]
        current=all_from_event.head(5)
        after=all_from_event.iloc[5:]
        next_blocks=[aggregate(after.iloc[i:i+5]) for i in range(0,min(len(after),5*next_weeks),5)]
    if not full_week:
        current=current.loc[current.index<=event_ts]
    event_week=pd.DataFrame([aggregate(current)],columns=weekly.columns)
    event_week.index=pd.DatetimeIndex(event_week.End,name='Date')
    following_weekly=pd.DataFrame(next_blocks,columns=weekly.columns)
    following_weekly.index=pd.DatetimeIndex(following_weekly.End,name='Date')
    weekly_all=pd.concat([weekly,event_week,following_weekly])
    st.caption(f'Selected week / block: {current.index[0].date()} to {current.index[-1].date()}. '
        + ('Full available event week; may include sessions after the selected day.' if full_week
           else 'Event-week candle uses data only through the selected day.')
        + ' Following weeks use available historical sessions; the most recent block may be incomplete.')
    return daily_all,weekly_all


def show_daily_weekly(p,event,daily,weekly,days,weeks,mode,symbol,adjusted,key_prefix,
                      show_move=True,future=None,next_days=0,next_weeks=0):
    scope=st.radio('Selected-week candle',
        ['Full selected week (available sessions)','Only through selected day'],
        horizontal=True,key=key_prefix+'_event_week_scope',
        help='Full calendar week includes later sessions in that week. In rolling mode, the event block starts on the selected day and contains up to five sessions.')
    if future is None:
        future=p.iloc[:0]
    daily_all,weekly_all=event_candle_frames(p,event,daily,weekly,mode,scope.startswith('Full'),future,next_days,next_weeks)
    for name,frame,count,before,after,label in [
        ('Daily',daily_all,days,len(daily),next_days,'Selected day'),
        ('Weekly',weekly_all,weeks,len(weekly),next_weeks,'Selected week / block')]:
        actual_after=len(frame)-before-1
        next_label=f' + next {actual_after}' if actual_after else ''
        st.subheader(f'{name} candles — previous {before} + {label.lower()}{next_label}')
        if name=='Weekly': st.caption(mode)
        if before<count:
            st.warning(f'Only {before} of {count} preceding candles available.')
        chart(frame,f'{symbol} — {name.lower()} candles including {event}',event_label=label,event_position=before)
        table=describe(frame)
        if not show_move:
            table=table.drop(columns=['Body change (%)'],errors='ignore')
        table.insert(0,'Period',['Previous']*before+[label]+['Next']*actual_after)
        table=add_calendar_labels(table,'End') if name=='Daily' else add_weekly_labels(table)
        st.write('Candle sequence: '+' → '.join(table.Shape))
        display_table(table)
        st.download_button(f'Download {name.lower()} candles (CSV)',
            table.to_csv(index=False,date_format='%Y-%m-%d'),
            file_name=f'{symbol}_{event}_{name.lower()}_candles.csv',
            mime='text/csv',key=key_prefix+'_'+name+'_csv')


def viewer_page():
    st.title('2 · Direct stock and date analyzer')
    st.write('Enter a ticker and any trading date to view all candle timeframes directly. No percentage filter or movement scan is needed.')
    with st.form('viewer_inputs'):
        c1,c2=st.columns(2)
        symbol=c1.text_input('Stock ticker',value='NVDA',key='viewer_symbol').strip().upper()
        event=c2.date_input('Date to investigate',value=date.today()-timedelta(days=1),
            min_value=date(1900,1,1),max_value=date.today(),key='viewer_date')
        with st.expander('Optional price settings'):
            adjusted=st.checkbox('Adjust prices for dividends as well as splits',value=False,key='viewer_adjusted')
        submit=st.form_submit_button('Show all candles',type='primary')
    if submit:
        st.session_state.pop('viewer_direct_selection',None)
        if not symbol:
            st.error('Enter a stock ticker.')
        else:
            st.session_state['viewer_direct_selection']=(symbol,event,adjusted)
    selected=st.session_state.get('viewer_direct_selection')
    if selected is not None:
        show_selected_candles(*selected,key_prefix='viewer',show_move=False)


# Intraday timestamps must never pass through clean_prices(), which normalizes
# dates and would discard all but one candle per trading session.
_INTRADAY_OHLC=['Open','High','Low','Close']

@st.cache_data(ttl=1800,show_spinner=False)
def download_intraday(symbol,session,interval,adjusted,last_session=None):
    last_session=last_session or session
    raw=yf.Ticker(symbol).history(
        start=str(session),end=str(last_session+timedelta(days=1)),
        interval=interval,auto_adjust=adjusted,prepost=False,
        actions=False,raise_errors=True,timeout=20)
    if raw is None or raw.empty:
        return pd.DataFrame(columns=_INTRADAY_OHLC)
    data=raw[_INTRADAY_OHLC].apply(pd.to_numeric,errors='coerce').dropna()
    data.index=pd.DatetimeIndex(data.index)
    data=data.loc[(data.index.date>=session)&(data.index.date<=last_session)]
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

def intraday_chart(frame,title,key,event=None):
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
    if event is not None:
        positions=[i for i,d in enumerate(frame.index.date) if d==event]
        if positions:
            fig.add_shape(type='rect',xref='x',yref='paper',x0=positions[0]-.5,x1=positions[-1]+.5,
                          y0=0,y1=1,fillcolor='#eab308',opacity=.12,line_width=0,layer='below')
            fig.add_annotation(x=labels[positions[0]],y=1.01,yref='paper',text='Selected day',
                               showarrow=False,yanchor='bottom',font=dict(color='#d97706',size=12))
            fig.update_layout(margin=dict(l=12,r=12,t=80,b=12))
    st.plotly_chart(fig,use_container_width=True,key=key)
    st.caption(f'{len(frame):,} candles. Times shown in {tz}.')
    export=add_calendar_labels(frame.rename_axis('Candle start').reset_index(),'Candle start')
    if event is not None:
        export.insert(0,'Period',['Previous' if d<event else 'Next' if d>event else 'Selected day' for d in frame.index.date])
    st.download_button('Download '+title.split(' · ')[-1]+' (CSV)',
        export.to_csv(index=False),
        file_name=key+'.csv',mime='text/csv',key=key+'_csv')

def select_sessions(frame,sessions):
    if frame.empty:
        return frame.copy()
    return frame.loc[pd.Index(frame.index.date).isin(sessions)].copy()


def hourly_for_sessions(symbol,sessions,adjusted):
    if not sessions:
        return pd.DataFrame(columns=_INTRADAY_OHLC),[]
    sessions=sorted(set(sessions))
    try:
        data=download_intraday(symbol,sessions[0],'60m',adjusted,last_session=sessions[-1])
        data=select_sessions(data,sessions)
        available=set(data.index.date) if not data.empty else set()
        missing=[f'{d}: no hourly data returned' for d in sessions if d not in available]
        return data,missing
    except Exception as exc:
        # An older start date can cause the entire range to be rejected.
        # Recover the two most recent requested sessions independently.
        data,missing=fetch_intraday_sessions(symbol,sessions[-2:],'60m',adjusted)
        if len(sessions)>2:
            missing.insert(0,f'Full range unavailable: {str(exc)[:300]}. Tried the last two requested sessions only.')
        return data,missing


def intraday_section(symbol,event,adjusted,prior_dates,key_prefix,future_dates=None,next_4h=0):
    st.subheader('Intraday candles')
    prior_dates=sorted(set(d for d in prior_dates if d<event))
    prior=prior_dates[-1] if prior_dates else None
    n=int(st.number_input('4-hour chart: number of previous trading days',
        min_value=0,max_value=30,value=3,step=1,key=key_prefix+'_4h_days',
        help='Choose 0 for the selected date alone. The selected date is always included.'))
    before_four=prior_dates[-n:] if n else []
    after_four=sorted(set(d for d in (future_dates or []) if d>event))[:next_4h]
    four_sessions=before_four+[event]+after_four
    if len(before_four)<n:
        st.warning(f'Only {len(before_four)} of {n} previous trading days are available.')
    st.markdown('**1-hour chart settings**')
    c1,c2=st.columns(2)
    prev_hours=int(c1.number_input('Number of previous hourly candles',
        min_value=0,max_value=60,value=7,step=1,key=key_prefix+'_1h_previous',
        help='Count trading-session candles immediately before the selected day, not elapsed clock hours.'))
    all_current=c2.checkbox('Show all selected-day hourly candles',value=True,key=key_prefix+'_1h_all_current')
    current_hours=None
    if not all_current:
        current_hours=int(c2.number_input('Selected day: first N hourly candles',
            min_value=0,max_value=24,value=3,step=1,key=key_prefix+'_1h_current'))
    # Request enough prior sessions even for symbols with short sessions.
    hour_sessions=(prior_dates[-prev_hours:] if prev_hours else [])+[event]
    st.caption('Regular trading hours only. Selected-day candles show what happened during the move, '
               'not information available before it.')
    with st.spinner('Downloading hourly historical candles…'):
        hourly,hour_errors=hourly_for_sessions(symbol,before_four+[event]+hour_sessions,adjusted)
        if after_four:
            try:
                optional_hourly,_=hourly_for_sessions(symbol,after_four,adjusted)
                if not optional_hourly.empty:
                    hourly=pd.concat([hourly,optional_hourly]).sort_index() if not hourly.empty else optional_hourly
                    hourly=hourly.loc[~hourly.index.duplicated(keep='last')]
            except Exception:
                pass
    available_after=set(hourly.index.date).intersection(after_four) if not hourly.empty else set()
    actual_four=before_four+[event]+sorted(available_after)
    next_label=f' + {len(available_after)} following trading days' if available_after else ''
    st.markdown('#### 4-hour candles')
    st.caption(f'{len(before_four)} previous trading days + selected day{next_label} ({actual_four[0]} to {actual_four[-1]}). '
               'Aggregated from 1-hour data, anchored to the first returned hourly candle of each session. '
               'The last block may be shorter than four hours; missing hourly data may affect the aggregation.')
    intraday_chart(four_hour_candles(select_sessions(hourly,four_sessions)),
                   f'{symbol} · 4-hour candles',key_prefix+'_4h',event=event)
    st.markdown('#### 1-hour candles')
    if hourly.empty:
        previous_hourly=hourly.copy()
        current_hourly=hourly.copy()
    else:
        previous_hourly=hourly.loc[hourly.index.date<event].tail(prev_hours) if prev_hours else hourly.iloc[:0]
        current_hourly=hourly.loc[hourly.index.date==event]
    available_current=len(current_hourly)
    if current_hours is not None:
        current_hourly=current_hourly.head(current_hours)
    st.caption(f'Previous hourly candles shown: {len(previous_hourly)}/{prev_hours}. '
               f'Selected-day hourly candles shown: {len(current_hourly)}/{available_current} available. '
               'The last hourly candle of a session can be shorter than 60 minutes.')
    if len(previous_hourly)<prev_hours:
        st.warning('Fewer previous hourly candles were available than requested.')
    if current_hours is not None and available_current<current_hours:
        st.warning('Fewer selected-day hourly candles were available than requested.')
    if available_current==0:
        st.info('No selected-day hourly data returned.')
    shown=pd.concat([previous_hourly,current_hourly]).sort_index()
    intraday_chart(shown,f'{symbol} · 1-hour candles',key_prefix+'_1h')
    if hour_errors:
        st.warning('Hourly data missing for one or more sessions. Yahoo Finance limits historical intraday coverage.')
        with st.expander('Hourly data details'):
            for msg in hour_errors: st.write(msg)
    st.markdown('#### 1-minute candles — separate trading sessions')
    if st.checkbox('Load 1-minute candles',value=True,key=key_prefix+'_load_1m'):
        for label,session,suffix in [('Previous trading day',prior,'previous'),('Selected day',event,'selected')]:
            st.markdown(f'##### {label}'+(f' — {session}' if session is not None else ''))
            if session is None:
                st.info('No previous trading session was found.')
                continue
            with st.spinner(f'Downloading 1-minute candles for {session}…'):
                minute,minute_errors=fetch_intraday_sessions(symbol,[session],'1m',adjusted)
            intraday_chart(minute,f'{symbol} · 1-minute candles — {session}',key_prefix+'_1m_'+suffix)
            if minute_errors:
                st.warning(f'1-minute candles unavailable for {session}. Yahoo Finance only retains limited recent minute-level history.')
                with st.expander('Minute data details'):
                    for msg in minute_errors: st.write(msg)
    st.caption('Historical intraday availability depends on Yahoo Finance. No candles are fabricated or substituted. '
               'An ongoing session may have incomplete candles.')


def show_selected_candles(symbol,event,adjusted,key_prefix='scan',show_move=True):
    st.divider()
    st.header(f'{symbol} — Candle analysis for {event}')
    c1,c2=st.columns(2)
    days=c1.number_input('Previous daily candles',1,60,3,key=key_prefix+'_daily_count')
    weeks=c2.number_input('Previous weekly candles',1,52,3,key=key_prefix+'_weekly_count')
    next_days=int(c1.number_input('Next daily candles',0,60,1,key=key_prefix+'_next_days'))
    next_weeks=int(c2.number_input('Next weekly candles',0,52,1,key=key_prefix+'_next_weeks'))
    next_4h=int(st.number_input('4-hour chart: number of next trading days',0,30,1,key=key_prefix+'_next_4h'))
    st.caption('Set next candles to 0 to hide following periods. Following candles are historical outcomes, not predictions.')
    mode=st.radio('Weekly candle definition',
        ['Completed calendar weeks','Rolling 5-session blocks'],key=key_prefix+'_week_mode')
    p=get_prices(symbol,event-timedelta(days=max(100,int(weeks)*9+40,int(days)*3+40)),event,adjusted)
    if p is None: return
    if pd.Timestamp(event) not in p.index:
        before=p.loc[p.index<pd.Timestamp(event)]
        hint=f' Last available trading date: {before.index[-1].date()}.' if len(before) else ''
        st.warning('No daily candle for this date. It may be a weekend, holiday or missing data.'+hint)
        return
    daily,weekly=previous(p,event,int(days),int(weeks),mode)
    prior=p.loc[p.index<pd.Timestamp(event)]
    horizon=max(14,next_days*3+14,next_weeks*10+21,next_4h*3+14)
    future=p.iloc[:0]
    end=min(event+timedelta(days=horizon),date.today())
    if end>event:
        extra=get_prices(symbol,event+timedelta(days=1),end,adjusted,optional=True)
        if extra is not None:
            future=extra.loc[extra.index>pd.Timestamp(event)]
    if show_move:
        row=p.loc[pd.Timestamp(event)]
        c1,c2=st.columns(2)
        if len(prior):
            c1.metric('Selected day: close-to-close',f'{100*(row.Close/prior.Close.iloc[-1]-1):+.2f}%')
        c2.metric('Selected day: open-to-close',f'{100*(row.Close/row.Open-1):+.2f}%')
    st.caption(f'Dividend-adjusted: {adjusted}. Selected-day and selected-week candles are identified separately from the preceding candles.')
    if event==date.today():
        st.warning('Today’s candle may not yet be final.')
    show_daily_weekly(p,event,daily,weekly,days,weeks,mode,symbol,adjusted,key_prefix=key_prefix,show_move=show_move,
                      future=future,next_days=next_days,next_weeks=next_weeks)
    st.caption('Candle shape labels are simple OHLC geometry rules; a hammer-like or shooting-star-like shape does not establish a reversal pattern without trend context.')
    intraday_section(symbol,event,adjusted,list(prior.index.date),key_prefix=key_prefix,
                     future_dates=list(future.index.date),next_4h=next_4h)
