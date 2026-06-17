import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Shield, Settings, AlertTriangle, Lock, Check, Loader2, Bot, Sigma, FlaskConical, Banknote } from 'lucide-react'
import { useStrategyConfig, useRuntimeSettings, useUpdateSettings } from '../api'
import { formatINR, cn } from '../lib/utils'

const STRATEGY_STYLE: Record<string, string> = {
  ORB:  'bg-blue-500/15 text-blue-400 border-blue-500/30 ring-blue-500/10',
  EMA:  'bg-purple-500/15 text-purple-400 border-purple-500/30 ring-purple-500/10',
  VWAP: 'bg-amber-500/15 text-amber-400 border-amber-500/30 ring-amber-500/10',
}

const SECTOR_COLOR: Record<string, string> = {
  ENERGY:  'text-orange-400',
  METAL:   'text-slate-400',
  IT:      'text-cyan-400',
  BANK:    'text-green-400',
  FINANCE: 'text-violet-400',
}

const QUICK_LIMITS = [100, 1_000, 10_000, 50_000, 100_000]

function InvestmentLimitPanel() {
  const { data: runtime } = useRuntimeSettings()
  const update = useUpdateSettings()
  const [value, setValue] = useState('')
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    if (runtime) setValue(String(runtime.max_investment))
  }, [runtime])

  const parsed = Number(value)
  const valid = Number.isFinite(parsed) && parsed > 0
  const dirty = runtime !== undefined && valid && parsed !== runtime.max_investment

  const save = (amount: number) => {
    update.mutate({ max_investment: amount }, {
      onSuccess: () => {
        setSaved(true)
        setTimeout(() => setSaved(false), 2500)
      },
    })
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      className="glass rounded-2xl border border-loss/25 p-5 relative overflow-hidden"
    >
      <div className="absolute -top-16 -right-16 w-48 h-48 bg-loss/[0.06] rounded-full blur-3xl pointer-events-none" />
      <div className="flex items-center gap-2 mb-1.5">
        <div className="w-7 h-7 rounded-lg bg-loss/15 flex items-center justify-center ring-1 ring-loss/25">
          <Lock className="w-3.5 h-3.5 text-loss" />
        </div>
        <h2 className="text-sm font-semibold text-white">Investment Hard Limit</h2>
        {runtime && (
          <span className="ml-auto text-xs font-mono font-bold text-loss">
            {formatINR(runtime.max_investment, 0)}
          </span>
        )}
      </div>
      <p className="text-xs text-muted mb-4">
        No accepted trade idea may exceed this notional — the agent sizes every recommendation under it.
        Defaults to ₹100 so nothing meaningful can happen until you consciously raise it.
      </p>

      <div className="flex flex-wrap items-center gap-2">
        <div className="flex items-center gap-1.5 bg-white/[0.05] rounded-xl border border-white/[0.1] focus-within:border-loss/50 focus-within:ring-2 focus-within:ring-loss/15 px-3 py-2 transition-all">
          <span className="text-sm text-muted font-mono">₹</span>
          <input
            type="number"
            min={1}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            className="w-28 bg-transparent text-sm font-mono text-white outline-none"
          />
        </div>
        <button
          onClick={() => save(parsed)}
          disabled={!dirty || update.isPending}
          className={cn(
            'flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold transition-all',
            dirty
              ? 'bg-loss/90 hover:bg-loss text-white shadow-lg shadow-loss/25'
              : 'glass border border-white/[0.08] text-muted',
            'disabled:opacity-60'
          )}
        >
          {update.isPending ? <Loader2 className="w-3.5 h-3.5 animate-spin" />
            : saved ? <Check className="w-3.5 h-3.5" /> : <Lock className="w-3.5 h-3.5" />}
          {saved ? 'Saved' : 'Set limit'}
        </button>
        <div className="flex flex-wrap gap-1.5 sm:ml-2">
          {QUICK_LIMITS.map((amount) => (
            <button
              key={amount}
              onClick={() => { setValue(String(amount)); save(amount) }}
              className={cn(
                'px-2.5 py-1.5 rounded-lg text-[11px] font-mono transition-all',
                runtime?.max_investment === amount
                  ? 'bg-loss/15 text-loss ring-1 ring-loss/30'
                  : 'glass border border-white/[0.08] text-muted hover:text-white hover:border-white/20'
              )}
            >
              {formatINR(amount, 0)}
            </button>
          ))}
        </div>
      </div>
    </motion.div>
  )
}

