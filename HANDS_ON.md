# Adaptive Gold Trader — Hands-On / Handover Guide

Version 1.0 · DEMO ONLY · XAU/USD · MetaTrader 5 · Python 3.12+

This document is the practical operating & handover guide: how the system is
structured, how to install and run it, how to test it, and — critically —
what is implemented versus what still requires a Windows VM with MetaTrader 5.

---

## 1. Project status at a glance

**Implemented and tested offline (no MT5 required):**
- Foundation: config, Pydantic models, structured logging + exception hierarchy, SQLite storage.
- Market data pipeline (mock provider), candle manager, timeframe manager, data validator.
- Technical analysis: indicators + trend / volatility / market-structure / regime analyzers.
- Four strategies (Trend, Mean-Reversion, Breakout, Momentum) + registry.
- Adaptive layer: selector, evaluator, weight optimizer, conflict resolver, manager.
- Risk: filters, position sizing, stops, exposure, margin, circuit breaker, RiskManager.
- Execution: order builder, paper executor, execution engine, position manager, reconciler.
- Backtesting: historical data manager, simulated broker, engine (lookahead-safe), performance analyzer, walk-forward.
- API + monitoring + operator controls + minimal web dashboard; runnable `main.py` (DB-backed).
- **pytest suite: 39 tests passing**, plus ruff & mypy clean on all authored packages.

**NOT yet implemented (requires Windows + MT5):**
- 1.7 MT5 broker adapter (`BaseBroker`/`MT5Adapter`), 1.8 `SymbolManager`, 7.4 MT5 demo executor.
- 6.1 broker trading-hours validation.
- 10.2–10.5 integration / safety / continuous-DEMO / release validation.
- There is **no live trading loop** yet (no code drives market→strategy→risk→execution continuously).

> Passing tests does **not** prove a trading edge. Profitability must be shown
> with real historical data (walk-forward, out-of-sample) before any trust.

---

## 2. Architecture & data flow

Modules live under `app/` and are intentionally decoupled:

- `app/core/` — `models.py` (domain types), `config.py` (settings/loader),
  `logging.py` (JSON structured logging, rotation, critical notifier),
  `exceptions.py` (AppError hierarchy), `main.py` (app entry point).
- `app/market/` — `gold_data_provider.py` (mock/live data), `candle_manager.py`,
  `timeframe_manager.py`, `data_validator.py`.
- `app/analysis/` — `indicator_engine.py` (EMA/SMA/RSI/MACD/BB/ATR/ADX),
  `trend_analyzer.py`, `volatility_analyzer.py`,
  `market_structure_analyzer.py`, `regime_detector.py`.
- `app/strategies/` — `strategy_base.py` + four strategies + `strategy_registry.py`.
- `app/adaptive/` — `strategy_selector.py`, `strategy_evaluator.py`,
  `weight_optimizer.py`, `conflict_resolver.py`, `strategy_manager.py`.
- `app/risk/` — `filters.py`, `position_sizing.py`, `stop_manager.py`,
  `exposure_manager.py`, `margin_manager.py`, `circuit_breaker.py`, `risk_manager.py`.
- `app/execution/` — `types.py`, `order_builder.py`, `paper_executor.py`,
  `execution_engine.py`, `position_manager.py`, `trade_reconciler.py`.
- `app/backtesting/` — `historical_data_manager.py`, `simulated_broker.py`,
  `backtest_engine.py`, `performance_analyzer.py`, `walk_forward.py`.
- `app/storage/` — `database.py`, `models.py` (ORM), `repository.py`.
- `app/api/` — `schemas.py`, `state.py`, `dashboard.py`, `routes.py`.
- `app/monitoring/` — `health_monitor.py`, `alert_manager.py`.

**Intended live loop (to be wired for MT5):**
market data → analysis (regime) → adaptive selection → strategy signal →
**risk gate** (positions sizing/stops/filters/exposure/margin/circuit breaker) →
**execution** (order builder → executor) → position manager → storage + state
→ dashboard/API. Broker state is always authoritative; reconcile on restart.

---

## 3. Repository layout

```
adaptive_gold_trader/
├── app/…                # all application modules (see above)
├── tests/               # pytest suite (+ _helpers.py, conftest.py)
├── scripts/             # smoke_phase3 / smoke_risk / smoke_execution / smoke_backtest / smoke_api
├── data/                # SQLite DB (gitignored, auto-created)
├── pyproject.toml       # deps + ruff/mypy/pytest config
├── .env.example         # environment template (copy to .env)
├── .gitignore
├── DECISIONS.md         # DB decision + proposed strategy rules
├── HANDS_ON.md          # this document
├── todolist.md          # single source of truth for task status
└── README.md
```

---

## 4. Installation

### 4.1 Linux / macOS (development, no MT5)
```bash
git clone git@github.com:TagiaHuy/adaptive_gold_trader.git
cd adaptive_gold_trader
python3.12 -m venv .venv && source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[test,lint,type]"     # core deps + test/lint/type
# (The MetaTrader5 package is NOT available on Linux.)
```

