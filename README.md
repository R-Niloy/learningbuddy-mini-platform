# LearningBuddy Mini Platform

[![Verify sample](https://github.com/R-Niloy/learningbuddy-mini-platform/actions/workflows/verify.yml/badge.svg)](https://github.com/R-Niloy/learningbuddy-mini-platform/actions/workflows/verify.yml)

A runnable, small-scale view of LearningBuddy: learner and administrator access, fictional patient conversations, case presentation, formative feedback, session history, usage estimates and execution diagnostics. React/TypeScript talks to a FastAPI backend, with LangGraph coordinating the workflow and SQLite preserving local state.

**Offline by default.** No API key, GPU or paid call is needed after dependency installation. An optional OpenAI adapter accepts your own server-side configuration. All included cases are newly written fiction, and demonstration scores are not clinical assessments.

![LearningBuddy session setup, navigation and text conversation](docs/images/mini-platform.png)

## Why this is a sample

LearningBuddy is a larger collaborative research platform. Its main codebase contains proprietary implementation details and remains private pending publication of the second-stage research paper. This repository provides a reviewable standalone sample without distributing research cases, participant records, operational credentials or model assets.

There are two clearly separated parts:

- **`mini_platform/` and `web/`:** a new standalone adaptation of the platform's boundaries. It demonstrates the full learner/admin journey at a manageable scale; it is not the historical production application.
- **`avatar_sample/`:** the previously published source excerpt, including the complete original avatar coordinator and text helpers. Its synthetic renderer demonstration runs separately from the web app.

[PROVENANCE.md](PROVENANCE.md) records the source revision and adaptations. My LearningBuddy contributions include most of the frontend, a substantial part of the agentic AI functionality and LangGraph orchestration, and avatar/application integration. Other team members trained the avatar model.

[Portfolio](https://www.royniloy.com/) · [Research platform](https://www.ippregistry.ca/) · [Related publication](https://mededu.jmir.org/2026/1/e88580/)

## Start locally

Use Python 3.12 and Node.js 22. Run commands from the repository root. In Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
npm.cmd --prefix web ci
npm.cmd --prefix web run build
.venv\Scripts\python -m mini_platform bootstrap
.venv\Scripts\python -m mini_platform serve
```

Open **http://127.0.0.1:3072**. Bootstrap prints freshly generated passwords for `learner` and `admin` once. Save them privately; rerunning bootstrap does not reset existing accounts. There is no shared default password. Optional private-file output: `bootstrap --credentials-file .local/credentials.private.json`; an existing file is never overwritten.

On macOS/Linux, replace `.venv\Scripts\python` with `.venv/bin/python` and `npm.cmd` with `npm`. The same build is served by FastAPI, so only one running server is needed. During frontend development, use `npm --prefix web run dev` in a second terminal; Vite on port 3073 proxies `/api` to port 3072.

The database is **`.local/learningbuddy.sqlite3`**, viewable with a SQLite browser. Accounts, passwords, sessions and local logs stay in the ignored `.local/` directory. Do not share it. Run one backend process against a database; multi-worker deployment is outside this sample.

## Walk through it

1. Sign in as `learner`. Choose a **Patient profile** in the session-setup sidebar and select **Start Session**. On smaller screens, open setup from the menu button.
2. Continue to case presentation, send a summary and generate feedback.
3. Review **Performance feedback**, **Full transcript** and **Session usage**, then complete the session. Reopen it through **My Review** or export its JSON from the workspace.
4. Open **My Usage** for recorded call purposes, token counts, latency and estimated cost.
5. Sign in as `admin`. Inspect **Dashboard & Costs**, **Users**, and **Debug**. Administrators can review other learners' sessions, but cannot submit their turns.
6. Start an administrator-owned case. Expand **Session details and usage** and select **Provider timeout** or **Invalid model output** under **Failure demonstration**, then send a message. Review the visible failure and trace, restore **Normal response**, and retry.

The interface follows LearningBuddy's session-setup sidebar, top navigation and focused interview layout. **Back to workspace** restores navigation without discarding the current message draft. Conversations are text-only. The original coordinator's separate demonstration uses synthetic speech/renderer fixtures; it does not supply media to the web app.

## Costs and logs

- Demo token counts use a transparent character heuristic and illustrative rates. They represent no expenditure.
- Live token counts come from provider usage. Prices use your configured USD-per-million rates, with the rate date stored on each event. Cached input is conservatively priced as ordinary input.
- Calls reserve an estimated allowance before execution. Unknown usage and interrupted live calls retain their reservation, rather than appearing as free. Reservations are conservative admission estimates, not a guaranteed provider billing cap. Provider invoices, pricing changes and actual tokenization can differ.
- Invalid output can still consume tokens: usage is recorded before output validation. A failed response does not overwrite the saved conversation.
- Admin traces show input validation, request/run correlation, workflow stages and failure reasons. Transcripts are accessed through authenticated session endpoints. Passwords, API keys, raw provider errors and hidden model reasoning are not included in traces.
- JSON request logs go to the backend console. To keep them on Windows:

```powershell
.venv\Scripts\python -m mini_platform serve 2>&1 | Tee-Object -FilePath .local/server.log
```

LangSmith tracing is explicitly disabled for this standalone workflow. The demo does not need an observability account.

## Optional real AI

Copy `.env.example` to `.env`. Keep `LB_PROVIDER=demo` for offline use. For live mode, explicitly configure all of:

```dotenv
LB_PROVIDER=openai
OPENAI_API_KEY=your-own-key
LB_MODEL=your-supported-model
LB_INPUT_USD_PER_MILLION=your-current-input-rate
LB_OUTPUT_USD_PER_MILLION=your-current-output-rate
LB_RATE_DATE=YYYY-MM-DD
LB_SESSION_BUDGET_USD=1
```

Use a model supporting Responses API structured outputs. Check its current rates before entering them; the sample intentionally supplies no live model or pricing defaults. Restart the backend and start a **new session** after changing provider. Fictional conversation history is sent to OpenAI in live mode with `store=false`. No real patient data should be entered.

The adapter uses the [OpenAI Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create). Transport behavior is tested with synthetic responses; no paid end-to-end call is included in the verification results.

## Review and verification

```powershell
.venv\Scripts\python -B -m unittest discover -s tests -v
.venv\Scripts\python -B -m avatar_sample.demo
.venv\Scripts\python -B -m mini_platform schema --output .local/openapi.json
npm.cmd --prefix web run types
npm.cmd --prefix web run build
```

Frontend API types are generated from the backend's OpenAPI schema, not maintained as a second handwritten model set. CI regenerates them and checks for drift, then builds the frontend on Windows and Ubuntu. Interactive API documentation is at `/docs` while the backend runs; mutating authenticated requests require the `X-CSRF-Token` header matching the sign-in CSRF cookie.

Locally verified on Windows: **27 tests passed**, the original coordinator demo passed, TypeScript checked and the production web build succeeded. Browser checks completed the learner flow, saved history, administrator failure recovery, usage/trace views, read-only review of another user's session, reload persistence and a 390px mobile layout. These checks do not validate clinical scoring, speech/avatar quality or paid provider behavior. See [verification details](docs/MINI_PLATFORM.md#verification).

## Code map

| Start here | Responsibility |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Review order, commands, boundaries |
| [Mini-platform architecture](docs/MINI_PLATFORM.md) | Data flow, state transitions and design decisions |
| [API](mini_platform/api.py) | Authentication, permissions, typed delivery and routes |
| [Store](mini_platform/store.py) | SQLite transactions, ownership, idempotency and usage records |
| [Workflow](mini_platform/workflow.py) | LangGraph validation, response and commit nodes |
| [Providers](mini_platform/providers.py) | Deterministic demo, optional OpenAI, usage/output validation |
| [React interface](web/src/App.tsx) | Workspace navigation; separate feature components |
| [API client](web/src/api.ts) | Cookies/CSRF, error handling and typed stream reader |
| [Platform tests](tests/test_platform.py) | Learner journey and access/cost/failure contracts |
| [Original coordinator architecture](docs/ARCHITECTURE.md) / [PDF](docs/ARCHITECTURE.pdf) | Existing excerpt's lifecycle |
| [Original coordinator tests](tests/test_coordination.py) | Media ownership, bounded prefetch, fallback and cleanup |

This is a local research/engineering demonstration. It deliberately uses two roles, two cases, one database and one process, with fixed workflow stages. It does not reproduce research prompts, validated rubrics, institutional authentication, GPU deployment, cloud billing reconciliation or the full production interface.
