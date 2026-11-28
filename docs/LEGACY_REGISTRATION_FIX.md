# Registration with blank legacy email records

## Root cause and scope

Registration called `ensure_email_index()` before inserting an account. Its
preflight rejected every invalid existing email, so one legacy record with an
empty email blocked all new signups. Login used a separate lookup and continued
to work for valid accounts. The empty username was not the index blocker.

This change preserves existing account documents. It does not infer ownership,
delete/archive records, assign replacement addresses, change passwords or IDs,
or migrate references. No production connection or index operation was used to
develop or test it. RAG, LangGraph, frontend, and observability are unchanged.

## Smallest safe policy change

- Missing, null, and **exactly empty string** email fields remain reported as
  invalid but no longer block registration. They cannot represent an email
  accepted by the existing registration/login validators.
- Other malformed values still block preparation: nonempty invalid strings,
  whitespace-only strings, numbers, arrays, and objects require administrator
  review. A blank username does not exempt an otherwise usable email identity.
- Case/whitespace-normalized duplicate nonempty email identities still block
  preparation. No account is selected, merged, or rewritten to resolve them.
- New requests retain all existing username/email/password validation. New
  emails are stripped/lowercased before insertion. Existing case/whitespace
  spellings retain their original identity, password hash, and JWT subject;
  identity lookup uses the same Python normalization for old and new addresses,
  including Unicode whitespace/case, and reserves those identities at signup.

The new index is:

```javascript
db.users.createIndex(
  { email: 1 },
  {
    name: "unique_account_email",
    unique: true,
    partialFilterExpression: { email: { $type: "string", $gt: "" } },
    collation: { locale: "simple" }
  }
)
```

Every newly accepted email is a nonempty string and is covered by the unique
constraint. MongoDB arbitrates simultaneous canonical-email inserts; the losing
request keeps the existing safe HTTP 400 duplicate response. The Python lock is
only for index preparation, not a replacement for database uniqueness.

This partial filter is **not an email-format validator**. It includes nonempty
strings; application preflight rejects malformed nonempty legacy values before
building it. MongoDB `$type` can also match array elements, so arrays deliberately
remain blocking preflight errors rather than being treated as excluded records.
See [MongoDB partial-index documentation](https://www.mongodb.com/docs/manual/core/index-partial/).

## Legacy identity and index migration boundaries

A separate canonical-email field was considered. Indexing that field only for
new accounts would leave existing identities outside the constraint; a complete
approach would need a reviewed backfill of legacy accounts. That would modify
existing data and is unnecessary for the reported blank-record case.

The selected approach indexes the existing email field. Equivalent full unique
indexes and exact compatible partial unique indexes are reused. Sparse indexes,
different partial filters, non-simple collations, or nonunique indexes under the
reserved name are not silently replaced. Index errors fail closed. No index is
dropped automatically; an incompatible reserved index requires administrator
review. An existing full unique index is not converted to a partial one.

Legacy identity lookup scans email/ID metadata and fetches a password hash only
for the unique matching account. This is a simple O(number of accounts) trade-off
for a small portfolio project; scaling it would need a reviewed canonical-field
migration, not an unpopulated field indexed only for new accounts.

The index enforces stored email values; it does not trim/lowercase arbitrary
database writes. Preflight detects existing normalized collisions, legacy lookup
checks reserve existing spellings, and all new application writes are canonical.
**Stop outdated registration writers during rollout.** Later imports, direct
database edits, or other services must follow the same policy. Supporting arbitrary
concurrent noncanonical writers would require a separately approved schema and
identity migration; this patch does not claim that guarantee.

## Required Render deployment steps — not performed

1. Authorize the index change and deploy the updated backend in a controlled
   rollout without old registration writers. Do not alter the blank account or
   assume it is disposable. No account-data migration is needed for that record.
2. In the deployed repository root, using Render's existing database configuration,
   run the read-only check:

   ```bash
   python -m backend.auth.check_accounts
   ```

   For the reported six-account dataset, if it has not changed, expect one invalid
   record and one `unaddressable_email_records`, with zero duplicate groups. That
   combination is eligible. Other malformed values or duplicate identities still
   require review; do not remove them merely to force preflight to pass.
3. After approval, explicitly prepare/verify the index:

   ```bash
   python -m backend.auth.check_accounts --create-index
   ```

   This is an index write, not an account update. It must succeed before declaring
   signup fixed. The application also retains its existing first-registration
   index-preparation path; authorize index creation as part of deployment.
4. Confirm the expected index options and test registration with an authorized
   test identity, duplicate rejection, and an existing-user login. Keep secrets
   and account contents out of shared logs. No such production tests were run here.

## Validation

Final backend regression result: **106/106 passed** in 74.092 seconds, with zero
failures, errors, or skips. This includes 22 authentication tests (nine added for
this follow-up), plus existing memory, conversation-context, chat/SSE, document
RAG, retrieval-evaluation, and observability suites. The explicit module list was
`backend.test_auth_security`, `backend.test_memory_policy`,
`backend.test_audit_regressions`, `backend.test_conversation_context`,
`backend.test_chat_workspace`, `backend.test_document_rag`,
`backend.test_rag_evaluation`, and `backend.test_observability`.

Before imports, the runner disabled dotenv loading, supplied disposable process
settings, replaced MongoDB/Chroma with in-memory clients, and blocked external
socket connections while allowing Windows event-loop sockets on loopback.
Production accounts, credentials, and indexes were not inspected or modified.
Python compilation and Git whitespace checks passed. No frontend code changed;
frontend checks were not needed. No commit or push was made.

Tests use synthetic MongoDB records, ephemeral Chroma, and mocked providers.
Coverage includes preserving blank/null/missing records, successful new signup
and login, invalid new input, legacy case/whitespace identities, normalized legacy
duplicates, concurrent case-variant signups, index reuse/conflicts/failures, and
read-only versus explicitly index-writing checker modes.

`mongomock` does not correctly apply partial filters when checking duplicates
during an index build. Cold-build coverage therefore checks each excluded legacy
form individually; duplicate excluded records are tested with an existing partial
index. Concurrent tests model MongoDB's atomic constraint check because mongomock's
check/insert pair is not atomic. These are mocked storage tests, not a claim of a
real MongoDB integration run. No local `mongod` was available, and production
MongoDB was deliberately not contacted. Administrator-approved index creation and
verification on Render remain the deployment gate.
