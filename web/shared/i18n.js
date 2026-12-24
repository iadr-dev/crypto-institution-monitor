// EN / Traditional Chinese (Taiwan) / Simplified Chinese messages and the current language, shared by both UIs.
// To add a string: add the same key to `en` and `zhTW`, then call t("key") in code, or put
// data-i18n="key" (text) / data-i18n-aria-label="key" (aria-label) on static markup.
// API enum values never reach the screen: the *Label helpers map them onto fixed keys.
// Wallet display names are `wallet.<lowercase address>` keys (addresses don't change, labels can);
// a wallet without one shows its API label. To name a wallet, add one line to each table.

const LANG_KEY = "whale-monitor.lang";
export const LANGS = ["en", "zh-TW", "zh-CN"];

const en = {
  "wallet.0x020ca66c30bec2c4fe3861a94e4db4a498a35872": "Maji",

  "app.title": "Hyperliquid Whale Monitor",
  "app.name": "Whale Monitor",
  "app.walletCount": "Hyperliquid · {n} wallets",
  "app.openMobile": "On a phone? Open the mobile app →",
  "app.disclaimer":
    "Monitoring tool only. Data from the public Hyperliquid API may be delayed or incomplete. Nothing here is financial advice.",
  "lang.legend": "Language",
  "filter.legend": "Filter wallets",
  "filter.all": "All wallets",
  "filter.btc": "₿ BTC",
  "status.connecting": "Connecting…",
  "status.live": "Live",
  "status.polling": "Polling",
  "status.offline": "Offline",
  "status.degraded": "Degraded",
  "mode.live": "live",
  "mode.demo": "demo",
  "state.offline": "Connection lost. Showing data from {ago}; retrying.",
  "state.unreachable": "Can't reach the server yet. Retrying…",

  "stat.notional": "Tracked notional",
  "stat.pnl": "Net unrealized PnL",
  "stat.closest": "Closest to liquidation",

  "consensus.title": "BTC consensus",
  "consensus.long": "Long",
  "consensus.short": "Short",
  "consensus.flat": "Flat",
  "consensus.net": "Net BTC",
  "consensus.none": "none",
  "stance.all_long": "All long",
  "stance.all_short": "All short",
  "stance.split": "Split",
  "stance.all_flat": "All flat",
  "stance.unknown": "Not loaded",

  "wallets.title": "Whales",
  "wallets.sorted": "Closest to liquidation first",
  "wallets.loading": "Loading wallet data…",
  "wallets.none": "No wallets match this filter.",
  "pos.none": "No open position",
  "pos.entry": "Entry {price}",
  "pos.liq": "Liq {price}",
  "pos.toLiq": "to liq",
  "pos.lev": "{n}x",
  "pos.others": "Also holds {list}",
  "pos.explorer": "Open in explorer",
  "spark.label": "{name} liquidation distance, 24h: {from} → {to}, {trend}",
  "trend.safer": "safer",
  "trend.riskier": "riskier",
  "trend.flat": "flat",

  "side.Long": "Long",
  "side.Short": "Short",
  "side.Flat": "Flat",
  "risk.critical": "Critical",
  "risk.high": "High",
  "risk.medium": "Medium",
  "risk.low": "Low",
  "risk.none": "No liq",

  "chase.worse": "Chasing {pct}",
  "chase.better": "Better {pct}",
  "chase.even": "At entry",
  "chase.worseHint": "Whale is {pct} in profit: copying now gets a worse price than theirs.",
  "chase.betterHint": "Price is {pct} better than the whale's entry.",
  "chase.evenHint": "Price is at the whale's entry.",

  "detail.label": "Selected whale",
  "detail.tabs": "Whale detail view",
  "detail.tabOverview": "Overview",
  "detail.tabCalc": "Size calculator",
  "detail.pick": "Select a whale to see the entry check, exits and cost to copy.",
  "sig.title": "Entry check",
  "sig.sinceEntry": "Since whale entry",
  "sig.runway": "Whale liq runway",
  "sig.funding": "Funding for this side",
  "sig.cost": "Cost to copy $100K",
  "sig.exit": "Nearest whale exit",
  "sec.prices": "Prices",
  "sec.market": "Market",
  "sec.orders": "Whale exit orders",
  "sec.slippage": "Cost to copy",
  "sec.track": "Track record",
  "sec.other": "Other positions",
  "f.entry": "Whale entry",
  "f.mark": "Mark",
  "f.mid": "Mid",
  "f.markMid": "Mark vs mid",
  "f.liq": "Whale liquidation",
  "f.size": "Size",
  "f.upnl": "Unrealized PnL",
  "f.funding": "Funding",
  "f.fundingValue": "{rate}/h",
  "f.apr": "Funding APR",
  "f.pays": "Pays",
  "f.receives": "Receives",
  "f.oi": "Open interest",
  "f.oiShare": "Whale share of OI",
  "f.premium": "Premium to oracle",
  "f.volume": "24h volume",
  "f.pnl7d": "PnL 7d",
  "f.pnl30d": "PnL 30d",
  "f.pnlAll": "PnL all-time",
  "f.vol30d": "Volume 30d",
  "f.winRate": "Win rate 30d",
  "f.trades30d": "Closed trades 30d",
  "f.updated": "Updated {ago}",
  "orders.none": "No exit orders on this coin.",
  "orders.trigger": "Trigger {price}",
  "orders.limit": "Limit {price}",
  "orders.away": "{pct} away",
  "orders.reduceOnly": "Reduce-only",
  "orders.placed": "Placed {ago}",
  "orderKind.stop_loss": "Stop loss",
  "orderKind.take_profit": "Take profit",
  "orderKind.trailing_stop": "Trailing stop",
  "orderKind.limit": "Limit",
  "orderKind.unknown": "Order",
  "tradeSide.buy": "Buy",
  "tradeSide.sell": "Sell",
  "tradeSide.unknown": "—",
  "slip.side": "Copying means you {side}.",
  "slip.bps": "{bps} bps",
  "slip.thin": "Book too thin",
  "slip.none": "No order book yet.",

  "log.title": "24h activity",
  "log.count": "{n} events",
  "log.none": "No activity in the last 24 hours.",
  "log.fills": "{n} fills",
  "kind.Opened": "Opened",
  "kind.Added": "Added",
  "kind.Reduced": "Reduced",
  "kind.Closed": "Closed",
  "kind.Flipped": "Flipped",
  "kind.Deposit": "Deposit",
  "kind.Withdrawal": "Withdrawal",
  "kind.unknown": "Other",
  "exec.taker": "Taker",
  "exec.maker": "Maker",
  "exec.twap": "TWAP",
  "exec.mixed": "Mixed",
  "action.none": "No activity in 24h",
  "action.last": "Last: {kind} {coin} {usd} · {ago}",

  "calc.title": "Position-size calculator",
  "calc.subtitle": "Estimate only, not advice. Calculated in your browser.",
  "calc.wallet": "Copy wallet",
  "calc.account": "Account size (USD)",
  "calc.risk": "Risk per trade (%)",
  "calc.leverage": "Leverage (x)",
  "calc.noWallet": "No whale has an open position to size against.",
  "calc.selectedFlat": "{name} has no open position right now. Pick a whale with a position to size against.",
  "calc.noLiq": "This position has no liquidation price, so there is no automatic stop.",
  "calc.liqReached": "The mark price has already reached this whale's liquidation price, so there is no safe stop to size against.",
  "calc.invalid": "Enter an account size, a risk above 0 and a leverage of at least 1.",
  "calc.size": "Suggested size",
  "calc.margin": "Margin used",
  "calc.stop": "Stop price",
  "calc.stopHint": "{pct} from mark, before the whale's liquidation at {liq}",
  "calc.yourLiq": "Your est. liquidation",
  "calc.riskAmount": "Loss at stop",
  "calc.entry": "Entry (mark)",
  "calc.slip": "Est. slippage",
  "calc.method":
    "Stop sits 80% of the way from mark to the whale's liquidation. Size = risk ÷ stop distance, capped at account × leverage. Your liquidation assumes isolated margin and Hyperliquid's maintenance margin (half the initial margin at the coin's max leverage).",
  "calc.warnMaxLev": "Above {n}x, the max leverage for this coin.",
  "calc.warnLiqBeforeWhale": "Your liquidation ({you}) comes before the whale's ({whale}). Lower your leverage.",
  "calc.warnLiqBeforeStop": "You would be liquidated before your stop triggers. Lower your leverage.",
  "calc.warnCapped": "Capped by leverage: the loss at your stop is {usd}, below your target.",
  "calc.warnThin": "The visible order book can't fill {usd}; expect heavy slippage or a partial fill.",
  "calc.warnBeyond": "{usd} is above the largest measured tier ({tier}); slippage is unknown.",
  "calc.warnChasing": "You'd enter {pct} worse than the whale.",
  "calc.use": "Size this trade",

  "tab.sections": "Sections",
  "tab.wallets": "Whales",
  "tab.activity": "Activity",
  "tab.calc": "Calculator",

  "ago.s": "{n}s ago",
  "ago.m": "{n}m ago",
  "ago.h": "{h}h {m}m ago",
  "ago.d": "{n}d ago",
};

