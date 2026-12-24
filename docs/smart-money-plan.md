# Smart money: plan and data contract

Status: planned, to be built after `feat/sparkline-zh-cn` merges (both touch `live.py`, the
tracker, `views.js` and `i18n.js`).

Goal: use Hyperliquid's leaderboard to (1) find a curated set of consistently profitable directional
traders, (3) show how that set is positioned per coin, and (4) show where each tracked wallet ranks.
Tiered tracking with alerts for leaderboard wallets (option 2) is deliberately out of scope until the
user has seen the cohort.

## Sources (verified live 2026-12-24)

| Data | Source | Size / cost | Cadence |
|---|---|---|---|
| Leaderboard | `GET https://stats-data.hyperliquid.xyz/Mainnet/leaderboard` -> `{"leaderboardRows": [{ethAddress, accountValue, displayName, windowPerformances: [["day"|"week"|"month"|"allTime", {pnl, roi, vlm}]]}]}` | ~48.7k rows, 40 MB uncompressed, ~7 s. Not part of the `/info` weight budget | every 6 h |
| Vaults (to exclude) | `GET https://stats-data.hyperliquid.xyz/Mainnet/vaults` -> `[{summary: {vaultAddress, name, leader, tvl, isClosed, ...}, apr, pnls}]` | 9.5k entries, 14 MB | every 6 h, with the leaderboard |
| Cohort positions | REST `clearinghouseState` per cohort wallet | weight 2 each, 30 wallets = 60 / min | every 60 s |

`userRole` returned 502 on every call during research, so it is **not** used.
All numbers in the leaderboard are strings. `roi` is a fraction (0.124 = 12.4%).

## Cohort selection (pure function, unit-tested)

Keep a row when all hold:

1. `accountValue >= 1_000_000`
2. `month.pnl > 0`
3. real trading: `month.vlm >= 1_000_000`
4. not a market maker: `month.vlm <= 200 * month.pnl`
5. profitable before this month: `allTime.pnl - month.pnl >= 0.5 * month.pnl` (filters one lucky month)
6. not a vault (address not in the vault list)
7. not one of the 6 core wallets

Rank survivors by `month.roi` descending; take the top `SMART_MONEY_COHORT_SIZE` (env, default 30).
On 2026-12-24 this left 254 candidates.

Every 6 h the cohort is recomputed; a wallet that drops out simply stops being polled.

## API additions (`GET /api/dashboard`, `/api/stream`)

```jsonc
{
  "smart_money": {                         // null until the first leaderboard load
    "updated_at_ms": 1798100000000,        // when the leaderboard was fetched
    "cohort_size": 30,
    "candidates": 254,                     // rows that passed the filters before the top-N cut
    "coins": [                             // coins held by >= 3 cohort wallets, by total notional desc
      {
        "coin": "BTC",
        "long_count": 12, "short_count": 5,
        "long_usd": 182000000.0, "short_usd": 41000000.0,
        "net_usd": 141000000.0,            // long_usd - short_usd
        "long_share_pct": 81.6,            // long_usd / (long_usd + short_usd) * 100
        "stance": "long"                   // "long" if long_share_pct >= 65, "short" if <= 35, else "mixed"
      }
    ],
    "wallets": [                           // the cohort, by 30d ROI desc
      {
        "address": "0x...",
        "display_name": "BobbyBigSize",    // null when the leaderboard has none
        "rank_roi_30d": 1,                 // position in this cohort
        "roi_30d_pct": 402.3,
        "pnl_30d_usd": 3910000.0,
        "pnl_all_time_usd": 6230000.0,
        "account_value_usd": 5500000.0,
        "positions": [ { "coin": "BTC", "side": "Long", "notional_usd": 2100000.0, "liq_distance_pct": 31.2 } ],
        "updated_at_ms": 1798100000000     // last clearinghouseState
      }
    ]
  }
}
```

`WalletView` (the 6 core wallets) gains:

```jsonc
"leaderboard": {                           // null if the wallet isn't on the leaderboard yet
  "rank_pnl_30d": 12,                      // rank by month.pnl among ALL leaderboard rows (1 = best)
  "of": 48724,
  "percentile": 99.98,                     // 100 * (1 - (rank - 1) / of)
  "pnl_30d_usd": 12963425.19,
  "roi_30d_pct": 18.4
}
```

## UI

- **Smart-money card** next to the BTC consensus card: per coin, a long/short split bar with counts
  and net USD, coloured by stance. Top 5 coins by notional; the rest under a "more" toggle.
- **Leaderboard view**: a third view in the web dashboard and a fourth tab on mobile, listing the
  cohort (name or short address, 30-day ROI and PnL, account value, current positions). Read-only,
  no alerts.
- **Rank badge** on each core wallet tile: `#12 · 30d`, with a tone:
  - top 1%: good;
  - bottom 10%: bad.

  The detail panel shows the full numbers.
- All strings in en / zhTW / zhCN. Same constraints as before: DOM only via `dom.js`, no innerHTML,
  SonarCloud clean, SW cache bump.

## Telegram (small)

`/smart` replies with the smart-money net positioning for the top 5 coins. No new push alerts.

## Verification

- Tests for: filters (each rule), ranking, the per-coin aggregation and stance thresholds, rank and percentile.
- Live run: cohort size, a hand-checked row, positions arriving for cohort wallets, REST weight.
- Browser: all three languages, desktop and phone, with and without `smart_money`.
