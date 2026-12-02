"""Synthetic I/O fixtures prepared for this standalone coordination sample."""

import asyncio
from types import SimpleNamespace
from uuid import uuid4

import httpx

from .avatar import AvatarManager, MediaJob


SINGLE_REPLY = "I would like to take a quiet walk near the river this weekend."
LONG_REPLY = " ".join(
    [
        SINGLE_REPLY,
        "I am hoping to visit the library and choose a new book to read.",
        "I plan to cook a simple dinner and listen to music in the evening.",
        "I would also like to write a letter and call a friend on Sunday.",
    ]
)


class SyntheticVoice:
    """Return distinguishable bytes without calling a speech provider."""

    audio_media_type = "audio/mpeg"

    def __init__(self) -> None:
        self.texts: list[str] = []

    def text_to_speech(self, *, text: str, speaker: str, emotion: str) -> bytes:
        self.texts.append(text)
        return b"synthetic-audio:" + text.encode("utf-8")


class SyntheticVideo(httpx.AsyncByteStream):
    def __init__(self, renderer: "SyntheticRenderer") -> None:
        self.renderer = renderer

    async def __aiter__(self):
        yield self.renderer.prefix
        self.renderer.first_delivered.set()
        await self.renderer.release.wait()
        if not self.renderer.truncate:
            yield self.renderer.tail
        self.renderer.finished = True

    async def aclose(self) -> None:
        self.renderer.closed.set()


class SyntheticRenderer:
    """Simulate renderer responses entirely inside HTTPX MockTransport."""

    prefix = b"synthetic-video-start"
    tail = b"synthetic-video-end"

    def __init__(
        self, *, fail: bool = False, progressive: bool = False, truncate: bool = False
    ) -> None:
        self.fail = fail
        self.progressive = progressive
        self.truncate = truncate
        self.finished = False
        self.first_delivered = asyncio.Event()
        self.release = asyncio.Event()
        self.closed = asyncio.Event()
        self.submitted: list[bytes] = []
        self.deleted: asyncio.Queue[str] = asyncio.Queue()

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url="http://renderer.example.test",
            transport=httpx.MockTransport(self.handle),
            timeout=5,
            trust_env=False,
        )

    async def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if not path.startswith("/v1/jobs/"):
            raise AssertionError("Unexpected synthetic renderer path")
        job_id = path.split("/")[3]
        if request.method == "DELETE":
            self.deleted.put_nowait(job_id)
            return httpx.Response(200, json={"status": "cancelled"})
        if request.method == "PUT":
            self.submitted.append(request.content)
            if self.fail:
                return httpx.Response(503)
            return httpx.Response(202, json={"streaming": self.progressive})
        if request.method == "GET" and path.endswith("/video"):
            return httpx.Response(200, content=self.prefix + self.tail)
        if request.method == "GET" and path.endswith("/stream"):
            return httpx.Response(200, stream=SyntheticVideo(self))
        if request.method == "GET" and path == f"/v1/jobs/{job_id}":
            if not self.progressive:
                return httpx.Response(200, json={"status": "ready"})
            size = len(self.prefix + self.tail) if self.finished else len(self.prefix)
            return httpx.Response(
                200,
                json={
                    "status": "ready" if self.finished else "rendering",
                    "stream": {
                        "mime_type": 'video/mp4; codecs="avc1.42c01f,mp4a.40.2"',
                        "duration_seconds": 2,
                        "bytes_available": size,
                    },
                },
            )
        raise AssertionError("Unexpected synthetic renderer request")


class SampleHarness:
    """Supply one synthetic session and injected speech/render boundaries."""

    def __init__(
        self, *, text: str = SINGLE_REPLY, renderer: SyntheticRenderer | None = None
    ) -> None:
        self.owner = 1
        self.session_id = str(uuid4())
        self.turn_id = str(uuid4())
        self.voice = SyntheticVoice()
        self.renderer = renderer or SyntheticRenderer()
        self.state = {
            "chatlog": [
                {
                    "id": self.turn_id,
                    "type": "ai",
                    "role": "assistant",
                    "content": text,
                    "emotion": "NEUTRAL",
                }
            ]
        }
        self.sessions = {
            self.owner: {
                "owner": self.owner,
                "session_id": self.session_id,
                "avatar": {"patient_id": "synthetic-avatar"},
                "patient_agent": SimpleNamespace(
                    current_state=self.state, voice=self.voice
                ),
            },
            2: {"owner": 2, "session_id": str(uuid4())},
        }
        self.manager = AvatarManager(
            self.sessions,
            enabled=True,
            renderer_url="http://renderer.example.test",
            service_token="synthetic-demo-token-with-no-service-access",
            client_factory=self.renderer.client,
        )

    async def create(self) -> MediaJob:
        return await self.manager.create(self.owner, self.session_id, self.turn_id)

    async def close(self) -> None:
        await self.manager.close()
