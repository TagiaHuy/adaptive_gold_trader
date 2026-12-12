# Changelog

All notable changes to the Adaptive Gold Trader are documented here.

## [Unreleased] — VTMarkets demo + adaptive per-style bots

### Added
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
