"""Turning position changes into actions, and keeping a de-duplicated, merged 24h action log."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from app.domain.models import Action, ActionKind

DAY_MS = 24 * 60 * 60 * 1000

_GROWTH = frozenset({ActionKind.OPENED, ActionKind.ADDED})
_SHRINK = frozenset({ActionKind.REDUCED, ActionKind.CLOSED})


def classify_position_change(start: float, end: float) -> ActionKind | None:
    """Name the transition of a signed position size from `start` to `end`."""
    if start == end:
        return None
    if start == 0:
        return ActionKind.OPENED
    if end == 0:
        return ActionKind.CLOSED
    if (start > 0) != (end > 0):
        return ActionKind.FLIPPED
    return ActionKind.ADDED if abs(end) > abs(start) else ActionKind.REDUCED


def merge_actions(actions: Iterable[Action], window_ms: int) -> list[Action]:
    """Collapse runs of partial fills into one action.

    Input must be sorted oldest first. Consecutive trade actions on the same coin that grow
    (Opened/Added) or shrink (Reduced/Closed) the position within `window_ms` of each other merge.
    A growth run keeps its first kind (so "Opened" survives), a shrink run takes its last kind
    (so a run that ends flat reads "Closed").
    """
    merged: list[Action] = []
    for action in actions:
        previous = merged[-1] if merged else None
        if previous is not None and _mergeable(previous, action, window_ms):
            merged[-1] = _combine(previous, action)
        else:
            merged.append(action)
    return merged


def _mergeable(previous: Action, current: Action, window_ms: int) -> bool:
    if previous.coin is None or previous.coin != current.coin:
        return False
    if current.time_ms - previous.time_ms > window_ms:
        return False
    return (previous.kind in _GROWTH and current.kind == ActionKind.ADDED) or (
        previous.kind == ActionKind.REDUCED and current.kind in _SHRINK
    )


def _combine(previous: Action, current: Action) -> Action:
    kind = previous.kind if previous.kind in _GROWTH else current.kind
    return replace(
        previous,
        kind=kind,
        time_ms=current.time_ms,
        usd_value=previous.usd_value + current.usd_value,
        size=(previous.size or 0.0) + (current.size or 0.0),
        crossed_usd=previous.crossed_usd + current.crossed_usd,
        twap=previous.twap or current.twap,
        fills=previous.fills + current.fills,
    )


class ActionLog:
    """Per-wallet rolling log. Idempotent: re-adding an already seen `ref` is a no-op."""

    def __init__(self, retention_ms: int = DAY_MS, merge_window_ms: int = 120_000) -> None:
        self._retention_ms = retention_ms
        self._merge_window_ms = merge_window_ms
        self._by_ref: dict[str, Action] = {}
        self._merged: list[Action] | None = None

    def add(self, actions: Iterable[Action], now_ms: int) -> list[Action]:
        """Store actions inside the retention window; return only those not seen before."""
        cutoff = now_ms - self._retention_ms
        fresh = [a for a in actions if a.time_ms >= cutoff and a.ref not in self._by_ref]
        for action in fresh:
            self._by_ref[action.ref] = action
        if fresh:
            self._merged = None
        return fresh

    def recent(self, now_ms: int) -> list[Action]:
        """Merged actions inside the retention window, newest first."""
        self._prune(now_ms)
        if self._merged is None:
            ordered = sorted(self._by_ref.values(), key=lambda a: a.time_ms)
            self._merged = merge_actions(ordered, self._merge_window_ms)[::-1]
        return self._merged

    def _prune(self, now_ms: int) -> None:
        cutoff = now_ms - self._retention_ms
        stale = [ref for ref, a in self._by_ref.items() if a.time_ms < cutoff]
        for ref in stale:
            del self._by_ref[ref]
        if stale:
            self._merged = None
