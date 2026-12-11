---
id: "0013"
title: "Continue a Ynison wave from its rotor session"
size: L
status: inprogress
priority: P1
effort_minutes: 480
feature_id:
---

## Problem Statement

When this provider is the active Ynison device, it must extend a wave/radio
queue itself; Ynison only synchronises state and does not generate tracks. The
current code prefers `player_queue.queue.wave_queue.recommended_playable_list`,
which is a bounded hint, not a cursor. Live logs show both cases:

- `14:13`/`14:19`: `recommended_len=5` — the list was populated while the
  native phone was active;
- `14:45`: the list was empty at the transition; the provider opened a separate
  rotor station session (`rotor_session_new`), fetched five tracks, removed two
  duplicates and appended the remaining **three**;
- `14:51`: the list contained one item (`436734`); the provider appended exactly
  that item and made no rotor call.

When the recommended window is empty, `get_rotor_station_tracks()` starts or
reuses a station-scoped rotor session in the linked `yandex_music` provider.
That session is not the Ynison wave session: it returns a different sequence,
can repeat tracks already in the queue, and its cursor is advanced from the last
queued item rather than from the track that was actually consumed. Deduplication
and a one-track append limit stop visible batches and duplicate ids, but they
cannot make the sequence match the native session.

## Solution Summary

Add a session-aware wave continuation path and feedback, without moving
Yandex HTTP policy into this provider:

1. Add two public methods to the linked `yandex_music` provider:
   `get_rotor_session_tracks(session_id, current_track_id)` and
   `send_rotor_session_feedback(session_id, event_type, ...)`. They call the
   existing `rotor_session_tracks` / `rotor_session_feedback` client methods;
   they do not create a new session and do not mutate the linked provider's
   private `_wave_states`.
2. In this provider, prefer in order:
   - unseen items from `recommended_playable_list`;
   - a buffered batch returned earlier by the Ynison wave session;
   - a session-aware fetch using
     `player_queue.queue.wave_queue.entity_options.wave_entity_optional.session_id`
     and the currently playing track id;
   - the existing station-scoped rotor fallback, deduplicated and limited to
     one appended item.
3. Buffer a session batch and append **one** item at a time (two when the
   current item is the last), so the app sees gradual queue growth rather than
   a five-track batch.
4. Report `trackStarted` when this device starts a wave track and
   `trackFinished` / `skip` when it ends, is skipped, or the source is released.
   Feedback is best-effort, serialized, deduplicated per play occurrence
   (`session_id`, `track_id`, `batch_id`, `event_type`), and never blocks
   playback. A track repeated later in the same wave gets a new occurrence.
5. Feature-detect the new linked-provider methods; with an older
   `yandex_music` provider, fall back to the current recommended/station logic
   without raising.

## Assumptions Re-checked Before Writing This Spec

| Assumption | Check | Result |
|---|---|---|
| The wave session id is present on real Ynison queues | Diagnostic `WAVE-DIAG` state at 14:13, 14:19, 14:24, 14:51 | Present, e.g. `wave_session=Uwih-S0jwMHTTjoXkjN-rNzT`; nested path is `player_queue.queue.wave_queue.entity_options.wave_entity_optional.session_id` |
| `recommended_playable_list` is a continuous source | Live logs | No. It can be 5, 1 or 0; it is a bounded hint, not a cursor |
| The linked provider already exposes session-aware methods | `ma-provider-yandex-music/provider/provider.py:1465`, `provider/api_client.py:411`, `:434` | No. Client methods exist; only station-scoped `get_rotor_station_tracks()` is public |
| `get_rotor_station_tracks()` uses the Ynison session | `_fetch_rotor_session_batch()` | No. It reads/creates `_wave_states[station_id]` and calls `rotor_session_new()` when no session exists |
| The Ynison path sends rotor feedback | Grep of `provider/` | No. The linked provider only feeds its own `on_stream_started`/`on_streamed` flows |
| The reference LMS plugin uses session endpoints | `experiment-ynison-rewrite-grpc-ws` branch: `Plugin.pm`, `API/Async.pm` | Yes: `/rotor/session/{id}/tracks` with `{queue:[current_track_id]}` and `/feedback` with `batchId` |
| The cursor is the last queued item | LMS uses the last `playable_list` item; linked client doc says "track just consumed"; linked provider's own code uses `wave.last_track_id` (often the first track of the previous batch) | Ambiguous. This spec uses the **currently playing track id** and validates the alternative in the manual test |
| Batch ids are available for feedback | Ynison `Playable.track_info.batch_id_optional`; `radio_items()` already attaches it | Appended rotor items have it; native/recommended items may omit it — feedback falls back to the latest known batch id |
| The Ynison state frame carries the full wave metadata | `player_queue` is replaced wholesale in `YnisonClient._apply_player_state()` | Yes; nested `queue` is preserved in the deep-copied player state |

