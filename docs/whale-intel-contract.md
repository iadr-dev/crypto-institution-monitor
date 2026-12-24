# Whale-intel features: data contract

The backend and the UI are built in parallel against this document. It is the single source of
truth for field names, units and nullability. Change it first if a field has to change.

Goal: turn "whale did X" into "whale did X, here is how, where they'll exit, whether you're late,
and whether the market can absorb you".

## Sequence

| # | Feature | Owner |
|---|---|---|
| 1 | True mark price + market context (funding, OI, premium, volume) | backend |
| 2 | "Am I chasing?": price move since the whale's entry | backend |
| 3 | Whale exit orders: stop-loss, take-profit, trailing stop | backend |
| 4 | Execution style: taker / maker / TWAP | backend |
| 5 | BTC consensus across the 3 BTC wallets | backend |
| 6 | Track record: PnL 7d / 30d / all-time, win rate | backend |
| 7 | Slippage estimate for copying at $10k / $100k / $1M | backend |
| 8 | Alert latency in Telegram | backend |
| 9 | Position-size calculator | UI (browser only) |
| — | UI/UX redesign, EN / zh-TW i18n for web + mobile | UI |

## Conventions

- All JSON keys are `snake_case`. Money is USD floats. Times are epoch **milliseconds**.
- Percentages are already multiplied by 100 (`2.5` means 2.5%). `bps` are basis points.
- Every new field may be `null` (data not loaded yet, or not applicable). The UI must render a
  neutral placeholder ("—") for `null`, never crash.
- Enum values are lowercase `snake_case` strings and exactly as listed. Display text comes from
  the UI's i18n tables, never from the API string itself.

## `GET /api/dashboard` (and every `/api/stream` frame): additions

### `DashboardView`

```jsonc
{
  "generated_at_ms": 1798088697018,
  "feed": { "mode": "live", "connected": true, "last_message_ms": 1798088696500 },
  "wallets": [ /* WalletView, sorted closest-to-liquidation first (unchanged) */ ],
  "actions": [ /* ActionView, newest first (unchanged) */ ],

  // NEW (feature 5)
  "btc_consensus": {
    "stance": "all_long",            // "all_long" | "all_short" | "split" | "all_flat"
    "long_wallets": ["BTC Flip", "BTC Bottom"],
    "short_wallets": ["BTC Short"],
    "flat_wallets": [],
    "net_btc": 1165.42,             // signed: long minus short, BTC positions only
    "net_usd": 55012345.0           // net_btc * BTC mark price
  }
}
```

`stance` counts only wallets with `is_btc = true` and only their **BTC** position.
`all_long` = every BTC wallet with a BTC position is long and at least one is; same for
`all_short`; `all_flat` = none has a BTC position; otherwise `split`.

### `WalletView`: additions

```jsonc
{
  // ...existing fields unchanged...
  "track_record": {                 // NEW (feature 6); null until first load
    "pnl_7d_usd": -876940.0,        // perp PnL from Hyperliquid `portfolio` (perpWeek)
    "pnl_30d_usd": 12963425.19,     // perpMonth
    "pnl_all_time_usd": 40123456.0, // perpAllTime
    "volume_30d_usd": 16262600.77,  // perpMonth.vlm
    "win_rate_30d_pct": 58.3,       // share of closed orders with closedPnl > 0, last 30d; null if 0 closed
    "closed_trades_30d": 24,        // closing orders (grouped by oid) in the last 30d
    "updated_at_ms": 1798088697018
  }
}
```

### `PositionView`: additions (applies to `primary` and every item in `positions`)

