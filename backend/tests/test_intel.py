"""Whale-intel maths and read models: execution style, slippage, consensus, entry-chasing, funding, enriched alerts."""

from app.domain.actions import merge_actions
from app.domain.alerts import Alert, AlertKind
from app.domain.consensus import btc_consensus
from app.domain.market import classify_execution, funding_apr_pct, move_since_entry_pct, pays_funding
from app.domain.models import (
    AccountSnapshot,
    Action,
    ActionKind,
    BookLevel,
    ConsensusStance,
    ExecutionStyle,
    MarketContext,
    OpenOrder,
    OrderBook,
    OrderKind,
    OrderSide,
    Position,
    Side,
    Wallet,
)
from app.domain.slippage import copy_slippage, walk_book
from app.domain.views import ViewContext, build_action_view, build_position_view, build_wallet_view
from app.telegram.formatting import alert_message, consensus_line

WALLET = Wallet("BTC Short", "0xabc", is_btc=True)


def position(size: float, entry: float = 100.0, coin: str = "BTC", liq: float | None = None) -> Position:
    return Position(coin, size, entry, abs(size) * entry, 0.0, liq, 10, abs(size) * entry / 10)


# --- execution style --------------------------------------------------------------------------


def test_execution_classification_thresholds():
    assert classify_execution(0, 1000, twap=True) is ExecutionStyle.TWAP
    assert classify_execution(1000, 1000, twap=False) is ExecutionStyle.TAKER
    assert classify_execution(700, 1000, twap=False) is ExecutionStyle.TAKER  # boundary is inclusive
    assert classify_execution(300, 1000, twap=False) is ExecutionStyle.MAKER
    assert classify_execution(0, 1000, twap=False) is ExecutionStyle.MAKER
    assert classify_execution(500, 1000, twap=False) is ExecutionStyle.MIXED
    assert classify_execution(0, 0, twap=False) is ExecutionStyle.MIXED


def test_merging_fills_sums_crossed_notional_fills_and_keeps_any_twap():
    first = Action(ActionKind.OPENED, 0, "a", 1000.0, "BTC", 10.0, crossed_usd=1000.0, fills=2)
    second = Action(ActionKind.ADDED, 10, "b", 1000.0, "BTC", 10.0, crossed_usd=0.0, twap=True, fills=3)
    (merged,) = merge_actions([first, second], window_ms=120_000)
    assert (merged.crossed_usd, merged.fills, merged.twap, merged.usd_value) == (1000.0, 5, True, 2000.0)
    view = build_action_view(WALLET, merged)
    assert (view.execution, view.fills) == ("twap", 5)


def test_transfers_have_no_execution_style():
    view = build_action_view(WALLET, Action(ActionKind.DEPOSIT, 0, "d", 5e5))
    assert (view.execution, view.fills) == (None, 1)


# --- slippage ---------------------------------------------------------------------------------

ASKS = [BookLevel(101.0, 100.0), BookLevel(102.0, 100.0)]  # $10,100 then $10,200 deep


def test_walk_book_within_the_first_level_costs_the_touch_distance():
    assert round(walk_book(ASKS, 5_000, mid=100.0, buying=True), 6) == 100.0  # 1% above mid = 100 bps


def test_walk_book_blends_levels_into_a_vwap():
    bps = walk_book(ASKS, 15_100, mid=100.0, buying=True)
    coins = 100.0 + 5_000 / 102.0
    assert round(bps, 6) == round((15_100 / coins - 100.0) / 100.0 * 10_000, 6)


def test_walk_book_returns_none_when_the_visible_book_is_too_thin():
    assert walk_book(ASKS, 25_000, mid=100.0, buying=True) is None


def test_selling_slippage_is_positive_cost_below_mid():
    bids = [BookLevel(99.0, 1000.0)]
    assert round(walk_book(bids, 1_000, mid=100.0, buying=False), 6) == 100.0


