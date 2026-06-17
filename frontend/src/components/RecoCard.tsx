import { forwardRef, useState } from 'react'
import { motion } from 'framer-motion'
import {
  Check, X, Pencil, TrendingUp, TrendingDown, ExternalLink,
  ShieldCheck, Sparkles, CircleSlash, Lock, Radio, AlertTriangle,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { formatDistanceToNow } from 'date-fns'
import { useDecideRecommendation, useRuntimeSettings } from '../api'
import { cn, formatINR } from '../lib/utils'
import type { Recommendation } from '../types'

function ConfidenceRing({ value }: { value: number }) {
  const r = 16
  const c = 2 * Math.PI * r
  const color = value >= 0.7 ? '#00d57a' : value >= 0.5 ? '#f59e0b' : '#6b7280'
  return (
    <div className="relative w-11 h-11 flex-shrink-0">
      <svg viewBox="0 0 40 40" className="w-11 h-11 -rotate-90">
        <circle cx="20" cy="20" r={r} fill="none" stroke="rgba(255,255,255,0.08)" strokeWidth="3" />
        <circle
          cx="20" cy="20" r={r} fill="none" stroke={color} strokeWidth="3"
          strokeDasharray={c} strokeDashoffset={c * (1 - value)} strokeLinecap="round"
          className="transition-all duration-700"
        />
      </svg>
      <span className="absolute inset-0 flex items-center justify-center text-[9px] font-mono font-bold text-white">
        {Math.round(value * 100)}%
      </span>
    </div>
  )
}

// One row of the score-breakdown bar: a signed [-100,100] contribution drawn
// from the centre, green to the right (bullish) / red to the left (bearish).
function SignalBar({ label, score, detail }: { label: string; score: number; detail: string }) {
  const width = Math.min(Math.abs(score), 100) / 2  // half-width is 50% of the track
  const bullish = score >= 0
  return (
    <div className="flex items-center gap-2" title={detail}>
      <span className="w-4 text-[9px] font-mono text-muted uppercase">{label}</span>
      <div className="relative flex-1 h-1.5 rounded-full bg-white/[0.06]">
        <span className="absolute left-1/2 top-0 bottom-0 w-px bg-white/15" />
        <span
          className={cn('absolute top-0 bottom-0 rounded-full', bullish ? 'bg-profit' : 'bg-loss')}
          style={{ left: bullish ? '50%' : `${50 - width}%`, width: `${width}%` }}
        />
      </div>
      <span className={cn('w-8 text-right text-[9px] font-mono', score > 0 ? 'text-profit' : score < 0 ? 'text-loss' : 'text-muted')}>
        {score > 0 ? '+' : ''}{score}
      </span>
    </div>
  )
}

type RecoCardProps = { reco: Recommendation; index: number; maxInvestment: number }

const RecoCard = forwardRef<HTMLDivElement, RecoCardProps>(function RecoCard({ reco, index, maxInvestment }, ref) {
  const decide = useDecideRecommendation()
  const { data: runtime } = useRuntimeSettings()
  const liveOnly = runtime?.trading_mode === 'live'
  const [editing, setEditing] = useState(false)
  const [qty, setQty] = useState(reco.qty)
  const isBuy = reco.side === 'BUY'
  const pending = reco.status === 'pending'
  const notional = qty * reco.price
  // Hard limit: qty can never push the notional past the configured cap.
  const maxQty = Math.floor(maxInvestment / reco.price)
  const blocked = pending && maxQty < 1
  const clampQty = (n: number) => setQty(Math.min(Math.max(1, n), Math.max(1, maxQty)))
  const ts = reco.published ? new Date(reco.published) : null

  return (
    <motion.div
      ref={ref}
      layout
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, scale: 0.97 }}
      transition={{ delay: Math.min(index * 0.05, 0.3), duration: 0.3 }}
      className={cn(
        'glass rounded-2xl border p-5 relative overflow-hidden transition-colors',
        pending ? 'border-white/[0.1]' : reco.status === 'accepted' ? 'border-profit/30' : 'border-white/[0.06] opacity-60'
      )}
    >
      <div
        className={cn(
          'absolute top-0 left-0 right-0 h-[2px]',
          isBuy ? 'bg-gradient-to-r from-transparent via-profit/60 to-transparent'
                : 'bg-gradient-to-r from-transparent via-loss/60 to-transparent'
        )}
      />

      <div className="flex items-start justify-between gap-3 mb-3">
        <div className="flex items-center gap-3 min-w-0">
          <div className={cn(
            'w-10 h-10 rounded-xl flex items-center justify-center ring-1 flex-shrink-0',
            isBuy ? 'bg-profit/15 ring-profit/25' : 'bg-loss/15 ring-loss/25'
          )}>
            {isBuy ? <TrendingUp className="w-5 h-5 text-profit" /> : <TrendingDown className="w-5 h-5 text-loss" />}
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono font-bold text-white">{reco.symbol}</span>
              <span className={cn(
                'text-[10px] font-bold font-mono px-2 py-0.5 rounded-md',
                isBuy ? 'bg-profit/15 text-profit' : 'bg-loss/15 text-loss'
              )}>
                {reco.side}
              </span>
              {reco.horizon && (
                <span className={cn(
                  'text-[9px] font-bold font-mono px-1.5 py-0.5 rounded-md',
                  reco.horizon === 'DELIVERY'
                    ? 'bg-violet-500/15 text-violet-300'
                    : 'bg-amber-500/15 text-amber-300'
                )}>
                  {reco.horizon}
                </span>
              )}
              <span className="text-[10px] text-muted">{reco.sector}</span>
              {reco.live && (
                <span className="inline-flex items-center gap-1 text-[9px] font-mono text-profit">
                  <Radio className="w-2.5 h-2.5 animate-pulse" /> LIVE
                </span>
              )}
            </div>
            <p className="text-[11px] text-muted mt-0.5">
              {ts ? `${formatDistanceToNow(ts, { addSuffix: true })} · ${reco.source}` : 'No fresh news — technical-led'}
            </p>
          </div>
        </div>
        <ConfidenceRing value={reco.confidence} />
      </div>

      {/* Score breakdown — how each signal voted */}
      <div className="space-y-1.5 mb-3 bg-white/[0.02] rounded-xl border border-white/[0.05] px-3 py-2.5">
        <SignalBar label="Tech" score={reco.signals.technical.score} detail={reco.signals.technical.detail} />
        <SignalBar label="News" score={reco.signals.news.score} detail={reco.signals.news.detail} />
        {reco.conflicting && (
          <p className="flex items-center gap-1 text-[10px] text-amber-400 pt-0.5">
            <AlertTriangle className="w-3 h-3" /> Signals disagree — low conviction
          </p>
        )}
      </div>

      {reco.headline && (
        <a
          href={reco.link} target="_blank" rel="noreferrer"
          className="group block text-[13px] text-slate-300 leading-snug mb-3 hover:text-white transition-colors"
        >
          {reco.headline}
          <ExternalLink className="inline w-3 h-3 ml-1.5 opacity-0 group-hover:opacity-60 transition-opacity" />
        </a>
      )}

      <p className="text-xs text-muted mb-4 flex items-start gap-1.5">
        <Sparkles className="w-3.5 h-3.5 text-accent flex-shrink-0 mt-0.5" />
        {reco.rationale}
      </p>

      <div className="grid grid-cols-4 gap-2 mb-4">
        {[
          ['Entry', formatINR(reco.price)],
          ['Stop', formatINR(reco.stop)],
          ['Target', formatINR(reco.target)],
          ['Notional', formatINR(notional, 0)],
        ].map(([label, value]) => (
          <div key={label} className="bg-white/[0.04] rounded-lg border border-white/[0.06] px-2.5 py-2">
            <p className="text-[9px] text-muted uppercase tracking-widest">{label}</p>
            <p className="text-[11px] font-mono font-semibold text-white mt-0.5">{value}</p>
          </div>
        ))}
      </div>

      {blocked ? (
        <div className="flex items-start gap-2 rounded-xl bg-loss/[0.07] border border-loss/25 px-3 py-2.5">
          <Lock className="w-3.5 h-3.5 text-loss flex-shrink-0 mt-0.5" />
          <p className="text-[11px] text-slate-300 leading-snug">
            One share costs more than your <span className="text-loss font-semibold">{formatINR(maxInvestment, 0)}</span> investment
            hard limit. Raise it in{' '}
            <Link to="/config" className="text-accent underline underline-offset-2 hover:text-white transition-colors">Config</Link>{' '}
            to act on this idea.
          </p>
        </div>
      ) : pending && liveOnly ? (
        // Live trading mode: paper accepts are rejected server-side — hand off
        // to the Trade ticket pre-filled for a REAL (confirmed) order instead.
        <Link
          to={`/trade?symbol=${encodeURIComponent(reco.symbol)}&qty=${qty}`}
          className={cn(
            'inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold transition-all',
            isBuy
              ? 'bg-profit/90 hover:bg-profit text-black shadow-lg shadow-profit/25'
              : 'bg-loss/90 hover:bg-loss text-white shadow-lg shadow-loss/25'
          )}
        >
          {isBuy ? 'Buy' : 'Sell'} {qty} on the Trade ticket →
        </Link>
      ) : pending ? (
        <div className="flex flex-wrap items-center gap-2">
          {editing ? (
            <div className="flex items-center gap-1.5 bg-white/[0.05] rounded-xl border border-accent/30 px-2 py-1">
              <button onClick={() => clampQty(qty - 5)} className="w-6 h-6 rounded-md hover:bg-white/10 text-muted hover:text-white text-sm">−</button>
              <input
                type="number" value={qty} min={1}
                onChange={(e) => clampQty(Number(e.target.value) || 1)}
                className="w-16 bg-transparent text-center text-sm font-mono text-white outline-none"
              />
              <button onClick={() => clampQty(qty + 5)} className="w-6 h-6 rounded-md hover:bg-white/10 text-muted hover:text-white text-sm">+</button>
            </div>
          ) : (
            <button
              onClick={() => setEditing(true)}
              className="flex items-center gap-1.5 px-3 py-2 rounded-xl glass border border-white/[0.1] text-xs text-muted hover:text-white hover:border-white/25 transition-all"
            >
              <Pencil className="w-3 h-3" />
              Qty: <span className="font-mono font-semibold text-white">{qty}</span>
            </button>
          )}
          <button
            onClick={() => decide.mutate({ id: reco.id, action: 'accept', qty })}
            disabled={decide.isPending}
            className={cn(
              'flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold transition-all disabled:opacity-50',
              isBuy
                ? 'bg-profit/90 hover:bg-profit text-black shadow-lg shadow-profit/25'
                : 'bg-loss/90 hover:bg-loss text-white shadow-lg shadow-loss/25'
            )}
          >
            <Check className="w-3.5 h-3.5" />
            {isBuy ? 'Buy' : 'Sell'} {qty}
          </button>
          <button
            onClick={() => decide.mutate({ id: reco.id, action: 'reject' })}
            disabled={decide.isPending}
            className="flex items-center gap-1.5 px-3 py-2 rounded-xl glass border border-white/[0.1] text-xs text-muted hover:text-loss hover:border-loss/40 transition-all disabled:opacity-50"
          >
            <X className="w-3.5 h-3.5" />
            Reject
          </button>
        </div>
      ) : (
        <div className={cn(
          'flex items-center gap-2 text-xs font-medium',
          reco.status === 'accepted' ? 'text-profit' : 'text-muted'
        )}>
          {reco.status === 'accepted'
            ? <><ShieldCheck className="w-4 h-4" /> Accepted — qty {reco.decided_qty ?? reco.qty} (paper)</>
            : <><CircleSlash className="w-4 h-4" /> Rejected</>}
          {reco.decided_at && (
            <span className="text-muted font-normal">
              {formatDistanceToNow(new Date(reco.decided_at), { addSuffix: true })}
            </span>
          )}
        </div>
      )}
    </motion.div>
  )
})

export default RecoCard
