# Pensieve

**Grounded document Q&A** — a Django app that answers questions from your private docs. Visitors bring their own LLM API key (BYOK); the host only supplies Gemini for embeddings and retrieval. Portfolio demo of RAG, multi-provider chat, and client-side key handling.

> A pensieve holds memories so you can revisit them. This one holds your documents so you can query them.

## Problem

Teams and individuals often have small, private text corpora—policies, protocols, notes—where generic chatbots hallucinate or ignore the source material. Pensieve ingests local `.txt` files, embeds them with Gemini, retrieves the top matching chunks at query time, and injects that context into the user's chosen chat model. You get document-aware answers without uploading your docs to a third-party chat UI or storing user API keys on the server.

## Architecture

```mermaid
flowchart LR
    Browser["Browser\n(sessionStorage BYOK)"]
    Django["Pensieve / Django\n/api/v1/chat/"]
    RAG["RAG pipeline\nretrieve + rank"]
    Embed["Gemini embed\n(gemini-embedding-2)"]
    Chat["ChatProvider\nGemini / OpenAI / OpenRouter"]

    Browser -->|"POST + X-API-Key, X-Provider, X-Model"| Django
    Django --> RAG
    RAG --> Embed
    RAG --> Chat
    Chat --> Django
    Django --> Browser
```

**Flow:** The signed-in web app sends the user message to `POST /api/v1/chat/` with provider headers. Django loads session history from **Postgres**, runs retrieval (Gemini embeddings + **pgvector** cosine distance over stored chunks), builds a system prompt from the top hits, and calls the selected `ChatProvider`. The response and optional source metadata return as JSON; only message text is persisted—never the API key.

Django project package: `pensieve` · App: `chatbot`

## BYOK security model

| Layer | Behavior |
|-------|----------|
| **Browser** | API key, provider, and model live in `sessionStorage` (`byok_api_key`, `byok_provider`, `byok_model`). Cleared when the tab closes. |
| **Transport** | Key sent per request via `X-API-Key` header (along with `X-Provider` and `X-Model`). |
| **Server** | Key is read from headers, passed to the provider adapter, and **never written** to the database, logs, or disk. |

The host **does** hold `GEMINI_API_KEY` in `.env` for document/query embeddings only—that key never leaves the server and is not user-configurable in the UI.

## Providers

