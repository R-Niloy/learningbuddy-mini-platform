import json
import mimetypes
import os
import socket
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from mini_platform.api import create_app
from mini_platform.config import Settings, price
from mini_platform.models import Identity, Turn
from mini_platform.providers import Completion, OpenAIProvider


class PlatformTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.settings = Settings(database=Path(self.temporary.name) / "platform.db")
        self.environment = patch.dict(
            os.environ, {"LANGSMITH_TRACING": "false", "LANGCHAIN_TRACING_V2": "false"}
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.app = create_app(self.settings)
        self.store = self.app.state.store
        self.owner = self.store.create_user(
            "learner", "temporary learner password", "learner"
        )
        self.other = self.store.create_user(
            "another", "temporary another password", "learner"
        )
        self.admin = self.store.create_user(
            "admin", "temporary admin password", "admin"
        )
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        for target in (
            "socket.socket.connect",
            "socket.socket.connect_ex",
            "socket.create_connection",
        ):
            blocker = patch(
                target, side_effect=AssertionError("Real network is disabled")
            )
            blocker.start()
            self.addCleanup(blocker.stop)

    def login(self, name="learner"):
        response = self.client.post(
            "/api/auth/login",
            json={"username": name, "password": "temporary " + name + " password"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.client.headers["X-CSRF-Token"] = self.client.cookies["lb_csrf"]

    def start(self):
        response = self.client.post("/api/sessions", json={"case_id": "sleep"})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def turn(
        self, sid, action="message", text="How long have you felt this way?", **kwargs
    ):
        body = {"request_id": uuid4().hex, "action": action, "text": text, **kwargs}
        response = self.client.post(f"/api/sessions/{sid}/turns", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        frames = [json.loads(line) for line in response.text.splitlines()]
        self.assertIn(frames[-1]["type"], {"done", "error"})
        return frames, body

    def test_full_learning_loop_persists_feedback_and_deduplicates_calls(self):
        self.login()
        sid = self.start()
        first, original = self.turn(sid)
        self.assertEqual(first[-1]["type"], "done")
        self.assertEqual([frame["type"] for frame in first[:2]], ["stage", "stage"])
        self.assertEqual(
            "".join(
                frame.get("text", "") for frame in first if frame["type"] == "text"
            ),
            first[-1]["session"]["messages"][-1]["text"],
        )
        self.assertEqual(
            self.turn(sid, "advance")[0][-1]["session"]["stage"], "presentation"
        )
        self.turn(
            sid,
            text="The person feels overwhelmed. I would explore sleep, acknowledge how difficult this feels, and plan support.",
        )
        feedback = self.turn(sid, "evaluate")[0][-1]["session"]
        self.assertEqual(feedback["stage"], "feedback")
        self.assertEqual(
            feedback["feedback"]["domains"],
            {"Exploration": 4, "Empathy": 4, "Structure": 4},
        )
        self.assertEqual(
            self.turn(sid, "complete")[0][-1]["session"]["stage"], "completed"
        )
        replay = self.client.post(f"/api/sessions/{sid}/turns", json=original)
        self.assertEqual(json.loads(replay.text)["session"]["stage"], "completed")
        usage = self.client.get(f"/api/sessions/{sid}/usage").json()
        self.assertEqual(
            [event["purpose"] for event in usage],
            ["feedback", "presentation", "interview"],
        )
        self.assertTrue(
            all(
                event["provider"] == "demo"
                and event["status"] == "recorded"
                and event["cost_nano_usd"] > 0
                for event in usage
            )
        )
        history = self.client.get("/api/sessions").json()
        self.assertEqual(history[0]["feedback"], feedback["feedback"])
        self.assertEqual(
            history[0]["cost_nano_usd"], sum(event["cost_nano_usd"] for event in usage)
        )

    def test_access_checks_use_server_identity_and_ownership(self):
        self.assertEqual(self.client.get("/api/sessions").status_code, 401)
        self.login()
        sid = self.start()
        self.assertEqual(self.client.get("/api/admin/users").status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/sessions", json={"case_id": "sleep", "owner_id": self.admin["id"]}
            ).status_code,
            422,
        )
        self.client.headers.pop("X-CSRF-Token")
        self.assertEqual(
            self.client.post("/api/sessions", json={"case_id": "work"}).status_code, 403
        )
        self.login("another")
        self.assertEqual(self.client.get(f"/api/sessions/{sid}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/sessions/{sid}/usage").status_code, 404)
        self.assertEqual(
            self.client.post(
                f"/api/sessions/{sid}/turns",
                json={"request_id": uuid4().hex, "text": "hello"},
            ).status_code,
            404,
        )
        self.assertEqual(self.client.get("/api/sessions").json(), [])

    def test_disabling_account_revokes_preexisting_login(self):
        self.login()
        actor = Identity(**{key: self.admin[key] for key in ("id", "username", "role")})
        self.store.activate(self.owner["id"], False, actor)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_transitions_and_conflicting_retries_are_rejected(self):
        self.login()
        sid = self.start()
        early = self.client.post(
            f"/api/sessions/{sid}/turns",
            json={"request_id": uuid4().hex, "action": "advance"},
        )
        self.assertEqual(early.status_code, 409)
        self.assertIn("at least one message", early.json()["detail"])
        _, body = self.turn(sid)
        body["text"] = "Different message"
        conflict = self.client.post(f"/api/sessions/{sid}/turns", json=body)
        self.assertEqual(conflict.status_code, 409)
        self.assertIn("different action", conflict.json()["detail"])

    def test_failures_are_visible_and_invalid_output_still_records_usage(self):
        self.login("admin")
        sid = self.start()
        timeout, _ = self.turn(sid, fault="timeout")
        self.assertEqual(timeout[-1]["type"], "error")
        self.assertNotIn("synthetic timeout", timeout[-1]["message"])
        invalid, _ = self.turn(sid, fault="invalid_output")
        self.assertEqual(invalid[-1]["type"], "error")
        events = self.client.get("/api/admin/usage").json()
        self.assertEqual([event["status"] for event in events], ["recorded", "failed"])
        self.assertGreater(events[0]["cost_nano_usd"], 0)
        self.assertEqual(
            len(self.client.get(f"/api/sessions/{sid}").json()["messages"]), 1
        )
        self.assertFalse(self.client.get(f"/api/sessions/{sid}").json()["busy"])
        traces = self.client.get("/api/admin/traces").json()
        self.assertIn("response_invalid", [trace["detail"] for trace in traces])
        self.assertIn("provider_unavailable", [trace["detail"] for trace in traces])
        self.assertEqual(self.turn(sid)[0][-1]["type"], "done")

    def test_learners_cannot_inject_failures_or_access_admin_traces(self):
        self.login()
        sid = self.start()
        response = self.client.post(
            f"/api/sessions/{sid}/turns",
            json={"request_id": uuid4().hex, "text": "hello", "fault": "timeout"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get("/api/admin/traces").status_code, 403)
        self.assertEqual(self.client.get(f"/api/sessions/{sid}/usage").json(), [])

    def test_budget_denial_ends_stream_and_leaves_session_available(self):
        self.login()
        sid = self.start()
        with self.store.connection() as db:
            db.execute("UPDATE sessions SET budget_nano_usd=1 WHERE id=?", (sid,))
        frames, _ = self.turn(sid)
        self.assertEqual(frames[-1]["type"], "error")
        self.assertIn("budget", frames[-1]["message"])
        self.assertEqual(self.store.usage(sid), [])
        self.assertFalse(self.client.get(f"/api/sessions/{sid}").json()["busy"])

    def test_restart_keeps_history_and_retains_uncertain_usage_reservation(self):
        self.login()
        sid = self.start()
        self.turn(sid)
        actor = Identity(id=self.owner["id"], username="learner", role="learner")
        self.store.claim(
            sid, actor, Turn(request_id=uuid4().hex, text="What changed?"), "demo"
        )
        self.store.reserve(
            sid, "interview", "openai", "configured-model", "2026-12-01", 100000
        )
        self.store.recover()
        result = self.store.session(sid, actor)
        self.assertFalse(result.busy)
        self.assertEqual(len(result.messages), 3)
        self.assertEqual(result.reserved_nano_usd, 100000)
        self.assertEqual(self.store.usage(sid)[0]["status"], "unknown")

    def test_auth_cookies_are_http_only_and_logout_revokes_access(self):
        self.login()
        cookie = next(
            cookie for cookie in self.client.cookies.jar if cookie.name == "lb_session"
        )
        self.assertIn("HttpOnly", cookie._rest)
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 204)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_network_guard_blocks_real_connections(self):
        with self.assertRaisesRegex(AssertionError, "Real network is disabled"):
            socket.create_connection(("example.com", 443))

    def test_admin_creates_accounts_and_audits_access_changes(self):
        self.login("admin")
        response = self.client.post(
            "/api/admin/users",
            json={
                "username": "reviewer",
                "password": "temporary reviewer password",
                "role": "learner",
            },
        )
        self.assertEqual(response.status_code, 201)
        created = response.json()
        self.assertEqual(set(created), {"id", "username", "role", "active"})
        self.assertEqual(created["role"], "learner")
        self.assertEqual(
            self.client.patch(
                f"/api/admin/users/{created['id']}", json={"active": False}
            ).status_code,
            204,
        )
        users = self.client.get("/api/admin/users").json()
        self.assertFalse(
            next(user for user in users if user["username"] == "reviewer")["active"]
        )
        traces = self.client.get("/api/admin/traces").json()
        serialized = json.dumps(traces)
        self.assertNotIn("temporary reviewer password", serialized)
        self.assertIn("Account access changed", serialized)
        self.assertEqual(
            self.client.patch(
                f"/api/admin/users/{self.admin['id']}", json={"active": False}
            ).status_code,
            409,
        )

    def test_windows_javascript_type_overrides_a_text_plain_registry_entry(self):
        mimetypes.add_type("text/plain", ".js")
        create_app(self.settings)
        self.assertEqual(mimetypes.guess_type("application.js")[0], "text/javascript")

    def test_interrupted_run_cannot_clear_or_overwrite_newer_run(self):
        from fastapi import HTTPException

        self.login()
        sid = self.start()
        actor = Identity(id=self.owner["id"], username="learner", role="learner")
        old = Turn(request_id=uuid4().hex, text="Earlier question")
        newer = Turn(request_id=uuid4().hex, text="Current question")
        self.store.claim(sid, actor, old, "demo")
        self.store.fail(sid, old.request_id)
        current, _ = self.store.claim(sid, actor, newer, "demo")
        self.store.fail(sid, old.request_id)
        self.assertTrue(self.store.session(sid, actor).busy)
        with self.assertRaises(HTTPException) as failure:
            self.store.finish(sid, old.request_id, actor, "completed", [], None)
        self.assertEqual(failure.exception.status_code, 409)
        result = self.store.finish(
            sid,
            newer.request_id,
            actor,
            "interview",
            [message.model_dump() for message in current.messages],
            None,
        )
        self.assertFalse(result.busy)
        self.assertEqual(result.stage, "interview")
        self.assertEqual(
            result.messages[0].text,
            "I have been struggling to sleep, and it is starting to affect my day.",
        )


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_shared_provider_client_rejects_upstream_cookies(self):
        from http.cookiejar import CookieJar
        from mini_platform.http import RejectCookies

        async def respond(request):
            self.assertNotIn("cookie", request.headers)
            return httpx.Response(
                200, headers={"Set-Cookie": "upstream=unexpected; Path=/"}
            )

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(respond),
            cookies=CookieJar(policy=RejectCookies()),
        ) as client:
            for _ in range(3):
                await client.get("https://provider.example.test/v1/responses")
            self.assertEqual(len(client.cookies), 0)

    async def test_openai_boundary_sends_only_declared_request_and_reads_usage(self):
        settings = Settings(
            provider="openai", api_key="synthetic-key", model="configured-model"
        )

        def respond(request):
            body = json.loads(request.content)
            self.assertEqual(body["model"], "configured-model")
            self.assertFalse(body["store"])
            self.assertEqual(body["max_output_tokens"], 800)
            self.assertEqual(
                body["input"], [{"role": "user", "content": "How are you feeling?"}]
            )
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "output": [
                        {
                            "type": "message",
                            "content": [
                                {
                                    "type": "output_text",
                                    "text": '{"reply":"I feel tired."}',
                                }
                            ],
                        }
                    ],
                    "usage": {"input_tokens": 100, "output_tokens": 10},
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            result = await OpenAIProvider(settings, client).complete(
                "interview",
                "Fictional training.",
                [{"role": "user", "content": "How are you feeling?"}],
            )
        self.assertEqual(result, Completion({"reply": "I feel tired."}, 100, 10))
        self.assertEqual(price(settings, 100, 10), 140000)

    async def test_missing_usage_and_provider_failure_keep_real_costs_unknown(self):
        from mini_platform.providers import ModelService
        from mini_platform.store import Store

        class UnknownProvider:
            async def complete(self, *args):
                return Completion({"reply": "I feel tired."}, None, None)

        class FailedProvider:
            async def complete(self, *args):
                raise TimeoutError("synthetic secret must not escape")

        with tempfile.TemporaryDirectory() as directory:
            settings = replace(
                Settings(), provider="openai", database=Path(directory) / "db"
            )
            store = Store(settings.database)
            sid = store.new_session(1, "sleep", "openai", 1000000000).id
            service = ModelService(settings, store, UnknownProvider())
            result = await service.call(
                sid, "synthetic-run", "interview", "Fictional.", [], "none"
            )
            self.assertEqual(result, {"reply": "I feel tired."})
            event = store.usage(sid)[0]
            self.assertEqual(event["status"], "unknown")
            self.assertIsNone(event["cost_nano_usd"])
            self.assertGreater(event["reserved_nano_usd"], 0)
            service = ModelService(settings, store, FailedProvider())
            from fastapi import HTTPException

            with self.assertRaises(HTTPException) as failure:
                await service.call(
                    sid, "another-run", "interview", "Fictional.", [], "none"
                )
            self.assertNotIn("synthetic secret", failure.exception.detail)
            self.assertEqual(store.usage(sid)[0]["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
