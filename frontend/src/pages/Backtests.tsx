import { useState } from 'react'
import { motion } from 'framer-motion'
import { TrendingUp, TrendingDown, Target, Hash, DollarSign, History } from 'lucide-react'
import { useBacktests, useBacktestTrades, useBacktestEquity } from '../api'
import EquityChart from '../components/charts/EquityChart'
import TradesTable from '../components/tables/TradesTable'
import { formatINR, pnlColor, cn } from '../lib/utils'
import type { BacktestMetrics } from '../types'

interface MetricTileProps {
  label: string
  value: string
  icon: React.ElementType
  valueClass?: string
}

const MetricTile = ({ label, value, icon: Icon, valueClass = 'text-white' }: MetricTileProps) => (
  <div className="glass rounded-xl border border-white/[0.08] p-4">
    <div className="flex items-center gap-2 mb-2">
      <Icon className="w-3.5 h-3.5 text-muted" />
      <p className="text-[10px] text-muted uppercase tracking-widest">{label}</p>
    </div>
    <p className={cn('text-xl font-mono font-semibold', valueClass)}>{value}</p>
  </div>
)

const metricTiles = (m: BacktestMetrics) => [
  {
    label: 'Net P&L',
    value: formatINR(m.net_pnl ?? 0),
    icon: DollarSign,
    valueClass: pnlColor(m.net_pnl ?? 0),
  },
  {
    label: 'Win Rate',
    value: `${((m.win_rate ?? 0) * 100).toFixed(1)}%`,
    icon: Target,
  },
  {
    label: 'Max Drawdown',
    value: formatINR(m.max_drawdown ?? 0),
    icon: TrendingDown,
    valueClass: 'text-loss',
  },
  {
    label: 'Total Trades',
    value: String(m.total_trades ?? 0),
    icon: Hash,
  },
  ...(m.sharpe != null
    ? [{ label: 'Sharpe', value: (m.sharpe as number).toFixed(2), icon: TrendingUp }]
    : []),
  ...(m.profit_factor != null
    ? [{ label: 'Profit Factor', value: (m.profit_factor as number).toFixed(2), icon: TrendingUp }]
    : []),
]

export default function Backtests() {
  const { data: runs = [] } = useBacktests()
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const activeId = selectedId ?? runs[0]?.run_id ?? null
  const { data: trades = [] } = useBacktestTrades(activeId)
  const { data: equity = [] } = useBacktestEquity(activeId)

  const run = runs.find((r) => r.run_id === activeId)
  const wins = trades.filter((t) => t.net_pnl > 0).length
  const losses = trades.length - wins

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white tracking-tight">Backtests</h1>
        <p className="text-sm text-muted mt-0.5">{runs.length} saved runs</p>
      </div>

      {runs.length === 0 ? (
        <div className="glass rounded-2xl border border-white/[0.08] p-10 text-center">
          <History className="w-8 h-8 text-muted mx-auto mb-3 opacity-40" />
          <p className="text-slate-400 text-sm mb-1">No backtest results yet</p>
          <p className="text-muted text-xs">
            Run{' '}
            <code className="text-accent bg-accent/10 px-1.5 py-0.5 rounded text-[11px]">
              python scripts/run_backtest.py
            </code>
          </p>
        </div>
      ) : (
        <>
          {/* Run selector */}
          <div className="glass rounded-2xl border border-white/[0.08] p-4">
            <p className="text-[11px] text-muted uppercase tracking-widest mb-3">Saved Runs</p>
            <div className="flex flex-wrap gap-2">
              {runs.map((r) => (
                <button
                  key={r.run_id}
                  onClick={() => setSelectedId(r.run_id)}
                  className={cn(
                    'px-3 py-1.5 rounded-lg text-xs font-mono transition-all duration-150',
                    activeId === r.run_id
                      ? 'bg-accent text-white shadow-lg shadow-accent/25 ring-1 ring-accent/40'
                      : 'glass border border-white/[0.08] text-muted hover:text-white'
                  )}
                >
                  {r.run_id}
                </button>
              ))}
            </div>
          </div>

          {/* Metric tiles */}
          {run?.metrics && (
            <motion.div
              key={activeId}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3"
            >
              {metricTiles(run.metrics).map((t) => (
                <MetricTile key={t.label} {...t} />
              ))}
            </motion.div>
          )}

          {/* Win / Loss bar */}
          {trades.length > 0 && (
            <div className="glass rounded-2xl border border-white/[0.08] p-5">
              <div className="flex items-center justify-between mb-3">
                <h2 className="text-sm font-semibold text-white">Win / Loss</h2>
                <span className="text-xs text-muted">{trades.length} trades</span>
              </div>
              <div className="flex rounded-full overflow-hidden h-2 bg-white/[0.08]">
                <div
                  className="bg-profit h-2 transition-all duration-500"
                  style={{ width: `${trades.length ? (wins / trades.length) * 100 : 0}%` }}
                />
                <div
                  className="bg-loss h-2 transition-all duration-500"
                  style={{ width: `${trades.length ? (losses / trades.length) * 100 : 0}%` }}
                />
              </div>
              <div className="flex gap-4 mt-2 text-xs text-muted">
                <span className="text-profit">{wins} wins</span>
                <span className="text-loss">{losses} losses</span>
              </div>
            </div>
          )}

          {/* Equity curve */}
          <div className="glass rounded-2xl border border-white/[0.08] p-5">
            <h2 className="text-sm font-semibold text-white mb-4">
              Equity Curve — <span className="text-accent font-mono">{activeId}</span>
            </h2>
            {equity.length > 1 ? (
              <EquityChart data={equity} height={260} />
            ) : (
              <div className="flex items-center justify-center h-[260px] text-muted text-sm">
                No equity data
              </div>
            )}
          </div>

          {/* Trade journal */}
          <div className="glass rounded-2xl border border-white/[0.08] p-5">
            <h2 className="text-sm font-semibold text-white mb-4">
              Trade Journal{' '}
              <span className="text-muted font-normal">({trades.length})</span>
            </h2>
            <TradesTable trades={trades} />
          </div>
        </>
      )}
    </div>
  )
}
