# S11 — Live AVD retrieval benchmark: requires AVD execution

AVD supplies line-delimited `{ "test_id":"...", "retrieved":[{"passage_id":"...","document_id":"...","heading_path":"...","score":0.0}] }` in descending rank. Run `python Tools/evaluate_avd_results.py --dataset <APPROVED_DATASET.json> --results avd_retrieval_results.jsonl --output metrics.json`. Script blocks provisional files. K=1,3,5,10 and per-type metrics. Use exact passage IDs, no chunk-ID truth substitution. Confirm score/distance semantics before cutoff tuning.
