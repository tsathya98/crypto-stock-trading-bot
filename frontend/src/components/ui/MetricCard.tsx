import { useState } from 'react'
import { motion } from 'framer-motion'
import { cn } from '../../lib/utils'
import type { LucideIcon } from 'lucide-react'

interface Props {
  title: string
  value: React.ReactNode
  delta?: React.ReactNode
  icon?: LucideIcon
  glowColor?: string
  className?: string
}

export default function MetricCard({
  title,
  value,
  delta,
  icon: Icon,
  glowColor = 'rgba(59,130,246,0.15)',
  className,
}: Props) {
  const [glow, setGlow] = useState({ x: 50, y: 50 })
  const [tilt, setTilt] = useState({ x: 0, y: 0 })

  const onMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect()
    const nx = (e.clientX - r.left) / r.width
    const ny = (e.clientY - r.top) / r.height
    setGlow({ x: nx * 100, y: ny * 100 })
    setTilt({ x: (ny - 0.5) * -8, y: (nx - 0.5) * 8 })
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35 }}
      onMouseMove={onMove}
      onMouseLeave={() => setTilt({ x: 0, y: 0 })}
      style={{
        transform: `perspective(900px) rotateX(${tilt.x}deg) rotateY(${tilt.y}deg)`,
        transition: 'transform 0.18s ease',
        background: `radial-gradient(200px circle at ${glow.x}% ${glow.y}%, ${glowColor}, transparent 70%), #0d1117`,
      }}
      className={cn(
        'relative rounded-2xl border border-white/[0.08] p-5 overflow-hidden card-shine',
        className
      )}
    >
      <div className="flex items-start justify-between mb-3">
        <p className="text-[11px] font-medium text-muted uppercase tracking-widest">{title}</p>
        {Icon && (
          <div className="w-7 h-7 rounded-lg bg-white/[0.06] flex items-center justify-center flex-shrink-0">
            <Icon className="w-3.5 h-3.5 text-muted" />
          </div>
        )}
      </div>
      <div className="text-2xl font-semibold font-mono text-white leading-none">{value}</div>
      {delta && <div className="mt-2 text-xs">{delta}</div>}
    </motion.div>
  )
}