def test_copy_slippage_uses_the_side_you_would_trade_with_null_for_unfillable_tiers():
    book = OrderBook("BTC", bids=(BookLevel(99.0, 1.0),), asks=(BookLevel(101.0, 500.0),), time_ms=1)
    buying, tiers = copy_slippage(book, Side.LONG)
    assert buying is True
    assert [t for t, _ in tiers] == [10_000, 100_000, 1_000_000]
    assert tiers[0][1] is not None
    assert tiers[1][1] is None
    assert tiers[2][1] is None
    selling, _ = copy_slippage(book, Side.SHORT)
    assert selling is False
    assert copy_slippage(OrderBook("BTC", (), (), 1), Side.LONG) is None


# --- consensus --------------------------------------------------------------------------------


def wallet_view(label: str, size: float, is_btc: bool = True, coin: str = "BTC"):
    positions = [position(size, coin=coin)] if size else []
    account = AccountSnapshot({p.coin: p for p in positions}, 1e6, 1)
    return build_wallet_view(Wallet(label, label, is_btc), account, ViewContext(), [])


def test_consensus_stances():
    def stance(*sizes: float) -> ConsensusStance:
        views = [wallet_view(f"w{i}", s) for i, s in enumerate(sizes)]
        return btc_consensus(views).stance

    assert stance(10, 5, 1) is ConsensusStance.ALL_LONG
    assert stance(-10, -5, 0) is ConsensusStance.ALL_SHORT  # a flat wallet does not break agreement
    assert stance(10, -5, 1) is ConsensusStance.SPLIT
    assert stance(0, 0, 0) is ConsensusStance.ALL_FLAT


def test_consensus_sums_signed_btc_and_ignores_other_coins_and_wallets():
    views = [
        wallet_view("BTC Flip", 310.0),
        wallet_view("BTC Short", -450.0),
        wallet_view("Maji", 999.0, is_btc=False),
        wallet_view("BTC Eth", 5.0, coin="ETH"),  # a BTC-tagged wallet whose only position is not BTC
    ]
    result = btc_consensus(views)
    assert result.long_wallets == ["BTC Flip"]
    assert result.short_wallets == ["BTC Short"]
    assert result.flat_wallets == ["BTC Eth"]
    assert result.net_btc == -140.0
    assert result.net_usd == -140.0 * 100.0
    line = consensus_line(result)
    for expected in ("SPLIT", "long BTC Flip", "short BTC Short", "net -140 BTC"):
        assert expected in line


# --- position views ---------------------------------------------------------------------------


def test_move_since_entry_is_signed_in_the_positions_favour():
    assert move_since_entry_pct(Side.LONG, 100.0, 103.2) == 3.2000000000000028
    assert move_since_entry_pct(Side.LONG, 100.0, 95.0) == -5.0  # long: lower price is a better entry for a copier
    assert move_since_entry_pct(Side.SHORT, 100.0, 96.0) == 4.0
    assert move_since_entry_pct(Side.SHORT, 100.0, 105.0) == -5.0
    assert move_since_entry_pct(Side.FLAT, 100.0, 105.0) is None
    assert move_since_entry_pct(Side.LONG, 0.0, 105.0) is None


def test_pays_funding_depends_on_side_and_rate_sign():
    assert pays_funding(Side.LONG, 0.0001)
    assert not pays_funding(Side.LONG, -0.0001)
    assert pays_funding(Side.SHORT, -0.0001)
    assert not pays_funding(Side.SHORT, 0.0001)
    assert not pays_funding(Side.LONG, 0.0)
    assert round(funding_apr_pct(0.00125), 4) == 10.95


def test_mark_price_wins_over_mid_and_drives_liq_distance_and_pnl():
    pos = position(10, entry=100.0, liq=80.0)
    ctx = ViewContext(marks={"BTC": 110.0}, mids={"BTC": 109.0})
    view = build_position_view(pos, ctx)
    assert (view.mark_price, view.mid_price) == (110.0, 109.0)
    assert round(view.liq_distance_pct, 4) == round(30 / 110 * 100, 4)
    assert view.unrealized_pnl == 100.0
    mid_only = build_position_view(pos, ViewContext(mids={"BTC": 109.0}))
    assert mid_only.mark_price == 109.0
    implied = build_position_view(pos, ViewContext())
    assert (implied.mark_price, implied.mid_price) == (100.0, None)


