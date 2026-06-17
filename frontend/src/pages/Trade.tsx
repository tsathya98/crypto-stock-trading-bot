import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import {
  Search, TrendingUp, TrendingDown, X, Loader2, ShieldAlert,
  AlertTriangle, Lock, Wallet, ArrowUpRight, ArrowDownRight, Sparkles,
} from 'lucide-react'
import { formatDistanceToNow } from 'date-fns'
import {
  useSearch, useQuote, useCandles, usePlaceTrade, useClosePosition,
  usePortfolio, useRuntimeSettings, useLiveStatus, usePlaceLiveOrder,
  useResearch, useCachedResearch,
} from '../api'
import CandleChart, { type SmoothKind } from '../components/charts/CandleChart'
import ResearchPanel from '../components/ResearchPanel'
import { cn, formatINR, pnlColor } from '../lib/utils'
import type { SymbolMatch } from '../types'

type Side = 'BUY' | 'SELL'
type Mode = 'paper' | 'live'
type Product = 'INTRADAY' | 'DELIVERY'

const CHART_INTERVALS = ['5m', '15m', '1h', '1d'] as const
type ChartInterval = (typeof CHART_INTERVALS)[number]
const SMOOTH_KINDS: { id: SmoothKind; label: string }[] = [
  { id: 'none', label: 'Raw' },
  { id: 'sma', label: 'SMA' },
  { id: 'ema', label: 'EMA' },
]
const SMOOTH_PERIODS = [9, 21, 50] as const

function ChipGroup<T extends string | number>({ options, value, onPick, render }: {
  options: readonly T[]
  value: T
  onPick: (v: T) => void
  render?: (v: T) => string
}) {
  return (
    <div className="flex items-center gap-1 bg-white/[0.04] border border-white/[0.08] rounded-lg p-0.5">
      {options.map((opt) => (
        <button
          key={String(opt)}
          onClick={() => onPick(opt)}
          className={cn(
            'px-2 py-1 rounded-md text-[11px] font-mono uppercase transition-colors',
            opt === value ? 'bg-accent/20 text-accent' : 'text-muted hover:text-white'
          )}
        >
          {render ? render(opt) : String(opt)}
        </button>
      ))}
    </div>
  )
}

