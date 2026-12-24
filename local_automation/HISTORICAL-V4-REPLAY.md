# Exact historical v4 review-only dry run
This secondary entrypoint is **not** a general real-source switch. Default antigravity_text.py remains synthetic only. Actual frozen ledger and independent review bytes must match exact hardcoded SHA-256 values approved by owner:
- ledger d474d9f3caf755dc4f3cbc86a2d4168713d76a30d590c270a31cc9eea93c9546
- review c2a855460f7d7acf3154e5594c35c27b9e885418e9ab2e3e23d1e30d8ea989f1
- exact accepted IDs a1_1…a10_5, ten distinct ranks, 52 independently verified exact excerpts, max 9000 excerpt chars. No raw HTML, local snapshot filenames, credential, other project data, new source fetch, or fresh-news language in prompt. Only confirmed public historical evidence minimum needed. No publishing/scheduler. Code does not read local files: authorized caller supplies exact bytes.
```python
from antigravity_historical_v4 import *
from antigravity_text import Journal
packet=load_exact_v4(ledger_bytes,review_bytes) # run preflight first, zero inference
j=Journal(private_receipt_directory)
author,ar=run_historical_stage(ledger_bytes,review_bytes,"generate",j,candidate_callback=private_candidate_only_callback)
# Caller MUST pass actual native variable_depth_newsroom and quality_model gates on author["stories"] before review.
review,rr=run_historical_stage(ledger_bytes,review_bytes,"review",j,author=author,prior_hashes=[ar["conversation_sha256"]])
# No release approval: native final all-source acceptance, rights/render QA, explicit owner review remain mandatory.
```
Two bounded calls, each exact Gemini Helium Medium, maximum 180s CLI/195s process, prompt≤38000 chars (exact pinned historical source packet only; author plus reviewer candidate; response cap remains 32000), no provider switch or new account/config. Each uses fresh neutral temporary cwd and strict incremental stream parser; request-review+sandbox unchanged. CLI plan mode warning disclosed; tools exposed but no action accepted. Candidate callback is only invoked for strictly parsed ten-row author result, before deterministic acceptance, for objective private diagnostics; callback is not release approval. Hash-only receipt records held error code and never blindly replays. No automatic repair calls. A separate targeted repair design may be approved if needed, but not bypass the exact source/numeric/copy/native gates.
Synthetic regression workflow tests fixed historical hash mismatch and source/atom/number/copy/structure holds without any live model call. Actual historical replay only occurs on owner's existing Mac after complete local rendering and native preflight, not in GitHub Actions.
