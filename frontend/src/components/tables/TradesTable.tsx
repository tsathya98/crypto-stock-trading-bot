import { format, parseISO } from 'date-fns'
import { cn, formatINR, pnlColor } from '../../lib/utils'
import StatusBadge from '../ui/StatusBadge'
import type { Trade } from '../../types'

interface Props {
  trades: Trade[]
}

const fmtTime = (ts: string) => {
  try { return format(parseISO(ts), 'HH:mm') } catch { return ts }
}

export default function TradesTable({ trades }: Props) {
  if (!trades.length) {
    return (
      <p className="text-sm text-muted text-center py-10">
        No closed trades yet
      </p>
    )
  }

  const sorted = [...trades].reverse()

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-[11px] text-muted uppercase tracking-wider border-b border-white/[0.07]">
            {['Symbol', 'Side', 'Qty', 'Entry', 'Exit', 'Net P&L', 'Costs', 'Reason', 'Strategy', 'Time'].map(
              (h) => (
                <th key={h} className="text-left pb-2.5 pr-4 font-medium last:pr-0">
                  {h}
                </th>
              )
            )}
          </tr>
        </thead>
        <tbody className="divide-y divide-white/[0.05]">
          {sorted.map((t, i) => (
            <tr key={i} className="hover:bg-white/[0.03] transition-colors">
              <td className="py-3 pr-4 font-mono font-semibold text-white">{t.symbol}</td>
              <td className="py-3 pr-4">
                <StatusBadge status={t.side === 'BUY' ? 'bullish' : 'bearish'}>{t.side}</StatusBadge>
              </td>
              <td className="py-3 pr-4 font-mono text-slate-300">{t.qty}</td>
              <td className="py-3 pr-4 font-mono text-slate-300">{formatINR(t.entry_price)}</td>
              <td className="py-3 pr-4 font-mono text-slate-300">{formatINR(t.exit_price)}</td>
              <td className={cn('py-3 pr-4 font-mono font-bold', pnlColor(t.net_pnl))}>
                {formatINR(t.net_pnl)}
              </td>
              <td className="py-3 pr-4 font-mono text-muted text-xs">{formatINR(t.costs)}</td>
              <td className="py-3 pr-4">
                <StatusBadge status={t.net_pnl >= 0 ? 'bullish' : 'bearish'} className="text-[10px]">
                  {t.exit_reason}
                </StatusBadge>
              </td>
              <td className="py-3 pr-4 text-muted text-xs">{t.strategy}</td>
              <td className="py-3 font-mono text-muted text-[11px]">{fmtTime(t.exit_ts)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
