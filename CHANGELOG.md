# Changelog

All notable changes to the Adaptive Gold Trader are documented here.

## [Unreleased] — VTMarkets demo + direction bots + self-optimizing strategies

### Fixed
- **`IndicatorEngine.bollinger_bands` shape bug**: the rolling standard-deviation
  array was shorter than the SMA array, so `upper`/`lower` always raised a
  `shapes (N,) (N-period+1,)` broadcast error — crashing `MeanReversionStrategy`
  on every signal (spamming the log) and silently disabling it. The std array is
  now NaN-padded to the full input length. Also restored `MeanReversionStrategy`
  thresholds to their intended values (RSI 30/70, ADX 25) after the "loosened
  for testing" overrides.
- **Dashboard blank / dead after entering the API key**: the pending-order
  `Edit`/`Cancel` buttons embedded `\'` escapes that Python consumed inside the
  triple-quoted HTML string, producing invalid JavaScript that stopped the
  entire page from running (so nothing rendered regardless of the key).
  Replaced them with `data-*` attributes + a delegated click handler (no
  escaping), defaulted the API-key box to the valid `read-key`, and made
  typing / Enter trigger an immediate refresh.
- **Trade History blank columns**: positions opened via limit orders (or
  externally) were tracked with thin metadata, so when they closed the record
  had no `entry_price` / `volume` / `entry_time` and the History table showed
  blanks or a misleading `0.00`. The engine now seeds those fields from the live
  position, and the History table renders `–` for genuinely-unknown values
  instead of zeros.
- **Open Positions "Forecast" / "Manage" columns blank**: the forecast and the
  management action were only computed inside the profit-protection path, which
  returned immediately when a bot's `trade_management_enabled` was off — and the
  action was written to a throwaway dict for positions the engine wasn't already
  tracking (e.g. restored after a restart or opened externally). Now every open
  position is seeded into tracking from the live broker data, the **forecast is
  computed for all positions regardless of management**, and the Manage column
  shows `off` when protection is disabled for the bot or the chosen action
  (`hold` / `breakeven` / `trail` / `lock` / `extend_tp` …) when it is enabled.
