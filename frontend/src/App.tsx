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
} from "./components";
import { usePollState } from "./lib";

export default function App() {
  const { state: s, error, beat, loading } = usePollState(5000);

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

      <Footer s={s} beat={beat} />
    </div>
  );
}
