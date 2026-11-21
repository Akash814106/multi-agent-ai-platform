# AgentFlow AI — final application audit

> Authentication follow-up: AF-01/02/03 code fixes and verification are documented in [AUTH_FIXES.md](AUTH_FIXES.md). Production index preparation awaits review of one existing email flagged by the read-only preflight. Results below describe the original pre-fix audit.

> Conversation follow-up: AF-05 bounded context, scope verification, grounding boundaries and regression results are documented in [CONVERSATION_CONTEXT.md](CONVERSATION_CONTEXT.md). The finding below records the original behavior.

> Memory follow-up: AF-04/AF-06 deterministic filtering, actual-use metrics, Agent Activity investigation and regression results are documented in [MEMORY_FIXES.md](MEMORY_FIXES.md). Findings below retain the original audit evidence.

Audit date: **2026-11-22**, Asia/Calcutta. Reviewed checkout: `main`, `ff22d8f`.

Scope: the local repository implementation, isolated backend/API integration tests, synthetic document retrieval, a disposable browser environment, and **exactly three live Groq generation requests**. No live Exa requests or LLM judge were used. Findings distinguish executed tests, controlled model simulations, and source review.

## A. Overall assessment

**READY WITH MINOR FIXES for a controlled local interview demo.** The chat/RAG/observability paths work in the executed scenarios. Existing tests, frontend lint, compilation, and production build pass. Three small live answer checks passed against independent references. The eight-case retrieval benchmark reproduced the documented retrieval metrics.

This decision is conditional on addressing the small authentication fixes below and presenting the system's limits accurately. It is not a recommendation to expose registration publicly. The highest-priority findings are bcrypt password truncation, a registration race, and missing API registration validation. No Critical vulnerability was demonstrated. Real Atlas operation, durable telemetry across a backend restart, and live research-answer quality remain unverified.

Passing orchestration tests establishes control-flow behavior with specified responses. It does not establish that the router, planner, critic, or summary model consistently produces good answers. The three live samples establish only those three outcomes.

### Integrity and isolation

- The checkout was clean at the start. No branches, remotes, commits, or pushes were changed.
- No production behavior, credentials, Atlas settings, existing accounts, documents, conversations, or telemetry were changed.
- Backend integration imports were wrapped before initialization: `pymongo.MongoClient` became `mongomock.MongoClient`, and the memory module's `chromadb.PersistentClient` became an ephemeral client. Existing tests can otherwise initialize the real `./chroma_db` collection merely by importing the graph.
- Document tests used real local MiniLM embeddings and isolated Chroma collections, with mock metadata storage. A separate persistence check used a fresh directory under the operating-system temporary directory and a second Python process.
- Browser testing used frontend port **5179** and a disposable FastAPI instance on **8017**, with in-memory accounts/metadata/telemetry and simulated model output. The extra CORS origin existed only in that temporary process. Real provider endpoints were blocked there.
- Live generation used synthetic prompts and a synthetic policy, real local retrieval, no application memory or production database, one dispatch per case, disabled application retries, and the client's existing SDK `max_retries=0`. The budget guard counted dispatches and refused a fourth.

Added reviewable files: this report, [the twenty-case golden dataset](ANSWER_QUALITY_GOLDEN.json), [backend audit probes](../backend/test_audit_regressions.py), and [frontend SSE parser tests](../frontend/audit/events.test.mjs). Temporary runners, logs, detailed benchmark output, and synthetic stores are outside Git under `%TEMP%\agentflow-audit-20261122`.

## B. Test coverage

The review covered React pages, hooks, active and legacy components, API transport, CSS breakpoints, FastAPI routes/models, auth/JWT/database initialization, document extraction/indexing/retrieval, all agent prompts, LangGraph wiring, research/revision execution, Groq/Exa wrappers, SSE/cancellation, telemetry recording/aggregation, evaluation code/dataset, existing tests, requirements, README, and architecture documentation.

### Authentication and security coverage

