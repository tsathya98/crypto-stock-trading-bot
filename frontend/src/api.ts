import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import type {
  BacktestRun,
  Candle,
  EquityPoint,
  LiveMessage,
  LiveOrderResult,
  LiveStatus,
  LtpResponse,
  NewsAgent,
  NewsItem,
  PaperState,
  BrokerOrders,
  BrokerPortfolio,
  Discovery,
  PnlSummary,
  Portfolio,
  Quote,
  Recommendation,
  ResearchReport,
  RuntimeSettings,
  AgentState,
  StrategyConfig,
  SymbolMatch,
  Trade,
  TradeRequest,
} from './types'

const get = async <T>(path: string): Promise<T> => {
  const res = await fetch(`/api${path}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}: ${path}`)
  return res.json()
}

export const useHealth = () =>
  useQuery({
    queryKey: ['health'],
    queryFn: () => get<{ status: string }>('/health'),
    refetchInterval: 10_000,
  })

export const usePaperState = () =>
  useQuery({
    queryKey: ['positions'],
    queryFn: () => get<PaperState>('/positions'),
    refetchInterval: 5_000,
    retry: false,
  })

export const useTrades = () =>
  useQuery({
    queryKey: ['trades'],
    queryFn: () => get<Trade[]>('/trades'),
    refetchInterval: 5_000,
  })

export const usePnl = () =>
  useQuery({
    queryKey: ['pnl'],
    queryFn: () => get<PnlSummary>('/pnl'),
    refetchInterval: 5_000,
  })

export const useEquityCurve = () =>
  useQuery({
    queryKey: ['equity-curve'],
    queryFn: () => get<EquityPoint[]>('/equity-curve'),
    refetchInterval: 5_000,
  })

export const useBacktests = () =>
  useQuery({
    queryKey: ['backtests'],
    queryFn: () => get<BacktestRun[]>('/backtests'),
  })

export const useBacktestTrades = (runId: string | null) =>
  useQuery({
    queryKey: ['backtest-trades', runId],
    queryFn: () => get<Trade[]>(`/backtests/${runId}/trades`),
    enabled: !!runId,
  })

export const useBacktestEquity = (runId: string | null) =>
  useQuery({
    queryKey: ['backtest-equity', runId],
    queryFn: () => get<EquityPoint[]>(`/backtests/${runId}/equity`),
    enabled: !!runId,
  })

export const useCandles = (symbol: string, interval = '5m') =>
  useQuery({
    queryKey: ['candles', symbol, interval],
    queryFn: () => get<Candle[]>(`/candles/${encodeURIComponent(symbol)}?interval=${interval}&limit=300`),
    refetchInterval: 30_000,
    staleTime: 20_000,
  })

export const useStrategyConfig = () =>
  useQuery({
    queryKey: ['strategies'],
    queryFn: () => get<StrategyConfig>('/strategies'),
    staleTime: Infinity,
  })

export const useNews = (limit = 60) =>
  useQuery({
    queryKey: ['news', limit],
    queryFn: () => get<NewsItem[]>(`/news?limit=${limit}`),
    refetchInterval: 120_000,
    staleTime: 60_000,
  })

export const useBillionaireNews = (limit = 20) =>
  useQuery({
    queryKey: ['news-billionaires', limit],
    queryFn: () => get<NewsItem[]>(`/news/billionaires?limit=${limit}`),
    refetchInterval: 120_000,
    staleTime: 60_000,
  })

export const useRecommendations = () =>
  useQuery({
    queryKey: ['recommendations'],
    queryFn: () => get<Recommendation[]>('/recommendations'),
    refetchInterval: 120_000,
  })

export const useLtp = () =>
  useQuery({
    queryKey: ['ltp'],
    queryFn: () => get<LtpResponse>('/ltp'),
    refetchInterval: 4_000,
  })

export const usePortfolio = () =>
  useQuery({
    queryKey: ['portfolio'],
    queryFn: () => get<Portfolio>('/portfolio'),
    refetchInterval: 5_000,
  })

