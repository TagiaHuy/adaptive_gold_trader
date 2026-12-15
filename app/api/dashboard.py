"""Modern, customizable dashboard HTML served at the API root.

A dependency-free single-page UI that reads the existing /api/* endpoints
using an operator-supplied API key. Supports a dark/light theme, adjustable
auto-refresh interval and per-card show/hide toggles (persisted in the
browser's localStorage).
"""

DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Adaptive Gold Trader</title>
<style>
:root{
  --bg:#0a0d17; --panel:#12172a; --panel2:#181f38; --border:#242c4e;
  --text:#e8ecf8; --muted:#8c94b4; --accent:#5b8cff;
  --green:#2fd68f; --red:#ff6b6b; --amber:#ffc14d; --violet:#a78bfa;
  --radius:12px;
  --shadow:0 6px 22px rgba(0,0,0,.28);
}
body.light{
  --bg:#eef1f8; --panel:#ffffff; --panel2:#f2f5fc; --border:#dde2ef;
  --text:#1a2138; --muted:#5d6682; --shadow:0 6px 18px rgba(30,40,90,.10);
}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{
  background:var(--bg);color:var(--text);
  font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
  transition:background .25s,color .25s;
}
.hidden{display:none!important}
.pos{color:var(--green)} .neg{color:var(--red)} .muted{color:var(--muted)}
header{
  position:sticky;top:0;z-index:50;
  display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;
  padding:12px 18px;background:var(--panel);border-bottom:1px solid var(--border);
}
.brand{display:flex;align-items:center;gap:10px;min-width:0}
.logo{
  width:36px;height:36px;flex:0 0 auto;border-radius:10px;
  display:grid;place-items:center;color:#fff;font-weight:800;
  background:linear-gradient(135deg,#4f83ff,#7c5cff);
}
.brand h1{font-size:17px;margin:0;font-weight:650}
.sub{font-size:11px;color:var(--muted);letter-spacing:.04em}
.controls{display:flex;gap:8px;align-items:center}
input[type=text],input[type=number]{
  background:var(--panel2);color:var(--text);border:1px solid var(--border);
  padding:8px 10px;border-radius:8px;font-size:13px;min-width:160px;outline:none;
}
input[type=text]:focus,input[type=number]:focus{border-color:var(--accent)}
input[type=number]{width:84px;min-width:84px}
input[type=checkbox]{width:18px;height:18px;accent-color:var(--accent);cursor:pointer}
.settings-sep{margin-top:4px;font-size:12px;font-weight:650;color:var(--muted);text-transform:uppercase;letter-spacing:.05em;border-bottom:1px solid var(--border);padding-bottom:6px}
.btn{
  background:var(--panel2);color:var(--text);border:1px solid var(--border);
  padding:8px 11px;border-radius:8px;cursor:pointer;font-size:13px;line-height:1;
}
.btn:hover{border-color:var(--accent)}
.pill{
  display:inline-block;padding:2px 9px;border-radius:999px;font-size:11px;font-weight:650;
  background:var(--panel2);border:1px solid var(--border);letter-spacing:.02em;
}
.pill.green{background:rgba(47,214,143,.15);color:var(--green);border-color:rgba(47,214,143,.4)}
.pill.amber{background:rgba(255,193,77,.15);color:var(--amber);border-color:rgba(255,193,77,.4)}
.pill.red{background:rgba(255,107,107,.15);color:var(--red);border-color:rgba(255,107,107,.4)}
.pill.violet{background:rgba(167,139,250,.15);color:var(--violet);border-color:rgba(167,139,250,.4)}
.intent{
  margin:14px 18px 0;padding:14px 16px;border-radius:12px;
  background:var(--panel);border:1px solid var(--border);border-left:4px solid var(--muted);
  font-size:15px;display:flex;align-items:center;gap:10px;flex-wrap:wrap;
}
.intent.green{border-left-color:var(--green)} .intent.amber{border-left-color:var(--amber)}
.intent.red{border-left-color:var(--red)} .intent.muted{border-left-color:var(--muted)}
.toolbar{
  display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between;
  padding:12px 18px 0;
}
.status{display:flex;align-items:center;gap:10px;font-size:12px}
.dot::before{content:"";display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;background:var(--muted)}
.dot.ok::before{background:var(--green)} .dot.err::before{background:var(--red)}
.toggles{display:flex;flex-wrap:wrap;gap:6px}
.chip{
  background:var(--panel2);color:var(--muted);border:1px solid var(--border);
  padding:4px 10px;border-radius:999px;cursor:pointer;font-size:11.5px;
}
.chip.on{color:var(--text);border-color:var(--accent);background:rgba(91,140,255,.12)}
.grid{
  display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));
  gap:14px;padding:16px 18px 26px;
}
.card{
  background:var(--panel);border:1px solid var(--border);border-radius:12px;
  box-shadow:var(--shadow);overflow:hidden;display:flex;flex-direction:column;min-height:120px;
}
.card.wide{grid-column:1/-1}
.card-head{display:flex;align-items:center;justify-content:space-between;padding:10px 14px;border-bottom:1px solid var(--border)}
.card-head h2{margin:0;font-size:13px;font-weight:650;color:var(--muted);text-transform:uppercase;letter-spacing:.05em}
.card-body{padding:12px 14px;font-size:13px;overflow:auto}
table{width:100%;border-collapse:collapse;font-size:12.5px}
th,td{padding:7px 8px;border-bottom:1px solid var(--border);text-align:right;white-space:nowrap}
th{color:var(--muted);font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.03em}
th:first-child,td:first-child{text-align:left}
tr:last-child td{border-bottom:none}
table.kv td{text-align:left}
table.kv td:last-child{text-align:right;font-variant-numeric:tabular-nums}
.tf{display:flex;gap:8px;align-items:center;padding:6px 0;border-bottom:1px solid var(--border)}
.tf:last-child{border-bottom:none}
.tf-t{width:44px;font-weight:600}
.tf-v{width:96px;font-variant-numeric:tabular-nums}
.lvl{font-weight:700}
.lvl-error{color:var(--red)} .lvl-warning{color:var(--amber)} .lvl-info{color:var(--accent)}
.charts{display:flex;flex-direction:column;gap:14px}
.charts svg{width:100%;height:70px;background:var(--panel2);border-radius:8px}
.modal{
  position:fixed;inset:0;background:rgba(0,0,0,.5);display:grid;place-items:center;z-index:100;
  padding:16px;
}
.modal-box{
  width:min(440px,100%);max-height:calc(100vh - 40px);
  background:var(--panel);border:1px solid var(--border);
  border-radius:14px;box-shadow:var(--shadow);
  display:flex;flex-direction:column;overflow:hidden;
}
.modal-head{flex:0 0 auto;display:flex;align-items:center;justify-content:space-between;padding:14px 16px;border-bottom:1px solid var(--border)}
.modal-head h2{margin:0;font-size:16px}
.modal-body{padding:16px;display:flex;flex-direction:column;gap:14px;overflow-y:auto;-webkit-overflow-scrolling:touch}
.row{display:flex;align-items:center;justify-content:space-between;gap:12px}
.row select{
  background:var(--panel2);color:var(--text);border:1px solid var(--border);
  padding:7px 10px;border-radius:8px;font-size:13px;outline:none;
}
.combobox{flex:1;position:relative;min-width:0}
.combo-row{display:flex;gap:6px}
.combo-row input{flex:1;min-width:0;width:100%}
.combo-list{
  position:absolute;top:100%;left:0;right:0;z-index:60;margin-top:4px;
  background:var(--panel2);border:1px solid var(--border);border-radius:8px;
  max-height:230px;overflow-y:auto;box-shadow:var(--shadow);padding:4px 0;
}
.combo-opt{padding:6px 12px;cursor:pointer;font-size:12.5px;display:flex;justify-content:space-between;gap:10px}
.combo-opt small{color:var(--muted)}
.combo-opt:hover,.combo-opt.active{background:rgba(91,140,255,.16);color:var(--text)}
.combo-group{padding:6px 12px 3px;font-size:10.5px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
.combo-empty{padding:8px 12px;color:var(--muted);font-size:12.5px}
.bot-block{border:1px solid var(--border);border-radius:10px;padding:10px 12px;display:flex;flex-direction:column;gap:8px}
.bot-title{font-weight:650;font-size:13px;text-transform:capitalize}
.bot-title small{color:var(--muted);font-weight:400;font-size:11px}
.setting-info{display:inline-grid;place-items:center;width:15px;height:15px;margin-left:5px;border-radius:50%;border:1px solid var(--muted);color:var(--muted);font:italic 700 10px/1 Georgia,serif;cursor:help;vertical-align:middle;user-select:none;flex:0 0 auto}
.setting-info:hover,.setting-info:focus{border-color:var(--accent);color:var(--accent);outline:none}
.setting-info:focus-visible{box-shadow:0 0 0 2px rgba(91,140,255,.35)}
#tipBubble{position:fixed;z-index:2000;max-width:270px;padding:9px 11px;border-radius:9px;background:var(--panel);color:var(--text);border:1px solid var(--border);box-shadow:var(--shadow);font-size:12px;line-height:1.45;pointer-events:none;opacity:0;transform:translateY(4px);transition:opacity .12s ease,transform .12s ease}
#tipBubble.show{opacity:1;transform:translateY(0)}
#tipBubble b{display:block;font-size:12px;margin-bottom:3px}
#tipBubble span{display:block;color:var(--muted);margin-top:5px}
::-webkit-scrollbar{width:8px;height:8px}
::-webkit-scrollbar-thumb{background:var(--border);border-radius:4px}
</style>
</head>
<body>
<header>
  <div class="brand">
    <div class="logo">◆</div>
    <div>
      <h1>Adaptive Gold Trader</h1>
      <div class="sub">XAU/USD &middot; DEMO ONLY</div>
    </div>
    <span id="statusBadge" class="pill">&ndash;</span>
  </div>
  <div class="controls">
    <input id="key" type="text" placeholder="API key" autocomplete="off"/>
    <button class="btn" id="themeBtn" title="Toggle theme">&#9680;</button>
    <button class="btn" id="settingsBtn" title="Settings">&#9881;</button>
  </div>
</header>

<div id="intent" class="intent muted">Waiting for data&hellip;</div>

<div class="toolbar">
  <div class="status">
    <span id="conn" class="dot">enter API key</span>
    <span id="updated" class="muted"></span>
  </div>
  <div id="toggles" class="toggles"></div>
</div>

<main class="grid">
  <section class="card" data-card="status"><div class="card-head"><h2>Status</h2></div><div class="card-body" id="status">&ndash;</div></section>
  <section class="card" data-card="account"><div class="card-head"><h2>Account</h2></div><div class="card-body" id="account">&ndash;</div></section>
  <section class="card" data-card="market"><div class="card-head"><h2>Market</h2></div><div class="card-body" id="market">&ndash;</div></section>
  <section class="card wide" data-card="markets"><div class="card-head"><h2>Markets (multi-symbol)</h2></div><div class="card-body"><table><thead><tr><th>Symbol</th><th>Bid</th><th>Ask</th><th>Spread</th><th>Session</th></tr></thead><tbody id="marketsBody"></tbody></table></div></section>
  <section class="card wide" data-card="xautrend"><div class="card-head"><h2>XAUUSD scalping stop bot &mdash; trailing Buy Stop / Sell Stop + SL</h2></div><div class="card-body" id="xauBody">&ndash;</div></section>
  <section class="card" data-card="strategy"><div class="card-head"><h2>Strategy</h2></div><div class="card-body" id="strategy">&ndash;</div></section>
  <section class="card wide" data-card="bots"><div class="card-head"><h2>Trading Bots &mdash; live reasoning</h2></div><div class="card-body" id="botsBody"></div></section>
  <section class="card wide" data-card="weights"><div class="card-head"><h2>Strategy Optimization</h2></div><div class="card-body"><table><thead><tr><th>Bot</th><th>Strategy</th><th>Trades</th><th>Win %</th><th>Profit Factor</th><th>Expectancy</th><th>Weight</th></tr></thead><tbody id="weightsBody"></tbody></table></div></section>
  <section class="card wide" data-card="mechanisms"><div class="card-head"><h2>Per-Bot Mechanisms</h2></div><div class="card-body"><table><thead><tr><th>Bot</th><th>Type</th><th>Mechanism</th><th>Trades</th><th>Win %</th><th>Expectancy</th><th>Active</th></tr></thead><tbody id="mechBody"></tbody></table></div></section>
  <section class="card" data-card="risk"><div class="card-head"><h2>Risk</h2></div><div class="card-body" id="risk">&ndash;</div></section>
  <section class="card" data-card="monitoring"><div class="card-head"><h2>Health</h2></div><div class="card-body" id="monitoring">&ndash;</div></section>
  <section class="card" data-card="recon"><div class="card-head"><h2>Reconciliation</h2></div><div class="card-body" id="recon">&ndash;</div></section>
  <section class="card wide" data-card="positions"><div class="card-head"><h2>Open Positions</h2></div><div class="card-body"><table><thead><tr><th>Ticket</th><th>Side</th><th>Symbol</th><th>Vol</th><th>Entry</th><th>SL</th><th>TP</th><th>P/L</th><th>Confidence</th><th>Forecast</th><th>Manage</th></tr></thead><tbody id="positionsBody"></tbody></table></div></section>
  <section class="card wide" data-card="pending"><div class="card-head"><h2>Pending Limit Orders</h2></div><div class="card-body"><table><thead><tr><th>Ticket</th><th>Type</th><th>Price</th><th>SL</th><th>TP</th><th>Bot</th><th>Age</th><th>Status</th><th>Actions</th></tr></thead><tbody id="pendingBody"></tbody></table></div></section>
  <section class="card wide" data-card="history"><div class="card-head"><h2>Trade History</h2></div><div class="card-body"><table><thead><tr><th>Ticket</th><th>Symbol</th><th>Side</th><th>Vol</th><th>Entry</th><th>Exit</th><th>P/L</th><th>Style</th><th>Conf</th><th>Reason</th><th>Closed</th></tr></thead><tbody id="historyBody"></tbody></table></div></section>
  <section class="card" data-card="equity"><div class="card-head"><h2>Equity &amp; Drawdown</h2></div><div class="card-body charts"><div id="equityChart"></div><div id="ddChart"></div></div></section>
  <section class="card" data-card="tf"><div class="card-head"><h2>Timeframes</h2></div><div class="card-body" id="tf">&ndash;</div></section>
  <section class="card wide" data-card="exec"><div class="card-head"><h2>Execution History</h2></div><div class="card-body"><table><thead><tr><th>Time</th><th>Strategy</th><th>Side</th><th>Status</th><th>Vol</th><th>Price</th><th>Reason</th></tr></thead><tbody id="execBody"></tbody></table></div></section>
  <section class="card wide" data-card="logs"><div class="card-head"><h2>System Logs</h2></div><div class="card-body"><table><thead><tr><th>Level</th><th>Time</th><th>Message</th></tr></thead><tbody id="logsBody"></tbody></table></div></section>
</main>

<div id="modal" class="modal hidden">
  <div class="modal-box">
    <div class="modal-head"><h2>Settings</h2><button class="btn" id="closeModal">&#10005;</button></div>
    <div class="modal-body">
      <div class="settings-sep">MT5 Account</div>
      <div class="row"><span class="muted" id="accountCurrent">current: &ndash;</span></div>
      <label class="row"><span>Saved accounts</span><select id="savedAccounts"><option value="">— none —</option></select></label>
      <label class="row"><span>Login</span><input id="accountLogin" type="number" placeholder="12345678" autocomplete="off"/></label>
      <label class="row"><span>Password</span><input id="accountPassword" type="password" placeholder="(unchanged)" autocomplete="new-password"/></label>
      <label class="row"><span>Server</span><input id="accountServer" type="text" placeholder="MetaQuotes-Demo" autocomplete="off"/></label>
      <label class="row"><span>Terminal path (optional)</span><input id="accountPath" type="text" placeholder="leave blank for default"/></label>
      <button class="btn" id="connectAccountBtn">Save &amp; switch account</button>
      <div class="row" style="align-items:flex-start;flex-direction:column"><span class="muted">The local MT5 API connects to one terminal/account at a time. Switching here reconnects the bot to the chosen account (others keep their own history). To run several accounts truly in parallel, run separate bot instances.</span></div>
      <div class="settings-sep">Market</div>
      <label class="row" style="align-items:flex-start"><span>Symbol</span>
        <div class="combobox" id="symbolBox">
          <div class="combo-row">
            <input id="symbolInput" type="text" placeholder="Search or type a symbol…" autocomplete="off"/>
            <button class="btn" id="refreshSymbolsBtn" title="Refresh symbol list">&#8635;</button>
          </div>
          <div class="combo-list hidden" id="symbolList"></div>
        </div>
      </label>
      <label class="row"><span>Theme</span><select id="themeSelect"><option value="dark">Dark</option><option value="light">Light</option></select></label>
      <label class="row"><span>Refresh interval</span><select id="intervalSelect"><option value="2">2 seconds</option><option value="5">5 seconds</option><option value="10">10 seconds</option><option value="30">30 seconds</option></select></label>
      <label class="row"><span>Trading symbols</span><input id="symbolsInput" type="text" placeholder="e.g. BTCUSD, XAUUSD, ETHUSD" autocomplete="off"/></label>
      <div class="settings-sep">Trading bots</div>
      <div class="bot-block">
        <div class="bot-title">Buy bot <small>long only</small></div>
        <label class="row"><span>Enabled</span><input id="botBuyEnabled" type="checkbox"/></label>
        <label class="row"><span>Trading style</span><select id="botBuyTradingStyle"><option value="intraday">intraday</option><option value="swing">swing</option></select></label>
        <label class="row"><span>Max orders</span><input id="botBuyMax" type="number" min="0" max="100"/></label>
        <label class="row"><span>&nbsp;&nbsp;Order delay (s)</span><input id="botBuyEntryCooldown" type="number" min="0" step="1" title="Minimum seconds after a resting limit order before this bot adds another on the SAME symbol. Other symbols and the other bot are unaffected. Only counts while a limit order is resting; 0 disables."/></label>
        <label class="row"><span>Profit protection</span><input id="botBuyMgmt" type="checkbox"/></label>
        <label class="row"><span>&nbsp;&nbsp;Breakeven ($)</span><input id="botBuyBreakeven" type="number" min="0" step="0.1"/></label>
        <label class="row"><span>&nbsp;&nbsp;Trailing start ($)</span><input id="botBuyTrailStart" type="number" min="0" step="0.1"/></label>
        <label class="row"><span>&nbsp;&nbsp;Trailing distance ($)</span><input id="botBuyTrailDist" type="number" min="0" step="0.1"/></label>
        <label class="row"><span>Limit orders</span><input id="botBuyLimitOrders" type="checkbox"/></label>
        <label class="row"><span>&nbsp;&nbsp;Limit offset ($)</span><input id="botBuyLimitOffset" type="number" min="0" step="0.1"/></label>
        <label class="row"><span>Confidence mechanism</span><select id="botBuyConfMech"><option>balanced</option><option>trend</option><option>momentum</option><option>forecast</option></select></label>
        <label class="row"><span>Forecast mechanism</span><select id="botBuyForeMech"><option>balanced</option><option>trend</option><option>reversion</option><option>attack</option></select></label>
        <label class="row"><span>Auto-optimize</span><input id="botBuyAutoOpt" type="checkbox"/></label>
        <label class="row"><span>&nbsp;&nbsp;Limit timeout (s)</span><input id="botBuyLimitTimeout" type="number" min="0" step="1"/></label>
        <label class="row"><span>&nbsp;&nbsp;Cancel stale limits</span><input id="botBuyCancelStale" type="checkbox"/></label>
        <label class="row"><span>Strategy mode</span><select id="botBuyMode"><option value="adaptive">adaptive</option><option value="trend">trend</option><option value="counter">counter</option></select></label>
        <label class="row"><span>&nbsp;&nbsp;Counter max losses</span><input id="botBuyCounterMaxLoss" type="number" min="1" step="1"/></label>
        <label class="row"><span>&nbsp;&nbsp;Counter cooldown (s)</span><input id="botBuyCounterCooldown" type="number" min="0" step="60"/></label>
        <label class="row"><span>&nbsp;&nbsp;Counter z-score</span><input id="botBuyCounterZ" type="number" min="0" step="0.1"/></label>
        <label class="row"><span>&nbsp;&nbsp;Counter RSI oversold</span><input id="botBuyCounterRsiLow" type="number" min="0" max="100" step="1"/></label>
        <label class="row"><span>&nbsp;&nbsp;Counter RSI overbought</span><input id="botBuyCounterRsiHigh" type="number" min="0" max="100" step="1"/></label>
        <label class="row"><span>&nbsp;&nbsp;Counter ADX veto</span><input id="botBuyCounterAdx" type="number" min="0" max="100" step="1"/></label>
        <label class="row"><span>Min confidence</span><input id="botBuyMinConf" type="number" min="0" max="1" step="0.05"/></label>
        <label class="row"><span>Min trend align</span><input id="botBuyMinAlign" type="number" min="0" max="1" step="0.05"/></label>
        <label class="row"><span>Skip uncertain</span><input id="botBuySkipUncertain" type="checkbox"/></label>
        <label class="row"><span>Counter&rarr;trend fallback</span><input id="botBuyCounterFallback" type="checkbox"/></label>
      </div>
      <div class="bot-block">
        <div class="bot-title">Sell bot <small>short only</small></div>
        <label class="row"><span>Enabled</span><input id="botSellEnabled" type="checkbox"/></label>
        <label class="row"><span>Trading style</span><select id="botSellTradingStyle"><option value="intraday">intraday</option><option value="swing">swing</option></select></label>
        <label class="row"><span>Max orders</span><input id="botSellMax" type="number" min="0" max="100"/></label>
        <label class="row"><span>&nbsp;&nbsp;Order delay (s)</span><input id="botSellEntryCooldown" type="number" min="0" step="1" title="Minimum seconds after a resting limit order before this bot adds another on the SAME symbol. Other symbols and the other bot are unaffected. Only counts while a limit order is resting; 0 disables."/></label>
        <label class="row"><span>Profit protection</span><input id="botSellMgmt" type="checkbox"/></label>
        <label class="row"><span>&nbsp;&nbsp;Breakeven ($)</span><input id="botSellBreakeven" type="number" min="0" step="0.1"/></label>
        <label class="row"><span>&nbsp;&nbsp;Trailing start ($)</span><input id="botSellTrailStart" type="number" min="0" step="0.1"/></label>
        <label class="row"><span>&nbsp;&nbsp;Trailing distance ($)</span><input id="botSellTrailDist" type="number" min="0" step="0.1"/></label>
        <label class="row"><span>Limit orders</span><input id="botSellLimitOrders" type="checkbox"/></label>
        <label class="row"><span>&nbsp;&nbsp;Limit offset ($)</span><input id="botSellLimitOffset" type="number" min="0" step="0.1"/></label>
        <label class="row"><span>Confidence mechanism</span><select id="botSellConfMech"><option>balanced</option><option>trend</option><option>momentum</option><option>forecast</option></select></label>
        <label class="row"><span>Forecast mechanism</span><select id="botSellForeMech"><option>balanced</option><option>trend</option><option>reversion</option><option>attack</option></select></label>
        <label class="row"><span>Auto-optimize</span><input id="botSellAutoOpt" type="checkbox"/></label>
        <label class="row"><span>&nbsp;&nbsp;Limit timeout (s)</span><input id="botSellLimitTimeout" type="number" min="0" step="1"/></label>
        <label class="row"><span>&nbsp;&nbsp;Cancel stale limits</span><input id="botSellCancelStale" type="checkbox"/></label>
        <label class="row"><span>Strategy mode</span><select id="botSellMode"><option value="adaptive">adaptive</option><option value="trend">trend</option><option value="counter">counter</option></select></label>
        <label class="row"><span>&nbsp;&nbsp;Counter max losses</span><input id="botSellCounterMaxLoss" type="number" min="1" step="1"/></label>
        <label class="row"><span>&nbsp;&nbsp;Counter cooldown (s)</span><input id="botSellCounterCooldown" type="number" min="0" step="60"/></label>
        <label class="row"><span>&nbsp;&nbsp;Counter z-score</span><input id="botSellCounterZ" type="number" min="0" step="0.1"/></label>
        <label class="row"><span>&nbsp;&nbsp;Counter RSI oversold</span><input id="botSellCounterRsiLow" type="number" min="0" max="100" step="1"/></label>
        <label class="row"><span>&nbsp;&nbsp;Counter RSI overbought</span><input id="botSellCounterRsiHigh" type="number" min="0" max="100" step="1"/></label>
        <label class="row"><span>&nbsp;&nbsp;Counter ADX veto</span><input id="botSellCounterAdx" type="number" min="0" max="100" step="1"/></label>
        <label class="row"><span>Min confidence</span><input id="botSellMinConf" type="number" min="0" max="1" step="0.05"/></label>
        <label class="row"><span>Min trend align</span><input id="botSellMinAlign" type="number" min="0" max="1" step="0.05"/></label>
        <label class="row"><span>Skip uncertain</span><input id="botSellSkipUncertain" type="checkbox"/></label>
        <label class="row"><span>Counter&rarr;trend fallback</span><input id="botSellCounterFallback" type="checkbox"/></label>
      </div>
      <div class="settings-sep">XAUUSD scalping stop bot</div>
      <div class="bot-block">
        <label class="row"><span>Enabled</span><input id="xauEnabled" type="checkbox"/></label>
        <label class="row"><span>Symbol</span><input id="xauSymbol" type="text" placeholder="XAUUSD"/></label>
        <label class="row"><span>Trend timeframe</span><select id="xauTrendTf"><option>M1</option><option>M5</option><option>M15</option><option>M30</option><option>H1</option><option>H4</option></select></label>
        <label class="row"><span>Volume (lots)</span><input id="xauVolume" type="number" min="0.01" step="0.01"/></label>
        <label class="row"><span>Entry distance (ATR)</span><input id="xauBuffer" type="number" min="0.25" step="0.05"/></label>
        <label class="row"><span>Re-price step (ATR)</span><input id="xauReprice" type="number" min="0.01" step="0.01" title="Move the resting Buy/Sell Stop only when price drifts at least this many ATR from them"/></label>
        <label class="row"><span>Stop (ATR)</span><input id="xauStop" type="number" min="0.2" step="0.1"/></label>
        <label class="row"><span>Trail start (ATR)</span><input id="xauTrailStart" type="number" min="0" step="0.05"/></label>
        <label class="row"><span>Lock profit (ATR)</span><input id="xauTrailLock" type="number" min="0" step="0.01" title="Once trailing, keep the SL at least this many ATR beyond entry (locks profit)"/></label>
        <label class="row"><span>Trail distance (ATR)</span><input id="xauTrailDist" type="number" min="0.05" step="0.05"/></label>
        <label class="row"><span>Max spread (ATR)</span><input id="xauSpread" type="number" min="0.05" step="0.05"/></label>
        <label class="row"><span>Cancel opposite on fill</span><input id="xauCancelOpposite" type="checkbox"/></label>
        <label class="row"><span>Trail one side only</span><input id="xauSingleSide" type="checkbox" title="Only the stop behind price trails (price up: Sell Stop trails up; price down: Buy Stop trails down). The opposite stop stays put as the breakout entry."/></label>
      </div>
      <div class="settings-sep">Risk management</div>
      <div class="bot-block">
        <label class="row"><span>Risk per trade (%)</span><input id="riskPerTrade" type="number" min="0.01" step="0.05"/></label>
        <label class="row"><span>Reward:Risk ratio</span><input id="riskRR" type="number" min="0.5" step="0.1"/></label>
        <label class="row"><span>Max aggregate risk (%)</span><input id="riskMaxAgg" type="number" min="0.1" step="0.05"/></label>
        <label class="row"><span>Slippage (points)</span><input id="riskSlippage" type="number" min="0" step="0.1"/></label>
        <label class="row"><span>Commission per lot</span><input id="riskCommission" type="number" min="0" step="0.1"/></label>
        <label class="row"><span>Low-vol multiplier</span><input id="riskLowMult" type="number" min="0.1" step="0.05" max="1"/></label>
        <label class="row"><span>High-vol multiplier</span><input id="riskHighMult" type="number" min="1" step="0.05"/></label>
      </div>
      <button class="btn" id="saveTradingBtn">Save trading settings</button>
      <div class="row" style="align-items:flex-start;flex-direction:column"><span class="muted">Customize cards by clicking the chips above</span></div>
      <button class="btn" id="resetBtn">Reset to defaults</button>
    </div>
  </div>
</div>
<div id="tipBubble" role="tooltip" aria-live="polite"></div>
<script>
const byId=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const n2=n=>Number(n||0).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});
const n4=n=>Number(n||0).toLocaleString(undefined,{maximumFractionDigits:4});
const sign=n=>n>0?'pos':(n<0?'neg':'');
const pill=(t,c)=>`<span class="pill ${c||''}">${esc(t)}</span>`;
const kv=pairs=>`<table class="kv">${pairs.map(([k,v])=>`<tr><td>${k}</td><td>${v}</td></tr>`).join('')}</table>`;
// Per-setting help: [title, explanation, example]
const SETTING_TIPS=(function(){
  const tips={
    savedAccounts:["Saved accounts","Previously saved MT5 connections. Pick one to prefill the form, then click Save & switch account.","Demo 1452225 on VTMarkets-Demo."],
    accountLogin:["Login","MT5 account number the engine connects to. Changing it reconnects the bot.","e.g. 1452225"],
    accountPassword:["Password","Password for that MT5 account. Leave blank to keep the stored one.","e.g. blank when only changing symbols"],
    accountServer:["Server","Broker server name exactly as shown in the MT5 login dialog.","e.g. VTMarkets-Demo"],
    accountPath:["Terminal path","Optional path to terminal64.exe when MT5 is not in the default folder.","e.g. C:/Program Files/MetaTrader 5/terminal64.exe"],
    symbolInput:["Primary symbol","Main symbol analysed and traded by the direction bots.","e.g. XAUUSD-VIP"],
    themeSelect:["Theme","Dashboard colour theme. Does not affect trading.","e.g. Dark"],
    intervalSelect:["Refresh interval","How often the dashboard polls the API. Shorter is fresher but uses more requests.","e.g. 2 seconds"],
    symbolsInput:["Trading symbols","Comma separated extra symbols monitored and traded with the primary symbol.","e.g. BTCUSD, XAUUSD, ETHUSD"],
    xauEnabled:["Bot enabled","Turns the XAUUSD stop-order straddle bot on or off.","e.g. Off during major news"],
    xauSymbol:["Symbol","Exact broker symbol the stop bot trades. Must match MT5 Market Watch.","e.g. XAUUSD-VIP"],
    xauTrendTf:["Trend timeframe","Candle timeframe for the trend read and ATR distances. M1 is scalping.","e.g. M1"],
    xauVolume:["Volume (lots)","Lot size for each stop order.","e.g. 0.01"],
    xauBuffer:["Entry distance (ATR)","How far beyond price the Buy Stop and Sell Stop rest. Values below the broker minimum are raised automatically to about a quarter ATR.","e.g. 0.5 = half an ATR away"],
    xauReprice:["Re-price step (ATR)","Only move a resting stop after price drifts this many ATR. Smaller trails tighter but sends more requests.","e.g. 0.10"],
    xauStop:["Stop (ATR)","Stop-loss distance attached to each stop order.","e.g. 1.0 = one ATR"],
    xauTrailStart:["Trail start (ATR)","Profit needed before the position SL starts trailing. 0 means trail immediately.","e.g. 0 for scalping"],
    xauTrailLock:["Lock profit (ATR)","Once trailing, keep the SL at least this many ATR beyond entry to lock profit.","e.g. 0.05"],
    xauTrailDist:["Trail distance (ATR)","Distance the SL keeps behind price while trailing.","e.g. 0.20"],
    xauSpread:["Max spread (ATR)","Skip entries while the spread is wider than this fraction of ATR.","e.g. 0.35"],
    xauCancelOpposite:["Cancel opposite on fill","When one stop fills, cancel the other side (OCO). While that trade is open you see only the position and its trailing SL; the Buy/Sell Stop pair re-arms after it closes.","e.g. On"],
    xauSingleSide:["Trail one side only","Only the stop behind price trails: price up means the Sell Stop trails up; price down means the Buy Stop trails down. Off trails both.","e.g. On"],
    riskPerTrade:["Risk per trade (%)","Percent of the account risked on one trade. This drives position size.","e.g. 0.25 = 0.25%"],
    riskRR:["Reward:Risk ratio","Take-profit distance relative to the stop distance.","e.g. 1.5 = TP is 1.5x the SL"],
    riskMaxAgg:["Max aggregate risk (%)","Maximum combined open risk across all positions.","e.g. 0.75"],
    riskSlippage:["Slippage (points)","Allowed price slippage on market orders.","e.g. 1 point"],
    riskCommission:["Commission per lot","Commission charged per lot, included in P/L estimates.","e.g. 7.0"],
    riskLowMult:["Low-vol multiplier","Position-size multiplier used in low volatility.","e.g. 0.75 = 75% size"],
    riskHighMult:["High-vol multiplier","Position-size multiplier used in high volatility.","e.g. 1.35 = 135% size"]
  };
  const pair=function(suffix,title,body,example){
    tips["botBuy"+suffix]=[title,body,example];
    tips["botSell"+suffix]=[title,body,example];
  };
  pair("Enabled","Bot enabled","Turns this direction bot on or off. Off stops new entries; existing trades are still managed.","e.g. Off pauses new buys");
  pair("TradingStyle","Trading style","Intraday uses M5/M15/H1 with faster exits; swing uses M15/H1/H4 with wider stops and longer holds.","e.g. intraday for day trading");
  pair("Max","Max orders","Maximum simultaneous open positions this bot may hold per symbol.","e.g. 2");
  pair("EntryCooldown","Order delay (s)","Minimum seconds between this bot new orders on the same symbol while a limit order is resting. 0 disables it.","e.g. 60 = one order per minute");
  pair("Mgmt","Profit protection","Enable automatic breakeven and trailing once the trade is in profit.","e.g. On to protect profits");
  pair("Breakeven","Breakeven ($)","Profit in account currency at which the stop loss moves to the entry price.","e.g. 2.5 = lock at +$2.50");
  pair("TrailStart","Trailing start ($)","Profit at which the stop loss starts trailing behind price.","e.g. 5 = start trailing at +$5");
  pair("TrailDist","Trailing distance ($)","Distance the stop loss keeps behind price while trailing.","e.g. 3 = SL stays $3 behind");
  pair("LimitOrders","Limit orders","Use resting limit orders for better entries instead of immediate market entries.","e.g. On for pullback entries");
  pair("LimitOffset","Limit offset ($)","How far from the current price the limit order is placed.","e.g. 4 = $4 away");
  pair("ConfMech","Confidence mechanism","Weighting profile used to score trade confidence: balanced, trend, momentum or forecast.","e.g. trend in strong trends");
  pair("ForeMech","Forecast mechanism","Model used for the short-term price forecast: balanced, trend, reversion or attack.","e.g. reversion in ranges");
  pair("AutoOpt","Auto-optimize","Let the bot adapt its mechanism weights from recent results.","e.g. On after 20+ trades");
  pair("LimitTimeout","Limit timeout (s)","Cancel a resting limit order that has not filled within this many seconds.","e.g. 300 = 5 minutes");
  pair("CancelStale","Cancel stale limits","Automatically cancel limit orders older than the timeout.","e.g. On in fast markets");
  pair("Mode","Strategy mode","adaptive auto-picks a strategy, trend follows the trend, counter fades extremes.","e.g. adaptive for mixed markets");
  pair("CounterMaxLoss","Counter max losses","Consecutive counter-trend losses before counter mode pauses.","e.g. 3 losses");
  pair("CounterCooldown","Counter cooldown (s)","Pause length after hitting the counter loss limit.","e.g. 1800 = 30 minutes");
  pair("CounterZ","Counter z-score","How extreme price must be in standard deviations to enter counter-trend.","e.g. 2.0");
  pair("CounterRsiLow","Counter RSI oversold","RSI level treated as oversold for long counter entries.","e.g. 30");
  pair("CounterRsiHigh","Counter RSI overbought","RSI level treated as overbought for short counter entries.","e.g. 70");
  pair("CounterAdx","Counter ADX veto","Skip counter trades when ADX is above this level, meaning the trend is too strong.","e.g. 25");
  pair("MinConf","Min confidence","Lowest confidence score allowed for an entry, from 0 to 1.","e.g. 0.55");
  pair("MinAlign","Min trend align","Minimum agreement between the entry direction and the trend, from 0 to 1.","e.g. 0.6");
  pair("SkipUncertain","Skip uncertain","Do not trade when the market regime is unclear or choppy.","e.g. On in low volatility");
  pair("CounterFallback","Counter to trend fallback","When counter mode is losing, switch to trend following instead of pausing.","e.g. On for continuous trading");
  return tips;
})();
// SETTING-TIPS-END
let _tipIcon=null;
function hideSettingTip(){const b=byId('tipBubble');if(b)b.classList.remove('show');_tipIcon=null;}
function showSettingTip(icon){
  const b=byId('tipBubble');if(!b)return;
  const t=SETTING_TIPS[icon.dataset.tip];
  if(t){
    b.innerHTML='<b>'+esc(t[0])+'</b>'+esc(t[1])+(t[2]?'<span>Example: '+esc(t[2])+'</span>':'');
  }else{
    b.innerHTML='<b>'+esc(icon.dataset.label||'Setting')+'</b>This value is saved with the bot configuration.';
  }
  b.classList.add('show');
  const r=icon.getBoundingClientRect(),w=b.offsetWidth,h=b.offsetHeight;
  const x=Math.max(8,Math.min(r.left+r.width/2-w/2,window.innerWidth-w-8));
  let y=r.bottom+8;
  if(y+h>window.innerHeight-8)y=Math.max(8,r.top-h-8);
  b.style.left=x+'px';b.style.top=y+'px';_tipIcon=icon;
}
function initSettingTips(){
  document.querySelectorAll('.modal-body label.row').forEach(row=>{
    if(row.querySelector('.setting-info'))return;
    const field=row.querySelector('input,select');
    if(!field||!field.id)return;
    const label=row.querySelector('span');
    if(!label)return;
    const icon=document.createElement('i');
    icon.className='setting-info';icon.textContent='i';icon.tabIndex=0;
    icon.dataset.tip=field.id;icon.dataset.label=label.textContent.trim();
    icon.setAttribute('role','button');
    icon.setAttribute('aria-label','Explain '+icon.dataset.label);
    label.appendChild(icon);
    const show=()=>showSettingTip(icon);
    icon.addEventListener('mouseenter',show);
    icon.addEventListener('focus',show);
    icon.addEventListener('click',e=>{
      e.preventDefault();e.stopPropagation();
      if(_tipIcon===icon&&byId('tipBubble').classList.contains('show')){hideSettingTip();}else{show();}
    });
    icon.addEventListener('mouseleave',hideSettingTip);
    icon.addEventListener('blur',hideSettingTip);
  });
  window.addEventListener('scroll',hideSettingTip,{passive:true});
  window.addEventListener('resize',hideSettingTip);
  const modalBody=document.querySelector('.modal-body');
  if(modalBody)modalBody.addEventListener('scroll',hideSettingTip,{passive:true});
  document.addEventListener('keydown',e=>{if(e.key==='Escape')hideSettingTip();});
  document.addEventListener('mousedown',e=>{if(!e.target.closest('.setting-info'))hideSettingTip();});
}
function dur(s){s=Math.round(s);const m=Math.floor(s/60),h=Math.floor(m/60);return h?`${h}h ${m%60}m`:(m?`${m}m`:`${s}s`);}

