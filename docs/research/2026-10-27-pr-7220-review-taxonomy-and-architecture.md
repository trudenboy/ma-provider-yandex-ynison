# PR #7220 review findings: taxonomy and architectural remedies

Date: 2026-10-27. Scope: every review thread on music-assistant/server#7220
(v4.4.1 → v4.4.5), checked against Music Assistant's documented standards
(`AGENTS.md`, `.github/copilot-instructions.md`, the mined review precedents in
`.github/instructions/music-assistant-standards.instructions.md`, `models/plugin.py`,
the player-queues README and `spotify_connect` as the closest sibling plugin).

## 1. Inventory

Copilot opened 13 threads in five rounds; 11 are fixed, 2 are open. The
maintainer bot (Bot-MArley) requested no changes in any round.

| # | Round | Sev. | Finding | Type | Introduced by | Status |
|---|-------|------|---------|------|---------------|--------|
| 1 | v4.4.1 | CRIT | Pause/play publish the stale server sample | C position | 4.4.0 status dedup | fixed 4.4.2 |
| 2 | v4.4.1 | CRIT | Peer seek to the last known position taken for a relay | D status identity | 4.4.0 relay flag | fixed 4.4.2 |
| 3 | v4.4.1 | CRIT | Frame without status clears the relay flag, stale seek | D status identity | 4.4.0 relay flag | fixed 4.4.2 |
| 4 | v4.4.2 | CRIT | Completion published against a peer queue after reconnect | A queue lineage | 4.4.0 strict wait | fixed 4.4.3 |
| 5 | v4.4.2 | CRIT | Go-away does not defer an already sleeping reconnect | E retry timing | 4.4.0 policy | fixed 4.4.3 |
| 6 | v4.4.3 | CRIT | Superseded completion stops the replacement queue | F outcome typing | fix #4 | fixed 4.4.4 |
| 7 | v4.4.3 | CRIT | Trim shifts the cursor before the echo | B cursor | 4.4.0 window trim | fixed 4.4.4 |
| 8 | v4.4.3 | PROB | Relay resets the extrapolation anchor | D status identity | 4.4.0 dedup | fixed 4.4.4 |
| 9 | v4.4.4 | CRIT | Trim echo during the send outruns the shift | B cursor | fix #7 | fixed 4.4.5 |
| 10 | v4.4.4 | CRIT | Pending restart: old track's position used for the new one | C position | fix #1 | fixed 4.4.5 |
| 11 | v4.4.4 | CRIT | Own RADIO append supersedes completion, track replays | A queue lineage | fix #4 | fixed 4.4.5 |
| 12 | v4.4.5 | CRIT | Trim during completion makes `old_index` stale; finished track replays | B cursor | fixes #7/#9 | **open** |
| 13 | v4.4.5 | CRIT | Local repeat/shuffle edit re-authors a peer queue and passes the guard | A queue lineage | fix #11 | **open** |

Six of the thirteen findings (6, 9, 10, 11, 12, 13) are regressions of an earlier
fix in this same PR. Every fix added one more shadow value or heuristic
(`pending_index_shift`, `superseded`, own-author rebase), and the next round found
its edge case. Rounds 3–5 were one area patched point by point: that is the signal
to change the structure instead of adding a sixth patch.

## 2. Types and root causes

