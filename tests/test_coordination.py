"""Descriptive offline tests adapted to the selected component's existing behavior."""

import asyncio
import socket
import time
import unittest
from contextlib import ExitStack
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException

from avatar_sample.avatar import TTL
from avatar_sample.fixtures import LONG_REPLY, SINGLE_REPLY, SampleHarness, SyntheticRenderer


class CoordinationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        patches = ExitStack()
        self.addCleanup(patches.close)
        for target in (
            "socket.socket.connect",
            "socket.socket.connect_ex",
            "socket.create_connection",
        ):
            patches.enter_context(
                patch(target, side_effect=AssertionError("Real network is disabled"))
            )
        patches.enter_context(
            patch.dict("os.environ", {"AVATAR_CHUNKED_PLAYBACK": "true"})
        )

    def harness(self, **kwargs) -> SampleHarness:
        harness = SampleHarness(**kwargs)
        self.addAsyncCleanup(harness.close)
        return harness

    async def test_concurrent_and_later_duplicates_reuse_one_speech_request(self) -> None:
        harness = self.harness()
        first, duplicate = await asyncio.gather(harness.create(), harness.create())
        self.assertIs(first, duplicate)
        await asyncio.wait_for(first.task, timeout=5)
        self.assertIs(await harness.create(), first)
        self.assertEqual(harness.voice.texts, [SINGLE_REPLY])
        self.assertEqual(len(harness.renderer.submitted), 1)
        self.assertEqual(first.status, "ready")
        self.assertEqual(
            harness.renderer.submitted, [b"synthetic-audio:" + SINGLE_REPLY.encode()]
        )

    async def test_other_owner_and_replaced_session_cannot_read_the_job(self) -> None:
        harness = self.harness()
        job = await harness.create()
        await asyncio.wait_for(job.task, timeout=5)
        harness.sessions[2]["session_id"] = harness.session_id
        with self.assertRaises(HTTPException) as rejected:
            harness.manager.owned(2, job.id)
        self.assertEqual(rejected.exception.status_code, 404)
        self.assertEqual(rejected.exception.detail, "Media job not found")
        harness.sessions[harness.owner]["session_id"] = str(uuid4())
        with self.assertRaises(HTTPException) as rejected:
            harness.manager.owned(harness.owner, job.id)
        self.assertEqual(rejected.exception.status_code, 404)
        self.assertEqual(rejected.exception.detail, "Media job not found")
        harness.sessions.pop(harness.owner)
        with self.assertRaises(HTTPException) as rejected:
            harness.manager.owned(harness.owner, job.id)
        self.assertEqual(rejected.exception.status_code, 404)
        self.assertEqual(rejected.exception.detail, "No active interview")

    async def test_forged_turn_does_not_generate_speech(self) -> None:
        harness = self.harness()
        with self.assertRaises(HTTPException) as rejected:
            await harness.manager.create(harness.owner, harness.session_id, str(uuid4()))
        self.assertEqual(rejected.exception.status_code, 404)
        self.assertEqual(rejected.exception.detail, "Patient turn not found")
        self.assertEqual(harness.voice.texts, [])
        self.assertEqual(harness.renderer.submitted, [])

    async def test_renderer_failure_preserves_original_audio_without_repeating_speech(self) -> None:
        harness = self.harness(renderer=SyntheticRenderer(fail=True))
        job = await harness.create()
        with self.assertLogs("avatar_sample.avatar", level="WARNING"):
            await asyncio.wait_for(job.task, timeout=5)
        self.assertEqual(job.status, "audio_only")
        self.assertEqual(job.chunks[0].reason, "avatar_unavailable")
        self.assertEqual(job.audio, b"synthetic-audio:" + SINGLE_REPLY.encode())
        self.assertIs(await harness.create(), job)
        self.assertEqual(harness.voice.texts, [SINGLE_REPLY])
        self.assertEqual(list(harness.manager.root.iterdir()), [])
        self.assertEqual(await asyncio.wait_for(harness.renderer.deleted.get(), 5), job.id)

    async def test_prefetch_waits_for_ordered_playback_and_removes_consumed_media(self) -> None:
        harness = self.harness(text=LONG_REPLY)
        job = await harness.create()
        for _ in range(2):
            await asyncio.wait_for(harness.renderer.deleted.get(), timeout=5)
        self.assertEqual(len(harness.voice.texts), 2)
        self.assertEqual(job.chunks[2].status, "waiting")
        self.assertFalse(job.complete)
        with self.assertRaises(HTTPException) as rejected:
            harness.manager.played(job, 1)
        self.assertEqual(rejected.exception.status_code, 409)
        self.assertEqual(
            rejected.exception.detail, "Speech segment is not ready or out of order"
        )
        harness.manager.played(job, 0)
        harness.manager.played(job, 0)
        await asyncio.wait_for(harness.renderer.deleted.get(), timeout=5)
        self.assertEqual(len(harness.voice.texts), 3)
        self.assertEqual(job.chunks[3].status, "waiting")
        harness.manager.played(job, 1)
        await asyncio.wait_for(job.task, timeout=5)
        harness.manager.played(job, 2)
        harness.manager.played(job, 3)
        self.assertEqual(job.consumed, 3)
        self.assertEqual(len(harness.voice.texts), 4)
        self.assertEqual(" ".join(harness.voice.texts), LONG_REPLY)
        self.assertTrue(job.complete)
        self.assertTrue(all(not chunk.audio for chunk in job.chunks))
        self.assertEqual(list(harness.manager.root.iterdir()), [])

    async def test_cancel_while_waiting_for_playback_stops_remaining_speech(self) -> None:
        harness = self.harness(text=LONG_REPLY)
        job = await harness.create()
        for _ in range(2):
            await asyncio.wait_for(harness.renderer.deleted.get(), timeout=5)
        await asyncio.wait_for(harness.manager.cancel(job), timeout=5)
        self.assertEqual(job.status, "cancelled")
        self.assertEqual(len(harness.voice.texts), 2)
        self.assertTrue(all(not chunk.audio for chunk in job.chunks))
        self.assertEqual(list(harness.manager.root.iterdir()), [])

    async def test_expiry_rejects_reads_and_never_regenerates_speech(self) -> None:
        harness = self.harness()
        job = await harness.create()
        await asyncio.wait_for(job.task, timeout=5)
        job.created = time.monotonic() - TTL - 1
        with self.assertRaises(HTTPException) as rejected:
            harness.manager.owned(harness.owner, job.id)
        self.assertEqual(rejected.exception.status_code, 404)
        self.assertEqual(rejected.exception.detail, "Media job not found")
        with self.assertRaises(HTTPException) as rejected:
            await harness.create()
        self.assertEqual(rejected.exception.status_code, 410)
        self.assertEqual(rejected.exception.detail, "Media expired")
        await harness.manager.cancel(job)
        harness.manager.jobs.pop(job.id)
        with self.assertRaises(HTTPException) as rejected:
            await harness.create()
        self.assertEqual(rejected.exception.status_code, 410)
        self.assertEqual(rejected.exception.detail, "Media expired")
        self.assertEqual(harness.voice.texts, [SINGLE_REPLY])

    async def test_progressive_bytes_arrive_before_completion_and_match_final_media(self) -> None:
        renderer = SyntheticRenderer(progressive=True)
        harness = self.harness(renderer=renderer)
        job = await harness.create()
        await asyncio.wait_for(renderer.first_delivered.wait(), timeout=5)
        chunk = job.chunks[0]
        stream = harness.manager.stream_video(job, chunk)
        self.addAsyncCleanup(stream.aclose)
        self.assertEqual(await asyncio.wait_for(anext(stream), 5), renderer.prefix)
        self.assertFalse(job.complete)
        self.assertEqual(chunk.status, "rendering")
        renderer.release.set()
        await asyncio.wait_for(job.task, timeout=5)
        self.assertEqual(await asyncio.wait_for(anext(stream), 5), renderer.tail)
        with self.assertRaises(StopAsyncIteration):
            await asyncio.wait_for(anext(stream), 5)
        self.assertEqual(chunk.status, "ready")
        self.assertEqual(
            (harness.manager.root / (chunk.id + ".mp4")).read_bytes(),
            renderer.prefix + renderer.tail,
        )
        self.assertEqual(harness.voice.texts, [SINGLE_REPLY])
        self.assertTrue(renderer.closed.is_set())

    async def test_truncated_progressive_stream_falls_back_to_the_same_audio(self) -> None:
        renderer = SyntheticRenderer(progressive=True, truncate=True)
        harness = self.harness(renderer=renderer)
        job = await harness.create()
        await asyncio.wait_for(renderer.first_delivered.wait(), timeout=5)
        renderer.release.set()
        with self.assertLogs("avatar_sample.avatar", level="WARNING"):
            await asyncio.wait_for(job.task, timeout=5)
        self.assertEqual(job.status, "audio_only")
        self.assertEqual(job.audio, b"synthetic-audio:" + SINGLE_REPLY.encode())
        self.assertIsNone(harness.manager.snapshot(job)["chunks"][0]["stream"])
        self.assertEqual(harness.voice.texts, [SINGLE_REPLY])
        self.assertEqual(list(harness.manager.root.iterdir()), [])

    async def test_cancel_during_progressive_download_closes_stream_and_removes_partial_media(self) -> None:
        renderer = SyntheticRenderer(progressive=True)
        harness = self.harness(renderer=renderer)
        job = await harness.create()
        await asyncio.wait_for(renderer.first_delivered.wait(), timeout=5)
        self.assertTrue(list(harness.manager.root.glob("*.partial.mp4")))
        await asyncio.wait_for(harness.manager.cancel(job), timeout=5)
        self.assertTrue(renderer.closed.is_set())
        self.assertEqual(job.status, "cancelled")
        self.assertEqual(job.audio, b"")
        self.assertTrue(all(not chunk.audio for chunk in job.chunks))
        self.assertEqual(list(harness.manager.root.iterdir()), [])
        self.assertEqual(await asyncio.wait_for(renderer.deleted.get(), 5), job.id)

    async def test_real_network_connections_are_blocked(self) -> None:
        with self.assertRaisesRegex(AssertionError, "Real network is disabled"):
            socket.create_connection(("renderer.example.test", 80))
        for method in ("connect", "connect_ex"):
            with self.subTest(method=method), socket.socket() as connection:
                with self.assertRaisesRegex(AssertionError, "Real network is disabled"):
                    getattr(connection, method)(("127.0.0.1", 9))


if __name__ == "__main__":
    unittest.main()
