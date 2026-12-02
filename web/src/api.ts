import type { components } from "./generated";

export type Identity = components["schemas"]["Identity"];
export type Account = components["schemas"]["Account"];
export type Session = components["schemas"]["SessionView"];
export type Case = components["schemas"]["CaseView"];
export type Usage = components["schemas"]["UsageEvent"];
export type Trace = components["schemas"]["TraceEvent"];
export type Info = components["schemas"]["SystemInfo"];
export type Overview = components["schemas"]["Overview"];
export type Turn = components["schemas"]["Turn"];
type Frame = components["schemas"]["StreamFrame"];

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

function csrf(): string {
  return (
    document.cookie
      .split("; ")
      .find((value) => value.startsWith("lb_csrf="))
      ?.split("=")[1] ?? ""
  );
}

async function checked(response: Response): Promise<Response> {
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const detail =
      body && typeof body === "object" && "detail" in body ? body.detail : null;
    const message =
      typeof detail === "string"
        ? detail
        : response.status === 422
          ? "Check the fields and try again."
          : "The request could not be completed.";
    if (response.status === 401)
      window.dispatchEvent(new Event("session-expired"));
    throw new ApiError(response.status, message);
  }
  return response;
}

export async function api<T>(
  path: string,
  body?: unknown,
  method = body === undefined ? "GET" : "POST",
  signal?: AbortSignal,
): Promise<T> {
  const response = await checked(
    await fetch("/api" + path, {
      method,
      credentials: "same-origin",
      signal: signal ?? AbortSignal.timeout(60000),
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf() },
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
  );
  return response.status === 204
    ? (undefined as T)
    : (response.json() as Promise<T>);
}

export async function sendTurn(
  session: string,
  turn: Turn,
  onFrame: (frame: Frame) => void,
  signal: AbortSignal,
): Promise<void> {
  const response = await checked(
    await fetch(`/api/sessions/${session}/turns`, {
      method: "POST",
      credentials: "same-origin",
      signal,
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf() },
      body: JSON.stringify(turn),
    }),
  );
  if (!response.body) throw new Error("The reply stream is unavailable.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "",
    terminal = false;
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      for (const line of lines) {
        if (!line.trim()) continue;
        const frame: Frame = JSON.parse(line);
        if (!["stage", "text", "done", "error"].includes(frame.type))
          throw new Error("The server returned an unknown reply event.");
        if (frame.type === "done" && !frame.session)
          throw new Error("The saved session is missing from the reply.");
        if (terminal)
          throw new Error("The server sent data after the reply finished.");
        terminal = frame.type === "done" || frame.type === "error";
        onFrame(frame);
      }
      if (done) break;
    }
    if (buffer.trim() || !terminal)
      throw new Error(
        "The reply was interrupted. Refresh to check your saved conversation.",
      );
  } finally {
    reader.releaseLock();
  }
}
