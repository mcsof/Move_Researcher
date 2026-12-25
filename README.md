# Stock Move Research — two independent tools

## Deploy on Streamlit Community Cloud
Upload `app.py`, `ui.py`, `core.py`, `requirements.txt`, `scan_app.py` and `candle_app.py` to the root of your GitHub repository. At https://share.streamlit.io/ choose the repository and `app.py` as the main file. The sidebar contains both tools. For two independent deployments, use `scan_app.py` and `candle_app.py` as separate main files in the same repository. The copy-date button only shares state within the combined app, not across deployments.

## Run locally

```sh
pip install -r requirements.txt
streamlit run app.py
```

App 1 finds every trading session in an inclusive date interval whose daily absolute move falls in the chosen band. Close-to-close is the default, with open-to-close optional. Choose either direction or both. Download results as CSV or prefill the viewer in the combined app.

App 2 accepts any trading date, and shows previous daily candles and previous weekly candles. Calendar weeks are Friday-ending and exclude the event week entirely. Rolling five-session blocks are an alternative. The event day is never included in the preceding candles. Non-trading dates are not silently substituted. Chart labels use the actual last session in a block. Download OHLC and candle shapes separately.

Data: Yahoo Finance via yfinance. Default historical OHLC are split-adjusted by Yahoo; optional dividend adjustment uses auto_adjust=True. Data may be delayed or incomplete, especially current-day bars. Dates follow trading sessions. No API key is required; external availability is not guaranteed. This tool is descriptive, not a trading signal.
