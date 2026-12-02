import { useId } from "react";
import {
  ArrowRight,
  BookOpen,
  Brain,
  MessageCircle,
  Play,
  Users,
} from "lucide-react";
import type { Case, Session } from "./api";

export function SessionSetup({
  cases,
  caseId,
  current,
  busy,
  onSelect,
  onStart,
  onResume,
}: {
  cases: Case[];
  caseId: string;
  current: Session | null;
  busy: boolean;
  onSelect: (value: string) => void;
  onStart: () => void;
  onResume: () => void;
}) {
  const selector = useId();
  const selected = cases.find((item) => item.id === caseId);
  return (
    <div className="session-setup">
      <div className="setup-brand">
        <Brain size={28} />
        <div>
          <span>LBAS</span>
          <h2>Learning Buddy</h2>
          <p>Clinical interview training</p>
        </div>
      </div>
      {current && (
        <div className="setup-active">
          <span className="status-dot" />
          Session in progress
        </div>
      )}
      <section className="setup-section">
        <h3>
          <Users size={19} />
          Start New Session
        </h3>
        <p>
          Choose a fictional case to practise an interview and case
          presentation.
        </p>
        <label htmlFor={selector}>Patient profile</label>
        <select
          id={selector}
          value={caseId}
          onChange={(event) => onSelect(event.target.value)}
          disabled={busy || !cases.length}
        >
          {!cases.length && <option value="">Loading cases…</option>}
          {cases.map((item) => (
            <option value={item.id} key={item.id}>
              {item.title}
            </option>
          ))}
        </select>
        {selected && (
          <div className="setup-case">
            <BookOpen size={17} />
            <p>{selected.brief}</p>
          </div>
        )}
        <div className="setup-format">
          <MessageCircle size={17} />
          <div>
            <strong>Text conversation</strong>
            <small>Interview and case presentation</small>
          </div>
        </div>
        <button
          className="primary wide"
          disabled={busy || !selected}
          onClick={onStart}
        >
          {busy ? "Please wait…" : "Start Session"}
          <ArrowRight size={17} />
        </button>
      </section>
      {current && (
        <section className="setup-current">
          <h3>Current session</h3>
          <p>{current.title}</p>
          <span className="badge good">{current.stage}</span>
          <button className="secondary wide" onClick={onResume} disabled={busy}>
            <Play size={15} />
            Resume session
          </button>
        </section>
      )}
      <p className="setup-footnote">
        This sample uses fictional cases and illustrative feedback.
      </p>
    </div>
  );
}
