import { useEffect, useState } from "react";
import { Activity, BookOpen, Check, RefreshCw, Wallet } from "lucide-react";
import {
  api,
  type Overview,
  type Session,
  type Trace,
  type Usage,
} from "./api";
import { money, date, errorText } from "./format";
import { Notice, UsageTable, Stat } from "./ui";

export function AdminPanel({ tab }: { tab: "overview" | "traces" }) {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [events, setEvents] = useState<Usage[]>([]);
  const [traces, setTraces] = useState<Trace[]>([]);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  async function load() {
    setBusy(true);
    setError("");
    try {
      const [stats, calls, steps, history] = await Promise.all([
        api<Overview>("/admin/overview"),
        api<Usage[]>("/admin/usage" + (filter ? `?sid=${filter}` : "")),
        api<Trace[]>("/admin/traces" + (filter ? `?sid=${filter}` : "")),
        api<Session[]>("/sessions"),
      ]);
      setOverview(stats);
      setEvents(calls);
      setTraces(steps);
      setSessions(history);
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void load();
  }, [filter]);
  return (
    <>
      <div className="section-heading">
        <div>
          <span className="eyebrow">Administrator workspace</span>
          <h2>
            {tab === "overview"
              ? "Platform at a glance"
              : "Follow the execution"}
          </h2>
          <p className="muted">
            {tab === "overview"
              ? "Session activity and usage recorded by the running application."
              : "Stage events and failure reasons. Credentials and raw provider errors are excluded."}
          </p>
        </div>
        <button
          className="secondary"
          disabled={busy}
          onClick={() => void load()}
        >
          <RefreshCw size={16} />
          Refresh
        </button>
      </div>
      {error && <Notice>{error}</Notice>}
      {busy && <p role="status">Loading activity…</p>}
      {tab === "overview" && overview && (
        <>
          <div className="stats">
            <Stat
              label="Training sessions"
              value={String(overview.sessions)}
              icon={<BookOpen />}
            />
            <Stat
              label="Completed"
              value={String(overview.completed)}
              icon={<Check />}
            />
            <Stat
              label="Model calls"
              value={String(overview.calls)}
              icon={<Activity />}
            />
            <Stat
              label="Estimated USD"
              value={money(overview.cost_nano_usd)}
              icon={<Wallet />}
            />
          </div>
          <div className="summary-strip">
            <span>{overview.failed_calls} failed calls</span>
            <span>{overview.unknown_usage} unconfirmed usage records</span>
            <span>{money(overview.reserved_nano_usd)} reserved</span>
          </div>
        </>
      )}
      <div className="filter-row">
        <label>
          Session
          <select
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
          >
            <option value="">All recent activity</option>
            {sessions.map((session) => (
              <option key={session.id} value={session.id}>
                {session.title} · {date(session.created)}
              </option>
            ))}
          </select>
        </label>
        <span className="muted">Latest 200 records</span>
      </div>
      <section className="card">
        {tab === "overview" ? (
          <UsageTable events={events} />
        ) : traces.length ? (
          <div className="trace-list">
            {traces.map((trace) => (
              <div className="trace" key={trace.id}>
                <span
                  className={`trace-dot ${trace.status === "failed" ? "failed" : ""}`}
                />
                <div>
                  <strong>{trace.component}</strong>
                  <p>{trace.detail}</p>
                  <small>
                    {date(trace.created)}
                    {trace.run_id ? ` · run ${trace.run_id.slice(0, 8)}` : ""}
                  </small>
                </div>
                <span
                  className={`badge ${trace.status === "failed" ? "warm" : "good"}`}
                >
                  {trace.status}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <div className="empty">
            <Activity />
            <h3>No traces yet</h3>
            <p>Start a practice session to see its execution stages.</p>
          </div>
        )}
      </section>
    </>
  );
}
