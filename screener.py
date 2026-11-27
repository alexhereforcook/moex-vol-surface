"""Скринер: где опционы на акции Мосбиржи дорогие, а где дешёвые относительно реального движения.

Для каждой акции с опционами на ближайшую квартальную экспирацию:
  * форвард — из паритета пут-колл на расчётных ценах около денег (дивиденды учитываются сами);
  * ATM IV — по расчётным ценам клиринга (интерполяция OTM-улыбки в точке K = F)
    и по середине живого спреда, если он есть;
  * спред bid/ask в пунктах IV — мера ликвидности;
  * реализованная волатильность 20/60/250 дней по будним закрытиям; дневные падения > 8%
    (вероятные дивидендные гэпы) исключены из 20/60 дней и перечислены в колонке gaps.

Запуск:  python screener.py [ДАТА_ЭКСПИРАЦИИ]   (по умолчанию 2026-12-16)
Результат: data/screener.csv и таблица в консоли.
"""
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.stats import norm

ISS = "https://iss.moex.com/iss/"
HERE = os.path.dirname(os.path.abspath(__file__))
EXPIRY = sys.argv[1] if len(sys.argv) > 1 else "2026-12-16"
RATE = 0.14              # для дисконт-фактора; форвард всё равно берётся из паритета
N_NEAR = 3               # страйков с каждой стороны от цены


def get(path, tries=5):
    for i in range(tries):
        try:
            with urllib.request.urlopen(ISS + path, timeout=14) as r:
                return json.loads(r.read().decode("utf-8-sig"))
        except Exception:
            time.sleep(1.5 + i)
    return None


def tbl(block):
    return pd.DataFrame(block["data"], columns=block["columns"])


def b76(F, K, T, s, DF, call):
    v = s * np.sqrt(T)
    d1 = (np.log(F / K) + 0.5 * v * v) / v
    d2 = d1 - v
    return DF * (F * norm.cdf(d1) - K * norm.cdf(d2)) if call else DF * (K * norm.cdf(-d2) - F * norm.cdf(-d1))


def iv(p, F, K, T, DF, call):
    if not (p > 0):
        return np.nan
    try:
        return brentq(lambda s: b76(F, K, T, s, DF, call) - p, 1e-3, 5.0)
    except ValueError:
        return np.nan


def option(secid):
    d = get(f"engines/futures/markets/options/securities/{secid}.json?iss.meta=off&iss.only=securities,marketdata")
    if not d:
        return None
    s, m = tbl(d["securities"]), tbl(d["marketdata"])
    if s.empty:
        return None
    s, m = s.iloc[0], (m.iloc[0] if not m.empty else {})
    return dict(type=s.OPTIONTYPE, K=float(s.STRIKE), settle=s.SETTLEPRICE_CLR, und=s.UNDERLYINGSETTLEPRICE,
                bid=m.get("BID"), ask=m.get("OFFER"), vol=m.get("VOLTODAY"), oi=m.get("OPENPOSITION"))


def realized(ticker, board="TQBR", market="shares"):
    start = (pd.Timestamp.today() - pd.Timedelta(days=420)).strftime("%Y-%m-%d")
    rows, pos, cols = [], 0, None
    while True:
        d = get(f"engines/stock/markets/{market}/boards/{board}/securities/{ticker}/candles.json"
                f"?interval=24&from={start}&iss.meta=off&start={pos}")
        if not d or not d["candles"]["data"]:
            break
        rows += d["candles"]["data"]
        cols = d["candles"]["columns"]
        pos += len(d["candles"]["data"])
    if not rows:
        return {}
    c = pd.DataFrame(rows, columns=cols)
    c = c.assign(begin=pd.to_datetime(c.begin)).set_index("begin").close
    c = c[c.index.dayofweek < 5]
    r = np.log(c).diff().dropna()
    # ISS больше не отдаёт дивиденды: дневное падение > 8% считаем возможным дивидендным гэпом,
    # исключаем из 20/60-дневной волатильности и показываем в колонке gaps (проверить руками)
    gaps = r[r < -0.08]
    r_clean = r.drop(gaps.index)
    out = {f"rv{w}": r_clean.tail(w).std() * np.sqrt(252) for w in (20, 60)}
    out["rv250"] = r.tail(250).std() * np.sqrt(252)          # год — как есть, с гэпами
    out["gaps"] = ", ".join(f"{d:%d.%m.%y} {v * 100:.0f}%" for d, v in gaps.items())
    return out


