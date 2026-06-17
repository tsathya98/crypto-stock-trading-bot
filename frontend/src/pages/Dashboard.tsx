import { useMemo, useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
  Radio, WifiOff, Lock, Trophy, Target, TrendingUp, TrendingDown,
  Briefcase, Sparkles, RefreshCw,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { useLtp, usePortfolio, useRecommendations, useRuntimeSettings } from '../api'
import RecoCard from '../components/RecoCard'
import DiscoverPanel from '../components/DiscoverPanel'
import { cn, formatINR, pnlColor } from '../lib/utils'
import type { LtpQuote, PaperPosition } from '../types'

// Universe price strip — flashes green/red by intraday change, LIVE/DELAYED aware.
function PriceTicker({ prices }: { prices: Record<string, LtpQuote> }) {
  const entries = Object.entries(prices)
  return (
    <div className="flex gap-2 overflow-x-auto pb-1 -mx-1 px-1">
      {entries.map(([symbol, q]) => {
        const up = (q.change_pct ?? 0) >= 0
        return (
          <div
            key={symbol}
            className="flex-shrink-0 card-flat rounded-xl border border-white/[0.07] px-3 py-2 min-w-[112px]"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-mono font-semibold text-white">{symbol}</span>
              {q.live
                ? <Radio className="w-2.5 h-2.5 text-profit animate-pulse" />
                : <span className="w-1.5 h-1.5 rounded-full bg-slate-600" title="Delayed (last close)" />}
            </div>
            <p className="text-sm font-mono text-slate-200 mt-0.5">
              {q.price != null ? formatINR(q.price, 1) : '—'}
            </p>
            {q.change_pct != null && (
              <p className={cn('text-[10px] font-mono', up ? 'text-profit' : 'text-loss')}>
                {up ? '▲' : '▼'} {Math.abs(q.change_pct).toFixed(2)}%
              </p>
            )}
          </div>
        )
      })}
    </div>
  )
}

// One open paper position with a stop↔target meter and live unrealised P&L.
function PositionRow({ p }: { p: PaperPosition }) {
  const isBuy = p.side === 'BUY'
  const price = p.last_price ?? p.entry_price
  const lo = Math.min(p.stop, p.target)
  const hi = Math.max(p.stop, p.target)
  const pct = Math.max(0, Math.min(1, (price - lo) / (hi - lo || 1)))
  const entryPct = Math.max(0, Math.min(1, (p.entry_price - lo) / (hi - lo || 1)))
  const pnl = p.unrealised_pnl ?? 0

  return (
    <div className="card-flat rounded-xl border border-white/[0.07] p-3.5">
      <div className="flex items-center justify-between gap-3 mb-2.5">
        <div className="flex items-center gap-2 min-w-0">
          <span className={cn('text-[10px] font-bold font-mono px-1.5 py-0.5 rounded',
            isBuy ? 'bg-profit/15 text-profit' : 'bg-loss/15 text-loss')}>{p.side}</span>
          <span className="font-mono font-semibold text-white text-sm">{p.symbol}</span>
          <span className="text-[11px] text-muted">×{p.qty}</span>
          {p.live && <Radio className="w-2.5 h-2.5 text-profit animate-pulse" />}
        </div>
        <span className={cn('text-sm font-mono font-semibold', pnlColor(pnl))}>
          {pnl >= 0 ? '+' : ''}{formatINR(pnl, 0)}
        </span>
      </div>
      {/* stop ── entry ── price ── target */}
      <div className="relative h-1.5 rounded-full bg-gradient-to-r from-loss/40 via-white/10 to-profit/40 mb-1.5">
        <span className="absolute top-1/2 -translate-y-1/2 w-px h-2.5 bg-white/40" style={{ left: `${entryPct * 100}%` }} />
        <span
          className={cn('absolute top-1/2 -translate-y-1/2 w-2.5 h-2.5 rounded-full ring-2 ring-[#030712]',
            pnl >= 0 ? 'bg-profit' : 'bg-loss')}
          style={{ left: `calc(${pct * 100}% - 5px)` }}
        />
      </div>
      <div className="flex justify-between text-[9px] font-mono text-muted">
        <span>SL {formatINR(p.stop, 0)}</span>
        <span className="text-slate-300">@ {formatINR(price, 1)}</span>
        <span>TGT {formatINR(p.target, 0)}</span>
      </div>
    </div>
  )
}

export default function Dashboard() {
  const { data: ltp } = useLtp()
  const { data: portfolio } = usePortfolio()
  const { data: recos = [], isLoading, isFetching, refetch } = useRecommendations()
  const { data: runtime } = useRuntimeSettings()
  const maxInvestment = runtime?.max_investment ?? 100
  const [tab, setTab] = useState<'pending' | 'decided'>('pending')

  const pending = useMemo(() => recos.filter((r) => r.status === 'pending'), [recos])
  const decided = useMemo(() => recos.filter((r) => r.status !== 'pending'), [recos])
  const shown = tab === 'pending' ? pending : decided
  const liveOnly = runtime?.trading_mode === 'live'
  const status = ltp?.status
  const open = portfolio?.open ?? []
  const board = portfolio?.scoreboard
  const openPnl = open.reduce((s, p) => s + (p.unrealised_pnl ?? 0), 0)

  return (
    <div className="space-y-6">
      {/* Header + engine status */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white tracking-tight">Command Center</h1>
          <p className="text-sm text-muted mt-0.5">Live ideas, your picks, and how the engine is scoring</p>
        </div>
        <div className="flex items-center gap-2">
          {status?.live ? (
            <span className="flex items-center gap-1.5 text-[11px] font-mono text-profit bg-profit/10 px-2.5 py-1.5 rounded-xl ring-1 ring-profit/20">
              <Radio className="w-3 h-3 animate-pulse" /> LIVE LTP
            </span>
          ) : (
            <span className="flex items-center gap-1.5 text-[11px] font-mono text-amber-400 bg-amber-500/10 px-2.5 py-1.5 rounded-xl ring-1 ring-amber-500/20"
              title={status?.error === 'no_token' ? 'Run scripts/ir_login.py for live prices' : 'Market closed — showing last close'}>
              <WifiOff className="w-3 h-3" /> DELAYED
            </span>
          )}
          <Link
            to="/config"
            title="Investment hard limit — change in Config"
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl glass border border-loss/25 text-[11px] text-loss hover:border-loss/50 transition-all font-mono"
          >
            <Lock className="w-3 h-3" />
            {formatINR(maxInvestment, 0)}
          </Link>
        </div>
      </div>

      {/* Price ticker */}
      {ltp && <PriceTicker prices={ltp.prices} />}

      {/* Paper scoreboard — hidden in live trading mode */}
      {!liveOnly && board && board.trades > 0 && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {[
            { label: 'Paper P&L', value: `${board.net_pnl >= 0 ? '+' : ''}${formatINR(board.net_pnl, 0)}`, cls: pnlColor(board.net_pnl), icon: Briefcase },
            { label: 'Win Rate', value: `${board.win_rate}%`, cls: 'text-white', icon: Trophy },
            { label: 'Avg R', value: `${board.avg_r >= 0 ? '+' : ''}${board.avg_r}R`, cls: pnlColor(board.avg_r), icon: Target },
            { label: 'Closed', value: `${board.wins}/${board.trades}`, cls: 'text-white', icon: TrendingUp },
          ].map((s) => (
            <div key={s.label} className="glass rounded-2xl border border-white/[0.08] p-4">
              <div className="flex items-center gap-1.5 text-[10px] text-muted uppercase tracking-widest mb-1">
                <s.icon className="w-3 h-3" /> {s.label}
              </div>
              <p className={cn('text-xl font-mono font-bold', s.cls)}>{s.value}</p>
            </div>
          ))}
        </div>
      )}

      <div className={cn('grid grid-cols-1 gap-5', !liveOnly && 'xl:grid-cols-3')}>
        {/* Recommendations — the main column */}
        <div className={cn('space-y-4', !liveOnly && 'xl:col-span-2')}>
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-accent" /> Trade Ideas
            </h2>
            <div className="flex items-center gap-2">
              {([
                ['pending', `Pending (${pending.length})`],
                ['decided', `Decided (${decided.length})`],
              ] as const).map(([key, label]) => (
                <button
                  key={key}
                  onClick={() => setTab(key)}
                  className={cn(
                    'px-3 py-1.5 rounded-xl text-[11px] font-medium transition-all',
                    tab === key
                      ? 'bg-accent text-white ring-1 ring-accent/50'
                      : 'glass border border-white/[0.08] text-muted hover:text-white'
                  )}
                >{label}</button>
              ))}
              <button
                onClick={() => refetch()}
                title="Rescan news + technicals"
                className="p-1.5 rounded-xl glass border border-white/[0.08] text-muted hover:text-white transition-all"
              >
                <RefreshCw className={cn('w-3.5 h-3.5', isFetching && 'animate-spin')} />
              </button>
            </div>
          </div>
          {isLoading ? (
            <div className="flex items-center justify-center h-40 text-muted text-sm gap-2">
              <RefreshCw className="w-4 h-4 animate-spin" /> Scoring the universe…
            </div>
          ) : shown.length === 0 ? (
            <div className="glass rounded-2xl border border-white/[0.08] p-10 text-center">
              <Sparkles className="w-8 h-8 text-muted mx-auto mb-3 opacity-40" />
              <p className="text-slate-400 text-sm">
                {tab === 'pending' ? 'No high-conviction ideas right now' : 'No decisions yet'}
              </p>
              <p className="text-muted text-xs mt-1">
                {tab === 'pending'
                  ? 'The engine surfaces ideas only when the signals are strong enough.'
                  : 'Accept or reject an idea and it lands here.'}
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <AnimatePresence>
                {shown.map((reco, i) => (
                  <RecoCard key={`${reco.id}-${reco.qty}`} reco={reco} index={i} maxInvestment={maxInvestment} />
                ))}
              </AnimatePresence>
            </div>
          )}
        </div>

        {/* Open paper positions — hidden in live trading mode */}
        {!liveOnly && (
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <Briefcase className="w-4 h-4 text-accent" /> My Paper Book
              <span className="text-muted font-normal">({open.length})</span>
            </h2>
            {open.length > 0 && (
              <span className={cn('text-xs font-mono font-semibold', pnlColor(openPnl))}>
                {openPnl >= 0 ? '+' : ''}{formatINR(openPnl, 0)}
              </span>
            )}
          </div>
          {open.length === 0 ? (
            <div className="glass rounded-2xl border border-white/[0.08] p-8 text-center">
              <TrendingDown className="w-7 h-7 text-muted mx-auto mb-2 opacity-40" />
              <p className="text-slate-400 text-sm">No open paper positions</p>
              <p className="text-muted text-xs mt-1">Accept an idea to open one — tracked live, never real money.</p>
            </div>
          ) : (
            <div className="space-y-2.5">
              {open.map((p) => <PositionRow key={p.id} p={p} />)}
            </div>
          )}
        </div>
        )}
      </div>

      {/* NSE-wide factor ranking with full reasoning — execution lives on /trade */}
      <DiscoverPanel />
    </div>
  )
}
