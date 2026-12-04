# InformalBuff pipeline

Automated news publishing for [informalbuff.vercel.app](https://informalbuff.vercel.app). The public website and article database stay in the cloud; scheduled collection, article writing and the social worker run through GitHub Actions. This pipeline uses its existing Remotion renderer—no Postiz or OpenMontage.

The existing Mac launchd job `ai.informalbuff.pipeline` invokes `mac/runner.sh` every 3,600 seconds for website collection and local Gemma writing. GitHub Actions remains the sole owner of social editions. Its hourly collection remains active, but cloud article writes require the repository variable `CLOUD_WRITER_ENABLED=true`. Enable it only after verifying a working cloud model and pausing the local writer; the two must not compete for candidates. A configured schedule is not proof of a successful scheduled write. The public site and article data remain on Vercel/Neon, with article images on Cloudinary.

## How it works

```
RSS / editorial queue
        │
        ▼
  article record (Neon, via the site's admin API)
        │
        ├── copy.js      → per-platform text (Telegram, X, FB, IG, YouTube)
        ├── cards.js     → Cloudinary transformation URLs (1200×630, 1080×1350, 1080×1920)
        └── platforms/*  → one module per network, each guarded by its own secrets
```

Local scripts default to **dry run**. The scheduled workflow explicitly runs live at the four edition windows; ordinary manual dispatches are dry-run. Only the slot-guard recovery input can request a live recovery after its Instagram timestamp check finds a missed edition. Never use recovery as a test or as a substitute for normal scheduling.

## Workflows

| File | Purpose |
| --- | --- |
| `.github/workflows/ingest.yml` | Hourly feed sweep and bounded writing; exact social triggers at 05:30, 12:30, 17:30, 20:30 IST; manual dispatch is read-only dry-run |
| `.github/workflows/reel.yml` | Manual dry-run/render workflow; scheduled reels use `ingest.yml` so the reel shares the edition bundle |
| `.github/workflows/keepalive.yml` | Monthly no-op commit — GitHub disables scheduled workflows after 60 days of repository inactivity |

## Current edition behavior

`src/push-dedicated.js` selects up to five distinct, unpublished stories per edition (a conservative starting pilot), then requests five code-built slides per story from the published article. The production website's `/api/story-slide` endpoint renders 1080×1350 JPEG slides from the published article content and image. Every slide in the batch is preflighted with bounded concurrency before sending anything. Instagram, Facebook and Telegram posts are sent sequentially, with a per-story/per-platform durable receipt in Neon via `/api/admin/social-publication`. Definite platform failures can be retried after a delay; uncertain outcomes are held for reconciliation rather than blindly reposted. Stories are never sourced from an RSS snippet alone—the website article is the source for the slide content.

The website writer runs up to three sequential one-story attempts each hour (up to 72/day before quality gates and feed supply), avoiding the site's observed timeout on multi-story requests. This is a throughput pilot, not a promise of 1,000–2,000 verified articles/day. Four social windows allow at most 20 carousels plus four reels/day if every slot has five fresh stories and Meta accepts them; they are not auto-filled with repeats.

Instagram's quota endpoint is checked before a batch. The worker uses a conservative rolling budget of 40 API-published items total (carousels + reels) and reserves one item for the current edition reel. The documented 50-vs-100 limits conflict, and the account can also hit separate app-level request throttling, so the first live configuration is capped at five carousels plus one reel per edition window, subject to remaining quota and fresh stories. This is a guarded target—not a promise Meta will accept 40; a lower platform/app throttle stops Instagram publishing for that slot. Increase only after clean live measurements. Facebook has no dependable universal posts/day number; its API applies dynamic limits. Telegram failures are isolated per destination. The old mixed-edition script remains for reference/manual maintenance, but `ingest.yml` now calls the dedicated publisher.

`reel/render.mjs` consumes the same edition's stories, downloads the story cards and lead photo concurrently, then renders the video with Remotion at concurrency 2. Reel publication checks the same Instagram rolling budget and records separate receipts for Instagram, Facebook and Telegram. Local reel files and social-render images are temporary and can be pruned after a short retention window; article images and article content remain in their cloud stores.

The dedicated publisher hands only stories with a newly confirmed Instagram or Facebook carousel to the reel. Already-published skips, reconciled old Instagram posts, unknown outcomes and Telegram-only delivery do not create a fresh edition flag. A partial delivery may still produce a reel when at least one Meta destination genuinely received a new carousel; other failures remain independently recorded and are not replayed.

## Secrets

Add these in Settings → Secrets and variables → Actions. Missing secrets simply disable that platform; the run still succeeds for the others.

| Secret | Required for |
| --- | --- |
| `INGEST_API_KEY` | Reading articles from the site |
| `SITE_URL` | Optional, defaults to the production URL |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHANNEL` | Telegram |
| `X_API_KEY`, `X_API_SECRET`, `X_ACCESS_TOKEN`, `X_ACCESS_SECRET` | X |
| `META_PAGE_ID`, `META_PAGE_TOKEN`, `IG_USER_ID` | Facebook Page, Instagram |
| `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` | YouTube Shorts |
| `CLOUDINARY_CLOUD`, `CLOUDINARY_KEY`, `CLOUDINARY_SECRET` | Signed card URLs (optional; unsigned works for public assets) |
| `GEMINI_API_KEY` | Rewriting copy per platform (falls back to templates without it) |

## Local check

```bash
node src/run.js --dry-run
```

Prints the article it selected and every payload it would send. No network writes.

## Rules the pipeline follows

- Never invent facts. Copy is assembled from the article's own fields; the LLM step may rephrase, never add.
- One post per platform per article, recorded in `state/published.json` so a rerun cannot double-post.
- Instagram publishes first. Meta mirrors that post onto the Facebook Page by itself; if the mirror appears within a minute the pipeline skips its own Facebook post, so a story never lands twice. If no mirror appears, the pipeline posts to Facebook itself.
- Every platform call is idempotent-guarded by that state file, and failures are reported, not retried blindly.

## Bounded local Gemma website worker

`python3 mac/local-write.py 6` starts a loopback-only Gemma 26B endpoint and the existing site writer, makes one real cloud-queue write attempt, saves its result under `local-news-bench/local-write-result.json`, then stops both services. The optional offset is 0–12; desk selection also rotates with the UTC hour. Exit 2 means no article was written; it is not success. This bounded worker is also called once per run by `mac/runner.sh`; one attempt can publish zero articles when a gate rejects it. The wrapper makes at most three sequential attempts on distinct candidate IDs and rotated desk offsets, stopping after the first verified publication. Each attempt stops both local services before the next. Editorial rejection (exit 2) advances to another candidate; startup/HTTP/infrastructure failures abort without replay. Three zero-write attempts still exit nonzero. Existing lock prevents overlap; no schedule is changed.

The worker uses the site's existing database/cloudinary credentials and ingest key, with no cloud model fallback. Source retrieval, source review, duplicate and editorial/photo gates still apply. The DNS fallback changes only this worker process, never macOS DNS. Do not point Vercel at the Mac's loopback address. The wrapper reuses the existing hourly launchd invocation, exports the ingest credential from `news-portal/.env.ingest`, sweeps feeds, then invokes local Gemma. An atomic directory lock prevents overlapping wrapper runs; a stale lock requires inspecting the recorded PID before removal. Failures exit nonzero and are recorded in `state/mac-runner.log`. It does not publish social posts or reels, run slot recovery, delete rendered assets, or call the cloud writer. GitHub cloud-writing calls must be disabled separately when the local release is verified; existing social slots remain separate.
