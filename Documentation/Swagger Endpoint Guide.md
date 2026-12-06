### How to Use the Unified Endpoint in Swagger UI (`http://localhost:8000/docs`)

1. Open `http://localhost:8000/docs` and expand **`POST /v1/rag/pipeline/execute`**.
2. Click **"Try it out"**. You will now see native file picker buttons and dropdown menus instead of raw JSON:
* **To Upload Multiple Files (`.pdf`, `.docx`, `.xlsx`, `.pptx`, `.csv`, `.txt`, `.md`):**
* Set **`action`** dropdown to `onboard`.
* Click **"Add string item"** / **"Choose File"** under **`files`** to select one or multiple files from your computer.
* Leave `document_ids` and `titles` blank to auto-generate them from the filenames, or provide comma-separated IDs (e.g., `DW-KB-014,DW-KB-015`).
* Click **Execute**.


* **To Replace an Expired Policy File with a New File (e.g. PDF/DOCX/MD):**
* Set **`action`** dropdown to `replace`.
* Upload the new file(s) under **`files`**.
* Put the expired ID in **`old_document_ids`** (e.g., `DW-KB-007`) and the new ID in **`document_ids`** (e.g., `DW-KB-007-V2`).
* Click **Execute**.


* **To Flush, Ingest, or Hot-Reload Without Uploading Files:**
* Simply select `flush`, `ingest`, or `reload` in the **`action`** dropdown, uncheck/leave **`files`** empty, and click **Execute**.