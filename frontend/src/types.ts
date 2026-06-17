export interface Position {
  symbol: string
  side: 'BUY' | 'SELL'
  qty: number
  entry_price: number
  stop: number
  target: number
  entry_ts: string
  strategy: string
  reason: string
  last_price: number | null
}

export interface Trade {
  symbol: string
  side: 'BUY' | 'SELL'
  qty: number
  entry_price: number
  exit_price: number
  entry_ts: string
  exit_ts: string
  gross_pnl: number
  costs: number
  net_pnl: number
  exit_reason: string
  strategy: string
  reason: string
}

export interface EquityPoint {
  ts: string
  equity: number
}

export interface PaperState {
  updated_at: string
  cash: number
  equity: number
  day_pnl: number
  halted: boolean
  agent_enabled: boolean
  positions: Position[]
}

export interface PnlSummary {
  trades: number
  net_pnl: number
  gross_pnl: number
  costs: number
}

export interface BacktestMetrics {
  total_trades: number
  win_rate: number
  net_pnl: number
  max_drawdown: number
  sharpe?: number
  profit_factor?: number
  [key: string]: unknown
}

export interface BacktestRun {
  run_id: string
  metrics: BacktestMetrics
}

export interface Candle {
  ts: string
  open: number
  high: number
  low: number
  close: number
  volume: number
}

export interface Instrument {
  sector: string
  strategy: string
}

export interface StrategyConfig {
  instruments: Record<string, Instrument>
  risk: {
    capital: number
    risk_per_trade_pct: number
    max_daily_loss_pct: number
    max_open_positions: number
    square_off: string
  }
}

export interface NewsItem {
  id: string
  source: string
  title: string
  summary: string
  link: string
  published: string
  sentiment: number
  symbols: string[]
  billionaires: string[]
  india_relevance: number
  category: string
}

export interface SignalComponent {
  score: number
  label: string
  detail: string
}

export interface Recommendation {
  id: string
  symbol: string
  side: 'BUY' | 'SELL'
  horizon?: 'INTRADAY' | 'DELIVERY'
  score: number
  confidence: number
  conflicting: boolean
  price: number
  live: boolean
  change_pct: number | null
  stop: number
  target: number
  qty: number
  sector: string
  signals: { technical: SignalComponent; news: SignalComponent; ai: SignalComponent | null }
  headline: string
  source: string
  link: string
  published: string
  rationale: string
  status: 'pending' | 'accepted' | 'rejected'
  decided_qty: number | null
  decided_at: string | null
}

export interface LtpQuote {
  price: number | null
  prev_close: number | null
  change_pct: number | null
  live: boolean
}

export interface FeedStatus {
  running: boolean
  live: boolean
  market_open: boolean
  last_poll: number | null
  error: string | null
}

export interface LtpResponse {
  prices: Record<string, LtpQuote>
  status: FeedStatus
}

export interface PaperPosition {
  id: string
  symbol: string
  side: 'BUY' | 'SELL'
  qty: number
  entry_price: number
  stop: number
  target: number
  entry_ts: string
  headline: string
  last_price?: number
  live?: boolean
  unrealised_pnl?: number
}

export interface ClosedPaperTrade {
  id: string
  symbol: string
  side: 'BUY' | 'SELL'
  qty: number
  entry_price: number
  exit_price: number
  exit_ts: string
  exit_reason: string
  gross_pnl: number
  costs: number
  net_pnl: number
  r_multiple: number
  headline: string
}

export interface Scoreboard {
  trades: number
  wins: number
  win_rate: number
  net_pnl: number
  avg_r: number
  by_reason: Record<string, number>
}

export interface Portfolio {
  open: PaperPosition[]
  closed: ClosedPaperTrade[]
  scoreboard: Scoreboard
  live_marks: number
}

export interface NewsAgent {
  name: string
  kind: string
  needs_key: boolean
  active: boolean
  detail: string
}

