ADAPTIVE GOLD TRADER

DEVELOPMENT TODO

Version: 1.0
Platform: MetaTrader 5
Instrument: XAU/USD
Language: Python 3.12+
Architecture: Modular, event-driven, multi-strategy trading engine
Initial mode: DEMO ONLY

⸻

1. Project Objective

Build a complete automated gold trading system that:

* Connects to MetaTrader 5.
* Collects and validates XAU/USD market data.
* Analyzes multiple timeframes.
* Detects market regimes.
* Runs four independent trading strategies.
* Selects strategies adaptively.
* Applies strict risk controls.
* Executes and manages trades.
* Backtests strategies using historical data.
* Provides monitoring, alerts and a dashboard.

The system must support BUY and SELL directions and four trading styles:

1. Scalping.
2. Intraday.
3. Swing.
4. Adaptive.

The initial release must operate in DEMO mode.

2. Development Status Convention

Use these statuses for every task:

* [ ]	NOT STARTED
* [ ]	IN PROGRESS
* [ ]	BLOCKED
* [ ]	NEEDS REVIEW
* [x]	COMPLETED

A task can only be marked COMPLETED after implementation, testing and verification.

Every task must have an identifiable implementation result.

⸻

PHASE 1: FOUNDATION

Objective: Establish the application architecture, configuration, persistence, logging and broker connectivity.

1.1 Repository initialization

* [x]	Create the root adaptive_gold_trader/ directory.
* [x]	Create app/ directory.
* [x]	Create app/core/.
* [x]	Create app/broker/.
* [x]	Create app/market/.
* [x]	Create app/analysis/.
* [x]	Create app/strategies/.
* [x]	Create app/adaptive/.
* [x]	Create app/filters/.
* [x]	Create app/risk/.
* [x]	Create app/execution/.
* [x]	Create app/backtesting/.
* [x]	Create app/storage/.
* [x]	Create app/monitoring/.
* [x]	Create app/api/.
* [x]	Create dashboard/.
* [x]	Create tests/.
* [x]	Create config/.
* [x]	Create scripts/.

1.2 Python environment

* [x]	Require Python 3.12+.
* [x]	Create dependency configuration.
* [x]	Configure virtual environment instructions.
* [x]	Configure test dependencies.
* [x]	Configure linting and formatting.
* [x]	Configure type checking.
* [x]	Configure environment variables.
* [x]	Create .env.example.
* [x]	Create .gitignore.
* [x]	Verify clean installation.

1.3 Shared models

Implement typed models and enumerations.

* [x]	TradingMode.
* [x]	TradeDirection.
* [x]	TradingStyle.
* [x]	MarketRegime.
* [x]	SignalStrength.
* [x]	OrderStatus.
* [x]	Tick.
* [x]	Candle.
* [x]	SymbolSpecification.
* [x]	TradingSignal.
* [x]	RiskDecision.
* [x]	TradeRecord.

Requirements:

* [x]	Validate model fields.
* [x]	Validate timestamps.
* [x]	Normalize confidence to 0.0–1.0.
* [x]	Use UTC internally.
* [x]	Prevent invalid trading directions.
* [x]	Prevent invalid price and volume values.

1.4 Configuration

* [x]	Implement configuration loader.
* [x]	Implement application settings.
* [x]	Implement broker settings.
* [x]	Implement market settings.
* [x]	Implement strategy settings.
* [x]	Implement adaptive settings.
* [x]	Implement risk settings.
* [x]	Implement execution settings.
* [x]	Implement safety settings.
* [x]	Implement trading-style profiles.
* [x]	Validate configuration at startup.
* [x]	Reject invalid configurations.
* [x]	Separate secrets from regular configuration.

1.5 Logging and error handling

* [x]	Implement structured logging.
* [x]	Implement application logger.
* [x]	Implement module-specific loggers.
* [x]	Implement exception hierarchy.
* [x]	Implement error context.
* [x]	Implement log rotation.
* [x]	Implement critical-error notifications.
* [x]	Ensure rejected trades are logged with reasons.

1.6 Database initialization

* [x]	Select database technology.
* [x]	Document the database decision.
* [x]	Implement database connection.
* [x]	Implement connection lifecycle.
* [x]	Implement schema initialization.
* [x]	Implement migration strategy.
* [x]	Implement transaction handling.
* [x]	Test persistence and recovery.

