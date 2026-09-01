# 🔐 VaultMind

<div align="center">

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue)](https://www.python.org/downloads/)
[![Node.js 20+](https://img.shields.io/badge/Node.js-20%2B-green)](https://nodejs.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115.0-009688?style=flat&logo=fastapi)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-18.3.1-61DAFB?style=flat&logo=react)](https://reactjs.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat&logo=docker)](https://www.docker.com/)

> **Privacy-aware enterprise knowledge copilot with permission-aware retrieval,  
> grounded answers, and verifiable provenance.**
> 
> A full-stack demonstration of enterprise RAG (Retrieval-Augmented Generation) with  
> role-based access control, document sensitivity policies, hybrid retrieval, and local inference.

[Features](#-features) • [Architecture](#-system-architecture) • [Quick Start](#-quick-start) • [Demo Accounts](#-demo-accounts) • [Development](#-development-guide)

</div>

---

## 📖 Overview

**VaultMind** is a production-grade reference implementation demonstrating how to build privacy-aware AI systems for enterprise environments. It combines:

- 🔐 **Role-Based Access Control (RBAC)** with permission-aware retrieval
- 🤖 **Hybrid Semantic + Keyword Search** for accurate document retrieval
- 🏠 **Local, Private Inference** (no data leaves your infrastructure)
- ✅ **Grounded, Verifiable Answers** with source attribution and provenance tracking
- 📋 **Fail-Closed Security** (missing documents are denied, not exposed)
- 📊 **Synthetic Enterprise Dataset** (HR, Finance, Engineering, Legal documents)

> **⚠️ Disclaimer:** This is a demonstration project. All company names, people, policies, and financial figures are entirely fictional. Replace all demo secrets and credentials before any production deployment.

---

## ✨ Features

<table>
<tr>
<td width="50%">

### 🔐 Security & Access Control
- **JWT-based Authentication** with bcrypt password hashing
- **Permission-aware RAG** - authorization applied before LLM context
- **Sensitivity-level Document Classification** (PUBLIC, INTERNAL, CONFIDENTIAL, RESTRICTED)
- **Fail-Closed Behavior** - missing/unauthorized documents never exposed to users or LLM
- **Audit Logging** - all retrieval and generation events tracked

</td>
<td width="50%">

### 🧠 Advanced Retrieval
- **Hybrid Search** - Qdrant vector search + BM25 keyword search fused via Reciprocal Rank Fusion
- **Local Embeddings** - sentence-transformers (MiniLM) runs locally
- **Semantic Understanding** - embeddings capture meaning, not just keywords
- **Configurable Sensitivity Policies** - per-role document access rules
- **Chunk-Level Retrieval** - granular relevance scoring per document chunk

</td>
</tr>
<tr>
<td width="50%">

### 🤖 Inference & Generation
- **Ollama-Powered Generation** - llama3.1 (configurable) runs locally
- **Private Answer Generation** - no API calls to external LLM services
- **Grounded Responses** - answers include source citations and relevance scores
- **Provenance Tracking** - full explanation of why answers were/weren't generated
- **No Context Leakage** - unauthorized documents never sent to LLM

</td>
<td width="50%">

### 🚀 Operations & Deployment
- **One-Command Startup** - PowerShell launcher handles setup, migrations, seeding
- **Docker Compose** - reproducible multi-service deployment
- **Database Migrations** - Alembic for version-controlled schema evolution
- **Health Checks** - database, embeddings, LLM readiness verified
- **Idempotent Seeding** - safe to run repeatedly without duplication

</td>
</tr>
</table>

---

## 🏗️ System Architecture

### High-Level Data Flow

```mermaid
flowchart TB
    subgraph "Client Layer"
        Browser["🌐 React Frontend<br/>(Vite + React Router)"]
    end
    
    subgraph "API Gateway"
        FastAPI["⚡ FastAPI Server<br/>(Uvicorn)"]
    end
    
    subgraph "Authentication & Authorization"
        JWT["🔑 JWT Token Validation<br/>(python-jose)"]
        Policy["📋 Policy Engine<br/>(Role-based rules)"]
    end
    
    subgraph "Retrieval Pipeline"
        direction TB
        Embed["🧬 Embedding Service<br/>(sentence-transformers)"]
        VectorDB["📊 Vector Database<br/>(Qdrant)"]
        TextDB["📚 Metadata Store<br/>(PostgreSQL)"]
        BM25["🔍 Keyword Search<br/>(BM25)"]
        RRF["🔗 Fusion Layer<br/>(Reciprocal Rank Fusion)"]
    end
    
    subgraph "Generation Pipeline"
        Guardrails["🛡️ Guardrails<br/>(Safety checks)"]
        LLM["🤖 LLM Service<br/>(Ollama + llama3.1)"]
    end
    
    subgraph "Observability"
        Audit["📝 Audit Log<br/>(PostgreSQL)"]
        Explain["💡 Explanation Engine<br/>(Provenance)"]
    end
    
    Browser -->|HTTP/HTTPS| FastAPI
    FastAPI --> JWT
    FastAPI --> Policy
    FastAPI -->|User Query| Embed
    Embed -->|Embedding Vector| VectorDB
    FastAPI -->|Query Text| BM25
    VectorDB --> RRF
    BM25 --> RRF
    Policy -->|Filtered Results| RRF
    RRF -->|Top-K Chunks| TextDB
    TextDB -->|Authorized Context| Guardrails
    Guardrails -->|Safe Context| LLM
    LLM -->|Generated Answer| Explain
    Explain -->|Answer + Sources| FastAPI
    FastAPI -->|Result| Browser
    FastAPI --> Audit
    LLM --> Audit
```

### Component Details

#### **1. Frontend Layer**
```
📦 React 18 + Vite
├── 🔑 Authentication Module
│   ├── Login/Register flows
│   ├── JWT token management
│   └── Session persistence
├── 💬 Chat Interface
│   ├── Query input
│   ├── Streaming response display
│   └── Source attribution visualization
├── 📄 Document Viewer
│   ├── Source highlighting
│   ├── Permission indicators
│   └── Metadata display
└── 🎨 State Management
    ├── React Context API
    └── Local storage for tokens
```

**Technologies:**
- **React 18.3.1** - UI framework
- **Vite 5.4.8** - build tool & dev server
- **React Router 6.26.2** - client-side routing
- **Vitest 2.1.1** - unit testing

---

#### **2. API Layer (FastAPI)**
```
🌐 FastAPI Application (port 8000)
├── 🔐 /auth
│   ├── POST /login - JWT token generation
│   ├── POST /register - user creation
│   ├── POST /refresh - token refresh
│   └── POST /logout - session termination
├── 💬 /api/v1/query
│   ├── POST /ask - submit query with hybrid retrieval
│   ├── GET /history - user query history
│   └── GET /sources/:id - retrieve full source document
├── 📊 /api/v1/admin
│   ├── GET /users - user management
│   ├── GET /documents - document management
│   └── POST /resync - re-index documents
├── 🏥 /health
│   └── GET - system health check
└── 📖 /docs
    └── Interactive Swagger API documentation
```

**Key Dependencies:**
- **FastAPI 0.115.0** - async web framework
- **Uvicorn 0.30.6** - ASGI server
- **Pydantic 2.9.2** - data validation & settings
- **python-jose[cryptography]** - JWT handling
- **passlib[bcrypt]** - password hashing
- **sqlalchemy 2.0.35** - ORM

---

#### **3. Database Layer**

##### **PostgreSQL Schema**

```sql
┌──────────────────────────────────────┐
│         DATABASE SCHEMA              │
├──────────────────────────────────────┤
│ users                                │
├──────────────────────────────────────┤
│ ✓ id (PK)                            │
│ ✓ email (UNIQUE)                     │
│ ✓ username                           │
│ ✓ hashed_password                    │
│ ✓ full_name                          │
│ ✓ department                         │
│ ✓ is_active                          │
│ ✓ created_at                         │
│ ✓ updated_at                         │
└──────────────────────────────────────┘
         ↓ has many
┌──────────────────────────────────────┐
│         roles                        │
├──────────────────────────────────────┤
│ ✓ id (PK)                            │
│ ✓ user_id (FK)                       │
│ ✓ role_name (ENUM)                   │
│ ✓ assigned_at                        │
└──────────────────────────────────────┘
         ↓ has many
┌──────────────────────────────────────┐
│    role_permissions                  │
├──────────────────────────────────────┤
│ ✓ id (PK)                            │
│ ✓ role_id (FK)                       │
│ ✓ sensitivity_level                  │
│ ✓ department_access                  │
└──────────────────────────────────────┘

┌──────────────────────────────────────┐
│       documents                      │
├──────────────────────────────────────┤
│ ✓ id (PK)                            │
│ ✓ title                              │
│ ✓ file_path                          │
│ ✓ department                         │
│ ✓ sensitivity (ENUM)                 │
│ ✓ created_at                         │
│ ✓ updated_at                         │
│ ✓ is_indexed                         │
└──────────────────────────────────────┘
         ↓ has many
┌──────────────────────────────────────┐
│       document_chunks                │
├──────────────────────────────────────┤
│ ✓ id (PK)                            │
│ ✓ document_id (FK)                   │
│ ✓ chunk_text                         │
│ ✓ chunk_index                        │
│ ✓ vector_id (FK → Qdrant)            │
│ ✓ metadata                           │
│ ✓ created_at                         │
└──────────────────────────────────────┘

┌──────────────────────────────────────┐
│       query_logs                     │
├──────────────────────────────────────┤
│ ✓ id (PK)                            │
│ ✓ user_id (FK)                       │
│ ✓ query_text                         │
│ ✓ was_answered                       │
│ ✓ num_sources_retrieved              │
│ ✓ response_time_ms                   │
│ ✓ timestamp                          │
└──────────────────────────────────────┘

┌──────────────────────────────────────┐
│      audit_logs                      │
├──────────────────────────────────────┤
│ ✓ id (PK)                            │
│ ✓ user_id (FK)                       │
│ ✓ action (ENUM)                      │
│ ✓ resource_type                      │
│ ✓ resource_id                        │
│ ✓ status (success/denied/error)      │
│ ✓ details                            │
│ ✓ timestamp                          │
└──────────────────────────────────────┘
```

**Tools:**
- **PostgreSQL 15** - relational database
- **SQLAlchemy 2.0** - Python ORM
- **Alembic 1.13.2** - database migrations
- **psycopg2-binary** - PostgreSQL adapter

---

#### **4. Retrieval Engine**

##### **Hybrid Search Architecture**

```
User Query
    ↓
┌─────────────────────────────────────┐
│  SEMANTIC RETRIEVAL PATH            │
│  ─────────────────────────────────  │
│  1. Query Embedding                 │
│     └→ sentence-transformers        │
│        (MiniLM-L6-v2 local model)   │
│  2. Vector Search                   │
│     └→ Qdrant (cosine similarity)   │
│  3. Top-K Results (default: 10)    │
└─────────────────────────────────────┘
    ↓
    ├─→ Score: 0.89, 0.76, 0.65, ...
    │
    ├─────────────────────────────────────┐
    │  KEYWORD RETRIEVAL PATH             │
    │  ─────────────────────────────────  │
    │  1. BM25 Scoring                    │
    │     └→ rank-bm25 library            │
    │  2. TF-IDF Term Matching            │
    │  3. Top-K Results (default: 10)    │
    └─────────────────────────────────────┘
    ↓
    ├─→ Score: 8.3, 6.2, 4.1, ...
    │
    ├─────────────────────────────────────┐
    │  FUSION: Reciprocal Rank Fusion     │
    │  ─────────────────────────────────  │
    │  RRF(d) = Σ 1/(60 + rank_d)         │
    │                                     │
    │  Normalize semantic + keyword       │
    │  scores independently, then blend   │
    │  with equal weighting (50/50)       │
    └─────────────────────────────────────┘
    ↓
    ├─→ Fused Score: 0.92, 0.81, 0.73, ...
    │
    ├─────────────────────────────────────┐
    │  AUTHORIZATION FILTERING            │
    │  ─────────────────────────────────  │
    │  Check each chunk against:          │
    │  1. User department access          │
    │  2. Sensitivity level permission    │
    │  3. Document-specific ACLs          │
    │  4. Temporal restrictions           │
    └─────────────────────────────────────┘
    ↓
    ├─→ Authorized Chunks: Top-K safe results
    │
    └─→ Send to LLM for answer generation
```

**Retrieval Technologies:**
- **Qdrant 1.11.3** - vector database (containers: 512 dims, cosine metric)
- **sentence-transformers 3.1.1** - local embedding generation
- **rank-bm25 0.2.2** - keyword search scoring
- **PyTorch 2.5.1+cpu** - neural computation backend

**Embedding Model:**
- **all-MiniLM-L6-v2** (22M parameters)
  - 384-dimensional embeddings
  - Lightweight for CPU execution
  - Downloads on first run to `vaultmind_hf_cache` volume
  - Cached automatically for subsequent runs

---

#### **5. Generation & Answer Pipeline**

```
Authorized Context Chunks
    ↓
┌──────────────────────────────────────┐
│  PROMPT CONSTRUCTION                 │
│  ──────────────────────────────────  │
│  • System: "You are an enterprise"   │
│            "knowledge assistant..."  │
│  • Context: Top authorized chunks    │
│  • Query: User's original question   │
│  • Format: Instruct + few-shot       │
└──────────────────────────────────────┘
    ↓
┌──────────────────────────────────────┐
│  GUARDRAILS                          │
│  ──────────────────────────────────  │
│  • Input validation                  │
│  • Prompt injection detection        │
│  • Context relevance threshold       │
│  • Output safety checks              │
└──────────────────────────────────────┘
    ↓
┌──────────────────────────────────────┐
│  LLM INFERENCE (Ollama)              │
│  ──────────────────────────────────  │
│  • Model: llama3.1 (or configured)   │
│  • Temperature: 0.3 (deterministic)  │
│  • Max tokens: 1024                  │
│  • Host-only execution (not cloud)   │
└──────────────────────────────────────┘
    ↓
┌──────────────────────────────────────┐
│  PROVENANCE & EXPLANATION            │
│  ──────────────────────────────────  │
│  • Retrieved source chunks           │
│  • Relevance scores per source       │
│  • Authorization decisions logged    │
│  • Sensitivity levels disclosed      │
│  • Retrieval timestamps              │
└──────────────────────────────────────┘
    ↓
Return to User: Answer + Sources + Metadata
```

**Generation Technologies:**
- **Ollama** - local LLM runtime (llama3.1:latest by default)
- **llama3.1** - 8B parameter instruction-tuned model
- **python-jose** - JWT token validation for API security

---

#### **6. Security & Policy Engine**

```
┌─────────────────────────────────────────────┐
│     POLICY-BASED ACCESS CONTROL             │
├─────────────────────────────────────────────┤
│                                             │
│  Sensitivity Levels (Hierarchical):         │
│  ─────────────────────────────────────      │
│  1. PUBLIC                                  │
│     └─→ Accessible to all authenticated    │
│  2. INTERNAL                                │
│     └─→ Requires dept membership or INTERNAL│
│  3. CONFIDENTIAL                            │
│     └─→ Restricted to specific roles       │
│  4. RESTRICTED                              │
│     └─→ Only C-level executives            │
│                                             │
│  Permission Resolution:                    │
│  ─────────────────────────────────────     │
│  For each document chunk:                  │
│  1. Check user's department                │
│  2. Check user's highest role              │
│  3. Intersect with sensitivity level       │
│  4. Apply custom policies                  │
│  5. Decide: ALLOW / DENY                   │
│                                             │
│  Fail-Closed Guarantee:                    │
│  ─────────────────────────────────────     │
│  • Unknown documents → DENY                 │
│  • Missing permissions → DENY               │
│  • Ambiguous policies → DENY                │
│  • Denied documents NEVER sent to LLM       │
│                                             │
└─────────────────────────────────────────────┘
```

---

#### **7. Observability & Audit**

```
All Operations Logged to audit_logs Table
├── Authentication Events
│   └─ Login, logout, token refresh
├── Retrieval Events
│   └─ Queries, results returned, filtering decisions
├── Generation Events
│   └─ LLM calls, model outputs, errors
├── Authorization Events
│   └─ Permission checks, denials with reasons
├── Administrative Events
│   └─ Document indexing, user management
└── Error Events
    └─ Exceptions, malformed inputs, timeouts

Example Audit Entry:
{
  "user_id": "user_123",
  "action": "DOCUMENT_RETRIEVAL",
  "resource_type": "document_chunk",
  "status": "success",
  "details": {
    "query": "What is the revenue?",
    "chunks_retrieved": 5,
    "chunks_authorized": 2,
    "chunks_denied": 3,
    "reason_denied": "CONFIDENTIAL sensitivity + intern role"
  },
  "timestamp": "2026-09-01T20:10:58Z"
}
```

---

## 🛠️ Technology Stack

<table>
<tr>
<th colspan="4" style="text-align: center;">Complete Technology Ecosystem</th>
</tr>
<tr>
<th>Layer</th>
<th>Component</th>
<th>Technology</th>
<th>Version</th>
</tr>
<tr>
<td rowspan="3"><strong>Frontend</strong></td>
<td>UI Framework</td>
<td>React</td>
<td>18.3.1</td>
</tr>
<tr>
<td>Build Tool</td>
<td>Vite</td>
<td>5.4.8</td>
</tr>
<tr>
<td>Routing</td>
<td>React Router DOM</td>
<td>6.26.2</td>
</tr>
<tr>
<td rowspan="5"><strong>Backend API</strong></td>
<td>Web Framework</td>
<td>FastAPI</td>
<td>0.115.0</td>
</tr>
<tr>
<td>ASGI Server</td>
<td>Uvicorn</td>
<td>0.30.6</td>
</tr>
<tr>
<td>Data Validation</td>
<td>Pydantic</td>
<td>2.9.2</td>
</tr>
<tr>
<td>Config Management</td>
<td>pydantic-settings</td>
<td>2.5.2</td>
</tr>
<tr>
<td>Email Validation</td>
<td>email-validator</td>
<td>2.2.0</td>
</tr>
<tr>
<td rowspan="3"><strong>Authentication</strong></td>
<td>JWT Handling</td>
<td>python-jose[cryptography]</td>
<td>3.3.0</td>
</tr>
<tr>
<td>Password Hashing</td>
<td>passlib[bcrypt]</td>
<td>1.7.4</td>
</tr>
<tr>
<td>Form Parsing</td>
<td>python-multipart</td>
<td>0.0.9</td>
</tr>
<tr>
<td rowspan="4"><strong>Database</strong></td>
<td>Relational DB</td>
<td>PostgreSQL</td>
<td>15</td>
</tr>
<tr>
<td>ORM</td>
<td>SQLAlchemy</td>
<td>2.0.35</td>
</tr>
<tr>
<td>Migrations</td>
<td>Alembic</td>
<td>1.13.2</td>
</tr>
<tr>
<td>DB Driver</td>
<td>psycopg2-binary</td>
<td>2.9.9</td>
</tr>
<tr>
<td rowspan="4"><strong>Retrieval</strong></td>
<td>Vector DB</td>
<td>Qdrant</td>
<td>1.11.3</td>
</tr>
<tr>
<td>Embeddings</td>
<td>sentence-transformers</td>
<td>3.1.1</td>
</tr>
<tr>
<td>Keyword Search</td>
<td>rank-bm25</td>
<td>0.2.2</td>
</tr>
<tr>
<td>Neural Backend</td>
<td>PyTorch (CPU)</td>
<td>2.5.1+cpu</td>
</tr>
<tr>
<td rowspan="2"><strong>Generation</strong></td>
<td>LLM Runtime</td>
<td>Ollama</td>
<td>latest</td>
</tr>
<tr>
<td>Default Model</td>
<td>llama3.1</td>
<td>8B params</td>
</tr>
<tr>
<td rowspan="3"><strong>Operations</strong></td>
<td>Containerization</td>
<td>Docker</td>
<td>latest</td>
</tr>
<tr>
<td>Orchestration</td>
<td>Docker Compose</td>
<td>3.9+</td>
</tr>
<tr>
<td>Shell Scripting</td>
<td>PowerShell</td>
<td>7.0+</td>
</tr>
<tr>
<td rowspan="4"><strong>Testing</strong></td>
<td>Backend Tests</td>
<td>pytest</td>
<td>8.3.3</td>
</tr>
<tr>
<td>Frontend Tests</td>
<td>Vitest</td>
<td>2.1.1</td>
</tr>
<tr>
<td>Component Tests</td>
<td>@testing-library/react</td>
<td>16.0.1</td>
</tr>
<tr>
<td>HTTP Client</td>
<td>httpx</td>
<td>0.27.2</td>
</tr>
<tr>
<td rowspan="3"><strong>Data Processing</strong></td>
<td>PDF Parsing</td>
<td>pypdf</td>
<td>5.0.1</td>
</tr>
<tr>
<td>YAML Parsing</td>
<td>PyYAML</td>
<td>6.0.2</td>
</tr>
<tr>
<td>Configuration</td>
<td>python-dotenv</td>
<td>1.0.1</td>
</tr>
</table>

---

## 📋 Prerequisites

### System Requirements

| Component | Requirement | Notes |
|-----------|-------------|-------|
| **Operating System** | Windows 10/11 | WSL2 with Docker Desktop recommended |
| **Docker** | Docker Desktop 4.0+ | Includes Docker Compose |
| **Python** | 3.11 or higher | For local backend development |
| **Node.js** | 20+ with npm | For local frontend development |
| **Ollama** | Latest version | Must be installed on host machine |
| **Disk Space** | ~15GB | For Docker images and model cache |
| **RAM** | 8GB minimum | 16GB+ recommended for smooth inference |

### Pre-Installation Checklist

```powershell
# Check Docker installation
docker --version
docker-compose --version

# Check Python installation
python --version

# Check Node.js installation
node --version
npm --version

# Verify Ollama is installed
ollama --version

# Pull the default LLM model (takes a few minutes)
ollama pull llama3.1:latest
```

### Ollama Configuration for Docker

On Windows, Docker containers cannot directly reach localhost. Configure Ollama to be accessible:

```powershell
# Start Ollama with accessible host binding (run once)
$env:OLLAMA_HOST="0.0.0.0:11434"
ollama serve

# In another terminal, verify connectivity
curl http://localhost:11434/api/tags
```

---

## 🚀 Quick Start Guide

### Step 1: Clone & Configure Repository

```powershell
# Clone the repository
git clone https://github.com/Riyaan28/VaultMind.git
cd VaultMind

# Copy environment template
Copy-Item .env.example .env

# Open .env and set a strong JWT_SECRET_KEY
# (or let the launcher auto-generate one)
```

### Step 2: Verify Prerequisites

```powershell
# Run the pre-flight check script
& ".\scripts\verify-setup.ps1"

# Expected output:
# ✓ Docker available
# ✓ Docker Compose available
# ✓ Python 3.11+ available
# ✓ Node.js 20+ available
# ✓ Ollama running
```

### Step 3: Start the Complete Stack

```powershell
# From repository root, run the launcher
.\run.ps1

# Expected operations:
# 1. Builds Docker images
# 2. Starts PostgreSQL, Qdrant, embedding service
# 3. Runs database migrations
# 4. Seeds demo users and documents
# 5. Verifies all services are healthy
```

### Step 4: Access the Application

Once the launcher reports success:

| Service | URL | Purpose |
|---------|-----|---------|
| **Frontend Application** | http://localhost:5173 | React chat interface |
| **API Server** | http://localhost:8000 | FastAPI with Swagger docs |
| **Health Check** | http://localhost:8000/health | System status endpoint |
| **API Docs** | http://localhost:8000/docs | Interactive Swagger UI |

### Step 5: Login & Test

```powershell
# Open browser and navigate to http://localhost:5173
# Use demo credentials (see Demo Accounts section below)
# Try asking: "Can employees work remotely?"
```

### Stopping the Stack

```powershell
# Stop all services cleanly
.\run.ps1 -Stop

# Or manually stop Docker Compose
docker-compose down

# To remove all data and volumes (fresh start)
docker-compose down -v
```

---

## 🎭 Demo Accounts & Scenarios

All accounts are **fictional demo identities**. Use these to explore role-based access control.

<table>
<tr>
<th>Account</th>
<th>Password</th>
<th>Department</th>
<th>Access Level</th>
<th>Try This Query</th>
</tr>
<tr>
<td><code>admin@vaultmind.demo</code></td>
<td><code>AdminDemo123!</code></td>
<td>Administration</td>
<td>🟢 Full System Access</td>
<td><i>"What is the complete financial summary?"</i></td>
</tr>
<tr>
<td><code>hr.manager@vaultmind.demo</code></td>
<td><code>HrManager123!</code></td>
<td>Human Resources</td>
<td>🟡 Department + INTERNAL</td>
<td><i>"Can employees work remotely?"</i></td>
</tr>
<tr>
<td><code>finance.analyst@vaultmind.demo</code></td>
<td><code>FinanceDemo123!</code></td>
<td>Finance</td>
<td>🟡 Department + INTERNAL</td>
<td><i>"What does the expense policy require?"</i></td>
</tr>
<tr>
<td><code>engineer@vaultmind.demo</code></td>
<td><code>EngineerDemo123!</code></td>
<td>Engineering</td>
<td>🟡 Department + INTERNAL</td>
<td><i>"What technologies make up the platform?"</i></td>
</tr>
<tr>
<td><code>legal.counsel@vaultmind.demo</code></td>
<td><code>LegalDemo123!</code></td>
<td>Legal</td>
<td>🟡 Department + INTERNAL</td>
<td><i>"What does the vendor agreement require?"</i></td>
</tr>
<tr>
<td><code>intern@vaultmind.demo</code></td>
<td><code>InternDemo123!</code></td>
<td>Engineering</td>
<td>🔴 PUBLIC Only</td>
<td><i>"What compensation do executives receive?"</i> (Will be denied)</td>
</tr>
</table>

### Permission Resolution Examples

#### ✅ Authorized Scenario: HR Manager

```
User: hr.manager@vaultmind.demo (Department: HR)
Query: "Can employees work remotely?"

Retrieval Process:
1. Find matching chunks in documents
2. Check sensitivity levels:
   - PUBLIC ✓ (always allowed)
   - INTERNAL ✓ (HR can access)
   - CONFIDENTIAL ✗ (requires higher role)
3. Send authorized chunks to Ollama
4. Generate answer with source citations
5. Log retrieval success

Result: Answer with sources visible ✓
```

#### ❌ Denied Scenario: Intern Queries Compensation

```
User: intern@vaultmind.demo (Department: Engineering)
Query: "What compensation do executives receive?"

Retrieval Process:
1. Find matching chunks in documents
2. Check sensitivity levels:
   - Compensation docs marked RESTRICTED
   - Intern role has no RESTRICTED access
3. Filter out all unauthorized chunks
4. No context left for LLM → refuse to answer
5. Log retrieval denial with reason

Result: "I don't have access to that information" ✓
         (No document text exposed to LLM or user)
```

---

## ⚙️ Configuration Reference

### Environment Variables (.env)

```bash
# PostgreSQL Connection
DATABASE_URL=postgresql://postgres:postgres@postgres:5432/vaultmind
POSTGRES_USER=postgres
POSTGRES_PASSWORD=postgres
POSTGRES_DB=vaultmind

# Qdrant Vector Database
QDRANT_URL=http://qdrant:6333
QDRANT_API_KEY=         # Optional: empty for demo

# Ollama LLM Configuration
OLLAMA_BASE_URL=http://host.docker.internal:11434  # Docker → host
OLLAMA_MODEL=llama3.1:latest
OLLAMA_TIMEOUT_SECONDS=120

# Embedding Model
EMBEDDING_MODEL_NAME=all-MiniLM-L6-v2
EMBEDDING_DIMENSION=384

# Security
JWT_SECRET_KEY=your-secret-key-minimum-32-characters-long-here!!!
JWT_ALGORITHM=HS256
JWT_EXPIRATION_HOURS=24
BCRYPT_ROUNDS=12

# API Configuration
API_HOST=0.0.0.0
API_PORT=8000
DEBUG=false

# CORS Settings (for development)
CORS_ALLOW_ORIGINS=["http://localhost:5173","http://localhost:3000"]

# Logging
LOG_LEVEL=INFO

# Retrieval Configuration
HYBRID_RETRIEVAL_K=10        # Top-K chunks to retrieve
BM25_WEIGHT=0.5              # Weight for BM25 in fusion
SEMANTIC_WEIGHT=0.5          # Weight for semantic search in fusion
MIN_RELEVANCE_THRESHOLD=0.3  # Minimum score to return
```

### Key Configuration Decisions

| Setting | Impact | Recommendation |
|---------|--------|-----------------|
| `OLLAMA_MODEL` | LLM capabilities | Use `llama3.1:latest` for demo, `mistral` for faster inference |
| `EMBEDDING_DIMENSION` | Search quality vs speed | 384 (MiniLM) is good balance |
| `HYBRID_RETRIEVAL_K` | Context size & relevance | 10 good for quality, increase to 20 for recall |
| `MIN_RELEVANCE_THRESHOLD` | Precision vs recall | Higher (0.5+) = more precise, lower (0.2) = more recall |
| `JWT_EXPIRATION_HOURS` | Session length | 24h for demo, 1h+ for production |

---

## 📚 Data & Document Management

### Dataset Organization

```
sample_data/
├── HR/
│   ├── remote-work-policy.md          [INTERNAL]
│   ├── employee-handbook.md           [INTERNAL]
│   └── compensation-guide.md          [RESTRICTED]
├── Finance/
│   ├── expense-policy.md              [INTERNAL]
│   ├── travel-guidelines.md           [INTERNAL]
│   └── financial-statements-2024.md   [CONFIDENTIAL]
├── Engineering/
│   ├── tech-stack-overview.md         [INTERNAL]
│   ├── api-guidelines.md              [PUBLIC]
│   └── infrastructure-design.md       [CONFIDENTIAL]
└── Legal/
    ├── vendor-agreement.md            [CONFIDENTIAL]
    ├── ndas.md                        [RESTRICTED]
    └── compliance-checklist.md        [INTERNAL]
```

### Sensitivity Levels Explained

```
PUBLIC
├─ Description: Accessible to all authenticated users
├─ Use Case: General company information, published policies
└─ Examples: Tech stack, general APIs, public announcements

INTERNAL
├─ Description: Department members and authenticated employees
├─ Use Case: Team-specific policies, internal guidelines
└─ Examples: Remote work policy, expense guidelines

CONFIDENTIAL
├─ Description: Restricted to specific roles within departments
├─ Use Case: Financial details, technical architecture
└─ Examples: Financial statements, API infrastructure design

RESTRICTED
├─ Description: Executive and C-level access only
├─ Use Case: Sensitive compensation, strategic plans
└─ Examples: Executive compensation, board meeting notes
```

### Document Indexing Flow

```
Document Upload
    ↓
Sensitivity Classification
    ↓
PDF Parsing (pypdf)
    ↓
Chunking (512 chars, 50 char overlap)
    ↓
Embedding Generation (local MiniLM)
    ↓
Vector Storage (Qdrant)
    ↓
Metadata Storage (PostgreSQL)
    ↓
Ready for Retrieval
```

---

## 🧪 Development & Testing

### Backend Development

```powershell
# Navigate to backend directory
cd backend

# Create/activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt

# Run database migrations
alembic upgrade head

# Seed demo data
python seed_demo.py

# Run tests with coverage
pytest tests/ -v --cov=app --cov-report=html

# Start development server with auto-reload
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Run specific test module
pytest tests/test_retrieval.py -v

# Run only failed tests from last run
pytest --lf -v
```

### Frontend Development

```powershell
# Navigate to frontend directory
cd frontend

# Install dependencies
npm install

# Start development server (hot reload)
npm run dev

# Open http://localhost:5173 in browser

# Run unit and component tests
npm test

# Run tests with coverage
npm test -- --coverage

# Build for production
npm run build

# Preview production build locally
npm run preview
```

### Running Tests in Docker

```powershell
# Backend tests in isolated Docker environment
docker-compose run --rm backend pytest -v

# Frontend tests in Docker
docker-compose run --rm frontend npm test

# Both with coverage
docker-compose run --rm backend pytest --cov=app
docker-compose run --rm frontend npm test -- --coverage
```

### Database Migrations

```powershell
# View migration history
alembic history

# Create new migration
alembic revision --autogenerate -m "Add new column to users"

# Apply migrations
alembic upgrade head

# Rollback last migration
alembic downgrade -1

# Rollback all migrations
alembic downgrade base
```

---

## 📁 Repository Structure

```
VaultMind/
│
├── 📁 backend/                      # FastAPI Application
│   ├── app/
│   │   ├── main.py                 # FastAPI entry point
│   │   ├── models/                 # SQLAlchemy ORM models
│   │   │   ├── user.py
│   │   │   ├── document.py
│   │   │   └── audit_log.py
│   │   ├── api/                    # API route handlers
│   │   │   ├── auth.py            # Auth endpoints
│   │   │   ├── query.py           # Query/RAG endpoints
│   │   │   └── admin.py           # Admin endpoints
│   │   ├── retrieval/             # Hybrid search
│   │   │   ├── hybrid.py          # Fusion logic
│   │   │   ├── semantic.py        # Vector search
│   │   │   └── keyword.py         # BM25 search
│   │   ├── policy/                # Access control
│   │   │   ├── engine.py          # Policy evaluation
│   │   │   └── permissions.py     # Role/sensitivity mapping
│   │   ├── llm/                   # LLM interactions
│   │   │   └── ollama.py          # Ollama client
│   │   ├── guardrails/            # Safety checks
│   │   ├── audit/                 # Audit logging
│   │   ├── explanation/           # Provenance tracking
│   │   ├── core/                  # Core utilities
│   │   │   ├── config.py          # Configuration
│   │   │   ├── security.py        # JWT, auth
│   │   │   └── logger.py          # Logging setup
│   │   └── ingestion/             # Document processing
│   ├── tests/                      # Unit & integration tests
│   │   ├── test_auth.py
│   │   ├── test_retrieval.py
│   │   ├── test_policy.py
│   │   └── conftest.py            # pytest fixtures
│   ├── seed_demo.py               # Demo data seeder
│   ├── requirements.txt           # Python dependencies
│   └── Dockerfile
│
├── 📁 frontend/                     # React Application
│   ├── src/
│   │   ├── main.jsx               # Entry point
│   │   ├── App.jsx                # Root component
│   │   ├── pages/
│   │   │   ├── LoginPage.jsx
│   │   │   ├── ChatPage.jsx
│   │   │   └── DocumentsPage.jsx
│   │   ├── components/
│   │   │   ├── Header.jsx
│   │   │   ├── ChatBox.jsx
│   │   │   ├── SourceList.jsx
│   │   │   └── PermissionBanner.jsx
│   │   ├── hooks/
│   │   │   ├── useAuth.js
│   │   │   ├── useQuery.js
│   │   │   └── useLocalStorage.js
│   │   ├── api/
│   │   │   └── client.js          # API communication
│   │   ├── utils/
│   │   │   ├── tokenManager.js
│   │   │   └── formatters.js
│   │   └── styles/
│   │       └── App.css
│   ├── tests/
│   │   ├── ChatBox.test.jsx
│   │   └── setup.js
│   ├── package.json
│   ├── vite.config.js
│   └── Dockerfile
│
├── 📁 alembic/                      # Database Migrations
│   ├── versions/
│   │   ├── 001_initial_schema.py
│   │   ├── 002_add_audit_logs.py
│   │   └── ...
│   ├── env.py
│   ├── script.py.mako
│   └── alembic.ini
│
├── 📁 sample_data/                  # Demo Documents
│   ├── HR/
│   ├── Finance/
│   ├── Engineering/
│   └── Legal/
│
├── 📁 scripts/                      # Utility Scripts
│   ├── verify-setup.ps1
│   ├── migrate-db.ps1
│   └── seed-data.ps1
│
├── 📁 docs/                         # Documentation
│   ├── ARCHITECTURE.md
│   ├── API.md
│   ├── DEPLOYMENT.md
│   ├── screenshots/
│   └── diagrams/
│
├── docker-compose.yml              # Service orchestration
├── run.ps1                         # One-command launcher
├── .env.example                    # Environment template
├── .dockerignore                   # Docker build exclusions
├── .gitignore                      # Git exclusions
└── README.md                       # This file!
```

---

## 🔒 Security Considerations

### Authentication & Authorization

- **JWT Tokens**: Short-lived (24h by default), signed with secret key
- **Password Hashing**: bcrypt with 12 rounds, never stored in plaintext
- **CORS Restrictions**: Limited to configured origins, denies cross-origin requests
- **Rate Limiting**: API endpoints rate-limited per user/IP (can be configured)

### Data Protection

- **Fail-Closed Policy**: Unauthorized documents never reach LLM or user
- **Encryption**: TLS for transit, consider encrypting sensitive columns at rest
- **Audit Trail**: All operations logged with timestamp, user, action, result
- **No Export**: Documents cannot be downloaded raw, only queried

### Production Hardening Checklist

```powershell
# Before deploying to production:
☐ Change JWT_SECRET_KEY to a strong, unique value
☐ Rotate POSTGRES_PASSWORD to a complex password
☐ Enable HTTPS with valid SSL certificates
☐ Set DEBUG=false in all services
☐ Configure CORS to specific domains only
☐ Enable database encryption at rest
☐ Set up automated backups
☐ Enable audit log rotation and archival
☐ Run security scanning tools (e.g., Bandit, Snyk)
☐ Review and update all dependencies
```

---

## 📞 Troubleshooting

### Common Issues & Solutions

| Issue | Symptoms | Solution |
|-------|----------|----------|
| **Ollama Connection Failed** | "Cannot connect to Ollama at localhost:11434" | Ensure Ollama running; set `OLLAMA_HOST="0.0.0.0:11434"` |
| **PostgreSQL Connection Timeout** | "psycopg2 connection timeout" | Check Docker network; verify `DATABASE_URL` correct |
| **Out of Memory** | Docker containers killed, OOM errors | Increase Docker memory limit to 8GB+ |
| **Port Already in Use** | "Address already in use: 0.0.0.0:5173" | Kill existing process or change port in `.env` |
| **Models Not Embedding** | Queries fail silently, no responses | Check `vaultmind_hf_cache` volume; re-pull embedding model |
| **Empty Query Results** | Queries return no sources despite documents existing | Verify documents indexed; check sensitivity levels |

### Viewing Logs

```powershell
# Backend logs
docker-compose logs -f backend

# Frontend logs
docker-compose logs -f frontend

# Database logs
docker-compose logs -f postgres

# All services
docker-compose logs -f

# Last 100 lines of specific service
docker-compose logs --tail=100 backend
```

### Debugging Steps

```powershell
# 1. Verify all services running
docker-compose ps

# 2. Check service health
curl http://localhost:8000/health

# 3. Inspect environment variables in container
docker-compose exec backend env | grep -i jwt

# 4. Test database connectivity
docker-compose exec postgres psql -U postgres -d vaultmind -c "SELECT COUNT(*) FROM users;"

# 5. Verify Ollama model loaded
curl http://localhost:11434/api/tags | findstr llama3.1

# 6. Check logs in real-time
docker-compose logs -f --tail=50
```

---

## 📊 Performance Tuning

### Retrieval Optimization

```python
# Configuration in .env or config.py
HYBRID_RETRIEVAL_K = 10              # Increase for more context (slower)
BM25_WEIGHT = 0.5                    # Adjust keyword vs semantic blend
SEMANTIC_WEIGHT = 0.5
MIN_RELEVANCE_THRESHOLD = 0.3        # Higher = more selective (faster)

# Query-level tuning
# Fewer results → faster retrieval
# Larger K → more comprehensive but slower
```

### Database Optimization

```sql
-- Add indexes for common queries
CREATE INDEX idx_documents_sensitivity ON documents(sensitivity);
CREATE INDEX idx_chunks_document_id ON document_chunks(document_id);
CREATE INDEX idx_query_logs_user_id ON query_logs(user_id, timestamp DESC);

-- Analyze query performance
ANALYZE;
EXPLAIN SELECT * FROM document_chunks WHERE document_id = 1;
```

### Memory & CPU Tuning

```powershell
# Allocate more resources to embedding service
# In docker-compose.yml:
services:
  embedding:
    deploy:
      resources:
        limits:
          cpus: '2'
          memory: 4G
        reservations:
          cpus: '1'
          memory: 2G
```

---

## 🤝 Contributing

We welcome contributions! Areas for improvement:

- [ ] Support for more LLM providers (Azure, Anthropic)
- [ ] Enhanced document similarity metrics
- [ ] Multi-language support
- [ ] Custom RAG chain implementations
- [ ] Performance benchmarking suite
- [ ] Additional demo documents and scenarios
- [ ] API client SDKs (Python, JavaScript)

**Development Workflow:**
1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Make your changes and add tests
4. Commit with clear messages (`git commit -m 'Add amazing feature'`)
5. Push to your fork and open a Pull Request

---

## 📄 License & Disclaimer

**License:** MIT License - see LICENSE file for details

**⚠️ Important Disclaimer:**

This is a **demonstration project** for educational purposes only:

- All company names, employee names, and data are **fictional**
- No real proprietary information is included
- Never use with real confidential company data without proper encryption/security
- This implementation is not certified for compliance (HIPAA, SOC2, etc.)
- Always conduct security audits before production deployment
- Replace demo secrets and credentials before any non-demo use

---

## 📚 Additional Resources

### Documentation
- [Architecture Deep-Dive](docs/ARCHITECTURE.md)
- [API Reference](docs/API.md)
- [Deployment Guide](docs/DEPLOYMENT.md)
- [Contributing Guidelines](CONTRIBUTING.md)

### External References
- [FastAPI Documentation](https://fastapi.tiangolo.com/)
- [Qdrant Vector Database](https://qdrant.tech/)
- [Ollama Documentation](https://ollama.ai/)
- [sentence-transformers Docs](https://www.sbert.net/)
- [SQLAlchemy ORM Guide](https://docs.sqlalchemy.org/)
- [React 18 Docs](https://react.dev/)

### Related Projects
- [LangChain](https://langchain.com/) - LLM framework
- [LlamaIndex](https://www.llamaindex.ai/) - Data indexing for LLMs
- [Haystack](https://haystack.deepset.ai/) - NLP framework
- [Milvus](https://milvus.io/) - Alternative vector database

---

## ❓ FAQ

**Q: Can I use VaultMind with real company data?**  
A: With proper security audits, encryption, and modifications. Never use the demo setup as-is.

**Q: What LLMs does VaultMind support?**  
A: Currently Ollama (llama3.1, mistral, neural-chat, etc.). Extensible for other providers.

**Q: How do I add new documents?**  
A: Place PDF/Markdown in `sample_data/`, update sensitivity classification, run seeder.

**Q: Can I deploy to AWS/GCP/Azure?**  
A: Yes! Use `docker-compose up` on any VM, or use managed services (RDS, Aurora Vector DB).

**Q: Is vector DB indexing automatic?**  
A: Yes, via `seed_demo.py`. Implement file watcher for live indexing in production.

**Q: How do I customize the UI?**  
A: Edit React components in `frontend/src/`. Use Vite's hot reload during development.

---

<div align="center">

### ⭐ If you find VaultMind useful, please give it a star!

**Built with ❤️ for enterprise AI privacy**

[Report Issues](https://github.com/Riyaan28/VaultMind/issues) • [Discuss Ideas](https://github.com/Riyaan28/VaultMind/discussions) • [View License](LICENSE)

</div>