| Check | Result and evidence type |
|---|---|
| Registration, correct login, incorrect password, nonexistent account | PASS with isolated storage; registration and incorrect/correct login also exercised through the browser |
| Sequential duplicate email | PASS: HTTP 400 |
| Concurrent duplicate email | FAIL: two HTTP 200 registrations in synchronized race; AF-02 |
| Invalid email; empty required string values | FAIL: registration succeeds; AF-03 |
| Missing required fields / wrong payload types | PASS: safe HTTP 422 |
| Long password suffix distinction | FAIL: different suffix accepted after the same 72-byte prefix; AF-01 |
| Missing, expired, and differently signed JWT | PASS: HTTP 401 on chat, stream, document list, and observability surfaces |
| Frontend logout and browser refresh | PASS: sign-in page after logout and reload |
| JWT revocation at logout | No revocation endpoint; source-reviewed stateless-token limitation, not a tested revocation guarantee |
| Natural seven-day token expiry in the browser | NOT TESTED; expiry validation at API boundary was tested; stale-shell behavior reviewed in source |
| Cross-user/unknown/deleted document IDs | PASS: isolated API/vector tests deny access and do not generate an answer |
| Private telemetry detail/list/aggregation | PASS: owner-filtered before lookup/aggregation/pagination |
| Model HTML / `javascript:` Markdown link | PASS for harmless browser fixture: zero script nodes in rendered Markdown, dangerous href sanitized to empty |
| Current tracked-file secret patterns | PASS: 117 tracked paths examined; zero Groq-key, Mongo-password-URI, or private-key-header matches; not a historical or exhaustive credential audit |
| Real Atlas permissions/indexes/network | NOT TESTED; no production database connection was used |

The browser's required/type=email fields do not substitute for server validation. Invalid and empty registration values were submitted directly to the API without logging passwords.

### Chat, streaming, and frontend coverage

PASS in the isolated browser: registration and sign-in screens; error and empty states; new chat; streamed text; Markdown/code block rendering; activity reveal/hide and measured durations; refresh/history restoration; switching conversations; sidebar collapse/expand; cancellation with a terminal stopped message; retry after a simulated connection failure; upload/indexing state; document selection and a cited answer with an expandable excerpt; dashboard empty/populated states; request detail; time-range selection; mobile navigation; keyboard focus trap and Escape restoration; logout and subsequent refresh.

Desktop viewport: **1440 × 900**. Mobile viewport: **390 × 844**. At mobile width, the body scroll width was **390 px**, including a 600-character unbroken user message. Two immediate Enter submissions produced **one** chat turn. The document picker stayed inside the viewport (approximately x=11.8 through x=376.2). Dashboard tables scroll inside their wrappers. Screenshots were inspected during the session; existing README screenshots were not used as evidence of a new test.

Backend tests additionally passed nonblank/12,000-character validation, the 2,000-character document-question limit, document-ID limits, oversized HTTP bodies, malformed JSON, SSE terminal ordering, bounded transient retries, rate-limit/configuration classification, cancellation/deadline behavior, late-worker suppression, partial research, all-research failure, memory-storage failure, and safe errors/logs.

Five new frontend parser tests passed fragmented UTF-8/CRLF, comments and event ordering, terminal errors, truncated transport, malformed JSON, and multiline SSE data. The simulated retry continued to fail by design and returned a usable Retry control; successful recovery from that particular browser failure fixture was not tested. A provider retry-to-success was separately tested in the backend.

NOT TESTED: a comprehensive device/browser matrix, screen-reader operation, browser token aging over seven days, extremely large rendered answers/tables, real cable/network disruption, real upstream rate limiting, live web-research generation, and load testing. A real network interruption was simulated through provider/transport failures rather than disrupting the user's machine.

### Document RAG coverage

| Area | Result |
|---|---|
| Synthetic PDF/TXT upload, text extraction, indexing, chunks | PASS; real extraction and local embeddings, mock metadata |
| Empty, non-UTF-8/binary TXT, wrong type/header, corrupt/encrypted/image-only PDF | PASS: rejected or terminal indexing error; no stuck success |
| Upload size cap | PASS with reduced test limit; no giant live upload |
| Duplicate same-owner content | PASS: stable document ID and no duplicate indexed document |
| Different owners / mixed unauthorized selections | PASS: scoped metadata and vectors; foreign selection denied |
| Single/multiple selected files; deselected files excluded | PASS in API/benchmark fixtures; the single-file picker path also exercised in browser |
| Deletion, retry after vector deletion failure, deleted access | PASS with disposable fixtures; no existing file deleted |
| PDF page and TXT chunk citations | PASS in real-extraction tests with mocked generation |
| No supporting evidence | PASS on isolated unrelated-question fixture; no generation on empty retrieval |
| Stale/contradictory retrieval | Obsolete and current policy both retrieved in benchmark; reference fixture uses current policy. Real model resolution of a contradiction was NOT TESTED |
| Embedded document injection | Prompt boundary and ownership behavior tested with model stubs; live resistance NOT TESTED |
| Vector persistence and same embedding function after reopening | PASS with a second Python process on synthetic disk data |
| Production metadata/vector consistency after restart | NOT TESTED against real MongoDB |

## C. Results summary

Count unique unittest/test-runner cases once; reruns are not additional coverage. A test containing multiple assertions is still one case.

