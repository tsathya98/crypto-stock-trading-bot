import { useEffect } from 'react'
import { motion, useMotionValue, useSpring, useTransform } from 'framer-motion'

interface Props {
  value: number
  decimals?: number
  prefix?: string
  suffix?: string
  className?: string
}

export default function AnimatedNumber({ value, decimals = 0, prefix = '', suffix = '', className }: Props) {
  const mv = useMotionValue(value)
  const spring = useSpring(mv, { stiffness: 90, damping: 22 })
  const display = useTransform(spring, (v) =>
    `${prefix}${v.toLocaleString('en-IN', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    })}${suffix}`
  )

  useEffect(() => { mv.set(value) }, [value, mv])

  return <motion.span className={className}>{display}</motion.span>
}
