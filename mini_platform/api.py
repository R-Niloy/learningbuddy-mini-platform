import asyncio
import hmac
import json
import logging
import mimetypes
import secrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from langsmith import tracing_context
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from .cases import CASES
from .config import Settings
from .http import provider_client
from .models import (
    Account,
    AccountStatus,
    CaseView,
    Identity,
    Login,
    NewAccount,
    NewSession,
    Overview,
    SessionView,
    StreamFrame,
    SystemInfo,
    TraceEvent,
    Turn,
    UsageEvent,
)
from .providers import DemoProvider, ModelService, OpenAIProvider
from .security import digest, password_hash, password_matches
from .store import Store
from .workflow import create_workflow

log = logging.getLogger("mini_platform")


def create_app(settings: Settings | None = None, provider=None) -> FastAPI:
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("text/css", ".css")
    settings = settings or Settings.from_env()
    store = Store(settings.database)
    attempts = defaultdict(deque)
    dummy = password_hash(secrets.token_urlsafe(24))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await asyncio.to_thread(store.recover)
        async with provider_client() as client:
            selected = provider or (
                DemoProvider()
                if settings.provider == "demo"
                else OpenAIProvider(settings, client)
            )
            app.state.workflow = create_workflow(
                store, ModelService(settings, store, selected)
            )
            yield

    app = FastAPI(
        title="LearningBuddy Mini Platform", version="1.0.0", lifespan=lifespan
    )
    app.state.store = store
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )

    def rate_limit(request: Request, bucket: str, limit: int) -> None:
        key = (request.client.host if request.client else "local", bucket)
        now = time.monotonic()
        if len(attempts) > 2048:
            for stale in list(attempts):
                if not attempts[stale] or now - attempts[stale][-1] > 60:
                    del attempts[stale]
        times = attempts[key]
        while times and now - times[0] > 60:
            times.popleft()
        if len(times) >= limit:
            raise HTTPException(
                429,
                "Too many requests. Wait a minute and try again.",
                headers={"Retry-After": "60"},
            )
        times.append(now)

    @app.middleware("http")
    async def request_log(request: Request, call_next):
        request_id = secrets.token_hex(8)
        request.state.request_id = request_id
        started = time.monotonic()
        if (
            request.method in {"POST", "PUT", "PATCH"}
            and len(await request.body()) > 32768
        ):
            return Response("Request body is too large.", status_code=413)
        response = await call_next(request)
        response.headers.update(
            {
                "X-Request-ID": request_id,
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "no-store",
            }
        )
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'"
        )
        route = request.scope.get("route")
        log.info(
            json.dumps(
                {
                    "component": "http",
                    "request_id": request_id,
                    "route": getattr(route, "path", "static"),
                    "method": request.method,
                    "status": response.status_code,
                    "latency_ms": int((time.monotonic() - started) * 1000),
                }
            )
        )
        return response

    async def identity(request: Request) -> Identity:
        row = await asyncio.to_thread(
            store.identity, request.cookies.get("lb_session", "")
        )
        if not row:
            raise HTTPException(401, "Sign in to continue.")
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            csrf = request.headers.get("X-CSRF-Token", "")
            if not csrf or not hmac.compare_digest(digest(csrf), row["csrf"]):
                raise HTTPException(403, "Refresh the page before trying this action.")
        return Identity(**{key: row[key] for key in ("id", "username", "role")})

    async def admin(actor: Identity = Depends(identity)) -> Identity:
        if actor.role != "admin":
            raise HTTPException(403, "Administrator access is required.")
        return actor

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ready"}

    @app.post("/api/auth/login", response_model=Identity)
    async def login(body: Login, request: Request, response: Response):
        rate_limit(request, "login", 12)
        row = await asyncio.to_thread(store.user_by_name, body.username)
        valid = await asyncio.to_thread(
            password_matches, body.password, row["password"] if row else dummy
        )
        if not row or not valid or not row["active"]:
            raise HTTPException(401, "The username or password is incorrect.")
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        await asyncio.to_thread(store.login, row["id"], token, csrf)
        response.set_cookie(
            "lb_session",
            token,
            max_age=28800,
            httponly=True,
            samesite="strict",
            secure=settings.secure_cookie,
        )
        response.set_cookie(
            "lb_csrf",
            csrf,
            max_age=28800,
            httponly=False,
            samesite="strict",
            secure=settings.secure_cookie,
        )
        await asyncio.to_thread(
            store.trace,
            None,
            None,
            "access",
            "done",
            "Account signed in: " + str(row["id"]),
        )
        return row

    @app.get("/api/auth/me", response_model=Identity)
    async def me(actor: Identity = Depends(identity)):
        return actor

    @app.post("/api/auth/logout", status_code=204)
    async def logout(request: Request, actor: Identity = Depends(identity)):
        await asyncio.to_thread(store.logout, request.cookies.get("lb_session", ""))
        response = Response(status_code=204)
        response.delete_cookie("lb_session")
        response.delete_cookie("lb_csrf")
        return response

    @app.get("/api/system", response_model=SystemInfo)
    def system(actor: Identity = Depends(identity)):
        return SystemInfo(
            provider=settings.provider,
            model=settings.model,
            rate_date=settings.rate_date,
            input_rate=str(settings.input_rate),
            output_rate=str(settings.output_rate),
            session_budget=str(settings.budget),
            disclosure=(
                "Offline simulation. No paid calls; token counts and prices are illustrative."
                if settings.provider == "demo"
                else "Live OpenAI calls. Only fictional training content should be entered. Costs are estimates using configured rates, not invoices."
            ),
        )

    @app.get("/api/cases", response_model=list[CaseView])
    def cases(actor: Identity = Depends(identity)):
        return list(CASES.values())

    @app.get("/api/sessions", response_model=list[SessionView])
    def sessions(actor: Identity = Depends(identity)):
        return store.sessions(actor)

    @app.post("/api/sessions", response_model=SessionView, status_code=201)
    def start(body: NewSession, actor: Identity = Depends(identity)):
        return store.new_session(
            actor.id, body.case_id, settings.provider, int(settings.budget * 1000000000)
        )

    @app.get("/api/sessions/{sid}", response_model=SessionView)
    def session(sid: str, actor: Identity = Depends(identity)):
        return store.session(sid, actor)

    @app.get("/api/sessions/{sid}/usage", response_model=list[UsageEvent])
    def session_usage(sid: str, actor: Identity = Depends(identity)):
        store.session(sid, actor)
        return store.usage(sid)

    @app.post(
        "/api/sessions/{sid}/turns",
        responses={
            200: {
                "content": {
                    "application/x-ndjson": {
                        "schema": {"$ref": "#/components/schemas/StreamFrame"}
                    }
                }
            }
        },
    )
    async def turn(
        sid: str, body: Turn, request: Request, actor: Identity = Depends(identity)
    ):
        rate_limit(request, "turn", 60)
        if body.fault != "none" and (
            actor.role != "admin" or settings.provider != "demo"
        ):
            raise HTTPException(
                403,
                "Failure demonstrations are available only to administrators in offline mode.",
            )
        current, replay = await asyncio.to_thread(
            store.claim, sid, actor, body, settings.provider
        )
        if not replay:
            await asyncio.to_thread(
                store.trace,
                sid,
                body.request_id,
                "http",
                "started",
                "Request " + request.state.request_id + " accepted.",
            )

        def frame(kind: str, **values) -> str:
            return (
                StreamFrame(type=kind, **values).model_dump_json(exclude_none=True)
                + "\n"
            )

        async def updates(state):
            with tracing_context(enabled=False):
                async for update in request.app.state.workflow.astream(
                    state, stream_mode="updates"
                ):
                    yield update

        async def stream():
            committed = False
            try:
                if replay:
                    yield frame("done", session=current)
                    return
                yield frame("stage", text="Checking the session")
                state = {"session": current, "turn": body, "actor": actor}
                result = None
                async for update in updates(state):
                    if "validate" in update:
                        yield frame(
                            "stage",
                            text=(
                                "Preparing feedback"
                                if body.action == "evaluate"
                                else "Preparing a reply"
                            ),
                        )
                    if "commit" in update:
                        result = update["commit"]["result"]
                        committed = True
                if result is None:
                    raise RuntimeError("workflow missing result")
                text = result.messages[-1].text
                for index in range(0, len(text), 64):
                    yield frame("text", text=text[index : index + 64])
                    await asyncio.sleep(0)
                yield frame("done", session=result)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                detail = (
                    exc.detail
                    if isinstance(exc, HTTPException)
                    else "The session could not be completed. Refresh to check its saved state."
                )
                await asyncio.to_thread(
                    store.trace,
                    sid,
                    body.request_id,
                    "workflow",
                    "failed",
                    "request_failed",
                )
                yield frame("error", message=detail)
            finally:
                if not replay and not committed:
                    await asyncio.shield(
                        asyncio.to_thread(store.fail, sid, body.request_id)
                    )

        return StreamingResponse(
            stream(),
            media_type="application/x-ndjson",
            headers={"X-Accel-Buffering": "no"},
        )

    @app.get("/api/admin/overview", response_model=Overview)
    def overview(actor: Identity = Depends(admin)):
        return store.overview()

    @app.get("/api/admin/users", response_model=list[Account])
    def users(actor: Identity = Depends(admin)):
        return store.users()

    @app.post("/api/admin/users", response_model=Account, status_code=201)
    def new_user(body: NewAccount, actor: Identity = Depends(admin)):
        result = store.create_user(body.username, body.password, body.role)
        store.trace(
            None,
            None,
            "access",
            "done",
            "Account created by " + str(actor.id) + ": " + str(result["id"]),
        )
        return result

    @app.patch("/api/admin/users/{user_id}", status_code=204)
    def account_status(
        user_id: int, body: AccountStatus, actor: Identity = Depends(admin)
    ):
        store.activate(user_id, body.active, actor)
        store.trace(
            None,
            None,
            "access",
            "done",
            "Account access changed by " + str(actor.id) + ": " + str(user_id),
        )
        return Response(status_code=204)

    @app.get("/api/admin/usage", response_model=list[UsageEvent])
    def usage(sid: str | None = None, actor: Identity = Depends(admin)):
        return store.usage(sid)

    @app.get("/api/admin/traces", response_model=list[TraceEvent])
    def traces(sid: str | None = None, actor: Identity = Depends(admin)):
        return store.traces(sid)

    original_openapi = app.openapi

    def openapi():
        schema = original_openapi()
        schema["components"]["schemas"]["StreamFrame"] = StreamFrame.model_json_schema(
            ref_template="#/components/schemas/{model}"
        )
        return schema

    app.openapi = openapi
    build = Path(__file__).resolve().parent.parent / "web" / "dist"
    if build.is_dir():
        app.mount("/assets", StaticFiles(directory=build / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(build / "index.html")

    return app
