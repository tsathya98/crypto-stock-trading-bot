import { cn, formatINR, pnlColor, unrealizedPnl } from '../../lib/utils'
import StatusBadge from '../ui/StatusBadge'
import type { Position } from '../../types'

interface Props {
  positions: Position[]
}

export default function PositionsTable({ positions }: Props) {
  if (!positions.length) {
    return (
      <p className="text-sm text-muted text-center py-10">
        Flat — no open positions
      </p>
    )
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-[11px] text-muted uppercase tracking-wider border-b border-white/[0.07]">
            {['Symbol', 'Side', 'Qty', 'Entry', 'LTP', 'Unr. P&L', 'Stop', 'Target', 'Strategy'].map((h) => (
              <th key={h} className="text-left pb-2.5 pr-4 font-medium last:pr-0">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-white/[0.05]">
          {positions.map((p) => {
            const upnl = unrealizedPnl(p)
            return (
              <tr key={p.symbol} className="hover:bg-white/[0.03] transition-colors">
                <td className="py-3 pr-4 font-mono font-semibold text-white">{p.symbol}</td>
                <td className="py-3 pr-4">
                  <StatusBadge status={p.side === 'BUY' ? 'bullish' : 'bearish'}>
                    {p.side}
                  </StatusBadge>
                </td>
                <td className="py-3 pr-4 font-mono text-slate-300">{p.qty}</td>
                <td className="py-3 pr-4 font-mono text-slate-300">{formatINR(p.entry_price)}</td>
                <td className="py-3 pr-4 font-mono text-slate-300">
                  {p.last_price != null ? formatINR(p.last_price) : '—'}
                </td>
                <td className={cn('py-3 pr-4 font-mono font-semibold', pnlColor(upnl))}>
                  {formatINR(upnl)}
                </td>
                <td className="py-3 pr-4 font-mono text-loss/80">{formatINR(p.stop)}</td>
                <td className="py-3 pr-4 font-mono text-profit/80">
                  {p.target > 0 ? formatINR(p.target) : '—'}
                </td>
                <td className="py-3 text-muted text-xs">{p.strategy}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
