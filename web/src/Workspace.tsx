import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Check,
  Download,
  MessageCircle,
  Send,
  Sparkles,
} from "lucide-react";
import {
  api,
  sendTurn,
  type Info,
  type Session,
  type Turn,
  type Usage,
} from "./api";
import { useAuth } from "./AuthContext";
import { money, errorText } from "./format";
import { Notice, UsageTable } from "./ui";

export function Workspace({
  session,
  info,
  onChange,
  onBusyChange,
}: {
  session: Session;
  info: Info;
  onChange: (session: Session) => void;
  onBusyChange: (busy: boolean) => void;
}) {
  const { user } = useAuth();
  const [text, setText] = useState("");
  const [view, setView] = useState<"feedback" | "transcript" | "usage">(
    "feedback",
  );
  const [pending, setPending] = useState("");
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [fault, setFault] = useState<NonNullable<Turn["fault"]>>("none");
  const [events, setEvents] = useState<Usage[]>([]);
  const [usageError, setUsageError] = useState("");
  const controller = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    onBusyChange(busy);
    return () => onBusyChange(false);
  }, [busy, onBusyChange]);
  const own = session.owner_id === user?.id;
  const active =
    session.stage === "interview" || session.stage === "presentation";
  useEffect(() => {
    api<Usage[]>(`/sessions/${session.id}/usage`)
      .then((events) => {
        setEvents(events);
        setUsageError("");
      })
      .catch((error) => setUsageError(errorText(error)));
  }, [session.id, session.updated]);
  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [session.messages.length, pending]);
  async function action(kind: NonNullable<Turn["action"]>) {
    setBusy(true);
    setError("");
    setDraft("");
    setPending("Checking the session…");
    const abort = new AbortController();
    controller.current = abort;
    const timeout = window.setTimeout(() => abort.abort(), 60000);
    let streamError = false;
    try {
      await sendTurn(
        session.id,
        {
          request_id: crypto.randomUUID(),
          text: kind === "message" ? text : "",
          action: kind,
          fault,
        },
        (frame) => {
          if (frame.type === "stage") setPending(frame.text ?? "Working…");
          if (frame.type === "text")
            setDraft((previous) => previous + (frame.text ?? ""));
          if (frame.type === "error") {
            streamError = true;
            setError(frame.message ?? "The reply could not be completed.");
          }
          if (frame.type === "done" && frame.session) {
            onChange(frame.session);
            setText("");
          }
        },
        abort.signal,
      );
      if (streamError) onChange(await api<Session>(`/sessions/${session.id}`));
    } catch (error) {
      setError(errorText(error));
      try {
        onChange(await api<Session>(`/sessions/${session.id}`));
      } catch {
        /* The visible error preserves the unresolved state. */
      }
    } finally {
      window.clearTimeout(timeout);
      setBusy(false);
      setPending("");
    }
  }
  function download() {
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(session, null, 2)], {
        type: "application/json",
      }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = "learningbuddy-session.json";
    link.click();
    URL.revokeObjectURL(url);
  }
  const hasFeedback = Boolean(session.feedback);
  const stages = ["Interview", "Case presentation", "Feedback"];
  const current =
    session.stage === "completed"
      ? 3
      : ["interview", "presentation", "feedback"].indexOf(session.stage);
  const transcript = (
    <section className="conversation card" aria-label="Session conversation">
      <div className="card-header">
        <h3>
          <MessageCircle size={18} />
          {session.stage === "presentation"
            ? "Case presentation"
            : "Clinical interview"}
        </h3>
        <span className="badge good">{session.stage}</span>
      </div>
      <div className="messages" aria-label="Conversation transcript">
        {session.messages.map((message, index) => (
          <div className={`message ${message.role}`} key={index}>
            <span className="message-role">
              {message.role === "user"
                ? "You"
                : message.stage === "interview"
                  ? "Virtual patient"
                  : "Examiner"}
            </span>
            <p>{message.text}</p>
          </div>
        ))}
        {busy && (
          <div className="working" role="status">
            <span className="pulse" />
            {draft || pending}
          </div>
        )}
        <div ref={end} />
      </div>
      {error && <Notice>{error}</Notice>}
      {own && active && (
        <form
          className="composer"
          onSubmit={(event) => {
            event.preventDefault();
            void action("message");
          }}
        >
          <label htmlFor="message">
            {session.stage === "interview"
              ? "Your next question"
              : "Your case presentation"}
          </label>
          <textarea
            id="message"
            placeholder={
              session.stage === "interview"
                ? "Type your question for the patient…"
                : "Present the main concerns, your assessment and next steps…"
            }
            value={text}
            maxLength={4000}
            onChange={(event) => setText(event.target.value)}
            disabled={busy || session.busy}
            required
          />
          <div className="composer-actions">
            <span>{text.length}/4000</span>
            <button
              className="primary"
              disabled={busy || session.busy || !text.trim()}
            >
              <Send size={15} />
              Send message
            </button>
          </div>
        </form>
      )}
      {own && active && (
        <div className="stage-action">
          {session.stage === "interview" ? (
            <button
              className="secondary"
              disabled={busy || session.busy}
              onClick={() => void action("advance")}
            >
              Continue to presentation
              <ArrowRight size={16} />
            </button>
          ) : (
            <button
              className="primary"
              disabled={busy || session.busy}
              onClick={() => void action("evaluate")}
            >
              <Sparkles size={16} />
              Generate feedback
            </button>
          )}
        </div>
      )}
    </section>
  );
  return (
    <section className="training-session">
      <div className="session-heading">
        <div>
          <span className="eyebrow">
            {hasFeedback ? "Session review" : "Clinical training session"}
          </span>
          <h1>{session.title}</h1>
          {!own && (
            <p className="muted">
              Read-only review of another account's session.
            </p>
          )}
        </div>
        <button className="secondary" onClick={download}>
          <Download size={16} />
          Export session
        </button>
      </div>
      <ol className="stage-progress" aria-label="Session progress">
        {stages.map((stage, index) => (
          <li
            key={stage}
            className={
              index === current ? "current" : index < current ? "finished" : ""
            }
            aria-current={index === current ? "step" : undefined}
          >
            <span>{index < current ? <Check size={15} /> : index + 1}</span>
            {stage}
          </li>
        ))}
      </ol>
      {hasFeedback ? (
        <>
          <div
            className="feedback-tabs"
            role="tablist"
            aria-label="Session review sections"
            onKeyDown={(event) => {
              const tabs = Array.from(
                event.currentTarget.querySelectorAll<HTMLButtonElement>(
                  '[role="tab"]',
                ),
              );
              const index = tabs.indexOf(
                document.activeElement as HTMLButtonElement,
              );
              const next =
                event.key === "ArrowRight"
                  ? (index + 1) % tabs.length
                  : event.key === "ArrowLeft"
                    ? (index + tabs.length - 1) % tabs.length
                    : event.key === "Home"
                      ? 0
                      : event.key === "End"
                        ? tabs.length - 1
                        : null;
              if (next !== null) {
                event.preventDefault();
                tabs[next]?.focus();
                tabs[next]?.click();
              }
            }}
          >
            {(
              [
                { id: "feedback", label: "Performance feedback" },
                { id: "transcript", label: "Full transcript" },
                { id: "usage", label: "Session usage" },
              ] as const
            ).map((item) => (
              <button
                key={item.id}
                id={`tab-${item.id}`}
                role="tab"
                tabIndex={view === item.id ? 0 : -1}
                aria-selected={view === item.id}
                aria-controls="session-review-panel"
                onClick={() => setView(item.id)}
              >
                {item.label}
              </button>
            ))}
          </div>
          <div
            id="session-review-panel"
            role="tabpanel"
            aria-labelledby={`tab-${view}`}
          >
            {view === "feedback" && session.feedback && (
              <section className="feedback card">
                <div className="card-header">
                  <div>
                    <h2>Your practice feedback</h2>
                    <p className="muted">
                      Review your strengths and what to practise next.
                    </p>
                  </div>
                  <span className="badge warm">Illustrative assessment</span>
                </div>
                <p>{session.feedback.summary}</p>
                <div className="feedback-grid">
                  <div>
                    <h3>What worked</h3>
                    <ul>
                      {session.feedback.strengths.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  </div>
                  <div>
                    <h3>Try next time</h3>
                    <ul>
                      {session.feedback.improvements.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  </div>
                  <div>
                    {Object.entries(session.feedback.domains).map(
                      ([domain, score]) => (
                        <div className="domain" key={domain}>
                          <div>
                            {domain}
                            <strong>{score}/5</strong>
                          </div>
                          <progress max={5} value={score} />
                        </div>
                      ),
                    )}
                  </div>
                </div>
              </section>
            )}
            {view === "transcript" && transcript}
            {view === "usage" && (
              <section className="card">
                {usageError ? (
                  <Notice>{usageError}</Notice>
                ) : (
                  <UsageTable events={events} />
                )}
              </section>
            )}
          </div>
          {error && view !== "transcript" && <Notice>{error}</Notice>}
          {own && (
            <div className="completion-action">
              {session.stage === "feedback" ? (
                <button
                  className="primary"
                  disabled={busy}
                  onClick={() => void action("complete")}
                >
                  <Check size={16} />
                  Complete session
                </button>
              ) : (
                <p className="success">
                  <Check size={16} />
                  Saved to your session history
                </p>
              )}
            </div>
          )}
        </>
      ) : (
        <div className="conversation-panel">{transcript}</div>
      )}
      <details className="card session-details">
        <summary>Session details and usage</summary>
        <div className="session-details-content">
          <section className="session-cost">
            <h3>
              {info.provider === "demo" ? "Simulated usage" : "Estimated usage"}
            </h3>
            <div className="cost-number">{money(session.cost_nano_usd)}</div>
            <div className="budget-track">
              <span
                style={{
                  width: `${Math.min(100, ((session.cost_nano_usd + session.reserved_nano_usd) / session.budget_nano_usd) * 100)}%`,
                }}
              />
            </div>
            <p className="muted">
              Session allowance {money(session.budget_nano_usd)} USD
            </p>
            {session.reserved_nano_usd > 0 && (
              <p>
                {money(session.reserved_nano_usd)} remains reserved for
                unconfirmed usage.
              </p>
            )}
            <small>
              {info.provider === "demo"
                ? "No paid services are called."
                : "Configured rates; provider billing may differ."}
            </small>
          </section>
          {user?.role === "admin" && info.provider === "demo" && own && (
            <section className="fault-card">
              <label>
                Failure demonstration
                <select
                  value={fault}
                  onChange={(event) =>
                    setFault(event.target.value as NonNullable<Turn["fault"]>)
                  }
                >
                  <option value="none">Normal response</option>
                  <option value="timeout">Provider timeout</option>
                  <option value="invalid_output">Invalid model output</option>
                </select>
              </label>
              <p className="muted">
                Applies to the next model call. Its result appears in Debug.
              </p>
            </section>
          )}
        </div>
        {!hasFeedback &&
          (usageError ? (
            <Notice>{usageError}</Notice>
          ) : (
            <UsageTable events={events} />
          ))}
      </details>
    </section>
  );
}
