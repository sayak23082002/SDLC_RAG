# S12 — DEV-only optimization: not executed

Freeze DEV baseline, commit/config hash. Change one feature each run (lexical weight, prefix, cutoff, chunking etc); compare paired group-bootstrap CIs. Tune cutoff using DEV negatives only. Require no isolation regression; test and gold excluded from tuning. Record change, reason, config hash and metrics in tuning_ledger.csv. Restore baseline if no justified gain.
