# Competitor public-feed metadata candidate (disabled)
This is an independent optional source for the Growth & Analytics Agent. It accepts only fixed candidate YouTube channel Atom feed endpoints and, only after verifying permission for the intended automated use, reads title, published timestamp, video ID / official URL and a literal title-style label. It does not request or follow content URLs, download protected audio/video/thumbnails, scrape HTML, bypass login, or infer Shorts/long-form, total publication count, views, reach, retention, or performance from public metadata. Feed item counts are bounded snapshots, not complete output histories.

## Sources / status
YouTube public channel identities and IDs were verified from first-party channel pages, and the Atom topic pattern is documented:
- Vox: https://www.youtube.com/channel/UCLXo7UDZvByw2ixzpQCufnA
- TLDR News Global: https://www.youtube.com/channel/UC-uhvujip5deVcEtLxnW8qg
- Reuters: https://www.youtube.com/channel/UChqUTb7kYRX8-EiaN3XFrSQ
- The Wall Street Journal: https://www.youtube.com/channel/UCK7tptUDHh-RYDsdxO1-5QQ
- Think School: https://www.youtube.com/channel/UCKZozRVHRYsYHGEyNKuhhdA
- Official developer feed/topic documentation: https://developers.google.com/youtube/data/guides/push_notifications
- YouTube India terms (automated access restricted without authorization): https://in.youtube.com/t/terms

On 2026-12-24 the public metadata endpoint checks returned only 463-byte static XML placeholder responses for Vox and Reuters (not verified Atom data); TLDR, WSJ and Think School timed out, and a Vox retry timed out. No actual live competitor item or permission for polling is considered verified. The official developer guide specifies the feed topic for subscription notifications, not unlimited polling. No source is enabled. Do not reinterpret the existence of a public channel as permission for automated polling. Confirm permitted access with provider or use the documented authorized APIs (which may have free quotas but require an eligible key). BBC and Al Jazeera RSS are intentionally excluded because their official terms restrict business metadata use/unauthorized data mining; no arbitrary unofficial mirrors used.

## Offline tests and default
```
python -m unittest discover -s growth_analytics -p 'test_*.py' -v
python growth_analytics/competitor_collector.py  # disabled, no network
```

Once an actual source permits this intended automated use and its official feed returns valid channel Atom, pass its specific --approved-source name; the parser checks root and each entry channel identity, published timestamps, fixed freshness window (default 7d), bounded document size, and rejects DTD/entities, redirects, arbitrary hosts, cross-channel and duplicate items. At most one 6s request per approved source per run. No retry/fallback scraping. Failed/unverified/disabled feeds remain distinguishable from successful feeds with no recent visible items. Title-style counts and experiments are editorial hypotheses only, never proof of performance.

The collector exports the same qualitative `competitor_observations` schema as the Growth module. `attach_to_snapshot(snapshot,evidence)` merges validated feed observations into an in-memory normalized analytics input and deduplicates URLs; existing `growth_agent.analyze` validates source and timestamps again. Private output is opt-in, mode 0600, outside repository and CI. No real data in public logs or artifacts; no scheduler enabled and no publication. Do not publish feed headlines, images or copyrighted content. The candidate can run without ChatGPT or Hermes after source authorization, but an unattended privately accessible report still requires the approved private delivery/storage destination from autonomous Buffer design.

