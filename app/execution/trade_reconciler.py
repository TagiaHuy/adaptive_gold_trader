"""TradeReconciler - Reconcile internal state against broker truth.

Compares internal position records with a broker snapshot and reports missing
internal records, orphaned broker positions and mismatched volume/SL/TP.
"""

from __future__ import annotations

from typing import Any

from app.execution.types import SimulatedPosition


class TradeReconciler:
    """Reconciles internal positions with authoritative broker positions."""

    def __init__(self) -> None:
        self._unresolved = False
        self._last: dict[str, list[str]] = {
            "missing_internal_records": [],
            "orphaned_broker_positions": [],
            "mismatched": [],
        }

    @property
    def is_resolved(self) -> bool:
        return not self._unresolved

    @property
    def last_result(self) -> dict[str, list[str]]:
        return self._last

    def reconcile(
        self,
        internal_positions: list[SimulatedPosition],
        broker_positions: list[dict[str, Any]],
    ) -> dict[str, list[str]]:
        """Reconcile and return the discrepancy report."""
        internal = {p.ticket: p for p in internal_positions}
        broker = {str(b.get("ticket")): b for b in broker_positions}

        missing = sorted(set(broker) - set(internal))
        orphaned = sorted(set(internal) - set(broker))

        mismatched: list[str] = []
        for ticket in set(internal) & set(broker):
            position = internal[ticket]
            snap = broker[ticket]
            volume_diff = abs(float(snap.get("volume", position.volume)) - position.volume)
            sl_diff = snap.get("stop_loss") != position.stop_loss
            tp_diff = snap.get("take_profit") != position.take_profit
            if volume_diff > 1e-9 or sl_diff or tp_diff:
                mismatched.append(ticket)

        result = {
            "missing_internal_records": missing,
            "orphaned_broker_positions": orphaned,
            "mismatched": sorted(mismatched),
        }
        self._last = result
        self._unresolved = any(result.values())
        return result
