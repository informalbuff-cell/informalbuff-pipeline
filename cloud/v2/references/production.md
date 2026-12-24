# Format and staging contract

## Cinematic Top 10
60-second-class 1080×1920 / 30 fps. Cold open using two strong facts/visuals (no repeated static logo), headline promise, numbered ten concise stories with one honest significance line each, real evidence and small source labels. A discreet progress indicator and close. Fast moving camera where useful, no long static photo slideshow. Original visual diagrams for stories lacking cleared footage, archive dates marked. Include mobile-safe cover plus captions and story manifest. The approved English video and thumbnail are saved separately as reference. Original source archive includes JSON brief, timings, rights ledger, MP4 render and music code, source manifest, exact model hashes and QA. Retention/viral topic scoring: relevance, freshness, visual proof, shareability, accuracy. No guarantee of reach.

## 4:5 carousel
1080×1350 with original motion cover, one proof/explanation per card, clear short text and consistent branding, actual video clips where permissible, final takeaway/save/share CTA. Default 5–8 cards; distinguish real footage from diagrams and data. Can render a combined narrated audition or individual MP4 cards for platform carousel upload. Actual post review: https://www.instagram.com/p/DhQv75-oAaq/ ; viewed all ten slides; downloads failed so no claim of exhaustive frame audit or private metrics. Archive includes original example code and source URLs. 
## Integration readiness (no live changes)
Pipeline input: verified story JSON with id, headline, spoken language/narration, source URLs, date, evidence/rights, asset paths. Output: encoded MP4, thumbnail, caption, rights ledger, render QA and optional ordered carousel. Separate English and Telugu voice profile config; keep original pipeline as default until explicit permission. In a separate staging environment, test real inputs and failure fallbacks, avoid exposing secrets, disable all posting, compare sample to approved originals. Do not alter production jobs, GitHub, schedule or publish until the user has authorized the specific integration and rights are cleared.

## Generic runnable card workflow
Create a UTF-8 JSON spec with `cards`, each containing `narration`, `media` (a predesigned image or video card, relative to the spec), optional `min_seconds`, and editorial source/rights metadata. Example:
```json
{"cards":[{"narration":"ఒక్కసారి ఆలోచించండి.","media":"cover.mp4","min_seconds":5,"source":"primary-source URL","rights":"cleared for this private use"}]}
```
Run:
```
python scripts/narrate.py --profile te-karthik --spec spec.json --model-dir /path/to/hima-karthik-fp32 --out voice
python scripts/render_cards.py --spec spec.json --voices voice/voice-manifest.json --music assets/approved-music.wav --out rendered
```
For English use `--profile en-af-heart` and the Kokoro model directory; specify `--height 1920` for vertical reels. Source scripts in the archives are the exact visual layout examples; generic renderer accepts already designed frames/footage, not an automated live news feed.
