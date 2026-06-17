import { Link } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import { formatDistanceToNow } from 'date-fns'
import {
  Bot, ShieldAlert, Power, Loader2,
  ArrowUpRight, ArrowDownRight, OctagonX, Clock,
} from 'lucide-react'
import { useAgent, useAgentTick } from '../api'
import { cn, formatINR, pnlColor } from '../lib/utils'
import type { AgentAction } from '../types'

const POSTURE: Record<string, { label: string; cls: string; blurb: string }> = {
  DISABLED: {
    label: 'DRY-RUN · live trading OFF',
    cls: 'bg-white/[0.06] text-slate-300 ring-white/15',
    blurb: 'Orders are blocked at the broker — set LIVE_TRADING_ENABLED=true in .env to let it run.',
  },
  DRYRUN: {
    label: 'DRY-RUN · rehearsing',
    cls: 'bg-amber-500/15 text-amber-400 ring-amber-500/30',
    blurb: 'Every order is simulated (nothing sent). Flip LIVE_TRADING_DRY_RUN=false in .env to go real.',
  },
  LIVE: {
    label: 'LIVE — REAL MONEY',
    cls: 'bg-loss/15 text-loss ring-loss/30',
    blurb: 'The agent is placing real orders on the exchange, autonomously.',
  },
}

const ACTION_STYLE: Record<AgentAction['kind'], string> = {
  ENTRY: 'text-profit',
  EXIT: 'text-accent',
  SKIP: 'text-muted',
  HALT: 'text-loss',
}

