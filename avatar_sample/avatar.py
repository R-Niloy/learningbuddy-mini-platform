"""Session-bound avatar media coordination selected from LearningBuddy."""
import asyncio
import logging
import math
import os
import re
import tempfile
import time
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

import httpx
from fastapi import HTTPException
from .avatar_text import speech_chunks
from .patient_text import PATIENT_EMOTIONS, split_patient_delivery
from . import demo_costs as costs


logger = logging.getLogger(__name__)


TTL = 900


MAX_AUDIO_BYTES = 8 * 1024 * 1024


MAX_VIDEO_BYTES = 48 * 1024 * 1024


EMOTIONS = PATIENT_EMOTIONS


PREFETCH_CHUNKS = 2


@dataclass
class MediaChunk:
    id: str
    index: int
    status: str = 'waiting'
    audio: bytes = b''
    reason: str | None = None
    stream_mime: str | None = None
    duration_seconds: float = 0
    stream_bytes: int = 0
    stream_readers: int = 0
    text: str = ''


@dataclass
class MediaJob:
    id: str
    owner: int
    session_id: str
    turn_id: str
    created: float = field(default_factory=time.monotonic)
    status: str = 'preparing_audio'
    audio: bytes = b''
    task: asyncio.Task | None = None
    cancelled: bool = False
    reason: str | None = None
    chunks: list[MediaChunk] = field(default_factory=list)
    consumed: int = -1
    complete: bool = False
    audio_media_type: str = 'audio/mpeg'
    emotion: str = 'NEUTRAL'
    advance: asyncio.Event = field(default_factory=asyncio.Event)
    cost_folder: str | None = None