1.7 MT5 broker integration

* [ ]	Implement BaseBroker abstract interface.
* [ ]	Implement MT5Adapter.
* [ ]	Implement terminal initialization.
* [ ]	Implement authentication.
* [ ]	Implement connection status.
* [ ]	Implement terminal information retrieval.
* [ ]	Implement account information retrieval.
* [ ]	Implement terminal shutdown.
* [ ]	Implement reconnect handling.
* [ ]	Implement terminal restart recovery.
* [ ]	Implement account trade-permission validation.

1.8 XAU/USD symbol resolution

* [ ]	Implement SymbolManager.
* [ ]	Resolve XAUUSD.
* [ ]	Support broker-specific symbol suffixes.
* [ ]	Validate symbol availability.
* [ ]	Retrieve symbol digits.
* [ ]	Retrieve point size.
* [ ]	Retrieve tick size.
* [ ]	Retrieve tick value.
* [ ]	Retrieve contract size.
* [ ]	Retrieve minimum volume.
* [ ]	Retrieve maximum volume.
* [ ]	Retrieve volume step.
* [ ]	Retrieve stop level.
* [ ]	Retrieve freeze level.
* [ ]	Retrieve trade mode.
* [ ]	Retrieve account-related instrument currencies.
* [ ]	Validate all required specifications.

Acceptance criteria:

* System connects to a DEMO MT5 terminal.
* Account information is available.
* Actual XAU/USD symbol is resolved.
* Broker specifications are dynamically retrieved.
* Connection failures are handled safely.

⸻

PHASE 2: MARKET DATA

Objective: Build a reliable market-data pipeline.

2.1 GoldDataProvider

* [x]	Implement current gold price retrieval.
* [x]	Implement current bid retrieval.
* [x]	Implement current ask retrieval.
* [x]	Implement tick retrieval.
* [x]	Implement historical candle retrieval.
* [x]	Implement spread calculation in price units.
* [x]	Implement spread calculation in broker points.
* [x]	Implement trading-session classification.
* [x]	Implement market-gap detection.

2.2 CandleManager

* [x]	Implement candle storage.
* [x]	Implement candle updates.
* [x]	Implement timestamp deduplication.
* [x]	Implement OHLC validation.
* [x]	Validate high and low relationships.
* [x]	Reject invalid numeric values.
* [x]	Detect new candles.
* [x]	Identify completed candles.
* [x]	Retrieve latest candles.
* [x]	Retrieve completed candles.
* [x]	Detect missing candles.
* [x]	Detect stale candles.

2.3 TimeframeManager

* [x]	Support M1.
* [x]	Support M5.
* [x]	Support M15.
* [x]	Support H1.
* [x]	Support H4.
* [x]	Support D1.
* [x]	Implement timeframe synchronization.
* [x]	Implement timeframe context.
* [x]	Implement alignment validation.
* [x]	Detect delayed timeframe updates.
* [x]	Ensure strategies use completed candles by default.

2.4 DataValidator

* [x]	Validate tick freshness.
* [x]	Validate candle freshness.
* [x]	Validate bid/ask consistency.
* [x]	Validate OHLC structure.
* [x]	Validate timestamp ordering.
* [x]	Detect missing values.
* [x]	Detect duplicate records.
* [x]	Detect abnormal market gaps.
* [x]	Reject incomplete data.
* [x]	Reject stale data.

Acceptance criteria:

* All six timeframes can be retrieved.
* Data is timestamp-aligned.
* Invalid and stale data is rejected.
* Spread calculations are verified.

⸻

PHASE 3: TECHNICAL ANALYSIS

Objective: Implement indicators, trend analysis, volatility analysis, market structure and regime detection.

3.1 IndicatorEngine

* [ ]	Implement EMA.
* [ ]	Implement SMA.
* [ ]	Implement RSI.
* [ ]	Implement MACD.
* [ ]	Implement MACD signal line.
* [ ]	Implement MACD histogram.
* [ ]	Implement Bollinger Bands.
* [ ]	Implement ATR.
* [ ]	Implement ADX.
* [ ]	Implement VWAP when volume data is suitable.
* [ ]	Implement indicator snapshots.
* [ ]	Handle insufficient historical data.
* [ ]	Handle missing values.
* [ ]	Handle division-by-zero conditions.
* [ ]	Align indicator outputs with candle timestamps.