const zhTW = {
  "wallet.0x020ca66c30bec2c4fe3861a94e4db4a498a35872": "麻吉大哥",

  "app.title": "Hyperliquid 巨鯨監控",
  "app.name": "巨鯨監控",
  "app.walletCount": "Hyperliquid · {n} 個錢包",
  "app.openMobile": "用手機嗎？開啟行動版 App →",
  "app.disclaimer": "僅供監控用途。資料來自 Hyperliquid 公開 API，可能延遲或不完整。本站內容不構成任何投資建議。",
  "lang.legend": "語言",
  "filter.legend": "篩選錢包",
  "filter.all": "全部錢包",
  "filter.btc": "₿ BTC",
  "status.connecting": "連線中…",
  "status.live": "即時",
  "status.polling": "輪詢中",
  "status.offline": "離線",
  "status.degraded": "訊號不穩",
  "mode.live": "實盤",
  "mode.demo": "示範",
  "state.offline": "連線中斷，顯示的是{ago}的資料，正在重試。",
  "state.unreachable": "暫時無法連上伺服器，正在重試…",

  "stat.notional": "追蹤總名目價值",
  "stat.pnl": "淨未實現盈虧",
  "stat.closest": "最接近強平",

  "consensus.title": "BTC 共識",
  "consensus.long": "多單",
  "consensus.short": "空單",
  "consensus.flat": "空手",
  "consensus.net": "淨 BTC 部位",
  "consensus.none": "無",
  "stance.all_long": "一致做多",
  "stance.all_short": "一致做空",
  "stance.split": "多空分歧",
  "stance.all_flat": "全數空手",
  "stance.unknown": "尚未載入",

  "wallets.title": "巨鯨",
  "wallets.sorted": "最接近強平者在前",
  "wallets.loading": "載入錢包資料中…",
  "wallets.none": "沒有符合篩選條件的錢包。",
  "pos.none": "目前無持倉",
  "pos.entry": "進場 {price}",
  "pos.liq": "強平 {price}",
  "pos.toLiq": "距強平",
  "pos.lev": "{n} 倍",
  "pos.others": "另持有 {list}",
  "pos.explorer": "在瀏覽器中查看",
  "spark.label": "{name}：24 小時距強平 {from} → {to}，{trend}",
  "trend.safer": "趨於安全",
  "trend.riskier": "風險升高",
  "trend.flat": "大致持平",

  "side.Long": "多單",
  "side.Short": "空單",
  "side.Flat": "空手",
  "risk.critical": "極危險",
  "risk.high": "高",
  "risk.medium": "中",
  "risk.low": "低",
  "risk.none": "無強平",

  "chase.worse": "追價 {pct}",
  "chase.better": "較佳 {pct}",
  "chase.even": "接近進場價",
  "chase.worseHint": "巨鯨已獲利 {pct}：現在跟單的價格比巨鯨差。",
  "chase.betterHint": "目前價格比巨鯨進場價好 {pct}。",
  "chase.evenHint": "目前價格與巨鯨進場價相近。",

  "detail.label": "所選巨鯨",
  "detail.tabs": "巨鯨詳情檢視",
  "detail.tabOverview": "概覽",
  "detail.tabCalc": "倉位大小試算",
  "detail.pick": "選擇一個巨鯨，查看進場檢查、出場掛單與跟單成本。",
  "sig.title": "進場檢查",
  "sig.sinceEntry": "距巨鯨進場",
  "sig.runway": "巨鯨距強平",
  "sig.funding": "此方向資金費率",
  "sig.cost": "跟單 $10萬 成本",
  "sig.exit": "最近的巨鯨出場單",
  "sec.prices": "價格",
  "sec.market": "市場",
  "sec.orders": "巨鯨出場掛單",
  "sec.slippage": "跟單成本",
  "sec.track": "歷史績效",
  "sec.other": "其他持倉",
  "f.entry": "巨鯨進場價",
  "f.mark": "標記價格",
  "f.mid": "中間價",
  "f.markMid": "標記價 vs 中間價",
  "f.liq": "巨鯨強平價",
  "f.size": "部位",
  "f.upnl": "未實現盈虧",
  "f.funding": "資金費率",
  "f.fundingValue": "{rate}/時",
  "f.apr": "資金費率年化",
  "f.pays": "支付",
  "f.receives": "收取",
  "f.oi": "未平倉量",
  "f.oiShare": "巨鯨占未平倉比",
  "f.premium": "相對預言機溢價",
  "f.volume": "24 小時成交量",
  "f.pnl7d": "7 日盈虧",
  "f.pnl30d": "30 日盈虧",
  "f.pnlAll": "累計盈虧",
  "f.vol30d": "30 日成交量",
  "f.winRate": "30 日勝率",
  "f.trades30d": "30 日平倉筆數",
  "f.updated": "{ago}更新",
  "orders.none": "此幣種沒有出場掛單。",
  "orders.trigger": "觸發 {price}",
  "orders.limit": "限價 {price}",
  "orders.away": "距離 {pct}",
  "orders.reduceOnly": "只減倉",
  "orders.placed": "{ago}下單",
  "orderKind.stop_loss": "止損",
  "orderKind.take_profit": "止盈",
  "orderKind.trailing_stop": "追蹤止損",
  "orderKind.limit": "限價單",
  "orderKind.unknown": "掛單",
  "tradeSide.buy": "買入",
  "tradeSide.sell": "賣出",
  "tradeSide.unknown": "—",
  "slip.side": "跟單需要{side}。",
  "slip.bps": "{bps} 基點",
  "slip.thin": "掛單簿深度不足",
  "slip.none": "尚無掛單簿資料。",

  "log.title": "24 小時動態",
  "log.count": "{n} 筆",
  "log.none": "過去 24 小時沒有動態。",
  "log.fills": "{n} 筆成交",
  "kind.Opened": "開倉",
  "kind.Added": "加倉",
  "kind.Reduced": "減倉",
  "kind.Closed": "平倉",
  "kind.Flipped": "反手",
  "kind.Deposit": "入金",
  "kind.Withdrawal": "出金",
  "kind.unknown": "其他",
  "exec.taker": "吃單",
  "exec.maker": "掛單",
  "exec.twap": "TWAP 分批",
  "exec.mixed": "混合",
  "action.none": "24 小時內無動作",
  "action.last": "最近：{kind} {coin} {usd} · {ago}",

  "calc.title": "倉位大小試算",
  "calc.subtitle": "僅為估算，非投資建議。全程在你的瀏覽器內計算。",
  "calc.wallet": "跟單錢包",
  "calc.account": "帳戶資金（USD）",
  "calc.risk": "單筆風險（%）",
  "calc.leverage": "槓桿（倍）",
  "calc.noWallet": "目前沒有可試算的持倉。",
  "calc.selectedFlat": "{name} 目前沒有持倉，請選擇有持倉的巨鯨來試算。",
  "calc.noLiq": "此持倉沒有強平價，無法自動設定止損。",
  "calc.liqReached": "標記價格已觸及此巨鯨的強平價，沒有安全的止損位可供試算。",
  "calc.invalid": "請輸入帳戶資金、大於 0 的風險比例，以及至少 1 倍的槓桿。",
  "calc.size": "建議倉位",
  "calc.margin": "所需保證金",
  "calc.stop": "止損價",
  "calc.stopHint": "距標記價 {pct}，位於巨鯨強平價 {liq} 之前",
  "calc.yourLiq": "你的預估強平價",
  "calc.riskAmount": "觸及止損虧損",
  "calc.entry": "進場（標記價）",
  "calc.slip": "預估滑價",
  "calc.method":
    "止損設在標記價到巨鯨強平價距離的 80% 處。倉位 = 風險金額 ÷ 止損距離，上限為帳戶資金 × 槓桿。你的強平價以逐倉估算，維持保證金採 Hyperliquid 規則（該幣種最高槓桿下初始保證金的一半）。",
  "calc.warnMaxLev": "超過此幣種最高槓桿 {n} 倍。",
  "calc.warnLiqBeforeWhale": "你的強平價（{you}）會比巨鯨（{whale}）更早觸發，請降低槓桿。",
  "calc.warnLiqBeforeStop": "止損觸發前你就會被強平，請降低槓桿。",
  "calc.warnCapped": "受槓桿上限限制：觸及止損的虧損為 {usd}，低於你設定的風險。",
  "calc.warnThin": "目前可見掛單簿無法吃下 {usd}，可能大幅滑價或僅部分成交。",
  "calc.warnBeyond": "{usd} 超過最大估算級距（{tier}），滑價未知。",
  "calc.warnChasing": "你的進場價會比巨鯨差 {pct}。",
  "calc.use": "試算此倉位",

  "tab.sections": "分頁",
  "tab.wallets": "巨鯨",
  "tab.activity": "動態",
  "tab.calc": "試算",

  "ago.s": "{n} 秒前",
  "ago.m": "{n} 分鐘前",
  "ago.h": "{h} 小時 {m} 分前",
  "ago.d": "{n} 天前",
};

