import { motion } from 'framer-motion'
import { Link } from 'react-router-dom'
import { Compass, Loader2 } from 'lucide-react'
import { useDiscover } from '../api'
import { cn, formatINR } from '../lib/utils'

// NSE-wide factor leaders with the full WHY per stock. Rows link to the Trade
// ticket — this panel surfaces ideas; execution lives on /trade.
export default function DiscoverPanel() {
  const { data, isLoading } = useDiscover(10)

  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      className="glass rounded-2xl border border-white/[0.08] p-5"
    >
      <div className="flex items-center gap-2 mb-1.5">
        <div className="w-7 h-7 rounded-lg bg-accent/15 flex items-center justify-center">
          <Compass className="w-3.5 h-3.5 text-accent" />
        </div>
        <h2 className="text-sm font-semibold text-white">Discover — NSE-wide factor leaders</h2>
        {isLoading && <Loader2 className="w-3.5 h-3.5 animate-spin text-muted ml-auto" />}
      </div>
      <p className="text-xs text-muted mb-4">
        The full NSE list scored on proven factors — volatility-adjusted momentum, 200-DMA trend,
         52-week-high proximity, RSI — plus analyst ratings. Each row shows why it ranks. Click to trade.
      </p>
      {!isLoading && !data?.items.length && (
        <p className="text-sm text-muted">No discovery data yet — first build can take a minute.</p>
      )}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-2">
        {data?.items.map((item) => (
          <Link
            key={item.symbol}
            to={`/trade?symbol=${encodeURIComponent(item.symbol)}`}
            className="block bg-white/[0.04] rounded-xl px-4 py-3 border border-white/[0.07] hover:bg-accent/10 hover:border-accent/30 transition-colors"
          >
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2 min-w-0">
                <span className="font-mono font-bold text-white text-sm">{item.symbol}</span>
                <span
                  className={cn(
                    'text-[10px] font-semibold px-1.5 py-0.5 rounded',
                    item.score > 15 ? 'bg-profit/15 text-profit'
                      : item.score < -15 ? 'bg-loss/15 text-loss'
                      : 'bg-white/[0.08] text-muted'
                  )}
                >
                  {item.score > 0 ? `+${item.score}` : item.score}
                </span>
                <span className="text-[11px] text-muted truncate">{item.name}</span>
              </div>
              <span className="font-mono text-sm text-slate-300 flex-shrink-0">
                {formatINR(item.close)}
              </span>
            </div>
            {/* The WHY: full factor readout behind the rank */}
            <p className="text-[11px] text-slate-300 mt-1.5 leading-relaxed">
              {item.detail}
            </p>
            <p className="text-[11px] text-muted mt-0.5">
              {item.analyst
                ? `Analysts: ${item.analyst.buy_pct}% rate buy (${item.analyst.strongBuy} strong buy, `
                  + `${item.analyst.buy} buy, ${item.analyst.hold} hold, `
                  + `${item.analyst.sell + item.analyst.strongSell} sell of ${item.analyst.total})`
                : 'Analysts: no coverage data'}
            </p>
          </Link>
        ))}
      </div>
    </motion.div>
  )
}
