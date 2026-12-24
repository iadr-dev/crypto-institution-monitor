"""All runtime configuration. Values come from environment variables (or a local `.env` file)."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.domain.alerts import AlertThresholds
from app.domain.models import Wallet

REPO_ROOT = Path(__file__).resolve().parents[2]

WALLETS: tuple[Wallet, ...] = (
    Wallet("BTC Short", "0x218a65e21eddeece7a9df38c6bbdd89f692b7da2", is_btc=True),
    Wallet("BTC Flip", "0xf17ee7727b73d356efcca6156f96e0be27de1332", is_btc=True),
    Wallet("BTC Bottom", "0x5d2822d7cf7f3aeefa3b92826645b5838b75caca", is_btc=True),
    Wallet("Maji", "0x020ca66c30bec2c4fe3861a94e4db4a498a35872"),
    Wallet("ETH New", "0xeeade075ad49c18774e0aee2443633389226ec4d"),
    Wallet("HYPE Top", "0x082e843a431aef031264dc232693dd710aedca88"),
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", REPO_ROOT / ".env"), extra="ignore")

    # Data source
    demo_mode: bool = False
    hl_api_url: str = "https://api.hyperliquid.xyz"
    hl_ws_url: str = "wss://api.hyperliquid.xyz/ws"
    hl_stats_url: str = "https://stats-data.hyperliquid.xyz"  # leaderboard and vault list
    reconcile_interval_s: float = 60.0
    fallback_poll_interval_s: float = 10.0
    rest_weight_budget_per_min: float = 800.0
    smart_money_cohort_size: int = Field(30, ge=1, le=100)  # each member costs 2 weight / min

    # Telegram (bot is disabled when the token is empty)
    telegram_bot_token: SecretStr = SecretStr("")
    telegram_chat_ids: str = ""  # comma-separated chat ids allowed to use the bot and receive alerts

    # Alert thresholds
    alert_size_change_pct: float = 10.0
    alert_liq_distance_pct: float = 10.0
    alert_liq_rearm_pct: float = 15.0
    alert_transfer_usd: float = 250_000.0
    alert_min_notional_usd: float = 10_000.0

    # Web
    public_url: str = ""  # used for the dashboard link in Telegram messages
    web_dir: Path = REPO_ROOT / "web"
    mobile_dir: Path = REPO_ROOT / "mobile"

    # Ops
    data_dir: Path = REPO_ROOT / "data"
    log_level: str = "INFO"

    @property
    def allowed_chat_ids(self) -> frozenset[int]:
        return frozenset(int(part) for part in self.telegram_chat_ids.replace(" ", "").split(",") if part)

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_bot_token.get_secret_value())

    @property
    def alert_thresholds(self) -> AlertThresholds:
        return AlertThresholds(
            size_change_pct=self.alert_size_change_pct,
            liq_distance_pct=self.alert_liq_distance_pct,
            liq_rearm_pct=self.alert_liq_rearm_pct,
            transfer_usd=self.alert_transfer_usd,
            min_notional_usd=self.alert_min_notional_usd,
        )