- **Sharper, more reliable confidence engine + automatic low-confidence exits**:
  confidence is now built from **R-normalised P&L** (`tanh`, so ±1R maps to ≈0.93
  / 0.07 instead of a near-flat line), **strength-weighted multi-timeframe trend**
  (sign × move size, each position using *its own symbol's* context),
  direction-aligned forecast and a spread penalty — then **EMA-smoothed** and
  gated by **confirmation streaks** (2 ticks), so a single noisy tick can't force
  an exit. The low gate widens for trades at/below −0.35R (cut the loss sooner)
  or above +0.25R (bank the profit sooner). When confidence collapses the trade
  is closed automatically — banking profit (`confidence_take_profit`) if in the
  money or cutting the loss (`confidence_stop_loss`) if not — and a
  **give-back guard** (`profit_giveback`) closes a ≥0.8R winner that retraces past
  half its peak. Failed closes retry with backoff, and the tracking record is kept
  until the broker confirms, so the exit is still journalled with its
  forecast/management context.
- **Counter mode sat idle during trends**: in `counter` mode the selector only
  offered `CounterTrendStrategy`, which is regime-gated to ranging/low-vol — so
  a trending market produced *no strategies → no signals* indefinitely. Counter
  mode now **falls back to the adaptive strategy suite** when the current regime
  has no counter setups, so the bot keeps trading (and still prefers counter
  setups whenever the regime allows them). Per-bot toggle `counter_fallback_adaptive`.
- **Pending Limit Orders "Age" stuck at 0s**: limit-order placement times were
  tracked in one shared map that every symbol's pass pruned against *its own*
  live orders, so in a multi-symbol universe each order was re-seen as "new"
  every tick and its age reset to 0. Tracking is now reconciled only for the
  owning symbol, the placement time is recorded the moment the broker accepts
  the order, and the times are persisted to `data/pending_times.json` so the
  age keeps counting across engine restarts.
- **Resting limit orders reported as filled**: a successful pending-order
  request returns MT5 `TRADE_RETCODE_DONE`, which the adapter mapped to
  `FILLED` — so the engine treated parked limit orders as live positions
  (skipping pending bookkeeping and logging bogus `trade closed … (holding)`
  records). `place_limit_order` now reports `OPEN` for accepted pending orders.
- **Open trades falsely "closed" every tick (multi-symbol)**: closed-trade
  detection ran inside the per-symbol loop with only that symbol's positions, so
  every other symbol's open trades were recorded as closed on each tick —
  spamming the log and polluting the trade journal/strategy stats. Detection now
  runs once per tick against the aggregated multi-symbol snapshot, and each trade
  record carries its own symbol.

### Changed
- **Direction bots replace per-style bots**: the bot model is now two
  independently configurable bots — **Buy bot** (long only) and **Sell bot**
  (short only) — instead of the scalping / intraday / swing bots. Each bot runs
  the full signal -> risk -> execute pipeline on its own timeframes but filters
  signals to its own side; orders are comment-tagged `buy_<regime>` /
  `sell_<regime>`. Settings load/save and the dashboard "Trading bots" section
  work per direction bot; legacy style keys in `data/trading_settings.json` are
  ignored on load.
- **Position attribution by side**: the engine attributes an open position to
  the owning bot from the order comment tag, falling back to the position type,
  so externally opened trades are still managed (confidence, adaptive SL/TP,
  forecast).

### Added
- **Settings help icons**: every setting in the Settings panel now shows a small
  **(i)** icon beside its label. Hover, focus or tap it for a short explanation
  plus an example (e.g. *Entry distance (ATR): 0.5 = half an ATR away*). Icons are
  added automatically from a single tip map, so new settings fall back to a
  generic note instead of breaking the layout. Tooltips are viewport-clamped and
  close on scroll, Escape or outside click.
- **Dedicated XAUUSD scalping stop bot (trailing Buy Stop / Sell Stop, SL-only)**:
  new `app/core/xau_trend_bot.py` with a Settings section and a dashboard card.
  It is a **scalping** straddle (M1 profile) that always keeps a **Buy Stop**
  above and a **Sell Stop** below the market and **continuously re-prices both
  as price moves** (ATR-based distance, `reprice_step_atr` threshold), so they
  trail the current price. Both orders carry a **stop-loss only (no
  take-profit)**. When one side fills the opposite pending order is cancelled
  and the trade is managed **SL-only**: the stop trails as soon as the trade is
  in profit (default trail start 0, lock floor `trail_lock_atr` keeps it beyond
  entry), ratchets only, and stays untouched in loss while respecting the
  broker's minimum stop distance. Rejected SL updates are reported
  (`trail_failed` + diagnostics) and retried, and an SL is only sent when the
  spread-adjusted profit allows a valid lock (spread + stop level + lock), so a
  tiny profit waits instead of firing an invalid stop. As soon as the position closes
  (SL hit) the bot immediately re-arms a fresh trailing pair. Placement
  refreshes the quote right before pricing (guarding against crossed/stale
  ticks) and logs `place_failed` reasons. Placement uses a **broker-safe
  minimum entry distance** (about a quarter ATR, or half the spread plus two
  stop levels) and retries once with a wider gap if the broker rejects, so a
  too-small Entry distance can no longer leave the bot with no resting stops.
  Placement is **all-or-nothing**: if only one side fills, that half is removed
  and the pair is retried with a wider gap (no orphan for the cleanup to
  cancel). A lone surviving stop is never deleted — the missing side is added so
  both stops are visible together again, and true duplicates are pruned to one
  per side. Position SL updates retry once (and step slightly outward) before
  reporting `trail_failed`.
  Resting stop re-pricing updates both
  sides in one pass, prioritises the side that drifted furthest, retries
  transient broker rejections and reports persistent failures
  (`reprice_errors` in status + a throttled log line). By default only the stop
  **behind** price trails (`single_side_trail`): price up -> the **Sell Stop**
  trails up, price down -> the **Buy Stop** trails down, while the opposite stop
  stays put as the breakout entry (never both re-priced in one tick). Turn the
  toggle off to trail both sides together. The engine also enforces
  a single running instance via a PID startup lock (`data/engine.lock`) and a
  port check, so two servers cannot fight over the same orders. Tunables
  (symbol, timeframe, volume,
  entry distance, stop, trail start/lock/distance, re-price step, spread guard,
  OCO toggle) live in `xau_trend` settings; live state is exposed at
  `GET /api/xau-trend`. Orders are tagged `xau_trend` and excluded from the
  generic confidence exits/position manager and the direction bots' order
  limits. Adds `MT5Adapter.place_stop_order()` (BUY_STOP / SELL_STOP, TP = 0).
- **Per-bot trading style (intraday / swing — no scalping)**: each direction bot
  now has a `trading_style` profile selected in Settings. **Intraday** analyses
  M5/M15/H1 with a shallower ATR pullback (0.30) and a tighter spread filter
  (0.75× stop); **swing** analyses M15/H1/H4 with a deeper pullback (0.50) and a
  looser spread filter (0.90× stop). The profile also drives the strategy
  selector (`INTRADAY` / `SWING`) and the candles/ATR used for management.
  Scalping is intentionally not offered; unknown values fall back to intraday.
- **Self-optimizing strategies from trade history**: each bot derives a
  performance weight per strategy from its own closed-trade journal (win rate
  and profit factor, shrunk toward neutral for small samples) and weights
  signal selection by it, so the strategies that have historically worked for a
  bot are preferred without abandoning exploration of weaker ones. Exposed via
  `GET /api/strategy-weights` and a new "Strategy Optimization" dashboard card
  (trades, win %, profit factor, expectancy and weight per bot/strategy).
  Legacy style-tagged journal records are migrated to their direction bot by
  trade direction.
- **Per-bot confidence & forecast mechanisms (self-tuning)**: each bot now
  chooses its own confidence mechanism (weighting entry / trend / profit /
  forecast into the live confidence score, with its own confidence exit
  thresholds) and its own price-forecast mechanism (weighting EMA / RSI / MACD /
  momentum, with its own direction threshold and ATR move multiplier). Options
  are `balanced` / `trend` / `momentum` / `forecast` for confidence and
  `balanced` / `trend` / `reversion` / `attack` for forecast, selectable per bot
  in Settings (plus an "Auto-optimize" toggle). The loop self-tunes the choice
  over time with an explore-then-exploit bandit over each bot's realised trades
  (win rate / expectancy per mechanism, switched only past a hysteresis margin).
  Exposed via `GET /api/mechanisms` and a "Per-Bot Mechanisms" dashboard card;
  each closed trade is now tagged with its active mechanisms + forecast score.
- **Adaptive trade & risk management**: a fully configurable framework for
  stops, sizing and risk:
  - **Adaptive SL/TP** (`app/risk/adaptive.py`): ATR-percentile volatility
    regime (Low / Normal / High) scales stop distance; stops anchor to swing
    highs/lows + support/resistance with a regime-scaled ATR buffer, and
    targets clear a configurable reward:risk ratio from the opposite structure
    (never below the ratio), so the target is structure/volatility driven.
  - **Dynamic position sizing** (`PositionSizer`): fixed-fractional risk —
    volume is derived **only** from the stop distance, so a wider SL yields a
    smaller position and the monetary risk stays at the configured % of equity.
    Spread, slippage and per-lot commission are folded into the worst-case loss
    estimate so realised loss at SL cannot exceed budget; the per-trade cap is
    enforced and risk never increases when the SL narrows.
  - **Full risk pipeline threading**: `RiskManager.assess` now accepts
    per-trade risk %, slippage, spread, commission and an R:R override flowing
    into sizing, margin and exposure checks (contract size, tick value,
    min/max lot, lot step, margin, max exposure all remain enforced).
  - **Configurable params** (`risk_params` in settings): risk %/trade, R:R,
    slippage, commission, low/high vol multipliers, editable in the dashboard
    "Risk management" settings; the Risk card shows risk distance, volatility
    regime and realised R:R.
  - **Backtesting & optimization** (`app/risk/backtest.py` +
    `scripts/backtest_optimize.py`): replays signals through the same adaptive
    planner/sizer offline and grid-searches risk params, reporting profit
    factor, max drawdown, win rate, expectancy and risk-adjusted return
    (`PerformanceAnalyzer` now also emits Sharpe-like ratio, P/L σ and
    return-on-max-drawdown), overall and per volatility regime.
- **Pending limit-order management**: placed limit orders are now tracked and
  can be edited or cancelled. `GET /api/pending-orders` returns a live,
  enriched snapshot (type, price, SL/TP, owner bot, age); `POST
  /api/pending-orders/{ticket}/modify` re-prices (and can change SL/TP/volume)
  and `POST /api/pending-orders/{ticket}/cancel` removes a pending order
  (both broker-aware via `TRADE_ACTION_MODIFY` / `TRADE_ACTION_REMOVE`). The
  engine also **evaluates unfilled orders** each tick: any order older than its
  bot's `limit_order_timeout_seconds` is auto-cancelled (when
  `limit_order_cancel_stale` is on), so stale entries that never fill are
  cleaned up instead of lingering. Exposed via a "Pending Limit Orders"
  dashboard card with Edit/Cancel actions.