The earlier idea of simply passing `wave_session_id` as the first argument of
`get_rotor_station_tracks()` is rejected: that argument is a station id, which is
why 4.6.1 reverted it. A dedicated method keeps the two concepts separate.

## Acceptance Criteria

1. A RADIO queue with unseen `recommended_playable_list` items appends exactly
   one item from that list and performs no rotor HTTP call.
2. With an empty recommended list and a non-empty wave session id, the provider
   calls `get_rotor_session_tracks(session_id, current_track_id)`, appends at
   most one unseen item, and does not create or reuse a station-scoped session.
3. Session tracks that are already in `playable_list` are discarded; when the
   whole batch is duplicate, at most one additional fetch is attempted and the
   result is logged, without a loop.
4. A foreign peer replacing the queue, a reconnect, a changed wave session id,
   or an active-device change invalidates the buffered batch and the feedback
   context; stale results are not appended.
5. `trackStarted` is sent once per play occurrence when this device starts a
   wave track; `trackFinished` (natural end) or `skip` (manual next/stop/source
   release) is sent once with the played seconds and the known batch id;
   a track repeated later in the session is reported again. Feedback failures
   are logged and never interrupt playback.
6. An expired or terminated rotor session falls back once to the recommended
   list, then to the deduplicated station fallback; the failure does not cause a
   reconnect loop.
7. With an older linked provider that lacks the new methods, the provider uses
   the current recommended/station path and does not raise.
8. No duplicate `playable_id` is appended; the 200-item window, index shift and
   shuffle permutation continue to be handled by the existing queue helpers.
9. Existing playback, seek/echo, activation and AudioSource tests remain green;
   new tests cover recommended, session, expiry, feedback and fallback paths.
10. No serialized API model, API command, manifest requirement or stored config
    changes, so no `API_SCHEMA_VERSION` bump and no migration are needed.

## Sequence Diagram

```mermaid
sequenceDiagram
    participant Y as Ynison state
    participant P as YandexYnisonProvider
    participant W as WaveSessionState
    participant M as linked yandex_music
    participant R as Rotor session API

    Y->>P: player_queue (wave_session, recommended, playable_list)
    P->>P: current track, queue generation, dedup ids
    alt recommended has an unseen item
        P->>Y: publish playable_list + one recommended item
    else buffer has a track
        P->>Y: publish playable_list + one buffered item
    else wave_session present
        P->>M: get_rotor_session_tracks(session_id, current_track_id)
        M->>R: POST /rotor/session/{id}/tracks {queue:[current]}
        R-->>M: tracks + batchId + ended
        M-->>P: tracks + batchId + ended
        P->>W: replace buffer (generation-bound)
        P->>Y: publish playable_list + one unseen buffered item
    else no session or expired
        P->>M: get_rotor_station_tracks(station, queue)
        Note over P: deduplicate and keep one item
        M-->>P: one unseen track
        P->>Y: publish playable_list + one item
    end
    Note over P,M: On track start/end/skip, queue feedback on the serialized worker
    P->>M: send_rotor_session_feedback(session, trackStarted/trackFinished/skip)
    M->>R: POST /rotor/session/{id}/feedback
```

## Data Model

All state is in memory and per provider instance; nothing is persisted and no
config entry changes. The pending buffer is capped at 20 tracks and the
feedback dedup set is cleared when the session or queue generation changes,
so neither grows with the lifetime of the provider.

```python
@dataclass(frozen=True)
class WaveTrackContext:
    session_id: str
    track_id: str
    batch_id: str | None
    # queue index at stream start; distinguishes a replay of the same track
    occurrence: int
    # queue generation this context belongs to
    generation: int

@dataclass
class WaveSessionState:
    session_id: str
    generation: int
    # native session tracks fetched ahead, but not yet published, maxlen 20
    pending: deque[dict[str, Any]]
    pending_batch_id: str | None
    # feedback dedup per play occurrence; cleared whenever the session or
    # queue generation changes. batch_id may be None for native items, in
    # which case the occurrence index substitutes for it.
    sent_events: set[tuple[str, str, str | int, str]]
    # latest batch seen for tracks whose item carries no batch id
    latest_batch_id: str | None
```

Linked provider public surface (additive, backward compatible):

```python
async def get_rotor_session_tracks(
    self, session_id: str, current_track_id: str
) -> tuple[list[Any], str | None, bool]:
    """Return (tracks, batch_id, ended) for an existing session."""

async def send_rotor_session_feedback(
    self,
    session_id: str,
    event_type: str,
    *,
    track_id: str | None = None,
    batch_id: str | None = None,
    total_played_seconds: int | None = None,
) -> bool:
    """Send one rotor session feedback event."""
```

