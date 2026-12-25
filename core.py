"""Pure historical OHLC operations, independent of the UI."""
import numpy as np
import pandas as pd

OHLC = ['Open','High','Low','Close']


def clean_prices(raw):
    if raw is None or raw.empty:
        return pd.DataFrame(columns=OHLC, index=pd.DatetimeIndex([],name='Date'))
    raw = raw.copy()
    if isinstance(raw.columns,pd.MultiIndex):
        for level in range(raw.columns.nlevels):
            if set(OHLC).issubset(raw.columns.get_level_values(level)):
                raw.columns=raw.columns.get_level_values(level)
                break
    df=raw[OHLC].apply(pd.to_numeric,errors='coerce').dropna()
    df.index=pd.DatetimeIndex(df.index).tz_localize(None).normalize()
    df=df[~df.index.duplicated(keep='last')].sort_index()
    valid=(df>0).all(axis=1)&(df.High>=df[['Open','Close','Low']].max(axis=1))&(df.Low<=df[['Open','Close','High']].min(axis=1))
    return df.loc[valid].rename_axis('Date')


def scan(prices,start,end,minimum=3.,maximum=5.,direction='Both',basis='Close to previous close'):
    d=prices.copy()
    d['Previous close']=d.Close.shift(1)
    ref=d['Previous close'] if basis=='Close to previous close' else d.Open
    d['Change (%)']=100*(d.Close/ref-1)
    m=d['Change (%)'].abs()
    mask=(m>=minimum-1e-9)&(d.index>=pd.Timestamp(start))&(d.index<=pd.Timestamp(end))
    if maximum is not None:
        mask &= m<=maximum+1e-9
    if direction=='Bullish': mask &= d['Change (%)']>0
    elif direction=='Bearish': mask &= d['Change (%)']<0
    else: mask &= d['Change (%)']!=0
    d=d.loc[mask & np.isfinite(d['Change (%)'])].copy()
    d['Direction']=np.where(d['Change (%)']>0,'Bullish','Bearish')
    return d[['Previous close','Open','High','Low','Close','Change (%)','Direction']].reset_index()


def aggregate(block):
    return {'Start':block.index[0], 'End':block.index[-1], 'Open':block.Open.iloc[0], 'High':block.High.max(), 'Low':block.Low.min(), 'Close':block.Close.iloc[-1]}


def previous(prices,event,days=3,weeks=3,week_mode='Completed calendar weeks'):
    event=pd.Timestamp(event).normalize()
    if event not in prices.index:
        raise ValueError('Selected date has no trading session in the retrieved data.')
    p=prices.loc[prices.index<event]
    daily=p.tail(days).copy()
    daily['Start']=daily.index; daily['End']=daily.index
    records=[]
    if week_mode=='Rolling 5-session blocks':
        n=min(weeks,len(p)//5)
        blocks=p.tail(n*5) if n else p.iloc[:0]
        for i in range(0,len(blocks),5): records.append(aggregate(blocks.iloc[i:i+5]))
    else:
        event_week=event.to_period('W-FRI')
        eligible=p.loc[p.index.to_period('W-FRI')<event_week]
        # The download's first week might start midweek. Exclude it conservatively.
        first_week=prices.index[0].to_period('W-FRI')
        eligible=eligible.loc[eligible.index.to_period('W-FRI')>first_week]
        for _,block in eligible.groupby(eligible.index.to_period('W-FRI')):
            records.append(aggregate(block))
        records=records[-weeks:]
    weekly=pd.DataFrame(records,columns=['Start','End']+OHLC)
    weekly.index=pd.DatetimeIndex(weekly.End,name='Date')
    return daily,weekly


def candle_shape(row):
    o,h,l,c=[float(row[k]) for k in OHLC]
    r=h-l; b=abs(c-o); u=h-max(o,c); w=min(o,c)-l
    color='Bullish' if c>o else 'Bearish' if c<o else 'Flat'
    if r<=0: return 'Flat'
    if b<=.10*r: return 'Doji'
    if b>=.85*r: return color+' marubozu-like'
    if w>=2*b and u<=.15*r: return 'Hammer-like'
    if u>=2*b and w<=.15*r: return 'Shooting-star-like'
    if b<=.30*r and u>=.20*r and w>=.20*r: return 'Spinning top'
    return color+' candle'


def describe(frame):
    d=frame[['Start','End']+OHLC].copy()
    d['Color']=np.select([d.Close>d.Open,d.Close<d.Open],['Green','Red'],default='Flat')
    d['Shape']=d.apply(candle_shape,axis=1) if len(d) else pd.Series(index=d.index,dtype=str)
    d['Body change (%)']=100*(d.Close/d.Open-1)
    return d.reset_index(drop=True)
