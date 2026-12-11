"""Minimal dashboard HTML served at the API root.

A dependency-free page that reads the existing /api/* endpoints using an
operator-supplied API key. Displays account, market, strategy/weights, risk,
monitoring/alerts, reconciliation, open positions and trade history.
"""

DASHBOARD_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Adaptive Gold Trader</title>
<style>
body{font-family:system-ui,Arial,sans-serif;margin:0;background:#0f1220;color:#e6e6e6}
header{background:#1b2035;padding:10px 16px;display:flex;gap:12px;align-items:center}
h1{font-size:16px;margin:0}
input{background:#0f1220;color:#e6e6e6;border:1px solid #333;padding:6px;border-radius:4px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px;padding:16px}
.card{background:#1b2035;border-radius:8px;padding:12px}
.card h2{font-size:13px;margin:0 0 8px;color:#9ab}
table{width:100%;border-collapse:collapse;font-size:12px}
td,th{padding:4px;border-bottom:1px solid #2a2f45;text-align:left}
pre{font-size:11px;white-space:pre-wrap;margin:0}
.muted{color:#889}
</style></head>
<body>
<header>
<h1>Adaptive Gold Trader</h1>
<input id="key" placeholder="API key" size="18"/>
<span class="muted" id="conn">enter API key</span>
</header>
<div class="grid">
<div class="card"><h2>Status</h2><pre id="status">-</pre></div>
<div class="card"><h2>Account (balance / equity / free margin)</h2><pre id="account">-</pre></div>
<div class="card"><h2>Market (price / bid / ask / spread / regime)</h2><pre id="market">-</pre></div>
<div class="card"><h2>Strategy status &amp; adaptive weights</h2><pre id="strategy">-</pre></div>
<div class="card"><h2>Risk utilization / daily loss</h2><pre id="risk">-</pre></div>
<div class="card"><h2>Module health / alerts</h2><pre id="monitoring">-</pre></div>
<div class="card"><h2>Reconciliation</h2><pre id="recon">-</pre></div>
<div class="card"><h2>Open positions</h2><table id="positions"><tbody></tbody></table></div>
<div class="card"><h2>Trade history</h2><table id="history"><tbody></tbody></table></div>
<div class="card"><h2>Equity curve</h2><div id="equitychart" class="muted">no data</div></div>
<div class="card"><h2>Drawdown chart</h2><div id="ddchart" class="muted">no data</div></div>
<div class="card"><h2>Multi-timeframe context</h2><pre id="tf">-</pre></div>
<div class="card"><h2>Execution history</h2><table id="exec"><tbody></tbody></table></div>
<div class="card"><h2>System logs</h2><table id="logs"><tbody></tbody></table></div>
</div>
<script>
const byId=(id)=>document.getElementById(id);
const key=byId('key');
key.value=localStorage.getItem('agt_key')||'';
key.addEventListener('change',()=>{localStorage.setItem('agt_key',key.value);refresh();});
async function get(path){
  const r=await fetch(path,{headers:{'X-API-Key':key.value}});
  if(!r.ok){throw new Error(r.status);}
  return r.json();
}
function fill(id,v){byId(id).textContent=JSON.stringify(v,null,2);}
function renderChart(id,values,color){
  const el=byId(id);
  if(!values||values.length<2){el.className='muted';el.textContent='no data';return;}
  const w=260,h=70,min=Math.min(...values),max=Math.max(...values),span=(max-min)||1;
  const pts=values.map((v,i)=>`${(i/(values.length-1)*w).toFixed(1)},${(h-(v-min)/span*h).toFixed(1)}`).join(' ');
  el.className='';
  el.innerHTML=`<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><polyline fill="none" stroke="${color}" stroke-width="2" points="${pts}"/></svg>`;
}
async function refresh(){
  if(!key.value){byId('conn').textContent='enter API key';return;}
  try{
    const paths=['/api/status','/api/account','/api/market','/api/strategy','/api/risk',
      '/api/monitoring','/api/reconciliation','/api/positions','/api/trade-history'];
    const [s,a,m,st,rk,mo,rc,po,hi]=await Promise.all(paths.map(get));
    fill('status',s);fill('account',a);fill('market',m);fill('strategy',st);
    fill('risk',rk);fill('monitoring',mo);fill('recon',rc);
    byId('positions').querySelector('tbody').innerHTML=
      po.map((x)=>`<tr><td>${x.ticket||''}</td><td>${x.volume||''}</td></tr>`).join('');
    byId('history').querySelector('tbody').innerHTML=
      hi.map((x)=>`<tr><td>${x.pnl??''}</td><td>${x.reason||''}</td></tr>`).join('');
    const [eq,tf,ex,lg]=await Promise.all(
      ['/api/equity','/api/timeframe-context','/api/execution-history','/api/logs'].map(get));
    fill('tf',tf);
    renderChart('equitychart',eq.series.map((p)=>p.equity),'#4caf50');
    renderChart('ddchart',eq.drawdown.map((p)=>p.drawdown),'#e57373');
    byId('exec').querySelector('tbody').innerHTML=
      ex.map((x)=>`<tr><td>${x.symbol||''}</td><td>${x.status||''}</td><td>${x.reason||''}</td></tr>`).join('');
    byId('logs').querySelector('tbody').innerHTML=
      lg.map((x)=>`<tr><td>${x.level||''}</td><td>${x.message||''}</td></tr>`).join('');
    byId('conn').textContent='connected';
  }catch(e){byId('conn').textContent='error '+e.message;}
}
refresh();setInterval(refresh,5000);
</script>
</body></html>"""