3.2 TrendAnalyzer

* [x]	Implement directional trend identification.
* [x]	Implement EMA crossover detection.
* [x]	Implement higher-high detection.
* [x]	Implement lower-low detection.
* [x]	Implement higher-timeframe trend analysis.
* [x]	Implement multi-timeframe alignment.
* [x]	Return directional bias or no directional bias.

3.3 VolatilityAnalyzer

* [x]	Implement ATR-based volatility.
* [x]	Implement historical volatility comparison.
* [x]	Classify high volatility.
* [x]	Classify low volatility.
* [x]	Detect volatility spikes.
* [x]	Implement dynamic stop-distance calculation.

3.4 MarketStructureAnalyzer

* [x]	Implement swing-high identification.
* [x]	Implement swing-low identification.
* [x]	Implement support-level identification.
* [x]	Implement resistance-level identification.
* [x]	Implement confirmed market structure break detection.
* [x]	Implement market structure context.
* [x]	Prevent future-candle information from leaking into historical analysis.

3.5 RegimeDetector

* [x]	Detect trending-up regime.
* [x]	Detect trending-down regime.
* [x]	Detect ranging regime.
* [x]	Detect high-volatility regime.
* [x]	Detect low-volatility regime.
* [x]	Detect breakout conditions.
* [x]	Detect uncertain conditions.
* [x]	Calculate normalized trend strength.
* [x]	Calculate regime confidence.
* [x]	Validate regime timestamp.

Acceptance criteria:

* Indicators match reference calculations.
* Trend analysis is reproducible.
* Market structure is time-correct.
* Regime classifications are validated.
* No lookahead bias exists.

⸻

PHASE 4: INDIVIDUAL STRATEGIES

Objective: Implement four independent trading strategies.

4.1 BaseStrategy

* [ ]	Implement strategy initialization.
* [ ]	Implement configuration loading.
* [ ]	Implement regime applicability.
* [ ]	Implement timeframe applicability.
* [ ]	Implement signal generation interface.
* [ ]	Implement signal validation.
* [ ]	Implement stop-loss calculation interface.
* [ ]	Implement take-profit calculation interface.
* [ ]	Implement strategy metadata.

4.2 TrendFollowingStrategy

* [ ]	Implement EMA fast/slow comparison.
* [ ]	Implement higher-timeframe alignment.
* [ ]	Implement ADX strength confirmation.
* [ ]	Implement MACD confirmation.
* [ ]	Implement pullback detection.
* [ ]	Implement BUY signal.
* [ ]	Implement SELL signal.
* [ ]	Implement ATR-based stop loss.
* [ ]	Implement configurable take profit.
* [ ]	Reject unsuitable regimes.

4.3 MeanReversionStrategy

* [ ]	Implement RSI overbought detection.
* [ ]	Implement RSI oversold detection.
* [ ]	Implement Bollinger Band analysis.
* [ ]	Implement reversion confirmation.
* [ ]	Implement BUY signal.
* [ ]	Implement SELL signal.
* [ ]	Implement invalidation conditions.
* [ ]	Implement stop loss.
* [ ]	Implement configurable take profit.
* [ ]	Reject unsuitable trending conditions.

4.4 BreakoutStrategy

* [ ]	Implement configurable lookback.
* [ ]	Identify breakout boundaries.
* [ ]	Detect upward breakout.
* [ ]	Detect downward breakout.
* [ ]	Implement ATR-based breakout confirmation.
* [ ]	Implement BUY signal.
* [ ]	Implement SELL signal.
* [ ]	Reject false or unconfirmed breakouts.
* [ ]	Implement stop loss.
* [ ]	Implement configurable take profit.

4.5 MomentumStrategy

* [ ]	Implement RSI momentum analysis.
* [ ]	Implement MACD momentum analysis.
* [ ]	Implement directional confirmation.
* [ ]	Implement momentum-strength validation.
* [ ]	Implement BUY signal.
* [ ]	Implement SELL signal.
* [ ]	Reject weak momentum conditions.
* [ ]	Implement stop loss.
* [ ]	Implement configurable take profit.

4.6 StrategyRegistry

