# Source and adaptations

## Existing implementation

The selected implementation comes from LearningBuddy source revision:

```text
c85f98028f6d065dfd2647de71508ccb02bdd272
```

| Source path | Included component |
| --- | --- |
| `backend/learningbuddy/core/avatar.py` | `MediaChunk`, `MediaJob`, the complete `AvatarManager`, and the constants required by the manager |
| `backend/learningbuddy/core/avatar_text.py` | Speech segmentation helper |
| `backend/learningbuddy/core/patient_text.py` | Delivery-label parsing and emotion definitions |

The manager and helper implementation bodies are retained. This sample excludes the application router, HTTP streaming-response wrapper, profile lookup, filler-media integration, and production accounting implementation. Session state and voice objects are supplied by the standalone fixtures instead of the full application.

## Standalone adaptations

- Imports are limited to the selected component's dependencies. The package initializer does not import the application's voice, realtime, or configuration modules.
- The production accounting import is replaced by `demo_costs.py`, which implements the same accounting calls as inert operations. The coordinator retains its accounting call sites, but this preserved excerpt does not calculate costs or persist accounting records.
- The sample uses its own package name and relative helper imports. It does not depend on the original repository layout or clinical case-assignment files.

The demonstration, synthetic speech and renderer fixtures, focused tests, dependency file, and accompanying documentation are new material prepared for this standalone sample. They are not presented as historical application code. Synthetic payloads contain no patient sessions or recordings.

## Contribution and attribution

Niloy Roy contributed most of LearningBuddy's frontend, a substantial part of the agentic AI functionality and LangGraph orchestration, and avatar/application integration. LearningBuddy is collaborative; other team members trained the avatar model. The selected integration component does not represent a claim of sole authorship of the project or development of its underlying language, speech, or avatar models.

The sample uses HTTPX for the renderer boundary and FastAPI's exception type. Dependencies retain their respective licenses. No project license was identified at the selected source root, and this sample does not assign a new open-source license to the existing implementation.

## Publication scope

The main LearningBuddy codebase contains proprietary implementation details and remains private pending publication of the second-stage research paper. This repository shares a focused integration excerpt and a newly written miniature platform.

## Mini-platform adaptation

`mini_platform/`, `web/`, `tests/test_platform.py` and `docs/MINI_PLATFORM.md` were added as a new standalone adaptation on December 1, 2026. They recreate a small, reviewable version of the platform's functional boundaries: access control, the learner journey, LangGraph orchestration, usage accounting and admin diagnostics.

These files are not presented as historical source extracted from the private application. Their fictional cases, deterministic provider and example feedback were written for this sample. The interface follows LearningBuddy's setup, navigation and session flow with text-only conversations. The original research prompts, case catalogue, assessment instruments, participant records, speech providers, avatar model and deployment configuration are not included.

The previously selected `avatar_sample` class bodies and text helpers remain unchanged. Its no-op cost adapter belongs to the preserved coordinator demonstration; the new mini platform has a separate working local usage ledger. The web app does not call the preserved renderer integration.
