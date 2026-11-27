"""Поверхность подразумеваемой волатильности по опционам на акции (Мосбиржа).

Шаги:
 1. Для каждой экспирации из паритета пут-колл  C - P = DF*(F - K)  регрессией по страйкам
    около денег получаем дисконт-фактор DF и форвард F. Ставку и дивиденды угадывать не надо:
    рынок сам их "зашил" в цены.
 2. IV по модели Black-76 на OTM-опционах (путы при K < F, коллы при K > F) —
    они ликвиднее и точнее, чем ITM.
 3. Каждую улыбку сглаживаем параметризацией SVI (Gatheral):
        w(k) = a + b * ( rho*(k - m) + sqrt((k - m)^2 + s^2) ),   w = IV^2 * T,  k = ln(K/F)
 4. Между экспирациями интерполируем полную дисперсию w линейно по T -> гладкая поверхность.

Запуск:  python model.py GAZP   (после fetch_moex.py)
Результат: data/<тикер>/iv_points.csv, data/svi_params.csv, data/surface_grid.csv
"""
import os

import numpy as np
import pandas as pd
from scipy.optimize import brentq, least_squares
from scipy.stats import norm

from common import DATA, FUT, TICKER
PRICE_COL = "SETTLEPRICE_CLR"     # расчётная цена текущего клиринга
MIN_DAYS = 3                      # слишком короткие сроки шумят
MIN_PRICE_REL = 2e-4              # цены дешевле 0,02% от форварда (около шага цены) -> IV не определяется
MAX_DAYS = 1600                   # горизонт рассмотрения (всё, что торгуется)
MIN_OI = 0                        # открытый интерес не критерий: на дальних сериях он бывает огромным без котировок
# Экспирация идёт в поверхность, только если по ней реально котируют рынок:
MIN_QUOTED = 4                    # минимум OTM-опционов с двусторонней котировкой
MAX_SPREAD_PP = 15.0 if FUT else 30.0   # медианный спред bid/ask в пунктах IV (фьючерсные опционы ликвиднее)


def black76(F, K, T, sigma, DF, is_call):
    if sigma <= 0:
        return DF * max((F - K) if is_call else (K - F), 0.0)
    v = sigma * np.sqrt(T)
    d1 = (np.log(F / K) + 0.5 * v * v) / v
    d2 = d1 - v
    if is_call:
        return DF * (F * norm.cdf(d1) - K * norm.cdf(d2))
    return DF * (K * norm.cdf(-d2) - F * norm.cdf(-d1))


def implied_vol(price, F, K, T, DF, is_call):
    intrinsic = black76(F, K, T, 0.0, DF, is_call)
    if price <= intrinsic + 1e-6:
        return np.nan
    try:
        return brentq(lambda s: black76(F, K, T, s, DF, is_call) - price, 1e-4, 5.0)
    except ValueError:
        return np.nan


def forward_from_parity(sl):
    """C - P = DF*F - DF*K  ->  МНК по страйкам с обеими сторонами, ближе к центру."""
    piv = sl.pivot_table(index="STRIKE", columns="OPTIONTYPE", values=PRICE_COL).dropna()
    min_price = MIN_PRICE_REL * sl.UNDERLYINGSETTLEPRICE.median()
    piv = piv[(piv.C > min_price) & (piv.P > min_price)]
    spot = sl.UNDERLYINGSETTLEPRICE.median()
    near = piv[(piv.index > 0.8 * spot) & (piv.index < 1.25 * spot)]
    if len(near) >= 3:
        piv = near
    K, y = piv.index.values.astype(float), (piv.C - piv.P).values
    slope, intercept = np.polyfit(K, y, 1)
    DF = -slope
    return intercept / DF, DF, len(piv)


def drop_price_floor(pts):
    """OTM-цена должна строго убывать при удалении от денег. Где перестала (упёрлась в
    минимальную расчётную цену) — дальше точки не берём."""
    keep = []
    for typ, asc in (("P", False), ("C", True)):        # путы: от ATM вниз, коллы: от ATM вверх
        side = pts[pts.type == typ].sort_values("strike", ascending=asc)
        last = np.inf
        for i, r in side.iterrows():
            if r.price >= last - 1e-9:
                break
            keep.append(i)
            last = r.price
    return pts.loc[sorted(keep)]