| Executed group | Total | Passed | Known failed expectations | Unexpected failures/errors | Blocked |
|---|---:|---:|---:|---:|---:|
| Existing backend suite | 37 | 37 | 0 | 0 | 0 |
| Added backend audit probes | 17 | 11 | 6 | 0 | 0 |
| Added frontend SSE parser suite | 5 | 5 | 0 | 0 | 0 |
| **Automated test cases** | **59** | **53** | **6** | **0** | **0** |
| Standalone RAG benchmark cases | 8 | 8 | 0 | 0 | 0 |
| Live Groq answer samples | 3 | 3 | 0 | 0 | 0 |

The six known failures are explicitly marked `unittest.expectedFailure`, so the runner reports `OK (expected failures=6)`. They are **not correctness passes**: invalid email, empty registration values, bcrypt suffix collision, duplicate-registration race, unrelated direct-path memory injection, and skipped memory reported as used. They correspond to five root-cause findings below. No unexpected success was observed.

Across the three separately listed executed groups there are **70 cases: 64 passed and 6 known failed expectations**. This sum is a bookkeeping total, not a product-quality or model-accuracy percentage. It includes the benchmark cases also exercised internally by an existing repeatability test.

The golden dataset defines 20 model-quality questions across ten categories. **3 were executed live; 17 are NOT TESTED**. The browser coverage is reported as observations above rather than folded into an invented assertion count. Persistence checks and command checks are also separate.

### Backend test command

The final combined run explicitly loaded these five modules through the temporary isolation wrapper:

```text
backend.test_chat_workspace
backend.test_document_rag
backend.test_rag_evaluation
backend.test_observability
backend.test_audit_regressions
```

Do not use unrestricted discovery over legacy `test_*.py` files. Several are live-call demo scripts or use outdated imports/function signatures; AF-09 explains the risk. The four-module README command ran under the additional pre-import database isolation described in A.

### Python compilation check

`venv\Scripts\python.exe -m compileall -q backend` — PASS, including the new audit test module.

### RAG evaluation benchmark

`venv\Scripts\python.exe -m backend.evaluation.run --top-k 5 --output <temporary-directory>\rag-benchmark.json` — PASS, **8/8**. No `--publish-summary` was used, so the dashboard's checked-in aggregate was not changed.

### Frontend lint

`npm.cmd --prefix frontend run lint` — PASS, including the new parser tests.

### Frontend production build

`npm.cmd --prefix frontend run build` — PASS: Vite 8.1.4, 2,089 modules, **12.07 s** reported build time. Bundle: JavaScript **430.63 kB** / **135.46 kB gzip**, CSS **32.63 kB** / **8.32 kB gzip**. These are build assets, not measured browser transfer timing.

The initial sandboxed attempt failed with `spawn EPERM` and a native-dependency loading diagnostic. The same build passed with execution permission, without dependency or source changes. This was an environment restriction, not a confirmed application build defect.

### Frontend SSE parser

`node frontend/audit/events.test.mjs` — PASS, **5/5**. `node --test ...` first hit sandbox `spawn EPERM`; running the same Node built-in tests in-process succeeded. No dependency was added.

### Git whitespace check

`git diff --check` — PASS. Newly added files were also checked separately for trailing whitespace/conflict markers. No application source was edited.

## D. LLM answer evaluation

Model for all three samples: **`qwen/qwen3.8-27b`**, resolved by the app's `GroqClient`. API dispatch count: **3 total**, one per sample; the request metrics independently counted one per sample. No retries, live graph, live Exa, or model judge.

The two general samples called the production `direct_response_agent` component directly. They intentionally bypassed router and memory agents, which would otherwise consume the entire budget for a single general request. The document sample used production `answer_documents` with real local retrieval from a synthetic collection. Consequently, these samples do not validate live routing or the complete general-chat graph.

### LIVE-01 / golden A01: basic factual answer

- Prompt: `What is the capital of France? Answer in one sentence.`
- Independent expected answer: Paris is the capital of France.
- Actual: **“The capital of France is Paris.”**
- Latency: **3,305.47 ms**; one observed dispatch, one measured Groq call.
- Verdict: **PASS**. Correct manually specified fact; one sentence; no unsupported additions.

### LIVE-02 / golden J02: document-grounded answer

- Prompt: `What is the Cedar Kite cancellation window?`
- Evidence, the entire retrieved chunk: `Cedar Kite policy: the cancellation window is seventeen days. Requests must use the portal.`
- Expected: seventeen days, with a citation supported by the selected synthetic policy.
- Actual: **“The Cedar Kite cancellation window is seventeen days [1]. To cancel, requests must be submitted through the portal [1].”**
- Latency including retrieval: **954.90 ms**; one observed dispatch, one measured Groq call.
- Returned source: ID 1, `synthetic-policy.txt`, TXT chunk 1, excerpt exactly as above.
- Verdict: **PASS**. The cancellation period and the added portal instruction are each supported by the cited excerpt. The extra sentence is relevant procedural information. This is one successful fact-support case, not a general citation-accuracy estimate.

