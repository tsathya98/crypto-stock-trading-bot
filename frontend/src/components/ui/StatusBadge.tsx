import { cn } from '../../lib/utils'

type Status = 'bullish' | 'bearish' | 'neutral' | 'warning' | 'danger' | 'info'

const styles: Record<Status, string> = {
  bullish:  'bg-profit/15 text-profit  border-profit/30',
  bearish:  'bg-loss/15  text-loss    border-loss/30',
  neutral:  'bg-slate-500/15 text-slate-400 border-slate-500/30',
  warning:  'bg-yellow-500/15 text-yellow-400 border-yellow-500/30',
  danger:   'bg-red-500/20   text-red-400    border-red-500/40',
  info:     'bg-accent/15   text-accent     border-accent/30',
}

interface Props {
  status: Status
  children: React.ReactNode
  className?: string
}

export default function StatusBadge({ status, children, className }: Props) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-xs font-medium border',
        styles[status],
        className
      )}
    >
      {children}
    </span>
  )
}
