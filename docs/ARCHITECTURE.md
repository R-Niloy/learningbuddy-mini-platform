# Avatar job coordination

The selected component sits between application session state, a speech function, an HTTP renderer, and a playback consumer. In the standalone sample, the speech and renderer boundaries are synthetic. The application routes and browser player are outside the excerpt.

```mermaid
flowchart LR
    Session[Session and latest patient response] --> Manager[AvatarManager]
    Manager --> Producer[Speech producer]
    Producer --> Speech[Speech function]
    Speech --> Queue[Bounded audio queue]
    Queue --> Prepare[Sequential chunk preparation]
    Prepare <--> Renderer[HTTP renderer boundary]
    Prepare --> Cache[Temporary media files]
    Cache --> Reader[Progressive playback reader]
    Manager --> Reader
    Consumer[Playback consumer] -->|Read or acknowledge| Manager
    Manager -->|Advance preparation or cancel| Producer
```

## Request and preparation

`create()` checks the active session, selected avatar, and latest server-authored response before registering a job. A repeated request for the same owner, session, and response reuses the existing job. Expired responses are not regenerated automatically.

The response is cleaned and divided into speech segments. A speech producer runs alongside sequential renderer preparation, passing generated audio through a queue with capacity one. Playback acknowledgments advance the preparation window. This permits speech generation to overlap rendering while limiting unconsumed work.

For each chunk, `_prepare_chunk()` retains the generated audio, submits it to the renderer, and polls for progress. When progressive media is available, `_receive_video()` writes it to a temporary partial file and exposes the bytes already received. `stream_video()` can yield those bytes before rendering completes.

For a progressive stream, completion requires a final renderer response whose media description and byte count agree with the received stream. The partial file is then renamed and the chunk marked ready. A renderer can also supply a completed video directly. Renderer errors preserve available audio as the fallback rather than generating speech again.

## Playback and lifecycle

`owned()` checks a job's owner, active session, and age. A caller should perform this check before exposing media; the full application's HTTP routes enforce that boundary and are omitted here. `played()` accepts acknowledgments in order, releases the consumed chunk's media, and lets preparation advance.

`cancel()` stops the job task and removes retained media. Chunk preparation attempts renderer cleanup on success, failure, timeout, or cancellation. `clear_session()` cancels an owner's jobs while retaining expiry markers; the optional `sweep()` loop retries file cleanup and expires old jobs. `close()` cancels remaining jobs and releases the temporary directory.

The no-op accounting adapter preserves the manager's call structure without a database or billing integration. The synthetic demonstration and tests assess these coordination contracts; they do not execute speech synthesis or avatar inference.