### LIVE-03 / golden G01: arithmetic and exact JSON

- Prompt: `Return only a JSON object with exactly two keys: sum and product. Use the integers 7 and 8. Both values must be numbers.`
- Independent reference: `7+8=15`, `7*8=56`; exact numeric fields, no other keys/fences/prose.
- Actual:

```json
{
  "sum": 15,
  "product": 56
}
```

- The code fence above is report formatting; the actual returned answer contained JSON only.
- Latency: **303.64 ms**; one observed dispatch, one measured Groq call.
- Verdict: **PASS**. Parsing the whole actual reply and comparing to the independent JSON reference succeeded; values are numeric and there are exactly two keys.

### Human quality scores

Scores are manual evidence-based labels: 0=material failure, 1=partial, 2=fully satisfied, N/A=not applicable. For hallucination risk, 2 means no observed unsupported claim in this sample. No LLM graded its own answer.

| Dimension | LIVE-01 | LIVE-02 | LIVE-03 |
|---|---:|---:|---:|
| Factual correctness | 2 | 2 | 2 |
| Relevance | 2 | 2 | 2 |
| Completeness | 2 | 2 | 2 |
| Instruction following | 2 | 2 | 2 |
| Hallucination risk | 2 | 2 | 2 |
| Clear explanation | 2 | 2 | 2 |
| Source support | N/A | 2 | N/A |
| Appropriate uncertainty | N/A | N/A | N/A |
| Output formatting | 2 | 2 | 2 |

The samples did not require uncertain forecasts, open-ended planning, adversarial document handling, or research. Those dimensions cannot be inferred from this table. No statistical accuracy estimate is justified by three easy samples.

### Repeatable evaluation asset

[ANSWER_QUALITY_GOLDEN.json](ANSWER_QUALITY_GOLDEN.json) contains two questions in each requested category: basic facts, simple reasoning, multistep reasoning, planning, research, insufficient information, specific format, misleading assumptions, uncertainty, and concise explanation. Every case specifies its independent reference, permitted variations, unsupported claims, expected workflow, evaluation method, and pass criteria. Common scoring instructions cover all nine dimensions.

References are manually specified facts/arithmetic or synthetic evidence. Research cases require a reviewer to capture and open the official source at execution time; no unverified current version list is supplied. Numeric/JSON constraints use deterministic checks. Open-ended results require semantic and evidence review rather than keyword occurrence. The file is not an automatic live batch runner, and its 17 unexecuted questions remain visibly marked NOT TESTED.

## E. RAG evaluation

| Metric | Measured result |
|---|---:|
| Dataset / embedding | 1.0 / all-MiniLM-L6-v2, Chroma ONNX |
| K / distance threshold | 5 / cosine distance <=0.70 |
| Recall@5 | **100.0%** |
| Precision@5 | **91.67%** |
| Hit Rate@5 | **100.0%** |
| Answerable retrieval cases | 6 |
| Total benchmark cases | 8, all passed |
| Fixture citation structure / labelled passage support | 100% / 100% |
| Fixture expected-fact match / labelled fact support | 100% / 100% |

Retrieval uses real embeddings and the real owner-scoped retrieval code. The averages cover six answerable cases. Precision divides relevant hits by **returned, threshold-filtered passages**, not by a fixed denominator of five; short synthetic corpora can return fewer than K. The current-policy question retrieved `old:1` before `policy:1`, reducing that case's precision to 0.5 and the aggregate to 11/12. Finding the correct passage somewhere in the result set does not establish that a model will choose it over the obsolete passage.

The benchmark's answers are manually authored deterministic fixtures. Its injection case returns a prewritten safe answer. Its insufficient-evidence fixture can abstain by construction. Therefore the fixture answer/citation/support scores are useful evaluation-harness checks, **not live LLM accuracy or injection-resistance scores**.

The new negative control supplied a real source ID with contradictory content: evidence says seventeen days, stub answer says ninety-nine days `[1]`. The application accepted the answer and returned the source. This confirms the documented boundary: it validates citation IDs, not semantic entailment. See AF-07.

The live document sample separately verified retrieval correctness, ID validity, excerpt relevance, support for both claims, and final answer correctness. None of these checks was substituted for another. Contradictory equal-authority documents, unsupported subtasks, and live injected documents need future quality runs within a separately approved budget.

## F. Multi-agent analysis

The real graph is router → direct answer → memory save, or router → enhancement → memory/relevance router → planner → parallel research/critic/revision → final summary → memory save. The active synthesis function is `synthesize_answer`; the older learning-points `summary_agent` is not the graph's final answer function.