def forward_futures(sl):
    """Для маржируемых опционов C − P = F − K. Берём медиану по страйкам около денег.
    Поле UNDERLYINGSETTLEPRICE снято в другое время, чем расчётные цены опционов
    (у Brent/золота расхождение доходит до 2%), поэтому форвард — из самих опционов."""
    und = float(sl.UNDERLYINGSETTLEPRICE.median())
    piv = sl.pivot_table(index="STRIKE", columns="OPTIONTYPE", values=PRICE_COL).dropna()
    piv = piv[(piv.index > 0.95 * und) & (piv.index < 1.05 * und)]
    if len(piv) < 2:
        return und, 1.0, 0
    return float(np.median(piv.index + piv.C - piv.P)), 1.0, len(piv)


def svi(k, a, b, rho, m, s):
    return a + b * (rho * (k - m) + np.sqrt((k - m) ** 2 + s ** 2))


def fit_svi(k, w):
    x0 = [max(w.min() * 0.9, 1e-4), 0.1, -0.3, 0.0, 0.1]
    lb = [-1.0, 1e-6, -0.999, -1.0, 1e-4]
    ub = [2.0, 5.0, 0.999, 1.0, 2.0]
    res = least_squares(lambda p: svi(k, *p) - w, x0, bounds=(lb, ub), loss="soft_l1", f_scale=0.01)
    a, b, rho, m, s = res.x
    if a + b * s * np.sqrt(1 - rho ** 2) < 0:     # минимум полной дисперсии должен быть >= 0
        res.x[0] = -b * s * np.sqrt(1 - rho ** 2) + 1e-6
    return res.x


