# Bounded conversation context — AF-05

The workspace now supplies a bounded snapshot of completed earlier turns from the active conversation to both `/chat` and `/chat/stream`. The latest question remains a separate input. No chat database, Redis instance, model summarizer, new dependency, or additional model generation was introduced.

## Request and response lifecycle

1. React captures the active conversation's eligible earlier turns **before** starting a request. Retry captures only turns preceding the retried message. Switching to another conversation during streaming cannot change that captured context.
2. A request includes an opaque `conversation_id` and optional `history`. Each history item contains a clipped `query`, clipped `answer`, `document_ids`, and a server-issued `receipt`. There are no client-supplied system/developer roles, source excerpts, or ownership permissions in this schema. Extra fields on history entries are rejected.
3. FastAPI authenticates the request and verifies every receipt against the authenticated subject/account ID, conversation ID, turn text, and document selection. Tampered text, another user's receipt, a different conversation ID, or a changed document set returns a safe 422 before invoking an agent.
4. Verified text becomes request-local LangGraph state or a separate document-prompt field. It is not stored in a process-global conversation cache and is not placed in Chroma.
5. A successful, fully completed response returns `context_turn`: a bounded copy of the current question/answer with a receipt. JSON chat returns it inside `response`; SSE returns it in the terminal `done` event. Partial/failed/cancelled results do not issue usable turn receipts. React stores this metadata alongside the existing local transcript and reuses it after refresh.

The receipt is a domain-labelled HMAC-SHA256 over canonical JSON using the existing configured signing secret. No credential or JWT setting is changed. A receipt is not an access JWT and cannot authenticate an API request. Receipts and document IDs are never sent to the model; only the validated question/answer text is supplied as conversation data.

## Limits and cost control

| Limit | Value |
|---|---:|
| Previous completed turns | 4 pairs / 8 messages maximum |
| Historical question | 1,024 UTF-8 bytes per turn |
| Historical answer | 2,048 UTF-8 bytes per turn |
| Combined historical question/answer list | 8,192 UTF-8 bytes including compact JSON serialization/escaping |

The frontend keeps the newest eligible turns that fit, in chronological order. The server independently enforces both count and byte limits. UTF-8 boundaries are preserved; clipped strings end with `[truncated]` within their byte budget. The full answer displayed in the transcript is unchanged. Long previous answers can therefore be only partly available to a follow-up; the prompt instructs the model not to invent omitted text.

The existing latest-question limits and 96 KiB HTTP chat-body cap remain in force. The 8 KiB limit is a byte budget for the serialized prior dialogue, **not a claim about an exact tokenizer count or total prompt size**. Task instructions, the latest question, document passages, and fresh research findings have their own existing limits. History is supplied only to the router, enhancement, planner, direct answer, and final synthesis that need it; research workers receive their planned tasks rather than another full transcript copy.

## Conversation history versus semantic memory

| Conversation context | Long-term Chroma memory |
|---|---|
| Explicit previous turns from one active conversation | Selected saved knowledge/preferences associated with an account |
| Bounded, chronological, request-local snapshot | Similarity retrieval of stored summaries |
| Server receipts bind it to account, conversation, and document set | Existing account/email metadata filter |
| Stored with the browser transcript; no new backend store | Persistent local vector collection |
| Used to resolve “that”, shorten a preceding answer, or continue a plan | Used to recall relevant longer-term context across chats |

When verified previous-turn context exists, the general graph skips semantic-memory retrieval/routing and memory-save/storage operations for that request. This prevents unrelated saved context from replacing the active discussion and prevents copying follow-up transcripts into long-term memory. First-turn and legacy requests without context retain the semantic-memory path, now filtered separately as described in [Memory fixes](MEMORY_FIXES.md). Long-term memory remains intentionally account-wide; it is not evidence that two chat transcripts belong together. Those relevance/usage fixes were a separate follow-up to AF-05.

## Document-grounding boundaries

Document context is eligible only when its signed document-ID set matches the current selection. Changing/deselecting documents excludes incompatible earlier turns. Document ownership and indexed/deleted status are still checked by the existing retrieval code for every new question; a receipt grants no file access.

For short follow-ups, the retrieval query appends topic hints from at most two earlier **user questions**, each limited to 512 bytes, after up to 2,048 bytes of the latest question. Old assistant answers, excerpts and citation IDs are not retrieval evidence. The answering prompt contains three distinct fields: the current question, fresh numbered evidence, and previous conversation turns. Its system instructions permit prior text for resolving references but require current evidence for document claims and citations.