def analyse(row):
    try:
        return _analyse(row)
    except Exception as e:
        return dict(ticker=row["underlying_asset"], note=f"ошибка: {e}")


def _analyse(row):
    name, under = row["name"], row["underlying_asset"]
    sec = get(f"statistics/engines/futures/markets/options/series/{name}/securities.json?iss.meta=off")
    if not sec:
        return None
    s = tbl(sec["securities"])
    s = s[s.is_traded == 1]
    strikes = np.sort(s.strike.unique())
    ref = row["central_strike"]
    near = strikes[np.argsort(np.abs(strikes - ref))][: 2 * N_NEAR + 1]
    ids = list(s[s.strike.isin(near)].secid)
    with ThreadPoolExecutor(6) as ex:
        opts = pd.DataFrame([o for o in ex.map(option, ids) if o])
    if opts.empty:
        return None
    S = float(opts.und.median())
    if not (0.6 < ref / S < 1.6):            # страйки не пересчитаны после сплита и т.п.
        return dict(ticker=under, spot=S, note="страйки не совпадают с ценой")
    T = (pd.Timestamp(EXPIRY) - pd.Timestamp.today().normalize()).days / 365
    DF = np.exp(-RATE * T)
    piv = opts.pivot_table(index="K", columns="type", values="settle").dropna()
    F = float(np.median(piv.index + (piv.C - piv.P) / DF)) if len(piv) else S / DF
    # OTM-улыбка по расчётным ценам и по живому спреду
    rows = []
    for o in opts.itertuples():
        call = o.type == "C"
        if (call and o.K < F) or (not call and o.K > F):
            continue
        two_sided = (o.bid or 0) > 0 and (o.ask or 0) > (o.bid or 0)
        rows.append(dict(K=o.K, iv_settle=iv(o.settle, F, o.K, T, DF, call),
                         iv_mid=iv((o.bid + o.ask) / 2, F, o.K, T, DF, call) if two_sided else np.nan,
                         spread=(iv(o.ask, F, o.K, T, DF, call) - (iv(o.bid, F, o.K, T, DF, call) or 0)) * 100
                         if two_sided else np.nan))
    sm = pd.DataFrame(rows).sort_values("K")
    k = np.log(sm.K / F)

    def atm(col):
        ok = sm[col].notna()
        return float(np.interp(0, k[ok], sm[col][ok])) if ok.sum() >= 2 else np.nan

    rv = realized(under) if under != "IMOEX" else realized("IMOEX", "SNDX", "index")
    return dict(ticker=under, spot=S, F=F, iv_settle=atm("iv_settle"), iv_live=atm("iv_mid"),
                spread_pp=float(sm.spread.median()) if sm.spread.notna().any() else np.nan,
                quoted=int(sm.spread.notna().sum()), oi=int(opts.oi.fillna(0).sum()),
                vol_today=int(opts.vol.fillna(0).sum()), **rv)


def main():
    d = get("statistics/engines/futures/markets/options/series.json?iss.meta=off&series_type=Q")
    ser = tbl(d["series"])
    ser = ser[(ser.option_on_spot == 1) & (ser.expiration_date == EXPIRY) & (ser.is_traded == 1)]
    print(f"серий на {EXPIRY}: {len(ser)}")
    res = []
    with ThreadPoolExecutor(3) as ex:
        for r in ex.map(analyse, ser.to_dict("records")):
            if r:
                res.append(r)
                print(" ", r["ticker"], end="", flush=True)
    print()
    df = pd.DataFrame(res)
    for c in ("iv_live", "iv_settle", "rv20", "rv60"):
        if c not in df:
            df[c] = np.nan
    df["iv"] = df.iv_live.fillna(df.iv_settle)
    df["iv_rv60"] = df.iv / df.rv60
    df["iv_rv20"] = df.iv / df.rv20
    df.sort_values("iv_rv60", ascending=False).to_csv(os.path.join(HERE, "data", "screener.csv"), index=False)
    show = df.sort_values("iv_rv60", ascending=False)
    pd.set_option("display.width", 250)
    cols = ["ticker", "spot", "iv_settle", "iv_live", "rv20", "rv60", "rv250", "iv_rv60", "spread_pp", "quoted",
            "vol_today", "oi", "gaps", "note"]
    print(show[[c for c in cols if c in show]].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
