I'm using your existing `member_withdrawal` folder as-is. I already ran your `validate_pack` on it. All 13 documents pass, including the SHA-256 hashes, the metadata schema, and the agent matrix for SDLC-01 to 05.

These are its identifiers, which are already separate from Digital Withdrawal:

| | Digital Withdrawal | Member Withdrawal |
|---|---|---|
| `application_id` | `DIGITAL_WITHDRAWAL` | `MWCMS_REF` |
| `rag_scope_id` | `digital_withdrawal` | `member_withdrawal_case_management` |
| Base collection | `digital_withdrawal` | `member_withdrawal` |
| Document IDs | `DW-...` | `MW-KB-001` to `MW-KB-013` |

Chunk IDs will look like `MWCMS_REF:member_withdrawal_case_management:business_context:MW-KB-001:v1.0.0:c0000`. Chunks go into 12 partitions named `member_withdrawal__<module>`, for example `member_withdrawal__business_rules`. Nothing in them collides with the DW collections.

## Steps

Run these from the `sdlc_rag` root. I couldn't run steps 2 to 6 myself because I have no access to your Ollama or Chroma.

1. **Optional: set the repo path variable.** The profile contains `repository_reference: ${MWCMS_REFERENCE_REPO_PATH}`. If it's unset it stays as the literal text. Add the variable to `.env` if you want a real value. Leave `DEFAULT_APPLICATION=digital_withdrawal` as it is.

2. **Check connectivity.**
   ```
   python -m rag.cli health
   ```
   This confirms Ollama returns a 1024-dimension embedding and Chroma is reachable.

3. **Validate the pack.**
   ```
   python -m rag.cli validate --application member_withdrawal
   ```
   You should see `MWCMS_REF`, 13 enabled documents, and policies for SDLC-01 to 05.

4. **Ingest.**
   ```
   python -m rag.cli ingest --application member_withdrawal
   ```
   This only creates `member_withdrawal__*` collections. It doesn't touch the DW ones. Re-running it skips unchanged documents.

5. **Inspect.**
   ```
   python -m rag.cli inspect --application member_withdrawal
   python -m rag.cli inspect --application digital_withdrawal
   ```
   The first should list 12 partitions, 13 documents, and only `MWCMS_REF`. The second should still show only `DIGITAL_WITHDRAWAL`. This confirms the separation.

6. **Smoke test.**
   ```
   python -m rag.cli smoke --application member_withdrawal --all-agents
   ```
   It fails if any agent gets no evidence or any result carries another application's scope. Then try a real query:
   ```
   python -m rag.cli query --application member_withdrawal --agent SDLC-02 --query "What are the optional beneficiary nomination requirements?"
   ```
   Every result should have `MW-KB-...` document IDs.

7. **Serve it.** Your API binds to one application at startup, and the `{app_name}` in `/applications/{app_name}/query` is ignored. Your current container only serves `digital_withdrawal`, so calls for `member_withdrawal` would return DW evidence. The simplest fix is a second service in `docker-compose.yml` that uses the same Chroma:
   ```yaml
   rag-api-mw:
     build: { context: ., dockerfile: Dockerfile }
     container_name: sel-sdlc-rag-api-mw
     ports: ["8002:8000"]
     depends_on: { chromadb: { condition: service_healthy } }
     environment:
       - DEFAULT_APPLICATION=member_withdrawal
       - CHROMA_MODE=http
       - CHROMA_HOST=chromadb
       - CHROMA_PORT=8000
       - OLLAMA_URL=http://10.73.83.83:11434
       - EMBEDDING_MODEL=mxbai-embed-large
       - EMBEDDING_DIMENSION=1024
       - PARTITION_BY_CATEGORY=true
     volumes: ["./applications:/app/applications"]
   ```
   Then run `docker compose up -d rag-api-mw`. Point the orchestrator at port 8002 for Member Withdrawal and keep 8000 for Digital Withdrawal. Check it with `GET http://<host>:8002/health`, which should return `"application_id": "MWCMS_REF"`.

   If you'd rather run one server for both applications, I can patch `api.py` to keep one runtime per `app_name`.

## Things specific to this pack

- **Hashes:** each manifest entry stores a SHA-256. If you edit any `MW-KB-*.md`, update its `content_sha256` or validation fails with `SHA256 mismatch`.
- **Unused docs:** `docs/Member_Withdrawal_System_Handbook.md` and `docs/Two_Tier_Technical_Architecture.md` aren't in the manifest, so they are not ingested. To include them, add manifest entries with `file: docs/...` and hashes. Also add them to the priority lists in `agent_retrieval_matrix.csv` if you want them prioritised.
- **Proposed-change docs:** MW-KB-003 to 005 (nomination, reason, document requirements) are marked `source_status: proposed_change`. They will be retrievable as baseline knowledge. Your validator only blocks the manifest flag for run-specific change requests, so check that's what you intend.
- **Evaluation:** `eval` needs a dataset file. The API's default path points at `digital_withdrawal`, and there's no `eval_dataset.json` in the MW pack yet. Pass `--eval-file` with an MW dataset if you want one.
- **Rebuilds:** `rebuild --application member_withdrawal --confirm-collection member_withdrawal` deletes only `member_withdrawal*` collections. DW is unaffected.