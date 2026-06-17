import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'
import type { Position } from '../types'

export const cn = (...inputs: ClassValue[]) => twMerge(clsx(inputs))

export const formatINR = (value: number, decimals = 2): string =>
  new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: decimals,
    minimumFractionDigits: decimals,
  }).format(value)

export const pnlColor = (value: number): string =>
  value > 0 ? 'text-profit' : value < 0 ? 'text-loss' : 'text-slate-400'

export const pnlGlow = (value: number): string =>
  value > 0 ? 'glow-text-profit' : value < 0 ? 'glow-text-loss' : ''

export const unrealizedPnl = (p: Pick<Position, 'side' | 'entry_price' | 'qty' | 'last_price'>): number => {
  if (p.last_price === null) return 0
  const dir = p.side === 'BUY' ? 1 : -1
  return (p.last_price - p.entry_price) * p.qty * dir
}
