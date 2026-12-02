# Mini-platform architecture

The web application is a new standalone adaptation. The original `avatar_sample` excerpt remains a separate, faithful source selection. See [PROVENANCE](../PROVENANCE.md) for attribution and source boundaries.

```mermaid
flowchart TD
    Browser[React and TypeScript interface] --> API[FastAPI endpoints]
    API --> Auth[Verify server-side login and CSRF]
    Auth --> Access[Role and session ownership checks]
    Access --> Claim[Validate transition and claim request ID]
    Claim --> Graph[LangGraph workflow]
    Graph --> Validate[Validate learner input]
    Validate --> Respond[Choose patient, examiner or feedback response]
    Respond --> Reserve[Reserve session allowance]
    Reserve --> Provider{Configured provider}
    Provider --> Demo[Deterministic offline simulation]
    Provider --> OpenAI[Optional OpenAI Responses API]
    Demo --> Usage[Record usage and timing]
    OpenAI --> Usage
    Usage --> Output[Validate structured output]
    Output --> Commit[Commit conversation and next stage]
    Commit --> Stream[Typed stage, text, done or error events]
    Stream --> Browser
    Commit --> DB[(Local SQLite)]
    Claim --> DB
    Usage --> DB
    Graph --> Trace[Execution events]
    Trace --> DB
    DB --> Admin[Authenticated admin costs and debug views]
    Admin --> Browser
```

## Session state

```mermaid
stateDiagram-v2
    [*] --> interview: Choose fictional case
    interview --> interview: Ask a question
    interview --> presentation: Continue after a learner turn
    presentation --> presentation: Present case and receive follow-up
    presentation --> feedback: Generate formative feedback
    feedback --> completed: Complete session
    completed --> [*]
```

`store.claim()` checks ownership and valid transitions in a SQLite write transaction. It refuses a second active action. A request identifier is bound to its session and payload; reusing it with different content fails. Replaying a completed request returns current saved state without another call, so an old replay cannot roll the interface back to an earlier stage.

`create_workflow()` compiles three LangGraph nodes: `validate`, `respond` and `commit`. The response node chooses a purpose from the server-owned stage. Advancing and completing stages need no model call. Other responses pass through one `ModelService`, which owns reservation, timing, usage settlement and output validation.

`store.finish()` persists the transcript, feedback, next stage and completed request together. A failure leaves the previous conversation intact and releases the busy state. On process startup, interrupted runs are marked interrupted, sessions become available, and pending usage becomes unknown with its reservation retained. The supported runtime has one backend process; startup recovery is not coordinated across workers.

## Access and persistence

Passwords use salted scrypt hashes. Login issues a random opaque cookie, stored as a hash in SQLite, with an eight-hour expiration. The session cookie is HttpOnly and SameSite=Strict. Mutations additionally require the per-login CSRF value. Disabling an account invalidates existing logins. The CLI binds to loopback; the sample is intended for local use.

Learners can read and mutate their own sessions and view their usage. Administrators can create/disable accounts, inspect sessions, see costs and traces, and run offline failure demonstrations. An administrator reviewing another learner's session cannot submit that learner's turns. The interface hides unavailable navigation, while the backend independently enforces permission checks.

SQLite stores users, logins, sessions, runs, usage and traces. Read-only lists have explicit limits: 50 recent sessions and 200 recent usage/trace rows. There is no third-party identity provider, tenant hierarchy, dynamic role editor or cloud database in the miniature version.

## Delivery and visibility

The POST turn endpoint returns newline-delimited JSON using `StreamFrame`: `stage`, `text`, `done`, `error`. It validates and commits a generated response before delivering its text in chunks. This is application delivery streaming, not incremental provider-token streaming. The frontend requires a terminal frame; unexpected EOF is an interruption, followed by a saved-state refresh rather than automatic submission.

The cost ledger stores integer nanodollars to avoid floating-point accumulation. Every event records provider, model, purpose, rate date, timing and status. Unknown real-provider usage remains unpriced and reserved. Input token prices do not apply cache discounts; totals are estimates rather than billing reconciliation. The pre-call token allowance is conservative but not an enforceable provider-side cap.

Request logs contain route patterns, status, duration and a generated request ID. Traces relate that request to the run and workflow stage. They contain status and stable failure reasons, not credentials, raw provider exceptions or hidden reasoning. Administrators inspect transcript content through the session access boundary. The app disables remote LangSmith tracing.

The web interface is text-only. Its session-setup sidebar and top navigation follow LearningBuddy's main layout. Active interviews use a focused view; returning to the workspace preserves the current draft. Mobile setup opens in a native dialog, and completed sessions have separate feedback, transcript and usage tabs. The preserved coordinator has its own injected speech/renderer demonstration and tests; it is independent of the web interface.

## Verification

The approved behavioral contracts drive the new endpoint tests: the complete learning loop, durable feedback, server-side ownership, CSRF, account revocation, admin account management, invalid transitions, duplicate IDs, cost reservations and failure visibility. The preserved coordinator suite remains descriptive of the original excerpt's lifecycle.

Verified locally on Windows/Python 3.12/Node 22:

- All 27 Python tests pass, including 11 preserved coordinator scenarios. Test code blocks real socket connections; the OpenAI transport is synthetic. A targeted red/green check confirms an interrupted run cannot clear a newer run's busy state.
- The offline coordinator demonstration completes.
- OpenAPI exports and frontend type generation complete; TypeScript and Vite production build pass.
- Actual browser interaction completes interview, presentation, feedback and session completion; history and feedback survive reload.
- Administrator browser interaction demonstrates timeout recovery, usage records, traces, account controls and read-only review of another learner's session.
- A 390px browser viewport has no page-level horizontal overflow; desktop login/session and mobile feedback renderings were visually inspected.
- The text-only layout preserves a draft when leaving the focused interview. Browser checks cover mobile setup, Escape/focus restoration, keyboard-operated feedback tabs and native window resizing at 1200px and 740px.

The optional OpenAI adapter is tested against HTTPX MockTransport, including usage parsing and unknown usage. No paid request was made. Browser voice output, actual avatar inference, clinical validity and production deployment are not verified by these checks.

The original source bodies and text helpers in `avatar_sample` were left unchanged by this expansion. The [CI workflow](../.github/workflows/verify.yml) runs offline tests, the original demo, schema/type drift checking and the web build on both Windows and Ubuntu.
