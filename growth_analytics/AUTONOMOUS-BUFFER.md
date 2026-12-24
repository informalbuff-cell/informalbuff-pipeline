# Autonomous Buffer API collector candidate (experimental; no live calls performed)

The standalone `buffer_collector.py` uses the official personal-key Buffer GraphQL endpoint, not ChatGPT, Hermes, or the production publisher. It independently discovers exact InformalBuff Instagram, Facebook and YouTube channels; conflicting matches fail closed. It only requests fixed account, channel and sent-post query operations; no mutation, uploads or content text is requested. Its pagination budget is 10 x 50 posts/channel per run, with partial status on truncation, and it filters by actual sentAt rather than scheduled dueAt. Telegram is not supported by this Buffer API collector. It ignores null, stale (>48h), unknown or mismatched-unit metrics, preserves literal zero, and does not conflate reactions and likes or views and reach. Average watch time is not automatically mapped without validated units. Missing channels, permissions, schema changes, rate limits and invalid responses fail gracefully; zero match is not a proof of no posts/engagement.

Buffer API documents analytics as experimental. Personal API key with insightsRead plus account/channel and posts read permissions is mandatory; OAuth app clients cannot access post insights. Existing production code's environment key is BUFFER_API_KEY, but its scope/entitlement is unverified. Prefer dedicated GROWTH_BUFFER_API_KEY with read-only permissions. Do not use broad production key unless owner explicitly permits the tested existing-key option. No live key was read, no write or real HTTP request was made in tests. API exists across plans, but current quotas/entitlements vary; free plan documented at up to 1000 requests per channel per 30 days (up to 3000), verify actual quota before schedule. Buffer metrics refresh daily. Use a bounded daily collection; no repeated retries on failure.

Run synthetic tests:
```
python -m unittest discover -s growth_analytics -p 'test_*.py' -v
python growth_analytics/buffer_collector.py  # disabled, no live requests
```

After owner approves personal-key scope and private destination, manually check:
```
# Environment injection from authorized secret manager, never paste key here.
python growth_analytics/buffer_collector.py --live-read
# Optional explicit existing key:
python growth_analytics/buffer_collector.py --live-read --allow-existing-key
# Private local report on owner's secured machine, not repository/CI:
python growth_analytics/buffer_collector.py --live-read --private-output /owner-private/reports/new-report.json
```
The public repository GitHub Actions candidate runs synthetic tests only by default. Its uncommented schedule and separate repository variable GROWTH_ANALYTICS_ENABLED=true are both required for live read. It emits generic operational status only and computes analytics in RAM. It does not upload, log, persist or send private data. Therefore durable privately accessible unattended reports still require separately approved private storage/runner or private delivery; a public Actions log/artifact or public Telegram channel is not a private sink. Do not claim autonomous owner delivery is complete without this. An owner-curated private labels JSON can provide format/hook identifiers; no inferred labels or fabricated competitor metrics. Competitor research still requires documented allowed-source evidence, not unauthorized scraping; an independent feed of public evidence is a future connector, not claimed here.

Official evidence:
- https://developers.buffer.com/examples/get-posts-with-metrics.html
- https://developers.buffer.com/reference.html
- https://developers.buffer.com/types/Post.html
- https://developers.buffer.com/types/PostMetricType.html
- https://support.buffer.com/en-us/articles/how-to-create-your-buffer-api-key-ShIgYVwM6j
- https://support.buffer.com/articles/using-buffers-api-GtIYIQilz5