export default function Agent() {
  const { data: agent, isLoading } = useAgent()
  const tick = useAgentTick()

  if (isLoading || !agent) {
    return <div className="flex items-center justify-center h-64 text-muted text-sm"><Loader2 className="w-5 h-5 animate-spin" /></div>
  }

  const posture = POSTURE[agent.posture]
  const totalPnl = agent.day_pnl + agent.unrealised_pnl
  const lossPct = agent.daily_loss_limit ? Math.min(100, Math.max(0, (-agent.day_pnl / agent.daily_loss_limit) * 100)) : 0

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white tracking-tight flex items-center gap-2">
            <Bot className="w-6 h-6 text-accent" /> Agent
          </h1>
          <p className="text-sm text-muted mt-0.5">
            Autonomous intraday trader — up to {agent.config.max_positions} stocks, {formatINR(agent.config.effective_budget, 0)} each
          </p>
        </div>
        <button
          onClick={() => tick.mutate()}
          disabled={tick.isPending}
          className="flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-medium bg-white/[0.05] text-slate-300 ring-1 ring-white/10 hover:bg-white/[0.1] transition-all disabled:opacity-50"
        >
          {tick.isPending ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Power className="w-3.5 h-3.5" />}
          Run a tick now
        </button>
      </div>

      {/* Status banner */}
      <motion.div
        initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
        className={cn('glass rounded-2xl border p-5',
          agent.posture === 'LIVE' ? 'border-loss/30' : 'border-white/[0.08]')}
      >
        <div className="flex flex-wrap items-center gap-3">
          <span className={cn('text-[11px] font-bold px-2.5 py-1 rounded-lg ring-1', posture.cls)}>
            {posture.label}
          </span>
          <span className={cn('text-[11px] font-medium px-2 py-1 rounded-lg ring-1',
            agent.enabled ? 'bg-accent/10 text-accent ring-accent/25' : 'bg-white/[0.05] text-muted ring-white/10')}>
            {agent.enabled ? 'ENABLED' : 'OFF'} · {agent.market_open ? 'market open' : 'market closed'}
          </span>
          {agent.halted && (
            <span className="text-[11px] font-bold px-2 py-1 rounded-lg bg-loss/15 text-loss ring-1 ring-loss/30 flex items-center gap-1">
              <OctagonX className="w-3 h-3" /> HALTED — kill switch
            </span>
          )}
          {!agent.enabled && (
            <Link to="/config" className="ml-auto text-[11px] text-accent hover:text-white">Enable on Config →</Link>
          )}
        </div>
        <p className="text-xs text-muted mt-2.5">{posture.blurb}</p>
      </motion.div>

      {/* P&L + kill-switch meter */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <Stat label="Realised today" value={formatINR(agent.day_pnl)} cls={pnlColor(agent.day_pnl)} />
        <Stat label="Unrealised (open)" value={formatINR(agent.unrealised_pnl)} cls={pnlColor(agent.unrealised_pnl)} />
        <Stat label="Total P&L" value={formatINR(totalPnl)} cls={pnlColor(totalPnl)} />
      </div>
      <div className="glass rounded-2xl border border-white/[0.08] p-4">
        <div className="flex items-center justify-between text-[11px] mb-1.5">
          <span className="text-muted flex items-center gap-1"><ShieldAlert className="w-3.5 h-3.5 text-loss" /> Daily-loss kill switch</span>
          <span className="font-mono text-muted">{formatINR(agent.day_pnl)} / −{formatINR(agent.daily_loss_limit, 0)}</span>
        </div>
        <div className="h-2 rounded-full bg-white/[0.06] overflow-hidden">
          <div className={cn('h-full rounded-full transition-all', lossPct > 75 ? 'bg-loss' : 'bg-amber-400')} style={{ width: `${lossPct}%` }} />
        </div>
      </div>

      {/* Open positions */}
      <section>
        <h2 className="text-sm font-semibold text-white mb-3">Open positions ({agent.open.length}/{agent.config.max_positions})</h2>
        {agent.open.length === 0 ? (
          <div className="glass rounded-2xl border border-white/[0.08] p-8 text-center text-muted text-sm">
            No open positions. The agent opens trades from ranked intraday ideas during market hours.
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            {agent.open.map((p) => {
              const buy = p.side === 'BUY'
              return (
                <div key={p.symbol} className="glass rounded-2xl border border-white/[0.08] p-4">
                  <div className="flex items-center justify-between mb-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-semibold text-white">{p.symbol}</span>
                      <span className={cn('text-[10px] font-bold px-1.5 py-0.5 rounded flex items-center gap-0.5',
                        buy ? 'bg-profit/15 text-profit' : 'bg-loss/15 text-loss')}>
                        {buy ? <ArrowUpRight className="w-3 h-3" /> : <ArrowDownRight className="w-3 h-3" />}{p.side} {p.qty}
                      </span>
                      {p.dry_run && <span className="text-[9px] text-amber-400 uppercase">dry-run</span>}
                    </div>
                    {p.unrealised_pnl !== null && (
                      <span className={cn('text-sm font-mono font-semibold', pnlColor(p.unrealised_pnl))}>
                        {p.unrealised_pnl >= 0 ? '+' : ''}{formatINR(p.unrealised_pnl)}
                      </span>
                    )}
                  </div>
                  <div className="grid grid-cols-4 gap-2 text-center text-[11px] font-mono">
                    <Cell label="Entry" value={formatINR(p.entry_price, 1)} />
                    <Cell label={p.live ? 'Live' : 'Last'} value={p.last_price !== null ? formatINR(p.last_price, 1) : '—'} cls={buy ? 'text-profit' : 'text-loss'} />
                    <Cell label="Stop" value={p.stop ? formatINR(p.stop, 1) : '—'} cls="text-loss" />
                    <Cell label="Target" value={p.target ? formatINR(p.target, 1) : '—'} cls="text-profit" />
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </section>

      {/* Action log */}
      <section>
        <h2 className="text-sm font-semibold text-white mb-3 flex items-center gap-2"><Clock className="w-4 h-4 text-muted" /> Activity</h2>
        <div className="glass rounded-2xl border border-white/[0.08] p-2">
          {agent.actions.length === 0 ? (
            <p className="text-xs text-muted py-4 text-center">No activity yet today.</p>
          ) : (
            <AnimatePresence initial={false}>
              {agent.actions.map((a, i) => (
                <motion.div key={`${a.ts}-${i}`} initial={{ opacity: 0 }} animate={{ opacity: 1 }}
                  className="flex items-start gap-3 px-3 py-2 rounded-lg hover:bg-white/[0.03]">
                  <span className={cn('text-[10px] font-bold uppercase w-12 flex-shrink-0 mt-0.5', ACTION_STYLE[a.kind])}>{a.kind}</span>
                  <div className="min-w-0 flex-1">
                    <p className="text-xs text-slate-300">
                      {a.symbol !== '-' && <span className="font-mono text-white">{a.symbol} </span>}{a.detail}
                    </p>
                  </div>
                  <span className="text-[10px] text-muted flex-shrink-0">{timeAgo(a.ts)}</span>
                </motion.div>
              ))}
            </AnimatePresence>
          )}
        </div>
      </section>

      {/* Closed today */}
      {agent.closed_today.length > 0 && (
        <section>
          <h2 className="text-sm font-semibold text-white mb-3">Closed today ({agent.closed_today.length})</h2>
          <div className="glass rounded-2xl border border-white/[0.08] divide-y divide-white/[0.05]">
            {agent.closed_today.map((t, i) => (
              <div key={i} className="flex items-center justify-between px-4 py-2.5 text-xs">
                <span className="font-mono text-white">{t.symbol}</span>
                <span className="text-muted">{t.side} {t.qty} · {t.exit_reason}</span>
                <span className={cn('font-mono font-semibold', pnlColor(t.net_pnl))}>
                  {t.net_pnl >= 0 ? '+' : ''}{formatINR(t.net_pnl)}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}

function Stat({ label, value, cls }: { label: string; value: string; cls?: string }) {
  return (
    <div className="glass rounded-2xl border border-white/[0.08] p-4">
      <p className="text-[10px] text-muted uppercase tracking-widest mb-1.5">{label}</p>
      <p className={cn('text-lg font-mono font-bold', cls ?? 'text-white')}>{value}</p>
    </div>
  )
}

function Cell({ label, value, cls }: { label: string; value: string; cls?: string }) {
  return (
    <div>
      <p className="text-[9px] text-muted uppercase">{label}</p>
      <p className={cn('font-semibold', cls ?? 'text-slate-300')}>{value}</p>
    </div>
  )
}

function timeAgo(ts: string): string {
  try { return formatDistanceToNow(new Date(ts), { addSuffix: true }) } catch { return '' }
}
