"""Smart money: cohort rules, ranking, per-coin positioning, the download parsers and the /smart text."""

import json
import random
from dataclasses import asdict, replace

import pytest

from app.config import WALLETS
from app.domain.alerts import AlertEngine, AlertThresholds
from app.domain.models import AccountSnapshot, Position, PositioningStance, Side
from app.domain.smart_money import (
    CohortPosition,
    LeaderboardRow,
    build_selection,
    coin_positioning,
    is_candidate,
    percentile,
    positioning_stance,
    rank_by_month_pnl,
    select_cohort,
)
from app.feeds.demo_smart import DemoSmartMoney
from app.hyperliquid.parsing import parse_leaderboard, parse_vault_addresses
from app.services.tracker import Tracker
from app.telegram.formatting import smart_money_message

CORE = WALLETS[0].address


def row(address: str = "0xa", **changes) -> LeaderboardRow:
    """A wallet that passes every rule, with room to break one."""
    base = LeaderboardRow(address, None, 5_000_000, 400_000, 0.2, 20_000_000, 900_000)
    return replace(base, **changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"account_value": 1_000_000},
        {"month_volume": 1_000_000},
        {"month_volume": 200 * 400_000},
        {"all_time_pnl": 600_000},
    ],
)
def test_a_row_on_the_edge_of_a_rule_still_qualifies(changes):
    assert is_candidate(row(**changes))


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"account_value": 999_999}, id="small account"),
        pytest.param({"month_pnl": 0, "month_volume": 0}, id="no profit this month"),
        pytest.param({"month_pnl": -1}, id="losing month"),
        pytest.param({"month_volume": 999_999}, id="barely trading"),
        pytest.param({"month_volume": 200 * 400_000 + 1}, id="market maker"),
        pytest.param({"all_time_pnl": 599_999}, id="one lucky month"),
    ],
)
def test_each_rule_rejects_on_its_own(changes):
    assert not is_candidate(row(**changes))


def test_vaults_and_tracked_wallets_never_join_the_cohort():
    rows = [row("0xvault"), row(CORE.lower()), row("0xok")]
    selection = build_selection(rows, frozenset({"0xvault"}), [CORE.upper()], 30, 1)
    assert [trader.address for trader in selection.cohort] == ["0xok"]


def test_cohort_is_the_best_by_30d_roi_cut_to_size():
    rows = [row("0xlow", month_roi=0.1), row("0xtop", month_roi=4.023), row("0xmid", month_roi=0.5)]
    candidates, cohort = select_cohort(rows, frozenset(), 2)
    assert candidates == 3
    assert [(t.address, t.rank_roi_30d) for t in cohort] == [("0xtop", 1), ("0xmid", 2)]
    assert cohort[0].roi_30d_pct == pytest.approx(402.3)


def test_rank_is_by_30d_pnl_among_all_rows():
    rows = [row("0xa", month_pnl=5), row("0xb", month_pnl=-9), row("0xc", month_pnl=50), row("0xd", month_pnl=1)]
    ranks = rank_by_month_pnl(rows, ["0xA", "0xb", "0xmissing"])
    assert {address: (r.rank_pnl_30d, r.of, r.percentile) for address, r in ranks.items()} == {
        "0xa": (2, 4, 75.0),
        "0xb": (4, 4, 25.0),
    }


def test_percentile_of_the_leader_is_100():
    assert percentile(1, 48_724) == 100.0


@pytest.mark.parametrize(
    ("share", "stance"),
    [
        (65.0, PositioningStance.LONG),
        (64.9, PositioningStance.MIXED),
        (35.1, PositioningStance.MIXED),
        (35.0, PositioningStance.SHORT),
    ],
)
def test_stance_thresholds(share, stance):
    assert positioning_stance(share) is stance


def held(coin: str, side: Side, usd: float) -> CohortPosition:
    return CohortPosition(coin, side, usd, None)


def test_coins_need_three_holders_and_sort_by_total_notional():
    positions = [held("ETH", Side.LONG, 1.0)] * 3 + [held("SOL", Side.LONG, 500.0)] * 2
    positions += [held("BTC", Side.LONG, 60.0), held("BTC", Side.LONG, 20.0), held("BTC", Side.SHORT, 20.0)]
    btc, eth = coin_positioning(positions)
    assert asdict(btc) == {
        "coin": "BTC",
        "long_count": 2,
        "short_count": 1,
        "long_usd": 80.0,
        "short_usd": 20.0,
        "net_usd": 60.0,
        "long_share_pct": 80.0,
        "stance": PositioningStance.LONG,
    }
    assert eth.coin == "ETH"


