# VaultMind

> **Privacy-aware enterprise knowledge copilot with permission-aware retrieval,
> grounded answers, and verifiable provenance.**

VaultMind is a full-stack demonstration of an enterprise RAG application. It
combines role-based access control, document sensitivity policies, hybrid
semantic/keyword retrieval, local embeddings, and Ollama-powered answer
generation. The included company, people, policies, and financial figures are
entirely fictional.

## Product tour

### Demo video

Add the Loom recording URL here after recording the walkthrough:

**[Watch the VaultMind demo on Loom](PASTE_LOOM_URL_HERE)**

Recommended recording flow:

1. Start the stack and sign in as the HR manager.
2. Ask about remote work and show the cited source.
3. Sign in as the intern and ask about restricted compensation.
4. Show the refusal and explain that unauthorized content is not sent to the
   language model.
5. Open the provenance explanation for the answered request.

### Screenshots

Add application screenshots to `docs/screenshots/` and replace the placeholders
below. The most useful README screenshots are the login screen, an authorized
answer with sources, and a denied-access response.

| Screen | Screenshot |
| --- | --- |
| Authorized, source-grounded answer | `docs/screenshots/authorized-answer.png` |
| Permission denial | `docs/screenshots/denied-access.png` |
| Provenance explanation | `docs/screenshots/provenance.png` |

## Key capabilities

- **Permission-aware RAG:** authorization is applied before context reaches the
  model or the user.
- **Hybrid retrieval:** Qdrant vector search is fused with BM25 keyword search.
- **Local/private inference:** sentence-transformers creates embeddings locally;
  Ollama generates answers on the host machine.
- **Grounded responses:** answers include source labels and a provenance record.
- **Fail-closed behavior:** missing documents, chunks, or invalid identifiers are
  denied rather than exposed.
- **Synthetic demo dataset:** fictional HR, Finance, Engineering, and Legal
  documents span PUBLIC, INTERNAL, CONFIDENTIAL, and RESTRICTED sensitivity.
- **Repeatable setup:** Docker Compose, migrations, health checks, and an
  idempotent demo seed are handled by one PowerShell command.

## Architecture

```mermaid
flowchart LR
  Browser[React frontend] -->|HTTP| API[FastAPI backend]
  API --> Auth[JWT + policy engine]
  API --> Retrieval[Hybrid retrieval]
  Retrieval --> Qdrant[(Qdrant vectors)]
  Retrieval --> Postgres[(PostgreSQL metadata)]
  API --> Ollama[Ollama on host]
  Retrieval --> Embed[MiniLM embeddings]
```

## Technology stack

| Layer | Technology |
| --- | --- |
| Frontend | React 18, Vite, React Router |
| API | FastAPI, Uvicorn, Pydantic |
| Authentication | JWT, Passlib/Bcrypt |
| Database | PostgreSQL, SQLAlchemy, Alembic |
| Retrieval | Qdrant, sentence-transformers, BM25 |
| Generation | Ollama (`llama3.1:latest` by default) |
| Operations | Docker, Docker Compose, PowerShell |
| Testing | Pytest, Vitest, Testing Library |

## Prerequisites

- Windows 10/11 with Docker Desktop and Docker Compose
- Python 3.11+ for local backend development
- Node.js 20+ for local frontend development
- Ollama installed on the host
- The configured Ollama model pulled locally:

```powershell
ollama pull llama3.1:latest
```

## Start the complete demo

From the repository root:

```powershell
Copy-Item .env.example .env
```

Set a unique `JWT_SECRET_KEY` in `.env`, start Ollama, and run:

```powershell
.\run.ps1
```

The launcher builds or recreates the four services, runs database migrations,
waits for PostgreSQL, Qdrant, the embedding model, and Ollama, then seeds the
fictional users and documents. The embedding model downloads only on the first
successful run and is retained in the `vaultmind_hf_cache` Docker volume.

Open:

- **Application:** http://localhost:5173
- **API:** http://localhost:8000
- **Health:** http://localhost:8000/health

Expected health response:

```json
{"status":"ok","database":"ok","llm_mode":"ollama_only","llm":"ok"}
```

Stop the stack:

```powershell
.\run.ps1 -Stop
```

## Demo accounts and scenarios

All accounts below are fictional demo identities.

| Account | Password | Authorized demonstration |
| --- | --- | --- |
| `admin@vaultmind.demo` | `AdminDemo123!` | Full access |
| `hr.manager@vaultmind.demo` | `HrManager123!` | `Can employees work remotely?` |
| `finance.analyst@vaultmind.demo` | `FinanceDemo123!` | `What does the expense policy require?` |
| `engineer@vaultmind.demo` | `EngineerDemo123!` | `What technologies make up the platform?` |
| `legal.counsel@vaultmind.demo` | `LegalDemo123!` | `What does the vendor agreement require?` |
| `intern@vaultmind.demo` | `InternDemo123!` | Ask about restricted compensation to demonstrate denial |

An authorized question returns an answer with source citations. An unauthorized
question returns a refusal and does not expose restricted document text.

## Configuration

Copy `.env.example` to `.env` and review:

- `DATABASE_URL`
- `QDRANT_URL`
- `OLLAMA_BASE_URL`
- `OLLAMA_MODEL`
- `EMBEDDING_MODEL_NAME`
- `JWT_SECRET_KEY`
- `CORS_ALLOW_ORIGINS`

Compose overrides `OLLAMA_BASE_URL` inside Docker to
`http://host.docker.internal:11434`; local tests use `http://localhost:11434`.
On Windows, Ollama must be reachable from Docker. If required, start it with:

```powershell
$env:OLLAMA_HOST="0.0.0.0:11434"
ollama serve
```

## Data and security model

The seed data lives in `sample_data/` and is indexed by
`backend/seed_demo.py`. The seed is idempotent and safe to run repeatedly.
Documents are organized by HR, Finance, Engineering, and Legal departments and
use all four sensitivity levels. No real company or confidential information is
included.

The displayed source percentage is a **relative relevance score** among the
sources returned for one answer. Hybrid retrieval uses Reciprocal Rank Fusion,
whose raw scores are intentionally small; displaying the raw score as a
percentage would misleadingly produce values such as 3%.

## Development and testing

Backend:

```powershell
.\.venv\Scripts\Activate.ps1
pytest backend/tests
```

Frontend:

```powershell
cd frontend
npm test
npm run build
```

## Repository layout

```text
backend/       FastAPI application, migrations, tests, and demo seeder
frontend/      React/Vite application
alembic/       Database migration scripts
sample_data/   Fictional company documents
docker-compose.yml
run.ps1        One-command Windows launcher
```

## License and responsible use

This repository is a demonstration project. Replace all demo secrets and
credentials before any non-demo deployment. Never place real confidential
company information in the included sample-data workflow.