def main():
    df = pd.read_csv(os.path.join(DATA, "options.csv"), parse_dates=["LASTTRADEDATE"])
    df = df[df[PRICE_COL].notna()]
    asof = pd.Timestamp(df.IMTIME.dropna().iloc[0]).normalize()
    spot = df.UNDERLYINGSETTLEPRICE.median()

    points, params = [], []
    for exp, sl in df.groupby("LASTTRADEDATE"):
        days = (exp - asof).days
        if days < MIN_DAYS or days > MAX_DAYS or sl.OPENPOSITION.sum() < MIN_OI:
            continue
        T = days / 365.0
        if FUT:      # маржируемые опционы на фьючерс: дисконта нет, форвард из паритета F = K + C − P
            F, DF, npar = forward_futures(sl)
        else:
            F, DF, npar = forward_from_parity(sl)
        min_price = MIN_PRICE_REL * F
        r_impl = -np.log(DF) / T
        for _, o in sl.iterrows():
            K, is_call = float(o.STRIKE), o.OPTIONTYPE == "C"
            if (is_call and K < F) or (not is_call and K > F):   # только OTM
                continue
            if o[PRICE_COL] < min_price:
                continue
            iv = implied_vol(o[PRICE_COL], F, K, T, DF, is_call)
            if np.isfinite(iv):
                points.append(dict(expiry=exp.date(), days=days, T=T, strike=K, type=o.OPTIONTYPE,
                                   price=o[PRICE_COL], F=F, k=np.log(K / F), iv=iv,
                                   oi=o.OPENPOSITION, volume=o.VOLTODAY))
        pts = pd.DataFrame([p for p in points if p["expiry"] == exp.date()])
        if len(pts):
            clean = drop_price_floor(pts)
            points = [p for p in points if p["expiry"] != exp.date()] + clean.to_dict("records")
            pts = clean
        # качество котировок: спред bid/ask в пунктах IV по OTM-опционам
        spreads = []
        for _, o in sl.iterrows():
            K, is_call = float(o.STRIKE), o.OPTIONTYPE == "C"
            if (is_call and K < F) or (not is_call and K > F) or not (o.BID > 0 and o.OFFER > o.BID):
                continue
            ivb, iva = (implied_vol(o.BID, F, K, T, DF, is_call), implied_vol(o.OFFER, F, K, T, DF, is_call))
            if np.isfinite(iva):
                spreads.append((iva - (ivb if np.isfinite(ivb) else 0.0)) * 100)
        med_spread = float(np.median(spreads)) if spreads else np.nan
        quoted = len(spreads) >= MIN_QUOTED and med_spread <= MAX_SPREAD_PP
        if len(pts) >= 6:
            p = fit_svi(pts.k.values, (pts.iv ** 2 * T).values)
            atm = np.sqrt(svi(0.0, *p) / T)
            params.append(dict(expiry=exp.date(), days=days, T=T, F=F, DF=DF, r_implied=r_impl,
                               n_parity=npar, n_points=len(pts), atm_iv=atm,
                               a=p[0], b=p[1], rho=p[2], m=p[3], s=p[4],
                               n_quoted=len(spreads), med_spread_pp=med_spread, quoted=quoted))

    pts = pd.DataFrame(points)
    par_all = pd.DataFrame(params).sort_values("T").reset_index(drop=True)
    good = set(par_all.loc[par_all.quoted, "expiry"])
    pts["quoted"] = pts.expiry.isin(good)
    pts.to_csv(os.path.join(DATA, "iv_points.csv"), index=False)
    par_all.to_csv(os.path.join(DATA, "svi_params_all.csv"), index=False)   # все серии, с флагом
    par = par_all[par_all.quoted].reset_index(drop=True)                       # только с котировками
    par.to_csv(os.path.join(DATA, "svi_params.csv"), index=False)
    pts_all, pts = pts, pts[pts.quoted]

    # сетка: монетность K/F x срок; полная дисперсия линейно по T между срезами
    mny = np.round(np.arange(0.75, 1.251, 0.0125), 4)
    Ts = np.unique(np.concatenate([par["T"].values, np.linspace(par["T"].min(), par["T"].max(), 40)]))
    W = np.array([[svi(np.log(x), *r[["a", "b", "rho", "m", "s"]].values) for x in mny]
                  for _, r in par.iterrows()])                  # (n_exp, n_mny)
    # границы страйков, где реально есть котировки (за ними SVI — экстраполяция, её не рисуем)
    lo = pts.groupby("expiry").k.min().reindex(par.expiry).values
    hi = pts.groupby("expiry").k.max().reindex(par.expiry).values
    grid = []
    for T in Ts:
        w = np.array([np.interp(T, par["T"], W[:, j]) for j in range(len(mny))])
        klo, khi = np.interp(T, par["T"], lo), np.interp(T, par["T"], hi)
        for x, wj in zip(mny, w):
            inside = klo - 0.02 <= np.log(x) <= khi + 0.02
            grid.append(dict(T=T, days=T * 365, moneyness=x, strike=x * np.interp(T, par["T"], par.F),
                             iv=np.sqrt(max(wj, 1e-8) / T) if inside else np.nan))
    pd.DataFrame(grid).to_csv(os.path.join(DATA, "surface_grid.csv"), index=False)

    print(f"Дата: {asof.date()}, {TICKER} = {spot:.2f}")
    print(par_all[["expiry", "days", "F", "r_implied", "atm_iv", "rho", "n_quoted", "med_spread_pp", "quoted"]]
          .to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    print(f"в поверхность взято экспираций: {len(par)} из {len(par_all)} (остальные без живых котировок)")
    rmse = np.sqrt(np.mean([(np.sqrt(svi(r.k, *par.loc[par.expiry == r.expiry, ["a", "b", "rho", "m", "s"]]
                                         .values[0]) / r.T) - r.iv) ** 2 for r in pts.itertuples()
                            if (par.expiry == r.expiry).any()]))
    print(f"точек IV: {len(pts)}, RMSE подгонки SVI: {rmse * 100:.2f} п.п. волатильности")


if __name__ == "__main__":
    main()