* [ ]	Register all four strategies.
* [ ]	Enable and disable strategies through configuration.
* [ ]	Retrieve strategies by name.
* [ ]	Validate strategy initialization.
* [ ]	Prevent duplicate registrations.

Acceptance criteria:

* All four strategies operate independently.
* Each supports BUY and SELL.
* Each produces reproducible signals.
* Each supports configurable parameters.
* Each returns no signal under unsuitable conditions.

Note: Where entry or exit rules are not fully specified, document proposed rules in DECISIONS.md and obtain approval before treating them as finalized trading logic.

⸻

PHASE 5: ADAPTIVE STRATEGY SYSTEM

Objective: Build the regime-aware strategy selection and weighting engine.

5.1 StrategySelector

* [ ]	Implement strategy applicability checks.
* [ ]	Map regimes to applicable strategies.
* [ ]	Map trading styles to timeframe profiles.
* [ ]	Exclude incompatible strategies.
* [ ]	Select applicable strategies.
* [ ]	Implement deterministic selection.

5.2 StrategyEvaluator

* [ ]	Collect closed-trade performance.
* [ ]	Calculate win rate.
* [ ]	Calculate profit factor.
* [ ]	Calculate expectancy.
* [ ]	Calculate drawdown.
* [ ]	Evaluate performance by regime.
* [ ]	Evaluate performance by session.
* [ ]	Require minimum sample size.
* [ ]	Reject unreliable performance samples.

5.3 WeightOptimizer

* [ ]	Implement configurable initial weights.
* [ ]	Implement performance-based weight calculation.
* [ ]	Implement weight smoothing.
* [ ]	Enforce minimum weight of 0.10.
* [ ]	Enforce maximum weight of 0.60.
* [ ]	Implement weight normalization.
* [ ]	Implement update history.
* [ ]	Prevent uncontrolled weight changes.

5.4 Conflict Resolution

* [ ]	Detect conflicting BUY and SELL signals.
* [ ]	Compare applicable signal confidence.
* [ ]	Evaluate strategy applicability.
* [ ]	Resolve conflicts deterministically.
* [ ]	Reject ambiguous conflicts when appropriate.
* [ ]	Prevent duplicate exposure from equivalent signals.

5.5 StrategyManager

* [ ]	Coordinate selector and evaluator.
* [ ]	Coordinate weight optimizer.
* [ ]	Implement regime-based strategy selection.
* [ ]	Implement strategy-switch cooldown.
* [ ]	Persist strategy weights.
* [ ]	Record selection decisions.
* [ ]	Expose current adaptive state.

Required configuration:

* Minimum closed trades: 30.
* Weight smoothing: 0.20.
* Minimum weight: 0.10.
* Maximum weight: 0.60.
* Minimum signal confidence: 0.65.
* Strategy-switch cooldown: 15 minutes.
* Minimum regime confidence: 0.60.

Acceptance criteria:

* Incompatible strategies are excluded.
* Strategy weights remain within boundaries.
* Insufficient samples do not trigger aggressive adaptation.
* Conflicting signals are resolved safely.
* Adaptive decisions are auditable.

⸻

PHASE 6: RISK MANAGEMENT

Objective: Implement mandatory pre-trade validation and account protection.

6.1 Trading Filters

* [x]	Implement SpreadFilter.
* [x]	Implement SessionFilter.
* [x]	Implement NewsFilter.
* [x]	Implement VolatilityFilter.
* [x]	Implement TradingFilter.
* [ ]	Implement broker trading-hours validation.
* [x]	Implement configurable news blackout.
* [x]	Implement rejection reasons.
* [x]	Reject unsuitable trading conditions.

News integration must use a documented provider. If news information is unavailable or stale, follow an explicitly configured fail-safe policy.

6.2 PositionSizing

* [x]	Calculate permitted monetary risk.
* [x]	Calculate stop-distance risk.
* [x]	Use broker-specific contract specifications.
* [x]	Handle account-currency conversion.
* [x]	Calculate estimated loss per lot.
* [x]	Calculate requested volume.
* [x]	Normalize volume downward.
* [x]	Respect broker minimum lot.
* [x]	Respect broker maximum lot.
* [x]	Respect broker volume step.
* [x]	Recalculate risk after volume normalization.
* [x]	Reject excessive-risk trades.

6.3 StopManager

