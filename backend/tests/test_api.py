from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_demo_mode_serves_dashboard_and_frontends():
    app = create_app(Settings(demo_mode=True, telegram_bot_token=""))
    with TestClient(app) as client:
        dashboard = client.get("/api/dashboard").json()
        assert len(dashboard["wallets"]) == 6
        distances = [w["liq_distance_pct"] for w in dashboard["wallets"] if w["liq_distance_pct"] is not None]
        assert distances == sorted(distances)
        assert client.get("/api/health").json()["feed"] == "demo"
        assert client.get("/").status_code == 200
        # UI files must be revalidated so a deploy never mixes new HTML with cached old JavaScript.
        assert client.get("/app.js").headers["cache-control"] == "no-cache"
        assert client.get("/m/app.js").headers["cache-control"] == "no-cache"
        assert client.get("/m/").status_code == 200
        assert client.get("/m/sw.js").headers["cache-control"] == "no-cache"
        assert client.get("/m/manifest.webmanifest").headers["content-type"].startswith("application/manifest+json")


def test_demo_dashboard_exposes_every_whale_intel_field():
    import time

    app = create_app(Settings(demo_mode=True, telegram_bot_token=""))
    with TestClient(app) as client:
        for _ in range(100):
            dashboard = client.get("/api/dashboard").json()
            primaries = [w["primary"] for w in dashboard["wallets"] if w["primary"]]
            if primaries and all(p["market"] and p["slippage"] for p in primaries) and all(w["track_record"] for w in dashboard["wallets"]):
                break
            time.sleep(0.1)
        assert set(dashboard["btc_consensus"]) == {
            "stance", "long_wallets", "short_wallets", "flat_wallets", "net_btc", "net_usd"
        }
        track = dashboard["wallets"][0]["track_record"]
        assert set(track) == {
            "pnl_7d_usd", "pnl_30d_usd", "pnl_all_time_usd", "volume_30d_usd",
            "win_rate_30d_pct", "closed_trades_30d", "updated_at_ms",
        }
        position = primaries[0]
        assert {"mark_price", "mid_price", "move_since_entry_pct", "market", "orders", "slippage"} <= set(position)
        assert set(position["market"]) == {
            "funding_rate_hourly_pct", "funding_apr_pct", "pays_funding", "open_interest_usd",
            "oi_share_pct", "premium_pct", "day_volume_usd",
        }
        assert set(position["orders"][0]) == {
            "kind", "side", "size", "trigger_price", "limit_price", "distance_pct", "reduce_only",
            "condition", "placed_at_ms",
        }
        assert set(position["slippage"]) == {"side", "tiers", "updated_at_ms"}
        assert set(position["slippage"]["tiers"][0]) == {"notional_usd", "bps"}
        assert {"execution", "fills"} <= set(dashboard["actions"][0])
