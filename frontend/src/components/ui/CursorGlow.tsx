import { useEffect, useState } from 'react'

export default function CursorGlow() {
  const [pos, setPos] = useState({ x: -1000, y: -1000 })

  useEffect(() => {
    const move = (e: MouseEvent) => setPos({ x: e.clientX, y: e.clientY })
    window.addEventListener('mousemove', move)
    return () => window.removeEventListener('mousemove', move)
  }, [])

  return (
    <div
      className="fixed inset-0 pointer-events-none z-0 transition-none"
      style={{
        background: `radial-gradient(700px circle at ${pos.x}px ${pos.y}px,
          rgba(59, 130, 246, 0.04),
          transparent 70%)`,
      }}
    />
  )
}
