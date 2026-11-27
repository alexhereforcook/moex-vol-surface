"""Сводная страница по всем посчитанным активам: где опционы дорогие/дешёвые + детали по каждому.

Запуск (после model.py и realized.py по каждому активу):
    python dashboard.py SBER GAZP RTS Si CNY BR GOLD MIX   ->  dashboard.html
"""
import json
import os
import sys

import pandas as pd

ARGS = sys.argv[1:] or ["SBER", "GAZP", "RTS", "Si", "CNY", "BR", "GOLD", "MIX"]
sys.argv = [sys.argv[0], "SBER"]          # common.py читает актив из argv — здесь он не нужен
from common import ASSETS, HERE  # noqa: E402
from plot_surface import SURFACE_SCALE, build_payload  # noqa: E402

TARGET_DAYS = 35                           # сравниваем серию ~месяц до экспирации


def summary(key, data_dir, fut):
    ivr = pd.read_csv(os.path.join(data_dir, "iv_vs_rv.csv"))
    par = pd.read_csv(os.path.join(data_dir, "svi_params.csv"))
    r = ivr.iloc[(ivr.days - TARGET_DAYS).abs().argmin()]
    p = par[par.expiry == r.expiry].iloc[0]
    ratio = r.atm_iv / r.rv60
    verdict = "дорого" if ratio >= 1.25 else "дёшево" if ratio <= 0.9 else "около нормы"
    return dict(key=key, name=ASSETS[key][1], fut=fut, exp=pd.Timestamp(r.expiry).strftime("%d.%m.%Y"),
                days=int(r.days), iv=round(r.atm_iv * 100, 1), rv20=round(r.rv20 * 100, 1),
                rv60=round(r.rv60 * 100, 1), ratio=round(ratio, 2), spread=round(float(p.med_spread_pp), 1),
                move=round(float(r.move_iv) / float(r.F) * 100, 1), verdict=verdict)


def main():
    assets, rows = {}, []
    for key in ARGS:
        code, name, kind = ASSETS[key]
        fut = kind == "fut"
        data_dir = os.path.join(HERE, "data", key)
        d = build_payload(data_dir, fut)
        d.update(name=name, fut=fut)
        assets[key] = d
        rows.append(summary(key, data_dir, fut))
    asof = max(pd.to_datetime(a["asof"], dayfirst=True) for a in assets.values()).strftime("%d.%m.%Y")
    payload = json.dumps(dict(assets=assets, rows=rows, order=ARGS, asof=asof), ensure_ascii=False)
    html = TEMPLATE.replace("__DATA__", payload).replace("__SCALE__", json.dumps(SURFACE_SCALE))
    out = os.path.join(HERE, "dashboard.html")
    open(out, "w", encoding="utf-8").write(html)
    print("->", out)
    print(pd.DataFrame(rows).drop(columns=["fut"]).to_string(index=False))