const LS={get(k,d){try{const v=localStorage.getItem(k);return v==null?d:JSON.parse(v);}catch(e){return d;}},set(k,v){try{localStorage.setItem(k,JSON.stringify(v));}catch(e){}}};

let settings=Object.assign({theme:'dark',interval:5,hidden:[]},LS.get('agt_settings',{}));
let timer=null;

const key=byId('key');
key.value=LS.get('agt_key','read-key');
let _keyTimer=null;key.addEventListener('input',()=>{LS.set('agt_key',key.value);clearTimeout(_keyTimer);_keyTimer=setTimeout(refresh,500);});key.addEventListener('keydown',e=>{if(e.key==='Enter'){LS.set('agt_key',key.value);refresh();}});key.addEventListener('change',()=>{LS.set('agt_key',key.value);refresh();});

function setConn(s,msg){const el=byId('conn');el.textContent=msg;el.className='dot '+(s||'');}
async function get(path){const r=await fetch(path,{headers:{'X-API-Key':key.value}});if(!r.ok){throw new Error((r.status===401||r.status===403)?('invalid API key ('+r.status+')'):('HTTP '+r.status));}return r.json();}

function applyTheme(){document.body.classList.toggle('light',settings.theme==='light');byId('themeSelect').value=settings.theme;}
function applyInterval(){byId('intervalSelect').value=String(settings.interval);if(timer)clearInterval(timer);timer=setInterval(refresh,settings.interval*1000);}
function applyHidden(){document.querySelectorAll('.card').forEach(c=>c.classList.toggle('hidden',settings.hidden.includes(c.dataset.card)));buildToggles();}
function save(){LS.set('agt_settings',settings);}