### 4.2 Windows VM (required for MT5)
The `MetaTrader5` package is **Windows-only** and talks to a **locally running**
terminal — so run the whole app inside the Windows VM.
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install python-dotenv pydantic pydantic-settings pandas numpy sqlalchemy alembic anyio structlog fastapi "uvicorn[standard]" httpx
pip install MetaTrader5            # matches your terminal build
python -c "import MetaTrader5 as mt5; print(mt5.__version__)"
```

---

## 5. Configuration (`.env`)

```bash
cp .env.example .env      # then edit
```
Key values (keep DEMO only):
```ini
MT5_LOGIN=12345678
MT5_PASSWORD=your_demo_password
MT5_SERVER=YourBroker-Demo
MT5_PATH=C:\Program Files\MetaTrader 5\terminal64.exe   # Windows VM
MT5_TIMEOUT=60000
MT5_DEMO_MODE=true
MARKET_SYMBOL=XAUUSD
```
DEMO risk profile defaults (see `DECISIONS.md`): risk/trade 0.25%, daily loss
limit 1.0%, max drawdown 5.0%, max open positions 2, max daily trades 10,
aggregate risk 0.75%, min reward/risk 1.5, margin reserve 30%, min confidence 0.65.

> `.env` is gitignored — **never commit credentials.** `main.py` currently uses
> the default SQLite DB `./data/adaptive_gold_trader.db` (auto-created).

---

## 6. Running the application

```bash
python -m app.core.main
```
This configures logging, initializes the SQLite DB, wires monitoring + operator
state, and serves the API/dashboard at **http://localhost:8000**.

Open the browser at `/` → enter an API key (`read-key` for read, `control-key`
for controls, by default) to view the dashboard.

**API endpoints** (require header `X-API-Key`):
`/api/status`, `/api/account`, `/api/market`, `/api/strategy`, `/api/positions`,
`/api/trade-history`, `/api/risk`, `/api/monitoring`, `/api/reconciliation`,
`/api/equity`, `/api/timeframe-context`, `/api/execution-history`, `/api/logs`,
`/api/control/state`.

**Operator controls** (require control key):
`POST /api/control/pause`, `/api/control/resume`, `/api/control/emergency-stop`,
`/api/control/reset-emergency`, `/api/control/mode` (live is rejected → 400).

---

## 7. Testing & quality gates

```bash
# Full suite (coverage gate/warnings overridden for a clean run):
pytest -q --no-cov -o filterwarnings=default tests

# Lint + types:
ruff check app/ tests/
mypy app/core app/analysis app/adaptive app/risk app/execution app/backtesting app/storage app/api
```
Smoke scripts (run with the project on `PYTHONPATH`):
```bash
PYTHONPATH=$PWD python scripts/smoke_phase3.py
PYTHONPATH=$PWD python scripts/smoke_risk.py
PYTHONPATH=$PWD python scripts/smoke_execution.py
PYTHONPATH=$PWD python scripts/smoke_backtest.py
PYTHONPATH=$PWD python scripts/smoke_api.py
```
> Caveat: `pyproject.toml` sets `--cov-fail-under=80` and turns
> `DeprecationWarning` into an error (httpx/starlette trips it). For a plain
> `pytest`, either raise coverage or relax those two settings in addopts.

---

## 8. Common hands-on workflows

### 8.1 Add a new strategy
1. Create `app/strategies/my_strategy.py` subclassing `BaseStrategy`, implementing
   `apply_regime`, `apply_timeframe`, `generate_signal`, `calculate_stop_loss`,
   `calculate_take_profit`, `get_strategy_metadata`.
2. Return `None` when conditions are unsuitable (never force a signal).
3. Register it in `StrategyRegistry` (or rely on the selector's metadata map).
4. Document its rules in `DECISIONS.md` (proposed → approved).

### 8.2 Run a risk assessment (single trade)
```python
from datetime import datetime, UTC
from app.core.models import SymbolSpecification, TradeDirection
from app.risk.risk_manager import RiskManager
rm = RiskManager.default()
decision = rm.assess(
    symbol="XAUUSD", direction=TradeDirection.BUY, entry=2300.0,
    stop_loss=2295.0, take_profit=2310.0, equity=10000.0, spec=spec,
    spread_points=10.0, session="london", atr=0.5, now=datetime.now(UTC),
    news_events=[], existing_positions=[], free_margin=9000.0,
    strategy_name="TrendFollowingStrategy",
)
print(decision.approved, decision.approved_volume, decision.rejection_reason)
```

### 8.3 Backtest a signal function
`BacktestEngine.run(candles, signal_fn)` where `signal_fn(history) -> dict | None`
returns `{direction, volume, stop_loss, take_profit, regime?, session?}`.
Signals receive **only completed candles up to the current bar** (no lookahead).
Use `WalkForward.run(...)` for in-sample vs out-of-sample and
`parameter_sensitivity(...)` for grids. Costs (spread/commission/swap) are
applied by `SimulatedBroker`.

---

## 9. Windows VM + MT5 hands-on checklist

1. Windows 10/11 **64-bit** VM; install **Python 3.12 (64-bit)**.
2. Install **MetaTrader 5**, log into a **DEMO** account; note login/password/**server**.
3. In MT5 enable **Algo Trading** (toolbar) and
   **Tools → Options → Expert Advisors → Allow algorithmic trading**.
4. Keep the terminal running/logged in; allow it to download XAU/USD history.
5. Note the **exact gold symbol** (`XAUUSD`, `XAUUSD.a`, `GOLD`, …).
6. Clone repo + create venv + `pip install MetaTrader5` (see §4.2).
7. Fill `.env` (see §5). Keep `MT5_DEMO_MODE=true`.
8. **Verify the link** with `scripts/mt5_smoke.py`:
```python
import os
from dotenv import load_dotenv
load_dotenv()
import MetaTrader5 as mt5
ok = mt5.initialize(path=os.getenv("MT5_PATH"), login=int(os.getenv("MT5_LOGIN")),
                    password=os.getenv("MT5_PASSWORD"), server=os.getenv("MT5_SERVER"),
                    timeout=int(os.getenv("MT5_TIMEOUT", "60000")))