* [x]	Validate mandatory stop loss.
* [x]	Validate BUY stop placement.
* [x]	Validate SELL stop placement.
* [x]	Validate minimum stop distance.
* [x]	Validate freeze-level restrictions.
* [x]	Validate reward/risk ratio.
* [x]	Support strategy-specific stop levels.
* [x]	Preserve protective stop orders.

6.4 ExposureManager

* [x]	Retrieve existing positions.
* [x]	Calculate aggregate open risk.
* [x]	Enforce maximum open positions.
* [x]	Enforce maximum aggregate risk.
* [x]	Detect duplicate exposure.
* [x]	Validate existing orders.
* [x]	Prevent unauthorized position accumulation.

6.5 MarginManager

* [x]	Retrieve free margin.
* [x]	Estimate required margin.
* [x]	Validate margin availability.
* [x]	Enforce free-margin reserve.
* [x]	Reject insufficient-margin trades.

6.6 RiskManager

* [x]	Coordinate all risk checks.
* [x]	Produce RiskDecision.
* [x]	Record approval or rejection.
* [x]	Calculate final approved volume.
* [x]	Prevent bypassing mandatory checks.

6.7 CircuitBreaker

* [x]	Track daily starting equity.
* [x]	Track equity high-water mark.
* [x]	Calculate daily loss.
* [x]	Calculate maximum drawdown.
* [x]	Enforce daily loss limit.
* [x]	Enforce maximum drawdown.
* [x]	Enforce maximum daily trades.
* [x]	Activate emergency stop.
* [x]	Block new entries.
* [x]	Require authorized reset.

Initial DEMO risk profile:

Control	Value
Risk per trade	0.25% equity
Daily loss limit	1.0%
Maximum drawdown	5.0%
Maximum open positions	2
Maximum daily trades	10
Aggregate open risk	0.75%
Minimum reward/risk	1.5
Free-margin reserve	30%
Minimum signal confidence	0.65

Acceptance criteria:

* Every trade passes all mandatory checks.
* Broker-specific sizing is correct.
* Oversized positions are rejected.
* Emergency stop blocks new entries.
* Risk decisions are persisted.

⸻

PHASE 7: EXECUTION

Objective: Implement reliable order submission and position management.

7.1 OrderBuilder

* [x]	Build valid order requests.
* [x]	Validate direction.
* [x]	Validate symbol.
* [x]	Validate volume.
* [x]	Validate price.
* [x]	Validate stop loss.
* [x]	Validate take profit.
* [x]	Apply broker filling mode.
* [x]	Apply allowed price deviation.
* [x]	Generate unique internal order ID.

7.2 ExecutionEngine

* [x]	Implement execution orchestration.
* [x]	Verify trading mode.
* [x]	Verify risk approval.
* [x]	Verify system readiness.
* [x]	Verify duplicate-order protection.
* [x]	Submit approved requests.
* [x]	Interpret broker return codes.
* [x]	Handle execution errors.
* [x]	Handle timeouts.
* [x]	Handle partial fills.
* [x]	Handle rejected orders.

7.3 PaperExecutor

* [x]	Implement simulated order execution.
* [x]	Simulate spread.
* [x]	Simulate commission.
* [x]	Simulate slippage.
* [x]	Simulate fills.
* [x]	Simulate partial fills.
* [x]	Simulate position closure.
* [x]	Support deterministic testing.

7.4 MT5 Demo Executor

* [ ]	Implement demo order submission.
* [ ]	Perform broker order checks.
* [ ]	Validate actual order result.
* [ ]	Retrieve resulting position.
* [ ]	Verify actual volume.
* [ ]	Verify actual execution price.
* [ ]	Verify protective stop.
* [ ]	Verify broker position state.

7.5 PositionManager

* [x]	Retrieve open positions.
* [x]	Modify stop loss.
* [x]	Modify take profit.
* [x]	Close positions.
* [x]	Partially close positions.
* [x]	Track trade lifecycle.
* [x]	Detect external position modifications.

7.6 TradeReconciler

* [x]	Retrieve actual broker positions.
* [x]	Retrieve actual broker orders.
* [x]	Compare broker and internal state.
* [x]	Detect missing internal records.
* [x]	Detect orphaned broker positions.
* [x]	Reconcile partial fills.
* [x]	Reconcile closed positions.
* [x]	Reconcile after process restart.
* [x]	Prevent new entries while reconciliation is unresolved.

