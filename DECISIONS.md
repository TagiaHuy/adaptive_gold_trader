# DECISIONS

Recorded design decisions and proposed strategy rules. Per the project
TODO, where entry/exit rules are not fully specified these are **proposals**
and must be approved before being treated as finalized trading logic.

## Database (Phase 1.6)
- Technology: **SQLite** via SQLAlchemy 2.0 (file-based, zero-config, single-node DEMO).
- Swappable to PostgreSQL by changing the connection URL.
- Migration strategy: idempotent `Base.metadata.create_all` + `schema_version`
  table; **Alembic** is the designated path for future versioned migrations.

## Risk profile (Phase 6, DEMO defaults)
- Risk per trade: 0.25% equity
- Daily loss limit: 1.0%
- Maximum drawdown: 5.0%
- Max open positions: 2; Max daily trades: 10
- Aggregate open risk: 0.75%
- Minimum reward/risk: 1.5
- Free-margin reserve: 30%
- Minimum signal confidence: 0.65

## Adaptive configuration (Phase 5)
- Minimum closed trades for evaluation: 30
- Weight smoothing: 0.20; Min weight 0.10; Max weight 0.60
- Min signal confidence: 0.65; Min regime confidence: 0.60
- Strategy-switch cooldown: 15 minutes

## Regime → strategy applicability (Phase 5)
- TRENDING_UP / TRENDING_DOWN → TrendFollowing, Momentum
- RANGING / LOW_VOLATILITY → MeanReversion
- HIGH_VOLATILITY / BREAKOUT → Breakout
- UNCERTAIN → MeanReversion (conservative)

## Strategy entry/exit rules (Phase 4) — PROPOSED

### TrendFollowingStrategy
- Entry BUY: EMA(fast) crosses above EMA(slow), ADX ≥ 25 (trend strength),
  MACD line > 0 and histogram > 0, price above both EMAs, and price within a
  pullback band of the EMAs.
- Entry SELL: mirror of BUY.
- Regime filter: only TRENDING_UP / TRENDING_DOWN.
- Defaults: fast EMA 10, slow EMA 21, ADX 14, MACD 12/26/9.
- Stop: 2×ATR beyond candle extreme. Target: 2× risk.

### MeanReversionStrategy
- Entry BUY: RSI ≤ 30 AND price ≤ lower Bollinger Band; reject if ADX > 25.
- Entry SELL: RSI ≥ 70 AND price ≥ upper Bollinger Band; reject if ADX > 25.
- Regime filter: RANGING / LOW_VOLATILITY.
- Defaults: RSI 14 (30/70), Bollinger 20 / 2.0σ.
- Stop: 1.5×ATR beyond the band. Target: toward the middle band.

### BreakoutStrategy
- Boundaries: highest high / lowest low over a 20-bar lookback (prior bars).
- Entry BUY: close breaks above resistance by ≥ 1.5×ATR and holds.
- Entry SELL: close breaks below support by ≥ 1.5×ATR and holds.
- Defaults: lookback 20, ATR 14, confirmation multiple 1.5.
- Stop: below breakout level − ATR multiple. Target: 2× risk.

### MomentumStrategy
- Entry BUY: RSI > 50 AND MACD line > signal and histogram > 0, with a
  minimum composite momentum strength of 0.6.
- Entry SELL: RSI < 50 AND MACD line < signal and histogram < 0.
- Regime filter: TRENDING_UP / TRENDING_DOWN.
- Defaults: RSI 14, MACD 12/26/9.
- Stop: 2×ATR. Target: 2× risk.

## General notes
- All strategies support BUY and SELL; each returns no signal under
  unsuitable conditions.
- Minimum reward/risk of 1.5 is enforced by the risk layer regardless of a
  strategy's own target.
- Backtesting is deterministic (no randomness) and lookahead-free; signals
  only ever receive completed candles up to the current bar.