def test_parsers_read_the_download_shapes():
    leaderboard = {
        "leaderboardRows": [
            {
                "ethAddress": "0xABC",
                "accountValue": "1500000.5",
                "displayName": None,
                "windowPerformances": [
                    ["day", {"pnl": "1", "roi": "0", "vlm": "1"}],
                    ["month", {"pnl": "250000", "roi": "0.124", "vlm": "3000000"}],
                    ["allTime", {"pnl": "900000", "roi": "1", "vlm": "9"}],
                ],
            }
        ]
    }
    vaults = [{"summary": {"vaultAddress": "0xDEF", "name": "v"}, "apr": 0.0, "pnls": []}]
    assert parse_leaderboard(json.dumps(leaderboard).encode()) == [
        LeaderboardRow("0xabc", None, 1_500_000.5, 250_000.0, 0.124, 3_000_000.0, 900_000.0)
    ]
    assert parse_vault_addresses(json.dumps(vaults).encode()) == {"0xdef"}


@pytest.mark.parametrize(
    ("parse", "payload"),
    [(parse_leaderboard, b'{"leaderboardRows": []}'), (parse_vault_addresses, b"[]")],
)
def test_an_empty_download_is_an_error_not_an_empty_answer(parse, payload):
    with pytest.raises(ValueError):
        parse(payload)


# --- tracker and Telegram ---------------------------------------------------------------------


def account(coin: str, size: float, price: float) -> AccountSnapshot:
    position = Position(coin, size, price, abs(size) * price, 0.0, price * (0.5 if size > 0 else 1.5), 2, 0.0)
    return AccountSnapshot({coin: position}, 1_000_000, 1_000)


def loaded_tracker() -> Tracker:
    tracker = Tracker(WALLETS, AlertEngine(AlertThresholds(), started_ms=0))
    rows = [row("0xaa", month_roi=0.3, display_name="<Bob>"), row("0xbb"), row("0xcc"), row(CORE.lower(), month_pnl=9e6)]
    tracker.apply_leaderboard(build_selection(rows, frozenset(), [w.address for w in WALLETS], 30, 1_000))
    return tracker


def test_dashboard_carries_cohort_positioning_and_ranks():
    tracker = loaded_tracker()
    tracker.apply_cohort_account("0xaa", account("BTC", 2, 100_000))
    tracker.apply_cohort_account("0xbb", account("BTC", 1, 100_000))
    tracker.apply_cohort_account("0xcc", account("BTC", -1, 100_000))
    data = json.loads(tracker.dashboard_json())
    assert data["smart_money"]["coins"][0]["long_share_pct"] == pytest.approx(75.0)
    assert data["smart_money"]["wallets"][0]["positions"] == [
        {"coin": "BTC", "side": "Long", "notional_usd": 200_000.0, "liq_distance_pct": 50.0}
    ]
    ranks = {w["label"]: w["leaderboard"] for w in data["wallets"]}
    assert ranks[WALLETS[0].label]["rank_pnl_30d"] == 1
    assert ranks[WALLETS[1].label] is None


def test_a_wallet_dropped_from_the_cohort_leaves_the_positioning():
    tracker = loaded_tracker()
    tracker.apply_cohort_account("0xaa", account("BTC", 2, 100_000))
    tracker.apply_leaderboard(build_selection([row("0xbb")], frozenset(), [], 30, 2_000))
    tracker.apply_cohort_account("0xaa", account("BTC", 2, 100_000))  # a reply that was in flight
    assert [w.positions for w in tracker.dashboard().smart_money.wallets] == [[]]


def test_smart_text_before_the_first_leaderboard_load():
    assert "still loading" in smart_money_message(None)


def test_smart_text_says_how_much_is_loaded():
    tracker = loaded_tracker()
    tracker.apply_cohort_account("0xaa", account("BTC", 2, 100_000))
    assert "Positions loaded for 1 of 3 traders" in smart_money_message(tracker.dashboard().smart_money)


def test_smart_text_lists_positioning_per_coin():
    tracker = loaded_tracker()
    for address, size in (("0xaa", 1000), ("0xbb", 500), ("0xcc", -100)):
        tracker.apply_cohort_account(address, account("BTC", size, 100_000))
    text = smart_money_message(tracker.dashboard().smart_money)
    assert "🟢 <b>BTC</b> LONG · 94% long\n2 long $150.00M · 1 short $10.00M · net +$140.00M" in text
    print(text)


def test_demo_data_covers_every_stance_and_badge_tone():
    tracker = Tracker(WALLETS, AlertEngine(AlertThresholds(), started_ms=0))
    demo = DemoSmartMoney(tracker.wallets, random.Random(1))
    tracker.apply_leaderboard(demo.selection(1_000))
    for address, snapshot in demo.accounts({"BTC": 87_000, "ETH": 2_950, "HYPE": 26, "SOL": 125}, 1_000).items():
        tracker.apply_cohort_account(address, snapshot)
    dashboard = tracker.dashboard()
    percentiles = [w.leaderboard.percentile for w in dashboard.wallets if w.leaderboard]
    assert {c.stance for c in dashboard.smart_money.coins} == set(PositioningStance)
    assert len(dashboard.smart_money.coins) > 5
    assert max(percentiles) >= 99
    assert min(percentiles) <= 10
    assert len(percentiles) == len(WALLETS) - 1