Acceptance criteria:

* Demo orders are submitted and verified.
* Duplicate submissions are prevented.
* Partial fills and rejections are handled.
* Restart reconciliation succeeds.
* Actual broker state remains authoritative.

⸻

PHASE 8: BACKTESTING

Objective: Build realistic historical evaluation and strategy validation.

8.1 HistoricalDataManager

* [x]	Retrieve historical XAU/USD data.
* [x]	Validate historical data.
* [x]	Remove duplicate candles.
* [x]	Validate timeframe consistency.
* [x]	Store historical datasets.
* [x]	Track dataset versions.
* [x]	Document data provenance.

8.2 SimulatedBroker

* [x]	Simulate market orders.
* [x]	Simulate execution price.
* [x]	Simulate bid/ask spread.
* [x]	Simulate slippage.
* [x]	Simulate commission.
* [x]	Simulate swap.
* [x]	Simulate stop-loss execution.
* [x]	Simulate take-profit execution.
* [x]	Simulate margin restrictions.
* [x]	Simulate rejected orders.

8.3 BacktestEngine

* [x]	Implement historical event processing.
* [x]	Implement strategy execution.
* [x]	Implement adaptive strategy execution.
* [x]	Implement risk validation.
* [x]	Implement position management.
* [x]	Implement trade lifecycle simulation.
* [x]	Prevent future-data access.
* [x]	Prevent lookahead bias.
* [x]	Ensure reproducibility.

8.4 PerformanceAnalyzer

Calculate:

* [x]	Net profit after costs.
* [x]	Maximum drawdown.
* [x]	Profit factor.
* [x]	Win rate.
* [x]	Expectancy.
* [x]	Average holding time.
* [x]	Number of trades.
* [x]	Performance by regime.
* [x]	Performance by session.
* [x]	Performance under different spreads.
* [x]	Performance after transaction costs.

8.5 WalkForward

* [x]	Separate in-sample datasets.
* [x]	Separate out-of-sample datasets.
* [x]	Implement walk-forward windows.
* [x]	Implement parameter sensitivity tests.
* [x]	Prevent training on future data.
* [x]	Generate reproducible reports.
* [x]	Compare strategies independently.
* [x]	Compare adaptive performance against individual strategies.

Acceptance criteria:

* Trading costs are included.
* In-sample and out-of-sample results are separate.
* Reports are reproducible.
* Parameter sensitivity is evaluated.
* Strategy selection is not based on win rate alone.

⸻

PHASE 9: DASHBOARD AND MONITORING

Objective: Provide complete operational visibility and control.

9.1 API

* [x]	Implement API routes.
* [x]	Implement request schemas.
* [x]	Implement response schemas.
* [x]	Implement authentication.
* [x]	Implement authorization.
* [x]	Implement engine status endpoint.
* [x]	Implement account endpoint.
* [x]	Implement market endpoint.
* [x]	Implement strategy endpoint.
* [x]	Implement positions endpoint.
* [x]	Implement trade history endpoint.
* [x]	Implement risk endpoint.
* [x]	Implement monitoring endpoint.

9.2 Dashboard

* [x]	Account overview.
* [x]	Balance.
* [x]	Equity.
* [x]	Free margin.
* [x]	Current market price.
* [x]	Bid/ask spread.
* [x]	Market regime.
* [x]	Multi-timeframe context.
* [x]	Strategy status.
* [x]	Adaptive strategy weights.
* [x]	Open positions.
* [x]	Trade history.
* [x]	Equity curve.
* [x]	Drawdown chart.
* [x]	Risk utilization.
* [x]	Daily loss.
* [x]	Execution history.
* [x]	System logs.
* [x]	Module health.
* [x]	Alerts.

9.3 Operator Controls

* [x]	Pause engine.
* [x]	Resume engine after safety checks.
* [x]	Trigger emergency stop.
* [x]	Display emergency-stop reason.
* [x]	Display unresolved broker discrepancies.
* [x]	Display current trading mode.
* [x]	Prevent unauthorized live-mode activation.

9.4 Monitoring

* [x]	Implement HealthMonitor.
* [x]	Implement AlertManager.
* [x]	Monitor broker connection.
* [x]	Monitor database connection.
* [x]	Monitor data freshness.
* [x]	Monitor execution failures.
* [x]	Monitor risk-limit events.
* [x]	Monitor application errors.
* [x]	Record system uptime.

