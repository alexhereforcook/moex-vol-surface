"""Общие настройки: базовый актив берётся из аргумента командной строки (по умолчанию SBER).

    python fetch_moex.py GAZP     # опционы на акцию
    python fetch_moex.py Si       # опционы на фьючерс (доллар/рубль)
"""
import os
import sys

# ключ -> (код базового актива опционов на Мосбирже, название, тип)
#   spot — опционы на акцию (премиальные, европейские), fut — опционы на фьючерс (маржируемые)
ASSETS = {
    "SBER": ("SBRF", "Сбер", "spot"),
    "GAZP": ("GAZR", "Газпром", "spot"),
    "LKOH": ("LKOH", "Лукойл", "spot"),
    "GMKN": ("GMKN", "Норникель", "spot"),
    "VTBR": ("VTBR", "ВТБ", "spot"),
    "ROSN": ("ROSN", "Роснефть", "spot"),
    "YDEX": ("YDEX", "Яндекс", "spot"),
    "Si": ("Si", "Доллар/рубль (фьючерс Si)", "fut"),
    "RTS": ("RTS", "Индекс РТС (фьючерс)", "fut"),
    "CNY": ("CNY", "Юань/рубль (фьючерс)", "fut"),
    "BR": ("BR", "Нефть Brent (фьючерс)", "fut"),
    "GOLD": ("GOLD", "Золото (фьючерс)", "fut"),
    "MIX": ("MIX", "Индекс Мосбиржи (фьючерс)", "fut"),
    "SBRF": ("SBRF", "Сбер (фьючерс)", "fut"),
    "GAZR": ("GAZR", "Газпром (фьючерс)", "fut"),
    "NG": ("NG", "Природный газ (фьючерс)", "fut"),
}
_lookup = {k.upper(): k for k in ASSETS}

arg = sys.argv[1] if len(sys.argv) > 1 else "SBER"
if arg.upper() not in _lookup:
    sys.exit(f"Неизвестный актив {arg}. Доступны: {', '.join(ASSETS)}")
TICKER = _lookup[arg.upper()]
ASSET_CODE, NAME, KIND = ASSETS[TICKER]
FUT = KIND == "fut"

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", TICKER + ("_fut" if FUT and TICKER in ("SBRF", "GAZR") else ""))
os.makedirs(DATA, exist_ok=True)
