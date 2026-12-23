---
name: informalbuff-telugu-voice
description: Produce or revise InformalBuff private bilingual news videos using the approved Telugu Karthik and English af_heart voice recipes, cinematic Top 10 format, or mixed-media news carousels. Use for reusable voiceover, news visual design, thumbnail/hook, render and quality checks, not publishing or live pipeline changes.
---

# InformalBuff bilingual production studio

Approval baseline (23 Dec 2026): **English female** Kokoro ONNX `af_heart` is the approved cinematic Top 10 voice. **Telugu male** Hima Telugu ONNX built-in `Karthik` full precision is the approved 37.2-second carousel audition. Karthik speaking English is an experimental audition only; do not replace the approved English female voice unless the user explicitly chooses it. Keep approved originals and version outputs separately.

## Workflow
1. Select the format: cinematic 9:16 Top 10 briefing, single-story explainer, or 4:5 mixed-media carousel. Read [production format guide](references/production.md) for exact conventions and the associated source archives.
2. Use verified primary news, source/date/rights ledgers and real footage where authorized. Label archives, diagrams and actual data honestly. Avoid using unlicensed sports broadcasts or copyrighted music. No paid video/image generation is required.
3. Draft a hook that pays off, a natural spoken script, source-credited visual evidence and a concise ending. Telugu should be conversational, not literal formal translation. Keep phrasing short and voice pauses natural. Avoid false clickbait.
4. Use `scripts/narrate.py` for independently editable voice masters, and `scripts/render_cards.py` for timed media cards with continuous music. Follow [voice profiles and model setup](references/voice-profiles.md). The exact baseline Top 10 source is in `assets/InformalBuff-Top10-Revised-Source.zip`; carousel renderer and rights recipe are in `assets/InformalBuff-Carousel-Source.zip`. The executable CLI uses an explicitly selected local model path; no hidden credentials, publishing or account mutations.
5. Verify all source rights and factual claims; check export dimensions, audio/video lengths, readable first/middle/last frames, level around -16 LUFS, true peak ≤ -1 dBTP, and no clipping, abrupt music resets, subtitle overlaps or mislabeled footage. Listen for artifacts and make a new take if necessary. If listening is unavailable, say only the checks actually completed and request user audition rather than asserting perfection.
6. Export private demo, cover, script, rights ledger, render metadata and source pack. Never publish, push, modify repository/automation/production, spend, or change an existing voice/preset without the user's separate explicit authorization. Hima's model card marks license 'other'; commercial production rights for the exact model/voice/output are unresolved, even though the user approved the sound. Before any public deployment verify those rights and all footage/music rights.