export interface ResearchReport {
  symbol: string
  agent: 'openai_web_search' | 'google_news_rss'
  summary: string | null
  citations: { title: string; url: string }[]
  headlines: NewsItem[]
  generated_at?: string
  cached?: boolean
}

export interface RuntimeSettings {
  max_investment: number
  reco_mode: 'agent' | 'quant'
  trading_mode: 'paper' | 'live'
  agent_enabled: boolean
  agent_max_positions: number
  agent_per_trade_budget: number
}

export interface AgentPosition {
  symbol: string
  side: 'BUY' | 'SELL'
  qty: number
  entry_price: number
  stop: number
  target: number
  entry_ts: string
  dry_run: boolean
  last_price: number | null
  live: boolean
  unrealised_pnl: number | null
}

export interface AgentAction {
  ts: string
  kind: 'ENTRY' | 'EXIT' | 'SKIP' | 'HALT'
  symbol: string
  detail: string
}

export interface AgentClosedTrade {
  symbol: string
  side: 'BUY' | 'SELL'
  qty: number
  entry_price: number
  exit_price: number
  exit_reason: string
  net_pnl: number
  exit_ts: string
}

export interface AgentState {
  enabled: boolean
  posture: 'DISABLED' | 'DRYRUN' | 'LIVE'
  market_open: boolean
  halted: boolean
  day: string
  day_pnl: number
  unrealised_pnl: number
  daily_loss_limit: number
  config: {
    max_positions: number
    per_trade_budget: number
    effective_budget: number
    max_investment: number
  }
  open: AgentPosition[]
  closed_today: AgentClosedTrade[]
  actions: AgentAction[]
}

export interface BrokerHolding {
  isin: string
  company_name: string
  exchange: string
  quantity: number
  average_price: number
  close_price: number
  [key: string]: unknown
}

export interface BrokerFunds {
  equity?: {
    total_available_limit?: number
    total_utilised_limit?: number
    total_limit?: number
    totalAvailableLimitDetails?: { cash?: number }
  }
}

export type BrokerRow = Record<string, unknown>

export interface BrokerPortfolio {
  holdings: BrokerHolding[]
  positions: BrokerRow[]
  funds: BrokerFunds
}

export interface BrokerOrders {
  orders: BrokerRow[]
  trades: BrokerRow[]
}

export interface DiscoveryAnalyst {
  strongBuy: number
  buy: number
  hold: number
  sell: number
  strongSell: number
  total: number
  buy_pct: number
}

export interface DiscoveryItem {
  symbol: string
  name: string
  close: number
  score: number
  label: string
  detail: string
  components: {
    momentum_6m_pct: number
    momentum_12_1_pct: number
    above_200dma: boolean
    dist_200dma_pct: number
    pct_off_52w_high: number
    rsi14: number
    ann_volatility_pct: number
  }
  analyst: DiscoveryAnalyst | null
}

export interface Discovery {
  generated_at: string
  source: string
  items: DiscoveryItem[]
}

export interface LiveMessage {
  state?: PaperState
  equity?: EquityPoint[]
  trades?: Trade[]
  error?: string
}

export interface SymbolMatch {
  symbol: string
  name: string
}

export interface Quote {
  symbol: string
  price: number
  prev_close: number | null
  change_pct: number | null
  live: boolean
}

export interface TradeRequest {
  symbol: string
  side: 'BUY' | 'SELL'
  qty: number
  stop?: number
  target?: number
}

export interface LiveStatus {
  enabled: boolean
  dry_run: boolean
  token_present: boolean
  market_open: boolean
}

export type LiveProduct = 'INTRADAY' | 'DELIVERY'

export interface LiveOrderResult {
  dry_run: boolean
  status: string
  symbol: string
  side: string
  qty: number
  product: LiveProduct
  price: number
  limit_price: number
  notional: number
  security_id: string
  order_id: string | null
}