export const useDecideRecommendation = () => {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, action, qty }: { id: string; action: 'accept' | 'reject'; qty?: number }) => {
      const res = await fetch(`/api/recommendations/${id}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, qty }),
      })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      return res.json()
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['recommendations'] })
      qc.invalidateQueries({ queryKey: ['portfolio'] })
    },
  })
}

export const useNewsAgents = () =>
  useQuery({
    queryKey: ['news-agents'],
    queryFn: () => get<NewsAgent[]>('/news/agents'),
    staleTime: Infinity,
  })

/** Cached research report — instant; 404 (no cache yet) surfaces as `null`. */
export const useCachedResearch = (symbol: string | null) =>
  useQuery({
    queryKey: ['research', symbol],
    queryFn: async (): Promise<ResearchReport | null> => {
      const res = await fetch(`/api/research/${encodeURIComponent(symbol!)}`)
      if (res.status === 404) return null
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      return res.json()
    },
    enabled: !!symbol,
    staleTime: 60_000,
    retry: false,
  })

export interface ResearchRequest {
  symbol: string
  deep?: boolean // false = headlines-only (~1s, free); true = AI brief (slow, billed)
  refresh?: boolean
}

export const useResearch = () => {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ symbol, deep = true, refresh = false }: ResearchRequest): Promise<ResearchReport> => {
      const res = await fetch(
        `/api/research/${encodeURIComponent(symbol)}?deep=${deep}&refresh=${refresh}`,
        { method: 'POST' }
      )
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      return res.json()
    },
    onSuccess: (report) => qc.setQueryData(['research', report.symbol], report),
  })
}

export const useRuntimeSettings = () =>
  useQuery({
    queryKey: ['runtime-settings'],
    queryFn: () => get<RuntimeSettings>('/settings'),
  })

export const useUpdateSettings = () => {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Partial<RuntimeSettings>): Promise<RuntimeSettings> => {
      const res = await fetch('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      return res.json()
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['runtime-settings'] })
      qc.invalidateQueries({ queryKey: ['recommendations'] })
    },
  })
}

const getWithDetail = async <T>(path: string): Promise<T> => {
  const res = await fetch(`/api${path}`)
  if (!res.ok) {
    let detail = `HTTP ${res.status}`
    try { detail = (await res.json()).detail ?? detail } catch { /* keep status */ }
    throw new Error(detail)
  }
  return res.json()
}

export const useBrokerPortfolio = () =>
  useQuery({
    queryKey: ['broker-portfolio'],
    queryFn: () => getWithDetail<BrokerPortfolio>('/broker/portfolio'),
    refetchInterval: 30_000,
    retry: false,
  })

export const useBrokerOrders = () =>
  useQuery({
    queryKey: ['broker-orders'],
    queryFn: () => getWithDetail<BrokerOrders>('/broker/orders'),
    refetchInterval: 15_000,
    retry: false,
  })

export const useDiscover = (limit = 10) =>
  useQuery({
    queryKey: ['discover', limit],
    queryFn: () => get<Discovery>(`/discover?limit=${limit}`),
    staleTime: 30 * 60 * 1000, // server caches for an hour anyway
  })

export const useAgent = () =>
  useQuery({
    queryKey: ['agent'],
    queryFn: () => get<AgentState>('/agent'),
    refetchInterval: 10_000,
  })

export const useAgentTick = () => {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (): Promise<AgentState> => {
      const res = await fetch('/api/agent/tick', { method: 'POST' })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      return res.json()
    },
    onSuccess: (state) => qc.setQueryData(['agent'], state),
  })
}

export const useSearch = (query: string) =>
  useQuery({
    queryKey: ['search', query],
    queryFn: () => get<SymbolMatch[]>(`/search?q=${encodeURIComponent(query)}`),
    enabled: query.trim().length > 0,
    staleTime: 60_000,
  })

export const useQuote = (symbol: string | null) =>
  useQuery({
    queryKey: ['quote', symbol],
    queryFn: () => get<Quote>(`/quote/${encodeURIComponent(symbol!)}`),
    enabled: !!symbol,
    refetchInterval: 5_000,
    retry: false,
  })

export const useLiveStatus = () =>
  useQuery({
    queryKey: ['live-status'],
    queryFn: () => get<LiveStatus>('/live/status'),
    refetchInterval: 10_000,
  })

const post = async <T>(path: string, body?: unknown): Promise<T> => {
  const res = await fetch(`/api${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error((data as { detail?: string }).detail || `HTTP ${res.status}`)
  return data as T
}

export const usePlaceTrade = () => {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (req: TradeRequest) => post('/trade', req),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['portfolio'] }),
  })
}

export const useClosePosition = () => {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => post(`/portfolio/${id}/close`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['portfolio'] }),
  })
}

export const usePlaceLiveOrder = () =>
  useMutation({
    mutationFn: (req: { symbol: string; side: 'BUY' | 'SELL'; qty: number; confirm: boolean; product: 'INTRADAY' | 'DELIVERY' }) =>
      post<LiveOrderResult>('/live/order', req),
  })

export const useLiveData = (): LiveMessage | null => {
  const [message, setMessage] = useState<LiveMessage | null>(null)
  const wsRef = useRef<WebSocket | null>(null)
  const reconnectRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => {
    const connect = () => {
      const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
      const ws = new WebSocket(`${protocol}//${location.host}/ws/live`)
      wsRef.current = ws
      ws.onmessage = (e) => setMessage(JSON.parse(e.data) as LiveMessage)
      ws.onclose = () => {
        reconnectRef.current = setTimeout(connect, 3_000)
      }
      ws.onerror = () => ws.close()
    }

    connect()
    return () => {
      wsRef.current?.close()
      if (reconnectRef.current) clearTimeout(reconnectRef.current)
    }
  }, [])

  return message
}
