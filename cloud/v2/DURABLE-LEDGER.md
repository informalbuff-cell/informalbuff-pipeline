# Publication ledger candidate (inactive)
GitHub Contents compare-and-swap against the exact existing blob SHA, on the owner's existing repository and explicitly selected existing branch. No ledger initialization, schedule or live adapter is enabled by this module.

Public data: version, HMAC-SHA256 publication identity, random 128-bit claim token and opaque state A/C/H. No titles, captions, media, provider IDs, analytics, keys or timestamps in the file. Commit timing is inherently visible in a public repository. A secret 32-byte HMAC key must be provisioned privately before use; losing/rotating it without a migration risks duplicates. Never expose it to logs/artifacts.

A confirmed CAS claim precedes any remote side effect. On conflict, bounded reread and retry; an ambiguous write or missing ledger never authorizes posting. Confirmed/held/existing claims block retries. A crash after a provider action leaves an acquired record, which is treated as held—not automatically reposted. Exact provider reconciliation is a separate owner-approved read-only operation and state-transition workflow; it is not implemented by this candidate.

Before activation: explicitly initialize the single opaque ledger file on an approved existing branch, verify real cross-run CAS under least-privilege credentials, establish private HMAC secret, smoke provider acknowledgements and reconciliation, and review all live scheduling/receipt gates. Never treat a passing mock test as actual storage or provider verification. The existing publish entrypoint remains fail-closed until those checks pass.