const zhCN = {
  "wallet.0x020ca66c30bec2c4fe3861a94e4db4a498a35872": "麻吉大哥",

  "app.title": "Hyperliquid 巨鲸监控",
  "app.name": "巨鲸监控",
  "app.walletCount": "Hyperliquid · {n} 个钱包",
  "app.openMobile": "用手机访问？打开手机版应用 →",
  "app.disclaimer": "仅供监控用途。数据来自 Hyperliquid 公开 API，可能延迟或不完整。本站内容不构成任何投资建议。",
  "lang.legend": "语言",
  "filter.legend": "筛选钱包",
  "filter.all": "全部钱包",
  "filter.btc": "₿ BTC",
  "status.connecting": "连接中…",
  "status.live": "实时",
  "status.polling": "轮询中",
  "status.offline": "离线",
  "status.degraded": "连接不稳定",
  "mode.live": "实盘",
  "mode.demo": "演示",
  "state.offline": "连接中断，显示的是{ago}的数据，正在重试。",
  "state.unreachable": "暂时无法连接服务器，正在重试…",

  "stat.notional": "跟踪名义价值总额",
  "stat.pnl": "未实现盈亏合计",
  "stat.closest": "最接近强平",

  "consensus.title": "BTC 共识",
  "consensus.long": "多单",
  "consensus.short": "空单",
  "consensus.flat": "空仓",
  "consensus.net": "BTC 净仓位",
  "consensus.none": "无",
  "stance.all_long": "一致做多",
  "stance.all_short": "一致做空",
  "stance.split": "多空分歧",
  "stance.all_flat": "全部空仓",
  "stance.unknown": "暂未加载",

  "wallets.title": "巨鲸",
  "wallets.sorted": "按距强平由近到远排序",
  "wallets.loading": "加载钱包数据中…",
  "wallets.none": "没有符合筛选条件的钱包。",
  "pos.none": "暂无持仓",
  "pos.entry": "开仓价 {price}",
  "pos.liq": "强平 {price}",
  "pos.toLiq": "距强平",
  "pos.lev": "{n} 倍",
  "pos.others": "另持有 {list}",
  "pos.explorer": "在区块浏览器中查看",
  "spark.label": "{name}：24 小时距强平 {from} → {to}，{trend}",
  "trend.safer": "趋于安全",
  "trend.riskier": "风险升高",
  "trend.flat": "大致持平",

  "side.Long": "多单",
  "side.Short": "空单",
  "side.Flat": "空仓",
  "risk.critical": "极危险",
  "risk.high": "高",
  "risk.medium": "中",
  "risk.low": "低",
  "risk.none": "无强平价",

  "chase.worse": "追价 {pct}",
  "chase.better": "更优 {pct}",
  "chase.even": "接近开仓价",
  "chase.worseHint": "巨鲸已浮盈 {pct}：现在跟单的成交价比巨鲸差。",
  "chase.betterHint": "当前价格比巨鲸开仓价更优 {pct}。",
  "chase.evenHint": "当前价格与巨鲸开仓价相近。",

  "detail.label": "所选巨鲸",
  "detail.tabs": "巨鲸详情视图",
  "detail.tabOverview": "概览",
  "detail.tabCalc": "仓位计算器",
  "detail.pick": "选择一个巨鲸，查看入场检查、离场挂单与跟单成本。",
  "sig.title": "入场检查",
  "sig.sinceEntry": "相对巨鲸开仓价",
  "sig.runway": "巨鲸距强平",
  "sig.funding": "此方向资金费率",
  "sig.cost": "跟单 $10万 成本",
  "sig.exit": "最近的巨鲸离场单",
  "sec.prices": "价格",
  "sec.market": "市场",
  "sec.orders": "巨鲸离场挂单",
  "sec.slippage": "跟单成本",
  "sec.track": "历史战绩",
  "sec.other": "其他持仓",
  "f.entry": "巨鲸开仓价",
  "f.mark": "标记价格",
  "f.mid": "中间价",
  "f.markMid": "标记价与中间价偏差",
  "f.liq": "巨鲸强平价",
  "f.size": "仓位",
  "f.upnl": "未实现盈亏",
  "f.funding": "资金费率",
  "f.fundingValue": "{rate}/小时",
  "f.apr": "资金费率年化",
  "f.pays": "支付",
  "f.receives": "收取",
  "f.oi": "持仓量",
  "f.oiShare": "巨鲸占持仓量比例",
  "f.premium": "相对预言机价格溢价",
  "f.volume": "24 小时成交额",
  "f.pnl7d": "7 日盈亏",
  "f.pnl30d": "30 日盈亏",
  "f.pnlAll": "累计盈亏",
  "f.vol30d": "30 日成交额",
  "f.winRate": "30 日胜率",
  "f.trades30d": "30 日平仓笔数",
  "f.updated": "更新于 {ago}",
  "orders.none": "此币种没有离场挂单。",
  "orders.trigger": "触发 {price}",
  "orders.limit": "限价 {price}",
  "orders.away": "距离 {pct}",
  "orders.reduceOnly": "只减仓",
  "orders.placed": "下单于 {ago}",
  "orderKind.stop_loss": "止损",
  "orderKind.take_profit": "止盈",
  "orderKind.trailing_stop": "移动止损",
  "orderKind.limit": "限价单",
  "orderKind.unknown": "订单",
  "tradeSide.buy": "买入",
  "tradeSide.sell": "卖出",
  "tradeSide.unknown": "—",
  "slip.side": "跟单需要{side}。",
  "slip.bps": "{bps} 基点",
  "slip.thin": "盘口深度不足",
  "slip.none": "暂无订单簿数据。",

  "log.title": "24 小时动态",
  "log.count": "{n} 笔",
  "log.none": "过去 24 小时没有动态。",
  "log.fills": "{n} 笔成交",
  "kind.Opened": "开仓",
  "kind.Added": "加仓",
  "kind.Reduced": "减仓",
  "kind.Closed": "平仓",
  "kind.Flipped": "反手",
  "kind.Deposit": "充值",
  "kind.Withdrawal": "提现",
  "kind.unknown": "其他",
  "exec.taker": "吃单",
  "exec.maker": "挂单",
  "exec.twap": "TWAP 拆单",
  "exec.mixed": "混合成交",
  "action.none": "24 小时内无操作",
  "action.last": "最近：{kind} {coin} {usd} · {ago}",

  "calc.title": "仓位计算器",
  "calc.subtitle": "仅为估算，不构成投资建议。全部在你的浏览器内计算。",
  "calc.wallet": "跟单钱包",
  "calc.account": "账户资金（USD）",
  "calc.risk": "单笔风险（%）",
  "calc.leverage": "杠杆（倍）",
  "calc.noWallet": "当前没有可供计算的持仓。",
  "calc.selectedFlat": "{name} 当前没有持仓，请选择有持仓的巨鲸进行计算。",
  "calc.noLiq": "该持仓没有强平价，无法自动设置止损。",
  "calc.liqReached": "标记价格已触及该巨鲸的强平价，没有安全的止损位可供计算。",
  "calc.invalid": "请输入账户资金、大于 0 的风险比例，以及至少 1 倍的杠杆。",
  "calc.size": "建议仓位",
  "calc.margin": "所需保证金",
  "calc.stop": "止损价",
  "calc.stopHint": "距标记价 {pct}，位于巨鲸强平价 {liq} 之前",
  "calc.yourLiq": "你的预估强平价",
  "calc.riskAmount": "止损时亏损",
  "calc.entry": "入场（标记价）",
  "calc.slip": "预估滑点",
  "calc.method": "止损设在标记价到巨鲸强平价距离的 80% 处。仓位 = 风险金额 ÷ 止损距离，上限为账户资金 × 杠杆。你的强平价按逐仓估算，维持保证金按 Hyperliquid 规则计算（该币种最高杠杆下初始保证金的一半）。",
  "calc.warnMaxLev": "超过此币种最高杠杆 {n} 倍。",
  "calc.warnLiqBeforeWhale": "你的强平价（{you}）会比巨鲸（{whale}）更早触发，请降低杠杆。",
  "calc.warnLiqBeforeStop": "止损触发前你就会被强平，请降低杠杆。",
  "calc.warnCapped": "受杠杆上限限制：触及止损的亏损为 {usd}，低于你设定的风险。",
  "calc.warnThin": "当前可见盘口无法吃下 {usd}，可能出现较大滑点或仅部分成交。",
  "calc.warnBeyond": "{usd} 超过已测算的最大档位（{tier}），滑点未知。",
  "calc.warnChasing": "你的开仓价会比巨鲸差 {pct}。",
  "calc.use": "计算此仓位",

  "tab.sections": "分页",
  "tab.wallets": "巨鲸",
  "tab.activity": "动态",
  "tab.calc": "计算器",

  "ago.s": "{n} 秒前",
  "ago.m": "{n} 分钟前",
  "ago.h": "{h} 小时 {m} 分钟前",
  "ago.d": "{n} 天前",
};

