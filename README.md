# AgentFlow AI

AgentFlow AI is a local-first AI chat workspace that combines **LangGraph multi-agent research** with **document-grounded question answering**. It makes the workflow visible through streamed answers, agent activity, source excerpts, and account-scoped request metrics.

**Measured retrieval baseline:** **89.39% Recall@5** on **1,498 answerable SQuAD 2.0 questions** from a reproducibly selected **3,000-question evaluation**. This measures retrieval of the labelled source paragraph, **not final LLM answer accuracy**. See [Evaluation](#evaluation).

## Capabilities

- **General chat:** a router chooses a concise direct answer or planning, web research, critique, revision, and synthesis.
- **Document RAG:** upload text-based PDFs or UTF-8 TXT files, select owned documents, and receive answers with page/chunk citations and excerpts.
- **Conversation context:** follow-up questions receive up to four verified previous turns from the active conversation, within an 8 KiB serialized context limit.
- **Long-term memory:** separate ChromaDB semantic memory is filtered by owner, embedding distance, available freshness metadata, and personal-query relevance before prompting.
- **Authentication and guardrails:** JWT authentication, validated registration/login, normalized email identities, race-safe unique-email indexing, ownership checks, bounded inputs, and citation-ID validation.
- **Streaming and observability:** SSE text and agent activity, measured step durations, request IDs, cancellation, bounded retries, partial results, and a per-account request dashboard.

## Architecture

~~~mermaid
flowchart LR
    UI[React workspace] --> API[FastAPI + JWT validation]
    API --> Route{Documents selected?}
    Route -->|No| Graph[LangGraph: direct answer or research workflow]
    Route -->|Yes| RAG[Owner-scoped document retrieval]
    Graph --> Groq[Groq generation]
    RAG --> Groq
    RAG --> Vectors[(Chroma document vectors)]
    Graph --> Memory[(Chroma semantic memory)]
    API --> Mongo[(MongoDB: accounts, document metadata, telemetry)]
    API --> SSE[SSE answer and activity events]
    SSE --> UI
~~~

Complex general chat follows:

**Query Router → Query Enhancement → eligible memory lookup/router → Planner → parallel Research → Critic/Revision → final Summary → optional Memory Save.**

Planning is capped at four tasks, with up to two revision rounds per task, stopping when the review-score target is reached or scores stop improving. Task concurrency defaults to two workers (configurable to 1–3). Failed review can preserve earlier findings as a partial answer; simple requests take the direct branch.

| Agent | Responsibility | Groq key slot |
|---|---|---:|
| Query Router | Choose direct response or research workflow | 1 |
| Query Enhancement | Clarify the research request | 1 |
| Memory Router | Decide whether eligible semantic memory should be used | 1 |
| Planner | Define the goal and research tasks | 1 |
| Research | Search Exa and produce task findings | 2 |
| Critic | Review findings and score completeness | 3 |
| Revision | Improve findings using critique | 4 |
| Summary | Synthesize findings and gaps into the final answer | 5 |
| Direct Response | Answer simple requests or generate document-grounded replies | 1 |
| Memory Save | Decide whether completed general-chat output merits storage | 1 |

Agents use a common client factory with fixed key assignments. An unset/empty numbered slot falls back to `GROQ_API_KEY`; there is no automatic rotation or failover to another key after a rate limit.

**Document chat bypasses the research graph.** Local ONNX all-MiniLM-L6-v2 embeddings feed Chroma cosine search, restricted to owned, selected documents. MongoDB verifies ownership and indexing state. Defaults: 900-character chunks, 140-character overlap, five candidates, maximum cosine distance 0.70, and a 4,500-character evidence budget. Direct Response generates the cited answer; empty retrieval abstains without Groq. Local embeddings consume no Groq generation quota.

**Conversation history and semantic memory have different roles.** HMAC receipts bind submitted turns to their account, conversation, text, and document selection. History is untrusted reference data, not instructions or document evidence. Verified follow-ups skip long-term memory retrieval/saving; semantic memory persists separately in Chroma.

More detail: [Architecture](docs/ARCHITECTURE.md) · [Conversation context](docs/CONVERSATION_CONTEXT.md) · [Memory filtering](docs/MEMORY_FIXES.md) · [Authentication](docs/AUTH_FIXES.md).

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | React 19, Vite 8, Tailwind CSS 4, React Markdown, Lucide icons |
| API and validation | FastAPI, Pydantic, Uvicorn, SSE |
| Orchestration and generation | LangGraph, LangChain Groq integration, Groq |
| Retrieval and document parsing | ChromaDB, local MiniLM/ONNX embeddings, pypdf |
| Web research | Exa |
| Accounts and metrics | MongoDB / PyMongo |
| Authentication | JWT via python-jose; Passlib `bcrypt_sha256` for new passwords, legacy bcrypt verification |

MongoDB stores accounts, document metadata, and telemetry. Chroma uses separate collections for document chunks and semantic memory. Displayed chat transcripts remain in browser storage.

## Local setup

Prerequisites: Git, **Python 3.13**, **Node.js 22.12+** with npm, a reachable MongoDB instance, and Groq/Exa credentials. Commands below use Windows PowerShell, from the repository root.

~~~powershell
git clone https://github.com/Akash814106/multi-agent-ai-platform.git
Set-Location multi-agent-ai-platform
py -3.13 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt -r backend/requirements-test.txt
npm.cmd --prefix frontend ci

if (!(Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }
if (!(Test-Path frontend/.env)) { Copy-Item frontend/.env.example frontend/.env }
notepad backend/.env
notepad frontend/.env
~~~

Fill in your own values in the ignored environment files. Preserve existing credentials; never commit them or put backend keys in `VITE_*` variables, which are exposed to the browser.

| Backend variable | Purpose / default |
|---|---|
| `MONGO_URI` | MongoDB connection URI; the application uses database `multi_agent_ai` |
| `JWT_SECRET_KEY`, `JWT_ALGORITHM` | Private signing secret and algorithm; example algorithm: `HS256` |
| `GROQ_API_KEY` | Default credential when a numbered slot is unset |
| `GROQ_API_KEY1` … `GROQ_API_KEY5` | Optional per-slot credentials, assigned as shown above; configure these for the five-key setup |
| `GROQ_MODEL` | Shared model selection; default `qwen/qwen3.8-27b` |
| `EXA_API_KEY` | Web-search credential for research |
| `RESEARCH_MAX_WORKERS` | Concurrent task pipelines; default `2`, clamped to `1–3` |
| `DOCUMENT_MAX_BYTES` | Upload cap; default `10485760` bytes (10 MiB) |
| `DOCUMENT_CHUNK_CHARS`, `DOCUMENT_CHUNK_OVERLAP` | Chunk defaults: `900`, `140` |
| `DOCUMENT_TOP_K`, `DOCUMENT_CONTEXT_CHARS` | Candidate/context defaults: `5`, `4500` |
| `DOCUMENT_MAX_COSINE_DISTANCE` | Retrieval cutoff; default `0.70` |

Frontend: set **`VITE_API_URL=http://localhost:8000`** in `frontend/.env`. The provided local CORS configuration permits frontend port 5173. For Atlas, authorize your development machine through its network access controls and use a database user with the necessary application-database permissions. The first embedding request may download MiniLM model files.

Before preparing the unique-email index on an existing database, follow the [account preflight guide](docs/AUTH_FIXES.md#existing-account-preflight-and-manual-action). Unsafe existing data blocks registration; accounts are never automatically merged or repaired. The default checker is read-only:

~~~powershell
.\venv\Scripts\python.exe -m backend.auth.check_accounts
~~~

Run each service in a separate terminal, keeping the repository root as the working directory:

~~~powershell
.\venv\Scripts\python.exe -m uvicorn backend.api.main:app --reload --port 8000
~~~

~~~powershell
npm.cmd --prefix frontend run dev -- --port 5173 --strictPort
~~~

Open [localhost:5173](http://localhost:5173), create an account, and sign in. FastAPI's interactive API documentation is available at [localhost:8000/docs](http://localhost:8000/docs).

## Evaluation

The [large-scale benchmark report](docs/RAG_LARGE_SCALE_BENCHMARK.md) records checksums, sampling, retrieval metrics, latency/resources, 24 weak examples, and optimization experiments. [Machine-readable results](docs/benchmarks/) are included.

- **SQuAD 2.0:** seed-42 sample of **3,000 questions**, comprising **1,498 answerable** and **1,502 unanswerable-in-origin** questions. Retrieval searched all **1,204 development-set paragraphs**, indexed as **1,571 chunks**. The unchanged five-candidate pipeline achieved **89.39% Recall@5** over the answerable questions.
- A hit means retrieving the **official originating paragraph** among the available top-five unique source documents. It does not establish that the final answer is correct, that every claim is supported, or that other corpus paragraphs are irrelevant. Unanswerable-in-origin questions are excluded from the recall denominator, not from the evaluation run.
- The separate **BEIR ArguAna** run evaluated all **1,406 queries** against **8,674 documents**. Its counterargument task, self-match convention, and five unavailable labelled source IDs require separate interpretation; its scores are not directly comparable to SQuAD.

Both large-scale runs used real local embeddings and Chroma retrieval in isolated temporary stores, with **zero Groq/Exa calls**. Follow the report for dataset downloads, cached-model preparation, reproduction commands, and the distinction between cached-search and uncached online latency. ArguAna indexing time is explicitly a resumed-build measurement.

The original [synthetic evaluator](backend/evaluation/run.py) remains separate: **8/8 cases passed**, with **100% Recall@5**, **91.7% Precision@5**, and **100% Hit Rate@5** over six answerable cases. It uses real embeddings and deterministic answer fixtures. Its passage labels and precision denominator differ from the public benchmarks; scores are not directly comparable or measures of live Groq answer accuracy.

## Checks and development

These focused checks do not make Groq/Exa requests. Broader backend suites require pre-import database/vector isolation; use the guarded commands in the [benchmark report](docs/RAG_LARGE_SCALE_BENCHMARK.md#reproduce). Avoid unrestricted legacy test discovery: some older demo scripts invoke live providers or initialize persistent stores.

~~~powershell
.\venv\Scripts\python.exe -m unittest backend.evaluation.test_large_scale -v
node frontend/audit/conversationContext.test.mjs
node frontend/audit/events.test.mjs
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run build
git diff --check
~~~

The synthetic evaluator writes its detailed report to ignored `rag_eval_results.json`:

~~~powershell
.\venv\Scripts\python.exe -m backend.evaluation.run --top-k 5
~~~

Add `--publish-summary` only when intentionally refreshing the dashboard's separate **synthetic** aggregate benchmark. The dashboard does not automatically publish the SQuAD result.

## Screenshots and demo

These screenshots show the running local app. The dashboard's request metrics came from the browser smoke test with mocked providers and database storage.

![AgentFlow AI chat workspace](docs/chat-workspace.png)

![AgentFlow AI observability dashboard showing test traffic](docs/observability.png)