const MODES = [
  {
    key: 'agent' as const,
    icon: Bot,
    title: 'Agent driven',
    blurb: 'Technical + news sentiment fusion, optional AI filter. Confidence rises when signals agree.',
  },
  {
    key: 'quant' as const,
    icon: Sigma,
    title: 'Quant (pure formula)',
    blurb: 'Volatility-adjusted 6m/12m momentum, 200-DMA trend, 52-week-high proximity, RSI — on daily history. News & AI off.',
  },
]

function RecoModePanel() {
  const { data: runtime } = useRuntimeSettings()
  const update = useUpdateSettings()

  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: 0.04 }}
      className="glass rounded-2xl border border-white/[0.08] p-5"
    >
      <div className="flex items-center gap-2 mb-1.5">
        <div className="w-7 h-7 rounded-lg bg-accent/15 flex items-center justify-center ring-1 ring-accent/25">
          <Sigma className="w-3.5 h-3.5 text-accent" />
        </div>
        <h2 className="text-sm font-semibold text-white">Recommendation Mode</h2>
        {update.isPending && <Loader2 className="w-3.5 h-3.5 animate-spin text-muted ml-auto" />}
      </div>
      <p className="text-xs text-muted mb-4">
        Buy/sell recommendations flow in both modes — this only selects what drives them.
      </p>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {MODES.map(({ key, icon: Icon, title, blurb }) => {
          const active = runtime?.reco_mode === key
          return (
            <button
              key={key}
              onClick={() => update.mutate({ reco_mode: key })}
              disabled={update.isPending}
              className={cn(
                'text-left rounded-xl border p-4 transition-all',
                active
                  ? 'bg-accent/10 border-accent/40 ring-1 ring-accent/20'
                  : 'bg-white/[0.04] border-white/[0.08] hover:border-white/20'
              )}
            >
              <div className="flex items-center gap-2 mb-1.5">
                <Icon className={cn('w-4 h-4', active ? 'text-accent' : 'text-muted')} />
                <span className={cn('text-sm font-semibold', active ? 'text-white' : 'text-slate-300')}>
                  {title}
                </span>
                {active && <Check className="w-3.5 h-3.5 text-accent ml-auto" />}
              </div>
              <p className="text-[11px] text-muted leading-relaxed">{blurb}</p>
            </button>
          )
        })}
      </div>
    </motion.div>
  )
}

const TRADING_MODES = [
  {
    key: 'paper' as const,
    icon: FlaskConical,
    title: 'Paper (testing)',
    blurb: 'Simulated trades at real prices. Safe default — nothing touches your broker account.',
  },
  {
    key: 'live' as const,
    icon: Banknote,
    title: 'Live (real money)',
    blurb: 'Clean live-only site: paper tickets and reco-accepts are rejected server-side. Orders go to InvestRight (needs .env gates + daily login).',
  },
]

function TradingModePanel() {
  const { data: runtime } = useRuntimeSettings()
  const update = useUpdateSettings()
  const live = runtime?.trading_mode === 'live'

  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: 0.02 }}
      className={cn('glass rounded-2xl border p-5', live ? 'border-loss/30' : 'border-white/[0.08]')}
    >
      <div className="flex items-center gap-2 mb-1.5">
        <div className={cn('w-7 h-7 rounded-lg flex items-center justify-center ring-1',
          live ? 'bg-loss/15 ring-loss/25' : 'bg-accent/15 ring-accent/25')}>
          <Banknote className={cn('w-3.5 h-3.5', live ? 'text-loss' : 'text-accent')} />
        </div>
        <h2 className="text-sm font-semibold text-white">Trading Mode</h2>
        {live && (
          <span className="ml-auto text-[10px] font-bold px-2 py-0.5 rounded bg-loss/15 text-loss ring-1 ring-loss/30">
            REAL MONEY
          </span>
        )}
        {update.isPending && <Loader2 className="w-3.5 h-3.5 animate-spin text-muted ml-2" />}
      </div>
      <p className="text-xs text-muted mb-4">
        Live mode turns off all paper/testing trades across the site. Every live order
        still requires confirmation and fits the hard limit above.
      </p>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {TRADING_MODES.map(({ key, icon: Icon, title, blurb }) => {
          const active = runtime?.trading_mode === key
          const danger = key === 'live'
          return (
            <button
              key={key}
              onClick={() => update.mutate({ trading_mode: key })}
              disabled={update.isPending}
              className={cn(
                'text-left rounded-xl border p-4 transition-all',
                active && danger ? 'bg-loss/10 border-loss/40 ring-1 ring-loss/20'
                  : active ? 'bg-accent/10 border-accent/40 ring-1 ring-accent/20'
                  : 'bg-white/[0.04] border-white/[0.08] hover:border-white/20'
              )}
            >
              <div className="flex items-center gap-2 mb-1.5">
                <Icon className={cn('w-4 h-4', active ? (danger ? 'text-loss' : 'text-accent') : 'text-muted')} />
                <span className={cn('text-sm font-semibold', active ? 'text-white' : 'text-slate-300')}>{title}</span>
                {active && <Check className={cn('w-3.5 h-3.5 ml-auto', danger ? 'text-loss' : 'text-accent')} />}
              </div>
              <p className="text-[11px] text-muted leading-relaxed">{blurb}</p>
            </button>
          )
        })}
      </div>
    </motion.div>
  )
}