- **Counter-trend bot mode**: each direction bot can now run in `trend`,
  `adaptive`, or **`counter`** mode (`strategy_mode` in settings, editable per
  bot in the dashboard). In counter mode the bot trades only the
  `CounterTrendStrategy` — fading overextended moves (RSI extreme + price
  z-score beyond the EMA + outer Bollinger band + a reversal-candle
  confirmation) — and only in ranging / low-volatility regimes (enforced by the
  strategy selector map, plus a hard **ADX trend veto** so it never fades a
  moving market). The engine's adaptive SL/TP then gives it a tight,
  structure-based stop and a mean-facing target. A per-bot **kill-switch** pauses
  counter mode for a cooldown after N consecutive losses
  (`counter_max_consecutive_losses`, `counter_cooldown_seconds`). The setup
  parameters (`counter_z_score`, `counter_rsi_oversold`/`_overbought`,
  `counter_adx_veto`) are tunable per bot in Settings and feed a per-bot
  `CounterTrendStrategy` instance at signal time.
- **Bot reasoning / "waiting for" transparency**: each bot's plan now carries a
  `market_state` (price, spread, regime + confidence, multi-timeframe trend,
  volatility regime, session), a `thinking` trace (market → strategies
  considered → best signal or why none), and a plain-language `waiting_for`
  line for every outcome (no signal, position limit, counter cooldown, risk
  rejection, wide spread, limit resting, filled, market closed). The dashboard
  "Trading Bots — live reasoning" card renders all of this per bot.