print("initialize:", ok, mt5.last_error())
print("account:", mt5.account_info())
print("symbol:", mt5.symbol_info(os.getenv("MARKET_SYMBOL", "XAUUSD")))
print("rates:", mt5.copy_rates_from_pos(os.getenv("MARKET_SYMBOL","XAUUSD"),
                                        mt5.TIMEFRAME_M1, 0, 5))
mt5.shutdown()
```
Expected: `initialize: True`, valid account, non-`None` symbol_info, 5 rates.

---

## 10. What still must be built for live DEMO trading
- **1.7 MT5 broker adapter** (`BaseBroker` + `MT5Adapter`: init/auth/reconnect/
  shutdown/terminal+account info).
- **1.8 `SymbolManager`** (resolve symbol + suffix; read digits/point/tick/tick_value/
  contract/min/max/step/stop/freeze/currencies).
- **7.4 MT5 demo executor** (`order_send`, verify fill volume/price, verify SL/TP,
  read resulting position).
- **Engine loop** wiring market → regime → adaptive → strategy → risk → execution →
  position manager → state/storage (this is what makes the dashboard live).
- **6.1** broker trading-hours validation.
- **10.2–10.5** integration/safety/continuous-DEMO/release validation.

The MT5 package must be **lazy-imported** so Linux tests/CI still pass.

---

## 11. Operational safety
- **DEMO only**; live mode is disabled by design (API returns 400 for `live`).
- Never commit `.env`; keep demo credentials on the VM only.
- Circuit breaker blocks entries on daily-loss/drawdown/daily-trades limits; reset
  requires authorization.
- Broker state is authoritative — reconcile (`/api/reconciliation`) before trusting
  internal state, especially after restart.
- Keep VM clock accurate (NTP) and snapshot the VM before enabling trading.

---

## 12. Troubleshooting

| Symptom | Fix |
|---|---|
| `pip install -e ".[…]"` metadata error | Install core deps directly (§4.2) — repo has an odd `dev` extra. |
| `ModuleNotFoundError: MetaTrader5` on Linux | Expected — MT5 is Windows-only; run on the VM. |
| `initialize: False` | Wrong path/login/server, terminal not running/logged in, Algo Trading off; check `mt5.last_error()`. |
| `symbol_info(...) is None` | Wrong symbol name/suffix — use the broker’s exact name. |
| `pytest` fails on coverage/warnings | Run `pytest --no-cov -o filterwarnings=default tests` or relax addopts. |
| Dashboard shows “error 401” | Enter a valid API key (`read-key`). |
| DB file missing dir error | `data/` is auto-created by `Database`; ensure write permission. |

---

## 13. Day-1 quickstart
```bash
git clone git@github.com:TagiaHuy/adaptive_gold_trader.git && cd adaptive_gold_trader
python3.12 -m venv .venv && source .venv/bin/activate     # Windows: .\.venv\Scripts\Activate.ps1
pip install python-dotenv pydantic pydantic-settings pandas numpy sqlalchemy alembic anyio structlog fastapi "uvicorn[standard]" httpx pytest pytest-cov ruff mypy
cp .env.example .env                                       # edit (DEMO creds on VM)
pytest -q --no-cov -o filterwarnings=default tests         # expect: 39 passed
python -m app.core.main                                     # http://localhost:8000
```
Then, on the Windows VM: install `MetaTrader5`, fill `.env`, run `scripts/mt5_smoke.py`,
and confirm `/api/monitoring` shows `broker_connected: true` once the adapter exists.

---

*Reference: `todolist.md` (task status), `DECISIONS.md` (design rules and
proposed strategy logic). This system is DEMO-only; passing tests does not
establish a durable trading edge.*

