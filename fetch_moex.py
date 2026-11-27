"""Скачивает текущую доску опционов на акцию с Мосбиржи (ISS API, бесплатно, без ключа).

Запуск:  python fetch_moex.py GAZP    -> data/GAZP/options.csv, data/GAZP/daily.csv

Логика: список серий опционов на базовый актив -> страйки каждой серии -> по каждому опциону
расчётная цена текущего клиринга (SETTLEPRICE_CLR), предыдущего (PREVSETTLEPRICE),
bid/offer и открытый интерес. Запросы идут параллельно (ISS медленно отдаёт большие выборки).
"""
import json
import os
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

ISS = "https://iss.moex.com/iss"
from common import ASSET_CODE, DATA as OUT, FUT, TICKER

UNDERLYING = TICKER           # для опционов на акции — тикер акции
FUT_MAX_DAYS = 200            # опционы на фьючерсы: берём серии до ~полугода
FUT_STRIKES = 26              # и по столько страйков, ближайших к центральному, на серию


def get(path, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(f"{ISS}/{path}", timeout=30) as r:
                return json.loads(r.read().decode("utf-8-sig"))
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(1 + i)


def table(block):
    return pd.DataFrame(block["data"], columns=block["columns"])


CACHE = os.path.join(OUT, "cache")


def one_option(secid):
    f = os.path.join(CACHE, f"{secid}.json")
    if os.path.exists(f):
        return json.load(open(f))
    try:
        d = get(f"engines/futures/markets/options/securities/{secid}.json?iss.meta=off"
            "&iss.only=securities,marketdata", tries=2)
    except Exception:
        return None                       # не ответил -> добьём на следующем проходе
    s, m = table(d["securities"]), table(d["marketdata"])
    if s.empty:
        return None
    row = s.iloc[0].to_dict()
    if not m.empty:
        row.update({k: m.iloc[0][k] for k in ("BID", "OFFER", "LAST", "VOLTODAY", "OPENPOSITION")})
    row = json.loads(pd.Series(row).to_json())
    json.dump(row, open(f, "w"))
    return row


def main():
    os.makedirs(OUT, exist_ok=True)
    series = table(get("statistics/engines/futures/markets/options/series.json"
                       f"?asset_code={ASSET_CODE}&iss.meta=off")["series"])
    if FUT:
        days = (pd.to_datetime(series.expiration_date) - pd.Timestamp.today().normalize()).dt.days
        series = series[(series.option_on_spot == 0) & (series.is_traded == 1) & (days >= 0) & (days <= FUT_MAX_DAYS)]
    else:
        series = series[(series.underlying_asset == UNDERLYING) & (series.is_traded == 1)]
    print(f"серий: {len(series)}")

    os.makedirs(CACHE, exist_ok=True)
    spot = series.central_strike.median()          # центральный страйк ~ цена акции
    secids = []
    for name, center in zip(series.name, series.central_strike):
        s = table(get(f"statistics/engines/futures/markets/options/series/{name}/securities.json"
                      "?iss.meta=off")["securities"])
        if FUT:          # у фьючерсных опционов страйков сотни — берём ближайшие к центру
            s = s[s.is_traded == 1]
            near = sorted(s.strike.unique(), key=lambda k: abs(k - center))[:FUT_STRIKES]
            s = s[s.strike.isin(near)]
        else:
            s = s[(s.is_traded == 1) & s.strike.between(0.5 * spot, 1.5 * spot)]
        secids += list(s.secid)
    print(f"опционов: {len(secids)}")

    rows = {}
    for attempt in range(5):                       # несколько проходов, добираем упавшие
        todo = [x for x in secids if x not in rows]
        if not todo:
            break
        with ThreadPoolExecutor(max_workers=8) as ex:
            for sid, r in zip(todo, ex.map(one_option, todo)):
                if r:
                    rows[sid] = r
        print(f"проход {attempt + 1}: есть {len(rows)}/{len(secids)}")
    rows = list(rows.values())

    df = pd.DataFrame(rows)
    keep = ["SECID", "SHORTNAME", "OPTIONTYPE", "STRIKE", "LASTTRADEDATE", "SETTLEPRICE_CLR",
            "PREVSETTLEPRICE", "UNDERLYINGSETTLEPRICE", "BID", "OFFER", "LAST", "VOLTODAY",
            "OPENPOSITION", "PREVOPENPOSITION", "IMTIME"]
    df = df[[c for c in keep if c in df.columns]]
    path = os.path.join(OUT, "options.csv")
    df.to_csv(path, index=False)
    print(f"сохранено {len(df)} строк, {df.LASTTRADEDATE.nunique()} экспираций -> {path}")

    # дневные свечи базового актива за ~1,5 года — для реализованной волатильности
    start_date = (pd.Timestamp.today() - pd.Timedelta(days=550)).strftime("%Y-%m-%d")
    if FUT:      # фьючерс ближайшей серии (без склейки контрактов — роллов внутри нет)
        fut = series.sort_values("expiration_date").underlying_asset.iloc[0]
        path_c, label = f"engines/futures/markets/forts/securities/{fut}/candles.json", fut
    else:
        path_c, label = f"engines/stock/markets/shares/boards/TQBR/securities/{UNDERLYING}/candles.json", UNDERLYING
    rows, start, cols = [], 0, None
    while True:
        c = get(f"{path_c}?interval=24&from={start_date}&iss.meta=off&start={start}")["candles"]
        if not c["data"]:
            break
        rows += c["data"]
        cols = c["columns"]
        start += len(c["data"])
    candles = pd.DataFrame(rows, columns=cols)[["begin", "close"]]
    candles.to_csv(os.path.join(OUT, "daily.csv"), index=False)
    print(f"свечей {label}: {len(candles)}")


if __name__ == "__main__":
    main()