function AgentPanel() {
  const { data: runtime } = useRuntimeSettings()
  const update = useUpdateSettings()
  const on = runtime?.agent_enabled ?? false
  const [budget, setBudget] = useState('')
  useEffect(() => { if (runtime) setBudget(String(runtime.agent_per_trade_budget)) }, [runtime])
  const parsedBudget = Number(budget)
  const budgetDirty = runtime !== undefined && parsedBudget > 0 && parsedBudget !== runtime.agent_per_trade_budget

  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.03 }}
      className={cn('glass rounded-2xl border p-5', on ? 'border-accent/30' : 'border-white/[0.08]')}
    >
      <div className="flex items-center gap-2 mb-1.5">
        <div className={cn('w-7 h-7 rounded-lg flex items-center justify-center ring-1',
          on ? 'bg-accent/15 ring-accent/25' : 'bg-white/[0.06] ring-white/10')}>
          <Bot className={cn('w-3.5 h-3.5', on ? 'text-accent' : 'text-muted')} />
        </div>
        <h2 className="text-sm font-semibold text-white">Autonomous Agent</h2>
        {update.isPending && <Loader2 className="w-3.5 h-3.5 animate-spin text-muted ml-2" />}
        <button
          onClick={() => update.mutate({ agent_enabled: !on })}
          className={cn('ml-auto relative w-11 h-6 rounded-full transition-colors',
            on ? 'bg-accent' : 'bg-white/15')}
          aria-label="Toggle agent"
        >
          <span className={cn('absolute top-0.5 left-0.5 w-5 h-5 rounded-full bg-white transition-transform',
            on && 'translate-x-5')} />
        </button>
      </div>
      <p className="text-xs text-muted mb-4">
        Holds up to N intraday stocks, sizing each to the per-trade budget, and trades them
        autonomously through the guarded live broker. Orders are dry-run until you set
        <code className="text-slate-300"> LIVE_TRADING_ENABLED=true</code> and
        <code className="text-slate-300"> LIVE_TRADING_DRY_RUN=false</code> in <code>.env</code>.
        Watch it on the <Link to="/agent" className="text-accent hover:text-white">Agent page →</Link>
      </p>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <p className="text-[10px] text-muted uppercase tracking-widest mb-1.5">Max positions</p>
          <div className="flex items-center gap-1.5">
            {[1, 2, 3, 4, 5].map((n) => (
              <button
                key={n}
                onClick={() => update.mutate({ agent_max_positions: n })}
                className={cn('w-9 h-9 rounded-lg text-sm font-mono transition-colors',
                  runtime?.agent_max_positions === n
                    ? 'bg-accent/20 text-accent ring-1 ring-accent/30' : 'bg-white/[0.04] text-muted hover:text-white')}
              >
                {n}
              </button>
            ))}
          </div>
        </div>
        <div>
          <p className="text-[10px] text-muted uppercase tracking-widest mb-1.5">Budget per stock (₹)</p>
          <div className="flex items-center gap-2">
            <input
              value={budget}
              onChange={(e) => setBudget(e.target.value)}
              inputMode="numeric"
              className="flex-1 bg-white/[0.05] rounded-lg border border-white/[0.1] px-3 py-2 text-sm font-mono text-white outline-none focus:border-accent/50"
            />
            <button
              onClick={() => budgetDirty && update.mutate({ agent_per_trade_budget: parsedBudget })}
              disabled={!budgetDirty || update.isPending}
              className="px-3 py-2 rounded-lg text-xs font-medium bg-accent/15 text-accent ring-1 ring-accent/25 hover:bg-accent/25 transition-all disabled:opacity-40"
            >
              Set
            </button>
          </div>
          {runtime && runtime.agent_per_trade_budget > runtime.max_investment && (
            <p className="text-[10px] text-amber-400 mt-1.5">
              Capped at the ₹{runtime.max_investment.toLocaleString('en-IN')} hard limit — raise it above to deploy the full budget.
            </p>
          )}
        </div>
      </div>
    </motion.div>
  )
}

