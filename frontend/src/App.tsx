import { useState } from "react";
import EquityChart from "./EquityChart";
import {
  Footer,
  Header,
  Journal,
  Narrator,
  Orders,
  Positions,
  Scoreboard,
  Signals,
  Stats,
  StrategyLab,
} from "./components";
import { usePollState, useStrategies } from "./lib";

export default function App() {
  const { state: s, error, beat, loading } = usePollState(5000);
  const strategies = useStrategies();
  const [view, setView] = useState<"live" | "lab">("live");

  if (loading && !s) {
    return (
      <div className="grid min-h-screen place-items-center text-muted">
        <div className="animate-pulse text-sm">Connecting to /state…</div>
      </div>
    );
  }

  if (!s) {
    return (
      <div className="grid min-h-screen place-items-center px-6 text-center">
        <div className="card max-w-md p-6">
          <div className="mb-2 text-lg font-semibold text-down">Can't reach the agent</div>
          <p className="text-sm text-muted">
            The dashboard server isn't responding on <code className="text-accent">/state</code>.
          </p>
          <p className="mt-2 text-xs text-muted">{error}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
      <Header s={s} beat={beat} />

      <div className="mb-4 flex w-fit gap-1 rounded-lg border border-edge bg-base/30 p-1 text-sm">
        {(["live", "lab"] as const).map((v) => (
          <button
            key={v}
            onClick={() => setView(v)}
            className={`rounded-md px-3 py-1.5 transition ${
              view === v ? "bg-accent/20 text-accent" : "text-muted hover:text-text"
            }`}
          >
            {v === "live" ? "Live" : "Strategy Lab"}
          </button>
        ))}
      </div>

      {view === "live" ? (
        <>
          <Stats s={s} />

          <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
            <div className="lg:col-span-2">
              <EquityChart equity={s.equity} startingCash={s.book.starting_cash} />
            </div>
            <div className="flex flex-col gap-4">
              <Scoreboard s={s} />
              <Narrator summary={s.summary} />
            </div>
          </div>

          <div className="mt-4">
            <Signals signals={s.signals?.signals ?? {}} />
          </div>

          <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Positions open={s.open_marked} plans={s.agent_state?.plans ?? {}} />
            <Orders orders={s.orders} now={s.now} />
          </div>

          <div className="mt-4">
            <Journal journal={s.journal} />
          </div>
        </>
      ) : (
        <StrategyLab data={strategies} />
      )}

      <Footer s={s} beat={beat} />
    </div>
  );
}