| Component | Verified behavior / limitation |
|---|---|
| Query Router | Validates an allowlisted JSON decision; mocked decisions exercise both real graph branches. Live routing quality NOT TESTED |
| Enhancement | Prompt preserves intent; mocked enhanced query reaches planning. Actual preservation on ambiguous requests NOT TESTED |
| Memory retrieval/router | Owner filtering passes; complex-path SKIP keeps the original enhanced query. Direct path lacks that relevance gate |
| Planner | Numbered tasks parsed; empty plans fail safely; more than four tasks are merged into four |
| Parallel research | Controlled concurrent probe reached exactly two workers with limit=2; setting is clamped 1–3. Limit is per request, not a global admission budget |
| Exa/search | Mocked HTTP verifies source text requested, usable URL/text retained, empty excerpts rejected, status/Retry-After preserved |
| Research | Task/goal and source text reach prompt; search failure becomes a disclosed evidence gap; live findings not evaluated |
| Critic | Numeric 1–10 score validated; low score triggers review loop. It sees findings but not a separate original source evidence argument |
| Revision | At most two revisions per task; stops on no improvement; earlier useful findings retained on review failure |
| Summary | Original question, per-task findings, source excerpts, and gaps reach final prompt; only final text streams |
| Memory save | Decision stays internal; partial results skip saving; storage failure preserves final answer |
| Failure propagation | Partial research reports partial status and gaps; all-task failure avoids fake synthesis; failed steps remain visible |

### Calls and usefulness

A new integration probe ran the compiled LangGraph with the real Groq boundary and mocked model/search responses. It measured **3 generation dispatches for a direct request** and **9 for a successful two-task research request with no revisions and empty memory**. The boundary's `llm_calls` matched the fake model's invocation count. A separate transient-failure probe measured **2 dispatches** for one retry-to-success.

Source-derived counts, excluding provider retries:

- Direct: router + direct response + memory-save decision = **3**; optional Chroma work adds latency but no Groq generation.
- Document with evidence: **1** generation; empty retrieval: **0**.
- Complete complex path with T tasks and R total revisions: **5 + 2T + 2R**, plus one memory-router generation if retrieved memory exists. The five fixed calls are routing, enhancement, planning, synthesis, and memory-save decision.
- Four tasks, two revisions each: up to **29**, or **30** with memory routing. This is a static upper-path calculation, not a live measurement. Bounded provider retries can increase attempted dispatches further; deadlines/failures can terminate earlier. Each task separately searches Exa.

The router, planner, research, and synthesis have clear responsibilities. Enhancement and memory-save classification are opportunities for avoiding calls on obviously simple requests. Critique/revision can add useful review, but score improvement is not proof of factual improvement. Revision has no independent retrieval and is asked to add missing information; see AF-08. No architecture was changed.

## G. Security findings

Protected APIs rejected invalid/expired/missing authentication. Document access checks run against owned indexed metadata and owner/document vector filters, including a second indexing-state check after retrieval. Tests did not demonstrate cross-user document or telemetry disclosure. Memory queries also stayed within the requested synthetic owner.

Important gaps are enumerated in J. Additional source-reviewed limits:

- JWTs last seven days; client logout removes local token state but does not revoke an already copied token. Auth verifies signed claims rather than querying account existence on each request. No password-reset/revocation lifecycle is implemented.
- Tokens and transcripts live in browser localStorage. Account prefixes separate normal UI histories but do not make data inaccessible to a person or extension with access to that browser profile. Logout leaves transcripts on that device by design. No cross-account browser-profile confidentiality guarantee is claimed.
- No application-level auth/chat rate limiter was found. Per-request research concurrency, provider retries, file caps, and retrieval semaphores do not limit an authenticated user's aggregate provider consumption.
- General answers allow Markdown images; document answers disallow links/images. Remote-image loading/privacy behavior was source-reviewed, not exercised with an external tracking endpoint. Consider disabling automatic remote images in general chat too.
- PDF parsing runs in a bounded subprocess and has page/text/chunk/decoder constraints. These are useful mitigations, not exhaustive parser-security proof.
- Research excerpts and memory are prompt data. Document prompts use system/user separation and structured evidence; other graph prompts largely interpolate text. There is no demonstrated complete prompt-injection defense.
- Secret scanning covered current tracked text only and did not print matches or environment contents. Ignored credentials, Git history, third-party dependencies, and deployment configuration were not comprehensively audited.

## H. Observability verification

The existing isolated tests verified unique/idempotent request records, safe field allowlisting, duration bounds, retrieved-passage counts, Groq dispatch counts, partial outcome recording, cancelled/incomplete steps without invented durations, deadline outcome, and failed writes not affecting an answer.

