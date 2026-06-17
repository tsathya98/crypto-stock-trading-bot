import { motion } from 'framer-motion'
import {
  Briefcase, Wallet, ListOrdered, ReceiptText, KeyRound, RefreshCw,
  FlaskConical, Trophy, Target, TrendingUp,
} from 'lucide-react'
import {
  useBrokerOrders, useBrokerPortfolio, useClosePosition, usePortfolio, useRuntimeSettings,
} from '../api'
import { cn, formatINR, pnlColor } from '../lib/utils'
import type { BrokerRow } from '../types'

function Panel({ icon: Icon, title, count, badge, children }: {
  icon: typeof Briefcase; title: string; count?: number; badge?: string; children: React.ReactNode
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}
      className="glass rounded-2xl border border-white/[0.08] p-5"
    >
      <div className="flex items-center gap-2 mb-4">
        <div className="w-7 h-7 rounded-lg bg-accent/15 flex items-center justify-center">
          <Icon className="w-3.5 h-3.5 text-accent" />
        </div>
        <h2 className="text-sm font-semibold text-white">{title}</h2>
        {badge && (
          <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-accent/15 text-accent">{badge}</span>
        )}
        {count !== undefined && <span className="text-xs text-muted ml-auto">{count}</span>}
      </div>
      {children}
    </motion.div>
  )
}

function Empty({ text }: { text: string }) {
  return <p className="text-sm text-muted">{text}</p>
}

const str = (row: BrokerRow, key: string) => String(row[key] ?? '—')
const num = (row: BrokerRow, key: string) => Number(row[key] ?? 0)

// ---------- Paper (simulated) section ----------

