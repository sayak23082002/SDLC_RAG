# S6 — Pooled relevance judging (NOT completed)

Create independent candidate pools per query: **vector-only top20**, **full pipeline top20**, **lexical top20** (helper provided), and all source passages. Supply retrieved passage IDs from live AVD. Use an **independent non-generator-family model** for at least one judge, or record explicit protocol deviation. Perform judging per guide §6.6; do not treat source-only labels as judged truth. Grade 0–3, exact quote evidence for ≥2, disagreement policy, human review. Capture provider/model/prompt/response/version/seed/timestamp where applicable. ChatGPT interactive cannot certify independent judges.

Run lexical portion:
`python Tools/pool_and_validate.py --passages S1_Passage_Inventory/passages.jsonl --candidates S04_S05_Generated/S05_full_candidates.jsonl --out S06_Relevance_Pooling/lexical_pools.jsonl --permitted DW-SDD-001,DW-KB-001,DW-KB-002,DW-KB-003,DW-KB-004,DW-KB-007,DW-KB-008,DW-KB-009,DW-KB-010,DW-KB-011`
