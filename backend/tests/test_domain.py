from app.domain.actions import ActionLog, classify_position_change, merge_actions
from app.domain.alerts import AlertEngine, AlertKind, AlertThresholds
from app.domain.models import AccountSnapshot, Action, ActionKind, Position, RiskLevel, Side, Wallet
from app.domain.risk import liquidation_distance_pct, risk_level

WALLET = Wallet("BTC Flip", "0xabc", is_btc=True)


def position(size: float, coin: str = "BTC", liq: float | None = 50_000.0, mark: float = 100_000.0) -> Position:
    return Position(coin, size, mark, abs(size) * mark, 0.0, liq, 10, abs(size) * mark / 10)


def snapshot(*positions: Position, t: int = 1) -> AccountSnapshot:
    return AccountSnapshot({p.coin: p for p in positions}, 1_000_000.0, t)


def trade(kind: ActionKind, t: int, size: float = 1.0, coin: str = "BTC") -> Action:
    return Action(kind, t, f"ref-{t}-{kind}", size * 100.0, coin, size)


# --- classification ---------------------------------------------------------------------------


def test_classify_position_change_covers_every_transition():
    assert classify_position_change(0, 5) is ActionKind.OPENED
    assert classify_position_change(5, 8) is ActionKind.ADDED
    assert classify_position_change(-5, -8) is ActionKind.ADDED
    assert classify_position_change(5, 2) is ActionKind.REDUCED
    assert classify_position_change(5, 0) is ActionKind.CLOSED
    assert classify_position_change(5, -3) is ActionKind.FLIPPED
    assert classify_position_change(5, 5) is None


def test_partial_fills_merge_into_one_action():
    merged = merge_actions(
        [trade(ActionKind.OPENED, 0), trade(ActionKind.ADDED, 30_000), trade(ActionKind.ADDED, 60_000)],
        window_ms=120_000,
    )
    assert [(a.kind, a.size) for a in merged] == [(ActionKind.OPENED, 3.0)]


def test_shrinking_run_that_ends_flat_reads_closed():
    merged = merge_actions([trade(ActionKind.REDUCED, 0), trade(ActionKind.CLOSED, 1_000)], window_ms=120_000)
    assert [a.kind for a in merged] == [ActionKind.CLOSED]


def test_actions_far_apart_or_of_different_direction_stay_separate():
    merged = merge_actions(
        [trade(ActionKind.ADDED, 0), trade(ActionKind.ADDED, 500_000), trade(ActionKind.REDUCED, 501_000)],
        window_ms=120_000,
    )
    assert [a.kind for a in merged] == [ActionKind.ADDED, ActionKind.ADDED, ActionKind.REDUCED]


def test_action_log_is_idempotent_and_drops_entries_older_than_retention():
    log = ActionLog(retention_ms=1_000)
    first = trade(ActionKind.OPENED, 500)
    assert log.add([first], now_ms=1_000) == [first]
    assert log.add([first], now_ms=1_000) == []
    assert log.recent(now_ms=1_200) == [first]
    assert log.recent(now_ms=2_000) == []


# --- risk -------------------------------------------------------------------------------------


def test_liquidation_distance_is_measured_against_the_position_side():
    assert liquidation_distance_pct(Side.LONG, 100.0, 90.0) == 10.0
    assert liquidation_distance_pct(Side.SHORT, 100.0, 120.0) == 20.0
    assert liquidation_distance_pct(Side.LONG, 100.0, None) is None
    assert liquidation_distance_pct(Side.LONG, 100.0, 105.0) == 0.0


def test_risk_bands():
    assert risk_level(4.0) is RiskLevel.CRITICAL
    assert risk_level(10.0) is RiskLevel.HIGH
    assert risk_level(30.0) is RiskLevel.MEDIUM
    assert risk_level(80.0) is RiskLevel.LOW
    assert risk_level(None) is RiskLevel.NONE


# --- alerts -----------------------------------------------------------------------------------


def engine(**overrides: float) -> AlertEngine:
    return AlertEngine(AlertThresholds(**overrides), started_ms=1_000)


def kinds(alerts) -> list[AlertKind]:
    return [a.kind for a in alerts]


def test_first_snapshot_only_sets_the_baseline():
    assert engine().on_account(WALLET, snapshot(position(10)), {}) == []


def test_open_flip_and_close_alert():
    e = engine()
    e.on_account(WALLET, snapshot(), {})
    assert kinds(e.on_account(WALLET, snapshot(position(10)), {})) == [AlertKind.OPENED]
    assert kinds(e.on_account(WALLET, snapshot(position(-4)), {})) == [AlertKind.FLIPPED]
    assert kinds(e.on_account(WALLET, snapshot(), {})) == [AlertKind.CLOSED]


def test_small_increments_accumulate_against_the_baseline_until_threshold():
    e = engine(size_change_pct=10)
    e.on_account(WALLET, snapshot(position(100)), {})
    for size in (103, 106, 109):
        assert e.on_account(WALLET, snapshot(position(size)), {}) == []
    alerts = e.on_account(WALLET, snapshot(position(111)), {})
    assert kinds(alerts) == [AlertKind.INCREASED]
    assert alerts[0].previous_size == 100
    # The baseline moved to 111, so a further +3% is quiet again.
    assert e.on_account(WALLET, snapshot(position(114)), {}) == []


def test_dust_positions_do_not_alert():
    e = engine(min_notional_usd=10_000)
    e.on_account(WALLET, snapshot(), {})
    assert e.on_account(WALLET, snapshot(position(0.01)), {}) == []  # $1,000 notional


def test_liquidation_state_at_first_sighting_never_pages():
    """A restart must not re-send the alert for a position that was already close to liquidation."""
    for _ in range(2):  # two "process starts"
        assert engine(liq_distance_pct=10).on_liquidation_distance(WALLET, position(10), 4.0, 1) is None


def test_liquidation_alert_fires_once_then_rearms_after_recovery():
    e = engine(liq_distance_pct=10, liq_rearm_pct=15)
    p = position(10)
    assert e.on_liquidation_distance(WALLET, p, 20.0, 0) is None  # first sighting: safe, armed
    assert e.on_liquidation_distance(WALLET, p, 9.0, 1).kind is AlertKind.LIQUIDATION_RISK
    assert e.on_liquidation_distance(WALLET, p, 8.0, 2) is None
    assert e.on_liquidation_distance(WALLET, p, 12.0, 3) is None  # recovered, but not past rearm level
    assert e.on_liquidation_distance(WALLET, p, 9.5, 4) is None
    assert e.on_liquidation_distance(WALLET, p, 16.0, 5) is None  # rearmed
    assert e.on_liquidation_distance(WALLET, p, 9.0, 6) is not None


def test_only_large_transfers_after_startup_alert():
    e = engine(transfer_usd=250_000)
    actions = [
        Action(ActionKind.DEPOSIT, 2_000, "a", 300_000.0),
        Action(ActionKind.WITHDRAWAL, 2_000, "b", 100_000.0),  # too small
        Action(ActionKind.DEPOSIT, 500, "c", 900_000.0),  # before startup (backfill)
        Action(ActionKind.ADDED, 2_000, "d", 900_000.0, "BTC", 9.0),  # not a transfer
    ]
    assert [a.action.ref for a in e.on_new_actions(WALLET, actions)] == ["a"]
