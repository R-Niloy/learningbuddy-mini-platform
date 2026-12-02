import { type ReactNode } from "react";
import { Wallet } from "lucide-react";
import { type Usage } from "./api";
import { money, date } from "./format";

export function Notice({ children }: { children: ReactNode }) {
  return (
    <div className="notice" role="alert">
      {children}
    </div>
  );
}

export function UsageTable({ events }: { events: Usage[] }) {
  return events.length ? (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Purpose</th>
            <th>Model / mode</th>
            <th>Tokens in / out</th>
            <th>Duration</th>
            <th>Estimated USD</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {events.map((event) => (
            <tr key={event.id}>
              <td>
                <strong>{event.purpose}</strong>
                <small>{date(event.created)}</small>
              </td>
              <td>
                {event.model}
                <small>
                  {event.provider === "demo" ? "Simulated" : "Live"} ·{" "}
                  {event.rate_date}
                </small>
              </td>
              <td>
                {event.input_tokens ?? "?"} / {event.output_tokens ?? "?"}
              </td>
              <td>
                {event.latency_ms == null
                  ? "Pending"
                  : `${event.latency_ms} ms`}
              </td>
              <td>
                {money(event.cost_nano_usd)}
                {event.reserved_nano_usd > 0 && (
                  <small>{money(event.reserved_nano_usd)} reserved</small>
                )}
              </td>
              <td>
                <span
                  className={`badge ${event.status === "recorded" ? "good" : "warm"}`}
                >
                  {event.status}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  ) : (
    <div className="empty">
      <Wallet />
      <h3>No model calls yet</h3>
      <p>Usage appears here after a conversation or assessment.</p>
    </div>
  );
}

export function Stat({
  label,
  value,
  icon,
}: {
  label: string;
  value: string;
  icon: ReactNode;
}) {
  return (
    <div className="card stat">
      <span>{icon}</span>
      <p>{label}</p>
      <strong>{value}</strong>
    </div>
  );
}