function PaperSection() {
  const { data: portfolio } = usePortfolio()
  const closePos = useClosePosition()
  const open = portfolio?.open ?? []
  const board = portfolio?.scoreboard

  return (
    <Panel icon={FlaskConical} title="Paper Portfolio" badge="SIMULATED" count={open.length}>
      {board && board.trades > 0 && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-4">
          {[
            { label: 'Net P&L', value: `${board.net_pnl >= 0 ? '+' : ''}${formatINR(board.net_pnl, 0)}`, cls: pnlColor(board.net_pnl), icon: Briefcase },
            { label: 'Win rate', value: `${board.win_rate}%`, cls: 'text-white', icon: Trophy },
            { label: 'Avg R', value: `${board.avg_r >= 0 ? '+' : ''}${board.avg_r}R`, cls: pnlColor(board.avg_r), icon: Target },
            { label: 'Closed', value: `${board.wins}/${board.trades}`, cls: 'text-white', icon: TrendingUp },
          ].map((s) => (
            <div key={s.label} className="bg-white/[0.04] rounded-xl border border-white/[0.08] p-3">
              <div className="flex items-center gap-1.5 text-[10px] text-muted uppercase tracking-widest mb-1">
                <s.icon className="w-3 h-3" /> {s.label}
              </div>
              <p className={cn('text-base font-mono font-bold', s.cls)}>{s.value}</p>
            </div>
          ))}
        </div>
      )}
      {open.length === 0 ? (
        <Empty text="No open paper positions — accept an idea on the Dashboard or trade from the Trade page." />
      ) : (
        <div className="space-y-2">
          {open.map((p) => (
            <div key={p.id} className="flex items-center justify-between bg-white/[0.04] rounded-xl px-4 py-3 border border-white/[0.07]">
              <div className="flex items-center gap-3 min-w-0">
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
      )}
    </Panel>
  )
}

// ---------- Real broker section ----------

function BrokerSection() {
  const portfolio = useBrokerPortfolio()
  const orders = useBrokerOrders()

  if (portfolio.isError) {
    return (
      <div className="glass rounded-2xl border border-amber-500/25 p-8 text-center space-y-3">
        <KeyRound className="w-8 h-8 text-amber-400 mx-auto" />
        <p className="text-sm text-white font-medium">Broker session needed for your REAL account</p>
        <p className="text-xs text-muted max-w-md mx-auto">{portfolio.error?.message}</p>
        <p className="text-xs text-muted">
          Run <code className="font-mono text-amber-300">python scripts/ir_login.py</code> (password + OTP),
          then retry. Sessions expire daily; calls also need your whitelisted static IP.
        </p>
        <button
          onClick={() => { portfolio.refetch(); orders.refetch() }}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold glass border border-white/[0.1] text-muted hover:text-white"
        >
          <RefreshCw className="w-3.5 h-3.5" /> Retry
        </button>
      </div>
    )
  }

  // Broker payload shapes drift from the docs — never let one panel crash the page.
  const funds = portfolio.data?.funds?.equity
  const holdings = Array.isArray(portfolio.data?.holdings) ? portfolio.data.holdings : []
  const positions = Array.isArray(portfolio.data?.positions) ? portfolio.data.positions : []
  const brokerOrders = Array.isArray(orders.data?.orders) ? orders.data.orders : []
  const brokerTrades = Array.isArray(orders.data?.trades) ? orders.data.trades : []

  return (
    <>
      <Panel icon={Wallet} title="Funds & Margins" badge="REAL">
        {funds ? (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {[
              { label: 'Available', value: funds.total_available_limit },
              { label: 'Utilised', value: funds.total_utilised_limit },
              { label: 'Total limit', value: funds.total_limit },
              { label: 'Cash', value: funds.totalAvailableLimitDetails?.cash },
            ].map(({ label, value }) => (
              <div key={label} className="bg-white/[0.04] rounded-xl border border-white/[0.08] p-4">
                <p className="text-[10px] text-muted uppercase tracking-widest mb-1.5">{label}</p>
                <p className="text-sm font-mono font-semibold text-white">
                  {value !== undefined ? formatINR(value) : '—'}
                </p>
              </div>
            ))}
          </div>
        ) : <Empty text={portfolio.isLoading ? 'Loading…' : 'No funds data returned.'} />}
      </Panel>

      <Panel icon={Briefcase} title="Demat Holdings (delivery)" badge="REAL" count={holdings.length}>
        {holdings.length === 0 ? (
          <Empty text={portfolio.isLoading ? 'Loading…' : 'No holdings — Delivery buys land here.'} />
        ) : (
          <div className="space-y-2">
            {holdings.map((h, i) => {
              const pnl = (h.close_price - h.average_price) * h.quantity
              return (
                <div key={`${h.isin}-${i}`} className="flex items-center justify-between bg-white/[0.04] rounded-xl px-4 py-3 border border-white/[0.07]">
                  <div className="min-w-0">
                    <p className="font-mono font-semibold text-white text-sm truncate">{h.company_name || h.isin}</p>
                    <p className="text-[11px] text-muted">{h.exchange} · {h.quantity} @ {formatINR(h.average_price)}</p>
                  </div>
                  <div className="text-right ml-3">
                    <p className="text-sm font-mono text-white">{formatINR(h.close_price)}</p>
                    <p className={cn('text-[11px] font-mono', pnlColor(pnl))}>{pnl >= 0 ? '+' : ''}{formatINR(pnl)}</p>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </Panel>

      <Panel icon={ReceiptText} title="Day Positions (intraday)" badge="REAL" count={positions.length}>
        {positions.length === 0 ? (
          <Empty text={portfolio.isLoading ? 'Loading…' : 'No open positions today.'} />
        ) : (
          <div className="space-y-2">
            {positions.map((p, i) => (
              <div key={i} className="flex items-center justify-between bg-white/[0.04] rounded-xl px-4 py-3 border border-white/[0.07]">
                <div className="min-w-0">
                  <p className="font-mono font-semibold text-white text-sm truncate">
                    {str(p, 'company_name') !== '—' ? str(p, 'company_name') : str(p, 'tradingsymbol')}
                  </p>
                  <p className="text-[11px] text-muted">{str(p, 'exchange')} · {str(p, 'product')} · net {str(p, 'net_quantity')}</p>
                </div>
                <span className={cn('text-sm font-mono font-semibold', pnlColor(num(p, 'realised_profit')))}>
                  {formatINR(num(p, 'realised_profit'))}
                </span>
              </div>
            ))}
          </div>
        )}
      </Panel>

      <Panel icon={ListOrdered} title="Orders & Trades (today)" badge="REAL" count={brokerOrders.length}>
        {brokerOrders.length === 0 ? (
          <Empty text={orders.isLoading ? 'Loading…' : 'No orders placed today.'} />
        ) : (
          <div className="space-y-2">
            {brokerOrders.map((o, i) => (
              <div key={`${str(o, 'order_id')}-${i}`} className="flex items-center justify-between bg-white/[0.04] rounded-xl px-4 py-3 border border-white/[0.07]">
                <div className="flex items-center gap-3 min-w-0">
                  <span className={cn('text-[10px] font-bold px-2 py-0.5 rounded flex-shrink-0',
                    str(o, 'transaction_type') === 'Buy' ? 'bg-profit/15 text-profit' : 'bg-loss/15 text-loss')}>
                    {str(o, 'transaction_type').toUpperCase()}
                  </span>
                  <div className="min-w-0">
                    <p className="font-mono font-semibold text-white text-sm truncate">{str(o, 'company_name')}</p>
                    <p className="text-[11px] text-muted">{str(o, 'order_timestamp')} · id {str(o, 'order_id')}</p>
                  </div>
                </div>
                <span className={cn('text-xs font-semibold px-2.5 py-1 rounded-lg flex-shrink-0',
                  str(o, 'status') === 'Traded' ? 'bg-profit/15 text-profit'
                    : str(o, 'status') === 'Rejected' ? 'bg-loss/15 text-loss'
                    : 'bg-white/[0.08] text-muted')}>
                  {str(o, 'status')}
                </span>
              </div>
            ))}
            {brokerTrades.length > 0 && (
              <>
                <p className="text-[10px] text-muted uppercase tracking-widest pt-2">Executions</p>
                {brokerTrades.map((t, i) => (
                  <div key={`t-${i}`} className="flex items-center justify-between bg-white/[0.04] rounded-xl px-4 py-2.5 border border-white/[0.07]">
                    <p className="font-mono text-white text-sm truncate">
                      {str(t, 'transaction_type')} {str(t, 'filled_quantity')} × {str(t, 'company_name')}
                    </p>
                    <p className="text-xs text-muted font-mono">@ {str(t, 'average_price')} · {str(t, 'fill_timestamp')}</p>
                  </div>
                ))}
              </>
            )}
          </div>
        )}
      </Panel>
    </>
  )
}

export default function Portfolio() {
  const { data: runtime } = useRuntimeSettings()
  const liveOnly = runtime?.trading_mode === 'live'

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white tracking-tight">Portfolio</h1>
        <p className="text-sm text-muted mt-0.5">
          {liveOnly
            ? 'Your real InvestRight account — holdings, funds, positions, orders'
            : 'Paper book (simulated) on top, your real InvestRight account below'}
        </p>
      </div>
      {!liveOnly && <PaperSection />}
      <BrokerSection />
    </div>
  )
}
