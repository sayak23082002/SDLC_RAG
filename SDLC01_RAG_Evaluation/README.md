# SDLC-01 RAG Evaluation — Consolidated S0–S13 Handoff

**Single, consolidated package.** Built from the user-supplied AVD manifest, revised SDD, original corpus ZIP, guide and previous S0–S5 outputs. Includes 27 provisional positive cases, 3 negative candidates, 3 isolation candidates, review queue, provisional split files, scripts and S6–S13 operating instructions.

**No fabricated completion:** source-only labels are not independently judged, humans have not authored GOLD, Chroma queries have not been run, metrics do not exist. The filenames explicitly use PROVISIONAL and scoring scripts block them.

Read `TEAM_HANDOFF_NOTE.md`, then `COMPLETION_MATRIX.json`. The AVD team needs to verify live indexed passage IDs and enforced policy, provide vector/full retrieval pools and ranked result JSONL, and arrange reviewer/judge sign-off. No changes to GPT-4.1-mini agent runtime required for dataset generation.

Security: documents are marked `synthetic_only` in supplied baseline; nevertheless review before routing through external APIs. Never upload credentials or secrets.

Known constraints: guide requests 6 primary cases per source document, mathematically impossible with 27 positives over 10 authorised docs. The 27-case plan therefore uses breadth coverage as an **explicit deviation**, not silent guide compliance. Candidate labels and multi sufficiency remain unverified.

Useful checks: `python Tools/validate_handoff.py` and `python Tools/validate_candidates.py`.
