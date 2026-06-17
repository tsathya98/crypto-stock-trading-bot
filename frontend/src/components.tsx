import { ReactNode, useEffect, useState } from "react";
import { animate, motion, useMotionValue } from "framer-motion";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  AgentState,
  DashState,
  EdgeResults,
  Order,
  OpenPosition,
  Signal,
  ago,
  fmtQty,
  fts,
  inr,
  pct,
  signed,
  tone,
} from "./lib";

/* Smoothly tween a number to its new value whenever it changes. */
function AnimatedNumber({ value, format }: { value: number; format: (v: number) => string }) {
  const mv = useMotionValue(value);
  const [text, setText] = useState(() => format(value));
  useEffect(() => {
    const controls = animate(mv, value, {
      duration: 0.6,
      ease: "easeOut",
      onUpdate: (v) => setText(format(v)),
    });
    return controls.stop;
  }, [value]);
  return <span className="tnum">{text}</span>;
}

export function Badge({ children, color }: { children: ReactNode; color: string }) {
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium"
      style={{ borderColor: `${color}55`, background: `${color}1a`, color }}
    >
      {children}
    </span>
  );
}

export function Header({ s, beat }: { s: DashState; beat: number }) {
  const markets = s.watchlist.split(",").map((m) => m.trim()).filter(Boolean);
  return (
    <header className="mb-6 flex flex-wrap items-center justify-between gap-4">
      <div className="flex items-center gap-3">
        <div className="relative grid h-10 w-10 place-items-center rounded-xl bg-accent/15 text-lg">
          ◈
          <span className="pulse-ring absolute inset-0 rounded-xl border border-accent" key={beat} />
        </div>
        <div>
          <h1 className="text-lg font-semibold leading-tight">Crypto Agent</h1>
          <p className="text-xs text-muted">CoinDCX spot · paper book</p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {markets.map((m) => (
          <span key={m} className="rounded-md border border-edge bg-base/40 px-2 py-1 text-xs text-muted">
            {m}
          </span>
        ))}
        {s.agent_state?.halted && <Badge color="#fb7185">⛔ HALTED</Badge>}
        <Badge color={s.dry_run ? "#34d399" : "#fbbf24"}>
          {s.dry_run ? "PAPER · DRY-RUN" : "● LIVE"}
        </Badge>
      </div>
    </header>
  );
}

export function StatCard({
  label,
  value,
  format,
  sub,
  toneClass,
}: {
  label: string;
  value: number;
  format: (v: number) => string;
  sub?: string;
  toneClass?: string;
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      className="card p-4"
    >
      <div className="text-xs font-medium text-muted">{label}</div>
      <div className={`mt-1 text-xl font-semibold sm:text-2xl ${toneClass ?? "text-text"}`}>
        <AnimatedNumber value={value} format={format} />
      </div>
      {sub && <div className="mt-0.5 text-xs text-muted">{sub}</div>}
    </motion.div>
  );
}

export function Stats({ s }: { s: DashState }) {
  const equity = s.equity[s.equity.length - 1]?.equity ?? s.book.starting_cash;
  const unreal = s.open_marked.reduce((a, p) => a + (p.unrealised_pnl || 0), 0);
  const ret = ((equity - s.book.starting_cash) / s.book.starting_cash) * 100;
  return (
    <section className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
      <StatCard label="Equity" value={equity} format={(v) => inr(v)} sub={`start ${inr(s.book.starting_cash)}`} />
      <StatCard label="Return" value={ret} format={pct} toneClass={tone(ret)} />
      <StatCard label="Realised" value={s.book.realised_pnl} format={signed} toneClass={tone(s.book.realised_pnl)} />
      <StatCard label="Unrealised" value={unreal} format={signed} toneClass={tone(unreal)} />
      <StatCard label="Cash" value={s.book.cash} format={(v) => inr(v)} />
      <StatCard label="Open" value={s.open_marked.length} format={(v) => String(Math.round(v))} sub="positions" />
    </section>
  );
}

export function Scoreboard({ s }: { s: DashState }) {
  const sb = s.scoreboard ?? { trades: 0, wins: 0, win_rate: 0, net_pnl: 0 };
  const cells = [
    { k: "Trades", v: String(sb.trades) },
    { k: "Wins", v: String(sb.wins) },
    { k: "Win rate", v: `${sb.win_rate}%` },
    { k: "Net PnL", v: signed(sb.net_pnl), tone: tone(sb.net_pnl) },
  ];
  return (
    <div className="card flex flex-wrap items-center gap-x-8 gap-y-3 px-5 py-3">
      {cells.map((c) => (
        <div key={c.k}>
          <div className="text-xs text-muted">{c.k}</div>
          <div className={`tnum text-base font-semibold ${c.tone ?? "text-text"}`}>{c.v}</div>
        </div>
      ))}
    </div>
  );
}