// Exported for scripts/check_i18n.mjs, which keeps the three tables in step.
export const MESSAGES = { en, "zh-TW": zhTW, "zh-CN": zhCN };
const LOCALE = { en: "en-US", "zh-TW": "zh-TW", "zh-CN": "zh-CN" };

const TRADITIONAL_REGIONS = new Set(["tw", "hk", "mo"]);
const SIMPLIFIED_REGIONS = new Set(["cn", "sg"]);

/** The first preferred language: Chinese by script, else by region (bare "zh" is Simplified); English otherwise. */
export function detectLang(languages = navigator.languages ?? [navigator.language]) {
  const [language, ...subtags] = String(languages[0] ?? "").toLowerCase().split("-");
  if (language !== "zh") return "en";
  if (subtags.includes("hant")) return "zh-TW";
  if (subtags.includes("hans")) return "zh-CN";
  if (subtags.some((tag) => TRADITIONAL_REGIONS.has(tag))) return "zh-TW";
  return !subtags.length || subtags.some((tag) => SIMPLIFIED_REGIONS.has(tag)) ? "zh-CN" : "en";
}

function storedLang() {
  const saved = localStorage.getItem(LANG_KEY);
  return LANGS.includes(saved) ? saved : null;
}

let current = storedLang() ?? detectLang();
const listeners = new Set();

