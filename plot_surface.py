"""Собирает интерактивную HTML-страницу с поверхностью волатильности (Plotly, тёмная тема).

Запуск:  python plot_surface.py GAZP   (после model.py и realized.py)  ->  GAZP_vol_surface.html
"""
import json
import os

import pandas as pd

from common import DATA, FUT, HERE, NAME, TICKER

# порядковая синяя шкала: ближняя экспирация светлее, дальняя темнее (по сроку)
TENOR_COLORS = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95"]
SURFACE_SCALE = [[0.0, "#0d366b"], [0.25, "#1c5cab"], [0.5, "#3987e5"],
                 [0.75, "#86b6ef"], [1.0, "#cde2fb"]]


def build_payload(data_dir, fut):
    """Данные одной страницы (поверхность, улыбки, IV против реализованной) для актива."""
    opts = pd.read_csv(os.path.join(data_dir, "options.csv"))
    par = pd.read_csv(os.path.join(data_dir, "svi_params.csv"))
    pts = pd.read_csv(os.path.join(data_dir, "iv_points.csv"))
    grid = pd.read_csv(os.path.join(data_dir, "surface_grid.csv"))

    asof = pd.Timestamp(opts.IMTIME.dropna().iloc[0]).strftime("%d.%m.%Y")
    spot = float(par.F.iloc[0]) if fut else float(opts.UNDERLYINGSETTLEPRICE.median())

    g = grid.pivot(index="days", columns="moneyness", values="iv")
    z = [[None if pd.isna(v) else round(v * 100, 2) for v in row] for row in g.values]
    surface = dict(x=[round(m * 100, 2) for m in g.columns], y=[round(d) for d in g.index], z=z)

    exps = list(par.expiry)
    smiles = []
    for i, e in enumerate(exps):
        s = pts[pts.expiry == e].sort_values("strike")
        r = par[par.expiry == e].iloc[0]
        smiles.append(dict(name=pd.Timestamp(e).strftime("%d.%m.%y"), days=int(r.days),
                           color=TENOR_COLORS[i % len(TENOR_COLORS)],
                           strike=s.strike.tolist(), iv=(s.iv * 100).round(2).tolist(),
                           mny=(s.strike / r.F * 100).round(1).tolist(),
                           typ=s.type.tolist(), price=s.price.round(2).tolist()))

    pall = pd.read_csv(os.path.join(data_dir, "svi_params_all.csv"))
    stale = [dict(exp=pd.Timestamp(r.expiry).strftime("%d.%m.%Y"), days=int(r.days), atm=round(r.atm_iv * 100, 1))
             for r in pall.itertuples() if not r.quoted and r.days <= 420]
    table = [dict(exp=pd.Timestamp(r.expiry).strftime("%d.%m.%Y"), days=int(r.days),
                  F=round(r.F, 2), r=round(r.r_implied * 100, 2), atm=round(r.atm_iv * 100, 1),
                  rho=round(r.rho, 2), n=int(r.n_points)) for r in par.itertuples()]

    rvd = pd.read_csv(os.path.join(data_dir, "rv_daily.csv"), parse_dates=["begin"])
    rvd = rvd[rvd.begin >= rvd.begin.max() - pd.Timedelta(days=365)]
    ivr = pd.read_csv(os.path.join(data_dir, "iv_vs_rv.csv"))
    rv = dict(dates=rvd.begin.dt.strftime("%Y-%m-%d").tolist(),
              rv20=(rvd.rv20 * 100).round(2).tolist(),
              rv60=[None if pd.isna(v) else round(v * 100, 2) for v in rvd.rv60],
              p50=round(rvd.rv20.median() * 100, 1), p75=round(rvd.rv20.quantile(.75) * 100, 1),
              mx=round(rvd.rv20.max() * 100, 1),
              rows=[dict(exp=pd.Timestamp(r.expiry).strftime("%d.%m.%Y"), date=r.expiry, days=int(r.days),
                         iv=round(r.atm_iv * 100, 1), rv20=round(r.rv20 * 100, 1), rv60=round(r.rv60 * 100, 1),
                         ratio=round(r.iv_rv20, 2), m_iv=round(r.move_iv, 1), m_rv=round(r.move_rv, 1))
                    for r in ivr.itertuples()])

    return dict(surface=surface, smiles=smiles, table=table, spot=spot, asof=asof, rv=rv, stale=stale)


