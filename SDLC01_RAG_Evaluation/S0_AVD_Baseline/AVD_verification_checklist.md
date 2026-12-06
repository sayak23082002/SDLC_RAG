# S0 — AVD verification checklist

- [ ] Confirm source docs hashes in AVD match the 13 `content_sha256` values in attached YAML.
- [ ] Confirm live Chroma collection, index scope, embedding model/dimension and actual chunking configuration.
- [ ] Confirm the AVD retrieval API/CLI can return `document_id`, `heading_path`, stable passage mapping, rank and score.
- [ ] Confirm SDLC-01 runtime permissions: 10 permitted documents; **DW-KB-005, DW-KB-006, DW-KB-012** prohibited for SDLC-01.
- [ ] Demonstrate positive retrieval and forbidden-document non-retrieval; redact logs and credentials.
- [ ] Confirm data-sharing permission for material sent to ChatGPT (synthetic/approved only).

**Reference manifest SHA-256:** `70807c3d7f4780ceca5dfff385b71ee58b047586c42af4d7dcbebd950cec9456`

A matching manifest alone does not prove live Chroma contains identical passages.