export const getLang = () => current;
/** BCP 47 locale for Intl formatters. */
export const locale = () => LOCALE[current];

export function setLang(lang) {
  if (!LANGS.includes(lang) || lang === current) return;
  current = lang;
  localStorage.setItem(LANG_KEY, lang);
  listeners.forEach((fn) => fn(lang));
}

export function onLangChange(fn) {
  listeners.add(fn);
}

/** Message for `key` in the current language, with {name} placeholders filled from `vars`. */
export function t(key, vars = {}) {
  const template = MESSAGES[current][key] ?? en[key] ?? key;
  return template.replaceAll(/\{(\w+)\}/g, (_, name) => String(vars[name] ?? ""));
}

/** Translate static markup and set <html lang> and the document title. */
export function translateStatic(root = document) {
  document.documentElement.lang = current;
  document.title = t(root.documentElement?.dataset.titleKey ?? "app.title");
  root.querySelectorAll("[data-i18n]").forEach((el) => {
    el.textContent = t(el.dataset.i18n);
  });
  root.querySelectorAll("[data-i18n-aria-label]").forEach((el) => {
    el.setAttribute("aria-label", t(el.dataset.i18nAriaLabel));
  });
}

// --- wallet names ------------------------------------------------------------------------------

/** The wallet's display name in the current language, else its API label. */
export function walletName(wallet) {
  const key = `wallet.${String(wallet?.address ?? "").toLowerCase()}`;
  return MESSAGES[current][key] ?? wallet?.label ?? "";
}

