# S9 — Packaging status

`*_PROVISIONAL.json` are STRUCTURALLY shaped but **not approved benchmark datasets**. They include source-only, unjudged targets; potentially incomplete multi-passage labels; and unverified negative/isolation cases. `gold_HUMAN_TEMPLATE.json` and `ci_smoke_PENDING_VERIFICATION.json` intentionally contain no cases. Never bypass approval by simply renaming provisional files. Final DEV/TEST grouped split must be validated after rejection/regeneration and before freezing; test cases fully SME-reviewed. AVD scorer refuses provisional data.