| Provider | Default model | API key from | Notes |
|----------|---------------|--------------|-------|
| **Gemini** | `gemini-2.5-flash` | [Google AI Studio](https://aistudio.google.com/app/apikey) | Native Google GenAI SDK |
| **OpenAI** | `gpt-4o-mini` | [OpenAI Platform](https://platform.openai.com/api-keys) | OpenAI-compatible chat completions |
| **OpenRouter** | `openai/gpt-4o-mini` | [OpenRouter](https://openrouter.ai/keys) | Same adapter, routed via OpenRouter base URL |

**Embeddings:** Always **Gemini** (`gemini-embedding-2`) using the server `GEMINI_API_KEY`, regardless of chat provider. Chunks are stored in **Postgres** with **pgvector** (`vector(3072)`); ingest (`ingest_docs.py`) and query-time retrieval both use this key.

## Quick start (local)

**Prerequisites:** Python 3.13+, Docker (for Postgres + pgvector), a Gemini API key (required for RAG), and a chat key from any supported provider.

```bash
git clone <repo-url> && cd pensieve
cd services/backend && uv sync && cd ../..

cp env/backend/.env.example .env
# Edit .env: set GEMINI_API_KEY and DJANGO_SECRET_KEY
# DATABASE_URL uses Compose Postgres on host port 5434

docker compose up -d db          # pgvector/pgvector:pg16
python run.py migrate
cd services/backend
uv run python ingest_docs.py
uv run python manage.py runserver 8001
```

Open [http://127.0.0.1:8001](http://127.0.0.1:8001), open **Settings**, paste your chat API key, pick a provider, and ask a question.

## MCP tools

Pensieve includes a tool registry (`/tools` in the SPA, `/api/v1/tools/` on the API).

- **Builtin:** `pensieve_mcp` (mcp 2.x `MCPServer`, FastMCP-style) exposes
  `pensieve_search_documents` over stdio (`python -m tools.pensieve_mcp`).
- **External:** Admins can add other stdio MCP servers (command + args + env).
  Example — register a local weather FastMCP/MCPServer:

```bash
# From the Tools page (admin), or POST /api/v1/tools/servers/
# name: weather
# command: uv
# args: ["--directory","/absolute/path/to/weather","run","weather.py"]
# then Discover
```

Enabled tools are available to Gemini chat turns (function-calling loop). Env
values are encrypted at rest and never returned by the API.

## Docker (app + DB)

```bash
cp env/backend/.env.example .env   # set GEMINI_API_KEY and DJANGO_SECRET_KEY
docker compose up --build
```

Compose starts Postgres (pgvector), Redis, and the web app. The container runs
migrations and serves on [http://localhost:8001](http://localhost:8001).
Host ports are **5434** for Postgres and **6380** for Redis.

## API keys

| Key | Who provides | Purpose |
|-----|--------------|---------|
| `GEMINI_API_KEY` | **Host** (`.env`) | Embed documents at ingest; embed queries at chat time |
| Chat API key | **User** (browser Settings) | LLM completion only—Gemini, OpenAI, or OpenRouter |

Get keys:

- **Gemini (host + optional chat):** [Google AI Studio](https://aistudio.google.com/app/apikey)
- **OpenAI (chat):** [platform.openai.com/api-keys](https://platform.openai.com/api-keys)
- **OpenRouter (chat):** [openrouter.ai/keys](https://openrouter.ai/keys)

## Evaluation

Golden-set retrieval eval lives in `evals/`:

```bash
./venv/bin/python ingest_docs.py
./venv/bin/python evals/run_eval.py
```

`evals/golden_qa.json` defines questions against `documents/spaceship_protocol.txt`. The script prints a per-question table and exits non-zero if positive retrieval hit rate falls below 80%.

**Known limitations** (chunking, scale, hallucination, citations): see [evals/FAILURES.md](evals/FAILURES.md).

## Cost model

- **Host pays:** Gemini embedding calls for ingest and every user query (server `GEMINI_API_KEY`).
- **User pays:** Chat completions on their chosen provider, billed to the key they paste in Settings.

For a public demo, keep the corpus small and rate-limit chat (`CHAT_RATE_LIMIT` in `.env`) so embedding cost stays bounded.

## Deploy (EC2 + GHCR)

App images are published to GHCR on every push to `main` (`.github/workflows/publish-ghcr.yml`):

- `ghcr.io/ashish4895/pensieve-backend` (API + Celery worker/beat via `entrypoint`)
- `ghcr.io/ashish4895/pensieve-nginx`

Tags: `latest` and `sha-<short>`. After the first publish, set each package visibility to **Public** (GitHub → Packages) so the EC2 host can pull without `docker login`. If packages stay private, create a read-only PAT and run `docker login ghcr.io` on the instance.

### Run / update on the EC2 host (recommended)

Prefer this path. Keep the instance security group **SSH (22) limited to your IP** (or closed entirely once you move to SSM). Do **not** open `0.0.0.0/0` on port 22 just to unblock GitHub Actions.

On the host (Docker + Compose, enough disk, clone at `~/pensieve`, `.env` already configured):

```bash
cd ~/pensieve
git pull --ff-only origin main
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d
docker compose -f docker-compose.prod.yml ps
```

Every published port is bound to `127.0.0.1`, so nothing in the stack is reachable from outside the host. Run a reverse proxy with TLS on the host (ports 80/443) that forwards to `http://127.0.0.1:8080`, including the WebSocket upgrade headers for `/ws/`.

Point `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, and `CSRF_TRUSTED_ORIGINS` at the public URL served by that proxy (e.g. `https://<your-domain>`). Optional pin: `PENSIVE_IMAGE_TAG=sha-abcdef1`.

If the public IP changes after stop/start (no Elastic IP), update DNS / your bookmarks and any stored `EC2_HOST` value.

Local development still uses `docker compose up --build` (build from `docker/*`).

### Auto-deploy workflow (optional, SSH-based)

`.github/workflows/deploy-ec2.yml` SSHs after a successful **Publish GHCR** on `main` (or via Actions → Deploy EC2 → Run workflow) and runs the same pull/up.

Required secrets: `EC2_HOST`, `EC2_USER`, `EC2_SSH_KEY` (PEM).

**Limitation:** that job needs inbound TCP 22 from GitHub-hosted runners. Allowlisting Actions IPs is brittle; opening SSH to the world is insecure. With SSH locked to your IP, expect `dial tcp …:22: i/o timeout` from Deploy EC2 — that is expected; use the host commands above instead.

**Follow-up (not implemented yet):** replace SSH deploy with AWS SSM Run Command (no inbound 22) or a self-hosted runner on the instance so auto-deploy stays secure.

## Screenshots

<!-- Replace with actual screenshots when deploying -->

| Chat UI | Settings (BYOK) |
|---------|-----------------|
| ![Chat interface placeholder](docs/screenshots/chat.png) | ![Settings panel placeholder](docs/screenshots/settings.png) |

> Placeholder paths—add captures under `docs/screenshots/` before publishing.

## API reference

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/chat/` | POST | Send message; requires sign-in and `X-API-Key`, optional `X-Provider`, `X-Model` |
| `/api/v1/chat/history/` | GET | Your messages in a session |
| `/api/v1/chat/clear/` | POST | Clear your messages in a session |
| `/api/v1/tools/` | GET | List enabled tools + personal preferences |
| `/api/v1/tools/servers/` | GET/POST | List/create MCP servers (admin+) |
| `/api/v1/tools/servers/{id}/discover/` | POST | Discover tools from an MCP server (admin+) |

## License & disclaimer

Personal portfolio / learning project—not production software. Provided **as-is** with no warranty. Use at your own risk; review provider terms and never commit `.env` or real API keys. Not affiliated with Google, OpenAI, OpenRouter, or Wizarding World / Harry Potter IP—the name is used metaphorically.