function SearchBox({ onPick }: { onPick: (s: string) => void }) {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const { data: matches = [] } = useSearch(query)
  const boxRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])

  const pick = (m: SymbolMatch | string) => {
    const sym = typeof m === 'string' ? m.toUpperCase() : m.symbol
    onPick(sym)
    setQuery('')
    setOpen(false)
  }

  return (
    <div ref={boxRef} className="relative">
      <div className="flex items-center gap-2 bg-white/[0.05] rounded-xl border border-white/[0.1] focus-within:border-accent/50 focus-within:ring-2 focus-within:ring-accent/15 px-3.5 py-2.5 transition-all">
        <Search className="w-4 h-4 text-muted flex-shrink-0" />
        <input
          value={query}
          onChange={(e) => { setQuery(e.target.value); setOpen(true) }}
          onFocus={() => setOpen(true)}
          onKeyDown={(e) => { if (e.key === 'Enter' && query.trim()) pick(query) }}
          placeholder="Search any NSE ticker — RELIANCE, TATASTEEL, INFY…"
          className="flex-1 bg-transparent text-sm text-white outline-none placeholder:text-muted/70 font-mono"
        />
      </div>
      <AnimatePresence>
        {open && matches.length > 0 && (
          <motion.div
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            className="absolute z-30 mt-1.5 w-full glass rounded-xl border border-white/[0.1] overflow-hidden shadow-2xl"
          >
            {matches.map((m) => (
              <button
                key={m.symbol}
                onClick={() => pick(m)}
                className="flex items-center justify-between w-full px-4 py-2.5 hover:bg-accent/15 transition-colors text-left"
              >
                <span className="font-mono font-semibold text-white text-sm">{m.symbol}</span>
                <span className="text-xs text-muted truncate ml-3">{m.name}</span>
              </button>
            ))}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

function LiveConfirmModal({
  symbol, side, qty, price, product, onConfirm, onCancel, pending,
}: {
  symbol: string; side: Side; qty: number; price: number; product: Product
  onConfirm: () => void; onCancel: () => void; pending: boolean
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
      <motion.div
        initial={{ opacity: 0, scale: 0.95 }}
        animate={{ opacity: 1, scale: 1 }}
        className="glass rounded-2xl border border-loss/40 p-6 max-w-md w-full relative"
      >
        <div className="flex items-center gap-2.5 mb-3">
          <div className="w-9 h-9 rounded-xl bg-loss/15 flex items-center justify-center ring-1 ring-loss/30">
            <ShieldAlert className="w-5 h-5 text-loss" />
          </div>
          <h3 className="text-base font-semibold text-white">Confirm REAL-MONEY order</h3>
        </div>
        <p className="text-sm text-muted mb-4">
          This places a live order on your HDFC InvestRight account — not a simulation.
          Sent as a limit order at the live price (the broker only accepts limit orders
          via API). {product === 'INTRADAY'
            ? 'Intraday: auto squared-off by the broker around 15:20.'
            : 'Delivery: shares land in your demat; sell whenever you choose.'}
        </p>
        <div className="bg-white/[0.04] rounded-xl border border-white/[0.08] p-4 mb-5 font-mono text-sm space-y-1.5">
          <div className="flex justify-between"><span className="text-muted">Side</span><span className={side === 'BUY' ? 'text-profit' : 'text-loss'}>{side}</span></div>
          <div className="flex justify-between"><span className="text-muted">Symbol</span><span className="text-white">{symbol}</span></div>
          <div className="flex justify-between"><span className="text-muted">Product</span><span className="text-white">{product}</span></div>
          <div className="flex justify-between"><span className="text-muted">Quantity</span><span className="text-white">{qty}</span></div>
          <div className="flex justify-between"><span className="text-muted">Approx notional</span><span className="text-white">{formatINR(price * qty, 0)}</span></div>
        </div>
        <div className="flex gap-3">
          <button onClick={onCancel} className="flex-1 py-2.5 rounded-xl text-sm font-medium glass border border-white/[0.1] text-muted hover:text-white transition-colors">
            Cancel
          </button>
          <button
            onClick={onConfirm}
            disabled={pending}
            className="flex-1 py-2.5 rounded-xl text-sm font-semibold bg-loss/90 hover:bg-loss text-white shadow-lg shadow-loss/25 transition-all disabled:opacity-60 flex items-center justify-center gap-2"
          >
            {pending ? <Loader2 className="w-4 h-4 animate-spin" /> : <ShieldAlert className="w-4 h-4" />}
            Place live order
          </button>
        </div>
      </motion.div>
    </div>
  )
}

export default function Trade() {
  const [symbol, setSymbol] = useState<string | null>(null)
  const [qty, setQty] = useState(1)
  const [stop, setStop] = useState('')
  const [target, setTarget] = useState('')
  const [mode, setMode] = useState<Mode>('paper')
  const [product, setProduct] = useState<Product>('INTRADAY')
  const [pendingLive, setPendingLive] = useState<Side | null>(null)
  const [flash, setFlash] = useState<string | null>(null)

  const [chartInterval, setChartInterval] = useState<ChartInterval>('5m')
  const [smoothKind, setSmoothKind] = useState<SmoothKind>('none')
  const [smoothPeriod, setSmoothPeriod] = useState<number>(21)

  const { data: quote, isError: quoteError, isLoading: quoteLoading } = useQuote(symbol)
  const { data: candles = [] } = useCandles(symbol ?? '', chartInterval)
  const { data: portfolio } = usePortfolio()
  const { data: runtime } = useRuntimeSettings()
  const { data: liveStatus } = useLiveStatus()
  const placeTrade = usePlaceTrade()
  const closePos = useClosePosition()
  const placeLive = usePlaceLiveOrder()
  const research = useResearch()
  const cachedResearch = useCachedResearch(symbol)

  const pickSymbol = (s: string) => {
    setSymbol(s); setQty(1); setStop(''); setTarget(''); research.reset()
  }

  // Auto-load research on ticker open: serve the pre-warmed cache instantly;
  // on a cache miss run a LIGHT pass (keyless headlines, ~1s). The billed
  // deep AI brief only ever runs from the button below.
  const autoResearched = useRef<string | null>(null)
  useEffect(() => {
    if (!symbol || cachedResearch.isPending) return
    if (cachedResearch.data === null && autoResearched.current !== symbol) {
      autoResearched.current = symbol
      research.mutate({ symbol, deep: false })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbol, cachedResearch.data, cachedResearch.isPending])

  const report = research.data?.symbol === symbol ? research.data : cachedResearch.data ?? undefined

  // Hand-off from Dashboard idea cards in live mode: /trade?symbol=X&qty=N
  const [searchParams] = useSearchParams()
  useEffect(() => {
    const s = searchParams.get('symbol')
    if (s) {
      setSymbol(s.toUpperCase())
      const q = Number(searchParams.get('qty'))
      if (q >= 1) setQty(q)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const price = quote?.price ?? 0
  const notional = price * qty
  const maxInvestment = runtime?.max_investment ?? 0
  const overLimit = price > 0 && notional > maxInvestment
  const liveEnabled = liveStatus?.enabled ?? false
  const liveOnly = runtime?.trading_mode === 'live'

  useEffect(() => {
    if (liveOnly) setMode('live')
  }, [liveOnly])

  const showFlash = (msg: string) => { setFlash(msg); setTimeout(() => setFlash(null), 4000) }

  const submitPaper = (side: Side) => {
    if (!symbol) return
    placeTrade.mutate(
      { symbol, side, qty, stop: Number(stop) || 0, target: Number(target) || 0 },
      {
        onSuccess: () => showFlash(`Paper ${side} ${qty} × ${symbol} opened`),
        onError: (e) => showFlash((e as Error).message),
      },
    )
  }

  const submitLive = () => {
    if (!symbol || !pendingLive) return
    placeLive.mutate(
      { symbol, side: pendingLive, qty, confirm: true, product },
      {
        onSuccess: (r) => { showFlash(r.dry_run ? `DRY-RUN ${r.side} ${r.qty} × ${r.symbol} (not sent)` : `LIVE order placed — id ${r.order_id}`); setPendingLive(null) },
        onError: (e) => { showFlash((e as Error).message); setPendingLive(null) },
      },
    )
  }

  const onTrade = (side: Side) => {
    if (mode === 'live') setPendingLive(side)
    else submitPaper(side)
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white tracking-tight">Trade</h1>
        <p className="text-sm text-muted mt-0.5">Search any NSE ticker, see live price, and place an order</p>
      </div>

      <SearchBox onPick={pickSymbol} />

      <AnimatePresence>
        {flash && (
          <motion.div
            initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
            className="glass rounded-xl border border-accent/30 px-4 py-2.5 text-sm text-white"
          >
            {flash}
          </motion.div>
        )}
      </AnimatePresence>

      {!symbol && (
        <div className="glass rounded-2xl border border-white/[0.08] p-10 text-center text-muted text-sm">
          Search a ticker above to trade — or pick one from the Dashboard's ideas and Discover ranking.
        </div>
      )}

      {symbol && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Quote + chart */}
          <motion.div
            key={symbol}
            initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
            className="lg:col-span-2 glass rounded-2xl border border-white/[0.08] p-5"
          >
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-3">
                <h2 className="text-lg font-semibold font-mono text-white">{symbol}</h2>
                {quote && (
                  <span className={cn('flex items-center gap-1 text-sm font-mono', (quote.change_pct ?? 0) >= 0 ? 'text-profit' : 'text-loss')}>
                    {(quote.change_pct ?? 0) >= 0 ? <TrendingUp className="w-3.5 h-3.5" /> : <TrendingDown className="w-3.5 h-3.5" />}
                    {quote.change_pct === null ? '—' : `${quote.change_pct >= 0 ? '+' : ''}${quote.change_pct}%`}
                  </span>
                )}
              </div>
              {quote && (
                <div className="text-right">
                  <p className="text-xl font-mono font-bold text-white">{formatINR(quote.price)}</p>
                  <p className="text-[10px] text-muted uppercase tracking-widest">{quote.live ? 'Live' : 'Delayed'}</p>
                </div>
              )}
            </div>
            {quoteLoading ? (
              <div className="flex items-center justify-center h-[340px] text-muted text-sm"><Loader2 className="w-5 h-5 animate-spin" /></div>
            ) : quoteError ? (
              <div className="flex flex-col items-center justify-center h-[340px] gap-2 text-muted text-sm">
                <X className="w-7 h-7 text-loss opacity-60" /> No market data for {symbol}
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-2 mb-3">
                  <ChipGroup
                    options={CHART_INTERVALS}
                    value={chartInterval}
                    onPick={setChartInterval}
                    render={(v) => (v === '1d' ? '1D' : v)}
                  />
                  <ChipGroup
                    options={SMOOTH_KINDS.map((k) => k.id)}
                    value={smoothKind}
                    onPick={setSmoothKind}
                    render={(v) => SMOOTH_KINDS.find((k) => k.id === v)!.label}
                  />
                  {smoothKind !== 'none' && (
                    <ChipGroup options={SMOOTH_PERIODS} value={smoothPeriod} onPick={setSmoothPeriod} />
                  )}
                </div>
                {candles.length ? (
                  <CandleChart
                    candles={candles}
                    height={340}
                    smoothing={{ kind: smoothKind, period: smoothPeriod }}
                  />
                ) : (
                  <div className="flex items-center justify-center h-[340px] text-muted text-sm">Loading candles…</div>
                )}
              </>
            )}
          </motion.div>

          {/* Order ticket */}
          <motion.div
            initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.05 }}
            className="glass rounded-2xl border border-white/[0.08] p-5 space-y-4 h-fit"
          >
            {/* Mode toggle — hidden in live-only (clean) mode */}
            {liveOnly ? (
              <div className="flex items-center justify-center gap-1.5 bg-loss/15 rounded-xl py-1.5 text-xs font-bold text-loss ring-1 ring-loss/30">
                LIVE — REAL MONEY
              </div>
            ) : (
              <div className="flex items-center gap-1 bg-white/[0.04] rounded-xl p-1">
                <button
                  onClick={() => setMode('paper')}
                  className={cn('flex-1 py-1.5 rounded-lg text-xs font-semibold transition-all', mode === 'paper' ? 'bg-accent/20 text-accent ring-1 ring-accent/30' : 'text-muted')}
                >Paper</button>
                <button
                  onClick={() => liveEnabled && setMode('live')}
                  disabled={!liveEnabled}
                  title={liveEnabled ? '' : 'Live trading disabled (set LIVE_TRADING_ENABLED=true)'}
                  className={cn('flex-1 py-1.5 rounded-lg text-xs font-semibold transition-all flex items-center justify-center gap-1', mode === 'live' ? 'bg-loss/20 text-loss ring-1 ring-loss/30' : 'text-muted', !liveEnabled && 'opacity-50 cursor-not-allowed')}
                >
                  {!liveEnabled && <Lock className="w-3 h-3" />} Live
                </button>
              </div>
            )}

            {mode === 'live' && (
              <>
                <div className="flex items-start gap-2 bg-loss/10 rounded-xl border border-loss/25 px-3 py-2 text-[11px] text-loss">
                  <AlertTriangle className="w-3.5 h-3.5 flex-shrink-0 mt-0.5" />
                  <span>Real money. {liveStatus?.dry_run ? 'Dry-run is ON — orders are rehearsed, not sent.' : 'Dry-run is OFF — orders go to the exchange.'}{!liveStatus?.token_present && ' No broker token — log in first.'}</span>
                </div>
                {/* Intraday vs Delivery */}
                <div>
                  <label className="text-[10px] text-muted uppercase tracking-widest">Product</label>
                  <div className="flex items-center gap-1 bg-white/[0.04] rounded-xl p-1 mt-1">
                    {(['INTRADAY', 'DELIVERY'] as const).map((p) => (
                      <button
                        key={p}
                        onClick={() => setProduct(p)}
                        className={cn('flex-1 py-1.5 rounded-lg text-xs font-semibold transition-all',
                          product === p ? 'bg-white/15 text-white ring-1 ring-white/20' : 'text-muted')}
                      >{p === 'INTRADAY' ? 'Intraday' : 'Delivery'}</button>
                    ))}
                  </div>
                  <p className="text-[10px] text-muted mt-1">
                    {product === 'INTRADAY'
                      ? 'Auto squared-off by the broker ~15:20. No entries after 15:00.'
                      : 'Normal buy — shares go to your demat. Sell anytime.'}
                  </p>
                </div>
              </>
            )}

            {/* Qty */}
            <div>
              <label className="text-[10px] text-muted uppercase tracking-widest">Quantity</label>
              <div className="flex items-center gap-2 mt-1">
                <button onClick={() => setQty((q) => Math.max(1, q - 1))} className="w-8 h-8 rounded-lg glass border border-white/[0.1] text-muted hover:text-white">−</button>
                <input type="number" min={1} value={qty} onChange={(e) => setQty(Math.max(1, Number(e.target.value) || 1))}
                  className="flex-1 bg-white/[0.05] rounded-lg border border-white/[0.1] px-3 py-1.5 text-sm font-mono text-white text-center outline-none focus:border-accent/50" />
                <button onClick={() => setQty((q) => q + 1)} className="w-8 h-8 rounded-lg glass border border-white/[0.1] text-muted hover:text-white">+</button>
              </div>
            </div>

            {/* Optional stop/target (paper only) */}
            {mode === 'paper' && (
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="text-[10px] text-muted uppercase tracking-widest">Stop (opt.)</label>
                  <input value={stop} onChange={(e) => setStop(e.target.value)} placeholder="—"
                    className="w-full mt-1 bg-white/[0.05] rounded-lg border border-white/[0.1] px-2.5 py-1.5 text-sm font-mono text-white outline-none focus:border-accent/50" />
                </div>
                <div>
                  <label className="text-[10px] text-muted uppercase tracking-widest">Target (opt.)</label>
                  <input value={target} onChange={(e) => setTarget(e.target.value)} placeholder="—"
                    className="w-full mt-1 bg-white/[0.05] rounded-lg border border-white/[0.1] px-2.5 py-1.5 text-sm font-mono text-white outline-none focus:border-accent/50" />
                </div>
              </div>
            )}

            {/* Notional vs limit */}
            <div className="flex items-center justify-between text-xs border-t border-white/[0.06] pt-3">
              <span className="flex items-center gap-1.5 text-muted"><Wallet className="w-3.5 h-3.5" /> Notional</span>
              <span className={cn('font-mono font-semibold', overLimit ? 'text-loss' : 'text-white')}>{formatINR(notional, 0)}</span>
            </div>
            <div className="flex items-center justify-between text-[11px] text-muted -mt-2">
              <span>Limit</span><span className="font-mono">{formatINR(maxInvestment, 0)}</span>
            </div>
            {overLimit && (
              <p className="text-[11px] text-loss -mt-1">Exceeds the hard limit — reduce qty or raise it in Config.</p>
            )}

            {/* Buy / Sell */}
            <div className="grid grid-cols-2 gap-3 pt-1">
              <button
                onClick={() => onTrade('BUY')}
                disabled={!quote || overLimit || placeTrade.isPending}
                className="flex items-center justify-center gap-1.5 py-2.5 rounded-xl text-sm font-semibold bg-profit/90 hover:bg-profit text-white shadow-lg shadow-profit/20 transition-all disabled:opacity-50"
              ><ArrowUpRight className="w-4 h-4" /> Buy</button>
              <button
                onClick={() => onTrade('SELL')}
                disabled={!quote || overLimit || placeTrade.isPending}
                className="flex items-center justify-center gap-1.5 py-2.5 rounded-xl text-sm font-semibold bg-loss/90 hover:bg-loss text-white shadow-lg shadow-loss/20 transition-all disabled:opacity-50"
              ><ArrowDownRight className="w-4 h-4" /> Sell</button>
            </div>
          </motion.div>
        </div>
      )}

      {/* On-demand AI research for the selected ticker */}
      {symbol && (
        <>
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-accent" /> AI Research
              {report?.generated_at && (
                <span className="text-[10px] font-mono text-muted normal-case">
                  updated {formatDistanceToNow(new Date(report.generated_at), { addSuffix: true })}
                </span>
              )}
            </h2>
            <button
              onClick={() => research.mutate({ symbol, deep: true, refresh: !!report?.summary })}
              disabled={research.isPending}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium bg-accent/15 text-accent ring-1 ring-accent/25 hover:bg-accent/25 transition-all disabled:opacity-50"
            >
              <Sparkles className="w-3.5 h-3.5" />
              {report?.summary ? `Refresh AI brief` : `AI brief on ${symbol}`}
            </button>
          </div>
          <ResearchPanel
            report={report}
            isPending={research.isPending}
            error={research.error}
            symbol={symbol}
          />
        </>
      )}

      {/* Open paper positions — hidden entirely in live-only mode */}
      {!liveOnly && portfolio && portfolio.open.length > 0 && (
        <div className="glass rounded-2xl border border-white/[0.08] p-5">
          <h2 className="text-sm font-semibold text-white mb-3">Open paper positions</h2>
          <div className="space-y-2">
            {portfolio.open.map((p) => (
              <div key={p.id} className="flex items-center justify-between bg-white/[0.04] rounded-xl px-4 py-3 border border-white/[0.07]">
                <div className="flex items-center gap-3">
                  <span className={cn('text-[10px] font-bold px-2 py-0.5 rounded', p.side === 'BUY' ? 'bg-profit/15 text-profit' : 'bg-loss/15 text-loss')}>{p.side}</span>
                  <span className="font-mono font-semibold text-white text-sm">{p.qty} × {p.symbol}</span>
                  <span className="text-xs text-muted font-mono">@ {formatINR(p.entry_price)}</span>
                </div>
                <div className="flex items-center gap-4">
                  {p.unrealised_pnl !== undefined && (
                    <span className={cn('text-sm font-mono font-semibold', pnlColor(p.unrealised_pnl))}>
                      {p.unrealised_pnl >= 0 ? '+' : ''}{formatINR(p.unrealised_pnl)}
                    </span>
                  )}
                  <button
                    onClick={() => closePos.mutate(p.id)}
                    disabled={closePos.isPending}
                    className="text-xs font-medium px-3 py-1.5 rounded-lg glass border border-white/[0.1] text-muted hover:text-loss hover:border-loss/30 transition-colors disabled:opacity-50"
                  >Close</button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {pendingLive && symbol && (
        <LiveConfirmModal
          symbol={symbol} side={pendingLive} qty={qty} price={price} product={product}
          onConfirm={submitLive} onCancel={() => setPendingLive(null)} pending={placeLive.isPending}
        />
      )}
    </div>
  )
}
