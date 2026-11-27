"""PDF-отчёт «Волатильность опционов Мосбиржи» по всем посчитанным активам.

Запуск (после model.py и realized.py по каждому активу):
    python report_pdf.py SBER GAZP RTS Si CNY BR GOLD MIX   ->  volatility_report.pdf
"""
import io
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_LEFT  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer,  # noqa: E402
                                Table, TableStyle)

ARGS = sys.argv[1:] or ["SBER", "GAZP", "RTS", "Si", "CNY", "BR", "GOLD", "MIX"]
sys.argv = [sys.argv[0], "SBER"]
from common import ASSETS, HERE  # noqa: E402

FONT_DIR = "/usr/share/fonts/truetype/dejavu"
pdfmetrics.registerFont(TTFont("DejaVu", os.path.join(FONT_DIR, "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("DejaVu-Bold", os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")))
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8.5, "axes.edgecolor": "#c8c7c0",
                     "axes.labelcolor": "#4a4a45", "xtick.color": "#4a4a45", "ytick.color": "#4a4a45",
                     "axes.grid": True, "grid.color": "#e6e5e0", "grid.linewidth": 0.6,
                     "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False})

BLUE, ORANGE, AQUA, INK, MUTED = "#2a6fc9", "#d95926", "#199e70", "#1b1b19", "#6b6a63"
TENOR = ["#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
TARGET_DAYS = 35

H1 = ParagraphStyle("h1", fontName="DejaVu-Bold", fontSize=17, leading=21, textColor=INK, spaceAfter=4)
H2 = ParagraphStyle("h2", fontName="DejaVu-Bold", fontSize=13, leading=16, textColor=INK, spaceBefore=4, spaceAfter=4)
H3 = ParagraphStyle("h3", fontName="DejaVu-Bold", fontSize=10, leading=13, textColor=INK, spaceBefore=6, spaceAfter=3)
BODY = ParagraphStyle("b", fontName="DejaVu", fontSize=8.8, leading=12, textColor=INK, alignment=TA_LEFT)
SMALL = ParagraphStyle("s", parent=BODY, fontSize=7.6, leading=10, textColor=MUTED)
CELL = ParagraphStyle("c", parent=BODY, fontSize=7.4, leading=9)


def fig_img(fig, width_mm):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    w, h = fig.get_size_inches()
    return Image(buf, width=width_mm * mm, height=width_mm * mm * h / w)


HEAD = ParagraphStyle("hd", fontName="DejaVu-Bold", fontSize=6.9, leading=8.2, textColor=MUTED, alignment=2)
HEAD_L = ParagraphStyle("hdl", parent=HEAD, alignment=0)


def table(rows, header, col_w, align_left=1, zebra=True, font=7.4):
    header = [Paragraph(h, HEAD_L if i < align_left else HEAD) if h else "" for i, h in enumerate(header)]
    data = [header] + rows
    t = Table(data, colWidths=[w * mm for w in col_w], repeatRows=1)
    st = [("FONTNAME", (0, 0), (-1, -1), "DejaVu"), ("FONTSIZE", (0, 0), (-1, -1), font),
          ("FONTNAME", (0, 0), (-1, 0), "DejaVu-Bold"), ("TEXTCOLOR", (0, 0), (-1, 0), MUTED),
          ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.HexColor("#c8c7c0")),
          ("ALIGN", (align_left, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
          ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
    if zebra:
        for i in range(1, len(data)):
            if i % 2 == 0:
                st.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f4f3ef")))
    t.setStyle(TableStyle(st))
    return t


def fmt(v, nd=2):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "—"
    if abs(v) >= 1000:
        return f"{v:,.0f}".replace(",", " ")
    return f"{v:.{nd}f}"


def load(key):
    d = os.path.join(HERE, "data", key)
    r = lambda f, **kw: pd.read_csv(os.path.join(d, f), **kw)  # noqa: E731
    return dict(opts=r("options.csv"), par=r("svi_params.csv"), pall=r("svi_params_all.csv"),
                pts=r("iv_points.csv"), grid=r("surface_grid.csv"), ivr=r("iv_vs_rv.csv"),
                rv=r("rv_daily.csv", parse_dates=["begin"]))


def summary_row(key, D):
    ivr, par = D["ivr"], D["par"]
    r = ivr.iloc[(ivr.days - TARGET_DAYS).abs().argmin()]
    p = par[par.expiry == r.expiry].iloc[0]
    ratio = r.atm_iv / r.rv60
    verdict = "дорого" if ratio >= 1.25 else "дёшево" if ratio <= 0.9 else "около нормы"
    asof = pd.Timestamp(D["opts"].IMTIME.dropna().iloc[0]).strftime("%d.%m.%Y")
    return dict(key=key, name=ASSETS[key][1], exp=pd.Timestamp(r.expiry).strftime("%d.%m.%Y"), days=int(r.days),
                iv=r.atm_iv * 100, rv20=r.rv20 * 100, rv60=r.rv60 * 100, ratio=ratio,
                move=r.move_iv / r.F * 100, spread=float(p.med_spread_pp), verdict=verdict, asof=asof)


# ---------------- графики
def chart_dumbbell(rows):
    R = sorted(rows, key=lambda r: r["ratio"])
    fig, ax = plt.subplots(figsize=(7.2, 3.1))
    y = np.arange(len(R))
    for i, r in enumerate(R):
        ax.plot([r["rv60"], r["iv"]], [i, i], color="#b9b8b1", lw=2, zorder=1)
    ax.scatter([r["rv60"] for r in R], y, s=46, color=BLUE, zorder=2, label="реализованная за 60 дней",
               edgecolor="white", linewidth=1.2)
    ax.scatter([r["iv"] for r in R], y, s=46, color=ORANGE, zorder=3, label="ATM IV (рынок)",
               edgecolor="white", linewidth=1.2)
    for i, r in enumerate(R):
        ax.text(max(r["rv60"], r["iv"]) + 0.8, i, f'{r["ratio"]:.2f}×', va="center", fontsize=7.5, color=MUTED)
    ax.set_yticks(y, [r["key"] for r in R])
    ax.set_xlabel("волатильность, % годовых")
    ax.set_xlim(0, max(max(r["iv"], r["rv60"]) for r in R) * 1.15)
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower right", fontsize=7.5)
    return fig


def chart_ivrv(D, title):
    rv, ivr = D["rv"], D["ivr"]
    rv = rv[rv.begin >= rv.begin.max() - pd.Timedelta(days=365)]
    fig, ax = plt.subplots(figsize=(7.2, 2.5))
    ax.plot(rv.begin, rv.rv20 * 100, color=BLUE, lw=1.4, label="реализ. 20 дней")
    ax.plot(rv.begin, rv.rv60 * 100, color=AQUA, lw=1.4, ls=(0, (2, 1.5)), label="реализ. 60 дней")
    ax.plot(pd.to_datetime(ivr.expiry), ivr.atm_iv * 100, color=ORANGE, lw=1.6, marker="o", ms=4,
            label="ATM IV по экспирациям")
    ax.axvline(rv.begin.max(), color=MUTED, lw=0.8, ls=":")
    ax.set_ylim(bottom=0)
    ax.set_ylabel("% годовых")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m.%y"))
    ax.legend(loc="upper left", fontsize=7, ncol=3)
    ax.set_title(title, fontsize=9, loc="left", color=INK)
    return fig


def chart_smile_term(D):
    pts, par, pall = D["pts"], D["par"], D["pall"]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.2, 2.6))
    for i, e in enumerate(par.expiry):
        s = pts[(pts.expiry == e) & pts.quoted].sort_values("strike")
        a1.plot(s.strike, s.iv * 100, marker="o", ms=2.8, lw=1.3, color=TENOR[min(i, len(TENOR) - 1)],
                label=pd.Timestamp(e).strftime("%d.%m.%y"))
    a1.axvline(par.F.iloc[0], color=MUTED, lw=0.8, ls=":")
    a1.set_xlabel("страйк")
    a1.set_ylabel("IV, %")
    a1.set_title("Улыбки", fontsize=9, loc="left")
    a1.legend(fontsize=6.5)
    stale = pall[(~pall.quoted) & (pall.days <= 420)]
    a2.scatter(stale.days, stale.atm_iv * 100, facecolor="none", edgecolor=MUTED, s=26, label="без котировок")
    a2.plot(par.days, par.atm_iv * 100, color=BLUE, marker="o", ms=4, lw=1.4, label="с котировками")
    a2.set_xlabel("дней до экспирации")
    a2.set_ylabel("ATM IV, %")
    a2.set_title("Временная структура ATM", fontsize=9, loc="left")
    a2.legend(fontsize=6.5)
    fig.tight_layout()
    return fig


def chart_surface(D):
    g = D["grid"].pivot(index="days", columns="moneyness", values="iv")
    if len(g.index) < 2:
        return None
    X, Y = np.meshgrid(g.columns.values * 100, g.index.values)
    Z = np.ma.masked_invalid(g.values * 100)
    fig = plt.figure(figsize=(6.2, 3.6))
    ax = fig.add_subplot(111, projection="3d")
    ax.plot_surface(X, Y, Z, cmap="Blues_r", vmin=np.nanmin(Z) * 0.8, vmax=np.nanmax(Z) * 1.05,
                    linewidth=0, antialiased=True, alpha=0.95)
    pts = D["pts"]
    p = pts[pts.quoted].merge(D["par"][["expiry", "F"]], on="expiry", suffixes=("", "_s"))
    m = p.strike / p.F * 100
    keep = (m >= 75) & (m <= 125)
    ax.scatter(m[keep], p.days[keep], p.iv[keep] * 100, color=ORANGE, s=5, depthshade=False)
    ax.set_xlabel("K / F, %", labelpad=2)
    ax.set_ylabel("дней", labelpad=2)
    ax.set_zlabel("IV, %", labelpad=2)
    ax.view_init(elev=24, azim=-128)
    ax.tick_params(labelsize=6.5, pad=0)
    return fig


# ---------------- разделы
def asset_section(key, D, S):
    name = ASSETS[key][1]
    fut = ASSETS[key][2] == "fut"
    par, pall, ivr, pts = D["par"], D["pall"], D["ivr"], D["pts"]
    asof = S["asof"]
    story = [Paragraph(f"{key} · {name}", H2),
             Paragraph(f"{'Опционы на фьючерс' if fut else 'Опционы на акции'}, расчётные цены клиринга на {asof}. "
                       f"Форвард ближайшей серии: <b>{fmt(par.F.iloc[0])}</b>. "
                       f"Серия ~месяц ({S['exp']}): ATM IV <b>{S['iv']:.1f}%</b>, реализованная за 60 дней "
                       f"{S['rv60']:.1f}%, IV / реализ. <b>{S['ratio']:.2f}×</b> — {S['verdict']}. "
                       f"Медианный спред bid/ask {S['spread']:.1f} п.п. IV.", BODY),
             Spacer(1, 4),
             fig_img(chart_ivrv(D, "IV против реализованной волатильности"), 178)]

    rv = D["rv"]
    rvy = rv[rv.begin >= rv.begin.max() - pd.Timedelta(days=365)].rv20 * 100
    rows = [[pd.Timestamp(r.expiry).strftime("%d.%m.%Y"), str(int(r.days)), f"{r.atm_iv * 100:.1f}",
             f"{r.rv20 * 100:.1f}", f"{r.rv60 * 100:.1f}", f"{r.iv_rv20:.2f}×", f"±{fmt(r.move_iv)}",
             f"±{fmt(r.move_rv)}"] for r in ivr.itertuples()]
    story += [Paragraph("Дорого или дёшево по экспирациям", H3),
              table(rows, ["Экспирация", "Дней", "ATM IV, %", "Реал. 20д, %", "Реал. 60д, %", "IV / реал. 20д",
                           "Рынок ждёт, 1σ", "Темп реал., 1σ"], [24, 13, 20, 24, 24, 24, 26, 26]),
              Paragraph(f"Реализованная 20-дневная за год: медиана {rvy.median():.1f}%, 75-й перцентиль "
                        f"{rvy.quantile(.75):.1f}%, максимум {rvy.max():.1f}%. «Рынок ждёт» — движение на одну "
                        f"сигму до экспирации в единицах цены.", SMALL),
              Spacer(1, 4),
              fig_img(chart_smile_term(D), 178)]
    surf = chart_surface(D)
    if surf is not None:
        story += [KeepTogether([Paragraph("Поверхность IV (сглажено SVI; точки — рыночная IV)", H3),
                                fig_img(surf, 140)])]

    rows = [[pd.Timestamp(r.expiry).strftime("%d.%m.%Y"), str(int(r.days)), fmt(r.F),
             "—" if fut else f"{r.r_implied * 100:.1f}", f"{r.atm_iv * 100:.1f}", f"{r.rho:+.2f}",
             str(int(r.n_quoted)), fmt(r.med_spread_pp, 1), "да" if r.quoted else "нет"]
            for r in pall.itertuples() if r.quoted or r.days <= 420]
    story += [Paragraph("Параметры по экспирациям", H3),
              table(rows, ["Экспирация", "Дней", "Форвард", "Ставка в ценах, %", "ATM IV, %", "Наклон ρ",
                           "Котир.", "Спред, п.п.", "Живая серия"], [22, 12, 22, 22, 18, 17, 18, 20, 22]),
              Paragraph("«Живая серия: нет» — по серии нет живых котировок; её цифры — расчётная цена биржи, "
                        "а не рынок.", SMALL)]

    q = pts[pts.quoted].sort_values(["expiry", "strike"])
    rows = [[pd.Timestamp(r.expiry).strftime("%d.%m.%y"), "колл" if r.type == "C" else "пут", fmt(r.strike),
             fmt(r.price), f"{r.k:+.3f}", f"{r.iv * 100:.1f}"] for r in q.itertuples()]
    half = (len(rows) + 1) // 2
    left, right = rows[:half], rows[half:] + [[""] * 6] * (half - len(rows[half:]))
    both = [a + [""] + b for a, b in zip(left, right)]
    hdr = ["Эксп.", "Тип", "Страйк", "Цена", "ln(K/F)", "IV, %"]
    story += [Paragraph(f"Рыночная IV по страйкам (OTM, {len(rows)} точек)", H3),
              table(both, hdr + [""] + hdr, [14, 10, 17, 15, 15, 12, 4, 14, 10, 17, 15, 15, 12], align_left=2,
                    font=6.8)]
    story.append(PageBreak())
    return story


def main():
    data = {k: load(k) for k in ARGS}
    S = {k: summary_row(k, data[k]) for k in ARGS}
    dates = sorted({s["asof"] for s in S.values()})
    out = os.path.join(HERE, "volatility_report.pdf")
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=13 * mm,
                            bottomMargin=13 * mm, title="Волатильность опционов Мосбиржи",
                            author="volatility-sber")

    def footer(c, d):
        c.saveState()
        c.setFont("DejaVu", 7)
        c.setFillColor(colors.HexColor(MUTED))
        c.drawString(14 * mm, 7 * mm, "Волатильность опционов Мосбиржи · данные ISS MOEX · не является инвестиционной рекомендацией")
        c.drawRightString(A4[0] - 14 * mm, 7 * mm, str(d.page))
        c.restoreState()

    rows = sorted(S.values(), key=lambda r: -r["ratio"])
    st = [Paragraph("Волатильность опционов Мосбиржи", H1),
          Paragraph(f"Подразумеваемая волатильность (IV) против реализованной. Расчётные цены клиринга на "
                    f"{', '.join(dates)}. Активы: {', '.join(ARGS)}.", SMALL),
          Spacer(1, 8),
          Paragraph("Где опционы дорогие, а где дешёвые", H2),
          Paragraph("Серия примерно месяц до экспирации. Оранжевая точка — сколько закладывает рынок (ATM IV), "
                    "синяя — как актив реально ходил за 60 торговых дней. Подпись — отношение IV к реализованной.",
                    BODY),
          fig_img(chart_dumbbell(list(S.values())), 178),
          table([[f'{r["key"]} · {r["name"]}', r["exp"], f'{r["iv"]:.1f}', f'{r["rv20"]:.1f}', f'{r["rv60"]:.1f}',
                  f'{r["ratio"]:.2f}×', f'±{r["move"]:.1f}', f'{r["spread"]:.1f}', r["verdict"]] for r in rows],
                ["Актив", "Эксп.", "ATM IV, %", "Реал. 20д, %", "Реал. 60д, %", "IV / 60д",
                 "Ждёт, ±%", "Спред, п.п.", "Вывод"], [50, 19, 14, 15, 15, 14, 15, 15, 25]),
          Paragraph("«Ждёт, ±%» — движение на одну сигму до экспирации. Спред bid/ask в пунктах IV — цена входа "
                    "и выхода: при спреде больше ~10 п.п. перевес в пару пунктов IV съедается на входе. "
                    "Вывод: IV/реализ. ≥ 1,25 — дорого, ≤ 0,9 — дёшево.", SMALL),
          Spacer(1, 6),
          Paragraph("Главное", H3)]
    bullets = [
        "<b>Si (доллар/рубль)</b> — опционы дороже реального движения (17% против 12–13%) при самом узком спреде "
        "(~1 п.п.). Кандидат на продажу волатильности; риск — резкая девальвация, за которую рынок и доплачивает "
        "(коллы на доллар дороже путов). Декабрьская серия истекает 17.12, до заседания ЦБ 18.12.",
        "<b>Золото</b> — единственный актив, где опционы дешевле реального движения (IV ~21% против 24% за 60 дней, "
        "29% за 20 дней и 37% за 10 дней). Решение ФРС 9 декабря попадает в срок декабрьской серии. Идея — покупка "
        "волатильности (стрэддл), но ликвидность малая: 1–3 контракта.",
        "<b>Сбер</b> — опционы дорогие относительно затишья (24% против 14–18%), но это примерно цена одного "
        "геополитического скачка. По живому стакану путы котируются широко, и перевес продажи почти исчезает.",
        "<b>Brent</b> — опционы дорогие, но нефть сама разгоняется (реализ. 10 дней ~50%); живая только ближняя серия.",
        "<b>РТС</b> — оценён справедливо, временная структура перевёрнута: ближние сроки 30–32%, март 22%.",
        "<b>Опционы на остальные акции</b> (кроме Сбера и Газпрома) практически не котируются: спреды 35–110 п.п. IV "
        "или котировок нет, расчётная IV биржи стоит на шаблонных ~30%.",
    ]
    st += [Paragraph("• " + b, BODY) for b in bullets]
    st.append(PageBreak())
    for k in ARGS:
        st += asset_section(k, data[k], S[k])

    st += [Paragraph("Методика", H2)]
    method = [
        "<b>Данные.</b> ISS API Мосбиржи: расчётные цены клиринга опционов (SETTLEPRICE_CLR), живые bid/ask, "
        "дневные свечи базового актива.",
        "<b>Форвард.</b> Опционы на акции (премиальные, европейские) — из паритета пут-колл C − P = DF·(F − K) "
        "регрессией по страйкам около денег: ставка и дивиденды «зашиты» рынком. Опционы на фьючерсы маржируемые — "
        "F = K + C − P без дисконта (поле цены базового актива в ISS снято в другое время и расходится до 2%).",
        "<b>IV.</b> Модель Black-76 по OTM-опционам (путы при K < F, коллы при K > F). Точки, где цена упёрлась в "
        "минимальную (дешевле 0,02% от форварда или перестала убывать от денег), отбрасываются.",
        "<b>Сглаживание.</b> SVI (Gatheral) на каждую экспирацию: w(k) = a + b(ρ(k − m) + √((k − m)² + σ²)), "
        "w = IV²·T, k = ln(K/F). Между экспирациями — линейная интерполяция полной дисперсии по сроку, только в "
        "диапазоне страйков с данными.",
        "<b>Отбор экспираций.</b> В поверхность идут только серии с живыми котировками: ≥ 4 двусторонних "
        "OTM-котировки и медианный спред ≤ 15 п.п. IV (фьючерсы) / ≤ 30 п.п. (акции). Открытый интерес не "
        "критерий — на дальних сериях он бывает огромным без котировок.",
        "<b>Реализованная волатильность.</b> Стандартное отклонение логдоходностей × √252 по будним закрытиям "
        "(сессии выходного дня занижали бы оценку). Для акций доходность через дивидендную отсечку исключена; для "
        "фьючерсов — ближайший контракт без склейки.",
        "<b>Ограничения.</b> Расчётные цены — не цены сделок; для торговли нужны живые bid/ask. Модель предполагает "
        "логнормальное распределение и не учитывает гарантийное обеспечение. Отчёт — аналитика, а не "
        "инвестиционная рекомендация.",
        "Код: github.com/alexhereforcook/volatility-sber",
    ]
    st += [Paragraph(m, BODY) for m in method]
    doc.build(st, onFirstPage=footer, onLaterPages=footer)
    print("->", out)


if __name__ == "__main__":
    main()