```jsonc
{
  // ...existing fields unchanged...
  "mark_price": 47201.0,            // CHANGED: now the exchange MARK price (what liquidation uses);
                                    // falls back to mid, then implied price. liq_distance_pct,
                                    // risk and unrealized_pnl are all computed from this.
  "mid_price": 47200.5,             // NEW: order-book mid, null if unknown
  "max_leverage": 40,               // NEW: the coin's base max leverage from metaAndAssetCtxs universe (maintenance margin
                                    // = 1 / (2 * max)). NOT the whale's position maxLeverage, which reflects the margin tier
                                    // of a very large position. null if market context isn't loaded yet

  "move_since_entry_pct": 3.2,      // NEW (feature 2). Signed in the POSITION'S favour:
                                    //   long:  (mark - entry) / entry * 100
                                    //   short: (entry - mark) / entry * 100
                                    // > 0: whale is in profit, so copying now means a worse entry
                                    //      than the whale got ("chasing"). < 0: price is better than theirs.

  "market": {                       // NEW (feature 1); null if not loaded
    "funding_rate_hourly_pct": 0.00125, // Hyperliquid funding is paid hourly; 0.00125 = 0.00125%/h
    "funding_apr_pct": 10.95,       // funding_rate_hourly_pct * 24 * 365
    "pays_funding": true,           // true if THIS position currently pays (long & rate>0, or short & rate<0)
    "open_interest_usd": 2299000000.0, // OI in coins * mark
    "oi_share_pct": 2.27,           // this position's notional / open_interest_usd * 100
    "premium_pct": -0.026,          // (mark - oracle) / oracle * 100
    "day_volume_usd": 1827763664.8
  },

  "orders": [                       // NEW (feature 3); [] if none. Sorted by distance_pct, nulls last
    {
      "kind": "trailing_stop",      // "stop_loss" | "take_profit" | "trailing_stop" | "limit"
      "side": "buy",                // "buy" | "sell"
      "size": 1107.0,               // coins
      "trigger_price": null,        // null for trailing stops (exchange reports 0.0) and plain limits
      "limit_price": 41854.0,       // null for market triggers
      "distance_pct": 11.33,        // |reference - mark| / mark * 100, reference = trigger_price
                                    // or limit_price; null if neither is known
      "reduce_only": true,
      "condition": "Activation below 37860, retracement 0.5%, best waiting", // raw exchange text, may be ""
      "placed_at_ms": 1797976465912
    }
  ],

  "slippage": {                     // NEW (feature 7); null if no book yet
    "side": "buy",                  // the side you'd trade to COPY this position (long -> buy)
    "tiers": [
      { "notional_usd": 10000,   "bps": 0.1 },
      { "notional_usd": 100000,  "bps": 0.9 },
      { "notional_usd": 1000000, "bps": null }  // null = the visible 20-level book can't fill it
    ],
    "updated_at_ms": 1798088697018
  },

  "liq_distance_history": {         // NEW: 24h sparkline of distance to liquidation; null if the position
                                    // has no liquidation price or the coin has no candles yet
    "interval_ms": 1800000,         // candle size (30 m)
    "points": [                     // oldest first: one per closed candle in the last 24h (t = candle close
      { "t": 1798011000000, "pct": 12.4 }, // time), then a live point at render time equal to liq_distance_pct.
      { "t": 1798012799999, "pct": null }  // pct may be null for an individual point
    ],
    "trend": "riskier"              // "safer" | "riskier" | "flat": last point minus first, in percentage
  }                                 // points: > +0.5 safer, < -0.5 riskier, else flat
}
```

`liq_distance_history` is an approximation: each past `pct` is the candle close measured against the
position's **current** liquidation price (size or margin changes during the day are not replayed), and
candle closes are trade prices, not mark prices. Only the last point is exact. The UI draws it next to
the wallet's `liq_distance_pct`, using the history of the position that has that closest distance.

Order `kind` mapping from Hyperliquid `orderType`: `"Stop Market"`/`"Stop Limit"` -> `stop_loss`,
`"Take Profit Market"`/`"Take Profit Limit"` -> `take_profit`, `"Trailing Stop Market"` ->
`trailing_stop`, anything non-trigger -> `limit`. Only orders on the **same coin** as the position
are attached to it.

Slippage: walk the `l2Book` side you would take (asks to buy, bids to sell) until the tier's
notional is filled; `bps = (vwap - mid) / mid * 10000` (positive = cost). `null` if the 20 levels
run out first.

### `ActionView`: additions

```jsonc
{
  // ...existing fields unchanged...
  "execution": "taker",   // NEW (feature 4), trade actions only, null for deposits/withdrawals:
                          //   "twap"  any merged fill has a twapId
                          //   "taker" >= 70% of the merged notional crossed the spread (crossed=true)
                          //   "maker" <= 30% crossed
                          //   "mixed" otherwise
  "fills": 12             // NEW: number of fills merged into this action (1 for transfers)
}
```

## Telegram (feature 8 and enrichment), English only

Position alerts (opened / increased / decreased / flipped) gain these lines when the data exists:

```
Entry $47,432 · mark $47,201 (-0.5% since entry)
How: aggressive taker · 12 fills
Market: funding +0.0013%/h (pays) · OI share 1.6% · copy $100k ≈ 0.9 bps
Exit: trailing stop, activation below 37,860
⏱ 1.4s after exchange update
```

`/btc` starts with a consensus line, e.g. `Consensus: SPLIT · long BTC Flip, BTC Bottom · short BTC Short · net +1,165 BTC`.

## Data sources and cadence (verified against the live API)

| Data | Source | Cadence | REST weight / min |
|---|---|---|---|
| Mark + mid, all coins | WS `fastAssetCtxs` (base64, raw DEFLATE, JSON `{coin: {markPx, midPx}}`); replaces `allMids` | push | 0 |
| Funding, OI, premium, volume, oracle | REST `metaAndAssetCtxs` | 30 s | 40 |
| Exit orders | WS `openOrders` per wallet; REST `frontendOpenOrders` at bootstrap and in fallback | push | 0 (fallback: 120 every 60 s) |
| Track record | REST `portfolio` + `userFillsByTime` (30 d) per wallet, staggered | 15 min | ~20 |
| 24h candles | REST `candleSnapshot` (30 m) for coins with an open position, one fetch per coin | 5 min | ~16 for 4 coins |
| Order book | REST `l2Book` for coins with an open position | 15 s | ~16 for 4 coins |

Coins are default-dex perps only: drop keys starting with `@` or `#`, or containing `/` or `:`.
Total websocket subscriptions: 25 (limit 1000), unique users 6 (limit 10).

## Ownership

- **backend/** (incl. demo feed producing every new field, tests): backend agent.
- **web/**, **mobile/** (redesign, i18n, render the new fields, calculator): UI agent.
- **README.md**: the lead, after both land. Don't edit it in either branch.
