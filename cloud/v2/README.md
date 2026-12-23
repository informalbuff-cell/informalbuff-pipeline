# InformalBuff 2.0 — isolated cloud-only staging

This directory is **staging only**. It does not modify `main`, the existing
`reels-cloud.yml` workflow, schedules, secrets, Telegram, or any publishing path.
All outputs are private dry-run fixtures.

## Phase 0 — Buffer credential verification

Required: `BUFFER_API_KEY` repository secret + owner-provided `BUFFER_ORGANIZATION_ID`.
The isolated workflow `.github/workflows/v2-phase0-buffer.yml` runs **exactly one**
read-only GraphQL POST to `https://api.buffer.com` and prints only status, channel
count, channel types and expected-match booleans. It has no retries, no upload,
no mutation and no schedule.

To run: Actions → `v2-phase0-buffer` → Run workflow → enter organization ID.
Expected channels: Instagram business `informal.buff`, Facebook Page
`Informal Buff`, YouTube `Informal Buff`.

## Phase 1 — dry-run render

Workflow: `.github/workflows/v2-dryrun.yml` (workflow_dispatch only; no schedule).

It:
1. installs pinned `kokoro-onnx==0.6.1` + `onnxruntime==1.32.0`;
2. fetches the pinned Kokoro v1.0 int8 model from release `model-files-v1.1` and
   fails closed on SHA-256 mismatch:
   - `kokoro-v1.0.int8.onnx` = `ae315a79...` (v1.1, ~109 MB)
   - `voices-v1.0.bin` = `bca610b8...`
3. uses the approved Top 10 fixture (`fixtures/top10/briefing.json`) and the
   approved renderer scripts (`approved/render_full.py`, `render_briefing.py`);
4. downloads only the four approved NASA/Wikimedia archive URLs;
5. renders 1080x1920 30 fps H.264/AAC, original 112 BPM tonal score, Kokoro
   `af_heart`, checked out to ~-16 LUFS / true peak <= -1.5 dBFS;
6. writes cover, captions, metadata, rights ledger, render QA;
7. uploads a one-day artifact but **never publishes or calls Buffer**.

Local command (after installing requirements and downloading model):

```bash
KOKORO_MODEL_DIR=/path/to/kokoro-models python cloud/v2/run_dryrun.py --out out/v2
```

The approved model hash source is `references/english-model-sha256.txt`; the
model is not committed. The fixture media is re-fetched from the approved
official URLs; exact excerpt hashes are recorded in `rights-ledger.json`, because
re-encoding does not guarantee bit-identical archive excerpts.

## Live-news private test (2026-12-23)

Workflow `.github/workflows/v2-live-test.yml` runs only on the isolated
`feat/informalbuff-2.0` branch (and manual dispatch); no schedule, no publish,
no Buffer or Telegram calls. It reuses the main FreeNewsAPI client
(`cloud/make_reel.py`) and rule-based filters/scoring (`cloud/make_top10.py`),
then:

1. fetches a fresh candidate pool (48h window) across world, politics, business,
   science, health, environment and technology;
2. deduplicates, ranks, and admits only stories whose source article page
   returns HTTP 200 and matches the headline/incipit tokens;
3. writes `live-brief.json` with 10 distinct stories, a new factual hook and
   narration derived only from the selected headlines/incipits — no demo
   headlines, hook or story order;
4. uses **only original code-generated graphics** (no publisher thumbnails or
   footage) with source URL/date/licence/attribution in `rights-ledger.json`;
5. renders Kokoro `af_heart` at `speed=0.86` with **natural pacing (no max-duration
   atempo forcing)**; scripts are shortened to complete headline clauses and the
   expected total is ~60–68 s inside the 50–72 s gate;
6. draws full-width story-specific scenes: Natural Earth public-domain animated
   maps where countries are identified, original code illustrations otherwise,
   and only figures literally present in the fetched title/incipit as validated
   fact callouts;
7. gates success on full decode, duration, resolution, FPS, codecs, loudness,
   true peak/clipping, voice-to-music balance, natural voice pacing, 12 captions,
   10 verified sources, rights validation, scene diversity, map licence, verified
   facts and 1080x1920 thumbnail — a failed gate exits non-zero.

Local command:

```bash
FREENEWSAPI_KEY=... KOKORO_MODEL_DIR=/path/to/kokoro-models \
  python cloud/v2/run_live.py --out out/live
```

## Phase 2 — publishing adapters (disabled)

`publishing/plan.py` and `publishing/buffer_adapter.py` are pure/mock only:
- morning/evening Top 10 → Instagram, Facebook, Telegram;
- YouTube gets the strongest edition only (Free plan: 1 Short per 24h);
- single asset upload, reused across channel posts; per-channel independent
  failures; idempotency keys; queue <=10/channel; 150/15min, 600/day, 3000/30d
  shared limits documented. No live client, no token reading, no network.

## Phase 3 — analytics preparation

`analytics/schema.sql` defines durable v2 state (editions, assets, publish
receipts, metric snapshots). `analytics/fixtures/metrics-fixture.json` is mock
only; `analytics/report.py` normalizes engagement by age and flags missing/stale.
No Buffer Insights call has been made.

## Rollback

Delete the branch `feat/informalbuff-2.0`; no live files, workflows, secrets or
schedules were touched. The live `main` workflow remains as-is.