function SideTag({ side }: { side: Signal["side"] }) {
  const color = side === "BUY" ? "#34d399" : side === "SELL" ? "#fb7185" : "#8b8b9c";
  return (
    <span className="rounded px-1.5 py-0.5 text-[11px] font-semibold" style={{ background: `${color}22`, color }}>
      {side}
    </span>
  );
}

export function Signals({ signals }: { signals: Record<string, Signal> }) {
  const entries = Object.entries(signals);
  return (
    <div className="card p-4">
      <h2 className="mb-3 text-sm font-medium text-muted">Signals</h2>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {entries.map(([market, sig]) => (
          <div
            key={market}
            className="group rounded-lg border border-edge bg-base/30 p-3 transition hover:border-accent/50"
            title={sig.reason}
          >
            <div className="flex items-center justify-between">
              <span className="font-medium">{market}</span>
              <SideTag side={sig.side} />
            </div>
            <div className="tnum mt-1 text-lg font-semibold">{inr(sig.price)}</div>
            <div className="mt-2 flex items-center gap-3 text-[11px] text-muted">
              <span>RSI {sig.rsi.toFixed(0)}</span>
              <span>conf {(sig.confidence * 100).toFixed(0)}%</span>
            </div>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-edge">
              <div
                className="h-full rounded-full bg-accent transition-all"
                style={{ width: `${Math.min(100, sig.confidence * 100)}%` }}
              />
            </div>
            <div className="mt-2 truncate text-[11px] text-muted group-hover:text-text">{sig.reason}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function Positions({ open, plans }: { open: OpenPosition[]; plans: AgentState["plans"] }) {
  return (
    <div className="card overflow-hidden">
      <h2 className="px-5 pt-4 text-sm font-medium text-muted">Open positions</h2>
      {open.length === 0 ? (
        <p className="px-5 py-6 text-sm text-muted">Flat — no open positions.</p>
      ) : (
        <table className="mt-2 w-full text-sm">
          <thead className="text-left text-xs text-muted">
            <tr className="border-b border-edge">
              <th className="px-5 py-2 font-medium">Market</th>
              <th className="px-3 py-2 font-medium">Qty</th>
              <th className="px-3 py-2 font-medium">Entry</th>
              <th className="px-3 py-2 font-medium">Last</th>
              <th className="px-3 py-2 font-medium">Value</th>
              <th className="px-3 py-2 font-medium">PnL</th>
              <th className="px-5 py-2 font-medium">Stop</th>
            </tr>
          </thead>
          <tbody>
            {open.map((p) => (
              <tr key={p.market} className="border-b border-edge/50 transition hover:bg-accent/5">
                <td className="px-5 py-2.5 font-medium">{p.market}</td>
                <td className="tnum px-3 py-2.5 text-muted">{fmtQty(p.qty)}</td>
                <td className="tnum px-3 py-2.5">{inr(p.avg_entry)}</td>
                <td className="tnum px-3 py-2.5">{inr(p.last_price)}</td>
                <td className="tnum px-3 py-2.5">{inr(p.value)}</td>
                <td className={`tnum px-3 py-2.5 ${tone(p.unrealised_pnl)}`}>{signed(p.unrealised_pnl)}</td>
                <td className="tnum px-5 py-2.5 text-muted">
                  {plans[p.market]?.stop ? inr(plans[p.market].stop) : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

export function Orders({ orders, now }: { orders: Order[]; now: number }) {
  const recent = [...orders].reverse();
  return (
    <div className="card overflow-hidden">
      <h2 className="px-5 pt-4 text-sm font-medium text-muted">Order log</h2>
      {recent.length === 0 ? (
        <p className="px-5 py-6 text-sm text-muted">No orders yet.</p>
      ) : (
        <div className="mt-2 max-h-80 overflow-y-auto">
          <table className="w-full text-sm">
            <tbody>
              {recent.map((o, i) => {
                const buy = o.side === "buy";
                return (
                  <tr key={i} className="border-b border-edge/50 transition hover:bg-accent/5">
                    <td className="px-5 py-2.5">
                      <span
                        className="rounded px-1.5 py-0.5 text-[11px] font-semibold"
                        style={{
                          background: buy ? "#34d39922" : "#fb718522",
                          color: buy ? "#34d399" : "#fb7185",
                        }}
                      >
                        {o.side.toUpperCase()}
                        {o.is_exit ? " · EXIT" : ""}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 font-medium">{o.market}</td>
                    <td className="tnum px-3 py-2.5">{inr(o.value)}</td>
                    <td className="tnum px-3 py-2.5 text-muted">@ {inr(o.ref_price)}</td>
                    <td className="px-3 py-2.5 text-xs text-muted">{o.status}</td>
                    <td className="px-5 py-2.5 text-right text-xs text-muted">{ago(o.ts, now)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

const MD_COMPONENTS = {
  h1: (p: any) => <h3 className="mt-3 mb-1 text-sm font-semibold text-text" {...p} />,
  h2: (p: any) => <h3 className="mt-3 mb-1 text-sm font-semibold text-text" {...p} />,
  h3: (p: any) => <h4 className="mt-2 mb-1 text-xs font-semibold text-text" {...p} />,
  p: (p: any) => <p className="my-1 leading-relaxed text-muted" {...p} />,
  ul: (p: any) => <ul className="my-1 list-disc pl-5 text-muted" {...p} />,
  li: (p: any) => <li className="my-0.5" {...p} />,
  strong: (p: any) => <strong className="font-semibold text-text" {...p} />,
  code: (p: any) => <code className="tnum rounded bg-base/60 px-1 text-accent" {...p} />,
  a: (p: any) => <a className="text-accent underline" {...p} />,
};

export function Narrator({ summary }: { summary: string }) {
  if (!summary) return null;
  return (
    <div className="card p-5">
      <div className="mb-2 flex items-center gap-2">
        <span className="text-sm font-medium text-accent">✦ Narrator</span>
        <span className="text-xs text-muted">LLM summary</span>
      </div>
      <div className="text-sm">
        <ReactMarkdown remarkPlugins={[remarkGfm]} components={MD_COMPONENTS}>
          {summary}
        </ReactMarkdown>
      </div>
    </div>
  );
}

export function Journal({ journal }: { journal: string }) {
  return (
    <div className="card p-5">
      <h2 className="mb-2 text-sm font-medium text-muted">Agent journal</h2>
      {journal ? (
        <div className="max-h-96 overflow-y-auto pr-2 text-sm">
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={MD_COMPONENTS}>
            {journal}
          </ReactMarkdown>
        </div>
      ) : (
        <p className="text-sm text-muted">No journal entries yet (Brain B writes here).</p>
      )}
    </div>
  );
}

const VERDICT_COLOR: Record<string, string> = {
  PASS: "#34d399",   // emerald — would clear the bar (none yet)
  FAIL: "#fb7185",   // rose — tested, no out-of-sample edge
  BLOCKED: "#8b8b9c", // muted — can't backtest (no free data)
};

export function StrategyLab({ data }: { data: EdgeResults | null }) {
  if (!data) {
    return <div className="card p-6 text-sm text-muted">Loading the edge-hunt ledger…</div>;
  }
  return (
    <div className="flex flex-col gap-4">
      <div className="card p-5">
        <div className="mb-2 flex items-center gap-2">
          <span className="text-sm font-medium text-accent">⚗ Strategy Lab</span>
          <span className="text-xs text-muted">edge-hunt ledger · updated {data.updated}</span>
        </div>
        <p className="text-sm text-muted">
          <strong className="text-text">Protocol. </strong>
          {data.protocol}
        </p>
        <p className="mt-2 text-sm text-muted">
          <strong className="text-text">Verdict. </strong>
          {data.verdict}
        </p>
      </div>
      <div className="card overflow-hidden">
        <h2 className="px-5 pt-4 text-sm font-medium text-muted">Hypotheses tested</h2>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-muted">
              <tr className="border-b border-edge">
                <th className="px-5 py-2 font-medium">#</th>
                <th className="px-3 py-2 font-medium">Strategy</th>
                <th className="px-3 py-2 font-medium">Mechanism</th>
                <th className="px-3 py-2 font-medium">Verdict</th>
                <th className="px-5 py-2 font-medium">Out-of-sample result</th>
              </tr>
            </thead>
            <tbody>
              {data.results.map((r) => (
                <tr key={r.id} className="border-b border-edge/50 align-top transition hover:bg-accent/5">
                  <td className="tnum px-5 py-3 text-muted">{r.id}</td>
                  <td className="px-3 py-3">
                    <div className="font-medium">{r.name}</div>
                    {r.tool !== "—" && (
                      <code className="text-[11px] text-accent">{r.tool}</code>
                    )}
                  </td>
                  <td className="px-3 py-3 text-xs text-muted">{r.mechanism}</td>
                  <td className="px-3 py-3">
                    <Badge color={VERDICT_COLOR[r.verdict]}>{r.verdict}</Badge>
                  </td>
                  <td className="px-5 py-3 text-xs text-muted">{r.oos}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

export function Footer({ s, beat }: { s: DashState; beat: number }) {
  const stale = s.marks_ts ? s.now - s.marks_ts > s.loop_interval * 1000 * 2 : true;
  return (
    <footer className="mt-6 flex flex-wrap items-center justify-between gap-3 text-xs text-muted">
      <div className="flex items-center gap-2">
        <span className={`h-2 w-2 rounded-full ${stale ? "bg-warn" : "bg-up"}`} />
        <span>{stale ? "Agent stale" : "Agent live"}</span>
        {s.marks_ts && <span>· last mark {ago(s.marks_ts, s.now)}</span>}
      </div>
      <div className="flex items-center gap-2">
        <span className="relative flex h-2 w-2">
          <span className="pulse-ring absolute inline-flex h-full w-full rounded-full bg-accent" key={beat} />
          <span className="relative inline-flex h-2 w-2 rounded-full bg-accent" />
        </span>
        <span>auto-refresh every 5s · updated {fts(s.now)}</span>
      </div>
    </footer>
  );
}