/** Same, where the API only gives a label (activity log, consensus lists): resolved through the dashboard's wallets. */
export function walletNameByLabel(label, wallets) {
  const wallet = Array.isArray(wallets) ? wallets.find((w) => w.label === label) : null;
  return walletName(wallet ?? { label });
}

// --- API enums -> labels ----------------------------------------------------------------------
// Fixed allow-lists, so an unexpected API string gets a neutral label instead of being shown.

const pick = (prefix, allowed, value, fallback) => t(`${prefix}.${allowed.includes(value) ? value : fallback}`);

export const sideLabel = (side) => pick("side", ["Long", "Short", "Flat"], side, "Flat");
export const riskLabel = (risk) => pick("risk", ["critical", "high", "medium", "low", "none"], risk, "none");
export const kindLabel = (kind) =>
  pick("kind", ["Opened", "Added", "Reduced", "Closed", "Flipped", "Deposit", "Withdrawal"], kind, "unknown");
export const executionLabel = (value) => pick("exec", ["taker", "maker", "twap", "mixed"], value, "mixed");
export const orderKindLabel = (kind) =>
  pick("orderKind", ["stop_loss", "take_profit", "trailing_stop", "limit"], kind, "unknown");
export const tradeSideLabel = (side) => pick("tradeSide", ["buy", "sell"], side, "unknown");
export const TRENDS = new Set(["safer", "riskier", "flat"]);
export const trendLabel = (trend) => t(`trend.${TRENDS.has(trend) ? trend : "flat"}`);
export const stanceLabel = (stance) =>
  pick("stance", ["all_long", "all_short", "split", "all_flat"], stance, "unknown");
export const modeLabel = (mode) => (mode === "live" || mode === "demo" ? t(`mode.${mode}`) : "");
