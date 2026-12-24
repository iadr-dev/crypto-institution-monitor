# Hyperliquid Whale Monitor

Tracks 6 Hyperliquid whale wallets and shows them in three places:

- **Telegram bot** ([@hl_whale_watch_bot](https://t.me/hl_whale_watch_bot)). Push alerts, plus `/status`, `/btc`, `/alerts on|off` and `/mute`.
- **Web dashboard.** Dark theme, near real-time, sized for desktop and tablet.
- **Mobile PWA.** Phone-first. You can add it to your home screen, and it fits a 320 px screen without sideways scrolling.

Both UIs are available in **English, 繁體中文 (zh-TW) and 简体中文 (zh-CN)**. Switch with the EN / 繁中 / 简中 buttons. The default follows your browser language (zh-TW / zh-HK get 繁中; zh-CN, zh-Hans and plain zh get 简中), and the choice is remembered. Wallet names can be translated too: Maji shows as 麻吉大哥 in both Chinese versions.

| Label | Address | |
|---|---|---|
| BTC Short | `0x218a65e21eddeece7a9df38c6bbdd89f692b7da2` | ₿ highlighted |
| BTC Flip | `0xf17ee7727b73d356efcca6156f96e0be27de1332` | ₿ highlighted |
| BTC Bottom | `0x5d2822d7cf7f3aeefa3b92826645b5838b75caca` | ₿ highlighted |
| Maji | `0x020ca66c30bec2c4fe3861a94e4db4a498a35872` | |
| ETH New | `0xeeade075ad49c18774e0aee2443633389226ec4d` | |
| HYPE Top | `0x082e843a431aef031264dc232693dd710aedca88` | |

Every view shows the same fields for each wallet:

- side (Long, Short or Flat)
- position size
- unrealized PnL
- distance to liquidation, in percent
- the last action in the past 24h
- when the data was last updated

Wallets are sorted with the one closest to liquidation first.

On top of that, each position gets an **entry check** for anyone thinking about copying it. See [Reading the dashboard](#reading-the-dashboard) for what each signal means:

- **Since whale entry:** how far price has moved since the whale got in. "Chasing" means you'd get a worse price than they did.
- **Whale liquidation runway:** how far price can move against them before they are liquidated (uses the exchange **mark** price), with a **24-hour sparkline** in the whale list: green when the distance is growing (safer), red when shrinking (riskier), with a dashed line at the 10% alert level.
- **Funding for this side:** whether holding this side currently pays or receives funding, as %/h and APR.
- **Cost to copy:** estimated slippage to copy at $10k / $100k / $1M, from the live order book.
- **Nearest whale exit:** their stop-loss, take-profit or trailing-stop orders, with distance.
- **Smart money:** a group of 30 consistently profitable traders picked from Hyperliquid's leaderboard, how they are positioned per coin, and a leaderboard **rank badge** on each tracked whale. See [Smart money](#smart-money).
- Plus open-interest share, premium to oracle, the wallet's 7d / 30d / all-time PnL and 30-day win rate, how each trade was executed (taker, maker or TWAP, with fill count), a **BTC consensus** card for the 3 BTC wallets, and a **position-size calculator**.

> **Disclaimer.** This is a monitoring tool only. It reads public on-chain data, which can be delayed, incomplete or wrong. Nothing it shows is financial advice or a recommendation to trade. You are responsible for your own decisions.

---

## 1. Architecture

```
                 Hyperliquid public API
         ┌───────────────┴────────────────┐
   WebSocket (push, ~1 s)          REST /info (bootstrap, reconcile,
   clearinghouseState, userFills,  fallback, slow context: market
   ledger updates, openOrders,     stats 30 s, order books 15 s,
   fastAssetCtxs (mark + mid)      track record 15 min)
         └───────────────┬────────────────┘
                    LiveFeed  (or DemoFeed)
                         │  parsed domain objects
                    ┌────▼─────┐
                    │ Tracker  │  in-memory state, 24h action log,
                    │          │  AlertEngine, versioned view cache
                    └─┬──────┬─┘
            alerts    │      │  dashboard view (rendered once per change)
        ┌─────────────▼┐   ┌─▼──────────────────────────┐
        │ Telegram bot │   │ FastAPI: /api/dashboard,    │
        │ outbox+retry │   │ /api/stream (SSE), static UI│
        └──────────────┘   └──────┬──────────────┬───────┘
                                  │              │
                          Web dashboard /    Mobile PWA /m/
```

- **One process, one service.** The feed, state, bot, API and UIs all run in one Python process. That is one container to deploy, it needs no database, and it costs nothing extra.
- **The WebSocket comes first.** It gives about one second of latency. REST loads the first state at startup, re-checks positions every 60 s, and takes over as a 10 s poll if the WebSocket goes quiet.
- **Alerts come from position changes, not from single fills.** Each position keeps a *baseline* size, and the baseline moves only when an alert fires. If an order fills in 40 small pieces, you still get one "size change" alert once the total change reaches 10%.
- **Browsers get updates over Server-Sent Events (SSE).** The dashboard is serialized once per change, and every client shares that copy. Each client gets at most one update per second. If the stream fails, the page falls back to polling on its own.

### Folder structure

```
backend/
  app/
    main.py              app wiring, service supervisor, static mounts
    web_assets.py        module preloads, content-versioned URLs and the import map
    config.py            env-var settings + the 6 wallets
    domain/              pure logic, no I/O
      models.py          Position, Action, Wallet, MarketContext, OpenOrder, enums
      actions.py         fill classification, partial-fill merging, execution style, 24h log
      alerts.py          alert rules (baselines, hysteresis)
      risk.py            liquidation distance + risk bands
      market.py          move since entry, funding side, order-kind registry
      slippage.py        walk the order book for copy cost
      consensus.py       BTC consensus across the BTC wallets
      track.py           win rate
      views.py           read models rendered by every UI
    hyperliquid/         the only code that knows Hyperliquid's JSON
      parsing.py         raw JSON -> domain types (incl. ledger rules table)
      rest_client.py     /info client, weight budget, retries
      ws_client.py       websocket stream, heartbeat, reconnect
    feeds/
      live.py            WS + REST orchestration
      demo.py            simulated whales for DEMO_MODE
    services/tracker.py  state store + change notification
    telegram/            client (retries) · bot (commands, outbox) · formatting · preferences
    api/routes.py        /api/health, /api/dashboard, /api/stream
  tests/                 115 tests: domain, parsing, intel features, history, smart money, web assets, bot, API
  pyproject.toml, uv.lock  dependencies (managed with uv)
web/                     desktop/tablet dashboard (no build step)
  shared/                shared by web and mobile:
                           api.js (SSE + fallback) · dom.js (safe DOM builder, no HTML strings)
                           views.js (components) · sparkline.js · calculator.js · i18n.js (EN / zh-TW / zh-CN)
                           format.js · theme.css (tokens) · components.css
mobile/                  PWA: index, app.js, manifest, service worker, icons
scripts/start.sh, start.ps1  one-command launchers (backend + web + mobile)
assets/brand/logo.png    master logo; every icon is generated from it
scripts/make_icons.py    regenerates all icons from the logo: uv run scripts/make_icons.py
docs/whale-intel-contract.md  API data contract for the trader features
Dockerfile, railway.json, render.yaml, .env.example
```

---

## 2. Run it locally (5 minutes)

**Quickest way:** from the repo root, run one of these launchers. Each one syncs dependencies with uv, then starts the backend, which also serves the dashboard and the mobile app.

```bash
scripts/start.sh --demo            # Git Bash / macOS / Linux, simulated data
scripts/start.sh                   # live data
scripts/start.sh --dev --port 8080 # auto-reload on code changes, custom port
```

```powershell
.\scripts\start.ps1 -Demo           # Windows PowerShell, simulated data
.\scripts\start.ps1                 # live data
.\scripts\start.ps1 -Dev -Port 8080
```

If PowerShell refuses to run the script, run it once with `powershell -ExecutionPolicy Bypass -File scripts\start.ps1`.

**Manual way:**


You need [uv](https://docs.astral.sh/uv/getting-started/installation/). It installs the right Python (3.12 or newer) for you.

```bash
cd backend
uv sync                                   # creates .venv from pyproject.toml + uv.lock

# Try it with simulated data first (no API calls, alerts fire every ~30 s):
DEMO_MODE=true uv run uvicorn app.main:app --reload
# Windows PowerShell: $env:DEMO_MODE="true"; uv run uvicorn app.main:app --reload

# Then with live data:
uv run uvicorn app.main:app
```

Open these pages:

- <http://localhost:8000/> for the dashboard
- <http://localhost:8000/m/> for the mobile view
- <http://localhost:8000/api/docs> for the API

Run the tests with `uv run pytest`, from inside `backend/`. Add a dependency with `uv add <package>`; this updates `pyproject.toml` and `uv.lock` together.

---

## 3. Create the Telegram bot

The deployed bot is **[@hl_whale_watch_bot](https://t.me/hl_whale_watch_bot)**. It is private: it answers only the chats listed in `TELEGRAM_CHAT_IDS`, and any other chat just gets its own chat id back. To run your own copy, create a bot as below.

1. In Telegram, message **@BotFather** and send `/newbot`. Pick a name. Copy the **token** it gives you, which looks like `123456:ABC-...`.
2. Start the app with `TELEGRAM_BOT_TOKEN` set and `TELEGRAM_CHAT_IDS` left empty.
3. Send `/start` to your bot. It replies with **"Your chat id is 123456789"**.
   - For a group, add the bot to the group and send `/start@YourBot`. Group ids are negative, like `-100…`.
4. Set `TELEGRAM_CHAT_IDS=123456789` and restart. To add more chats, separate the ids with commas.

The bot replies only to chats listed in `TELEGRAM_CHAT_IDS`. Any other chat gets just its own id back and never sees any data.

| Command | What it does |
|---|---|
| `/status` | All wallets, closest to liquidation first |
| `/btc` | Only BTC Short, BTC Flip and BTC Bottom |
| `/alerts on` / `/alerts off` | Push alerts for this chat |
| `/mute BTC Flip` / `/unmute BTC Flip` | Silence one wallet. Loose names work: `btc_flip`, `hype`, or an address prefix |
| `/wallets` | List the wallets with their mute state and explorer links |
| `/smart` | Smart-money net positioning for the top 5 coins |
| `/help` | Show the commands |

| Alert | When it fires |
|---|---|
| 🆕 Opened | A new position appears |
| 📈 📉 Size change | Size moved by at least `ALERT_SIZE_CHANGE_PCT` (10%) since the last alert |
| ✅ Closed | The position went to zero |
| 🔄 Flipped | Long turned short, or short turned long |
| 🚨 Liquidation risk | Distance fell below `ALERT_LIQ_DISTANCE_PCT` (10%). It fires once, then re-arms after the distance recovers above 15% |
| 💰 🏧 Large transfer | A deposit or withdrawal of at least `ALERT_TRANSFER_USD` ($250k) |

Positions under `ALERT_MIN_NOTIONAL_USD` ($10k) never trigger alerts. At startup the app learns the current positions silently, so a restart does not send a burst of "opened" alerts or re-send a liquidation alert for a position that was already close.

Position alerts carry the context you need to judge a copy. Lines appear when the data is available:

```
BTC Short ₿ 📈 increased BTC short 1,000.00 → 1,107.83 BTC (+11%) · $52.68M
Entry $71,628.90 · mark $47,549.00 (+33.6% since entry)
How: aggressive taker · 12 fills
Market: funding +0.0013%/h (receives) · OI share 2.3% · copy $100k ≈ 1.2 bps
Exit: trailing stop, Activation below 37860, retracement 0.5%
⏱ 1.4s after exchange update
```

`/btc` starts with the consensus line, for example `Consensus: SPLIT · long BTC Flip, BTC Bottom · short BTC Short`.

The bot speaks English. The web and mobile UIs are available in EN and zh-TW.

---

## Reading the dashboard

Pick a whale on the left (or tap a card on the phone) to open its detail. **Overview** shows the entry check and the supporting numbers. **Size calculator** sizes a trade against that whale.

| Signal | What it tells you | Good sign | Caution |
|---|---|---|---|
| Since whale entry | Price move since the whale's average entry, signed in their favour | "Better": the price is now better than theirs | "Chasing": they are in profit, you'd enter worse |
| Whale liquidation runway | % move against the whale before liquidation, measured from the exchange **mark** price. It describes the whale's closest-to-liquidation position, whose coin is named if it isn't the main one | Far away, sparkline green | Under 10%, or a red falling sparkline: a liquidation cascade could move price against you |
| Funding for this side | Hourly funding for the whale's side, and the APR | "Receives": you'd be paid to hold | "Pays": holding costs you every hour |
| Cost to copy | Slippage to fill $10k / $100k / $1M on the same side, from the 20-level order book | A few bps | "Book too thin": the visible book can't fill that size |
| Nearest whale exit | Their closest stop-loss, take-profit or trailing stop, and its distance | — | A close stop: the whale may be out soon |
| OI share | The whale's notional as a share of all open interest in that coin | — | Large shares move the market when they close |
| Execution | How the whale's trade filled | TWAP or maker: patient | Taker: urgency, price may already have moved |
| Track record | 7d / 30d / all-time PnL from Hyperliquid, and the 30-day win rate on closed orders (from the most recent 2,000 fills) | — | A losing whale is a counter-signal |

**Position-size calculator** (runs in your browser, nothing is sent anywhere):
- Stop = mark + 80% of the way to the whale's liquidation price, so you're out before they are.
- Size = account × risk % ÷ stop distance, capped at account × leverage.
- Your liquidation price is estimated for isolated margin, with maintenance margin = 1 / (2 × the coin's max leverage) from Hyperliquid's market data.
- It warns when your liquidation would come before your stop or the whale's, when leverage exceeds the coin's limit, when the size can't be filled from the book, and when you'd be chasing.

The **24-hour sparkline** is rebuilt from Hyperliquid's 30-minute price candles and the whale's *current* liquidation price, so it is complete right after a restart. If the whale added margin or resized during the day, the earlier part of the line is an approximation. It always ends at the live value shown beside it.

These are estimates to support your own judgement, not trading advice.

---

## Smart money

Every 6 hours the app downloads Hyperliquid's public leaderboard (about 48,700 accounts) and vault list, and picks a group of **30 traders** (`SMART_MONEY_COHORT_SIZE`) who pass all of these filters:

| Filter | Why |
|---|---|
| Account ≥ $1M | Real size |
| Positive 30-day PnL | Currently winning |
| 30-day volume ≥ $1M | Actually trades (removes accounts whose "PnL" is just assets they hold) |
| Volume ≤ 200 × PnL | Not a market maker |
| Earlier profit ≥ half of this month's | Not one lucky month |
| Not a vault, not one of the 6 tracked whales | Vaults pool many traders; the 6 are shown separately |

About 250 accounts pass; the top 30 by 30-day ROI form the group. Their positions are refreshed every 60 s.

- **Smart-money card** (under BTC consensus): per coin, how many of the 30 are long vs short, net USD, and the lean (long ≥ 65% of notional, short ≤ 35%, otherwise mixed).
- **Leaderboard** tab in the detail panel (and on mobile): the 30, with 30-day ROI and PnL, account value and current positions. Read-only, no alerts.
- **Rank badge** on each tracked whale, e.g. `#13 · 30d`: its rank by 30-day PnL among all leaderboard accounts. Green for the top 1%, red for the bottom 10%.

Past profit is filtered, not guaranteed: a strong month can still be luck. Most leaderboard accounts have no public name, so they show as shortened addresses.

---

## 4. Deploy

The backend has to run as an **always-on** process. It holds a WebSocket open and long-polls Telegram, so it needs a host that never sleeps.

### Option A: Railway (recommended)

1. Push this folder to a GitHub repo. Keep `.env` out of it: it is already in `.gitignore`.
2. On <https://railway.com>, choose **New Project → Deploy from GitHub repo** and pick the repo. Railway reads `railway.json` and builds the `Dockerfile`.
3. Open the service, go to **Variables**, and add:
   - `TELEGRAM_BOT_TOKEN` = your BotFather token
   - `TELEGRAM_CHAT_IDS` = your chat id (see section 3)
   - `PUBLIC_URL` = the URL from the next step
4. Go to **Settings → Networking → Generate Domain**. This gives you a URL like `https://whale-monitor.up.railway.app`. Set it as `PUBLIC_URL`.
5. Railway redeploys automatically. In **Deployments → Logs** you should see `Bootstrap complete for 6 wallets` and then `Websocket connected`.
6. *(Optional)* Mute settings normally reset on every redeploy. To keep them, add a **Volume** mounted at `/srv/data`.

Cost: the service is tiny, about 60–100 MB of RAM and very little CPU. It normally fits inside the Hobby plan's included usage. Check Railway's current pricing page for exact numbers.

### Option B: Render

1. On <https://render.com>, choose **New → Blueprint** and pick the repo. Render reads `render.yaml`.
2. Fill in `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_IDS` and `PUBLIC_URL` when prompted.
3. **Important:** Render's **free** plan *spins the service down after 15 minutes with no inbound traffic*. While it is asleep the bot stops sending alerts, and waking it takes about a minute.
   - For reliable alerts, switch to the **Starter** plan.
   - A free-plan workaround: have a free monitor such as UptimeRobot request `https://<your-app>.onrender.com/api/health` every 5 minutes. That keeps the service awake. It runs against the spirit of the free tier, so it is fine for testing but not something to rely on.

### What about Vercel?

Vercel runs short-lived serverless functions. It cannot keep a WebSocket open or run the Telegram poller, so **the backend can't run there**. The `web/` and `mobile/` folders are static and *could* be hosted on Vercel, but the backend already serves them with nothing extra to set up. Hosting them separately only adds CORS and a second deployment.

### Fly.io / any VPS / Docker host

```bash
docker build -t whale-monitor .
docker run -d --restart unless-stopped -p 8000:8000 \
  -e TELEGRAM_BOT_TOKEN=... -e TELEGRAM_CHAT_IDS=... -e PUBLIC_URL=https://... \
  -v whale-data:/srv/data whale-monitor
```

### Add the mobile app to your home screen

- **iPhone (Safari):** open `https://<your-app>/m/`, tap **Share → Add to Home Screen**.
- **Android (Chrome):** open `https://<your-app>/m/`, tap **⋮ → Install app** (or **Add to Home screen**).

---

## 5. Environment variables

All of them are optional. Locally, copy `.env.example` to `.env` in the repo root: it holds only the four you are likely to set (`DEMO_MODE`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_IDS`, `PUBLIC_URL`). Add any other variable from this table to `.env` when you want to change its default. On Railway or Render, set them in the dashboard.

| Variable | Default | Purpose |
|---|---|---|
| `DEMO_MODE` | `false` | `true` = simulated data, no API calls |
| `TELEGRAM_BOT_TOKEN` | *(empty)* | Bot token. Leave empty to disable the bot |
| `TELEGRAM_CHAT_IDS` | *(empty)* | Comma-separated chat ids allowed to use the bot and receive alerts |
| `PUBLIC_URL` | *(empty)* | Dashboard link added to `/status` replies |
| `ALERT_SIZE_CHANGE_PCT` | `10` | Size-change alert threshold |
| `ALERT_LIQ_DISTANCE_PCT` | `10` | Liquidation-risk alert threshold |
| `ALERT_LIQ_REARM_PCT` | `15` | The distance must recover above this before the liquidation alert can fire again |
| `ALERT_TRANSFER_USD` | `250000` | Large deposit/withdrawal threshold |
| `ALERT_MIN_NOTIONAL_USD` | `10000` | Positions smaller than this never alert |
| `RECONCILE_INTERVAL_S` | `60` | REST position re-check while the WebSocket is healthy |
| `FALLBACK_POLL_INTERVAL_S` | `10` | REST poll interval while the WebSocket is down |
| `REST_WEIGHT_BUDGET_PER_MIN` | `800` | Our own REST budget (Hyperliquid allows 1200 per IP) |
| `SMART_MONEY_COHORT_SIZE` | `30` | How many leaderboard traders the smart-money view follows (1–100). Each costs 2 REST weight per minute |
| `LOG_LEVEL` | `INFO` | `DEBUG` for more detail |
| `DATA_DIR` | `<repo>/data` | Where chat preferences are stored. Mount a volume here |

---

## 6. Polling strategy and rate limits

Hyperliquid allows **1200 request weight per minute per IP**. `clearinghouseState` and `l2Book` cost 2 weight. `metaAndAssetCtxs`, `portfolio`, `frontendOpenOrders`, fill and ledger history cost 20 or more. A WebSocket can carry at most **10 unique users**. We use 6 users and 25 subscriptions on a single connection. Mark prices and the whales' open orders arrive over the WebSocket, so they cost no REST weight.

| Mode | What runs | REST weight/min |
|---|---|---|
| WebSocket healthy (normal) | Position re-check every 60 s, market stats every 30 s, order books for held coins every 15 s, 24h candles for held coins every 5 min, one wallet's track record every 2.5 min, smart-money positions (30 wallets) every 60 s | ~175–215 |
| WebSocket down (fallback) | The above, plus positions every 10 s and fills, ledger and open orders every 60 s | ~500–560 |
| Startup | One-time load of positions, market stats, open orders and 24h of history | ~400 once |

The local budget (`REST_WEIGHT_BUDGET_PER_MIN`, 800) caps the worst case well under the exchange limit.

The leaderboard (40 MB) and vault list (14 MB) come from Hyperliquid's statistics host, outside the REST weight limit, every 6 hours. Parsing them takes about 10 s in a worker thread and briefly raises memory to about 300 MB, which settles back to about 90 MB. Hosts with at least 512 MB of RAM are fine.

**Recommended intervals.** Keep the defaults. Push gives about 1 s latency. In fallback mode, 10 s is the fastest interval that still leaves a 4× margin under the limit, even with other tools on the same IP. A local token bucket (`REST_WEIGHT_BUDGET_PER_MIN`) keeps us from ever triggering a 429.

**Caching.** The dashboard JSON is built once per state change and served to every client from memory. The API marks it `no-store`, so a proxy never serves stale prices. The PWA caches only its app shell, never API data.

**Fast page loads without a build step.** Each page lists every JavaScript module up front (`modulepreload`), so the browser downloads them in parallel instead of discovering them one by one. Only the visitor's language is downloaded, and another is fetched when they switch. On the web dashboard, every CSS/JS URL carries a content version (`?v=…`, a hash of the files). An import map applies it to module imports too, and those URLs are cached for a year. The page itself is re-checked on every load, so a deploy (or a local edit, with no restart needed) changes the version and browsers fetch the new files at once. Measured on a throttled Fast 4G connection: first visit about 1.17 s → 1.0 s to the first whale on screen, repeat visit about 1.18 s → 0.43 s, with 3 requests instead of 15. The mobile app keeps plain URLs because its service worker already serves repeat visits from its own cache.

---

## 7. Keeping Telegram fast and stable

- **Long polling, no webhook.** You don't need a public HTTPS endpoint or certificate, and it works the same on every host. At startup, `deleteWebhook` clears any old webhook, which would otherwise block polling.
- **One outbox for all messages.** Alerts and command replies share a single queue. A burst within 0.5 s is joined into one message per chat, with a 4000-character cap. Messages go out about one second apart, inside Telegram's limit of about 1 message per second per chat.
- **Retries.** On a 429 the bot waits exactly the `retry_after` time Telegram sends back. On 5xx or network errors it backs off exponentially, with jitter, for up to 5 attempts. Errors that can't succeed on retry, such as a blocked bot or a bad chat id, are logged and dropped, so one chat can't stall the others.
- **Supervisor.** If the feed or the bot crashes, it is restarted automatically with capped backoff. A Telegram failure can never block the data path: alert sinks are isolated.
- **Low latency in practice.** A typical delay from on-chain change to Telegram is about 1–2 s: WebSocket push, plus the 0.5 s batch window, plus the send.
- **Run exactly one instance per bot token.** Two instances polling the same token fight over updates and give `409 Conflict`. Keep the Dockerfile's single worker and one replica.

---

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| Dashboard says **Offline** | The backend isn't reachable. Check the platform logs. `GET /api/health` should return JSON |
| Status shows **Degraded** or `rest-fallback` | The WebSocket is down and REST is in use. This is normal for short periods. If it lasts, check the logs for `Websocket dropped` and confirm that outbound WebSockets are allowed |
| `/api/health` says `degraded` | No upstream data in the last 2 minutes. Usually a Hyperliquid outage or a network problem. It recovers on its own |
| Bot doesn't answer | Check that `TELEGRAM_BOT_TOKEN` is right (the logs show `401`), that only one instance is running (`409 Conflict`), and that your chat id is in `TELEGRAM_CHAT_IDS` |
| Bot answers "not authorised" | Add the chat id it shows to `TELEGRAM_CHAT_IDS`, then restart |
| No alerts | Run `/alerts` to check they're ON, and `/wallets` to check mutes. Alerts only fire on *changes* after startup. Lower the thresholds to test, or run with `DEMO_MODE=true` |
| Mutes reset after a deploy | Mount a persistent volume at `/srv/data` (on Railway: Volumes) |
| Render: alerts stop at night | The free plan sleeps. See section 4, option B |
| `HTTP 429` in the logs | Another tool on the same IP is using the shared limit. Lower `REST_WEIGHT_BUDGET_PER_MIN` or raise the intervals |
| PWA shows an old version | Close and reopen the app. The service worker refreshes the shell in the background |
| A wallet shows "No liquidation price" | The position has enough collateral that Hyperliquid reports no liquidation price (common for cross margin with large equity) |

---

## 9. Changing wallets

Edit `WALLETS` in `backend/app/config.py`. Set `is_btc=True` on the wallets you want highlighted. A WebSocket can carry at most 10 tracked wallets.

---

**Risk disclaimer.** This software watches public blockchain data. It does not trade, hold keys or give advice. Liquidation distances are estimates from the reported liquidation price and the current mid price, and real liquidations can happen sooner (mark vs mid price, funding, cross-margin effects). Data may be delayed or missing during outages. Use it at your own risk. Not financial advice.

## License

MIT. See [LICENSE](LICENSE).