def test_market_orders_and_slippage_attach_to_the_position():
    pos = position(10, entry=100.0, liq=80.0)
    market = MarketContext(funding_rate=0.0000125, open_interest=1_000.0, oracle_price=110.0, day_volume_usd=5e6)
    orders = (
        OpenOrder("BTC", OrderSide.SELL, 10, OrderKind.TAKE_PROFIT, 130.0, None, True, "", 1),
        OpenOrder("BTC", OrderSide.SELL, 10, OrderKind.STOP_LOSS, 90.0, None, True, "", 2),
        OpenOrder("BTC", OrderSide.SELL, 10, OrderKind.TRAILING_STOP, None, None, True, "", 3),
        OpenOrder("ETH", OrderSide.SELL, 1, OrderKind.STOP_LOSS, 1.0, None, True, "", 4),
    )
    book = OrderBook("BTC", (BookLevel(99.0, 1e3),), (BookLevel(101.0, 1e3),), time_ms=5)
    ctx = ViewContext(marks={"BTC": 100.0}, market={"BTC": market}, books={"BTC": book})
    view = build_position_view(pos, ctx, orders)

    assert [o.kind for o in view.orders] == [OrderKind.STOP_LOSS, OrderKind.TAKE_PROFIT, OrderKind.TRAILING_STOP]
    assert [o.distance_pct for o in view.orders] == [10.0, 30.0, None]  # nearest first, unknown last
    assert view.market.pays_funding is True
    assert round(view.market.funding_rate_hourly_pct, 6) == 0.00125
    assert view.market.open_interest_usd == 100_000.0
    assert view.market.oi_share_pct == 1.0  # $1,000 notional of $100,000 OI
    assert round(view.market.premium_pct, 4) == round(-10 / 110 * 100, 4)
    assert view.slippage.side is OrderSide.BUY
    assert view.slippage.updated_at_ms == 5
    assert [t.bps for t in view.slippage.tiers][0] == 100.0
    assert view.slippage.tiers[2].bps is None


# --- telegram ---------------------------------------------------------------------------------


def test_position_alert_carries_entry_how_market_and_exit_lines():
    pos = position(-12.0, entry=47_432.0, liq=60_000.0)
    market = MarketContext(0.0000125, 1_000.0, 47_200.0, 1e9)
    trailing = OpenOrder(
        "BTC", OrderSide.BUY, 12.0, OrderKind.TRAILING_STOP, None, 41_854.0, True,
        "Activation below 37860, retracement 0.5%, best waiting", 1,
    )
    book = OrderBook("BTC", (BookLevel(47_200.0, 100.0),), (BookLevel(47_201.0, 100.0),), time_ms=1)
    ctx = ViewContext(marks={"BTC": 47_201.0}, market={"BTC": market}, books={"BTC": book})
    view = build_position_view(pos, ctx, [trailing])
    trade = build_action_view(WALLET, Action(ActionKind.OPENED, 0, "t", 5e5, "BTC", 12.0, crossed_usd=5e5, fills=12))
    alert = Alert(AlertKind.OPENED, WALLET, 1_000, coin="BTC", size=-12.0, usd_value=5e5, position=view, trade=trade)

    text = alert_message(alert, latency_ms=1_400)
    assert "Entry $47,432 · mark $47,201 (+0.5% since entry)" in text  # short, price fell: in profit
    assert "How: aggressive taker · 12 fills" in text
    for expected in ("Market: funding +0.0013%/h", "OI share", "copy $100k"):
        assert expected in text
    assert "(pays)" not in text  # a short receives positive funding
    assert "Exit: trailing stop, activation below 37,860" in text
    assert "⏱ 1.4s after exchange update" in text


def test_alert_without_context_still_renders_without_extra_lines():
    alert = Alert(AlertKind.OPENED, WALLET, 0, coin="BTC", size=1, usd_value=1e6)
    text = alert_message(alert, latency_ms=2_000)
    assert "Entry" not in text
    assert "Exit:" not in text
    assert "⏱ 2.0s" in text
    closed = Alert(AlertKind.CLOSED, WALLET, 0, coin="BTC", previous_size=-1)
    assert "⏱" not in alert_message(closed, latency_ms=2_000)


