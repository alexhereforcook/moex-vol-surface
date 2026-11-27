# volatility-sber: MOEX implied volatility surfaces

Implied volatility (IV) surfaces for options on the Moscow Exchange (MOEX): single-stock options (Sberbank,
Gazprom and others) and futures options (RTS index, USD/RUB `Si`, CNY/RUB, Brent, gold, MOEX index). Each surface is
compared with realized volatility to show whether options are currently priced rich or cheap.

Data comes from the free MOEX ISS API (no key). The repository contains code only: run the scripts to download the
data and build the pages yourself. UI labels and code comments are in Russian.

![Dashboard: ATM IV vs realized volatility across assets](docs/img/dashboard.png)

![SBER: IV vs realized, IV surface, smiles, ATM term structure](docs/img/surface.png)

*Screenshots are from snapshots taken in November 2026.*

## What it does

1. **Forward and discount factor** per expiry from put-call parity, `C − P = DF·(F − K)`, as a regression across
   strikes. Rates and dividends come out of the prices instead of being guessed.
2. **IV** from Black-76 on out-of-the-money options (puts below the forward, calls above), using exchange clearing
   settlement prices. Points pinned at the minimum price are dropped.
3. **Smoothing**: an SVI fit (Gatheral) per expiry,
   `w(k) = a + b(ρ(k − m) + √((k − m)² + σ²))`, where `w = IV²·T` and `k = ln(K/F)`.
4. **Surface**: linear interpolation of total variance across maturities, limited to the strike range with data.
5. **Realized volatility** from weekday closes (weekend sessions understate it). Returns across dividend gaps are
   excluded.

Futures options on MOEX are margined, so there is no discounting and the forward is `F = K + C − P`.

## Run

```bash
pip install -r requirements.txt
python fetch_moex.py GAZP     # 5-10 min: option board + daily candles -> data/GAZP/
python model.py GAZP          # parity forwards, Black-76 IV, SVI fits, surface grid
python realized.py GAZP       # realized volatility, IV vs RV
python plot_surface.py GAZP   # interactive page -> GAZP_vol_surface.html
python dashboard.py SBER GAZP RTS Si CNY BR GOLD MIX   # summary page -> dashboard.html
python report_pdf.py          # PDF report over all downloaded assets
python screener.py 2026-12-16 # every stock with options: ATM IV vs realized, spread, liquidity (~15 min)
```

The asset is the first argument (default `SBER`): a stock ticker or a futures code (`Si`, `RTS`, `BR`, `GOLD`, ...).
Supported tickers are listed in `common.py`. ISS sometimes rejects non-Russian IP addresses; if `fetch_moex.py` times
out, try a direct connection.

## Limitations

- Only expiries with live quotes go into the surface: at least 4 two-sided OTM quotes and a median spread of at most
  30 IV points. On the other series the settlement prices are set by the exchange's model and are often inconsistent
  with each other (calendar arbitrage); they are shown as hollow points on the term structure chart.
- Settlement prices are not trade prices. Bid/ask spreads on most underlyings other than Si and RTS are wide, so a
  "rich" or "cheap" reading is not by itself a tradable signal.
- This is a research tool. Nothing here is investment advice or a claim of profitability.

## Files

| File | Purpose |
|---|---|
| `common.py` | asset from the command line, paths, underlying registry |
| `fetch_moex.py` | ISS download |
| `model.py` | forwards, IV, SVI, surface grid |
| `realized.py` | realized volatility, IV/RV, expected move |
| `plot_surface.py` | interactive HTML page (Plotly: 3D surface, smiles, term structure) |
| `dashboard.py` | summary page over all assets |
| `report_pdf.py` | PDF report |
| `screener.py` | stock option screener |
| `paper_trade/` | marking a hypothetical position (`trade.json`) on live quotes |
