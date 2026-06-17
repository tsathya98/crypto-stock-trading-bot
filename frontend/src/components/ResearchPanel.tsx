import { motion, AnimatePresence } from 'framer-motion'
import ReactMarkdown from 'react-markdown'
import { Sparkles, Globe, ExternalLink, Loader2, SearchX } from 'lucide-react'
import { formatDistanceToNow } from 'date-fns'
import type { ResearchReport } from '../types'
import { cn } from '../lib/utils'

interface Props {
  report: ResearchReport | undefined
  isPending: boolean
  error: Error | null
  symbol: string
}

export default function ResearchPanel({ report, isPending, error, symbol }: Props) {
  return (
    <AnimatePresence mode="wait">
      {isPending ? (
        <motion.div
          key="loading"
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0 }}
          className="glass rounded-2xl border border-accent/20 p-6 flex items-center gap-3"
        >
          <Loader2 className="w-5 h-5 text-accent animate-spin" />
          <div>
            <p className="text-sm text-white font-medium">Research agents working on {symbol}…</p>
            <p className="text-xs text-muted mt-0.5">
              Searching the Indian web + Google News (India) — the AI brief can take 1–2 min
            </p>
          </div>
        </motion.div>
      ) : error ? (
        <motion.div
          key="error"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          className="glass rounded-2xl border border-loss/30 p-5 flex items-center gap-2 text-sm text-loss"
        >
          <SearchX className="w-4 h-4" /> Research failed — is the API running?
        </motion.div>
      ) : report ? (
        <motion.div
          key={report.symbol}
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          className="space-y-4"
        >
          {/* AI brief (OpenAI web_search agent) */}
          {report.summary && (
            <div className="glass rounded-2xl border border-accent/25 p-5 relative overflow-hidden">
              <div className="absolute -top-16 -right-16 w-44 h-44 bg-accent/[0.08] rounded-full blur-3xl pointer-events-none" />
              <div className="flex items-center gap-2 mb-3">
                <div className="w-7 h-7 rounded-lg bg-accent/15 flex items-center justify-center ring-1 ring-accent/25">
                  <Sparkles className="w-3.5 h-3.5 text-accent" />
                </div>
                <h3 className="text-sm font-semibold text-white">AI Research Brief — {report.symbol}</h3>
                <span className="text-[10px] font-mono text-muted ml-auto uppercase tracking-wider">
                  openai web_search
                </span>
              </div>
              <div className="prose-invert text-[13px] leading-relaxed text-slate-300 [&_strong]:text-white [&_h1]:text-white [&_h2]:text-white [&_h3]:text-white [&_h3]:text-sm [&_h3]:font-semibold [&_h3]:mt-4 [&_h3]:mb-1.5 [&_p]:my-2 [&_li]:my-1 [&_ul]:pl-4 [&_ol]:pl-4 [&_ul]:list-disc [&_ol]:list-decimal">
                <ReactMarkdown>{report.summary}</ReactMarkdown>
              </div>
              {report.citations.length > 0 && (
                <div className="flex flex-wrap gap-1.5 mt-4 pt-3 border-t border-white/[0.06]">
                  {report.citations.map((c) => (
                    <a
                      key={c.url}
                      href={c.url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-[10px] px-2 py-1 rounded-lg bg-white/[0.05] border border-white/[0.08] text-muted hover:text-accent hover:border-accent/40 transition-all max-w-[240px]"
                    >
                      <ExternalLink className="w-2.5 h-2.5 flex-shrink-0" />
                      <span className="truncate">{c.title || new URL(c.url).hostname}</span>
                    </a>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Keyless agent: Google News (India) headlines */}
          <div className="glass rounded-2xl border border-white/[0.08] p-5">
            <div className="flex items-center gap-2 mb-3">
              <div className="w-7 h-7 rounded-lg bg-profit/10 flex items-center justify-center ring-1 ring-profit/20">
                <Globe className="w-3.5 h-3.5 text-profit" />
              </div>
              <h3 className="text-sm font-semibold text-white">Google News India — {report.symbol}</h3>
              <span className="text-[10px] font-mono text-muted ml-auto uppercase tracking-wider">keyless</span>
            </div>
            {report.headlines.length === 0 ? (
              <p className="text-xs text-muted py-3">No recent headlines found.</p>
            ) : (
              <div className="space-y-2">
                {report.headlines.map((h) => (
                  <a
                    key={h.id}
                    href={h.link}
                    target="_blank"
                    rel="noreferrer"
                    className="group flex items-start gap-2.5 rounded-xl px-3 py-2 hover:bg-white/[0.04] transition-colors"
                  >
                    <span
                      className={cn(
                        'w-1.5 h-1.5 rounded-full mt-1.5 flex-shrink-0',
                        h.sentiment > 0 ? 'bg-profit' : h.sentiment < 0 ? 'bg-loss' : 'bg-slate-600'
                      )}
                    />
                    <div className="min-w-0">
                      <p className="text-xs text-slate-300 leading-snug group-hover:text-white transition-colors">
                        {h.title}
                      </p>
                      <p className="text-[10px] text-muted mt-0.5">
                        {h.source} · {formatDistanceToNow(new Date(h.published), { addSuffix: true })}
                      </p>
                    </div>
                  </a>
                ))}
              </div>
            )}
          </div>
        </motion.div>
      ) : null}
    </AnimatePresence>
  )
}
