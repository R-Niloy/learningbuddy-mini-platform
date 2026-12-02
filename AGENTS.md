# Working with this sample

Read `README.md`, `PROVENANCE.md` and `docs/MINI_PLATFORM.md` for the purpose, source boundary and full miniature workflow. `docs/ARCHITECTURE.md` describes the preserved avatar excerpt specifically.

## Environment and commands

Use Python 3.12. Install the pinned dependencies into a virtual environment:

```sh
python -m pip install -r requirements.txt
python -B -m unittest discover -s tests -v
python -B -m avatar_sample.demo
python -B -m mini_platform schema --output .local/openapi.json
npm --prefix web ci
npm --prefix web run types
npm --prefix web run build
python -m mini_platform bootstrap
python -m mini_platform serve
```

Run these commands from the repository root. Use Node.js 22 for the frontend. Open http://127.0.0.1:3072 after building and serving. Bootstrap prints new local account passwords once; save them privately. Never commit `.local/`, `.env`, browser auth state or screenshots containing credentials.

Tests, the avatar demonstration and the default web provider use synthetic I/O; they need no service credentials, GPU or external network access after dependency installation. Live OpenAI mode requires explicit server-side configuration and is not part of the offline suite. Do not make paid calls merely to review the code.

## Code navigation

- `mini_platform/api.py`: cookie login, CSRF, learner/admin endpoints, session ownership and typed NDJSON delivery.
- `mini_platform/store.py`: SQLite persistence, transaction-level request claims, usage reservations and interrupted-run recovery.
- `mini_platform/workflow.py`: the three-node LangGraph validation/response/commit graph and interview/presentation/feedback transitions.
- `mini_platform/providers.py`: deterministic simulation, optional Responses API adapter, usage capture and validated output.
- `mini_platform/config.py`, `security.py`, `http.py`: configuration, password hashing and the shared provider client.
- `web/src/App.tsx`: navigation and focus mode; `SessionSetup.tsx` owns desktop/mobile setup, `Review.tsx` owns history cards, and `Workspace.tsx` owns text conversations and feedback tabs. `Accounts.tsx`, `AdminPanel.tsx` and `Login.tsx` own their feature views.
- `web/src/api.ts`, `AuthContext.tsx`: shared HTTP/stream handling and authentication state.
- `web/src/generated.ts`: generated OpenAPI types; regenerate rather than editing by hand. CI checks for drift.
- `tests/test_platform.py`: full journey, permissions, CSRF, account revocation, costs, failures and provider-boundary tests.
- `avatar_sample/avatar.py`: `MediaChunk`, `MediaJob` and `AvatarManager`; start with `create`, `owned`, `_prepare`, `_prepare_chunk`, `stream_video`, `played` and `cancel`.
- `avatar_sample/avatar_text.py` and `patient_text.py`: speech segmentation and delivery-label parsing.
- `avatar_sample/fixtures.py`: synthetic session state and speech/renderer I/O boundaries.
- `avatar_sample/demo.py`: executable coordination examples.
- `tests/test_coordination.py`: descriptive tests of observable behavior, with real socket connections blocked.
- `avatar_sample/demo_costs.py`: intentionally inert accounting adapter.

## Scope and maintenance

The source excerpt preserves the original coordinator class bodies. Keep any later changes distinguishable from the source revision recorded in `PROVENANCE.md`, and run the tests after edits. Preserve the synthetic I/O boundary when extending demonstrations or tests.

The new mini platform is an adaptation, not a copied production app. Keep its provenance distinct from the original excerpt. Its web interface is text-only; original avatar HTTP routes, the periodic media sweeper and real generation models remain outside that excerpt's verification.

The mini platform supports one backend process against one local SQLite database, two roles and fictional cases. Startup recovery assumes a single process. Keep remote LangSmith tracing disabled, keep unknown usage reserved, and preserve the backend ownership checks even when UI navigation already hides an action. Delivery text is streamed after validation and commit, not directly from incremental provider tokens.

Niloy Roy contributed most of the frontend, a substantial part of the agentic AI functionality and LangGraph orchestration, and avatar/application integration. Other team members trained the avatar model. The repository contains an integration sample, not the original model-training implementation.