function buildToggles(){
  const wrap=byId('toggles');wrap.innerHTML='';
  document.querySelectorAll('.card').forEach(c=>{
    const id=c.dataset.card,title=c.querySelector('h2')?.textContent||id;
    const on=!settings.hidden.includes(id);
    const b=document.createElement('button');
    b.className='chip'+(on?' on':'');b.textContent=(on?'✓ ':'')+title;
    b.onclick=()=>{if(on)settings.hidden.push(id);else settings.hidden=settings.hidden.filter(x=>x!==id);save();applyHidden();};
    wrap.appendChild(b);
  });
}

function chart(values,color){
  if(!values||values.length<2)return '<span class="muted">no data yet</span>';
  const w=300,h=70,min=Math.min(...values),max=Math.max(...values),span=(max-min)||1;
  const pts=values.map((v,i)=>`${(i/(values.length-1)*w).toFixed(1)},${(h-((v-min)/span)*h).toFixed(1)}`).join(' ');
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><polyline fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke" points="${pts}"/></svg>`;
}
function renderStatus(s){
  byId('statusBadge').textContent=s.mode?s.mode.toUpperCase():'–';
  byId('statusBadge').className='pill '+(s.emergency_stop?'red':s.paused?'amber':'green');
  byId('status').innerHTML=kv([
    ['State',s.status==='running'?pill('RUNNING','green'):pill('PAUSED','amber')],
    ['Mode',s.mode?s.mode.toUpperCase():'–'],
    ['Paused',s.paused?'Yes':'No'],
    ['Emergency stop',s.emergency_stop?pill('ACTIVE','red'):'No'],
    ['Uptime',s.uptime_seconds!=null?dur(s.uptime_seconds):'–'],
  ]);
}
function renderAccount(a){
  if(!a||!a.balance){byId('account').innerHTML='<span class="muted">–</span>';return;}
  byId('account').innerHTML=kv([
    ['Balance',n2(a.balance)],['Equity',n2(a.equity)],
    ['Free margin',n2(a.free_margin)],['Used margin',n2(a.margin)],
    ['Currency',esc(a.currency)],['Server',esc(a.server)],
  ]);
}
function renderXau(x){
  if(!x||x.enabled===false){byId('xauBody').innerHTML='<span class="muted">disabled</span>';return;}
  const trend=(x.trend||'none').toUpperCase();
  const trendPill=trend==='UP'?pill('UP','green'):trend==='DOWN'?pill('DOWN','red'):pill('NONE','amber');
  const pend=(x.pending||[]).length
    ? (x.pending||[]).map(p=>pill((p.side==='buy'?'Buy Stop ':'Sell Stop ')+n2(p.price),p.side==='buy'?'green':'red')).join(' ')
    : (x.position
        ? '<span class="muted">cancelled on fill (OCO) — pair re-arms when this trade closes</span>'
        : '<span class="muted">none</span>');
  const pos=x.position
    ? kv([['Ticket',esc(x.position.ticket)],['Side',x.position.side==='buy'?pill('BUY','green'):pill('SELL','red')],['Entry',n2(x.position.entry)],['SL',n2(x.position.sl)],['Open P/L',n2(x.position.profit)],['Trail locked',x.trail_locked?pill('ON','green'):pill('OFF','amber')]])
    : '<span class="muted">flat — waiting for a stop trigger</span>';
  byId('xauBody').innerHTML=kv([['Trend',trendPill],['ATR',n4(x.atr)],['Action',esc(x.action)],['Symbol',esc(x.symbol)],['Updated',esc((x.updated||'').slice(11,19))]])
    +'<div style="margin-top:8px;font-size:11px;color:var(--muted)">PENDING STOP ORDERS</div><div style="margin-top:6px;display:flex;flex-wrap:wrap;gap:6px">'+pend+'</div>'
    +'<div style="margin-top:10px">'+pos+'</div>';
}
function renderMarkets(mk){
  const rows=Object.keys(mk||{}).map(sym=>{const m=mk[sym]||{};
    const ses=(m.session==='closed')?pill('CLOSED','red'):pill('OPEN','green');
    return '<tr><td>'+esc(sym)+'</td><td>'+n2(m.bid)+'</td><td>'+n2(m.ask)+'</td><td>'+n4(m.spread)+'</td><td>'+ses+'</td></tr>';
  }).join('');
  byId('marketsBody').innerHTML=rows||'<tr><td colspan="5" class="muted">no markets</td></tr>';
}
function renderMarket(m){
  if(!m||!m.bid){byId('market').innerHTML='<span class="muted">–</span>';return;}
  byId('market').innerHTML=kv([['Symbol',esc(m.symbol)],['Bid',n2(m.bid)],['Ask',n2(m.ask)],['Spread',n4(m.spread)],['Session',m.session==='closed'?pill('CLOSED','red'):pill('OPEN','green')]]);
}
function renderStrategy(st){
  if(!st||!st.regime){byId('strategy').innerHTML='<span class="muted">–</span>';return;}
  const sel=(st.selected_strategies||[]).map(s=>pill(s,'violet')).join(' ')||'<span class="muted">none</span>';
  byId('strategy').innerHTML=kv([['Regime',pill(st.regime,'amber')],['Confidence',(st.regime_confidence??0).toFixed(2)]])+`<div style="margin-top:8px;font-size:11px;color:var(--muted)">ACTIVE STRATEGIES</div><div style="margin-top:6px;display:flex;flex-wrap:wrap;gap:6px">${sel}</div>`;
}
function renderMechanisms(m){
  const perf=(m&&m.perf)||{}; const bots=(m&&m.bots)||{};
  const rows=[];
  Object.keys(perf).sort().forEach(bot=>{
    ['confidence','forecast'].forEach(kind=>{
      const arms=(perf[bot]||{})[kind]||{};
      const active=((bots[bot]||{})[kind+'_mechanism']);
      Object.keys(arms).sort().forEach(name=>{
        const d=arms[name]||{};
        const wr=d.win_rate!=null?Math.round(d.win_rate*100)+'%':'–';
        const ex=d.expectancy!=null?d.expectancy:'–';
        const isActive=name===active;
        rows.push('<tr'+(isActive?' style="font-weight:600"':'')+'><td>'+esc(bot)+'</td><td>'+esc(kind)+'</td><td>'+esc(name)+(isActive?' ★':'')+'</td><td>'+(d.trades||0)+'</td><td>'+wr+'</td><td>'+ex+'</td><td>'+(isActive?'active':'')+'</td></tr>');
      });
    });
  });
  byId('mechBody').innerHTML=rows.length?rows.join(''):'<tr><td colspan="7" class="muted">No mechanism-tagged trades yet — bots are exploring mechanisms</td></tr>';
}
function renderPending(po){
  const rows=(po||[]).map(o=>{
    const t=String(o.type||'');
    const side=t.includes('buy')?'<span class="pos">'+esc(t)+'</span>':(t.includes('sell')?'<span class="neg">'+esc(t)+'</span>':esc(t||'pending'));
    const status=o.expired?'<span class="neg">stale</span>':'<span class="muted">pending</span>';
    const age=(o.age_seconds!=null?o.age_seconds:0);
    const ageCell=age>=3600?Math.floor(age/3600)+'h'+Math.floor((age%3600)/60)+'m':age+'s';
    return '<tr><td>'+esc(o.ticket)+'</td><td>'+side+'</td><td>'+n4(o.price)+'</td><td>'+(o.sl!=null?n4(o.sl):'&ndash;')+'</td><td>'+(o.tp!=null?n4(o.tp):'&ndash;')+'</td><td>'+esc(o.style||'')+'</td><td>'+ageCell+'</td><td>'+status+'</td><td><button data-act="edit" data-ticket="'+esc(o.ticket)+'" data-price="'+Number(o.price||0)+'" style="padding:2px 6px">Edit</button> <button data-act="cancel" data-ticket="'+esc(o.ticket)+'" style="padding:2px 6px">Cancel</button></td></tr>';
  }).join('');
  byId('pendingBody').innerHTML=rows||'<tr><td colspan="9" class="muted">no pending limit orders</td></tr>';
}
async function modifyPending(ticket,currentPrice){
  const p=prompt('New limit price for order '+ticket,currentPrice);
  if(p==null)return;
  const price=Number(p);
  if(!(price>0)){setConn('err','invalid price');return;}
  try{
    const r=await fetch('/api/pending-orders/'+ticket+'/modify',{method:'POST',headers:{'X-API-Key':key.value,'Content-Type':'application/json'},body:JSON.stringify({price:price})});
    if(!r.ok){setConn('err','modify failed: HTTP '+r.status+' (needs control-key)');return;}
    const j=await r.json();
    setConn(j.success?'ok':'err',j.success?('limit order '+ticket+' modified'):('modify failed'));
  }catch(e){setConn('err','modify error '+e.message);}
  refresh();
}
async function cancelPending(ticket){
  try{
    const r=await fetch('/api/pending-orders/'+ticket+'/cancel',{method:'POST',headers:{'X-API-Key':key.value,'Content-Type':'application/json'},body:'{}'});
    if(!r.ok){setConn('err','cancel failed: HTTP '+r.status+' (needs control-key)');return;}
    const j=await r.json();
    setConn(j.success?'ok':'err',j.success?('limit order '+ticket+' cancelled'):('cancel failed'));
  }catch(e){setConn('err','cancel error '+e.message);}
  refresh();
}
function renderWeights(ws){
  const rows=[];
  Object.keys(ws||{}).forEach(bot=>{
    Object.keys(ws[bot]||{}).forEach(strat=>{
      const d=ws[bot][strat]||{};
      const wr=d.win_rate!=null?Math.round(d.win_rate*100)+'%':'–';
      const pf=d.profit_factor!=null?d.profit_factor:'–';
      const ex=d.expectancy!=null?d.expectancy:'–';
      const w=d.weight!=null?Math.round(d.weight*100)+'%':'–';
      rows.push('<tr><td>'+esc(bot)+'</td><td>'+esc(strat)+'</td><td>'+(d.trades||0)+'</td><td>'+wr+'</td><td>'+pf+'</td><td>'+ex+'</td><td>'+w+'</td></tr>');
    });
  });
  byId('weightsBody').innerHTML = rows.length ? rows.join('') : '<tr><td colspan="7" class="muted">No closed trades yet — all weights neutral (50%)</td></tr>';
}
function renderBots(bots){
  if(!bots||!bots.length){byId('botsBody').innerHTML='<div class="muted">No bots loaded</div>';return;}
  byId('botsBody').innerHTML=bots.map(b=>{
    const p=b.planning||{};
    const ms=p.market_state||{};
    const status=b.enabled?pill('ON','green'):pill('OFF','muted');
    const decision=p.decision||'idle';
    const tone={filled:'green',executing:'amber',limit_placed:'violet',risk_rejected:'red',rejected:'red',market_closed:'amber',spread_too_wide:'amber',no_signal:'muted',waiting_for_signal:'muted',style_limit:'muted',entry_cooldown:'amber',counter_cooldown:'amber',error:'red'}[decision]||'muted';
    const metrics=[];
    if(ms.price!=null)metrics.push('price '+n2(ms.price));
    if(ms.spread!=null)metrics.push('spread '+esc(ms.spread));
    if(ms.regime)metrics.push('regime '+esc(ms.regime)+(ms.regime_confidence!=null?(' ('+Math.round(Number(ms.regime_confidence)*100)+'%)'):''));
    metrics.push('trend '+esc(ms.trend||'–'));
    if(ms.volatility_regime)metrics.push('vol '+esc(ms.volatility_regime));
    if(ms.session)metrics.push('session '+esc(ms.session));
    const thinking=(p.thinking||[]).map(t=>'<li>'+esc(t)+'</li>').join('');
    const waiting=esc(p.waiting_for||p.intent||'—');
    return '<div style="padding:10px 0;border-bottom:1px solid var(--border)">'
      +'<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap"><b style="text-transform:capitalize">'+esc(b.style)+'</b> '+status+' <span class="muted">'+esc(b.symbol||'')+'</span> <span class="muted">mode '+esc(p.mode||'adaptive')+'</span> '+pill(decision,tone)+'</div>'
      +'<div class="muted" style="font-size:11px;margin:4px 0">'+esc(metrics.join(' · '))+'</div>'
      +'<div style="margin:2px 0 4px"><span class="muted">waiting for:</span> '+waiting+'</div>'
      +'<ul style="margin:0 0 0 16px;padding:0;font-size:12px;color:var(--muted)">'+(thinking||'<li>–</li>')+'</ul>'
      +'</div>';
  }).join('');
}
function renderRisk(rk){
  if(!rk||rk.approved==null||!Object.keys(rk).length){byId('risk').innerHTML='<span class="muted">awaiting signal</span>';return;}
  byId('risk').innerHTML=kv([
    ['Approved',rk.approved?pill('YES','green'):pill('NO','red')],
    ['Volume',n4(rk.approved_volume)],
    ['Risk %',(rk.risk_percent??0)+'%'],
    ['Risk dist',rk.risk_distance!=null?n2(rk.risk_distance):'–'],
    ['Regime',rk.volatility_regime||'–'],
    ['Reward:Risk',rk.reward_risk!=null?rk.reward_risk:'–'],
  ])+((rk.rejection_reason)?`<div style="margin-top:8px;color:var(--red);font-size:12px">${esc(rk.rejection_reason)}</div>`:'');
}
function renderMonitoring(mo){
  if(!mo){byId('monitoring').innerHTML='<span class="muted">–</span>';return;}
  const alerts=(mo.alerts||[]).slice(-4).map(a=>`<div style="padding:4px 0;border-bottom:1px solid var(--border)">${pill(a.level||'info',a.level==='critical'?'red':a.level==='warning'?'amber':'green')} ${esc(a.message||'')}</div>`).join('')||'<span class="muted">none</span>';
  byId('monitoring').innerHTML=kv([['Healthy',mo.healthy?pill('OK','green'):pill('ISSUES','red')],['Uptime',dur(mo.uptime_seconds||0)]])+`<div style="margin-top:8px;font-size:11px;color:var(--muted)">ALERTS</div>${alerts}`;
}
function renderRecon(rc){
  if(!rc||rc.resolved==null){byId('recon').innerHTML='<span class="muted">–</span>';return;}
  byId('recon').innerHTML=kv([['Resolved',rc.resolved?pill('YES','green'):pill('NO','red')]]);
}
function renderPositions(po){
  if(!po.length){byId('positionsBody').innerHTML='<tr><td colspan="11" class="muted">No open positions</td></tr>';return;}
  byId('positionsBody').innerHTML=po.map(p=>{
    const c=p.confidence!=null?Number(p.confidence):null;
    const d=p.confidence_decision||'';
    const lo=p.exit_low!=null?Number(p.exit_low):0.30;
    const hi=p.tp_high!=null?Number(p.tp_high):0.80;
    let confCell='<span class="muted">–</span>';
    if(c!=null){
      const cls=c>=0.7?'pos':c>=0.3?'':'neg';
      const bar=c>=0.7?'#2fd68f':c>=0.3?'#ffc14d':'#ff6b6b';
      let tag='';
      if(d==='exit_failed'){tag='<span class="neg" style="font-size:10px">retrying</span>';}
      else if(d==='exit_requested'){tag='<span class="muted" style="font-size:10px">closing</span>';}
      else if(c>=hi){tag='<span class="pos" style="font-size:10px">take profit</span>';}
      else if(c<=lo){tag='<span class="neg" style="font-size:10px">stop loss</span>';}
      confCell='<div style="min-width:76px;max-width:120px">'
        +'<div style="display:flex;justify-content:space-between;gap:6px;align-items:baseline"><span class="'+cls+'">'+Math.round(c*100)+'%</span>'+tag+'</div>'
        +'<div style="height:5px;background:var(--border);border-radius:3px;margin-top:4px;overflow:hidden"><div style="height:5px;width:'+Math.round(c*100)+'%;background:'+bar+';border-radius:3px"></div></div>'
        +'</div>';
    }
    const slCell=p.sl!=null?n2(p.sl):'<span class="muted">–</span>';
    const tpCell=p.tp!=null?n2(p.tp):'<span class="muted">–</span>';
    const fd=p.forecast_direction;
    const fp=p.forecast_probability!=null?Math.round(Number(p.forecast_probability)*100):null;
    let fcCell='<span class="muted">–</span>';
    if(fd){
      const arrow=fd==='up'?'&#9650; up':fd==='down'?'&#9660; down':'&#9632; flat';
      const fc=fd==='up'?'pos':fd==='down'?'neg':'muted';
      fcCell='<span class="'+fc+'">'+arrow+'</span>'+(fp!=null?' <span class="muted" style="font-size:10px">'+fp+'%</span>':'');
    }
    return '<tr><td>'+esc(p.ticket)+'</td><td>'+(p.type===0?'<span class="pos">BUY</span>':p.type===1?'<span class="neg">SELL</span>':esc(p.type))+'</td><td>'+esc(p.symbol)+'</td><td>'+n4(p.volume)+'</td><td>'+n2(p.price_open)+'</td><td class="muted">'+slCell+'</td><td class="muted">'+tpCell+'</td><td class="'+sign(p.profit)+'">'+n2(p.profit)+'</td><td>'+confCell+'</td><td>'+fcCell+'</td><td title="'+esc(p.mgmt_reason||'')+'">'+esc(p.mgmt_action||'–')+'</td></tr>';
  }).join('');
}
function renderHistory(hi){
  if(!hi.length){byId('historyBody').innerHTML='<tr><td colspan="11" class="muted">No closed trades</td></tr>';return;}
  byId('historyBody').innerHTML=hi.slice(-100).reverse().map(h=>{
    const side=(h.direction==='buy'?'<span class="pos">BUY</span>':h.direction==='sell'?'<span class="neg">SELL</span>':esc(h.direction||''));
    const conf=h.entry_confidence!=null?Math.round(h.entry_confidence*100)+'%':'&ndash;';
    const closed=(h.exit_time||'').slice(11,19)||'&ndash;';
    const vol=h.volume!=null?n4(h.volume):'&ndash;';
    const ent=h.entry_price!=null?n2(h.entry_price):'&ndash;';
    const exi=h.exit_price!=null?n2(h.exit_price):'&ndash;';
    const sty=h.style?esc(h.style):'&ndash;';
    const rsn=h.exit_reason?esc(h.exit_reason):'&ndash;';
    return '<tr><td>'+esc(h.ticket)+'</td><td>'+esc(h.symbol)+'</td><td>'+side+'</td><td>'+vol+'</td><td>'+ent+'</td><td>'+exi+'</td><td class="'+sign(h.profit)+'">'+n2(h.profit)+'</td><td>'+sty+'</td><td>'+conf+'</td><td class="muted">'+rsn+'</td><td class="muted">'+closed+'</td></tr>';
  }).join('');
}
function renderTimeframes(tf){
  const e=Object.entries(tf||{});
  if(!e.length){byId('tf').innerHTML='<span class="muted">no data</span>';return;}
  byId('tf').innerHTML=e.map(([k,v])=>{const a=v.trend==='up'?'▲':v.trend==='down'?'▼':'■';const c=v.trend==='up'?'pos':v.trend==='down'?'neg':'muted';return `<div class="tf"><span class="tf-t">${esc(k)}</span><span class="tf-v ${c}">${a} ${n4(v.change_pct)}%</span><span class="muted">${n2(v.close)}</span></div>`;}).join('');
}
function renderExec(ex){
  if(!ex.length){byId('execBody').innerHTML='<tr><td colspan="7" class="muted">No executions yet</td></tr>';return;}
  byId('execBody').innerHTML=ex.slice(-50).reverse().map(x=>`<tr><td>${esc((x.timestamp||'').slice(11,19))}</td><td>${esc(x.strategy||'')}</td><td>${x.direction==='buy'?'<span class="pos">BUY</span>':x.direction==='sell'?'<span class="neg">SELL</span>':esc(x.direction||'')}</td><td>${pill(x.status||'',x.status==='filled'?'green':x.status==='rejected'?'red':'amber')}</td><td>${n4(x.filled_volume)}</td><td>${n2(x.avg_price)}</td><td class="muted">${esc(x.reason||'')}</td></tr>`).join('');
}
function renderLogs(lg){
  const rows=(lg||[]).slice(-40).reverse();
  if(!rows.length){byId('logsBody').innerHTML='<tr><td colspan="3" class="muted">No logs</td></tr>';return;}
  byId('logsBody').innerHTML=rows.map(l=>`<tr><td class="lvl lvl-${esc(l.level)}">${esc(l.level)}</td><td class="muted">${esc((l.timestamp||'').slice(11,19))}</td><td style="white-space:normal">${esc(l.message)}</td></tr>`).join('');
}
function renderPlanning(pl){
  const tone={filled:'green',executing:'amber',risk_rejected:'red',rejected:'red',no_signal:'muted',waiting_for_signal:'muted'}[pl.decision]||'muted';
  const el=byId('intent');el.className='intent '+tone;
  el.innerHTML=`${pill(pl.decision||'…',tone)}<span>${esc(pl.intent||'…')}</span>`;
}
function loadSavedAccounts(){
  const sel=byId('savedAccounts');
  const accounts=LS.get('agt_accounts',[]);
  sel.innerHTML='<option value="">— none —</option>';
  accounts.forEach((a,i)=>{
    const o=document.createElement('option');
    o.value=String(i);
    o.textContent=(a.login||'?')+' @ '+(a.server||'?');
    sel.appendChild(o);
  });
}
let SYMBOLS=[],symItems=[],symActive=-1;
async function loadSymbols(){
  try{SYMBOLS=await get('/api/symbols');}catch(e){SYMBOLS=[];}
  renderSymbols();
}
function renderSymbols(){
  const list=byId('symbolList');
  const q=byId('symbolInput').value.trim().toLowerCase();
  const filtered=q?SYMBOLS.filter(s=>s.symbol.toLowerCase().includes(q)||(s.description||'').toLowerCase().includes(q)):SYMBOLS;
  symItems=[];symActive=-1;
  if(!filtered.length){
    list.innerHTML='<div class="combo-empty">'+ (q?'no matches':'loading symbols…') +'</div>';
    return;
  }
  const groups={};
  filtered.forEach(s=>{const g=s.path||'Other';(groups[g]=groups[g]||[]).push(s);});
  const paths=Object.keys(groups).sort();
  let html='';
  paths.forEach(g=>{
    html+='<div class="combo-group">'+esc(g)+'</div>';
    groups[g].forEach(s=>{
      html+='<div class="combo-opt" data-sym="'+esc(s.symbol)+'">'+esc(s.symbol)+(s.description?'<small>'+esc(s.description)+'</small>':'')+'</div>';
    });
  });
  list.innerHTML=html;
  list.querySelectorAll('.combo-opt').forEach(el=>{
    symItems.push(el);
    el.addEventListener('mousedown',e=>{e.preventDefault();byId('symbolInput').value=el.dataset.sym;hideSymbols();});
    el.addEventListener('mouseenter',()=>setActive(symItems.indexOf(el)));
  });
}
function setActive(i){
  symItems.forEach(el=>el.classList.remove('active'));
  if(i<0){symActive=-1;return;}
  if(i>=symItems.length)i=symItems.length-1;
  symActive=i;
  if(symItems[i]){symItems[i].classList.add('active');symItems[i].scrollIntoView({block:'nearest'});}
}
function showSymbols(){byId('symbolList').classList.remove('hidden');}
function hideSymbols(){byId('symbolList').classList.add('hidden');}
function saveAccountProfile(p){
  if(!p.login){return;}
  let accounts=LS.get('agt_accounts',[]);
  const k=String(p.login)+'|'+(p.server||'');
  accounts=accounts.filter(a=>(String(a.login)+'|'+(a.server||''))!==k);
  accounts.push({login:String(p.login),server:p.server||'',path:p.path||''});
  LS.set('agt_accounts',accounts.slice(-10));
}
function loadTradingSettings(){
  get('/api/settings').then(s=>{
    byId('symbolInput').value=s.symbol||'XAUUSD';
    byId('symbolsInput').value=(Array.isArray(s.symbols)?s.symbols.join(', '):'');
    byId('accountLogin').value=s.account_login||'';
    byId('accountServer').value=s.account_server||'';
    byId('accountPath').value=s.account_path||'';
    byId('accountCurrent').textContent='current: '+((s.account_login)||'?')+' @ '+((s.account_server)||'?');
    const bots=s.bots||{};
    ['Buy','Sell'].forEach(k=>{
      const b=bots[k.toLowerCase()]||{};
      byId('bot'+k+'Enabled').checked=!!(b.enabled!==false);
      byId('bot'+k+'TradingStyle').value=(b.trading_style||'intraday');
      byId('bot'+k+'Max').value=(b.max_orders!=null?b.max_orders:2);
      byId('bot'+k+'EntryCooldown').value=(b.entry_cooldown_seconds!=null?b.entry_cooldown_seconds:5);
      byId('bot'+k+'Mgmt').checked=!!(b.trade_management_enabled!==false);
      byId('bot'+k+'Breakeven').value=(b.breakeven_points!=null?b.breakeven_points:1.5);
      byId('bot'+k+'TrailStart').value=(b.trailing_start_points!=null?b.trailing_start_points:2.5);
      byId('bot'+k+'TrailDist').value=(b.trailing_distance!=null?b.trailing_distance:1.5);
      byId('bot'+k+'LimitOrders').checked=!!b.limit_orders_enabled;
      byId('bot'+k+'LimitOffset').value=(b.limit_order_offset!=null?b.limit_order_offset:1.0);
      byId('bot'+k+'ConfMech').value=b.confidence_mechanism||'balanced';
      byId('bot'+k+'ForeMech').value=b.forecast_mechanism||'balanced';
      byId('bot'+k+'AutoOpt').checked=b.auto_optimize_mechanisms!==false;
      byId('bot'+k+'LimitTimeout').value=(b.limit_order_timeout_seconds!=null?b.limit_order_timeout_seconds:900);
      byId('bot'+k+'CancelStale').checked=b.limit_order_cancel_stale!==false;
      byId('bot'+k+'Mode').value=b.strategy_mode||'adaptive';
      byId('bot'+k+'CounterMaxLoss').value=(b.counter_max_consecutive_losses!=null?b.counter_max_consecutive_losses:3);
      byId('bot'+k+'CounterCooldown').value=(b.counter_cooldown_seconds!=null?b.counter_cooldown_seconds:3600);
      byId('bot'+k+'CounterZ').value=(b.counter_z_score!=null?b.counter_z_score:2.0);
      byId('bot'+k+'CounterRsiLow').value=(b.counter_rsi_oversold!=null?b.counter_rsi_oversold:30);
      byId('bot'+k+'CounterRsiHigh').value=(b.counter_rsi_overbought!=null?b.counter_rsi_overbought:70);
      byId('bot'+k+'CounterAdx').value=(b.counter_adx_veto!=null?b.counter_adx_veto:20);
      byId('bot'+k+'MinConf').value=(b.min_confidence!=null?b.min_confidence:0.5);
      byId('bot'+k+'MinAlign').value=(b.min_trend_alignment!=null?b.min_trend_alignment:0.55);
      byId('bot'+k+'SkipUncertain').checked=b.skip_uncertain_regime!==false;
      byId('bot'+k+'CounterFallback').checked=b.counter_fallback_adaptive!==false;
    });
    const rp=s.risk_params||{};
    byId('riskPerTrade').value=(rp.risk_per_trade_pct!=null?rp.risk_per_trade_pct:0.25);
    byId('riskRR').value=(rp.reward_risk_ratio!=null?rp.reward_risk_ratio:1.5);
    byId('riskMaxAgg').value=(rp.max_aggregate_risk_pct!=null?rp.max_aggregate_risk_pct:0.75);
    byId('riskSlippage').value=(rp.slippage_points!=null?rp.slippage_points:1.0);
    byId('riskCommission').value=(rp.commission_per_lot!=null?rp.commission_per_lot:7.0);
    byId('riskLowMult').value=(rp.low_vol_mult!=null?rp.low_vol_mult:0.75);
    byId('riskHighMult').value=(rp.high_vol_mult!=null?rp.high_vol_mult:1.35);
    const x=s.xau_trend_settings||{};
    byId('xauEnabled').checked=!!x.enabled;
    byId('xauSymbol').value=x.symbol||'XAUUSD';
    byId('xauTrendTf').value=x.trend_timeframe||'M1';
    byId('xauVolume').value=(x.volume!=null?x.volume:0.01);
    byId('xauBuffer').value=(x.entry_buffer_atr!=null?x.entry_buffer_atr:0.50);
    byId('xauReprice').value=(x.reprice_step_atr!=null?x.reprice_step_atr:0.10);
    byId('xauStop').value=(x.stop_atr!=null?x.stop_atr:1.00);
    byId('xauTrailStart').value=(x.trail_start_atr!=null?x.trail_start_atr:0.0);
    byId('xauTrailLock').value=(x.trail_lock_atr!=null?x.trail_lock_atr:0.05);
    byId('xauTrailDist').value=(x.trail_distance_atr!=null?x.trail_distance_atr:0.20);
    byId('xauSpread').value=(x.max_spread_atr!=null?x.max_spread_atr:0.35);
    byId('xauCancelOpposite').checked=x.cancel_opposite_on_fill!==false;
    byId('xauSingleSide').checked=x.single_side_trail!==false;
  }).catch(()=>{});
}
async function saveTradingSettings(){
  const body={
    symbol:byId('symbolInput').value,
    symbols:byId('symbolsInput').value.split(',').map(x=>x.trim()).filter(Boolean),
    bots:Object.fromEntries(['Buy','Sell'].map(k=>[k.toLowerCase(),{
      enabled:byId('bot'+k+'Enabled').checked,
      trading_style:byId('bot'+k+'TradingStyle').value,
      max_orders:Number(byId('bot'+k+'Max').value)||0,
      entry_cooldown_seconds:(Number(byId('bot'+k+'EntryCooldown').value)||0),
      trade_management_enabled:byId('bot'+k+'Mgmt').checked,
      breakeven_points:Number(byId('bot'+k+'Breakeven').value)||0,
      trailing_start_points:Number(byId('bot'+k+'TrailStart').value)||0,
      trailing_distance:Number(byId('bot'+k+'TrailDist').value)||0,
      limit_orders_enabled:byId('bot'+k+'LimitOrders').checked,
      limit_order_offset:Number(byId('bot'+k+'LimitOffset').value)||0,
      confidence_mechanism:byId('bot'+k+'ConfMech').value,
      forecast_mechanism:byId('bot'+k+'ForeMech').value,
      auto_optimize_mechanisms:byId('bot'+k+'AutoOpt').checked,
      limit_order_timeout_seconds:Number(byId('bot'+k+'LimitTimeout').value)||0,
      limit_order_cancel_stale:byId('bot'+k+'CancelStale').checked,
      strategy_mode:byId('bot'+k+'Mode').value,
      counter_max_consecutive_losses:Number(byId('bot'+k+'CounterMaxLoss').value)||3,
      counter_cooldown_seconds:Number(byId('bot'+k+'CounterCooldown').value)||3600,
      counter_z_score:Number(byId('bot'+k+'CounterZ').value)||2,
      counter_rsi_oversold:Number(byId('bot'+k+'CounterRsiLow').value)||30,
      counter_rsi_overbought:Number(byId('bot'+k+'CounterRsiHigh').value)||70,
      counter_adx_veto:Number(byId('bot'+k+'CounterAdx').value)||20,
      min_confidence:Number(byId('bot'+k+'MinConf').value),
      min_trend_alignment:Number(byId('bot'+k+'MinAlign').value),
      skip_uncertain_regime:byId('bot'+k+'SkipUncertain').checked,
      counter_fallback_adaptive:byId('bot'+k+'CounterFallback').checked,
    }])),
    xau_trend:{
      enabled:byId('xauEnabled').checked,
      symbol:byId('xauSymbol').value||'XAUUSD',
      trend_timeframe:byId('xauTrendTf').value,
      volume:Number(byId('xauVolume').value)||0.01,
      entry_buffer_atr:Number(byId('xauBuffer').value)||0.50,
      reprice_step_atr:Number(byId('xauReprice').value)||0.10,
      stop_atr:Number(byId('xauStop').value)||1.00,
      trail_start_atr:Number(byId('xauTrailStart').value)||0,
      trail_lock_atr:Number(byId('xauTrailLock').value)||0,
      trail_distance_atr:Number(byId('xauTrailDist').value)||0.20,
      max_spread_atr:Number(byId('xauSpread').value)||0.35,
      cancel_opposite_on_fill:byId('xauCancelOpposite').checked,
      single_side_trail:byId('xauSingleSide').checked,
    },
    account_login:byId('accountLogin').value?Number(byId('accountLogin').value):undefined,
    account_password:byId('accountPassword').value||undefined,
    account_server:byId('accountServer').value||undefined,
    account_path:byId('accountPath').value||undefined,
    risk_params:{
      risk_per_trade_pct:Number(byId('riskPerTrade').value)||0.25,
      reward_risk_ratio:Number(byId('riskRR').value)||1.5,
      max_aggregate_risk_pct:Number(byId('riskMaxAgg').value)||0.75,
      slippage_points:Number(byId('riskSlippage').value)||0,
      commission_per_lot:Number(byId('riskCommission').value)||0,
      low_vol_mult:Number(byId('riskLowMult').value)||0.75,
      high_vol_mult:Number(byId('riskHighMult').value)||1.35,
    },
  };
  const r=await fetch('/api/settings',{method:'POST',headers:{'X-API-Key':key.value,'Content-Type':'application/json'},body:JSON.stringify(body)});
  if(!r.ok){setConn('err','save failed: HTTP '+r.status+' (needs control-key)');return;}
  loadTradingSettings();
  saveAccountProfile({login:byId('accountLogin').value,server:byId('accountServer').value,path:byId('accountPath').value});
  loadSavedAccounts();
  setConn('ok','trading settings saved');
}
async function refresh(){
  if(!key.value){setConn('','enter API key');return;}
  try{
    const [s,a,m,st,rk,mo,rc,po,hi,bs]=await Promise.all(
      ['/api/status','/api/account','/api/market','/api/strategy','/api/risk','/api/monitoring','/api/reconciliation','/api/positions','/api/trade-history','/api/bots'].map(get));
    const [pl,eq,tf,ex,lg,wts,mch,pnd,mkts,xa]=await Promise.all(
      ['/api/planning','/api/equity','/api/timeframe-context','/api/execution-history','/api/logs','/api/strategy-weights','/api/mechanisms','/api/pending-orders','/api/markets','/api/xau-trend'].map(get));
    renderStatus(s);renderAccount(a);renderMarket(m);renderStrategy(st);renderRisk(rk);
    renderMonitoring(mo);renderRecon(rc);renderPositions(po);renderHistory(hi);renderPlanning(pl);renderBots(bs);
    byId('equityChart').innerHTML=chart(eq.series.map(p=>p.equity),'#2fd68f');
    byId('ddChart').innerHTML=chart(eq.drawdown.map(p=>p.drawdown),'#ff6b6b');
    renderTimeframes(tf);renderExec(ex);renderLogs(lg);renderWeights(wts);renderMechanisms(mch);renderPending(pnd);renderMarkets(mkts);renderXau(xa);
    setConn('ok','live · '+new Date().toLocaleTimeString());
    byId('updated').textContent='updated '+new Date().toLocaleTimeString();
  }catch(e){setConn('err','error '+e.message);}
}

