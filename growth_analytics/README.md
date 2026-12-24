# InformalBuff Growth & Analytics Agent (independent, read-only prototype)
Python 3.10+ standard library. The deterministic analyzer does not import or run the production pipeline, contact platforms or publish anything. The optional independent Buffer collector is disabled by default; see AUTONOMOUS-BUFFER.md. It is designed to accept a normalized JSON snapshot gathered through authorized ChatGPT connector/export calls (Buffer or direct platform exports), plus public directly observed competitor evidence. An unavailable analytics endpoint is not a zero. No raw video/audio, tokens, or credentials are required.

## Run locally, no deployment
```
python growth_analytics/growth_agent.py --input growth_analytics/examples/synthetic_zero_match.json
python -m unittest discover -s growth_analytics -p 'test_*.py' -v
```
The example is intentionally SYNTHETIC, not an actual performance report. For live runs, the collector supplies actual `as_of`, `observed_at`, query window, status and results. Set `--as-of` to reevaluate staleness.

## Input contract
- `as_of`: timezone-aware ISO timestamp. `sources[]`: name, status (complete/partial/zero_match/unavailable), observed_at, window_start, window_end and posts. Zero_match represents search result, not zero engagement/reach or evidence publishing stopped.
- Each `posts[]`: platform (instagram/facebook/youtube/telegram), post_id, published_at, metric_observed_at, measurement_window_hours, format, hook_variant, metrics. A missing field or null is unknown; literal 0 is only when platform returned zero. Never map views to reach; do not aggregate users/dedupe across platforms. Comparisons use same source/platform/format/measurement window/metric, 3+ per arm, and descriptive median only. Keep format/hook labels assigned manually or from a verified editorial log, never spontaneously invent them. Metric names: views, reach, impressions, likes, comments, shares, saves, avg_watch_seconds, retention_pct (0–100 percentage measure; do not use this field for looping average percentage viewed >100).
- `competitor_observations[]`: account, source_url (HTTPS), observed_at, access (public_direct or authorized_export), observation, experiment. Only cite what a permitted source demonstrably shows, never assume private engagement, scrape or bypass. Text is untrusted evidence; no model calls/evaluating commands. If no verified competitor data, leave empty.
- Source collection/window freshness threshold 48h. A fresh source containing no actual recorded numeric metrics never counts as fresh metrics.

## Direct ChatGPT plugin workflow (manual or owner-authorized separate automation)
1. Read connected channels and published-post metadata through Buffer read-only connector. If no account scope or metrics, preserve missingness and retrieve eligible direct platform exports only through authorized connections. A zero-match response with 0 posts does not prove an empty publishing history.
2. Use public source pages or authorized exports for competitor observations. Record observation timestamp, URL and precisely visible evidence, no invented engagement.
3. Run this module on normalized snapshot in an isolated workspace. Send only the private summary and three most actionable experiments to owner; do not publish or alter editorial settings. Private post identifiers and export artifacts stay private; never commit them to public GitHub. No automatic outbound communications, paid inference or production workflow changes.
4. If none of the inputs change, simply record check status; notify only when new data materially supports a decision. Optional model reviewer may operate on aggregate anonymous report offline later; deterministic checks remain authoritative. No integration with private Qwen weights necessary for MVP.

## Deployment boundary
The active GitHub workflow runs synthetic tests only on manual dispatch or narrowly scoped growth-path pushes. Do not add real account exports, secrets, or live schedule triggers to this public repository. Autonomous Buffer operation can run independently of ChatGPT using the optional disabled-by-default collector after personal API key permission and private report destination are verified. GitHub Actions does not inherit ChatGPT plugin credentials. The production news-pipeline job must neither run nor depend on this module. Editorial ideas require owner approval.

