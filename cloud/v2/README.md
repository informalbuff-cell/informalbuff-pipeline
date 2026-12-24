# InformalBuff 2.0 — production implementation (publishing disabled by default)

InformalBuff 2.0 is the cloud-only English news production and publishing upgrade.
It reuses the main FreeNewsAPI client (`cloud/make_reel.py`) and rule-based
selection/filters (`cloud/make_top10.py`), while all new code lives under
`cloud/v2/`. The legacy Telugu pipeline is untouched.

Everything new is **private/QA only** until the owner approves a release:
- No schedule is active; no Buffer, YouTube or Telegram post is made by this code.
- `INFORMALBUFF_PUBLISHING_ENABLED` defaults to unset/false and `publish.py` is dry-run unless explicitly live.
- Existing `reels-cloud.yml` on `main` remains the live Telegram path; it was not modified.
- No credentials are printed, logged, committed, or placed in artifacts.

## What this build does

**Editorial / footage-first short (Top 10)**
- `live_news.py` fetches a fresh 48h candidate pool (world, politics, business,
  science, health, environment, technology), deduplicates and ranks it, verifies
  each selected article URL/title/incipit, and builds a new factual hook and
  narration from the fetched text only. No fixture headlines remain in the live path.
- `media_resolver.py` looks for **commercially reusable** real photos on Openverse
  and Wikimedia Commons (CC0, PDM, CC BY, CC BY-SA only; no NC/ND). Only scene-appropriate generic
  photos are admitted (weather/flood, ATM/data-breach, smart TV, smartphone,
  space, science, semiconductor, oil tanker, protest, culture, console); politics,
  court, person and abstract stories use original maps/illustrations to avoid
  unrelated or misleading stock photos. Each photo records source URL, creator,
  licence, attribution and retrieval date in `rights-ledger.json`; on-screen it is
  labelled as an illustrative rights-cleared photo, not event footage.
- `audio_live.py` + `audio_long.py` use Kokoro `af_heart` at natural `0.86` pace
  with no max-duration speed forcing and an original code-generated score.
  Original `af_heart` model files require the approved SHA-256 checks.
- `render_live.py` draws 1080x1920 30 fps H.264/AAC scenes with corrected,
  sourced fact callouts only when the figure literally appears in the story text,
  Natural Earth maps, readable captions, and a fail-closed QA report.
- `render_long.py` renders a 1920x1080 30 fps **5–8 minute** evening documentary
  briefing with additional literal context sentences from verified stories.

**Publishing architecture**
- `publishing/buffer_live.py`: real official Buffer GraphQL + tus upload client
  for Instagram Reels, Facebook Reels and YouTube Shorts; read-only `--check`
  (`v2-buffer-check.yml`) lists organizations, channels, scopes and allowed
  actions without uploading or posting or printing the token.
- `publishing/youtube_oauth.py`: separate official YouTube Data API v3 OAuth
  upload route for 16:9 long-form. Reads only `YT_CLIENT_ID`,
  `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`; defaults to disabled/private upload.
- `schedule.py`: IST slot keys (07:00 / 19:00 IST → UTC), slot+platform
  idempotency keys, atomic receipt store; uncertain outcomes are held, not retried.
- `publish.py`: consolidated plan/orchestrator. Morning: short → Instagram,
  Facebook, YouTube Shorts. Evening: short → Instagram, Facebook; long 16:9 →
  YouTube via OAuth. Telegram remains on the existing production workflow.
- `config/publishing.example.json`: disabled-by-default configuration example.
- `v2-publish.yml` is a manual stub that always prints the dry-run guard; live
  release remains an explicit owner decision.

**GitHub workflows**
- `v2-ci.yml`: unit tests, compile check and dry-run publishing contract on
  every PR/push to `main`.
- `v2-production-qa.yml`: manual dispatch (or branch QA request) that renders and
  gates morning/evening QA with all publishing disabled and uploads a private 1-day artifact.
- `v2-buffer-check.yml`: workflow_dispatch, read-only Buffer account/channel check.

See `PRODUCTION.md` for the full operating/rollout guide, rights policy, QA
thresholds, rollback, and the current integration status.

## Local commands

```bash
# Short live render (QA only)
FREENEWSAPI_KEY=... KOKORO_MODEL_DIR=/path/to/kokoro-models \
  python cloud/v2/run_live.py --out out/live

# Evening long-form from a completed live run
KOKORO_MODEL_DIR=/path/to/kokoro-models \
  python cloud/v2/run_long.py --from-live out/live --out out/long

# Publishing dry-run (no network writes)
INFORMALBUFF_PUBLISHING_ENABLED=false \
  python cloud/v2/publish.py --edition evening \
  --short out/live/InformalBuff-Top10-v2-live-test.mp4 \
  --long out/long/InformalBuff-Longform-v2-evening-qa.mp4

# Tests
python -m pytest -q cloud/v2/tests
```

## Rollback

The merge commit is tagged `informalbuff-v2-rollback-before` (created before the
PR merge) and the feature branch remains available. `reels-cloud.yml`, its
schedule, secrets and Telegram deliveries are unchanged. To roll back, revert
the merge commit or redeploy the tag; no production schedule is enabled by
default in this tree.