byId('themeBtn').onclick=()=>{settings.theme=settings.theme==='dark'?'light':'dark';save();applyTheme();};
byId('settingsBtn').onclick=()=>{byId('modal').classList.remove('hidden');loadTradingSettings();loadSymbols();};
byId('saveTradingBtn').onclick=saveTradingSettings;
byId('connectAccountBtn').onclick=async()=>{await saveTradingSettings();byId('accountPassword').value='';loadTradingSettings();};
byId('savedAccounts').onchange=(e)=>{const v=e.target.value;if(v===''){return;}const a=LS.get('agt_accounts',[])[Number(v)];if(a){byId('accountLogin').value=a.login||'';byId('accountServer').value=a.server||'';byId('accountPath').value=a.path||'';}};
byId('closeModal').onclick=()=>byId('modal').classList.add('hidden');
byId('modal').addEventListener('click',e=>{if(e.target===byId('modal'))byId('modal').classList.add('hidden');});
byId('symbolInput').addEventListener('focus',()=>{renderSymbols();showSymbols();});
byId('symbolInput').addEventListener('input',()=>{renderSymbols();showSymbols();});
byId('symbolInput').addEventListener('keydown',e=>{
  if(e.key==='ArrowDown'){e.preventDefault();setActive(symActive+1);}
  else if(e.key==='ArrowUp'){e.preventDefault();setActive(symActive-1);}
  else if(e.key==='Enter'){e.preventDefault();if(symActive>=0&&symItems[symActive]){byId('symbolInput').value=symItems[symActive].dataset.sym;hideSymbols();}}
  else if(e.key==='Escape'){hideSymbols();}
});
document.addEventListener('mousedown',e=>{if(!byId('symbolBox').contains(e.target))hideSymbols();});
byId('refreshSymbolsBtn').onclick=()=>{loadSymbols();byId('symbolInput').focus();};
byId('themeSelect').onchange=e=>{settings.theme=e.target.value;save();applyTheme();};
byId('intervalSelect').onchange=e=>{settings.interval=Number(e.target.value);save();applyInterval();};
byId('resetBtn').onclick=()=>{settings={theme:'dark',interval:5,hidden:[]};save();applyTheme();applyInterval();applyHidden();};

byId('pendingBody').addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;const t=b.getAttribute('data-ticket');const act=b.getAttribute('data-act');if(act==='edit'){modifyPending(t,Number(b.getAttribute('data-price')||0));}else if(act==='cancel'){cancelPending(t);}});
initSettingTips();applyTheme();applyInterval();applyHidden();buildToggles();loadSavedAccounts();loadTradingSettings();refresh();
</script>
</body></html>"""
