import { useRef, useState } from 'react'
import { motion } from 'framer-motion'
import { Activity, ArrowRight, Crown, Lock, TrendingDown, TrendingUp, User } from 'lucide-react'
import { useNews, useCandles } from '../api'
import { cn } from '../lib/utils'

function Sparkline({ symbol }: { symbol: string }) {
  const { data: candles = [] } = useCandles(symbol)
  const closes = candles.slice(-40).map((c) => c.close)
  if (closes.length < 2) return null
  const min = Math.min(...closes)
  const max = Math.max(...closes)
  const up = closes[closes.length - 1] >= closes[0]
  const pct = ((closes[closes.length - 1] - closes[0]) / closes[0]) * 100
  const points = closes
    .map((v, i) => `${(i / (closes.length - 1)) * 100},${30 - ((v - min) / (max - min || 1)) * 28}`)
    .join(' ')
  return (
    <div className="flex items-center justify-between gap-3">
      <div>
        <p className="text-[11px] font-mono font-bold text-white">{symbol}</p>
        <p className={cn('text-[10px] font-mono flex items-center gap-0.5', up ? 'text-profit' : 'text-loss')}>
          {up ? <TrendingUp className="w-2.5 h-2.5" /> : <TrendingDown className="w-2.5 h-2.5" />}
          {pct >= 0 ? '+' : ''}{pct.toFixed(2)}%
        </p>
      </div>
      <svg viewBox="0 0 100 32" className="w-24 h-8" preserveAspectRatio="none">
        <polyline
          points={points} fill="none"
          stroke={up ? '#00d57a' : '#ff4d6a'} strokeWidth="1.5"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
    </div>
  )
}

