# Isolated variable-depth newsroom candidate

Status: design and synthetic contract tests only. **Not production-enabled** and not an actual model or video quality proof.

The equal-depth requirement (62 words per story) was a brittle way to achieve a 620-word ten-story edition. This candidate preserves **ten** distinct, fresh, diverse, evidence-backed news stories and **620–760** independently supported original narration words. It budgets by fact inventory rather than forcing the same word count on every article. Sparse sources hold; no padding, generic background, unsupported causes/impact, article copying, or invented numbers.

## Required private preparation

1. Select ten important, verified stories, enforce independent publisher/category/scene diversity and a meaningful high-priority lead. Existing freshness, media-rights, visual, duration, audio and publication gates remain mandatory.
2. Collect permitted publisher text evidence from the primary source and, when available, identity-matched additional sources. Reverify each fetched URL and source relationship, do not fetch or use publisher media by default. Keep excerpts transient/private, not in public logs or artifacts. Corroborating publishers support an atom; they do not turn a repeated fact into extra narration capacity.
3. Extract distinct atomic source claims with explicit evidence IDs, then independently check each claim against only cited text. Separately check any enrichment matches the precise event or documented linked context. Producer flags are not proof.
4. Allocate depth conservatively: each distinct independently approved fact supports at most 16 words, 32–120 words per story, lead at least five atoms, every story at least three, target aggregate 660 where supported. If combined capacity is below 620, hold. Richer or corroborated stories and the lead receive longer ranges. No story may borrow word budget from nonexistent facts.
5. Generate independently source-grounded paragraphs against the plan and explicit fact IDs. Validate per-story ranges, actual cited atom coverage, whole 620–760 words, exact eight-word source-copy check, unsupported-number check, repeated factual/sentence overlap and output format. Independent reviewer must confirm all listed facts are conveyed, each claim is supported, no invented or duplicated claims, and no filler. Review duplication across all ten stories.
6. Only then proceed through the existing real render, natural voice, 5–8 minute timing, source rights, visual quality and encrypted private artifact gates. The candidate does not call social services, render, fetch media or alter default production. No public plaintext media or source excerpts. Actual proof remains blocked until the entire new acquisition/atom-generation and independent review path is benchmarked on verified sources.

The `variable_depth_newsroom.py` module provides the pure candidate contract, independent review adapter and synthetic tests. The tests contain intentionally synthetic opaque narration tokens to exercise deterministic limits; they do not establish actual model factuality or editorial quality. The existing 4B default and isolated 8B trials remain untouched.
