# S13 — Release freeze: not executed

Once S6–S12 gates passed, record immutable corpus manifest checksum, app version, git commit, retrieval config hash, model IDs, dataset version and split checksums. Execute APPROVED TEST/GOLD/GATE once per release candidate, append test-look ledger, archive AVD raw retrieval rows, calculate group-bootstrap CIs and synthetic-to-gold gap. Any forbidden-document hit fails release. Do not claim sign-off until evidence and reviewer approval exist.
