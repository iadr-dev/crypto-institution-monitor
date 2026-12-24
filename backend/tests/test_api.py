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