export default function Config() {
  const { data: config, isLoading } = useStrategyConfig()

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-64 text-muted text-sm">
        Loading config…
      </div>
    )
  }

  if (!config) return null

  const riskParams = [
    { label: 'Capital',        value: formatINR(config.risk.capital, 0) },
    { label: 'Risk / Trade',   value: `${config.risk.risk_per_trade_pct}%` },
    { label: 'Max Daily Loss', value: `${config.risk.max_daily_loss_pct}%` },
    { label: 'Max Positions',  value: String(config.risk.max_open_positions) },
    { label: 'Square-off',     value: `${config.risk.square_off} IST` },
  ]

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white tracking-tight">Config</h1>
        <p className="text-sm text-muted mt-0.5">Strategy assignments and risk guardrails</p>
      </div>

      {/* Investment hard limit */}
      <InvestmentLimitPanel />

      {/* Trading mode (paper vs live) */}
      <TradingModePanel />

      {/* Autonomous agent */}
      <AgentPanel />

      {/* Recommendation mode */}
      <RecoModePanel />

      {/* Risk */}
      <motion.div
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        className="glass rounded-2xl border border-white/[0.08] p-5"
      >
        <div className="flex items-center gap-2 mb-4">
          <div className="w-7 h-7 rounded-lg bg-amber-500/15 flex items-center justify-center">
            <AlertTriangle className="w-3.5 h-3.5 text-amber-400" />
          </div>
          <h2 className="text-sm font-semibold text-white">Risk Parameters</h2>
          <span className="text-xs text-muted ml-auto">All enforced in risk.py — not overridable by strategies</span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
          {riskParams.map(({ label, value }) => (
            <div key={label} className="bg-white/[0.04] rounded-xl border border-white/[0.08] p-4">
              <p className="text-[10px] text-muted uppercase tracking-widest mb-1.5">{label}</p>
              <p className="text-sm font-mono font-semibold text-white">{value}</p>
            </div>
          ))}
        </div>

        <div className="mt-4 flex flex-wrap gap-3 text-xs text-muted border-t border-white/[0.06] pt-4">
          <div className="flex items-center gap-1.5">
            <Shield className="w-3.5 h-3.5 text-loss" />
            3% daily loss → kills all positions, halts session
          </div>
          <div className="flex items-center gap-1.5">
            <Shield className="w-3.5 h-3.5 text-amber-400" />
            No entries after 15:00 IST · square-off at {config.risk.square_off} IST
          </div>
          <div className="flex items-center gap-1.5">
            <Shield className="w-3.5 h-3.5 text-accent" />
            Max 2 positions per sector (correlation cap)
          </div>
        </div>
      </motion.div>

      {/* Instrument universe */}
      <motion.div
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 0.08 }}
        className="glass rounded-2xl border border-white/[0.08] p-5"
      >
        <div className="flex items-center gap-2 mb-4">
          <div className="w-7 h-7 rounded-lg bg-accent/15 flex items-center justify-center">
            <Settings className="w-3.5 h-3.5 text-accent" />
          </div>
          <h2 className="text-sm font-semibold text-white">Instrument Universe</h2>
          <Link to="/backtests" className="text-[11px] text-accent hover:text-white transition-colors ml-auto">
            Saved backtests →
          </Link>
          <span className="text-xs text-muted">
            {Object.keys(config.instruments).length} symbols
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {Object.entries(config.instruments).map(([sym, inst]) => (
            <div
              key={sym}
              className="flex items-center justify-between bg-white/[0.04] rounded-xl px-4 py-3 border border-white/[0.07] hover:bg-white/[0.06] transition-colors"
            >
              <div className="flex items-center gap-3">
                <span className="font-mono font-bold text-white text-sm w-24">{sym}</span>
                <span className={`text-xs font-medium ${SECTOR_COLOR[inst.sector] ?? 'text-muted'}`}>
                  {inst.sector}
                </span>
              </div>
              <span
                className={`text-[11px] font-semibold font-mono px-2.5 py-1 rounded-lg border ring-1 ${STRATEGY_STYLE[inst.strategy] ?? 'bg-slate-500/15 text-slate-400 border-slate-500/30'}`}
              >
                {inst.strategy}
              </span>
            </div>
          ))}
        </div>
      </motion.div>
    </div>
  )
}
