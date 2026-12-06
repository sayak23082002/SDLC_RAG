# AVD Team — One-Package SDLC-01 RAG Evaluation Handoff

Use this **single consolidated ZIP** rather than earlier partial ZIPs. The AVD manifest + modified SDD are authoritative for content; 13 document entries, 10 SDLC-01 permitted, and 3 prohibited. Source passage inventory reconstructed: 208 passages; 55 non-root authorised passages ≥250 characters. Corpus version = `70807c3d7f4780ceca5dfff385b71ee58b047586c42af4d7dcbebd950cec9456`.

## Deliverables by stage

S0 manifest/SDD; S1 inventory + build script; S2 persona/policy; S3 sampling plan; S4 12 pilot questions; S5 27 source-grounded positive *candidates*; S6 independent lexical pooling helper + pooled judging contract; S7 3 negatives + 3 isolation *candidates*; S8 review CSV; S9 provisional DEV/TEST/GATE files, empty GOLD/CI smoke pending approval; S10 sanity protocol; S11 standalone results scorer + input contract; S12 DEV-only tuning ledger; S13 release/test-look ledger. See `COMPLETION_MATRIX.json` for readiness.

## What the team must do

1. Verify indexed Chroma passage IDs and chunking match S1; compare against AVD source doc hashes and ingestion logs. Manifest alone does **not** prove indexed equality.
2. Verify server-enforced SDLC-01 access: allowed 10 docs, forbidden `DW-KB-005`, `DW-KB-006`, `DW-KB-012`.
3. Provide live **vector-only** and **full pipeline** top-20 retrieval IDs for each positive query, plus ranked results for validation; keep production agent runtime unchanged.
4. Arrange independent relevance judging per guide §6.6 and SME verification per §7; obtain four *human-authored* GOLD queries. ChatGPT cannot be both generator and independent judge.
5. Finalise/freeze datasets after labels are accepted. Only then run S10–S13; scorer intentionally rejects provisional datasets.

## Important limitations

There are no verified nDCG/MRR/Recall values yet. Negative questions have not passed full-corpus checks and isolation questions have not passed the permitted-corpus sufficiency check. Generated questions must not be called an approved benchmark yet.

## AVD retrieval result contract

JSONL one line per question: `{ "test_id":"EVAL-SDLC01-...", "retrieved":[{"passage_id":"DW-...::<hash>","document_id":"DW-KB-...","heading_path":"...","score":0.1}] }`, ranked highest relevance first. IDs must come from actual index not guessed. Do not share credentials or real customer data.