The Ynison `YandexMusicProviderLike` protocol grows the same methods. The
provider feature-detects them with `getattr` so an older linked provider keeps
working.

Feedback is produced from a single bounded `asyncio.Queue` drained by one
worker task owned by the provider (`_spawn`); the queue drops oldest events when
full. This keeps state callbacks non-blocking, preserves event order and avoids
a task per track.

## Music Assistant Architecture and Review Constraints

### Implementation shape

- `provider/queue_model.py`: pure wave-session extraction, dedup, buffer and
  event-selection decisions (the module already owns pure queue semantics).
- `provider/provider.py`: orchestration only — one prefetch task, one serialized
  feedback worker, queue publication through the existing `publish_items`.
- `provider/ynison_client.py`: transport/state only; no rotor-session or radio
  policy. Do not grow the client into a second queue engine.
- linked `yandex_music` provider: public methods on the provider, HTTP calls in
  its existing API client. It must not import Ynison or know about Ynison
  queues.
- No new config entry: this is required for correct wave playback, not an
  optional expensive feature. No new runtime dependency.


These are not optional for the implementation PR:

| Constraint | How this spec complies |
|---|---|
| Providers are isolated; never reach into another provider or its private state (server#2502, #4576) | Ynison calls two new public methods on the linked provider; it never touches `_wave_states`, `client`, or its throttler |
| A provider never mutates queue/player/controller state directly (server#2283, #2142) | Queue edits stay in the existing `publish_items` / `replace_items` path; playback stays in the AudioSource callbacks |
| Event-driven, no polling or sleep loops (server#2810) | Prefetch is triggered by Ynison state frames and playback events only; no timer polls the session |
| The single event loop must not block; blocking work goes to a thread | Session HTTP runs in a spawned task; feedback is queued to one worker; neither is awaited in a state callback |
| Read large async listings with `collect_cooperatively` and suspend every round (upstream AGENTS Event loop) | The feature iterates at most one session batch (typically 5–10 tracks); no full-catalogue walk, no N+1 |
| Keep every background task tracked and cancelled on unload (server#3492, #4879) | Feedback worker, session fetch and prefetch use `_spawn`; `unload` cancels and awaits them; teardown is in `finally` |
| Throttle the service API and reuse the linked provider's throttler/cache; no per-item calls (server#2501, #3171, #3640) | One session call per prefetch, never one per queue item; the linked provider's `_call_rotor_session` handles rate limits; session tracks are not cached |
| Typed MA exceptions, specific catches, no silent `None` failures (server#1982, #3096, #1214) | Session errors become typed/logged empty results; feedback returns a logged bool; no broad catch |
| `%s` logging, no credentials, Sphinx docstrings, private methods last | Followed by the new methods and tests; `pre-commit run --all-files` is the gate |
| No new serialized models/API commands; no `API_SCHEMA_VERSION` bump (cross-repo instructions) | Provider-to-provider Python methods only; nothing is serialized to clients |
| No stored data changes, so no migration (AGENTS migrations) | Buffer/dedup state is in memory, keyed by queue generation; nothing is written to settings or the DB |
| Pin requirements exactly; no new runtime dependency (AGENTS `MA006`) | No dependency changes; the linked provider already owns `yandex-music-api` |
| TDD: red/green, real behaviour, fixtures over mock graphs | New pure helpers get failing tests first; provider tests use a fake linked provider; a recorded wave-queue fixture is used where possible |
| One provider-specific PR; upstream boundary rules | Two narrowly scoped provider PRs (linked provider API, then Ynison integration); no direct `music-assistant/*` edits; upstream PR bodies follow the upstream template |
| Usage policy: no audio URL exposure, no download/export, no DRM bypass | Only queue metadata, session ids, batch ids and feedback are exchanged; audio still flows through the linked provider's existing stream path |

## Test Plan

### Linked provider (`ma-provider-yandex-music`)

1. `get_rotor_session_tracks()` calls `client.rotor_session_tracks()` with the
   supplied session id and current track id and returns
   `(tracks, batch_id, ended)`; it does not call `rotor_session_new()` and does
   not mutate `_wave_states`.
2. `RotorSessionExpiredError` / `RotorSessionTerminatedError` return an empty
   result with `ended=True` and a log line, without raising into Ynison.
3. `send_rotor_session_feedback()` forwards the event, track id, batch id and
   played seconds; a failed POST returns `False` and is logged.
4. An unknown session id does not raise out of the provider boundary.

### Ynison provider

1. **Recommended priority**: queue with an unseen recommended item → one item,
   no session call.
2. **Session priority**: empty recommended, session id present, fake
   `get_rotor_session_tracks()` returns three unseen tracks → exactly one is
   appended; the other two are buffered; a second prefetch appends the next one
   without another HTTP call.
3. **Dedup**: session batch contains an item already in `playable_list` → it is
   skipped; if all are duplicates, one retry is bounded and logged.
4. **Expiry**: session method returns `ended=True` → recommended/station
   fallback runs once; queue advances without a reconnect.
5. **Generation invalidation**: peer queue replacement / reconnect / session id
   change while the fetch is in flight → the stale batch is discarded.
6. **Feedback**: start emits `trackStarted`; natural end emits
   `trackFinished` with duration; manual next/stop emits `skip` with elapsed
   seconds; repeated frames do not duplicate an event; a later replay of the
   same track emits a new occurrence; failures do not stop playback.
7. **Older provider**: linked provider without the new methods → current
   recommended/station path, no exception.
8. **Regression**: existing `588` tests, including status echo, activation,
   seek, shuffle and 200-item window tests, stay green.

### Manual / live

1. Start a My Wave on the phone, then select the MA device.
2. With debug logs, record `wave_session`, `recommended_len`, chosen source,
   appended ids, batch ids and feedback calls for 10–15 tracks.
3. Compare every appended id with the native phone queue; verify no duplicates
   and no visible multi-track batches.
4. Test a session expiry (restart the app / wait out the session), a peer queue
   replacement, a manual next, a natural end and a source release.
5. Run with an older linked provider build to confirm the fallback path.

## Risks and Open Questions

- **Cursor semantics**: the client doc says "track just consumed", LMS passes
  the last queue item, and the linked provider's own code uses
  `wave.last_track_id`. The spec starts with the current playing track and
  deduplicates; the manual test must confirm whether the server returns the
  next tracks or repeats the queued ones. If it repeats, the alternative is the
  last buffered/queued track, behind the same public method.
- **Feedback necessity and duplication**: the native session already has
  `radioStarted` from the phone. Start with per-track events only; add
  `radioStarted` only if a new session is created, and never duplicate an event.
- **Batch ids on native items**: recommended/native playables may omit
  `track_info.batch_id_optional`; feedback then uses the latest known batch id,
  or omits the field.
- **Cross-repo release order**: the Ynison PR must ship after the linked
  provider methods exist, or use the feature-detected fallback. The linked
  provider change is additive.
- **Upstream review**: adding two public methods to the `yandex_music` provider
  needs its own PR and tests; the Ynison PR must not import the linked
  provider's client or reach into its wave state.
- **Recommended-list refill**: the recommended window may remain empty; the
  session path is expected to become the reliable continuation, not a second
  hint.

## Out of Scope

- gRPC transport or a new protocol transport.
- Multi-device session convergence, heartbeats or stage reclaim.
- Stored config or database migrations.
- Rewriting the queue window/shuffle model; existing helpers stay authoritative.
- Audio download/export, stream URL exposure or DRM changes.

## References

- Ynison proto: `PlayerQueue.Queue.WaveQueue` (`recommended_playable_list`,
  `live_playable_index`, `entity_options.wave_entity_optional.session_id`) and
  `Playable.track_info.batch_id_optional` — from the removed gRPC bindings at
  `75caa8348^:provider/ynison_proto/queue_pb2.pyi`,
  `playable_pb2.pyi`.
- Ynison provider: `provider/provider.py` `_maybe_prefetch`,
  `_replenish_radio_queue`, `_complete_radio_navigation`;
  `provider/queue_model.py` `recommended_playable_items`, `radio_items`;
  `provider/ynison_client.py` `_parse_state`, `queue_snapshot`.
- Linked provider: `ma-provider-yandex-music/provider/provider.py:1465`
  (`get_rotor_station_tracks`), `provider/api_client.py:411`
  (`rotor_session_tracks`), `:434` (`rotor_session_feedback`),
  `provider/provider.py:2555` (`_fetch_rotor_session_batch`).
- Reference implementation: YandexMusicLMS `experiment-ynison-rewrite-grpc-ws`
  branch, `Plugin.pm` (`_ynison_maybe_replenish_radio`, `_handleRotorFeedback`)
  and `API/Async.pm` (`rotor_session_tracks`, `rotor_session_feedback`).
- Upstream rules: `AGENTS.md` (provider isolation, event loop, task ownership,
  migrations), `.github/instructions/music-assistant-standards.instructions.md`
  (review precedents cited above), `.github/instructions/music-assistant-cross-repo.instructions.md`,
  `.claude/skills/ma-upstream-standards/references/controllers/players.md` and
  `streams.md` (AudioSource and live-source contracts).
