# InformalBuff Top 10 — revised cinematic briefing recipe

Private 23 December 2026 dated sample. The editorial order is Roman, cricket, health, El Niño, agriculture, industry, AI, battery rules, UN appeal, hydrogen consultation. Compelling opening delivers two verified facts, not misleading suspense. Thumbnail includes the exact 10M×+ starlight milestone and five-wicket result. Numbered story progression, clear sources, dated archive labels, no unlicensed current cricket broadcast, and graphic explanations use the same fact ledger. This is a headline edition, not a deep dive or live pipeline.

## Reproduce locally
1. Use Python 3.12, FFmpeg with x264, Pillow and numpy. Install `kokoro-onnx==0.6.1` and `onnxruntime==1.32.0` in an isolated folder/environment. Font paths in render_full.py reference available Inter, Barlow Condensed, Playfair Display and DM Mono; install matching open fonts or change explicit file paths before rendering.
2. Point `KOKORO_MODEL_DIR` to the locally downloaded, license-reviewed Kokoro v1.0 int8 model and voices bin (`kokoro-v1.0.int8.onnx`, `voices-v1.0.bin`). They are not included due to size. The exact `af_heart` voice is required; do not silently substitute. Model file hash recorded separately.
3. Recheck source/rights first. Then run `python download_assets.py` to fetch bounded twelve-second muted excerpts using exact public endpoints. The included `roman.jpg` is the actual NASA/JPL December 22 result graphic. If any source becomes inaccessible or license unclear, stop rather than bypass restrictions or fabricate replacement footage.
4. Run `python audio_full.py` then `python render_full.py`. This regenerates the narrator, clean original tonal score, timing, caption file, thumbnail, numbered hybrid video plate and representative QA stills. `render_briefing.py` provides reusable original diagram primitives; do not run its older main entrypoint for this revision.
5. Measure `revised-mix.wav` using FFmpeg loudnorm. Use measured two-pass `loudnorm=I=-16:TP=-2.1:LRA=8` and AAC 48 kHz stereo; mux into Top10-Picture.mp4 without re-encoding the picture. Then run FFprobe, full decode and ebur128 peak checking. No automatic publisher is provided.

## Retention design
- Opening reveals two facts immediately and promises exactly ten stories; it does not manufacture stakes or hide the answer.
- Actual footage/measurement graphic whenever compatible rights are clear, otherwise original code explanatory graphic. All archival context conspicuously dated.
- Lead with two high-interest stories; alternate evidence-led and metric-led shots across subjects; maintain a numbered ten-segment progress indicator and approximately five-second story beats. The full episode is approximately one minute.
- Use one headline/metric hierarchy at mobile size; the measured sources remain in the companion brief and on-screen credits. Thumbnail uses one true focal claim rather than clutter. Viewer retention is an objective to test, not a guaranteed outcome.
- Original clean score at 112 BPM, approximately 11.1 dB voice-over-music during speech, no added hiss/noise effects. Test real audience metrics only after separate authorized publication.

See `Final-Sources-And-Rights.md`, `revised-brief.json`, `revised-timing.json`, `Captions.srt`, and `QA.txt` for exact sources, pacing and verification. No live repo, API or publishing change.
