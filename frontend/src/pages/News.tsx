import { useMemo, useState } from 'react'
import { motion } from 'framer-motion'
import { Newspaper, Crown, TrendingUp, TrendingDown, Minus, ExternalLink, RefreshCw, Radio, Bot, KeyRound } from 'lucide-react'
import { formatDistanceToNow } from 'date-fns'
import { useNews, useBillionaireNews, useNewsAgents } from '../api'
import { cn } from '../lib/utils'
import type { NewsItem } from '../types'

const CATEGORY_STYLE: Record<string, string> = {
  'Stocks':           'bg-accent/10 text-accent ring-accent/25',
  'Earnings':         'bg-purple-500/10 text-purple-400 ring-purple-500/25',
  'IPO & Deals':      'bg-cyan-500/10 text-cyan-400 ring-cyan-500/25',
  'Commodities':      'bg-amber-500/10 text-amber-400 ring-amber-500/25',
  'Currency':         'bg-emerald-500/10 text-emerald-400 ring-emerald-500/25',
  'Economy & Policy': 'bg-rose-500/10 text-rose-400 ring-rose-500/25',
  'Markets':          'bg-white/[0.06] text-slate-400 ring-white/10',
}

const sentimentMeta = (s: number) =>
  s > 0
    ? { icon: TrendingUp, cls: 'text-profit bg-profit/10 ring-profit/20', label: `Bullish +${s}` }
    : s < 0
      ? { icon: TrendingDown, cls: 'text-loss bg-loss/10 ring-loss/20', label: `Bearish ${s}` }
      : { icon: Minus, cls: 'text-slate-400 bg-white/[0.06] ring-white/10', label: 'Neutral' }

const timeAgo = (iso: string) => {
  try {
    return formatDistanceToNow(new Date(iso), { addSuffix: true })
  } catch {
    return ''
  }
}

// Plain card on purpose: backdrop-filter blur on dozens of list items tanks
// scrolling performance, and only the first few rows animate in.
function NewsCard({ item, index }: { item: NewsItem; index: number }) {
  const meta = sentimentMeta(item.sentiment)
  const Icon = meta.icon
  const animated = index < 12

  return (
    <motion.a
      href={item.link}
      target="_blank"
      rel="noreferrer"
      initial={animated ? { opacity: 0, y: 12 } : false}
      animate={animated ? { opacity: 1, y: 0 } : undefined}
      transition={{ delay: Math.min(index * 0.03, 0.3), duration: 0.25 }}
      className="group block cv-auto card-flat rounded-2xl border border-white/[0.08] p-4 hover:border-accent/40 hover:bg-white/[0.04] transition-colors"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2 mb-1.5">
            <span className="text-[10px] font-mono uppercase tracking-widest text-accent">{item.source}</span>
            <span className="text-[10px] text-muted">{timeAgo(item.published)}</span>
            <span className={cn('text-[10px] font-medium px-2 py-0.5 rounded-full ring-1', CATEGORY_STYLE[item.category] ?? CATEGORY_STYLE.Markets)}>
              {item.category}
            </span>
          </div>
          <h3 className="text-[13px] font-medium text-slate-200 leading-snug group-hover:text-white transition-colors">
            {item.title}
          </h3>
          {item.summary && (
            <p className="text-xs text-muted mt-1.5 line-clamp-2">{item.summary}</p>
          )}
          <div className="flex flex-wrap items-center gap-1.5 mt-2.5">
            <span className={cn('inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-full ring-1', meta.cls)}>
              <Icon className="w-3 h-3" />
              {meta.label}
            </span>
            {item.symbols.map((s) => (
              <span key={s} className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-accent/10 text-accent ring-1 ring-accent/20">
                {s}
              </span>
            ))}
            {item.billionaires.slice(0, 2).map((b) => (
              <span key={b} className="inline-flex items-center gap-1 text-[10px] px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-400 ring-1 ring-amber-500/20 capitalize">
                <Crown className="w-2.5 h-2.5" />
                {b}
              </span>
            ))}
          </div>
        </div>
        <ExternalLink className="w-3.5 h-3.5 text-muted opacity-0 group-hover:opacity-100 transition-opacity flex-shrink-0 mt-1" />
      </div>
    </motion.a>
  )
}

