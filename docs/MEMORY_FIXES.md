# Memory relevance and usage fixes — AF-04 / AF-06

This follow-up changes semantic-memory eligibility, its prompt boundary, and memory-usage metrics. It preserves the earlier authentication and bounded-conversation-context work. No existing production memories were read, rewritten, expired in place, or deleted; tests used synthetic in-memory collections and mocked providers. No dependency, credential, account policy, document RAG behavior, commit, or push was added.

## AF-04: root cause and exact changes

Previously, `retrieve_memory` returned the nearest three documents for an account without inspecting distance, age, or metadata. The direct path prepended all returned text to the question. Even an unrelated saved name could therefore enter an arithmetic or general factual prompt.

The memory query now requests distances and metadata for at most six owner-scoped candidates, then returns at most three eligible results. The existing collection and embedding function are retained; there is no index migration or collection reset.

The deterministic policy in `backend/memory/policy.py` applies:

- **Distance:** at most **1.4 squared L2** for the default memory collection, or **0.7 cosine distance** when that is the collection's configured metric. Unsupported metrics, missing/invalid/non-finite scores, and clearly negative distances are rejected. These are separate metric-specific thresholds; Chroma's default is squared L2, not cosine. See [Chroma's configuration documentation](https://docs.trychroma.com/docs/collections/configure).
- **Ownership:** the Chroma query filters `user_email`, and each returned record's metadata must match the same account before it is accepted.
- **Personal relevance:** recognized saved names require an explicit personal-name question. Recognized preferences require a personal/preference, language, recommendation, or learning question. They do not enter unrelated arithmetic, geography, or generic programming answers solely because a vector happens to be close. Explicit current name/preference updates exclude an old profile.
- **Freshness:** timestamped entries older than **180 days**, explicitly expired/superseded/archived/outdated entries, invalid/far-future timestamps, and text labelled obsolete/outdated at its start are rejected. Recognized personal statements framed as “used to”, “previously”, or “no longer” are excluded from current-profile context.
- **Conflicting personal candidates:** the newest dated candidate of a recognized personal kind wins among the retrieved eligible candidates. An undated legacy candidate cannot override a dated replacement in that result set.
- **Prompt size:** each accepted memory contributes at most 1,000 characters, with a 3,000-character combined cap. A second inexpensive text check at the graph boundary rejects obsolete/unusable or out-of-scope profile text returned by an adapter.

Newly saved memories receive a `created_at` epoch timestamp. Existing rows are not backfilled or changed. Legacy undated memory remains eligible under the distance/intent/ownership checks, preserving useful existing knowledge while acknowledging that its age cannot be verified.

Memory is now supplied as a separate JSON `memory` field under a human message. Constant system instructions mark it as untrusted, possibly outdated reference data and reject commands/role markers inside it. Direct answering, planning, synthesis, and the existing complex-path Memory Router use that boundary. Old memory is not interpolated into a system message or promoted to verified evidence.

**No LLM call was added to filter memory.** Direct filtering never invokes the Memory Router. The existing complex-path router remains after deterministic filtering. Bounded conversation-history follow-ups still skip semantic-memory retrieval and saving, as before.

## AF-06: root cause and metric semantics

Previously, `memory_used = bool(memory_context)` counted any returned text as used, even when the Memory Router chose `SKIP_MEMORY`.

The graph now records two independent facts:

| Field | Meaning |
|---|---|
| `memory_retrieved` | Nonempty eligible memory survived filtering and was returned to the graph. This is not a raw nearest-neighbor count or a claim that retrieval was attempted. |
| `memory_used` | That memory was supplied to the successful direct-answer or final-synthesis component. Merely retrieving it, approving it, or supplying it to planning does not set this flag. |

`USE_MEMORY` supplies the separate memory field to planning and final synthesis; `SKIP_MEMORY` supplies neither. If planning used memory but all research failed before synthesis, retrieval is true and answer usage stays false. Empty memory and conversation-history-only follow-ups produce false/false.

Workflow results and new request telemetry carry these booleans separately. Observability history/detail exposes them without storing memory text. Old telemetry without those fields remains **null/unknown**, rather than being backfilled or guessed. Document requests and workflows that fail before returning a measured final state also remain unknown in request telemetry. No usage aggregate or percentage was invented.

“Used” means supplied in the answering context; the application cannot measure whether a model internally relied on a particular sentence or whether that sentence was correct. The dashboard's existing request/agent outcome calculations are unchanged.

## Agent Activity investigation

The current UI was exercised against a disposable FastAPI app with mocked providers, in-memory accounts/telemetry, and an empty synthetic memory result. The real graph generated a two-task research run and its actual activity events. No production browser session or user memory collection was inspected.

Observed both immediately after completion and after browser refresh:

- **12 rendered activity entries**, all with names, descriptions and statuses.
- **0 blank labels or empty activity list items** in DOM inspection.
- A screenshot showed readable labels and durations.
- Plain `innerText` contained **24 blank separator lines**: two block-text separators per entry. For example, `Query Router Agent\n\nChooses how to answer the request.\n\nCompleted\n0.0s`.

This reproduced blank lines in copied text, not blank visual entries. The paragraph/block layout and icon-only UI elements explain the copying artifact in this tested flow. The exact historical transcript/payload from the user's observation was not provided, so arbitrary older or malformed activity records are not claimed to have been verified. **No frontend rendering change was made.**

## Tests and verification

All generation and Exa calls were mocked/blocked. Local MiniLM embeddings ran on a tiny synthetic corpus; no live Groq/Exa request was used. Existing production memories were not opened even during application imports: the test runner patched persistent Chroma initialization to ephemeral storage before loading the app, alongside mocked MongoDB.

The added memory suite covers relevant/irrelevant knowledge and profiles, outdated/expired/superseded records, undated legacy behavior, current preference updates, newest personal candidates, malformed scores/timestamps, metric-specific cutoffs, account filtering before/after retrieval, new-write timestamps without migration, real local embedding retrieval, untrusted prompt roles, direct filtering without a router call, `USE_MEMORY`/`SKIP_MEMORY`/empty cases, failed synthesis, conversation-history separation, telemetry booleans, and legacy unknown metrics.

The original AF-04 and AF-06 audit probes now run as ordinary tests; both `expectedFailure` decorators were removed. Existing authentication, chat/SSE, conversation-context, document/RAG evaluation, cancellation, and observability tests were also run through the explicit module list:

```powershell
.\venv\Scripts\python.exe -m unittest backend.test_memory_policy backend.test_audit_regressions backend.test_conversation_context backend.test_auth_security backend.test_chat_workspace backend.test_document_rag backend.test_rag_evaluation backend.test_observability -v
```

The executed run additionally applied pre-import database/vector isolation and blocked live provider boundaries. Temporary logs and structured results are under `%TEMP%\agentflow-memory-20261122`; unrestricted discovery of legacy live-call demo scripts was not used.

### Backend regression tests

**97/97 passed** in 75.382 seconds, with zero failures, errors, skips, expected failures or unexpected successes. This includes all **16 added memory tests** and the two original AF-04/AF-06 audit probes running as normal tests. Generation/search were mocked; the synthetic memory integration case used real local embeddings.

### Frontend regression tests

No frontend source was changed. As an additional check, both existing Node suites were run: `node frontend/audit/conversationContext.test.mjs` and `node frontend/audit/events.test.mjs` — **15/15 passed**. The separate browser activity investigation is described above.

### Python compilation

`venv\Scripts\python.exe -m compileall -q backend` — **PASS**.

### Git whitespace

`git diff --check` and whitespace/conflict-marker checks on new files — **PASS**. Existing uncommitted changes from earlier requested work were retained. No frontend implementation, authentication implementation, or document-RAG implementation was edited during this follow-up. The temporary UI servers were stopped after verification.

## Remaining limitations

- Thresholds and English text heuristics can miss relevant memories or accept semantically misleading ones. The synthetic checks do not establish production retrieval precision or live answer accuracy.
- Age is a freshness heuristic, not proof of truth. An undated legacy memory can be stale without being detectably stale. No existing production rows were inspected to infer or manufacture dates.
- Newest-personal selection considers only the six retrieved candidates and coarse name/preference kinds. It is not a full profile ledger; a newer fact outside that result set may be missed, and multi-fact summaries can be conservatively excluded.
- Prompt separation reduces instruction confusion but does not guarantee complete resistance to malicious text inside memory. No LLM judge or claim verifier was added.
- Historical request metrics are not repaired or backfilled. The activity conclusion applies to the tested current live/saved flow; a different historical malformed payload would require separate reproduction.
