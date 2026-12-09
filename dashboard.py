"""Tiny offline dashboard renderer: one self-contained HTML file per project.

Rows are pre-aggregated by the analysis script: each row carries its dimension
values plus n (base count), k (event count) and v (a value sum). The page
computes every figure from those rows, so the HTML numbers always match
outputs/metrics.json.
"""
import json
import pathlib
import urllib.request

CHARTJS_URL = "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.js"


def ensure_chartjs(root):
    """Cache Chart.js locally so the built page needs no network at all."""
    cache = pathlib.Path(root) / "assets"
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / "chart.umd.js"
    if not f.exists() or f.stat().st_size < 100_000:
        with urllib.request.urlopen(CHARTJS_URL, timeout=60) as r:
            f.write_bytes(r.read())
    return f


TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root{--ink:#1c2128;--muted:#6b7280;--line:#e5e7eb;--accent:__ACCENT__;--bg:#ffffff;--panel:#fbfbfc}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:28px 20px 56px}
header{border-bottom:1px solid var(--line);padding-bottom:18px;margin-bottom:22px}
h1{font-size:clamp(22px,3.4vw,32px);line-height:1.2;margin:0 0 8px}
.sub{color:var(--muted);margin:0 0 10px;max-width:70ch}
.badge{display:inline-block;font-size:12px;letter-spacing:.02em;color:var(--accent);border:1px solid var(--accent);border-radius:999px;padding:3px 10px}
.filters{display:flex;flex-wrap:wrap;gap:14px;margin:0 0 22px}
.field{display:flex;flex-direction:column;gap:5px;min-width:190px;flex:1 1 190px}
.field label{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
select{appearance:none;border:1px solid var(--line);border-radius:8px;padding:9px 11px;font-size:14px;background:#fff;color:var(--ink);width:100%}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px;margin:0 0 24px}
.kpi{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.kpi .lab{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin-bottom:6px}
.kpi .val{font-size:clamp(20px,3vw,28px);font-weight:650;line-height:1.15}
.kpi .hint{font-size:12px;color:var(--muted);margin-top:5px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:18px}
.card{border:1px solid var(--line);border-radius:12px;padding:14px 16px 10px;background:#fff}
.card h2{font-size:15px;margin:0 0 2px}
.card p{font-size:12.5px;color:var(--muted);margin:0 0 10px}
.canvas{position:relative;height:290px}
footer{margin-top:28px;border-top:1px solid var(--line);padding-top:14px;font-size:12px;color:var(--muted);max-width:80ch}
</style>
</head>
<body>
<div class="wrap">
<header>
<h1>__TITLE__</h1>
<p class="sub">__SUBTITLE__</p>
<span class="badge">Personal practice project &middot; public data</span>
</header>
<div class="filters" id="filters"></div>
<div class="kpis" id="kpis"></div>
<div class="grid" id="charts"></div>
<footer>__FOOTER__</footer>
</div>
<script id="payload" type="application/json">__DATA__</script>
<script>__CHARTJS__</script>
<script>
const PAYLOAD = JSON.parse(document.getElementById('payload').textContent);
const SPEC = PAYLOAD.spec, ROWS = PAYLOAD.rows;
const ACCENT = '__ACCENT__';
const state = {};
SPEC.filters.forEach(f => state[f.id] = '*');
const fmtPct = x => (x*100).toFixed(1) + '%';
const fmtNum = x => x.toLocaleString('en-IN', {maximumFractionDigits:1});
function valueOf(agg, kind){
  if(kind === 'rate') return agg.n ? agg.k/agg.n : null;
  if(kind === 'count') return agg.n;
  if(kind === 'events') return agg.k;
  if(kind === 'mean') return agg.n ? agg.v/agg.n : null;
  if(kind === 'mean_closed') return agg.k ? agg.v/agg.k : null;
  if(kind === 'diff') return agg.k - agg.n;
  if(kind === 'sum_w') return agg.w;
  return null;
}
function fmtFor(kind){
  if(kind === 'rate') return fmtPct;
  return fmtNum;
}
function filtered(){
  return ROWS.filter(r => SPEC.filters.every(f => state[f.id] === '*' || String(r[f.field]) === state[f.id]));
}
function aggregate(rows, field){
  const m = new Map();
  rows.forEach(r => {
    const key = String(r[field] ?? 'Unknown');
    if(!m.has(key)) m.set(key, {n:0,k:0,v:0,w:0});
    const a = m.get(key); a.n += r.n; a.k += r.k; a.v += r.v; a.w += (r.w || 0);
  });
  return m;
}
function buildFilters(){
  const host = document.getElementById('filters');
  SPEC.filters.forEach(f => {
    const opts = [...new Set(ROWS.map(r => String(r[f.field] ?? 'Unknown')))].sort();
    const div = document.createElement('div'); div.className = 'field';
    div.innerHTML = '<label for="f_'+f.id+'">'+f.label+'</label><select id="f_'+f.id+'"><option value="*">All</option>' +
      opts.map(o => '<option value="'+o.replace(/"/g,'&quot;')+'">'+o+'</option>').join('') + '</select>';
    host.appendChild(div);
    div.querySelector('select').addEventListener('change', e => { state[f.id] = e.target.value; refresh(); });
  });
}
function totals(rows){
  return rows.reduce((a,r) => ({n:a.n+r.n,k:a.k+r.k,v:a.v+r.v,w:a.w+(r.w||0)}), {n:0,k:0,v:0,w:0});
}
function kpiValue(k){
  const rows = filtered();
  const tot = totals(rows);
  if(k.kind === 'sum_n') return {v: fmtNum(tot.n), hint: k.hint || 'records in view'};
  if(k.kind === 'sum_k') return {v: fmtNum(tot.k), hint: k.hint || 'events in view'};
  if(k.kind === 'rate') return {v: fmtPct(tot.n ? tot.k/tot.n : 0), hint: fmtNum(tot.k)+' of '+fmtNum(tot.n)};
  if(k.kind === 'mean') return {v: fmtNum(tot.n ? tot.v/tot.n : 0), hint: k.hint || 'average'};
  if(k.kind === 'sum_w') return {v: fmtNum(tot.w), hint: k.hint || 'value in view'};
  if(k.kind === 'diff') return {v: fmtNum(tot.k - tot.n), hint: k.hint || 'events minus base'};
  if(k.kind === 'top_rate'){
    const m = aggregate(rows, k.group);
    let best = null;
    m.forEach((a, key) => {
      if(a.n < (k.minBase || 30)) return;
      const rate = a.n ? a.k/a.n : 0;
      if(!best || rate > best.rate) best = {key, rate, n:a.n};
    });
    return best ? {v: best.key, hint: fmtPct(best.rate)+' of '+fmtNum(best.n)} : {v: 'n/a', hint: ''};
  }
  return {v: '-', hint: ''};
}
function buildKpis(){
  const host = document.getElementById('kpis');
  host.innerHTML = SPEC.kpis.map(k => '<div class="kpi"><div class="lab">'+k.label+'</div><div class="val" id="kpi_'+k.id+'"></div><div class="hint" id="kpih_'+k.id+'"></div></div>').join('');
}
const charts = {};
function buildCharts(){
  const host = document.getElementById('charts');
  host.innerHTML = SPEC.charts.map(c => '<div class="card"><h2>'+c.title+'</h2><p>'+(c.note||'')+'</p><div class="canvas"><canvas id="cv_'+c.id+'"></canvas></div></div>').join('');
  SPEC.charts.forEach(c => {
    const isLine = c.type === 'line';
    charts[c.id] = new Chart(document.getElementById('cv_'+c.id), {
      type: isLine ? 'line' : 'bar',
      data: {labels:[], datasets:[{data:[], meta:[],
        backgroundColor: isLine ? 'rgba(47,75,124,.10)' : ACCENT,
        borderColor: ACCENT, borderWidth: isLine ? 2 : 0, fill: isLine,
        tension: .25, pointRadius: isLine ? 3 : 0, borderRadius: isLine ? 0 : 4}]},
      options:{responsive:true, maintainAspectRatio:false,
        plugins:{legend:{display:false}, tooltip:{callbacks:{label:(it)=>{
          const d = it.dataset.meta[it.dataIndex] || {};
          const val = fmtFor(c.kind)(it.parsed.y);
          return c.kind === 'rate' ? val + ' · ' + fmtNum(d.k) + ' of ' + fmtNum(d.n) : val + ' · base ' + fmtNum(d.n);
        }}}},
        scales:{x:{grid:{display:false}, ticks:{autoSkip:false, maxRotation:c.rotate||0, minRotation:c.rotate||0, font:{size:11}}},
                y:{grid:{color:'#eceff3'}, beginAtZero:true, ticks:{callback:v=>c.kind==='rate'?(v*100).toFixed(0)+'%':v.toLocaleString('en-IN')}}}}});
  });
}
function refresh(){
  SPEC.kpis.forEach(k => {
    const r = kpiValue(k);
    document.getElementById('kpi_'+k.id).textContent = r.v;
    document.getElementById('kpih_'+k.id).textContent = r.hint;
  });
  const rows = filtered();
  SPEC.charts.forEach(c => {
    const m = aggregate(rows, c.group);
    let entries = [...m.entries()];
    if(c.order){ entries.sort((a,b) => c.order.indexOf(a[0]) - c.order.indexOf(b[0])); }
    else if(c.sort !== 'none'){ entries.sort((a,b) => (valueOf(b[1],c.kind)||0) - (valueOf(a[1],c.kind)||0)); }
    if(c.limit) entries = entries.slice(0, c.limit);
    const chart = charts[c.id];
    chart.data.labels = entries.map(e => e[0]);
    chart.data.datasets[0].data = entries.map(e => valueOf(e[1], c.kind));
    chart.data.datasets[0].meta = entries.map(e => e[1]);
    chart.update();
  });
}
buildFilters(); buildKpis(); buildCharts(); refresh();
</script>
</body>
</html>
"""


def render_dashboard(path, spec, rows, chartjs_path, accent="#2f4b7c"):
    payload = {"spec": spec, "rows": rows}
    html = (TEMPLATE
            .replace("__TITLE__", spec["title"])
            .replace("__SUBTITLE__", spec["subtitle"])
            .replace("__FOOTER__", spec["footer"])
            .replace("__ACCENT__", accent)
            .replace("__DATA__", json.dumps(payload, separators=(",", ":")))
            .replace("__CHARTJS__", pathlib.Path(chartjs_path).read_text()))
    pathlib.Path(path).write_text(html, encoding="utf-8")
    return pathlib.Path(path).stat().st_size
