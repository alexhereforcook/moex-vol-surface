"""Учёт виртуальной сделки: текущая оценка позиции и P&L по живым котировкам Мосбиржи.

Запуск:  python paper_trade/track.py     -> печатает отчёт и дописывает строку в paper_trade/history.csv

Оценка позиции:
  * «если закрыть сейчас» — продажа по bid (с биржевой комиссией тейкера и брокерской) — честный P&L;
  * «по середине спреда» — справедливая оценка без издержек выхода;
  * «по расчётной цене биржи» — так считается вариационная маржа на клиринге.
Рубли = пункты × стоимость пункта (STEPPRICE / MINSTEP, зависит от курса доллара).
"""
import csv
import json
import os
import time
import urllib.request
from datetime import datetime, timezone, timedelta

import numpy as np
from scipy.optimize import brentq
from scipy.stats import norm

HERE = os.path.dirname(os.path.abspath(__file__))
ISS = "https://iss.moex.com/iss/"
MSK = timezone(timedelta(hours=3))


def get(path):
    for i in range(6):
        try:
            with urllib.request.urlopen(ISS + path, timeout=14) as r:
                return json.loads(r.read().decode("utf-8-sig"))
        except Exception:
            time.sleep(2 + i)
    raise RuntimeError(f"ISS не ответил: {path}")


def quote(secid, engine):
    d = get(f"engines/futures/markets/{engine}/securities/{secid}.json?iss.meta=off&iss.only=securities,marketdata")
    s = dict(zip(d["securities"]["columns"], d["securities"]["data"][0]))
    m = dict(zip(d["marketdata"]["columns"], d["marketdata"]["data"][0]))
    return s, m


def b76(F, K, T, s, call):
    v = s * np.sqrt(T)
    d1 = (np.log(F / K) + 0.5 * v * v) / v
    d2 = d1 - v
    return F * norm.cdf(d1) - K * norm.cdf(d2) if call else K * norm.cdf(-d2) - F * norm.cdf(-d1)


def iv(p, F, K, T, call):
    try:
        return brentq(lambda s: b76(F, K, T, s, call) - p, 1e-3, 5)
    except ValueError:
        return float("nan")


def rub(x, sign=False):
    return (f"{x:+,.0f}" if sign else f"{x:,.0f}").replace(",", " ") + " ₽"


def main():
    t = json.load(open(os.path.join(HERE, "trade.json")))
    now = datetime.now(MSK)
    fs, fm = quote(t["underlying"], "forts")
    F = fm.get("LAST") or (fm["BID"] + fm["OFFER"]) / 2
    rub_pt = fs["STEPPRICE"] / fs["MINSTEP"]
    T = max((datetime.fromisoformat(t["expiry"] + "T18:50:00+03:00") - now).total_seconds() / 86400 / 365, 1e-6)
    fee = t["exchange_fee_taker_rub"] + t["broker_fee_rub"]

    entry_pts = sum(l["entry"] * l["qty"] for l in t["legs"])
    n_contracts = sum(l["qty"] for l in t["legs"])
    bid = mid = settle = 0.0
    rows, ivs, vega, theta, delta = [], [], 0, 0, 0
    for l in t["legs"]:
        s, m = quote(l["secid"], "options")
        b, a = m.get("BID") or 0, m.get("OFFER") or 0
        md = (b + a) / 2 if b and a else (b or a)
        st = s.get("SETTLEPRICE_CLR") or s.get("PREVSETTLEPRICE")
        call = l["type"] == "C"
        sig = iv(md, F, l["strike"], T, call) if md else float("nan")
        if sig == sig:
            v = sig * np.sqrt(T)
            d1 = (np.log(F / l["strike"]) + 0.5 * v * v) / v
            vega += F * norm.pdf(d1) * np.sqrt(T) / 100 * l["qty"]
            theta += -F * norm.pdf(d1) * sig / (2 * np.sqrt(T)) / 365 * l["qty"]
            delta += (norm.cdf(d1) if call else norm.cdf(d1) - 1) * l["qty"]
            ivs.append(sig)
        bid += b * l["qty"]
        mid += md * l["qty"]
        settle += st * l["qty"]
        rows.append((l["name"], l["entry"], b, a, md, st, sig))

    entry_rub = entry_pts * rub_pt + fee * n_contracts
    pnl_close = bid * rub_pt - fee * n_contracts - entry_rub
    pnl_mid = mid * rub_pt - entry_rub
    pnl_settle = settle * rub_pt - entry_rub
    intrinsic = sum(max(F - l["strike"], 0) if l["type"] == "C" else max(l["strike"] - F, 0) for l in t["legs"])
    be_lo = t["legs"][1]["strike"] - (entry_pts + 2 * fee * n_contracts / rub_pt)
    be_hi = t["legs"][0]["strike"] + (entry_pts + 2 * fee * n_contracts / rub_pt)

    print(f"{t['name']}\nоткрыта {t['opened']}, оценка {now:%d.%m.%Y %H:%M} МСК, до экспирации {T * 365:.1f} дн.")
    print(f"золото {t['underlying']}: {F} (на входе {t['underlying_at_entry']}, {(F / t['underlying_at_entry'] - 1) * 100:+.2f}%), 1 пт = {rub_pt:.2f} ₽")
    print(f"{'нога':10s} {'вход':>7s} {'bid':>7s} {'ask':>7s} {'mid':>7s} {'расч.':>7s} {'IV':>6s}")
    for r in rows:
        print(f"{r[0]:10s} {r[1]:7.1f} {r[2]:7.1f} {r[3]:7.1f} {r[4]:7.1f} {r[5]:7.1f} {r[6] * 100:5.1f}%")
    print(f"вложено: {entry_pts:.1f} пт + комиссии = {rub(entry_rub)}")
    print(f"P&L если закрыть сейчас (по bid, с комиссией): {rub(pnl_close, True)} ({pnl_close / entry_rub * 100:+.1f}%)")
    print(f"P&L по середине спреда: {rub(pnl_mid, True)} · по расчётной цене биржи: {rub(pnl_settle, True)}")
    print(f"внутренняя стоимость сейчас: {intrinsic:.1f} пт · безубыточность к экспирации: {be_lo:.0f} / {be_hi:.0f}")
    print(f"греки позиции: дельта {delta:+.2f}, вега {rub(vega * rub_pt)}/п.п. IV, тета {rub(theta * rub_pt)}/день")

    path = os.path.join(HERE, "history.csv")
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time_msk", "underlying", "rub_per_pt", "days_left", "bid_pts", "mid_pts", "settle_pts",
                        "iv_mid", "pnl_close_rub", "pnl_mid_rub", "pnl_settle_rub", "delta", "vega_rub", "theta_rub"])
        w.writerow([f"{now:%Y-%m-%d %H:%M}", F, round(rub_pt, 4), round(T * 365, 2), round(bid, 2), round(mid, 2),
                    round(settle, 2), round(float(np.mean(ivs)) if ivs else float("nan"), 4), round(pnl_close),
                    round(pnl_mid), round(pnl_settle), round(delta, 3), round(vega * rub_pt), round(theta * rub_pt)])


if __name__ == "__main__":
    main()