def main():
    d = build_payload(DATA, FUT)
    spot, asof = d["spot"], d["asof"]
    payload = json.dumps(d, ensure_ascii=False)
    html = TEMPLATE.replace("__DATA__", payload).replace("__SCALE__", json.dumps(SURFACE_SCALE))
    html = html.replace("__KIND__", "опционы на фьючерс" if FUT else "опционы на акции")
    html = html.replace("__UNITX__", "пт" if FUT else "₽").replace("__UNIT__", "" if FUT else " ₽").replace("__FUT__", "true" if FUT else "false")
    html = html.replace("__PARITY__", "Форвард — цена фьючерса базовой серии; опционы маржируемые, поэтому дисконта нет (американские опционы на фьючерс с вариационной маржой досрочно исполнять невыгодно — модель Black-76 подходит)." if FUT else "Форвард и дисконт — из паритета пут-колл <code>C − P = DF·(F − K)</code> регрессией по страйкам. Ставка и дивиденды «зашиты» рынком — если отсечка попадает между экспирациями, форвард на ней падает.")
    html = html.replace("__TICKER__", TICKER).replace("__NAME__", NAME).replace("__ASOF__", asof).replace("__SPOT__", f"{spot:.2f}")
    out = os.path.join(HERE, f"{TICKER}_vol_surface.html")
    open(out, "w", encoding="utf-8").write(html)
    print("->", out)