**A. Queue lineage (4, 11, 13).** Whether a queue is "the same playback" is
inferred by comparing snapshots plus an authorship heuristic: our device id and
the same current playable id. There is no explicit revision. An option edit
re-authors whatever queue is current, so authorship cannot prove lineage (#13).
The client already has the right signal: `_queue_epoch` increments on every
foreign queue adoption and on reconnect. But the baseline does not carry it.

**B. Playing-item cursor (7, 9, 12).** The provider keeps its own
`(track_id, index)` copy in `PlaybackSession` and patches it by hand for our own
window trims, which depends on the order of send and echo. The client is the
only component that knows the trim (inside `replace_items`) and the
confirmation (echo of our version), yet the provider does the bookkeeping.
`_wait_for_track_change` compares against a pre-completion index, so it cannot
tell a trim from navigation (#12).

**C. Position (1, 10).** "Where is playback" is computed from four sources
(server sample, dedup anchor, streamed bytes, pending restart), and callers pick
one. Each call site that picked the wrong one became a finding.

**D. Status identity (2, 3, 8).** Relay classification and the dedup baseline
live in an untyped 5-tuple plus a flag on `YnisonState`. Its semantics
(version-carrying, own send vs server sample, anchor time) are implicit.

**E. Retry timing (5).** Fixed at the owner (`ReconnectPolicy.go_away_pending`).
No further action.

**F. Outcome typing (6).** Navigation results are bare `Literal` strings.
"Could not send" and "someone else changed playback" were the same value
(`failed`), and the stream loop treated both as queue end.

In the type-system sense, every class except E maps to a missing type. The queue
and status are `dict[str, Any]` (52 occurrences in client, provider and queue
model), the baseline is a tuple, and outcomes are strings. Invariants that a type
would carry (revision, occurrence, origin of a status) are re-derived ad hoc at
each call site.

## 3. Applicable Music Assistant rules

- Fix the root cause in the component that owns the state, not by workarounds
  (MUST; server#2997, server#2341). One record per unit replaces parallel
  copies (player-queues README, "State and Persistence").
- Stay event-driven; add the missing event instead of polling (MUST; server#2810).
  Prefer the wait helpers to hand-rolled sleeps (server#3020, server#2758).
- Parsers are synchronous and IO-free (MUST; server#2472).
- Small single-purpose PRs (MUST; server#2911). Prefer the simplest solution
  (server#2868, server#4919) and no abstraction with a single consumer
  (server#3386).
- Typed MA errors raised with `from err` (MUST; server#1982).
- Sibling pattern (`spotify_connect`): `@dataclass(slots=True)` state per unit,
  `StrEnum` with `UNKNOWN` fallback, and a backend that emits normalized events
  awaited in order. Echo bookkeeping is recorded before the send and restored if
  the send fails.

No upstream helper exists for remote-queue reconciliation, so this stays
provider-local. That matches the rule that a plugin owns its own domain state
and does not reach into MA's queue controller.

## 4. Proposed architecture

Each item names the findings it closes and the rule it follows.

### P1. Queue revision owned by the client (closes 13; hardens 4, 11)

Add the epoch to `NavigationBaseline` (`generation: int`). Make
`is_current_playback` / the `advance_queue` guard: *same generation* **and**
*same current occurrence*. Drop `_keeps_navigation_target`'s authorship test.
A peer replacement always bumps the generation (`_reset_pending_queue`), and our
own appends, trims and option edits never do. Lineage is therefore explicit, and
a later local option edit cannot launder a peer queue. This is the smallest fix
for #13, and it deletes code. Rules: root cause at the owner; prefer simplest.

### P2. Navigation returns its target; wait for that event (closes 12)

`advance_queue` already computes the target in `plan_navigation`. Return it as a
typed result (`NavigationResult(outcome, target_index, generation)`), and have
the client signal when a state frame confirms it: an `asyncio.Event` keyed by
our sent queue version, or a peer generation change. The stream loop waits for
"target confirmed or superseded" instead of polling `_wait_for_track_change`
against a pre-completion index. Rules: event-driven, no polling; wait helpers
over sleeps.

### P3. The client owns the playing-item cursor (removes the B class)

Move trim bookkeeping into the client, which performs the trim and sees the echo
of its version. Expose `current_item()` as an occurrence (`generation`, `index`,
`playable_id`) already translated through our own pending edits. The provider
compares occurrences, and `PlaybackSession.pending_index_shift` and
`follow_window_trim` disappear. Rule: one owner per piece of state; the
spotify_connect backend/provider split.

### P4. One position function (C class)

`PlaybackSession.position_ms(server_estimate)`: a pending restart wins, then the
streamed position for the current occurrence, then the client's extrapolated
server estimate. `_on_play`, `_on_pause`, metadata and heartbeats all call it;
no call site chooses a source. Rule: one record per unit.

### P5. Typed small models (D, F classes; no behaviour change)

- `StatusBaseline`: `@dataclass(frozen=True, slots=True)` with `progress_ms`,
  `duration_ms`, `paused`, `anchor`, `version`, `origin` (own or server), and
  methods `extrapolate(now)` and `is_relay(status)`. It replaces the 5-tuple.
- `NavigationOutcome(StrEnum)`: CHANGE, RESTART, STOP, RADIO, SUPERSEDED,
  FAILED. It replaces the `Literal` strings across client and provider.

This follows the spotify_connect modeling. It is internal provider state, so no
`music-assistant/models` change and no `API_SCHEMA_VERSION` bump.

### P6. Typed wire models (optional, not recommended now)

Parse `player_queue`/`status` into frozen dataclasses at ingestion (synchronous,
IO-free) and keep `dict` only at the wire edge. This would remove most
`dict[str, Any]`, but it touches every module, and the rules against large PRs
and overengineering argue against it while the protocol is unverified live.
Revisit after live verification.

## 5. Delivery plan (small single-purpose PRs)

1. **fix: queue lineage by generation and confirmed navigation targets.** P1 + P2;
   closes open threads 12 and 13, with a regression test for each, plus the
   option-edit and trim-during-completion cases.
2. **refactor: typed status baseline and navigation outcome.** P5; mechanical,
   no behaviour change.
3. **refactor: client-owned playing-item cursor and single position source.**
   P3 + P4; deletes `pending_index_shift`, `follow_window_trim` and the cursor
   bookkeeping in `_update_queue_list`.
4. P6 only after live verification, if still wanted.

PR 1 is required to clear the open `[CRITICAL]` threads. PRs 2 and 3 remove the
classes of state that produced six regressions, so the next review round has no
heuristic left to probe.
