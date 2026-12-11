"""
Shared typed models and enumerations for the Adaptive Gold Trader.

All models use Pydantic v2 for runtime validation. Timestamps are UTC-aware.
Confidence values are normalized to 0.0-1.0. Prices and volumes are validated
to be non-negative and finite.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)


class ModelValidationError(ValueError):
    """Base class for model validation errors with predefined messages."""

    pass


class InvalidTimestampError(ModelValidationError):
    """Timestamp must be timezone-aware (UTC)."""

    def __init__(self, field_name: str):
        super().__init__(f"{field_name} timestamp must be timezone-aware (UTC)")
        self.field_name = field_name


class InvalidPriceError(ModelValidationError):
    """Price must be finite and positive."""

    def __init__(self, field_name: str, value: float):
        super().__init__(f"{field_name} must be finite and positive, got {value}")
        self.field_name = field_name
        self.value = value


class BidAskError(ModelValidationError):
    """Ask must be strictly greater than bid."""

    pass


class InvalidOHLCError(ModelValidationError):
    """OHLC price relationships are invalid."""

    pass


class InvalidVolumeConfigError(ModelValidationError):
    """Volume configuration is invalid."""

    pass


class InvalidSignalError(ModelValidationError):
    """Signal validation failed."""

    pass


class RiskDecisionError(ModelValidationError):
    """Risk decision validation failed."""

    pass


class TradeRecordError(ModelValidationError):
    """Trade record validation failed."""

    pass

# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------

class TradingMode(StrEnum):
    """Trading mode of the system."""

    DEMO = "demo"
    LIVE = "live"


class TradeDirection(StrEnum):
    """Direction of a trade or signal."""

    BUY = "buy"
    SELL = "sell"


class TradingStyle(StrEnum):
    """Trading style / timeframe profile."""

    SCALPING = "scalping"
    INTRADAY = "intraday"
    SWING = "swing"
    ADAPTIVE = "adaptive"


class MarketRegime(StrEnum):
    """Detected market regime."""

    TRENDING_UP = "trending_up"
    TRENDING_DOWN = "trending_down"
    RANGING = "ranging"
    HIGH_VOLATILITY = "high_volatility"
    LOW_VOLATILITY = "low_volatility"
    BREAKOUT = "breakout"
    UNCERTAIN = "uncertain"


class SignalStrength(StrEnum):
    """Strength of a trading signal."""

    WEAK = "weak"
    MODERATE = "moderate"
    STRONG = "strong"
    VERY_STRONG = "very_strong"


class OrderStatus(StrEnum):
    """Lifecycle status of an order."""

    PENDING = "pending"
    OPEN = "open"
    FILLED = "filled"
    PARTIALLY_FILLED = "partially_filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    EXPIRED = "expired"


# ---------------------------------------------------------------------------
# Base model configuration
# ---------------------------------------------------------------------------

class _BaseModel(BaseModel):
    """Shared base configuration for all domain models."""

    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_default=True,
        validate_assignment=True,
        extra="forbid",
        json_encoders={
            datetime: lambda v: v.isoformat(),
        },
    )


# ---------------------------------------------------------------------------
# Market data models
# ---------------------------------------------------------------------------

class Tick(_BaseModel):
    """A single market tick (bid/ask quote)."""

    symbol: str = Field(..., min_length=1, description="Trading symbol, e.g. XAUUSD")
    bid: float = Field(..., description="Bid price")
    ask: float = Field(..., description="Ask price")
    timestamp: datetime = Field(..., description="UTC timestamp of the tick")
    volume: float | None = Field(
        default=None, ge=0, description="Tick volume if available"
    )

    @field_validator("timestamp")
    @classmethod
    def _validate_timestamp_utc(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise InvalidTimestampError("tick")
        return v.astimezone(UTC)

    @field_validator("bid", "ask")
    @classmethod
    def _validate_price(cls, v: float) -> float:
        if not _is_finite_positive(v):
            raise InvalidPriceError("price", v)
        return v

    @model_validator(mode="after")
    def _validate_bid_ask(self) -> Tick:
        if self.ask <= self.bid:
            raise BidAskError()
        return self

    @property
    def spread(self) -> float:
        """Spread in price units."""
        return self.ask - self.bid

    @property
    def mid(self) -> float:
        """Mid price."""
        return (self.bid + self.ask) / 2.0


class Candle(_BaseModel):
    """A single OHLC candle."""

    symbol: str = Field(..., min_length=1)
    timeframe: str = Field(..., min_length=1, description="e.g. M1, M5, H1, D1")
    open: float = Field(..., description="Open price")
    high: float = Field(..., description="High price")
    low: float = Field(..., description="Low price")
    close: float = Field(..., description="Close price")
    volume: float = Field(..., ge=0, description="Volume")
    timestamp: datetime = Field(..., description="UTC timestamp (candle open time)")
    completed: bool = Field(default=False, description="Whether the candle is closed")

    @field_validator("timestamp")
    @classmethod
    def _validate_timestamp_utc(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise InvalidTimestampError("candle")
        return v.astimezone(UTC)

    @field_validator("open", "high", "low", "close")
    @classmethod
    def _validate_ohlc_price(cls, v: float) -> float:
        if not _is_finite_positive(v):
            raise InvalidPriceError("OHLC price", v)  # noqa: TRY003
        return v

    @model_validator(mode="after")
    def _validate_ohlc_relationships(self) -> Candle:
        if self.high < max(self.open, self.close):
            raise InvalidOHLCError()
        if self.low > min(self.open, self.close):
            raise InvalidOHLCError()
        return self


class SymbolSpecification(_BaseModel):
    """Broker symbol specification for an instrument."""

    symbol: str = Field(..., min_length=1)
    base_symbol: str = Field(..., description="Underlying symbol without suffix")
    digits: int = Field(..., ge=0, description="Number of decimal places for prices")
    point: float = Field(..., gt=0, description="Point size in price units")
    tick_size: float = Field(..., gt=0, description="Minimum price change")
    tick_value: float = Field(..., gt=0, description="Value of one tick in quote currency")
    contract_size: float = Field(..., gt=0, description="Contract size (units per lot)")
    volume_min: float = Field(..., gt=0, description="Minimum trade volume")
    volume_max: float = Field(..., gt=0, description="Maximum trade volume")
    volume_step: float = Field(..., gt=0, description="Volume increment step")
    stop_level: float = Field(..., ge=0, description="Minimum stop distance in points")
    freeze_level: float = Field(..., ge=0, description="Freeze level in points")
    trade_mode: str = Field(..., description="Broker trade mode (full, closeonly, etc.)")
    currency_base: str = Field(..., min_length=3, max_length=3, description="Base currency")
    currency_profit: str = Field(..., min_length=3, max_length=3, description="Profit currency")
    currency_margin: str = Field(..., min_length=3, max_length=3, description="Margin currency")

    @field_validator("volume_max")
    @classmethod
    def _validate_volume_max(cls, v: float, info: ValidationInfo) -> float:
        if "volume_min" in info.data and v <= info.data["volume_min"]:
            raise InvalidVolumeConfigError()
        return v

    @field_validator("volume_step")
    @classmethod
    def _validate_volume_step(cls, v: float, info: ValidationInfo) -> float:
        if "volume_min" in info.data and v > info.data["volume_min"]:
            raise InvalidVolumeConfigError()
        return v

    @property
    def spread_points(self) -> float:
        """Spread in points (derived from tick_size/point when available)."""
        return self.tick_size / self.point if self.point > 0 else 0.0


# ---------------------------------------------------------------------------
# Signal and decision models
# ---------------------------------------------------------------------------

class TradingSignal(_BaseModel):
    """A trading signal produced by a strategy."""

    strategy_name: str = Field(..., min_length=1)
    symbol: str = Field(..., min_length=1)
    direction: TradeDirection
    strength: SignalStrength
    confidence: float = Field(..., ge=0.0, le=1.0, description="Signal confidence 0.0-1.0")
    price: float = Field(..., description="Signal price")
    stop_loss: float | None = Field(default=None, description="Suggested stop loss")
    take_profit: float | None = Field(default=None, description="Suggested take profit")
    timestamp: datetime = Field(..., description="UTC timestamp when signal was generated")
    timeframe: str = Field(..., min_length=1)
    regime: MarketRegime | None = Field(default=None, description="Market regime at signal time")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Additional strategy-specific data")

    @field_validator("timestamp")
    @classmethod
    def _validate_timestamp_utc(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise InvalidTimestampError("signal")
        return v.astimezone(UTC)

    @field_validator("price", "stop_loss", "take_profit")
    @classmethod
    def _validate_price_fields(cls, v: float | None) -> float | None:
        if v is not None and not _is_finite_positive(v):
            raise InvalidPriceError("price", v)
        return v

    @field_validator("confidence", mode="before")
    @classmethod
    def _normalize_confidence(cls, v: Any) -> float:
        """Normalize confidence to 0.0-1.0 before constraint checks."""
        return round(min(max(float(v), 0.0), 1.0), 4)


class RiskDecision(_BaseModel):
    """Result of risk management validation for a proposed trade."""

    approved: bool
    symbol: str = Field(..., min_length=1)
    direction: TradeDirection
    requested_volume: float = Field(..., gt=0)
    approved_volume: float = Field(..., ge=0)
    risk_amount: float = Field(..., ge=0, description="Monetary risk in account currency")
    risk_percent: float = Field(..., ge=0, description="Risk as % of equity")
    stop_loss: float | None = Field(default=None)
    take_profit: float | None = Field(default=None)
    rejection_reason: str | None = Field(
        default=None, description="Reason if not approved"
    )
    checks_passed: list[str] = Field(default_factory=list)
    checks_failed: list[str] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("timestamp")
    @classmethod
    def _validate_timestamp_utc(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise InvalidTimestampError("risk decision")  # noqa: TRY003
        return v.astimezone(UTC)

    @model_validator(mode="after")
    def _validate_consistency(self) -> RiskDecision:
        if self.approved and self.approved_volume <= 0:
            raise RiskDecisionError()
        if not self.approved and self.approved_volume != 0:
            raise RiskDecisionError()
        if not self.approved and not self.rejection_reason:
            raise RiskDecisionError()
        return self


class TradeRecord(_BaseModel):
    """A record of a completed or open trade."""

    trade_id: UUID = Field(default_factory=uuid4)
    symbol: str = Field(..., min_length=1)
    direction: TradeDirection
    volume: float = Field(..., gt=0)
    open_price: float = Field(..., gt=0)
    close_price: float | None = Field(default=None)
    stop_loss: float | None = Field(default=None)
    take_profit: float | None = Field(default=None)
    open_time: datetime = Field(default_factory=lambda: datetime.now(UTC))
    close_time: datetime | None = Field(default=None)
    profit: float | None = Field(default=None, description="Net profit in account currency")
    commission: float = Field(default=0.0, ge=0)
    swap: float = Field(default=0.0)
    status: OrderStatus = Field(default=OrderStatus.OPEN)
    strategy_name: str | None = Field(default=None)
    order_id: str | None = Field(default=None, description="Broker order ticket")
    position_id: str | None = Field(default=None, description="Broker position ticket")
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("open_time", "close_time")
    @classmethod
    def _validate_timestamp_utc(cls, v: datetime | None) -> datetime | None:
        if v is None:
            return None
        if v.tzinfo is None:
            raise InvalidTimestampError("trade")
        return v.astimezone(UTC)

    @field_validator("open_price", "close_price", "stop_loss", "take_profit")
    @classmethod
    def _validate_price_fields(cls, v: float | None) -> float | None:
        if v is not None and not _is_finite_positive(v):
            raise InvalidPriceError("price", v)
        return v

    @model_validator(mode="after")
    def _validate_close_after_open(self) -> TradeRecord:
        if self.close_time is not None and self.close_time < self.open_time:
            raise TradeRecordError()
        if self.close_price is not None and self.status == OrderStatus.OPEN:
            raise TradeRecordError()
        return self

    @property
    def is_open(self) -> bool:
        return self.status in (OrderStatus.OPEN, OrderStatus.PARTIALLY_FILLED)

    @property
    def is_closed(self) -> bool:
        return self.status in (
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
            OrderStatus.REJECTED,
            OrderStatus.EXPIRED,
        )


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def _is_finite_positive(value: float) -> bool:
    """Return True if value is a finite, positive number."""
    try:
        d = Decimal(str(value))
        return d.is_finite() and d > 0
    except Exception:
        return False


def utc_now() -> datetime:
    """Return current UTC datetime."""
    return datetime.now(UTC)