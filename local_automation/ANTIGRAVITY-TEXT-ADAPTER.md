# Antigravity text-only adapter (isolated proof candidate)
Exact existing CLI model: gemini-helium-medium. No install, config edits, permissive allow rules, saved credentials, provider replacement, publishing, scheduler, audio, or current source calls.
Actual one-turn author smoke on user's Mac returned the required synthetic sentence and all three atom IDs. Init model was exact and permission_mode request-review; observed user_input → agent_response → finish → result only, no tool/action event, neutral task directory empty. CLI warned that --mode plan has no effect while slash commands are disabled. **Not a hard tool-disable:** sandbox and existing request-review are retained; event parser terminates on any nonconforming/action/tool/permission event, no retry or allow-rule changes. Source packet presently deliberately synthetic-only. Do not remove this gate without owner-approved exact real-source protocol and existing provenance/factual/rights checks.

## Input and output
Caller verifies immutable ledger hash, independent source-review hash and accepted facts first, supplies exact packet and digest. A packet is {kind:"synthetic_test",ledger_sha256,review_sha256,story_rank,facts:[{atom_id,claim,evidence:[{excerpt_id,source_id,url,excerpt}],must_preserve:[...] }],min_words,max_words}. URL must example.invalid for synthetic proof. For any future real-news adapter, keep existing source gate and independent model review, do not pass arbitrary unverified source. No secret/personal/private text. No raw source, prompt, model text or conversation ID printed by the adapter. Strict JSON duplicate-key, exact model, cwd, request-review, schema, one-turn success and exact event sequence.
```python
ids=validate_packet(packet,digest(packet))
journal=Journal(explicit_private_isolated_dir)
gen,author_receipt=run_stage(packet,digest(packet),"generate",journal)
accepted,review_receipt=run_stage(packet,digest(packet),"review",journal,generated=gen,prior_hashes=[author_receipt["conversation_sha256"]])
```
Separate fresh independent reviewer, no resume/continue. Any unknown action, failure/denial, timeout, wrong model or schema, extra/missing fields, duplicate/copy/invented or dropped number, missing exact atom/qualification, review disagreement holds. Numeric lexical and 8-word overlap checks are conservative structural checks only; original independent whole source/editorial review remains mandatory. Do not equate test with semantic/production proof. Current one-sentence bounded stage is complement to, not replacement of, existing 620+ aggregate narration/coverage gates.
Journal O_EXCL claims stage+packet+candidate hash before inference. Receipts only opaque hash, stage, model, token metrics and outcome. Duplicate, held or abandoned claim is never retried automatically. Caller persists frozen verified narration separately in private manifest and checks exact output hash. One host local journal only; no production scheduler, provider calls or live publishing.
```sh
python -m pytest -q local_automation/tests/test_antigravity_text.py
```
All tests synthetic; no external inference from GitHub. Actual CLI proof, quota and independent reviewer result reported separately.
