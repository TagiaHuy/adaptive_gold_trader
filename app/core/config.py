# ruff: noqa: TRY003
# flake8: noqa: TRY003
"""
Configuration module for the Adaptive Gold Trader.

Uses Pydantic Settings for type-safe, environment-variable-driven configuration.
Secrets are separated from regular configuration via .env files.
"""

from __future__ import annotations

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.models import TradingStyle

# ---------------------------------------------------------------------------
# Base settings
# ---------------------------------------------------------------------------

class _BaseSettings(BaseSettings):
    """Shared base configuration for all settings classes."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


# ---------------------------------------------------------------------------
# Application settings
# ---------------------------------------------------------------------------

class AppSettings(_BaseSettings):
    """Application-level settings."""

    name: str = Field(default="adaptive_gold_trader", description="Application name")
    env: str = Field(default="demo", description="Deployment environment (demo/live)")
    debug: bool = Field(default=False, description="Debug mode")
    log_level: str = Field(default="INFO", description="Logging level")
    log_rotation: str = Field(default="midnight", description="Log rotation schedule")
    log_retention_days: int = Field(default=30, ge=1, description="Log retention in days")
    timezone: str = Field(default="UTC", description="Internal timezone")

    @field_validator("env")
    @classmethod
    def _validate_env(cls, v: str) -> str:
        allowed = {"demo", "live"}
        if v.lower() not in allowed:
            raise ValueError(f"invalid env")
        return v.lower()

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, v: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if v.upper() not in allowed:
            raise ValueError(f"invalid log_level")
        return v.upper()


# ---------------------------------------------------------------------------
# Broker settings
# ---------------------------------------------------------------------------

class BrokerSettings(_BaseSettings):
    """MetaTrader 5 broker connection settings."""

    login: int | None = Field(default=None, description="MT5 account login")
    password: str | None = Field(default=None, description="MT5 account password")
    server: str | None = Field(default=None, description="MT5 server name")
    path: str | None = Field(default=None, description="Path to MT5 terminal")
    timeout: int = Field(default=60000, ge=1000, description="Connection timeout in ms")
    demo_mode: bool = Field(default=True, description="Force DEMO mode")
    magic_number: int = Field(default=20241001, ge=0, description="EA magic number")
    deviation_points: int = Field(default=10, ge=0, description="Allowed price deviation in points")
    filling_mode: str = Field(default="FILLING_IOC", description="Order filling mode")

    @field_validator("demo_mode")
    @classmethod
    def _validate_demo_mode(cls, v: bool) -> bool:
        # DEMO mode is enforced by default; live requires explicit opt-in
        return v

    @model_validator(mode="after")
    def _validate_live_credentials(self) -> BrokerSettings:
        if not self.demo_mode and (not self.login or not self.password or not self.server):
            raise ValueError(
                "live credentials missing"
            )
        return self


# ---------------------------------------------------------------------------
# Market settings
# ---------------------------------------------------------------------------

class MarketSettings(_BaseSettings):
    """Market data and symbol settings."""

    symbol: str = Field(default="XAUUSD", description="Trading symbol")
    timeframes: str = Field(
        default="M1,M5,M15,H1,H4,D1",
        description="Comma-separated list of supported timeframes",
    )
    data_retention_days: int = Field(default=90, ge=1, description="Historical data retention days")

    @property
    def timeframe_list(self) -> list[str]:
        """Return timeframes as a list."""
        return [tf.strip() for tf in self.timeframes.split(",") if tf.strip()]

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, v: str) -> str:
        if not v or len(v) < 3:
            raise ValueError("invalid symbol")
        return v.upper()


# ---------------------------------------------------------------------------
# Strategy settings
# ---------------------------------------------------------------------------

class StrategySettings(_BaseSettings):
    """Strategy engine settings."""

    min_signal_confidence: float = Field(
        default=0.65, ge=0.0, le=1.0, description="Minimum signal confidence"
    )
    regime_min_confidence: float = Field(
        default=0.60, ge=0.0, le=1.0, description="Minimum regime confidence"
    )
    switch_cooldown_minutes: int = Field(
        default=15, ge=0, description="Strategy switch cooldown in minutes"
    )
    weight_smoothing: float = Field(
        default=0.20, ge=0.0, le=1.0, description="Weight smoothing factor"
    )
    min_weight: float = Field(default=0.10, ge=0.0, le=1.0, description="Minimum strategy weight")
    max_weight: float = Field(default=0.60, ge=0.0, le=1.0, description="Maximum strategy weight")
    min_closed_trades: int = Field(default=30, ge=0, description="Minimum closed trades for evaluation")

    @model_validator(mode="after")
    def _validate_weight_bounds(self) -> StrategySettings:
        if self.min_weight > self.max_weight:
            raise ValueError("invalid weight bounds")
        return self


# ---------------------------------------------------------------------------
# Adaptive settings
# ---------------------------------------------------------------------------

class AdaptiveSettings(_BaseSettings):
    """Adaptive strategy selection settings."""

    enabled: bool = Field(default=True, description="Enable adaptive strategy selection")
    min_closed_trades: int = Field(default=30, ge=0, description="Minimum closed trades for adaptation")
    weight_smoothing: float = Field(default=0.20, ge=0.0, le=1.0, description="Weight smoothing")
    min_weight: float = Field(default=0.10, ge=0.0, le=1.0, description="Minimum strategy weight")
    max_weight: float = Field(default=0.60, ge=0.0, le=1.0, description="Maximum strategy weight")
    min_signal_confidence: float = Field(
        default=0.65, ge=0.0, le=1.0, description="Minimum signal confidence"
    )
    switch_cooldown_minutes: int = Field(
        default=15, ge=0, description="Strategy switch cooldown in minutes"
    )
    min_regime_confidence: float = Field(
        default=0.60, ge=0.0, le=1.0, description="Minimum regime confidence"
    )

    @model_validator(mode="after")
    def _validate_weight_bounds(self) -> AdaptiveSettings:
        if self.min_weight > self.max_weight:
            raise ValueError("invalid weight bounds")
        return self


# ---------------------------------------------------------------------------
# Risk settings
# ---------------------------------------------------------------------------

class RiskSettings(_BaseSettings):
    """Risk management settings."""

    risk_per_trade_pct: float = Field(
        default=0.25, ge=0.0, le=100.0, description="Risk per trade as % of equity"
    )
    daily_loss_limit_pct: float = Field(
        default=1.0, ge=0.0, le=100.0, description="Daily loss limit as % of equity"
    )
    max_drawdown_pct: float = Field(
        default=5.0, ge=0.0, le=100.0, description="Maximum drawdown as % of equity"
    )
    max_open_positions: int = Field(default=2, ge=0, description="Maximum open positions")
    max_daily_trades: int = Field(default=10, ge=0, description="Maximum daily trades")
    aggregate_open_risk_pct: float = Field(
        default=0.75, ge=0.0, le=100.0, description="Aggregate open risk as % of equity"
    )
    min_reward_risk: float = Field(
        default=1.5, ge=0.0, description="Minimum reward/risk ratio"
    )
    free_margin_reserve_pct: float = Field(
        default=30.0, ge=0.0, le=100.0, description="Free margin reserve as %"
    )
    min_signal_confidence: float = Field(
        default=0.65, ge=0.0, le=1.0, description="Minimum signal confidence for risk approval"
    )

    @model_validator(mode="after")
    def _validate_risk_limits(self) -> RiskSettings:
        if self.daily_loss_limit_pct > self.max_drawdown_pct:
            raise ValueError('daily loss > max drawdown')
        return self


# ---------------------------------------------------------------------------
# Execution settings
# ---------------------------------------------------------------------------

class ExecutionSettings(_BaseSettings):
    """Order execution settings."""

    deviation_points: int = Field(default=10, ge=0, description="Allowed price deviation in points")
    magic_number: int = Field(default=20241001, ge=0, description="EA magic number")
    filling_mode: str = Field(default="FILLING_IOC", description="Order filling mode")
    order_timeout_seconds: int = Field(default=30, ge=1, description="Order timeout in seconds")


# ---------------------------------------------------------------------------
# Safety settings
# ---------------------------------------------------------------------------

class SafetySettings(_BaseSettings):
    """Safety and fail-safe settings."""

    emergency_stop_enabled: bool = Field(default=True, description="Enable emergency stop")
    require_authorized_reset: bool = Field(
        default=True, description="Require authorized reset after circuit breaker"
    )
    block_new_entries_on_disconnect: bool = Field(
        default=True, description="Block new entries on broker disconnect"
    )
    block_new_entries_on_stale_data: bool = Field(
        default=True, description="Block new entries on stale data"
    )
    reject_on_abnormal_spread: bool = Field(
        default=True, description="Reject entries on abnormal spread"
    )
    news_blackout_minutes_before: int = Field(
        default=30, ge=0, description="News blackout minutes before event"
    )
    news_blackout_minutes_after: int = Field(
        default=30, ge=0, description="News blackout minutes after event"
    )
    news_failsafe_policy: str = Field(
        default="reject", description="Fail-safe policy when news unavailable (reject/allow)"
    )

    @field_validator("news_failsafe_policy")
    @classmethod
    def _validate_failsafe_policy(cls, v: str) -> str:
        allowed = {"reject", "allow"}
        if v.lower() not in allowed:
            raise ValueError(f"invalid failsafe policy")
        return v.lower()


# ---------------------------------------------------------------------------
# Trading style profiles
# ---------------------------------------------------------------------------

class TradingStyleProfile(_BaseSettings):
    """Configuration profile for a trading style."""

    style: TradingStyle
    timeframes: list[str]
    min_signal_confidence: float = Field(default=0.65, ge=0.0, le=1.0)
    max_positions: int = Field(default=2, ge=0)
    risk_per_trade_pct: float = Field(default=0.25, ge=0.0, le=100.0)


# ---------------------------------------------------------------------------
# Configuration loader
# ---------------------------------------------------------------------------

class ConfigLoader:
    """Loads and validates the complete application configuration."""

    def __init__(self, env_file: str | None = None) -> None:
        self.env_file = env_file
        self._app: AppSettings | None = None
        self._broker: BrokerSettings | None = None
        self._market: MarketSettings | None = None
        self._strategy: StrategySettings | None = None
        self._adaptive: AdaptiveSettings | None = None
        self._risk: RiskSettings | None = None
        self._execution: ExecutionSettings | None = None
        self._safety: SafetySettings | None = None

    def load(self) -> dict[str, object]:
        """Load all configuration sections and validate them."""
        self._app = AppSettings()
        self._broker = BrokerSettings()
        self._market = MarketSettings()
        self._strategy = StrategySettings()
        self._adaptive = AdaptiveSettings()
        self._risk = RiskSettings()
        self._execution = ExecutionSettings()
        self._safety = SafetySettings()

        self._validate_cross_section()
        return self.to_dict()

    def _validate_cross_section(self) -> None:
        """Validate consistency across configuration sections."""
        # Ensure risk and strategy confidence thresholds are consistent
        if self._risk and self._strategy and abs(self._risk.min_signal_confidence - self._strategy.min_signal_confidence) > 0.01:
            raise ValueError(
                'confidence mismatch'
            )

        # Ensure adaptive and strategy weight bounds match
        if self._adaptive and self._strategy:
            if self._adaptive.min_weight != self._strategy.min_weight:
                raise ValueError(
                    'weight mismatch'
                )
            if self._adaptive.max_weight != self._strategy.max_weight:
                raise ValueError(
                    'weight mismatch'
                )

    @property
    def app(self) -> AppSettings:
        if self._app is None:
            raise RuntimeError("config not loaded")
        return self._app

    @property
    def broker(self) -> BrokerSettings:
        if self._broker is None:
            raise RuntimeError("config not loaded")
        return self._broker

    @property
    def market(self) -> MarketSettings:
        if self._market is None:
            raise RuntimeError("config not loaded")
        return self._market

    @property
    def strategy(self) -> StrategySettings:
        if self._strategy is None:
            raise RuntimeError("config not loaded")
        return self._strategy

    @property
    def adaptive(self) -> AdaptiveSettings:
        if self._adaptive is None:
            raise RuntimeError("config not loaded")
        return self._adaptive

    @property
    def risk(self) -> RiskSettings:
        if self._risk is None:
            raise RuntimeError("config not loaded")
        return self._risk

    @property
    def execution(self) -> ExecutionSettings:
        if self._execution is None:
            raise RuntimeError("config not loaded")
        return self._execution

    @property
    def safety(self) -> SafetySettings:
        if self._safety is None:
            raise RuntimeError("config not loaded")
        return self._safety

    def to_dict(self) -> dict[str, object]:
        """Return all settings as a dictionary."""
        return {
            "app": self.app.model_dump(),
            "broker": self.broker.model_dump(),
            "market": self.market.model_dump(),
            "strategy": self.strategy.model_dump(),
            "adaptive": self.adaptive.model_dump(),
            "risk": self.risk.model_dump(),
            "execution": self.execution.model_dump(),
            "safety": self.safety.model_dump(),
        }