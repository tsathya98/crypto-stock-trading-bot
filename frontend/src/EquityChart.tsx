import { useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { EquityPoint, inr, fts } from "./lib";

const RANGES: { key: string; label: string; ms: number }[] = [
  { key: "1h", label: "1H", ms: 3600e3 },
  { key: "24h", label: "24H", ms: 86400e3 },
  { key: "7d", label: "7D", ms: 7 * 86400e3 },
  { key: "all", label: "All", ms: Infinity },
];

function ChartTooltip({ active, payload }: { active?: boolean; payload?: any[] }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload as EquityPoint;
  return (
    <div className="card px-3 py-2 text-xs">
      <div className="tnum text-base font-semibold text-text">{inr(p.equity)}</div>
      <div className="mt-0.5 text-muted">{fts(p.ts)}</div>
      <div className="tnum mt-1 text-[11px] text-muted">
        cash {inr(p.cash)} · held {inr(p.positions_value)}
      </div>
    </div>
  );
}

export default function EquityChart({
  equity,
  startingCash,
}: {
  equity: EquityPoint[];
  startingCash: number;
}) {
  const [range, setRange] = useState("all");

  const data = useMemo(() => {
    if (!equity.length) return [];
    const span = RANGES.find((r) => r.key === range)!.ms;
    if (span === Infinity) return equity;
    const cutoff = equity[equity.length - 1].ts - span;
    const slice = equity.filter((p) => p.ts >= cutoff);
    return slice.length >= 2 ? slice : equity.slice(-2);
  }, [equity, range]);

  const last = equity[equity.length - 1]?.equity ?? startingCash;
  const up = last >= startingCash;
  const stroke = up ? "var(--color-up)" : "var(--color-down)";

  return (
    <div className="card p-4 sm:p-5">
      <div className="mb-3 flex items-center justify-between">
        <div>
          <h2 className="text-sm font-medium text-muted">Equity curve</h2>
          <div className="tnum text-2xl font-semibold">{inr(last)}</div>
        </div>
        <div className="flex gap-1 rounded-lg border border-edge bg-base/40 p-1">
          {RANGES.map((r) => (
            <button
              key={r.key}
              onClick={() => setRange(r.key)}
              className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                range === r.key
                  ? "bg-accent/20 text-accent"
                  : "text-muted hover:text-text"
              }`}
            >
              {r.label}
            </button>
          ))}
        </div>
      </div>

      <div className="h-64 w-full">
        {data.length < 2 ? (
          <div className="flex h-full items-center justify-center text-sm text-muted">
            Collecting data…
          </div>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: 8 }}>
              <defs>
                <linearGradient id="eqFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={stroke} stopOpacity={0.35} />
                  <stop offset="100%" stopColor={stroke} stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="var(--color-edge)" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="ts"
                type="number"
                domain={["dataMin", "dataMax"]}
                scale="time"
                tickFormatter={(t) =>
                  new Date(t).toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })
                }
                tick={{ fill: "var(--color-muted)", fontSize: 11 }}
                stroke="var(--color-edge)"
                minTickGap={48}
              />
              <YAxis
                domain={["auto", "auto"]}
                tickFormatter={(v) => "₹" + Math.round(v)}
                tick={{ fill: "var(--color-muted)", fontSize: 11 }}
                stroke="var(--color-edge)"
                width={56}
              />
              <ReferenceLine
                y={startingCash}
                stroke="var(--color-muted)"
                strokeDasharray="4 4"
                strokeOpacity={0.5}
              />
              <Tooltip content={<ChartTooltip />} cursor={{ stroke: "var(--color-accent)", strokeDasharray: "4 4" }} />
              <Area
                type="monotone"
                dataKey="equity"
                stroke={stroke}
                strokeWidth={2}
                fill="url(#eqFill)"
                isAnimationActive={false}
                activeDot={{ r: 4, fill: stroke }}
              />
            </AreaChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  );
}
