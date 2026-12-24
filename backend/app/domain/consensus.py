"""Do the BTC wallets agree? Pure function over wallet views."""

from __future__ import annotations

from collections.abc import Iterable

from app.domain.models import ConsensusStance, Side
from app.domain.views import BtcConsensus, WalletView

BTC = "BTC"


def btc_consensus(wallets: Iterable[WalletView]) -> BtcConsensus:
    longs: list[str] = []
    shorts: list[str] = []
    flats: list[str] = []
    net_btc = net_usd = 0.0
    for wallet in wallets:
        if not wallet.is_btc:
            continue
        position = next((p for p in wallet.positions if p.coin == BTC), None)
        if position is None:
            flats.append(wallet.label)
            continue
        sign = 1.0 if position.side is Side.LONG else -1.0
        (longs if sign > 0 else shorts).append(wallet.label)
        net_btc += sign * position.size
        net_usd += sign * position.notional_usd
    return BtcConsensus(_stance(bool(longs), bool(shorts)), longs, shorts, flats, net_btc, net_usd)


def _stance(has_long: bool, has_short: bool) -> ConsensusStance:
    if has_long and has_short:
        return ConsensusStance.SPLIT
    if has_long:
        return ConsensusStance.ALL_LONG
    if has_short:
        return ConsensusStance.ALL_SHORT
    return ConsensusStance.ALL_FLAT
