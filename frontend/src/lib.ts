import { useEffect, useRef, useState } from "react";

/* ---- Shapes returned by the Python /state endpoint (run_dashboard.py) ---- */

export interface EquityPoint {
  ts: number;
  cash: number;
  positions_value: number;
  unrealised_pnl: number;
  realised_pnl: number;
  equity: number;
}

export interface OpenPosition {
  market: string;
  qty: number;
  avg_entry: number;
  fees: number;
  opened_ts: number;
  last_price: number;
  value: number;
  unrealised_pnl: number;
  priced: boolean;
}

export interface Signal {
  price: number;
  ema9: number;
  ema21: number;
  ema50: number;
  rsi: number;
  atr: number;
  side: "BUY" | "SELL" | "FLAT";
  confidence: number;
  stop: number;
  target: number;
  reason: string;
}

export interface Order {
  ts: number;
  market: string;
  side: "buy" | "sell";
  quantity: number;
  order_type: string;
  ref_price: number;
  value: number;
  dry_run: boolean;
  is_exit: boolean;
  status: string;
}

export interface Marks {
  ts: number;
  cash: number;
  starting_cash: number;
  equity: number;
  realised_pnl: number;
  unrealised_pnl: number;
  return_pct: number;
  open: OpenPosition[];
  closed: unknown[];
  scoreboard: { trades: number; wins: number; win_rate: number; net_pnl: number };
}

export interface AgentState {
  halted: boolean;
  peak_equity: number;
  plans: Record<string, { stop: number; target: number; atr: number; high_water: number }>;
}

export interface DashState {
  dry_run: boolean;
  watchlist: string;
  loop_interval: number;
  book: { cash: number; starting_cash: number; realised_pnl: number };
  open_marked: OpenPosition[];
  scoreboard: Marks["scoreboard"];
  marks_ts: number | null;
  signals: { ts: number; signals: Record<string, Signal> };
  equity: EquityPoint[];
  orders: Order[];
  journal: string;
  summary: string;
  agent_state: AgentState;
  now: number;
}

/* ---- Strategy Lab: the edge-hunt ledger served at /strategies ---- */

export interface StrategyResult {
  id: number;
  name: string;
  mechanism: string;
  tool: string;
  verdict: "PASS" | "FAIL" | "BLOCKED";
  oos: string;
}

export interface EdgeResults {
  updated: string;
  protocol: string;
  verdict: string;
  results: StrategyResult[];
}

/* One-shot fetch of the edge-hunt verdicts (static between sessions). */
export function useStrategies(): EdgeResults | null {
  const [data, setData] = useState<EdgeResults | null>(null);
  useEffect(() => {
    fetch("/strategies", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setData(d as EdgeResults))
      .catch(() => setData(null));
  }, []);
  return data;
}

/* ---- Formatting helpers ---- */

export const inr = (v: number, max = 2): string =>
  "₹" +
  v.toLocaleString("en-IN", { minimumFractionDigits: 0, maximumFractionDigits: max });

export const signed = (v: number): string => (v >= 0 ? "+" : "") + inr(v);

export const pct = (v: number): string => (v >= 0 ? "+" : "") + v.toFixed(2) + "%";

export const fmtQty = (v: number): string =>
  v >= 1 ? v.toFixed(4) : v.toPrecision(4);

export const tone = (v: number): string =>
  v > 0 ? "text-up" : v < 0 ? "text-down" : "text-muted";

export const fts = (ts: number): string =>
  new Date(ts).toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });

export const ago = (ts: number, now: number): string => {
  const s = Math.max(0, Math.round((now - ts) / 1000));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
};

/* ---- Polling hook: fetch /state every `intervalMs`, expose a heartbeat ---- */

export interface Poll {
  state: DashState | null;
  error: string | null;
  beat: number; // increments on every successful fetch (drives the live pulse)
  loading: boolean;
}

export function usePollState(intervalMs = 5000): Poll {
  const [state, setState] = useState<DashState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [beat, setBeat] = useState(0);
  const [loading, setLoading] = useState(true);
  const timer = useRef<number | null>(null);

  useEffect(() => {
    let alive = true;
    const fetchOnce = async () => {
      try {
        const res = await fetch("/state", { cache: "no-store" });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = (await res.json()) as DashState;
        if (!alive) return;
        setState(data);
        setError(null);
        setBeat((b) => b + 1);
      } catch (e) {
        if (alive) setError(e instanceof Error ? e.message : String(e));
      } finally {
        if (alive) setLoading(false);
      }
    };
    fetchOnce();
    timer.current = window.setInterval(fetchOnce, intervalMs);
    return () => {
      alive = false;
      if (timer.current) window.clearInterval(timer.current);
    };
  }, [intervalMs]);

  return { state, error, beat, loading };
}
