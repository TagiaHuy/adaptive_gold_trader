"""Execution package.

Exports the OrderBuilder, ExecutionEngine, OrderExecutor protocol,
PaperExecutor, PositionManager, TradeReconciler, and shared types.
"""

from app.execution.execution_engine import ExecutionEngine, OrderExecutor
from app.execution.order_builder import OrderBuilder, OrderValidationError
from app.execution.paper_executor import PaperExecutor
from app.execution.position_manager import PositionManager
from app.execution.trade_reconciler import TradeReconciler
from app.execution.types import (
    ExecutionResult,
    FillingMode,
    OrderRequest,
    SimulatedPosition,
)

__all__ = [
    "ExecutionEngine",
    "OrderExecutor",
    "OrderBuilder",
    "OrderValidationError",
    "PaperExecutor",
    "PositionManager",
    "TradeReconciler",
    "ExecutionResult",
    "FillingMode",
    "OrderRequest",
    "SimulatedPosition",
]