export default function Login({ onLogin }: { onLogin: () => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [tilt, setTilt] = useState({ x: 0, y: 0 })
  const containerRef = useRef<HTMLDivElement>(null)
  const { data: news = [] } = useNews(20)

  const handleMouse = (e: React.MouseEvent) => {
    const rect = containerRef.current?.getBoundingClientRect()
    if (!rect) return
    setTilt({
      x: ((e.clientX - rect.left) / rect.width - 0.5) * 2,
      y: ((e.clientY - rect.top) / rect.height - 0.5) * 2,
    })
  }

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!username.trim() || !password.trim()) return
    localStorage.setItem('nse-bot-auth', username.trim())
    onLogin()
  }

  const tickerItems = news.slice(0, 12)
  const headlines = [...tickerItems, ...tickerItems] // duplicated for seamless loop

  return (
    <div
      ref={containerRef}
      onMouseMove={handleMouse}
      className="relative min-h-screen overflow-hidden bg-[#030712] grid-bg flex items-center justify-center px-4"
    >
      {/* Aurora blobs — parallax with cursor */}
      <div
        className="absolute w-[600px] h-[600px] rounded-full bg-accent/20 blur-[140px] pointer-events-none transition-transform duration-500 ease-out"
        style={{ top: '-15%', left: '-10%', transform: `translate(${tilt.x * 30}px, ${tilt.y * 30}px)` }}
      />
      <div
        className="absolute w-[500px] h-[500px] rounded-full bg-purple-600/15 blur-[130px] pointer-events-none transition-transform duration-700 ease-out"
        style={{ bottom: '-20%', right: '-5%', transform: `translate(${tilt.x * -40}px, ${tilt.y * -40}px)` }}
      />
      <div
        className="absolute w-[400px] h-[400px] rounded-full bg-profit/10 blur-[120px] pointer-events-none transition-transform duration-600 ease-out"
        style={{ top: '40%', left: '55%', transform: `translate(${tilt.x * 20}px, ${tilt.y * 20}px)` }}
      />

      {/* News ticker */}
      {tickerItems.length > 0 && (
        <div className="absolute top-0 inset-x-0 border-b border-white/[0.06] bg-black/30 backdrop-blur-md overflow-hidden py-2 z-20">
          <div className="flex gap-10 whitespace-nowrap animate-ticker">
            {headlines.map((n, i) => (
              <span key={`${n.id}-${i}`} className="text-[11px] text-slate-400 flex items-center gap-2 flex-shrink-0">
                <span className={cn(
                  'w-1.5 h-1.5 rounded-full flex-shrink-0',
                  n.sentiment > 0 ? 'bg-profit' : n.sentiment < 0 ? 'bg-loss' : 'bg-slate-600'
                )} />
                {n.title}
              </span>
            ))}
          </div>
        </div>
      )}

      <div className="relative z-10 w-full max-w-5xl grid grid-cols-1 lg:grid-cols-[1fr_420px] gap-8 items-center py-20">
        {/* Left: floating glass news / trends */}
        <div className="hidden lg:block relative h-[520px]" style={{ perspective: '1200px' }}>
          <motion.div
            initial={{ opacity: 0, y: 30 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.2, duration: 0.6 }}
            className="absolute top-0 left-0 w-72 glass rounded-2xl border border-white/[0.1] p-4 shadow-2xl"
            style={{ transform: `rotateY(${tilt.x * 4}deg) rotateX(${tilt.y * -4}deg)` }}
          >
            <p className="text-[10px] text-muted uppercase tracking-widest mb-3">Market Pulse</p>
            <div className="space-y-3">
              {['RELIANCE', 'HDFCBANK', 'INFY'].map((s) => <Sparkline key={s} symbol={s} />)}
            </div>
          </motion.div>

          <motion.div
            initial={{ opacity: 0, y: 30 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.35, duration: 0.6 }}
            className="absolute top-44 right-0 w-80 glass rounded-2xl border border-amber-500/20 p-4 shadow-2xl"
            style={{ transform: `rotateY(${tilt.x * -5}deg) rotateX(${tilt.y * 5}deg)` }}
          >
            <p className="text-[10px] text-amber-400 uppercase tracking-widest mb-3 flex items-center gap-1.5">
              <Crown className="w-3 h-3" /> Billionaire Watch
            </p>
            {news.filter((n) => n.billionaires.length).slice(0, 2).map((n) => (
              <p key={n.id} className="text-[11px] text-slate-300 leading-snug mb-2.5 line-clamp-2">{n.title}</p>
            ))}
            {news.filter((n) => n.billionaires.length).length === 0 && (
              <p className="text-[11px] text-muted">Listening for marquee investor moves…</p>
            )}
          </motion.div>

          <motion.div
            initial={{ opacity: 0, y: 30 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.5, duration: 0.6 }}
            className="absolute bottom-6 left-10 w-72 glass rounded-2xl border border-white/[0.1] p-4 shadow-2xl"
            style={{ transform: `rotateY(${tilt.x * 3}deg) rotateX(${tilt.y * -3}deg)` }}
          >
            <p className="text-[10px] text-muted uppercase tracking-widest mb-3">Latest Headlines</p>
            {news.slice(0, 3).map((n) => (
              <div key={n.id} className="flex items-start gap-2 mb-2.5">
                <span className={cn(
                  'w-1 h-1 rounded-full mt-1.5 flex-shrink-0',
                  n.sentiment > 0 ? 'bg-profit' : n.sentiment < 0 ? 'bg-loss' : 'bg-slate-600'
                )} />
                <p className="text-[11px] text-slate-300 leading-snug line-clamp-2">{n.title}</p>
              </div>
            ))}
          </motion.div>
        </div>

        {/* Right: login card */}
        <motion.div
          initial={{ opacity: 0, scale: 0.96 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ duration: 0.5 }}
          className="glass rounded-3xl border border-white/[0.12] p-8 shadow-2xl relative overflow-hidden"
          style={{ transform: `rotateY(${tilt.x * -2}deg) rotateX(${tilt.y * 2}deg)` }}
        >
          <div className="absolute -top-20 -right-20 w-56 h-56 bg-accent/15 rounded-full blur-3xl pointer-events-none" />

          <div className="flex items-center gap-3 mb-8">
            <div className="w-11 h-11 rounded-2xl bg-accent/20 flex items-center justify-center ring-1 ring-accent/30">
              <Activity className="w-5 h-5 text-accent" />
            </div>
            <div>
              <h1 className="text-lg font-bold text-white leading-tight">NSE Bot</h1>
              <p className="text-[11px] text-muted">Intraday command center</p>
            </div>
          </div>

          <h2 className="text-2xl font-bold text-white mb-1">Welcome back</h2>
          <p className="text-sm text-muted mb-7">Sign in to your trading desk</p>

          <form onSubmit={submit} className="space-y-4">
            <div className="relative group">
              <User className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-muted group-focus-within:text-accent transition-colors" />
              <input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="Username"
                className="w-full bg-white/[0.05] border border-white/[0.1] rounded-xl pl-10 pr-4 py-3 text-sm text-white placeholder:text-muted outline-none focus:border-accent/60 focus:bg-white/[0.07] focus:ring-2 focus:ring-accent/20 transition-all"
              />
            </div>
            <div className="relative group">
              <Lock className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-muted group-focus-within:text-accent transition-colors" />
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Password"
                className="w-full bg-white/[0.05] border border-white/[0.1] rounded-xl pl-10 pr-4 py-3 text-sm text-white placeholder:text-muted outline-none focus:border-accent/60 focus:bg-white/[0.07] focus:ring-2 focus:ring-accent/20 transition-all"
              />
            </div>
            <button
              type="submit"
              className="w-full flex items-center justify-center gap-2 bg-accent hover:bg-accent/90 text-white text-sm font-semibold py-3 rounded-xl shadow-lg shadow-accent/30 hover:shadow-accent/50 hover:-translate-y-0.5 active:translate-y-0 transition-all duration-200 group"
            >
              Enter the desk
              <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" />
            </button>
          </form>

          <p className="text-[11px] text-muted text-center mt-6">
            Paper trading only — no real money, no real credentials
          </p>
        </motion.div>
      </div>
    </div>
  )
}
