import {
  ArrowRight,
  BookOpen,
  CalendarDays,
  CheckCircle2,
  Clock3,
  RefreshCw,
} from "lucide-react";
import type { Session } from "./api";
import { date, money } from "./format";

export function Review({
  sessions,
  busy,
  admin,
  onRefresh,
  onOpen,
}: {
  sessions: Session[];
  busy: boolean;
  admin: boolean;
  onRefresh: () => void;
  onOpen: (session: Session) => void;
}) {
  const completed = sessions.filter(
    (item) => item.stage === "completed",
  ).length;
  return (
    <>
      <div className="section-heading">
        <div>
          <h1>My Review</h1>
          <p className="muted">
            {admin
              ? "Review recent learner and administrator sessions."
              : "Revisit your interviews, feedback and transcripts."}
          </p>
        </div>
        <button className="secondary" disabled={busy} onClick={onRefresh}>
          <RefreshCw size={16} />
          Refresh
        </button>
      </div>
      <div className="review-summary">
        <div className="card">
          <BookOpen />
          <span>Recent sessions</span>
          <strong>{sessions.length}</strong>
        </div>
        <div className="card">
          <CheckCircle2 />
          <span>Completed</span>
          <strong>{completed}</strong>
        </div>
        <div className="card">
          <Clock3 />
          <span>In progress</span>
          <strong>{sessions.length - completed}</strong>
        </div>
      </div>
      <section className="card review-list">
        <div className="card-header">
          <div>
            <h2>Your Session History</h2>
            <p className="muted">Showing the 50 most recent sessions.</p>
          </div>
        </div>
        {sessions.length ? (
          sessions.map((session) => (
            <article className="review-session" key={session.id}>
              <div className="review-session-title">
                <h3>{session.title}</h3>
                <span
                  className={`badge ${session.stage === "completed" ? "good" : ""}`}
                >
                  {session.stage}
                </span>
              </div>
              <p>
                <CalendarDays size={14} />
                {date(session.created)}
              </p>
              <div className="review-session-details">
                <span>
                  {
                    session.messages.filter(
                      (message) => message.role === "user",
                    ).length
                  }{" "}
                  learner messages
                </span>
                <span>
                  {session.provider === "demo" ? "Simulated" : "Estimated"}{" "}
                  usage {money(session.cost_nano_usd)}
                </span>
              </div>
              <button
                className="secondary"
                onClick={() => onOpen(session)}
                disabled={busy}
              >
                {session.feedback ? "View feedback" : "Resume session"}
                <ArrowRight size={15} />
              </button>
            </article>
          ))
        ) : (
          <div className="empty">
            <BookOpen />
            <h3>No sessions yet</h3>
            <p>Your interviews and feedback will appear here.</p>
          </div>
        )}
      </section>
    </>
  );
}
