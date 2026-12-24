# Model, voice and font licensing (verified 2026-12-23)

- **Kokoro-82M model** — `hexgrad/Kokoro-82M`, model card license **Apache-2.0**. The
  pinned ONNX export is from the `thewh1teagle/kokoro-onnx` release
  `model-files-v1.1` (filename remains `kokoro-v1.0.int8.onnx`):
  - model SHA-256 `ae315a79b623f244700e4afb9246c46a26066782e049ba174bf3ba433970ee9c`
  - voices SHA-256 `bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d`
- **kokoro-onnx** runtime — MIT license (`thewh1teagle/kokoro-onnx`).
- **Voice `af_heart`** — comes from the pinned `voices-v1.0.bin`; it is the only
  production English voice candidate in this task.
- **Fonts** — Barlow Condensed, Bodoni Moda, DM Mono, Inter, Playfair Display —
  SIL Open Font License 1.1; license texts are in `cloud/v2/fonts/licenses/`.
- **Approved archive media** — NASA/SVS and Wikimedia Commons CC0 items as listed in
  `fixtures/top10/Final-Sources-And-Rights.md`; this dry-run is private preview and
  requires a fresh rights review before any public platform upload.
- **Natural Earth maps** — `cloud/v2/assets/ne_110m_admin_0_countries.geojson`,
  Natural Earth 1:110m Admin 0 Countries, public domain (naturalearthdata.com).
  Used only for animated schematic country highlights; recorded in the live rights ledger.
- **Music** — existing owner-approved `assets/approved-music.wav` (project-owned tonal soundtrack, SHA-256 f63957b6b7c5cd5e10bdf69bef672bf1b0a87586b800b7beca088851fbe5e14c). Reused only through trimming/repetition and level/fade edits; no new score synthesis.

The approved hash file is `references/english-model-sha256.txt`. The downloaded
model fails closed on mismatch; do not substitute another model.