class AvatarManager:
    def __init__(self, sessions, *, enabled=None, renderer_url=None, service_token=None,
                 client_factory=None):
        self.sessions = sessions
        self.enabled = (os.environ.get('AVATAR_ENABLED', '').lower() == 'true'
                        if enabled is None else enabled)
        self.url = (renderer_url or os.environ.get('AVATAR_SERVICE_URL', 'http://127.0.0.1:8963')).rstrip('/')
        self.token = service_token if service_token is not None else os.environ.get('AVATAR_SERVICE_TOKEN', '')
        if self.enabled and len(self.token) < 32:
            raise RuntimeError('AVATAR_ENABLED requires AVATAR_SERVICE_TOKEN of at least 32 characters')
        self.client_factory = client_factory or (lambda: httpx.AsyncClient(
            base_url=self.url, headers={'Authorization': f'Bearer {self.token}'},
            timeout=httpx.Timeout(15, connect=3), trust_env=False))
        self.jobs = {}
        self._temporary = tempfile.TemporaryDirectory(prefix='learningbuddy-avatar-')
        self.root = Path(self._temporary.name)

    def session(self, owner):
        session = self.sessions.get(owner)
        if not session:
            raise HTTPException(404, 'No active interview')
        return session

    def owned(self, owner, job_id):
        job = self.jobs.get(str(job_id))
        session = self.session(owner)
        if (not job or job.owner != owner or job.session_id != session.get('session_id')
                or time.monotonic() - job.created > TTL):
            raise HTTPException(404, 'Media job not found')
        return job

    def snapshot(self, job):
        return {'job_id': job.id, 'turn_id': job.turn_id, 'session_id': job.session_id,
                'status': job.status, 'audio_available': bool(job.audio), 'reason': job.reason,
                'protocol': 2, 'emotion': job.emotion, 'complete': job.complete, 'total_chunks': len(job.chunks),
                'consumed_chunks': job.consumed + 1,
                'chunks': [{'index': c.index, 'status': c.status, 'text': c.text,
                            'audio_available': bool(c.audio), 'reason': c.reason,
                            'stream': ({'mime_type': c.stream_mime, 'duration_seconds': c.duration_seconds,
                                        'bytes_available': c.stream_bytes}
                                       if c.stream_mime and c.stream_bytes and c.status in {'rendering', 'ready'}
                                       else None)} for c in job.chunks]}

    async def create(self, owner, session_id, turn_id):
        session = self.session(owner)
        if str(session_id) != session.get('session_id') or session.get('avatar_closed'):
            raise HTTPException(409, 'Interview changed or ended')
        if not self.enabled or not session.get('avatar'):
            raise HTTPException(409, 'This case uses audio-only playback')
        for job in self.jobs.values():
            if (job.owner, job.session_id, job.turn_id) == (owner, str(session_id), str(turn_id)):
                if time.monotonic() - job.created > TTL:
                    raise HTTPException(410, 'Media expired')
                return job
        requested = session.setdefault('avatar_requested_turns', set())
        if str(turn_id) in requested:
            raise HTTPException(410, 'Media expired')
        agent = session['patient_agent']
        turns = [m for m in agent.current_state.get('chatlog', [])
                 if m.get('type') == 'ai' and m.get('role') == 'assistant']
        # Playback can only be initiated for the latest server-authored reply.
        if not turns or turns[-1].get('id') != str(turn_id):
            raise HTTPException(404, 'Patient turn not found')
        text, _ = split_patient_delivery(turns[-1].get('content', ''))
        if not text or len(text) > 16000:
            raise HTTPException(400, 'Patient reply cannot be spoken')
        texts = speech_chunks(text) if os.environ.get('AVATAR_CHUNKED_PLAYBACK', 'true').lower() == 'true' else [text]
        if len(texts) > 128:
            raise HTTPException(400, 'Patient reply has too many speech segments')
        if len(self.jobs) >= 64:
            raise HTTPException(429, 'Media capacity reached; try again shortly')
        job = MediaJob(str(uuid4()), owner, str(session_id), str(turn_id))
        job.cost_folder = session.get('session_folder')
        job.chunks = [MediaChunk(job.id if index == 0 else str(uuid4()), index, text=chunk_text)
                      for index, chunk_text in enumerate(texts)]
        emotion = str(turns[-1].get('emotion', 'NEUTRAL')).upper()
        emotion = emotion if emotion in EMOTIONS else 'NEUTRAL'
        job.emotion = emotion
        requested.add(str(turn_id))
        self.jobs[job.id] = job
        job.task = asyncio.create_task(self._prepare(job, agent.voice, texts, session['avatar']['patient_id'], emotion))
        return job

    def live(self, job):
        return (not job.cancelled and self.sessions.get(job.owner, {}).get('session_id') == job.session_id
                and not self.sessions.get(job.owner, {}).get('avatar_closed'))

    async def _prepare(self, job, voice, texts, patient, emotion):
        job.audio_media_type = getattr(voice, 'audio_media_type', 'audio/mpeg')
        audio_queue = asyncio.Queue(maxsize=1)

        async def speech_producer():
            for chunk, text in zip(job.chunks, texts):
                while chunk.index > job.consumed + PREFETCH_CHUNKS:
                    job.advance.clear()
                    await job.advance.wait()
                if not self.live(job):
                    return
                chunk.status = 'preparing_audio'
                try:
                    with costs.scope(job.cost_folder):
                        audio = await asyncio.wait_for(
                            asyncio.to_thread(voice.text_to_speech, text=text, speaker='patient', emotion=emotion.lower()), timeout=90)
                    if not audio or len(audio) > MAX_AUDIO_BYTES:
                        raise ValueError('Speech response exceeds media limit')
                except Exception as error:
                    await audio_queue.put(error)
                    return
                if not self.live(job):
                    return
                await audio_queue.put(audio)

        # One TTS request and one GPU request can overlap, while both remain
        # bounded by the same two-unconsumed-segment playback window.
        producer = asyncio.create_task(speech_producer())
        try:
            for chunk in job.chunks:
                if not self.live(job):
                    return
                await self._prepare_chunk(job, chunk, audio_queue, patient, emotion)
                if chunk.status == 'failed':
                    job.status, job.reason = 'failed', chunk.reason
                    return
                if not self.live(job):
                    return
                job.status = 'streaming'
            job.status = 'audio_only' if len(job.chunks) == 1 and job.chunks[0].status == 'audio_only' else 'ready'
        except asyncio.CancelledError:
            job.cancelled = True
            raise
        finally:
            producer.cancel()
            await asyncio.gather(producer, return_exceptions=True)
            job.complete = True
            if not self.live(job):
                job.status = 'cancelled'
                job.audio = b''
                for chunk in job.chunks:
                    chunk.audio = b''
                    chunk.status = 'cancelled'

    async def _prepare_chunk(self, job, chunk, audio_queue, patient, emotion):
        try:
            # Generate once; the bytes stay available if rendering or decoding fails.
            audio = await audio_queue.get()
            if isinstance(audio, Exception):
                raise audio
            if not self.live(job):
                return
            chunk.audio = audio
            if chunk.index == 0:
                job.audio = audio
                job.status = 'rendering'
            chunk.status = 'rendering'
            event = await asyncio.to_thread(costs.begin, 'aws', 'gpu', 'Digital-Patient',
                                            'avatar rendering', job.cost_folder, event_id='gpu-' + chunk.id)
            async with self.client_factory() as client:
                response = await client.put(f'/v1/jobs/{chunk.id}', params={'patient': patient, 'emotion': emotion, 'stream': 'true'},
                                            content=audio, headers={'Content-Type': job.audio_media_type})
                response.raise_for_status()
                progressive = response.json().get('streaming') is True
                deadline = time.monotonic() + 180
                while self.live(job) and time.monotonic() < deadline:
                    result = await client.get(f'/v1/jobs/{chunk.id}')
                    result.raise_for_status()
                    state = result.json()
                    status = state['status']
                    metadata = state.get('stream') if progressive else None
                    if metadata and status in {'rendering', 'ready'}:
                        await asyncio.wait_for(self._receive_video(client, job, chunk, 'stream', metadata),
                                               timeout=max(.1, deadline - time.monotonic()))
                        if not self.live(job):
                            return
                        final = await client.get(f'/v1/jobs/{chunk.id}')
                        final.raise_for_status()
                        completed = final.json()
                        final_meta = completed.get('stream')
                        if (completed.get('status') != 'ready' or not isinstance(final_meta, dict)
                                or final_meta.get('bytes_available') != chunk.stream_bytes
                                or final_meta.get('mime_type') != chunk.stream_mime
                                or final_meta.get('duration_seconds') != chunk.duration_seconds):
                            raise ValueError('Avatar stream did not complete')
                        await asyncio.to_thread(costs.gpu_result, event,
                                                completed.get('metrics', {}).get('render_seconds'))
                        (self.root / (chunk.id + '.partial.mp4')).replace(self.root / (chunk.id + '.mp4'))
                        chunk.status = 'ready'
                        return
                    if status == 'ready':
                        await asyncio.to_thread(costs.gpu_result, event,
                                                result.json().get('metrics', {}).get('render_seconds'))
                        await self._receive_video(client, job, chunk, 'video')
                        if not self.live(job):
                            return
                        (self.root / (chunk.id + '.partial.mp4')).replace(self.root / (chunk.id + '.mp4'))
                        chunk.status = 'ready'
                        return
                    if status in {'failed', 'cancelled'}:
                        raise RuntimeError('Renderer did not complete')
                    await asyncio.sleep(.5)
                if self.live(job):
                    raise TimeoutError('Renderer timed out')
        except asyncio.CancelledError:
            job.cancelled = True
            raise
        except Exception as error:
            # Keep diagnostics useful without exposing text, paths or service credentials.
            logger.warning('Avatar playback job %s failed; audio available=%s error_type=%s',
                           chunk.id, bool(chunk.audio), type(error).__name__)
            if self.live(job):
                chunk.status = 'audio_only' if chunk.audio else 'failed'
                chunk.reason = 'avatar_unavailable' if chunk.audio else 'speech_unavailable'
        finally:
            if not self.live(job):
                chunk.status = 'cancelled'
                chunk.audio = b''
            with suppress(OSError):
                (self.root / (chunk.id + '.partial.mp4')).unlink(missing_ok=True)
            # Cleanup remote jobs after retrieval, failure, timeout or cancellation.
            with suppress(Exception):
                async with self.client_factory() as client:
                    await client.delete(f'/v1/jobs/{chunk.id}')

    @staticmethod
    def stream_metadata(metadata):
        """Accept only bounded H.264/AAC stream descriptions from the renderer."""
        mime = metadata.get('mime_type') if isinstance(metadata, dict) else None
        duration = metadata.get('duration_seconds') if isinstance(metadata, dict) else None
        if (not isinstance(mime, str) or not re.fullmatch(r'video/mp4; codecs="avc1\.[0-9a-fA-F]{6},mp4a\.40\.2"', mime)
                or isinstance(duration, bool) or not isinstance(duration, (int, float))
                or not math.isfinite(duration) or not 0 < duration <= 60):
            raise ValueError('Invalid avatar stream description')
        return mime, duration

    async def _receive_video(self, client, job, chunk, kind, metadata=None):
        mime, duration = self.stream_metadata(metadata) if metadata else (None, 0)
        length = 0
        async with client.stream('GET', f'/v1/jobs/{chunk.id}/{kind}') as media:
            media.raise_for_status()
            self.root.mkdir(parents=True, exist_ok=True)
            with (self.root / (chunk.id + '.partial.mp4')).open('wb') as target:
                async for buffer in media.aiter_bytes():
                    if not self.live(job):
                        return
                    length += len(buffer)
                    if length > MAX_VIDEO_BYTES:
                        raise ValueError('Video exceeds media limit')
                    target.write(buffer)
                    if mime:
                        target.flush()
                        chunk.stream_mime, chunk.duration_seconds = mime, duration
                        chunk.stream_bytes = length
        if not length:
            raise ValueError('Empty avatar video')

    async def stream_video(self, job, chunk):
        offset = 0
        while self.live(job):
            if chunk.status not in {'rendering', 'ready'}:
                return
            if offset < chunk.stream_bytes:
                # Short reads release Windows handles before rename or Stop.
                name = chunk.id + ('.mp4' if chunk.status == 'ready' else '.partial.mp4')
                try:
                    with (self.root / name).open('rb') as source:
                        source.seek(offset)
                        data = source.read(min(64 * 1024, chunk.stream_bytes - offset))
                except FileNotFoundError:
                    return
                if not data:
                    return
                offset += len(data)
                yield data
            elif chunk.status == 'ready':
                return
            else:
                await asyncio.sleep(.05)

    def chunk(self, job, index):
        if job.cancelled or not 0 <= index < len(job.chunks):
            raise HTTPException(404, 'Speech segment not found')
        return job.chunks[index]

    def played(self, job, index):
        chunk = self.chunk(job, index)
        if index <= job.consumed:
            return
        if index != job.consumed + 1 or chunk.status not in {'ready', 'audio_only'}:
            raise HTTPException(409, 'Speech segment is not ready or out of order')
        job.consumed = index
        chunk.audio = b''
        chunk.status = 'played'
        if index == 0:
            job.audio = b''
        self.remove_chunk_files(chunk)
        job.advance.set()

    async def cancel(self, job):
        job.cancelled = True
        job.status = 'cancelled'
        job.audio = b''
        if job.task and not job.task.done():
            job.task.cancel()
            await asyncio.gather(job.task, return_exceptions=True)
        for chunk in job.chunks:
            chunk.audio = b''
            chunk.status = 'cancelled'
        self.remove_files(job)

    def remove_files(self, job):
        for chunk in job.chunks:
            self.remove_chunk_files(chunk)

    def remove_chunk_files(self, chunk):
        for suffix in ('.mp4', '.partial.mp4'):
            # Windows can briefly lock a file while FileResponse finishes a read.
            # The sweeper retries cancelled jobs rather than losing cleanup work.
            with suppress(OSError):
                (self.root / (chunk.id + suffix)).unlink(missing_ok=True)

    async def clear_session(self, owner, *, close=False):
        if close and owner in self.sessions:
            self.sessions[owner]['avatar_closed'] = True
        matching = [j for j in self.jobs.values() if j.owner == owner]
        await asyncio.gather(*(self.cancel(j) for j in matching))
        # Keep tombstones until TTL so delayed/repeated POSTs never repeat TTS.

    async def sweep(self):
        while True:
            await asyncio.sleep(30)
            for key, job in list(self.jobs.items()):
                for chunk in job.chunks:
                    if chunk.status == 'played':
                        self.remove_chunk_files(chunk)
                if job.cancelled:
                    self.remove_files(job)
                if time.monotonic() - job.created > TTL:
                    await self.cancel(job)
                    if not any((self.root / (c.id + suffix)).exists() for c in job.chunks for suffix in ('.mp4', '.partial.mp4')):
                        self.jobs.pop(key, None)

    async def close(self):
        await asyncio.gather(*(self.cancel(j) for j in list(self.jobs.values())))
        self._temporary.cleanup()
