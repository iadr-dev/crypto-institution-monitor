"""Distance-to-liquidation history behind the sparkline."""

import asyncio
import json

from app.config import WALLETS
from app.domain.actions import DAY_MS
from app.domain.alerts import AlertEngine, AlertThresholds
from app.domain.history import CANDLE_INTERVAL_MS, distance_history, distance_trend
from app.domain.models import AccountSnapshot, Candle, DistanceTrend, Position, Side
from app.feeds.demo import DemoFeed
from app.feeds.live import LiveFeed
from app.hyperliquid.parsing import parse_candles
from app.services.tracker import Tracker, now_ms

NOW = 1_798_100_000_000

# Trimmed copy of a real `candleSnapshot` reply.
CANDLE_ROW = {"t": 1798011000000, "T": 1798012799999, "s": "BTC", "i": "30m", "o": "87000.0", "c": "87250.5",
              "h": "87300.0", "l": "86900.0", "v": "12.5", "n": 340}


def candles(*closes: float) -> list[Candle]:
    """Closed candles, oldest first, the newest one interval old."""
    return [Candle(NOW - (len(closes) - i) * CANDLE_INTERVAL_MS, close) for i, close in enumerate(closes)]


def position(coin: str, size: float, liq: float | None) -> Position:
    return Position(coin, size, 100.0, abs(size) * 100.0, 0.0, liq, 5, abs(size) * 20.0)


def test_parse_candles_reads_close_time_and_price_oldest_first_and_skips_malformed_rows():
    older = CANDLE_ROW | {"T": 1798010999999, "c": "86000"}
    parsed = parse_candles([CANDLE_ROW, older, {"c": "1"}])
    assert parsed == [Candle(1798010999999, 86000.0), Candle(1798012799999, 87250.5)]


def test_long_gets_safer_as_price_rises_and_ends_on_the_live_distance():
    history = distance_history(Side.LONG, 80.0, candles(90.0, 100.0), NOW, live_pct=33.3)
    assert [round(p.pct, 2) for p in history.points] == [11.11, 20.0, 33.3]
    assert history.points[-1].t == NOW
    assert history.trend is DistanceTrend.SAFER
    assert history.interval_ms == 1_800_000


def test_short_gets_riskier_as_price_rises():
    history = distance_history(Side.SHORT, 120.0, candles(90.0, 100.0), NOW, live_pct=14.0)
    assert [round(p.pct, 2) for p in history.points] == [33.33, 20.0, 14.0]
    assert history.trend is DistanceTrend.RISKIER


def test_no_liquidation_price_or_no_candles_gives_no_history():
    assert distance_history(Side.LONG, None, candles(90.0), NOW, live_pct=None) is None
    assert distance_history(Side.LONG, 80.0, [], NOW, live_pct=20.0) is None


def test_forming_and_older_than_a_day_candles_are_left_out():
    rows = [Candle(NOW - DAY_MS - 1, 90.0), Candle(NOW - 1000, 100.0), Candle(NOW + 1000, 500.0)]
    history = distance_history(Side.LONG, 80.0, rows, NOW, live_pct=20.0)
    assert [p.t for p in history.points] == [NOW - 1000, NOW]


def test_an_unpriced_candle_is_a_null_point_and_is_skipped_for_the_trend():
    history = distance_history(Side.LONG, 80.0, candles(0.0, 90.0), NOW, live_pct=20.0)
    assert history.points[0].pct is None
    assert history.trend is DistanceTrend.SAFER


def test_trend_needs_more_than_half_a_percentage_point():
    assert distance_trend(10.0, 10.5) is DistanceTrend.FLAT
    assert distance_trend(10.0, 9.5) is DistanceTrend.FLAT
    assert distance_trend(10.0, 10.51) is DistanceTrend.SAFER
    assert distance_trend(10.0, 9.49) is DistanceTrend.RISKIER


def test_live_feed_fetches_each_held_coin_once_and_wallets_share_it():
    class FakeRest:
        def __init__(self):
            self.requests = []

        async def candle_snapshot(self, coin, interval, start_ms, end_ms):
            self.requests.append((coin, interval, end_ms - start_ms))
            return [CANDLE_ROW | {"T": end_ms - 60_000, "c": "90"}]

    tracker = Tracker(WALLETS, AlertEngine(AlertThresholds(), started_ms=0))
    for wallet, size, liq in zip(WALLETS[:2], (1.0, -1.0), (80.0, 120.0), strict=True):
        tracker.apply_account(wallet.address, AccountSnapshot({"BTC": position("BTC", size, liq)}, 1.0, now_ms()))
    tracker.apply_quotes({"BTC": 100.0}, {})
    rest = FakeRest()
    asyncio.run(LiveFeed(tracker, rest, "wss://unused")._refresh_candles())

    assert rest.requests == [("BTC", "30m", DAY_MS)]
    wallets = json.loads(tracker.dashboard_json())["wallets"]
    trends = {w["label"]: w["primary"]["liq_distance_history"]["trend"] for w in wallets if w["primary"]}
    assert trends == {WALLETS[0].label: "safer", WALLETS[1].label: "riskier"}


def test_demo_histories_cover_all_three_trends_and_end_on_the_shown_distance():
    tracker = Tracker(WALLETS, AlertEngine(AlertThresholds(), started_ms=0))
    feed = DemoFeed(tracker, seed=1)
    feed._publish_candles()
    feed._publish()
    positions = [p for w in tracker.dashboard().wallets for p in w.positions]
    assert {p.liq_distance_history.trend for p in positions} == set(DistanceTrend)
    assert all(p.liq_distance_history.points[-1].pct == p.liq_distance_pct for p in positions)
