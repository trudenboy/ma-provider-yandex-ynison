# Reverse-sync: upstream PR #8858

## Provenance

- Upstream change: https://github.com/music-assistant/server/pull/8858
- Provider pull request: trudenboy/ma-provider-yandex-ynison#290
- Compatible Music Assistant baseline: `4651281c23ba7632a4b927e717433cb00d705cce`
  (the #8855 merge, which includes #8858)

## Problem

Upstream #8858 moved live audio source sessions into the players controller's
own session store and replaced the player-controller helpers. The provider still
calls `get_audio_source_session`, `refresh_source` and `update_source_options`,
which no longer exist on the current Music Assistant dev line. Source teardown,
capability refresh and source-option publishing would fail against that line.

## Contract

- Reading the owning source session goes through
  `mass.players.audio_sources.get(...)`.
- Refreshing the published source goes through
  `mass.players.audio_sources.refresh(...)`.
- Publishing repeat/shuffle options goes through
  `mass.players.audio_sources.update_options(...)`.
- Playback, queue and protocol behaviour do not change; only the controller
  surface the provider calls moves.
- `uv.lock` moves to a Music Assistant dev commit that contains #8858 so the
  frozen local environment matches the CI checkout.

## Verification

- `tests/test_provider.py` uses the new controller surface; the behavioural
  assertions are unchanged.
- `uv run pytest`, `uv run mypy` and `pre-commit run --all-files` pass against
  the refreshed lock.
- At the #8855 merge commit, `provider/provider.py` and the upstream copy are
  identical.
