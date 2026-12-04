# Website throughput pilot

Discovery volume is not writing capacity. Keep factual audits, image checks, memory guard, serial inference and uncertain-publication handling enabled.

## Measured baseline

Run the read-only report from this repository:

```sh
python3 mac/throughput-report.py
```

It reads completed structured receipts, includes zero-write and rejected-attempt time, and excludes scheduling idle gaps and unfinished runs. On 2026-12-03 before the 19:54 run finished, five completed receipt-bearing runs confirmed four articles in 1,995 active seconds: 498.8 seconds per confirmed article. The hypothetical nonstop serial estimate was 173/day, **not a verified or sustainable capacity claim**. Earlier runs without structured summaries are deliberately absent.

One separately measured successful article required about 208.5 seconds for two model calls alone. One source-audit prompt took 48.4 seconds of prefill plus 8.2 seconds of decode. Generation/audit and rejected candidates are material bottlenecks; simply avoiding server restarts cannot establish 1,000/day. That target requires an average 86.4 seconds per confirmed article across all failures, overhead and downtime.

The ready queue often reports zero ready stories; preparation can reduce wasted model time only when source and reviewed media are actually available. API-discovered bodies and thumbnails do not supply republication/photo permission. Do not compensate by weakening gates or silently choosing another provider/model.

## Bounded two-article batches

On Dec 4 the live pilot confirmed 2/2 in 453 seconds, including a failed attempt. Both production article URLs returned 200. That pilot was bounded. The website now defaults to draining the queue without a publication quota or batch deadline; it stops after 13 consecutive no-write attempts (one desk rotation), or on an uncertain worker failure. It retains per-attempt time and memory guards, the latest 54 candidate exclusions, and the single-run lock. The hourly trigger is unchanged and cannot start a second writer while one is active. Set `NEWS_BATCH_TARGET=1` or `2` for a bounded rollback. This is not one article per minute.

From the workspace root, only after the current natural run exits:

```sh
NEWS_BATCH_TARGET=2 /bin/bash pipeline/mac/runner.sh
```

The worker's atomic singleton directory prevents overlap and intentionally refuses a stale lock. Never remove a lock without reconciling its recorded owner. This command does not edit scheduling, set a recurring target, or publish social editions.

The bounded runner modes accept target `1` or `2`, up to three distinct sequential attempts per target article, a 44.5-minute run budget and at least 800 seconds reserved before another worker starts. It accumulates only validated published receipts, carries every attempted candidate forward, and stops immediately on infrastructure/uncertain-publication outcomes. The model's existing 680-second resource guard and startup/pressure/swap checks are unchanged. Services are still started and stopped for each attempt; warm reuse is deferred pending measurements rather than extending guard lifetime.

Read `state/mac-batch-result.json` and exact logs; `confirmedWritten=2`, `targetMet=true` and `unconfirmedOutcome=false` are batch receipt proof, not editorial or image-rights approval. Verify both live URLs and source/media quality separately. A partial/zero-write/deadline outcome must remain partial, not be replayed blindly or reported as 2/2. Do not infer a sustained rate from a single batch.

Tests: `node --test` covers receipt validation, preparation failures, six-attempt bounds, distinct candidates, partial/zero results, deadlines, interruption and no-replay behavior. `test/throughput-report.test.js` checks failed-run time and excludes unfinished/idle periods. No live model benchmark is performed by these tests.

## Readiness versus inference (23:45 audit)

The 20:58, 21:59 and 23:01 natural runs each examined 21 candidate receipts, published zero and recorded zero model attempts. Their source-date, image/rights, score and fetch gates prevented generation. Faster inference cannot repair this particular blockage; first supply eligible source facts and cleared images or labelled original graphics. Do not remove these gates.

The batch summary now persists start/end epochs, elapsed seconds and aggregate `modelAttempts`/`noModelAttempts`, also printed to the existing log. A model attempt is an article-generation attempt, not a count of underlying generation/audit HTTP requests or token consumption. Invalid telemetry stops without replay; no model, scheduler or target changes are implied.

The current local request explicitly asks for `limit=1&perDesk=1`; its wrapper previously stopped after one confirmed article. Historical workflow commit `91d8f1d` requested six sequential one-story calls per hour because multi-story calls had timed out. The repository's `limit=10` bundle endpoints select existing articles for social posts; they do not prove ten articles were generated at once. An earlier ten-write receipt was not located in this audit.