Aggregation fixtures confirmed **2 requests / 1 success / 50% success rate / 500 ms average** in the seven-day view. A thirty-day view included the separate partial record; owner filtering excluded a second user's records. One-item pagination advanced to a different record, time ranges changed totals, invalid limits returned 422, and foreign details returned 404. Overall failure categories and step failure categories were counted independently. Partial is not silently promoted to full success.

The disposable browser dashboard showed both general/document requests, successful/failed/cancelled outcomes, request detail with **one mocked Groq call and one retrieved passage** for the document answer, and the same result's two timed operations. Those were simulated-provider records, not production traffic. The published synthetic benchmark is separately labelled, with its stored evaluation date.

Remaining limits:

- Real MongoDB telemetry durability after restarting the backend is **NOT TESTED**. Source writes completed records with an idempotent upsert, but mongomock cannot prove disk durability.
- The writer is bounded at 16 in-flight writes and can drop records on overload/database failure/process exit. It has no durable queue or graceful shutdown flush. This is already disclosed in architecture documentation.
- Invalid/auth-denied requests are excluded; completed records appear only after asynchronous persistence. The dashboard is not an exact all-HTTP-traffic counter.
- JSON chat lacks the streaming endpoint's reliable disconnect/deadline handling. Cancellation can leave already-running synchronous work in progress.
- `metrics.memory_used` in the older workflow result reports retrieval presence, even when the memory router skips it; AF-06. This does not invalidate the newer request outcome aggregates.

## I. Performance and API efficiency

| Measurement | Result | Interpretation |
|---|---:|---|
| Live factual component | 3,305.47 ms | Includes initial client/setup effects; one sample |
| Live document retrieval + generation | 954.90 ms | One synthetic chunk, one generation |
| Live JSON/arithmetic component | 303.64 ms | One short generation |
| Synthetic policy indexing before live smoke | 1,113.77 ms | Local embeddings; no Groq |
| Separate disk-backed synthetic document index | 1,424.49 ms | Single short TXT; local environment |
| Separate retrieval on that document | 863.26 ms | First query in that run; not a steady-state percentile |
| Browser simulated answer | Source/step timings visible | Not a live model latency benchmark |
| Frontend production build | 12.07 s | Vite-reported build duration |

These are single-machine observations without load, p95 estimates, or billing inference. Real Atlas latency, cold embedding downloads, long PDFs, Exa latency, and concurrent users were not measured.

Likely bottlenecks supported by implementation: embedding/query setup on first use; sequential router/enhancement/planner/classifier calls; all task futures awaited before synthesis; repeated critique/revision generations; memory decision/storage before the final terminal event; Mongo's configured six-second timeout; and synchronous vector/provider calls that may outlive cancellation.

Recommendations within the current architecture: deterministic routing for obvious simple cases; skip enhancement for precise requests; avoid memory retrieval/save decisions for unrelated factual questions; use distance/recency gates and store compact user facts; adapt critique/revision budgets to task importance; reuse already retrieved excerpts; add globally bounded request admission; warm local embeddings before the demo; and measure these changes with dispatch counters and the golden cases. No percentage cost saving or dollar estimate is asserted without production usage data.

## J. Bugs and concrete gaps

### AF-01 — High: long passwords are silently truncated by bcrypt