# --- tracker: enrichment wiring ---------------------------------------------------------------


def test_tracker_enriches_a_position_alert_with_live_context():
    from app.domain.alerts import AlertEngine, AlertThresholds
    from app.services.tracker import Tracker, now_ms

    tracker = Tracker([WALLET], AlertEngine(AlertThresholds(), started_ms=0))
    received: list[Alert] = []
    tracker.add_alert_sink(received.append)
    tracker.apply_account(WALLET.address, AccountSnapshot({}, 1e6, 1))  # learn the empty baseline
    tracker.apply_quotes({"BTC": 100.0}, {"BTC": 99.9})
    tracker.apply_market({"BTC": MarketContext(0.00001, 1000.0, 100.0, 1e6)})
    tracker.apply_orders(
        WALLET.address, [OpenOrder("BTC", OrderSide.BUY, 5.0, OrderKind.STOP_LOSS, 110.0, None, True, "", 1)]
    )
    started = now_ms()
    tracker.apply_actions(
        WALLET.address,
        [Action(ActionKind.OPENED, started, "f1", 1000.0, "BTC", 10.0, crossed_usd=1000.0, fills=4)],
    )
    tracker.apply_account(WALLET.address, AccountSnapshot({"BTC": position(-1000.0, entry=100.0)}, 1e6, started))

    (alert,) = received
    assert alert.position.mark_price == 100.0
    assert alert.position.orders[0].kind is OrderKind.STOP_LOSS
    assert (alert.trade.execution, alert.trade.fills) == ("taker", 4)
    dashboard = tracker.dashboard()
    assert dashboard.btc_consensus.stance is ConsensusStance.ALL_SHORT
    assert dashboard.wallets[0].primary.market.pays_funding is False


def test_track_record_win_rate_uses_only_the_last_30_days():
    """Stats come from the most recent fills; anything older than 30 days is ignored."""
    import asyncio

    from app.config import WALLETS
    from app.domain.alerts import AlertEngine, AlertThresholds
    from app.feeds.live import TRACK_WINDOW_MS, LiveFeed
    from app.services.tracker import Tracker, now_ms

    now = now_ms()

    def closing_fill(oid: int, pnl: str, age_ms: int) -> dict:
        return {"coin": "BTC", "px": "100", "sz": "1", "side": "A", "time": now - age_ms, "startPosition": "1",
                "dir": "Close Long", "closedPnl": pnl, "oid": oid, "tid": oid, "crossed": True}

    class FakeRest:
        async def portfolio(self, user):
            return []

        async def recent_fills(self, user):
            return [closing_fill(1, "50", 60_000), closing_fill(2, "-10", 120_000),
                    closing_fill(3, "-999", TRACK_WINDOW_MS + 60_000)]  # older than the window

    tracker = Tracker(WALLETS, AlertEngine(AlertThresholds(), started_ms=0))
    feed = LiveFeed(tracker, FakeRest(), "wss://unused")
    address = WALLETS[0].address
    asyncio.run(feed._refresh_track_record(address))
    record = next(w for w in tracker.dashboard().wallets if w.address == address).track_record
    assert record.closed_trades_30d == 2
    assert record.win_rate_30d_pct == 50.0


def test_demo_closes_positions_whose_mark_crosses_liquidation():
    """The demo must never show a live position past its own liquidation price."""
    from app.config import WALLETS
    from app.domain.alerts import AlertEngine, AlertThresholds
    from app.feeds.demo import DemoFeed
    from app.services.tracker import Tracker

    tracker = Tracker(WALLETS, AlertEngine(AlertThresholds(), started_ms=0))
    feed = DemoFeed(tracker, seed=7)
    feed._walk_prices()
    hype_top = next(w for w in WALLETS if w.label == "HYPE Top").address
    sim = feed._books[hype_top][0]
    feed._marks[sim.coin] = sim.liquidation_price() * 0.99  # long, price now below its liquidation
    feed._liquidate_breached()
    assert feed._books[hype_top] == []