export default function News() {
  const [sentiment, setSentiment] = useState<'all' | 'bullish' | 'bearish' | 'stocks'>('all')
  const [category, setCategory] = useState('All')
  const { data: news = [], isLoading, isFetching, refetch } = useNews(80)
  const { data: billionaires = [] } = useBillionaireNews(12)
  const { data: agents = [] } = useNewsAgents()

  const categories = useMemo(() => {
    const counts = new Map<string, number>()
    for (const n of news) counts.set(n.category, (counts.get(n.category) ?? 0) + 1)
    return [['All', news.length] as const, ...[...counts.entries()].sort((a, b) => b[1] - a[1])]
  }, [news])

  const filtered = useMemo(
    () =>
      news.filter(
        (n) =>
          (category === 'All' || n.category === category) &&
          (sentiment === 'bullish' ? n.sentiment > 0
            : sentiment === 'bearish' ? n.sentiment < 0
            : sentiment === 'stocks' ? n.symbols.length > 0
            : true)
      ),
    [news, category, sentiment]
  )

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white tracking-tight flex items-center gap-2.5">
            News Radar
            <span className="inline-flex items-center gap-1.5 text-[10px] font-mono font-medium text-profit bg-profit/10 px-2 py-1 rounded-full ring-1 ring-profit/20">
              <Radio className="w-3 h-3 animate-pulse" />
              LIVE
            </span>
          </h1>
          <p className="text-sm text-muted mt-0.5">
            {news.length} purely-Indian stories from {agents.filter((a) => a.active).length} agents — works with zero API keys
          </p>
        </div>
        <button
          onClick={() => refetch()}
          className="flex items-center gap-2 px-3 py-2 rounded-xl glass border border-white/[0.08] text-xs text-muted hover:text-white hover:border-white/20 transition-all"
        >
          <RefreshCw className={cn('w-3.5 h-3.5', isFetching && 'animate-spin')} />
          Refresh
        </button>
      </div>

      {/* Agent fleet */}
      {agents.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {agents.map((a) => (
            <div
              key={a.name}
              title={a.detail}
              className={cn(
                'flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl text-[11px] glass border',
                a.active
                  ? 'border-white/[0.1] text-slate-300'
                  : 'border-white/[0.06] text-muted opacity-60'
              )}
            >
              <Bot className={cn('w-3 h-3', a.active ? 'text-profit' : 'text-muted')} />
              {a.name}
              {a.needs_key && <KeyRound className="w-2.5 h-2.5 text-amber-400" />}
              <span className={cn('w-1.5 h-1.5 rounded-full', a.active ? 'bg-profit animate-pulse-slow' : 'bg-slate-600')} />
            </div>
          ))}
        </div>
      )}

      {/* Billionaire watch */}
      <motion.div
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        className="glass rounded-2xl border border-amber-500/20 p-5 relative overflow-hidden"
      >
        <div className="absolute -top-16 -right-16 w-48 h-48 bg-amber-500/[0.07] rounded-full blur-3xl pointer-events-none" />
        <div className="flex items-center gap-2 mb-4">
          <div className="w-8 h-8 rounded-xl bg-amber-500/15 flex items-center justify-center ring-1 ring-amber-500/25">
            <Crown className="w-4 h-4 text-amber-400" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-white">What are the billionaires saying?</h2>
            <p className="text-[11px] text-muted">Marquee investors & promoters, ranked by Indian-market relevance</p>
          </div>
        </div>
        {billionaires.length === 0 ? (
          <p className="text-xs text-muted py-4 text-center">No billionaire chatter right now — the agent keeps listening.</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {billionaires.slice(0, 6).map((item) => (
              <a
                key={item.id}
                href={item.link}
                target="_blank"
                rel="noreferrer"
                className="group rounded-xl bg-white/[0.04] border border-white/[0.07] p-3.5 hover:border-amber-500/40 hover:bg-amber-500/[0.05] transition-colors"
              >
                <div className="flex flex-wrap items-center gap-1.5 mb-1.5">
                  {item.billionaires.slice(0, 2).map((b) => (
                    <span key={b} className="text-[10px] font-semibold text-amber-400 capitalize">{b}</span>
                  ))}
                  <span className="text-[10px] text-muted ml-auto">{timeAgo(item.published)}</span>
                </div>
                <p className="text-xs text-slate-300 leading-snug line-clamp-3 group-hover:text-white transition-colors">
                  {item.title}
                </p>
                <p className="text-[10px] text-muted mt-2 font-mono uppercase tracking-wider">{item.source}</p>
              </a>
            ))}
          </div>
        )}
      </motion.div>

      {/* Category chips */}
      <div className="flex flex-wrap gap-2">
        {categories.map(([name, count]) => (
          <button
            key={name}
            onClick={() => setCategory(name)}
            className={cn(
              'flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium transition-colors',
              category === name
                ? 'bg-accent text-white shadow-lg shadow-accent/30 ring-1 ring-accent/50'
                : 'card-flat border border-white/[0.08] text-muted hover:text-white hover:border-white/20'
            )}
          >
            {name}
            <span className={cn('text-[10px] font-mono', category === name ? 'text-white/70' : 'text-muted')}>
              {count}
            </span>
          </button>
        ))}
      </div>

      {/* Sentiment filters */}
      <div className="flex flex-wrap gap-2">
        {([
          ['all', 'All'],
          ['bullish', 'Bullish'],
          ['bearish', 'Bearish'],
          ['stocks', 'My Universe'],
        ] as const).map(([key, label]) => (
          <button
            key={key}
            onClick={() => setSentiment(key)}
            className={cn(
              'px-3 py-1.5 rounded-xl text-xs font-medium transition-colors',
              sentiment === key
                ? 'bg-white/[0.12] text-white ring-1 ring-white/25'
                : 'card-flat border border-white/[0.08] text-muted hover:text-white hover:border-white/20'
            )}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Feed */}
      {isLoading ? (
        <div className="flex items-center justify-center h-48 text-muted text-sm gap-2">
          <RefreshCw className="w-4 h-4 animate-spin" /> Scanning feeds…
        </div>
      ) : filtered.length === 0 ? (
        <div className="card-flat rounded-2xl border border-white/[0.08] p-10 text-center">
          <Newspaper className="w-8 h-8 text-muted mx-auto mb-3 opacity-40" />
          <p className="text-slate-400 text-sm">Nothing matches these filters right now</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
          {filtered.map((item, i) => (
            <NewsCard key={item.id} item={item} index={i} />
          ))}
        </div>
      )}
    </div>
  )
}