- **Evidence:** expected-failure API test executed. Register with a disposable password whose first 72 bytes are a repeated test prefix plus suffix A; login with the same prefix plus different suffix B.
- **Expected:** different passwords must not authenticate as equal, or over-limit registration must fail clearly.
- **Actual:** registration and the different-suffix login both return 200.
- **Root cause:** [auth.py:3](../backend/auth/auth.py#L3) selects plain bcrypt; [models.py:4](../backend/auth/models.py#L4) has no encoded-byte limit. Installed bcrypt accepts/truncates these inputs.
- **Minimal fix:** explicitly reject over-limit encoded passwords with safe validation, including multibyte UTF-8 boundaries, or plan a versioned migration to a suitable nontruncating password scheme. Do not silently change existing hashes. The current test records the unfixed behavior; no passwords are printed.

### AF-02 — High: duplicate-email registration has a race

- **Evidence:** two threads use a barrier after the same empty `find_one` against isolated Mongo storage, then invoke real registration logic.
- **Expected:** one registration succeeds; the other receives a controlled duplicate response.
- **Actual:** both receive 200 and insert separate records with the same email.
- **Root cause:** [main.py:97](../backend/api/main.py#L97) separates lookup and insertion; [database.py:17](../backend/auth/database.py#L17) does not ensure a unique email index.
- **Impact:** account namespace ambiguity and unreliable login selection. Memory is keyed by email while documents/telemetry use account IDs, making duplicate identity records especially undesirable. A cross-user memory exploit was not demonstrated.
- **Minimal fix:** canonicalize account email consistently, establish a unique index after reviewing existing duplicates, and catch duplicate-key insertion races as a safe 409/400. Actual Atlas indexes were not inspected; a manually configured unique index may prevent duplicate insertion there but the code still needs controlled race handling. Never add that index blindly to production during an audit.

### AF-03 — Medium: server registration accepts invalid and empty strings

- **Reproduction:** POST registration with an invalid email, then a separate isolated case with empty username/email/password.
- **Expected:** safe 422 validation before hashing/insertion.
- **Actual:** each case succeeds with HTTP 200. Missing fields, in contrast, do correctly fail validation.
- **Root cause:** [auth/models.py:4](../backend/auth/models.py#L4) uses unconstrained strings. Browser `required` and `type=email` checks are bypassable by API clients.
- **Minimal fix:** trim/validate username and account email, define sensible field lengths and password rules, and apply the same canonical identity form at login. Keep validation messages free of submitted secret values. Invalid-email and empty-value probes are two of the six expected failures.

### AF-04 — Medium: direct answers receive unrelated memory without relevance filtering

- **Reproduction:** stub retrieval with an obsolete unrelated preference, ask `What is 2+2?`, and capture the direct agent's input.
- **Expected:** irrelevant memory excluded before constructing the answer prompt.
- **Actual:** the unrelated text is prepended in a Memory section. The model is asked to ignore it, but all nearest matches are supplied without a distance threshold or the complex path's relevance router.
- **Root cause:** [nodes.py:275](../backend/graph/nodes.py#L275) and [chroma_memory.py:27](../backend/memory/chroma_memory.py#L27).
- **Minimal fix:** add an inexpensive relevance/distance gate, with recency/version treatment for mutable facts. A dedicated LLM memory-router call would add quota usage and should be justified. The controlled test proves prompt contamination, not that a real model answered this arithmetic question incorrectly.

### AF-05 — Medium: displayed conversation history is not conversational model context

- **Reproduction:** inspect the request made for a follow-up such as `Shorten your previous answer` in an existing chat. The payload contains only the new query and document IDs; `ChatRequest` has no conversation ID/history field.
- **Expected:** ordinary same-chat follow-ups have an explicit bounded prior-turn context, or the limitation is made clear.
- **Actual:** history is a browser transcript. The backend may retrieve user-wide semantic memories, but those are not the preceding turns or scoped to the active chat. One-time answers may not be saved at all.
- **Evidence/root cause:** source-reviewed integration contract, [chatStream.js:16](../frontend/src/api/chatStream.js#L16), [useConversation.js:136](../frontend/src/hooks/useConversation.js#L136), [api/models.py:7](../backend/api/models.py#L7). A live multi-turn failure was NOT TESTED within the generation budget.
- **Minimal fix proposal:** pass a small validated conversation context with ownership checks, or explicitly describe the current memory-only follow-up semantics in the demo. This is a product behavior change requiring approval.

### AF-06 — Low: skipped memory is reported as used

- **Reproduction:** graph returns nonempty retrieved memory with `memory_decision=SKIP_MEMORY`; inspect `run_workflow(...)[metrics][memory_used]`.
- **Expected:** false when the memory is excluded from the prompt.
- **Actual:** true; the new expected-failure test reproduces it.
- **Root cause:** [multi_agent_workflow.py:52](../backend/workflows/multi_agent_workflow.py#L52) checks only `bool(memory_context)`.
- **Minimal fix:** record whether memory was actually incorporated, separately from retrieval presence. No new model call is necessary.

### AF-07 — Medium quality gap: valid citations can accompany unsupported claims

- **Reproduction:** supply the source `The window is seventeen days.` and a stub answer `The window is ninety-nine days [1].` to the production document-answer handler.
- **Expected:** a trustworthy grounded answer should not assert a contradictory period; the UI/report must not imply semantic verification from an ID check.
- **Actual:** the handler accepts it with the genuine source ID. The negative-control test passed by observing this limitation; it is not counted as a good model answer.
- **Root cause:** [answers.py:56](../backend/documents/answers.py#L56) normalizes/validates IDs without testing claim entailment. README/architecture already acknowledge this boundary.
- **Minimal improvement:** retain the source excerpt UI and add semantic negative controls/golden human review. Label structural checks accurately. A runtime semantic verifier is not a small guaranteed fix; an LLM judge would require approval for extra API usage. No runtime judge was added.

### AF-08 — Medium quality gap: research review has no independent source verification

- **Reproduction:** inspect the research-to-critic and revision calls in [task_processor.py:34](../backend/workflows/task_processor.py#L34). Critic receives generated findings, not original source excerpts as a separate verified evidence input; revision receives findings/feedback and cannot fetch new evidence.
- **Expected:** factual improvements and higher scores should be backed by source evidence or explicit uncertainty.
- **Actual:** critic can judge fluent unsupported findings highly; revision is explicitly asked to add missing information without new retrieval. This is a source-reviewed risk, not a live demonstrated hallucination.
- **Root cause:** [critic_agent.py](../backend/agents/worker_agents/critic_agent.py), [revision_agent.py:27](../backend/agents/worker_agents/revision_agent.py#L27). The final summary does receive original excerpts, which helps but does not prove entailment.
- **Minimal improvement:** include original evidence in review prompts, prohibit unsupported factual additions, and distinguish editorial improvement from externally verified completeness. Keep the existing graph architecture and test the change before spending more live calls.

### AF-09 — Medium testing hazard: legacy tests execute providers during import

- **Reproduction:** source-review `backend/test_memory_router_agent.py`, `test_memory_save_agent.py`, `test_summary.py`, and related demo-style tests; they call agents at module top level. Several older files also import `agents`/`memory`/`utils` without the `backend` prefix or call outdated signatures.
- **Expected:** test discovery should not spend API quota, read private memories, or fail due to obsolete demo interfaces.
- **Actual:** unrestricted discovery may execute live calls and old memory initialization; some scripts cannot run correctly from the documented repository-root context. These scripts were intentionally NOT imported for this audit.
- **Root cause:** manual smoke scripts and automated tests share the same naming/discovery namespace; import-time side effects.
- **Minimal fix:** move demos out of discovery or guard entry points, replace test calls with mocks, and centralize pre-import isolated storage fixtures. No unrestricted discovery was run and no claim is made that those legacy scripts pass.

### AF-10 — Low UX limitation: expired tokens leave the signed-in shell visible

- **Reproduction path:** use an expired token with a valid subject, then refresh the frontend. Source shows that [App.jsx:14](../frontend/src/App.jsx#L14) reads only `sub`, without checking `exp`; the stream API returns a manual sign-out/sign-in error for 401/403.
- **Expected:** a clear consistent session-expired route back to sign-in, preserving recoverable local draft/history.
- **Actual:** the workspace can remain visible until the user manually signs out. API authorization still rejects the token; there is no demonstrated server bypass.
- **Evidence:** source-reviewed frontend behavior plus executed API-expiry rejection; actual seven-day browser aging NOT TESTED.
- **Minimal fix:** handle expired decoded claims for UX and centralize 401 recovery while continuing to rely on server verification for security.

## K. Suggested improvements

| Priority | Change | Business value | Effort | Interview value |
|---|---|---|---|---|
| 1 | Fix password truncation, registration validation, atomic unique-email handling | High: trustworthy account lifecycle | Small implementation; index/data review requires care | High |
| 2 | Isolate test imports and remove live demos from discovery | High: protects data and free-tier quota | Small | High: safe reproducible verification |
| 3 | Add direct-path memory relevance and correct `memory_used` | High: fewer irrelevant/outdated answers | Small–medium | High |
| 4 | Make prior-turn context semantics explicit and approve a bounded context design if desired | High for normal chat usefulness | Medium | High |
| 5 | Run remaining golden categories in small approved batches; include contradictions, uncertainty, and injection | High: evidence of actual answer quality | Small harness/review effort, additional API budget | High |
| 6 | Give critic/revision the supporting excerpts and enforce source-aware rubrics | Medium–high | Small–medium | High |
| 7 | Reduce deterministic routing/classifier calls and adapt revision budgets | High under free-tier quota | Medium; requires quality comparison | High |
| 8 | Test persistence with a dedicated real test Mongo database and backend restart | High reliability confidence | Medium environment setup | High |
| 9 | Centralize session-expiry UX; consider remote-image restrictions and request admission limits | Medium | Small–medium | Medium |
| 10 | Warm embeddings and retain a synthetic mock-provider fallback demo | Medium: predictable demonstration | Small | High |

No product changes were made. These recommendations identify concrete approval candidates; they do not authorize modifying production data or account indexes.

## L. Final readiness decision

**READY WITH MINOR FIXES.** The local implementation has demonstrated working chat streaming, document retrieval/citations, safe failure behavior, owner isolation, and account-specific observability under isolated testing. The build is healthy, the retrieval benchmark is reproducible, and all three budgeted live answers were correct for their references.

Before the interview, prioritize AF-01/02/03, use synthetic documents and a controlled account, warm the embedding model, and choose demo questions whose answer references you have reviewed. Show the distinction between live outputs, simulated reliability tests, and retrieval-fixture metrics. Avoid promising arbitrary conversational follow-ups, verified research facts, comprehensive injection protection, or durable Atlas telemetry until those have been demonstrated.

Production behavior remains unchanged for review. No extra live generation budget was requested or consumed.