If current retrieval returns no passages, the existing insufficient-evidence response is returned without a model call even if history contains a confident answer. Current citation normalization/ID validation, JSON formatting, page/chunk source details and streaming remain in use. A valid citation still does not establish semantic support; the original AF-07 limitation remains. No runtime LLM judge or claim-verification service was added.

## Trust and isolation limitations

- Browser transcripts are untrusted. A receipt establishes that this backend issued these bounded bytes for this identity/conversation/document scope; it does **not** prove that an earlier model answer is true, harmless, or supported by a document.
- History enters model prompts in structured JSON within a human message. Old assistant text is never promoted into a system message or the verified evidence array. Constant system instructions reject old role markers/commands and prioritize the latest question. This is a structural/prompt boundary, not a guarantee of complete prompt-injection resistance.
- The server has no authoritative conversation ledger. A client can omit, replay, duplicate, or reorder its own valid turns, or choose to reuse an identifier it already owns. The server cannot prove completeness, chronology, or what the user actually saw. It does reject using a receipt under a different account, subject, conversation identifier, or document set.
- Frontend history selection is account/conversation scoped, but browser localStorage is not encrypted or protected from someone with access to that browser profile. The existing logout/storage semantics remain unchanged.
- Old transcript entries without receipts remain visible but are not automatically trusted/imported into model context. A fresh completed turn starts eligible context. Failure, cancellation, and partial-answer entries are excluded.
- Receipts are stateless and have no separate expiry/ledger revocation. API authentication is still mandatory on every request. Signing-secret rotation invalidates old receipts; start a new chat after a verification error. No credentials are rotated by this change.

## Regression verification

Tests use mocked generation/search and isolated database/vector storage. The new backend tests exercise direct JSON and SSE follow-ups through the real graph/answer component, complex-path enhancement/planning/synthesis, data-only prompt roles, concurrent users/sessions, receipt tampering/scope rejection, exact byte/count limits, Unicode clipping, authentication, partial/failure exclusion, unchanged citation output, changed-document scope, and insufficient evidence despite a confident old answer.

New frontend tests exercise active-account/chat selection, retry cutoffs, pending/error/partial/unsigned exclusion, recent-turn/UTF-8 budgets, selection changes, refresh serialization, immutable request snapshots, actual transport payloads, SSE receipt/source handling, old transport callers, and safe validation errors. They test the pure selection and streaming transport code; they do not claim a new manual browser or screen-reader test.

### Backend suite

**PASS:** 81 tests in 61.414 seconds: **79 passed**, two pre-existing memory expected failures (AF-04/AF-06), zero unexpected failures/errors/skips. All **14 new conversation-context tests** passed. Existing authentication, chat, document/RAG evaluation, cancellation, and observability regressions were included.

Run the explicit modules with isolated imports first; do not discover the old live-provider demo scripts:

```powershell
.\venv\Scripts\python.exe -m unittest backend.test_conversation_context backend.test_auth_security backend.test_chat_workspace backend.test_document_rag backend.test_rag_evaluation backend.test_observability backend.test_audit_regressions -v
```

The executed combined run additionally blocked real Groq/Exa calls and redirected all database/vector initialization. Detailed temporary results are under `%TEMP%\agentflow-context-20261122`.

### Frontend tests

**PASS:** 10 conversation-context/transport tests and five SSE parser tests, **15/15 total**.

```powershell
node frontend/audit/conversationContext.test.mjs
node frontend/audit/events.test.mjs
```

### Frontend lint and build

`npm.cmd --prefix frontend run lint` — **PASS**. `npm.cmd --prefix frontend run build` — **PASS**, 2,090 modules, Vite-reported 3.73 seconds. The build used the execution permission required by Vite on this Windows sandbox; no dependency change was needed.

### Python compilation and Git whitespace

`venv\Scripts\python.exe -m compileall -q backend` and `git diff --check` — **PASS**, including separate whitespace/conflict-marker checks on new files. No production data, credentials, Atlas settings, or authentication policies were changed for this work. No commits or pushes were made. Mocked follow-up results establish correct context plumbing and deterministic boundaries, not real-model answer accuracy. **Zero live Groq/Exa requests** were used for this change.
