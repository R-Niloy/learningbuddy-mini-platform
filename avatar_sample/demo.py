"""New offline demonstration of the selected LearningBuddy component."""

import asyncio
from unittest.mock import patch

from .fixtures import LONG_REPLY, SampleHarness, SyntheticRenderer


async def main() -> None:
    print("Offline coordination demo; synthetic bytes are not playable media.", flush=True)
    harness = SampleHarness()
    try:
        first, duplicate = await asyncio.gather(harness.create(), harness.create())
        await asyncio.wait_for(first.task, timeout=5)
        print(
            f"Duplicate request reused job: {first is duplicate}; "
            f"speech requests: {len(harness.voice.texts)}; status: {first.status}"
        )
    finally:
        await harness.close()

    harness = SampleHarness(renderer=SyntheticRenderer(fail=True))
    try:
        job = await harness.create()
        await asyncio.wait_for(job.task, timeout=5)
        print(
            f"Renderer failure: {job.status}; audio retained: {bool(job.audio)}; "
            f"speech requests: {len(harness.voice.texts)}"
        )
    finally:
        await harness.close()

    harness = SampleHarness(text=LONG_REPLY)
    try:
        job = await harness.create()
        for _ in range(2):
            await asyncio.wait_for(harness.renderer.deleted.get(), timeout=5)
        print(
            f"Before playback: {len(harness.voice.texts)} speech segments prepared; "
            f"next segment: {job.chunks[2].status}"
        )
        await harness.manager.cancel(job)
        print(
            f"Cancelled: {job.status}; "
            f"temporary media files remaining: {len(list(harness.manager.root.iterdir()))}"
        )
    finally:
        await harness.close()


if __name__ == "__main__":
    with patch.dict("os.environ", {"AVATAR_CHUNKED_PLAYBACK": "true"}):
        asyncio.run(main())