TEMPLATE = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TICKER__: поверхность подразумеваемой волатильности</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
  :root { --bg:#0a0a0a; --panel:#141414; --line:#2a2a28; --text:#f0efec; --muted:#a3a29a;
          --accent:#f5a623; }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--text);
         font:14px/1.45 -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  .wrap { max-width:1180px; margin:0 auto; padding:16px; }
  header { display:flex; flex-wrap:wrap; align-items:baseline; gap:6px 18px;
           border-bottom:1px solid var(--line); padding-bottom:10px; margin-bottom:14px; }
  h1 { font-size:18px; margin:0; letter-spacing:.2px; }
  h1 b { color:var(--accent); font-weight:700; }
  .meta { color:var(--muted); font-size:13px; }
  .kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(140px,1fr)); gap:10px; margin-bottom:14px; }
  .kpi { background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:10px 12px; }
  .kpi .v { font-size:22px; font-weight:600; font-variant-numeric:tabular-nums; }
  .kpi .l { color:var(--muted); font-size:12px; }
  .card { background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:12px; margin-bottom:14px; }
  .card h2 { font-size:14px; margin:0 0 4px; }
  .card p.sub { color:var(--muted); font-size:12px; margin:0 0 8px; }
  #surf { height:560px; }
  .row { display:grid; grid-template-columns:1fr 1fr; gap:14px; }
  .row .plot { height:340px; }
  @media (max-width:820px) { .row { grid-template-columns:1fr; } #surf { height:420px; } }
  .scroll { overflow-x:auto; }
  table { width:100%; min-width:520px; border-collapse:collapse; font-variant-numeric:tabular-nums; font-size:13px; }
  th, td { padding:6px 8px; border-bottom:1px solid var(--line); text-align:right; }
  th:first-child, td:first-child { text-align:left; }
  th { color:var(--muted); font-weight:500; }
  .notes { color:var(--muted); font-size:13px; }
  .notes li { margin-bottom:4px; }
  .notes code { color:var(--text); }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1><b>__TICKER__</b> · поверхность подразумеваемой волатильности</h1>
    <span class="meta">__NAME__ · __KIND__, Мосбиржа · расчётные цены клиринга __ASOF__ · __TICKER__ = __SPOT____UNIT__</span>
  </header>

  <div class="kpis" id="kpis"></div>

  <div class="card">
    <h2>Дорого или дёшево: IV против реализованной волатильности</h2>
    <p class="sub">Слева — как __NAME__ реально ходил (скользящая волатильность за 20 и 60 торговых дней, годовых). Справа — сколько закладывает рынок до каждой экспирации (ATM IV). Оранжевое выше синего → опционы дороже реального движения.</p>
    <div id="rvchart" class="plot" style="height:360px"></div>
    <div class="scroll"><table id="rvtbl" style="margin-top:10px"><thead><tr><th>Экспирация</th><th>ATM IV, %</th><th>Реализ. 20д, %</th>
      <th>IV / реализ.</th><th>Рынок ждёт, ±__UNITX__</th><th>Темп реализ., ±__UNITX__</th><th>Вывод</th></tr></thead><tbody></tbody></table></div>
    <p class="sub" style="margin-top:8px" id="rvnote"></p>
  </div>

  <div class="card">
    <h2>Поверхность IV: монетность × срок</h2>
    <p class="sub">Сглажено SVI по каждой экспирации, между экспирациями — линейно по полной дисперсии. Точки — рыночная IV. Крутите мышкой или пальцем.</p>
    <div id="surf"></div>
  </div>

  <div class="row">
    <div class="card"><h2>Улыбки по экспирациям</h2>
      <p class="sub">IV по страйкам; левее форварда — путы, правее — коллы. Пунктир — цена акции</p><div id="smile" class="plot"></div></div>
    <div class="card"><h2>Временная структура ATM-волатильности</h2>
      <p class="sub">IV при страйке = форварду</p><div id="term" class="plot"></div></div>
  </div>

  <div class="card">
    <h2>Параметры по экспирациям</h2>
    <div class="scroll"><table id="tbl"><thead><tr><th>Экспирация</th><th>Дней</th><th>Форвард, ₽</th>
      <th>Ставка в ценах, %</th><th>ATM IV, %</th><th>Наклон ρ</th><th>Точек</th></tr></thead><tbody></tbody></table></div>
  </div>

  <div class="card notes">
    <h2 style="color:var(--text)">Как посчитано</h2>
    <ol>
      <li><b>Данные:</b> ISS API Мосбиржи, __KIND__ «__NAME__», расчётная цена текущего клиринга.</li>
      <li><b>Форвард:</b> __PARITY__</li>
      <li><b>IV:</b> Black-76 по OTM-опционам; точки, где цена упёрлась в минимальную, отброшены.</li>
      <li><b>Сглаживание:</b> SVI (Gatheral) на каждую экспирацию, <code>w(k) = a + b(ρ(k−m) + √((k−m)² + σ²))</code>, <code>k = ln(K/F)</code>.</li>
      <li><b>Ограничение:</b> в поверхность берутся только экспирации с живыми котировками (≥4 двусторонних OTM-котировки, медианный спред ≤30 п.п. IV). По дальним сериям котировок нет, расчётные цены задаёт модель биржи, и они противоречат друг другу (календарный арбитраж) — они показаны полыми точками на временной структуре.</li>
    </ol>
  </div>
</div>

<script>
const D = __DATA__;
const SCALE = __SCALE__;
const ink = '#f0efec', muted = '#a3a29a', grid = '#2a2a28';
const base = { paper_bgcolor:'rgba(0,0,0,0)', plot_bgcolor:'rgba(0,0,0,0)',
  font:{color:ink, size:12}, margin:{l:48,r:12,t:8,b:40},
  hoverlabel:{bgcolor:'#1f1f1d', bordercolor:'#3a3a37', font:{color:ink}} };
const narrow = window.innerWidth < 600;
const cfg = { displaylogo:false, responsive:true, modeBarButtonsToRemove:['toImage'] };

// KPI
const near = D.table.find(r => r.days >= 20) || D.table[0];
const far = D.table[D.table.length - 1];
const k = [
  [D.spot.toLocaleString('ru-RU') + '__UNIT__', __FUT__ ? 'фьючерс ближайшей серии' : '__TICKER__, цена клиринга'],
  [near.atm.toFixed(1) + '%', 'ATM IV, ' + near.exp],
  [far.atm.toFixed(1) + '%', 'ATM IV, ' + far.exp],
  ...(__FUT__ ? [] : [[near.r.toFixed(1) + '%', 'ставка в ценах опционов']]),
];
document.getElementById('kpis').innerHTML = k.map(([v,l]) => `<div class="kpi"><div class="v">${v}</div><div class="l">${l}</div></div>`).join('');

// 3D surface + рыночные точки
const ax3 = (t) => ({ title:{text:t, font:{color:muted}}, gridcolor:grid, zerolinecolor:grid,
  backgroundcolor:'rgba(0,0,0,0)', showbackground:false, tickfont:{color:muted} });
const pts = { type:'scatter3d', mode:'markers', name:'рынок',
  x:[], y:[], z:[], text:[], marker:{size:3, color:'#f5a623', line:{color:'#0a0a0a', width:0.5}},
  hovertemplate:'%{text}<extra></extra>' };
D.smiles.forEach(s => s.mny.forEach((m,i) => {
  if (m < 75 || m > 125) return;
  pts.x.push(m); pts.y.push(s.days); pts.z.push(s.iv[i]);
  pts.text.push(`${s.name} · ${s.typ[i]==='C'?'колл':'пут'} ${s.strike[i]}<br>IV ${s.iv[i].toFixed(1)}% · цена ${s.price[i]} ₽`);
}));
Plotly.newPlot('surf', [
  { type:'surface', x:D.surface.x, y:D.surface.y, z:D.surface.z, colorscale:SCALE, opacity:0.92, showscale:!narrow,
    contours:{ z:{show:true, usecolormap:true, project:{z:true}, width:1} },
    colorbar:{title:{text:'IV, %', font:{color:muted}}, thickness:10, len:0.6, tickfont:{color:muted}},
    hovertemplate:'K/F %{x}%<br>%{y} дн.<br>IV %{z:.1f}%<extra></extra>' }, pts
], { ...base, margin:{l:0,r:0,t:0,b:0}, showlegend:false,
  scene:{ xaxis:ax3('K / F, %'), yaxis:ax3('дней до экспирации'), zaxis:ax3('IV, %'),
    camera:{eye: narrow ? {x:-2.1, y:-2.1, z:1.1} : {x:-1.6, y:-1.6, z:0.8}}, aspectratio:{x:1.2, y:1.2, z:0.7} } }, cfg);

// улыбки
const ax2 = (t, extra={}) => ({ title:{text:t, font:{color:muted}}, gridcolor:grid, zeroline:false,
  linecolor:grid, tickfont:{color:muted}, ...extra });
Plotly.newPlot('smile', D.smiles.map(s => ({
  type:'scatter', mode:'lines+markers', name:s.name, x:s.strike, y:s.iv,
  line:{color:s.color, width:2}, marker:{size:8, color:s.color, line:{color:'#141414', width:2}},
  hovertemplate:`${s.name}<br>страйк %{x}<br>IV %{y:.1f}%<extra></extra>` })),
  { ...base, xaxis:ax2('страйк'), yaxis:ax2('IV, %'), hovermode:'closest',
    legend:{orientation:'h', y:1.12, font:{color:muted}},
    shapes:[{type:'line', x0:D.spot, x1:D.spot, yref:'paper', y0:0, y1:1, line:{color:muted, width:1, dash:'dot'}}] }, cfg);

// временная структура
const staleTr = { type:'scatter', mode:'markers', name:'нет котировок (расчётная цена биржи)',
  x:D.stale.map(r => r.days), y:D.stale.map(r => r.atm), text:D.stale.map(r => r.exp),
  marker:{size:9, color:'rgba(0,0,0,0)', line:{color:muted, width:1.5}},
  hovertemplate:'%{text} · %{x} дн.<br>ATM IV %{y:.1f}% — без живых котировок<extra></extra>' };
Plotly.newPlot('term', [staleTr, { type:'scatter', mode:'lines+markers', name:'ATM IV (с котировками)',
  x:D.table.map(r => r.days), y:D.table.map(r => r.atm), text:D.table.map(r => r.exp),
  line:{color:'#3987e5', width:2}, marker:{size:9, color:'#3987e5', line:{color:'#141414', width:2}},
  hovertemplate:'%{text} · %{x} дн.<br>ATM IV %{y:.1f}%<extra></extra>' }],
  { ...base, showlegend:D.stale.length > 0, legend:{orientation:'h', y:-0.25, font:{color:muted, size:11}},
    margin:{l:48,r:12,t:8,b:70}, xaxis:ax2('дней до экспирации'), yaxis:ax2('ATM IV, %') }, cfg);

// IV против реализованной
const R = D.rv, today = R.dates[R.dates.length - 1];
const ivDates = [today].concat(R.rows.map(r => r.date));
const ivVals = [null].concat(R.rows.map(r => r.iv));
Plotly.newPlot('rvchart', [
  { type:'scatter', mode:'lines', name:'реализ. 20д', x:R.dates, y:R.rv20, line:{color:'#3987e5', width:2},
    hovertemplate:'%{x|%d.%m.%Y}<br>реализ. 20д %{y:.1f}%<extra></extra>' },
  { type:'scatter', mode:'lines', name:'реализ. 60д', x:R.dates, y:R.rv60, line:{color:'#199e70', width:2, dash:'dot'},
    hovertemplate:'%{x|%d.%m.%Y}<br>реализ. 60д %{y:.1f}%<extra></extra>' },
  { type:'scatter', mode:'lines+markers', name:'ATM IV (рынок)', x:R.rows.map(r => r.date), y:R.rows.map(r => r.iv),
    text:R.rows.map(r => r.exp), line:{color:'#d95926', width:2},
    marker:{size:9, color:'#d95926', line:{color:'#141414', width:2}},
    hovertemplate:'экспирация %{text}<br>ATM IV %{y:.1f}%<extra></extra>' }
], { ...base, hovermode:'closest', legend: narrow ? {orientation:'h', y:-0.18, font:{color:muted}} : {orientation:'h', y:1.12, font:{color:muted}},
  margin: narrow ? {l:48,r:12,t:8,b:70} : base.margin,
  xaxis:ax2('', {type:'date', tickformat:'%b %y'}), yaxis:ax2('волатильность, % годовых', {rangemode:'tozero'}),
  shapes:[{type:'line', x0:today, x1:today, yref:'paper', y0:0, y1:1, line:{color:muted, width:1, dash:'dot'}}],
  annotations:[{x:today, yref:'paper', y:1, text:'сегодня', showarrow:false, font:{color:muted, size:11}, xanchor:'right', yanchor:'top'}]
}, cfg);
const verdict = q => q >= 1.3 ? 'дорого' : q <= 0.9 ? 'дёшево' : 'около нормы';
document.querySelector('#rvtbl tbody').innerHTML = R.rows.map(r =>
  `<tr><td>${r.exp}</td><td>${r.iv.toFixed(1)}</td><td>${r.rv20.toFixed(1)}</td><td>${r.ratio.toFixed(2)}×</td>
   <td>±${r.m_iv.toPrecision(3)}</td><td>±${r.m_rv.toPrecision(3)}</td><td>${verdict(r.ratio)}</td></tr>`).join('');
document.getElementById('rvnote').innerHTML =
  `«Рынок ждёт» — движение акции на 1 сигму до экспирации (≈68% вероятности остаться внутри). ` +
  `Реализованная за год: медиана ${R.p50}%, 75-й перцентиль ${R.p75}%, максимум ${R.mx}% — волатильность не стоит на месте. ` +
  `Считается по будним закрытиям (торги выходного дня занижали бы цифру), дивидендный гэп исключён. ` +
  `Для дальних сроков сравнение с 20-дневной условное — там важнее средняя за год.`;

// таблица
document.querySelector('#tbl tbody').innerHTML = D.table.map(r =>
  `<tr><td>${r.exp}</td><td>${r.days}</td><td>${r.F.toFixed(2)}</td><td>${r.r.toFixed(1)}</td>
   <td>${r.atm.toFixed(1)}</td><td>${r.rho.toFixed(2)}</td><td>${r.n}</td></tr>`).join('');
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