TEMPLATE = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Волатильность опционов Мосбиржи</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
  :root { --bg:#0a0a0a; --panel:#141414; --line:#2a2a28; --text:#f0efec; --muted:#a3a29a; --accent:#f5a623; }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--text); font:14px/1.45 -apple-system,"Segoe UI",Roboto,Arial,sans-serif; }
  .wrap { max-width:1180px; margin:0 auto; padding:16px; }
  header { border-bottom:1px solid var(--line); padding-bottom:10px; margin-bottom:14px; }
  h1 { font-size:18px; margin:0 0 2px; } h1 b { color:var(--accent); }
  .meta { color:var(--muted); font-size:13px; }
  .card { background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:12px; margin-bottom:14px; }
  .card h2 { font-size:14px; margin:0 0 4px; } .sub { color:var(--muted); font-size:12px; margin:0 0 8px; }
  .scroll { overflow-x:auto; }
  table { width:100%; min-width:560px; border-collapse:collapse; font-variant-numeric:tabular-nums; font-size:13px; }
  th, td { padding:6px 8px; border-bottom:1px solid var(--line); text-align:right; }
  th:first-child, td:first-child { text-align:left; } th { color:var(--muted); font-weight:500; }
  tr.click { cursor:pointer; } tr.click:hover td { background:#1c1c1a; }
  .tag { display:inline-block; padding:1px 8px; border-radius:10px; font-size:12px; border:1px solid var(--line); }
  .tag.exp { color:#e9a37f; border-color:#6b3a22; } .tag.chp { color:#7fc4a6; border-color:#1f5a43; }
  .tabs { display:flex; flex-wrap:wrap; gap:6px; margin:4px 0 14px; position:sticky; top:0; background:var(--bg); padding:8px 0; z-index:5; }
  .tabs button { background:var(--panel); color:var(--text); border:1px solid var(--line); border-radius:16px;
                 padding:6px 12px; font:inherit; cursor:pointer; }
  .tabs button.on { border-color:var(--accent); color:var(--accent); }
  .kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(140px,1fr)); gap:10px; margin-bottom:14px; }
  .kpi { background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:10px 12px; }
  .kpi .v { font-size:22px; font-weight:600; font-variant-numeric:tabular-nums; } .kpi .l { color:var(--muted); font-size:12px; }
  .row { display:grid; grid-template-columns:1fr 1fr; gap:14px; } .plot { height:340px; }
  #surf { height:520px; }
  @media (max-width:820px) { .row { grid-template-columns:1fr; } #surf { height:420px; } }
  .notes { color:var(--muted); font-size:13px; } .notes li { margin-bottom:4px; } code { color:var(--text); }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1><b>Волатильность</b> · опционы Мосбиржи</h1>
    <div class="meta">Подразумеваемая волатильность (IV) против реализованной · расчётные цены клиринга на <span id="asof"></span></div>
  </header>

  <div class="card">
    <h2>Где опционы дорогие, а где дешёвые</h2>
    <p class="sub">Серия ~месяц до экспирации. Оранжевая точка — сколько закладывает рынок (ATM IV), синяя — как актив реально ходил за 60 торговых дней. Оранжевая правее синей → опционы дороже реального движения.</p>
    <div id="dumb" style="height:360px"></div>
    <div class="scroll"><table id="sumtbl"><thead><tr><th>Актив</th><th>Экспирация</th><th>ATM IV</th><th>Реализ. 20д</th>
      <th>Реализ. 60д</th><th>IV / 60д</th><th>Рынок ждёт, ±%</th><th>Спред, п.п. IV</th><th>Вывод</th></tr></thead><tbody></tbody></table></div>
    <p class="sub" style="margin-top:8px">«Рынок ждёт» — движение на 1 сигму до экспирации. Спред bid/ask в пунктах IV — сколько стоит войти и выйти: при спреде больше ~10 п.п. перевес в пару пунктов IV съедается на входе. Нажмите на строку, чтобы открыть актив.</p>
  </div>

  <div class="tabs" id="tabs"></div>

  <div class="kpis" id="kpis"></div>

  <div class="card">
    <h2 id="rvtitle"></h2>
    <p class="sub">Слева — скользящая реализованная волатильность за 20 и 60 торговых дней. Справа — ATM IV по экспирациям с живыми котировками.</p>
    <div id="rvchart" class="plot" style="height:340px"></div>
    <div class="scroll"><table id="rvtbl" style="margin-top:10px"><thead><tr><th>Экспирация</th><th>ATM IV, %</th><th>Реализ. 20д, %</th>
      <th>IV / реализ. 20д</th><th>Рынок ждёт, ±</th><th>Темп реализ., ±</th></tr></thead><tbody></tbody></table></div>
    <p class="sub" style="margin-top:8px" id="rvnote"></p>
  </div>

  <div class="card">
    <h2>Поверхность IV: монетность × срок</h2>
    <p class="sub">SVI по каждой экспирации, между ними — линейно по полной дисперсии; только область, где есть страйки. Точки — рыночная IV. Крутите мышкой или пальцем.</p>
    <div id="surf"></div>
  </div>

  <div class="row">
    <div class="card"><h2>Улыбки</h2><p class="sub">IV по страйкам; левее форварда — путы, правее — коллы. Пунктир — форвард ближайшей серии</p><div id="smile" class="plot"></div></div>
    <div class="card"><h2>Временная структура ATM</h2><p class="sub">Полые точки — серии без живых котировок (расчётная цена биржи, не рынок)</p><div id="term" class="plot"></div></div>
  </div>

  <div class="card">
    <h2>Параметры по экспирациям</h2>
    <div class="scroll"><table id="tbl"><thead><tr><th>Экспирация</th><th>Дней</th><th>Форвард</th><th>Ставка в ценах, %</th>
      <th>ATM IV, %</th><th>Наклон ρ</th><th>Точек</th></tr></thead><tbody></tbody></table></div>
  </div>

  <div class="card notes">
    <h2 style="color:var(--text)">Как посчитано</h2>
    <ol>
      <li><b>Данные:</b> ISS API Мосбиржи, расчётные цены клиринга опционов, живые bid/ask и дневные свечи базового актива.</li>
      <li><b>Форвард:</b> опционы на акции — из паритета <code>C − P = DF·(F − K)</code> (ставка и дивиденды «зашиты» рынком); опционы на фьючерсы маржируемые — <code>F = K + C − P</code>, без дисконта.</li>
      <li><b>IV:</b> Black-76 по OTM-опционам; сглаживание SVI (Gatheral) по каждой экспирации.</li>
      <li><b>Отбор экспираций:</b> только с живыми котировками — ≥4 двусторонних OTM-котировки и медианный спред ≤15 п.п. IV (фьючерсы) / ≤30 п.п. (акции).</li>
      <li><b>Реализованная волатильность:</b> будние закрытия (сессии выходного дня занижали бы цифру); для акций дивидендный гэп исключён; для фьючерсов — ближайший контракт без склейки.</li>
      <li>Это аналитика, а не инвестиционная рекомендация.</li>
    </ol>
  </div>
</div>

<script>
const D = __DATA__, SCALE = __SCALE__;
const ink='#f0efec', muted='#a3a29a', grid='#2a2a28', BLUE='#3987e5', ORANGE='#d95926', AQUA='#199e70';
const TENOR = ['#cde2fb','#9ec5f4','#6da7ec','#3987e5','#256abf','#184f95'];
const narrow = window.innerWidth < 600;
const base = { paper_bgcolor:'rgba(0,0,0,0)', plot_bgcolor:'rgba(0,0,0,0)', font:{color:ink,size:12},
  margin:{l:52,r:12,t:8,b:40}, hoverlabel:{bgcolor:'#1f1f1d', bordercolor:'#3a3a37', font:{color:ink}} };
const cfg = { displaylogo:false, responsive:true, modeBarButtonsToRemove:['toImage'] };
const ax2 = (t, extra={}) => ({ title:{text:t, font:{color:muted}}, gridcolor:grid, zeroline:false, linecolor:grid, tickfont:{color:muted}, ...extra });
const ax3 = t => ({ title:{text:t, font:{color:muted}}, gridcolor:grid, zerolinecolor:grid, showbackground:false, tickfont:{color:muted} });
const fmt = v => Math.abs(v) >= 1000 ? Math.round(v).toLocaleString('ru-RU') : (+v.toPrecision(4)).toLocaleString('ru-RU');
const label = k => k + ' · ' + D.assets[k].name;
document.getElementById('asof').textContent = D.asof;

// ---- сводка
const R = [...D.rows].sort((a,b) => a.ratio - b.ratio);
Plotly.newPlot('dumb', [
  { type:'scatter', mode:'lines', x:R.flatMap(r => [r.rv60, r.iv, null]), y:R.flatMap(r => [r.key, r.key, null]),
    line:{color:'#55554f', width:2}, hoverinfo:'skip', showlegend:false },
  { type:'scatter', mode:'markers', name:'реализ. 60 дней', x:R.map(r => r.rv60), y:R.map(r => r.key),
    marker:{size:12, color:BLUE, line:{color:'#141414', width:2}},
    hovertemplate:'%{y}: реализ. 60д %{x:.1f}%<extra></extra>' },
  { type:'scatter', mode:'markers', name:'ATM IV (рынок)', x:R.map(r => r.iv), y:R.map(r => r.key),
    text:R.map(r => `${r.exp}, IV/реализ. ${r.ratio}×`), marker:{size:12, color:ORANGE, line:{color:'#141414', width:2}},
    hovertemplate:'%{y}: IV %{x:.1f}%<br>%{text}<extra></extra>' }
], { ...base, margin:{l:56,r:12,t:8,b:40}, legend:{orientation:'h', y:1.1, font:{color:muted}},
  xaxis:ax2('волатильность, % годовых', {rangemode:'tozero'}), yaxis:{tickfont:{color:ink}, gridcolor:grid} }, cfg);
document.querySelector('#sumtbl tbody').innerHTML = [...D.rows].sort((a,b) => b.ratio - a.ratio).map(r =>
  `<tr class="click" data-k="${r.key}"><td>${label(r.key)}</td><td>${r.exp}</td><td>${r.iv.toFixed(1)}%</td><td>${r.rv20.toFixed(1)}%</td>
   <td>${r.rv60.toFixed(1)}%</td><td>${r.ratio.toFixed(2)}×</td><td>±${r.move.toFixed(1)}</td><td>${r.spread.toFixed(1)}</td>
   <td><span class="tag ${r.verdict==='дорого'?'exp':r.verdict==='дёшево'?'chp':''}">${r.verdict}</span></td></tr>`).join('');
document.querySelectorAll('#sumtbl tr.click').forEach(tr => tr.onclick = () => { location.hash = tr.dataset.k.toLowerCase(); });

// ---- вкладки
document.getElementById('tabs').innerHTML = D.order.map(k => `<button data-k="${k}">${k}</button>`).join('');
document.querySelectorAll('#tabs button').forEach(b => b.onclick = () => { location.hash = b.dataset.k.toLowerCase(); });

function render(k) {
  const A = D.assets[k], unit = A.fut ? '' : ' ₽';
  document.querySelectorAll('#tabs button').forEach(b => b.classList.toggle('on', b.dataset.k === k));
  const near = A.table.find(r => r.days >= 20) || A.table[A.table.length - 1];
  const s = D.rows.find(r => r.key === k);
  document.getElementById('kpis').innerHTML = [
    [fmt(A.spot) + unit, A.fut ? A.name + ' — форвард' : A.name + ', цена'],
    [near.atm.toFixed(1) + '%', 'ATM IV, ' + near.exp],
    [s.rv60.toFixed(1) + '%', 'реализ. 60 дней'],
    [s.ratio.toFixed(2) + '× · ' + s.verdict, 'IV / реализ. 60д'],
  ].map(([v,l]) => `<div class="kpi"><div class="v">${v}</div><div class="l">${l}</div></div>`).join('');
  document.getElementById('rvtitle').textContent = `${label(k)}: IV против реализованной волатильности`;

  const RV = A.rv, today = RV.dates[RV.dates.length - 1];
  Plotly.react('rvchart', [
    { type:'scatter', mode:'lines', name:'реализ. 20д', x:RV.dates, y:RV.rv20, line:{color:BLUE, width:2}, hovertemplate:'%{x|%d.%m.%Y}<br>реализ. 20д %{y:.1f}%<extra></extra>' },
    { type:'scatter', mode:'lines', name:'реализ. 60д', x:RV.dates, y:RV.rv60, line:{color:AQUA, width:2, dash:'dot'}, hovertemplate:'%{x|%d.%m.%Y}<br>реализ. 60д %{y:.1f}%<extra></extra>' },
    { type:'scatter', mode:'lines+markers', name:'ATM IV (рынок)', x:RV.rows.map(r => r.date), y:RV.rows.map(r => r.iv), text:RV.rows.map(r => r.exp),
      line:{color:ORANGE, width:2}, marker:{size:9, color:ORANGE, line:{color:'#141414', width:2}}, hovertemplate:'экспирация %{text}<br>ATM IV %{y:.1f}%<extra></extra>' }
  ], { ...base, hovermode:'closest', legend: narrow ? {orientation:'h', y:-0.2, font:{color:muted}} : {orientation:'h', y:1.12, font:{color:muted}},
    margin: narrow ? {l:48,r:12,t:8,b:70} : base.margin,
    xaxis:ax2('', {type:'date', tickformat:'%b %y'}), yaxis:ax2('волатильность, % годовых', {rangemode:'tozero'}),
    shapes:[{type:'line', x0:today, x1:today, yref:'paper', y0:0, y1:1, line:{color:muted, width:1, dash:'dot'}}] }, cfg);
  document.querySelector('#rvtbl tbody').innerHTML = RV.rows.map(r =>
    `<tr><td>${r.exp}</td><td>${r.iv.toFixed(1)}</td><td>${r.rv20.toFixed(1)}</td><td>${r.ratio.toFixed(2)}×</td><td>±${fmt(r.m_iv)}</td><td>±${fmt(r.m_rv)}</td></tr>`).join('');
  document.getElementById('rvnote').textContent = `Реализованная за год (20-дневная): медиана ${RV.p50}%, 75-й перцентиль ${RV.p75}%, максимум ${RV.mx}%.`;

  const pts = { type:'scatter3d', mode:'markers', x:[], y:[], z:[], text:[], marker:{size:3, color:'#f5a623'}, hovertemplate:'%{text}<extra></extra>' };
  A.smiles.forEach(sm => sm.mny.forEach((m,i) => { if (m < 75 || m > 125) return;
    pts.x.push(m); pts.y.push(sm.days); pts.z.push(sm.iv[i]);
    pts.text.push(`${sm.name} · ${sm.typ[i]==='C'?'колл':'пут'} ${fmt(sm.strike[i])}<br>IV ${sm.iv[i].toFixed(1)}%`); }));
  const surfTr = A.surface.y.length > 1 ? [{ type:'surface', x:A.surface.x, y:A.surface.y, z:A.surface.z, colorscale:SCALE, opacity:0.92, showscale:!narrow,
      contours:{z:{show:true, usecolormap:true, project:{z:true}, width:1}}, colorbar:{title:{text:'IV, %', font:{color:muted}}, thickness:10, len:0.6, tickfont:{color:muted}},
      hovertemplate:'K/F %{x}%<br>%{y} дн.<br>IV %{z:.1f}%<extra></extra>' }] : [];
  Plotly.react('surf', [...surfTr, pts], { ...base, margin:{l:0,r:0,t:0,b:0}, showlegend:false,
    scene:{ xaxis:ax3('K / F, %'), yaxis:ax3('дней до экспирации'), zaxis:ax3('IV, %'),
      camera:{eye: narrow ? {x:-2.1, y:-2.1, z:1.1} : {x:-1.6, y:-1.6, z:0.8}}, aspectratio:{x:1.2, y:1.2, z:0.7} } }, cfg);

  Plotly.react('smile', A.smiles.map((sm,i) => ({ type:'scatter', mode:'lines+markers', name:sm.name, x:sm.strike, y:sm.iv,
      line:{color:TENOR[i % TENOR.length], width:2}, marker:{size:7, color:TENOR[i % TENOR.length], line:{color:'#141414', width:1.5}},
      hovertemplate:`${sm.name}<br>страйк %{x}<br>IV %{y:.1f}%<extra></extra>` })),
    { ...base, hovermode:'closest', legend:{orientation:'h', y:1.14, font:{color:muted}}, xaxis:ax2('страйк'), yaxis:ax2('IV, %'),
      shapes:[{type:'line', x0:A.table[0].F, x1:A.table[0].F, yref:'paper', y0:0, y1:1, line:{color:muted, width:1, dash:'dot'}}] }, cfg);

  Plotly.react('term', [
    { type:'scatter', mode:'markers', name:'без котировок', x:A.stale.map(r => r.days), y:A.stale.map(r => r.atm), text:A.stale.map(r => r.exp),
      marker:{size:9, color:'rgba(0,0,0,0)', line:{color:muted, width:1.5}}, hovertemplate:'%{text} · %{x} дн.<br>ATM %{y:.1f}% — без котировок<extra></extra>' },
    { type:'scatter', mode:'lines+markers', name:'с котировками', x:A.table.map(r => r.days), y:A.table.map(r => r.atm), text:A.table.map(r => r.exp),
      line:{color:BLUE, width:2}, marker:{size:9, color:BLUE, line:{color:'#141414', width:2}}, hovertemplate:'%{text} · %{x} дн.<br>ATM IV %{y:.1f}%<extra></extra>' }
  ], { ...base, legend:{orientation:'h', y:-0.25, font:{color:muted, size:11}}, margin:{l:48,r:12,t:8,b:70},
    xaxis:ax2('дней до экспирации'), yaxis:ax2('ATM IV, %') }, cfg);

  document.querySelector('#tbl tbody').innerHTML = A.table.map(r =>
    `<tr><td>${r.exp}</td><td>${r.days}</td><td>${fmt(r.F)}</td><td>${A.fut ? '—' : r.r.toFixed(1)}</td><td>${r.atm.toFixed(1)}</td><td>${r.rho.toFixed(2)}</td><td>${r.n}</td></tr>`).join('');
}
function route() {
  const h = location.hash.slice(1).toLowerCase();
  const k = D.order.find(x => x.toLowerCase() === h) || D.order[0];
  render(k);
}
window.addEventListener('hashchange', route);
route();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