- **Entry-quality gates (accuracy upgrade)**: three per-bot, configurable filters
  applied before an order is placed — `min_confidence` (skip weak signals),
  `min_trend_alignment` (require the signal to agree with the higher-timeframe
  trend; skipped in counter mode), and `skip_uncertain_regime` (don't trade an
  indeterminate market). New decisions `low_confidence` / `no_confluence` /
  `uncertain_regime` each carry their own "waiting for" reasoning, and the
  thresholds are editable per bot in Settings.
- **State-aware profit protection**: open positions are managed by a decision
  engine that reads the live market state — multi-timeframe trend alignment,
  price forecast, ATR-percentile volatility regime, current confidence,
  R-multiple and nearest support/resistance — and chooses the best SL/TP
  adjustment: hold, breakeven, volatility-scaled ATR trail, **lock profit** when
  momentum/forecast turns adverse or confidence drops, and **extend or tighten
  the take-profit** toward the nearest structural level (extend with the trend,
  pull in as it fades). The stop still only ratchets and the target never
  crosses price. The chosen action + rationale (e.g. `trail` — "trend with 1.00
  | forecast +0.80 | vol high | 2.00R | conf 0.70") appears in a new **Manage**
  column on Open Positions. Requires the bot's `trade_management_enabled`.
- **Multi-symbol trading**: the bot now trades a configurable *universe* of
  symbols at the same time (`symbols` in settings; edited via the "Trading
  symbols" field, comma-separated). Each tick it iterates every symbol —
  fetching ticks, positions, pending orders and multi-timeframe context per
  instrument, and evaluating both direction bots per symbol (orders/SL/TP built
  with each symbol's own spec/order-builder). Positions and pending orders are
  aggregated for the dashboard, a new **Markets (multi-symbol)** card lists
  bid/ask/spread/session per symbol, and the "Trading Bots" card shows one row
  per (symbol, bot). `GET /api/markets` exposes the live per-symbol quotes.
  Single-symbol setups remain unchanged (universe defaults to the primary symbol).
- **Duplicate-order protection**: the per-bot order limit is now enforced by
  counting open positions and pending orders **by direction** (BUY for the buy
  bot, SELL for the sell bot) instead of by the broker's order comment — which
  could be blank or rewritten and let the bot stack extra entries past
  `max_orders`. A configurable **per-(symbol, bot) order delay**
  (`entry_cooldown_seconds`, default 30s, labelled **Order delay (s)** per bot)
  is measured from that bot's **resting limit order** on the symbol: while a limit
  order is parked, the bot waits before adding another on the *same* symbol —
  other symbols and the other bot are never blocked, and with no resting limit
  order the remaining time is 0 (bot free to trade). It also covers the brief
  window before a just-submitted order appears in the broker snapshot.

- **Per-style trading bots**: each trading style (scalping / intraday / swing)
  is now its own bot that can be enabled/disabled independently. Added
  `GET /api/bots` and a "Trading Bots" dashboard card showing each bot's live
  decision and intent.
- **Symbol discovery**: `GET /api/symbols` lists tradable symbols from the
  connected MT5 terminal (filters US stocks/ETFs and disabled instruments).
  The dashboard symbol field is a searchable dropdown with a refresh button.
- **Per-bot configuration**: profit protection (on/off, breakeven, trailing
  start/distance) and limit-order strategy (on/off, offset) are now per bot and
  editable in Settings.
- **Settings persistence**: trading settings (symbol, per-bot config, account)
  are saved to `data/trading_settings.json` and reloaded on startup, so they
  survive restarts.
- **ScalpingStrategy**: a dedicated fast EMA(5/13) crossover scalping strategy
  with an RSI filter and ATR-based stops; registered and auto-selected for the
  scalping bot.
- **Confidence monitoring**: every order tracks an entry + live confidence
  score; low confidence closes the position (confidence stop-loss) and high
  confidence in profit takes profit. Shown per order in Open Positions.
- **Trade journal**: every closed order is recorded with full detail (entry /
  exit price & time, strategy, style, planned SL/TP, risk, entry/exit
  confidence, commission, swap, exit reason, duration, outcome) and persisted
  to `data/trade_history.jsonl` for backtesting. Recent trades are backfilled
  from broker history on startup.
- **Smart entry pricing** (`_calculate_best_entry`): market orders use the
  correct book side (ask for BUY, bid for SELL); limit orders place an
  ATR-based pullback for a better fill.
- **Adaptive SL/TP** (`_compute_best_stops`): stops are placed beyond the recent
  swing +/- an ATR buffer; targets use the opposite swing or a measured move
  (>= 1.5:1 RR). SL is ratcheted and TP extended in real time, with
  volatility-scaled breakeven/trailing. SL/TP are shown live in Open Positions.
- **Market-closed handling**: detects "Market closed" from the broker, backs
  off, and reports a consistent `market_closed` state plus a session
  (open/closed) indicator instead of a confusing rejection.

### Changed
- The trading loop now evaluates each enabled bot independently, snapshots
  per-bot planning, and records per-position confidence.
- The intraday/swing stop/target fallback is now ATR-scaled (no more fixed
  $3 / $4.50).
- The risk-manager spread cap was relaxed so instruments with wide spreads in
  points (e.g. crypto) are not falsely rejected; the engine performs
  ATR-relative spread filtering instead.

### Fixed
- `MT5Adapter.get_history()` referenced a non-existent `self._symbol`, which
  raised every tick and left trade history empty.
- MT5 adapter now calls `symbol_select()` on subscribe and guards against
  transient zero-price ticks.

### Configuration
- Supports VTMarkets (`XAUUSD-VIP`, `BTCUSD`, `ETHUSD`, ...) via `MT5_PATH`,
  `MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER`, and `MARKET_SYMBOL` in `.env`.
