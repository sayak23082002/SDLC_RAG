### 1. Uvicorn Launch Commands (PowerShell)

**For Local Development (with auto-reload):**

```powershell
$env:DEFAULT_APPLICATION="digital_withdrawal"
uv run uvicorn rag.api:app --host 192.168.29.237 --port 8000 --reload

```

*(Or without `uv`: `python -m uvicorn rag.api:app --host 192.168.29.237 --port 8000 --reload`)*

**Terminal 1: Start the Standalone ChromaDB Server on Port 8001**

```powershell
uv run chroma run --path ./chroma_data --host 192.168.29.237 --port 8001

```

**Terminal 2: Point `CHROMA_PORT` to `8001` and Start Your 4-Worker FastAPI Server on Port 8000**

```powershell
$env:DEFAULT_APPLICATION="digital_withdrawal"
$env:CHROMA_MODE="http"
$env:CHROMA_HOST="192.168.29.237"
$env:CHROMA_PORT="8001"
uv run uvicorn rag.api:app --host 192.168.29.237 --port 8000 --workers 4 --no-access-log

```


* If `CHROMA_MODE=persistent` (Local SQLite Storage):
Keep `--workers 1` so multiple OS processes do not contend over the embedded Chroma SQLite file lock:


```powershell
$env:DEFAULT_APPLICATION="digital_withdrawal"
$env:CHROMA_MODE="persistent"
uv run uvicorn rag.api:app --host 192.168.29.237 --port 8000 --workers 1

```

### Step-by-Step Docker Execution Process (PowerShell)

**Step 1: Ensure Ollama on Windows Accepts Container Connections**
By default, Ollama on Windows binds only to `127.0.0.1`. Set `OLLAMA_HOST=0.0.0.0` in your Windows User Environment Variables and restart Ollama so Docker (`host.docker.internal`) can reach port `11434`.

**Step 2: Build and Start the Containers**
From `D:\sdlc-rag`, run:

```powershell
docker compose up -d --build

```

* **ChromaDB** is now running internally on `chromadb:8000` (and reachable from Windows at `http://localhost:8001`).
* **FastAPI (`rag-api`)** is running with **4 Linux workers** at `http://localhost:8000` (or `[http://192.168.29.237:8000](http://192.168.29.237:8000)` on your LAN).

**Step 3: Trigger Initial Ingestion Inside the Container**
You can either call the `/v1/rag/ingest` HTTP endpoint from PowerShell or run your CLI directly inside the running container:

* **Option A (Via HTTP API from PowerShell):**
```powershell
Invoke-RestMethod -Uri "http://localhost:8000/v1/rag/ingest" `
  -Method Post `
  -ContentType "application/json" `
  -Body '{"rebuild": true, "confirm_collection": "digital_withdrawal"}' | ConvertTo-Json -Depth 5

```


* **Option B (Via CLI inside the Docker container):**
```powershell
docker exec -it sel-sdlc-rag-api uv run python -m rag.cli rebuild --application digital_withdrawal --confirm-collection digital_withdrawal

```



**Step 4: View Logs or Stop the Stack**

```powershell
# Stream live logs from the 4-worker RAG API
docker compose logs -f rag-api

# Stop containers (data remains safe in ./chroma_data and ./applications)
docker compose down

```


* **`--workers 4` (Multi-Process Parallelism):** Spawns 4 independent Python OS processes behind a single master socket to handle incoming requests concurrently across multiple CPU cores. Because Python has a Global Interpreter Lock (GIL) and your RAG endpoints perform synchronous work (CPU text chunking, metadata validation, and `httpx.Client` calls), a single worker can get blocked if multiple SDLC agents (`SDLC-01` through `SDLC-05`) query at the exact same time. Running 4 workers allows 4 requests to execute simultaneously. (Note: Only use `--workers > 1` when `CHROMA_MODE=http`; if using `CHROMA_MODE=persistent`, keep `--workers 1` so multiple processes do not fight over the local SQLite file lock).


* **`--no-access-log` (Disables Per-Request Console I/O):** Stops Uvicorn from formatting and printing a `200 OK` access log line (e.g., `INFO: 192.168.29.237:54321 - "POST /v1/rag/retrieve HTTP/1.1" 200 OK`) to standard output on every single HTTP request. In production, synchronous console/stdout logging on every request adds measurable latency under load (and in PowerShell, prevents `stderr`/`stdout` buffer clutter), while still keeping startup, warning, and error/exception logs active. If you want to see every incoming request in your terminal during testing, simply omit `--no-access-log`.