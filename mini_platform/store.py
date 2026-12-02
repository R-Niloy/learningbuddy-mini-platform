import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

from .cases import CASES
from .models import Identity, SessionView, Turn
from .security import digest, password_hash


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
                    password TEXT NOT NULL, role TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS logins (
                    token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, csrf TEXT NOT NULL, expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY, owner_id INTEGER NOT NULL, title TEXT NOT NULL,
                    case_id TEXT NOT NULL, stage TEXT NOT NULL, provider TEXT NOT NULL,
                    created REAL NOT NULL, updated REAL NOT NULL, messages TEXT NOT NULL,
                    feedback TEXT, busy INTEGER NOT NULL DEFAULT 0, budget_nano_usd INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, session_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
                    status TEXT NOT NULL, result TEXT);
                CREATE TABLE IF NOT EXISTS usage (
                    id TEXT PRIMARY KEY, session_id TEXT NOT NULL, purpose TEXT NOT NULL,
                    provider TEXT NOT NULL, model TEXT NOT NULL, rate_date TEXT NOT NULL,
                    status TEXT NOT NULL, input_tokens INTEGER, output_tokens INTEGER,
                    cost_nano_usd INTEGER, reserved_nano_usd INTEGER NOT NULL,
                    latency_ms INTEGER, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS traces (
                    id INTEGER PRIMARY KEY, session_id TEXT, run_id TEXT,
                    component TEXT NOT NULL, status TEXT NOT NULL, detail TEXT NOT NULL, created REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS session_owner ON sessions(owner_id, updated);
                CREATE INDEX IF NOT EXISTS usage_session ON usage(session_id);
                CREATE INDEX IF NOT EXISTS trace_session ON traces(session_id, id);
                PRAGMA user_version=1;
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def recover(self) -> None:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE sessions SET busy=0")
            db.execute("UPDATE runs SET status='interrupted' WHERE status='running'")
            db.execute("UPDATE usage SET status='unknown' WHERE status='pending'")

    def create_user(self, username: str, password: str, role: str) -> dict:
        hashed = password_hash(password)
        with self.connection() as db:
            try:
                cursor = db.execute(
                    "INSERT INTO users(username,password,role) VALUES(?,?,?)",
                    (username, hashed, role),
                )
            except sqlite3.IntegrityError:
                raise HTTPException(409, "That username is already in use.") from None
            return {
                "id": cursor.lastrowid,
                "username": username,
                "role": role,
                "active": True,
            }

    def user_by_name(self, username: str) -> dict | None:
        with self.connection() as db:
            row = db.execute(
                "SELECT * FROM users WHERE username=?", (username,)
            ).fetchone()
            return dict(row) if row else None

    def users(self) -> list[dict]:
        with self.connection() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id,username,role,active FROM users ORDER BY id LIMIT 100"
                )
            ]

    def activate(self, user_id: int, active: bool, actor: Identity) -> None:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            target = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
            if not target:
                raise HTTPException(404, "Account not found.")
            if actor.id == user_id:
                raise HTTPException(
                    409, "Use another administrator to change your own access."
                )
            if not active and target["role"] == "admin" and target["active"]:
                count = db.execute(
                    "SELECT count(*) FROM users WHERE role='admin' AND active=1"
                ).fetchone()[0]
                if count <= 1:
                    raise HTTPException(409, "Keep at least one active administrator.")
            db.execute("UPDATE users SET active=? WHERE id=?", (int(active), user_id))
            db.execute("DELETE FROM logins WHERE user_id=?", (user_id,))

    def login(self, user_id: int, token: str, csrf: str) -> None:
        with self.connection() as db:
            db.execute("DELETE FROM logins WHERE expires<?", (time.time(),))
            db.execute(
                "INSERT INTO logins VALUES(?,?,?,?)",
                (digest(token), user_id, digest(csrf), time.time() + 8 * 3600),
            )

    def identity(self, token: str) -> dict | None:
        with self.connection() as db:
            row = db.execute(
                "SELECT u.id,u.username,u.role,l.csrf FROM logins l JOIN users u ON u.id=l.user_id WHERE l.token=? AND l.expires>? AND u.active=1",
                (digest(token), time.time()),
            ).fetchone()
            return dict(row) if row else None

    def logout(self, token: str) -> None:
        with self.connection() as db:
            db.execute("DELETE FROM logins WHERE token=?", (digest(token),))

    def new_session(
        self, owner: int, case_id: str, provider: str, budget: int
    ) -> SessionView:
        sid, now = uuid4().hex, time.time()
        case = CASES[case_id]
        messages = [
            {"role": "assistant", "text": case["opening"], "stage": "interview"}
        ]
        with self.connection() as db:
            db.execute(
                "INSERT INTO sessions(id,owner_id,title,case_id,stage,provider,created,updated,messages,budget_nano_usd) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    sid,
                    owner,
                    case["title"],
                    case_id,
                    "interview",
                    provider,
                    now,
                    now,
                    json.dumps(messages),
                    budget,
                ),
            )
        return self.session(sid, Identity(id=owner, username="", role="learner"))

    def _view(self, db, row) -> SessionView:
        data = dict(row)
        data["messages"] = json.loads(data["messages"])
        data["feedback"] = json.loads(data["feedback"]) if data["feedback"] else None
        totals = db.execute(
            "SELECT coalesce(sum(cost_nano_usd),0),coalesce(sum(reserved_nano_usd),0) FROM usage WHERE session_id=?",
            (data["id"],),
        ).fetchone()
        return SessionView(**data, cost_nano_usd=totals[0], reserved_nano_usd=totals[1])

    def session(self, sid: str, actor: Identity) -> SessionView:
        with self.connection() as db:
            row = db.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
            if not row or (actor.role != "admin" and row["owner_id"] != actor.id):
                raise HTTPException(404, "Session not found.")
            return self._view(db, row)

    def sessions(self, actor: Identity) -> list[SessionView]:
        with self.connection() as db:
            query, params = (
                ("", ())
                if actor.role == "admin"
                else (" WHERE owner_id=?", (actor.id,))
            )
            rows = db.execute(
                "SELECT * FROM sessions" + query + " ORDER BY updated DESC LIMIT 50",
                params,
            ).fetchall()
            return [self._view(db, row) for row in rows]

    def claim(
        self, sid: str, actor: Identity, turn: Turn, provider: str
    ) -> tuple[SessionView, str | None]:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM sessions WHERE id=? AND owner_id=?", (sid, actor.id)
            ).fetchone()
            if not row:
                raise HTTPException(404, "Session not found.")
            fingerprint = digest(turn.model_dump_json())
            prior = db.execute(
                "SELECT * FROM runs WHERE id=?", (turn.request_id,)
            ).fetchone()
            if prior:
                if prior["session_id"] != sid or prior["fingerprint"] != fingerprint:
                    raise HTTPException(
                        409, "This request identifier belongs to a different action."
                    )
                if prior["status"] == "done":
                    return self._view(db, row), "replay"
                raise HTTPException(
                    409,
                    "This action is running or was interrupted. Refresh the session before trying a new action.",
                )
            if row["busy"]:
                raise HTTPException(
                    409, "Wait for the current reply before continuing."
                )
            if row["provider"] != provider:
                raise HTTPException(
                    409, "Start a new session after changing the AI provider."
                )
            stage = row["stage"]
            valid = {
                "message": {"interview", "presentation"},
                "advance": {"interview"},
                "evaluate": {"presentation"},
                "complete": {"feedback"},
            }
            if stage not in valid[turn.action]:
                raise HTTPException(409, "This action is unavailable at this stage.")
            messages = json.loads(row["messages"])
            if turn.action == "message" and not turn.text:
                raise HTTPException(422, "Write a message first.")
            if turn.action in {"advance", "evaluate"} and not any(
                m["role"] == "user" and m["stage"] == stage for m in messages
            ):
                raise HTTPException(
                    409, "Send at least one message before moving to the next stage."
                )
            if turn.action == "message" and (
                len(messages) >= 60
                or sum(len(m["text"]) for m in messages) + len(turn.text) > 28000
            ):
                raise HTTPException(
                    409,
                    "This demonstration has reached its conversation limit. Continue to the next stage or start a new session.",
                )
            db.execute(
                "INSERT INTO runs VALUES(?,?,?,'running',NULL)",
                (turn.request_id, sid, fingerprint),
            )
            db.execute("UPDATE sessions SET busy=1 WHERE id=?", (sid,))
            return self._view(db, row), None

    def finish(
        self,
        sid: str,
        run: str,
        actor: Identity,
        stage: str,
        messages: list,
        feedback: dict | None,
    ) -> SessionView:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            active = db.execute(
                "SELECT id FROM runs WHERE id=? AND session_id=? AND status='running'",
                (run, sid),
            ).fetchone()
            if not active:
                raise HTTPException(
                    409,
                    "This action was interrupted. Refresh the session before continuing.",
                )
            owner = db.execute(
                "SELECT owner_id FROM sessions WHERE id=?", (sid,)
            ).fetchone()
            if not owner or owner["owner_id"] != actor.id:
                raise HTTPException(404, "Session not found.")
            db.execute(
                "UPDATE sessions SET stage=?,messages=?,feedback=?,updated=?,busy=0 WHERE id=?",
                (
                    stage,
                    json.dumps(messages),
                    json.dumps(feedback) if feedback else None,
                    time.time(),
                    sid,
                ),
            )
            row = db.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
            view = self._view(db, row)
            db.execute(
                "UPDATE runs SET status='done',result=? WHERE id=?",
                (view.model_dump_json(), run),
            )
            return view

    def fail(self, sid: str, run: str) -> None:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE sessions SET busy=0 WHERE id=? AND EXISTS(SELECT 1 FROM runs WHERE id=? AND session_id=? AND status='running')",
                (sid, run, sid),
            )
            db.execute(
                "UPDATE runs SET status='failed' WHERE id=? AND status='running'",
                (run,),
            )

    def reserve(
        self, sid: str, purpose: str, provider: str, model: str, date: str, amount: int
    ) -> str:
        event = uuid4().hex
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            budget = db.execute(
                "SELECT budget_nano_usd FROM sessions WHERE id=?", (sid,)
            ).fetchone()[0]
            used = db.execute(
                "SELECT coalesce(sum(coalesce(cost_nano_usd,0)+reserved_nano_usd),0) FROM usage WHERE session_id=?",
                (sid,),
            ).fetchone()[0]
            if used + amount > budget:
                raise HTTPException(
                    409,
                    "The session budget has been reached. Unconfirmed usage remains reserved.",
                )
            db.execute(
                "INSERT INTO usage(id,session_id,purpose,provider,model,rate_date,status,reserved_nano_usd,created) VALUES(?,?,?,?,?,?,'pending',?,?)",
                (event, sid, purpose, provider, model, date, amount, time.time()),
            )
        return event

    def settle(
        self,
        event: str,
        status: str,
        inputs: int | None,
        outputs: int | None,
        cost: int | None,
        latency: int,
    ) -> None:
        with self.connection() as db:
            db.execute(
                "UPDATE usage SET status=?,input_tokens=?,output_tokens=?,cost_nano_usd=?,reserved_nano_usd=CASE WHEN ?='unknown' THEN reserved_nano_usd ELSE 0 END,latency_ms=? WHERE id=?",
                (status, inputs, outputs, cost, status, latency, event),
            )

    def usage(self, sid: str | None = None) -> list[dict]:
        with self.connection() as db:
            where, params = (" WHERE session_id=?", (sid,)) if sid else ("", ())
            return [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM usage" + where + " ORDER BY created DESC LIMIT 200",
                    params,
                )
            ]

    def trace(
        self, sid: str | None, run: str | None, component: str, status: str, detail: str
    ) -> None:
        with self.connection() as db:
            db.execute(
                "INSERT INTO traces(session_id,run_id,component,status,detail,created) VALUES(?,?,?,?,?,?)",
                (sid, run, component, status, detail, time.time()),
            )

    def traces(self, sid: str | None = None) -> list[dict]:
        with self.connection() as db:
            where, params = (" WHERE session_id=?", (sid,)) if sid else ("", ())
            return [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM traces" + where + " ORDER BY id DESC LIMIT 200",
                    params,
                )
            ]

    def overview(self) -> dict:
        with self.connection() as db:
            sessions, completed = db.execute(
                "SELECT count(*),coalesce(sum(stage='completed'),0) FROM sessions"
            ).fetchone()
            calls, failed, unknown, cost, reserved = db.execute(
                "SELECT count(*),coalesce(sum(status='failed'),0),coalesce(sum(status='unknown'),0),coalesce(sum(cost_nano_usd),0),coalesce(sum(reserved_nano_usd),0) FROM usage"
            ).fetchone()
            return dict(
                sessions=sessions,
                completed=completed,
                calls=calls,
                failed_calls=failed,
                unknown_usage=unknown,
                cost_nano_usd=cost,
                reserved_nano_usd=reserved,
            )
