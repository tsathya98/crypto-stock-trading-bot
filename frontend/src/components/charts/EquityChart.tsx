import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
} from 'recharts'
import { format, parseISO } from 'date-fns'
import type { TooltipProps } from 'recharts'
import type { EquityPoint } from '../../types'

interface Props {
  data: EquityPoint[]
  height?: number
  color?: string
}

const CustomTooltip = ({ active, payload, label }: TooltipProps<number, string>) => {
  if (!active || !payload?.length) return null
  return (
    <div className="glass rounded-lg px-3 py-2 text-xs border border-white/[0.08] shadow-xl">
      <p className="text-muted mb-0.5">{label}</p>
      <p className="font-mono font-semibold text-accent">
        ₹{(payload[0].value ?? 0).toLocaleString('en-IN', { maximumFractionDigits: 0 })}
      </p>
    </div>
  )
}

export default function EquityChart({ data, height = 220, color = '#3b82f6' }: Props) {
  const formatted = data.map((d) => ({
    ...d,
    ts: (() => {
      try { return format(parseISO(d.ts), 'HH:mm') } catch { return d.ts }
    })(),
  }))

  const values = data.map((d) => d.equity)
  const min = values.length ? Math.min(...values) * 0.999 : 0
  const max = values.length ? Math.max(...values) * 1.001 : 1

  const gradId = `equityGrad_${color.replace('#', '')}`

  return (
    <ResponsiveContainer width="100%" height={height}>
      <AreaChart data={formatted} margin={{ top: 5, right: 8, left: 0, bottom: 0 }}>
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="5%"  stopColor={color} stopOpacity={0.22} />
            <stop offset="95%" stopColor={color} stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.04)" />
        <XAxis
          dataKey="ts"
          tick={{ fill: '#6b7280', fontSize: 10 }}
          tickLine={false}
          axisLine={false}
          interval="preserveStartEnd"
        />
        <YAxis
          domain={[min, max]}
          tick={{ fill: '#6b7280', fontSize: 10 }}
          tickLine={false}
          axisLine={false}
          tickFormatter={(v) => `₹${(v / 1000).toFixed(0)}k`}
          width={52}
        />
        <Tooltip content={<CustomTooltip />} cursor={{ stroke: 'rgba(255,255,255,0.1)', strokeWidth: 1 }} />
        <Area
          type="monotone"
          dataKey="equity"
          stroke={color}
          strokeWidth={2}
          fill={`url(#${gradId})`}
          dot={false}
          activeDot={{ r: 4, fill: color, strokeWidth: 0 }}
        />
      </AreaChart>
    </ResponsiveContainer>
  )
}