Acceptance criteria:

* Dashboard reflects actual broker state.
* Risk events and execution errors are visible.
* Operator can pause the engine.
* Emergency stop is available and tested.

⸻

PHASE 10: DEMO VALIDATION

Objective: Validate the entire system in a continuous DEMO environment.

10.1 Unit tests

* [x]	Indicator calculations.
* [x]	Candle validation.
* [x]	Candle deduplication.
* [x]	Regime classification.
* [x]	Strategy signal generation.
* [x]	Strategy weight normalization.
* [x]	Position sizing.
* [x]	Volume-step rounding.
* [x]	Stop-loss validation.
* [x]	Spread filters.
* [x]	Session filters.
* [x]	Margin checks.
* [x]	Exposure checks.
* [x]	Circuit-breaker activation.

10.2 Integration tests

* [ ]	MT5 connection.
* [ ]	MT5 reconnection.
* [ ]	Symbol resolution.
* [ ]	Tick retrieval.
* [ ]	Candle retrieval.
* [ ]	Broker metadata retrieval.
* [ ]	Order-check validation.
* [ ]	Demo order submission.
* [ ]	Position retrieval.
* [ ]	Position modification.
* [ ]	Position closure.
* [ ]	Restart reconciliation.
* [ ]	Database persistence.

10.3 Safety tests

* [ ]	MT5 disconnect blocks new entries.
* [ ]	Stale data blocks new entries.
* [ ]	Abnormal spread rejects entry.
* [ ]	News blackout rejects entry.
* [ ]	Duplicate signals do not create duplicate orders.
* [ ]	Execution timeout triggers reconciliation.
* [ ]	Insufficient margin rejects order.
* [ ]	Excessive risk rejects order.
* [ ]	Daily loss activates circuit breaker.
* [ ]	Database failure blocks new entries.
* [ ]	Invalid stop loss rejects order.
* [ ]	Broker rejection is recorded.
* [ ]	Process restart triggers reconciliation.

10.4 Continuous DEMO operation

* [ ]	Run system continuously.
* [ ]	Verify stable MT5 connectivity.
* [ ]	Verify market-data synchronization.
* [ ]	Verify strategy behavior.
* [ ]	Verify risk enforcement.
* [ ]	Verify order execution.
* [ ]	Verify position management.
* [ ]	Verify database consistency.
* [ ]	Verify alerts.
* [ ]	Verify restart recovery.
* [ ]	Generate execution-quality reports.
* [ ]	Evaluate performance across regimes.
* [ ]	Evaluate performance across sessions.

10.5 Release approval

* [ ]	No unresolved duplicate-order incidents.
* [ ]	No unexplained broker/internal state discrepancies.
* [ ]	No unapproved order submissions.
* [ ]	Risk limits pass every required test.
* [ ]	Demo validation covers different regimes and sessions.
* [ ]	Emergency stop is verified.
* [ ]	Live trading remains disabled.
* [ ]	All critical defects are resolved.
* [ ]	All release documentation is complete.

⸻

3. FINAL DEFINITION OF DONE

The initial production-quality DEMO release is complete only when:

* [ ]	MT5 connection is stable and recoverable.
* [ ]	Broker-specific XAU/USD specifications load dynamically.
* [ ]	All required timeframes are synchronized.
* [ ]	Indicators are validated.
* [ ]	Market regime detection works.
* [ ]	Four strategies operate independently.
* [ ]	Adaptive strategy selection works.
* [ ]	BUY and SELL are supported.
* [ ]	Position sizing respects broker constraints.
* [ ]	Mandatory risk checks are enforced.
* [ ]	News, spread, volatility and session filters work.
* [ ]	Duplicate orders are prevented.
* [ ]	Broker reconciliation works after restart.
* [ ]	Backtesting includes realistic costs.
* [ ]	Walk-forward evaluation is available.
* [ ]	Dashboard and audit logs are operational.
* [ ]	Emergency stop has been tested.
* [ ]	Demo-only restrictions are enforced.
* [ ]	Live trading is disabled by default.

Important: Passing software tests does not establish that the strategy has a durable trading edge. The system must not claim profitability without adequate independent evidence.

End of DEVELOPMENT_TODO.md.