# Authentication follow-up: AF-01, AF-02, AF-03

Date: 2026-11-22. Scope: authentication validation, password verification/storage, email identity lookup, and unique-index preparation only. The original [audit report](FINAL_AUDIT_REPORT.md) remains a record of the pre-fix results.

Follow-up: [registration with blank legacy records](LEGACY_REGISTRATION_FIX.md)
documents the current partial-index policy and deployment steps. The full-index
preflight behavior and manual-action discussion below describe the earlier fix.

## Root causes and fixes

**AF-01:** plain bcrypt discarded password bytes after byte 72. New passwords now use Passlib's already-installed, versioned `bcrypt_sha256` scheme. It hashes the full UTF-8 input before bcrypt, so ASCII and Unicode suffixes remain significant. The context still verifies legacy bcrypt hashes. No stored password hash is rewritten automatically and no dependency was added. This is the library's supported composition, not an application-specific prehash; see [Passlib documentation](https://passlib.readthedocs.io/en/stable/lib/passlib.hash.bcrypt_sha256.html).

Passwords are nonblank, valid Unicode, NUL-free, and at most **1,024 UTF-8 bytes**. They are never trimmed or Unicode-normalized. Existing short valid passwords remain accepted; this change does not introduce a new minimum-strength requirement. Legacy bcrypt verification explicitly rejects input over **72 UTF-8 bytes**, because a legacy hash cannot distinguish its original suffix from another suffix. An account whose original password exceeded that legacy limit needs an owner-approved password reset; its full original password cannot be recovered or safely migrated from the truncated hash. No reset feature or automatic account migration was added.

**AF-02:** lookup-then-insert had no database uniqueness guarantee. Registration now prepares/verifies a full, non-sparse unique MongoDB index on `email`, after checking existing email data. Every new email is canonicalized before insertion. MongoDB resolves insert races across processes; `DuplicateKeyError` produces the same safe HTTP 400 `Email already exists` response as a sequential duplicate. Equivalent existing unique indexes are reused. Conflicting index options are not dropped or replaced. See [MongoDB unique-index documentation](https://www.mongodb.com/docs/manual/core/index-unique/).

**AF-03:** auth request models used unconstrained strings. The server now validates username, email and password, with safe HTTP 422 messages that do not echo submitted values:

- Username: trimmed, 1–80 characters, no control/format/surrogate characters.
- Email: trimmed and lowercased identically at registration and login; bounded unquoted ASCII mailbox syntax, local part at most 64 characters, total at most 254, valid domain labels, no internal whitespace or malformed dots. Quoted local parts, SMTPUTF8 addresses and address literals are outside this application's accepted format. No DNS/deliverability lookup is performed.
- Password: the byte/Unicode rules above; values are excluded from model representations.

Legacy valid accounts with differently capitalized or surrounding-whitespace email fields can still sign in through an escaped, anchored lookup. Their stored email spelling, account ID, password hash, and JWT subject are preserved, so existing memory ownership is not silently remapped. Multiple records matching one normalized identity fail safely for administrator review rather than arbitrarily selecting an account. New signups check these legacy identities too.

## Existing account preflight and manual action

A **real, read-only** preflight inspected email fields only and reported:

| Check | Count |
|---|---:|
| Existing accounts | 6 |
| Duplicate normalized-email groups | 0 |
| Accounts in duplicate groups | 0 |
| Noncanonical email spellings | 0 |
| Emails outside the accepted validation policy | 1 |

No addresses, passwords, hashes, credentials, or account identifiers are included here. No production account was merged, deleted, corrected, or migrated. No production index was created by this work.

**Manual review is required for the one flagged email before index preparation is enabled on the production collection.** Privately inspect that account's email, determine whether it needs an owner-approved correction or a deliberately supported legacy format, and preserve its account ID and password hash. Do not delete the account just to make the preflight pass. The automated checker intentionally provides counts only; use an authorized database console to inspect the actual record privately.

From the repository root, repeat the default read-only check:

```powershell
.\venv\Scripts\python.exe -m backend.auth.check_accounts
```

After the existing data is explicitly reviewed and the preflight is clean, prepare the index:

```powershell
.\venv\Scripts\python.exe -m backend.auth.check_accounts --create-index
```

The second command repeats preflight and refuses to create the index if risks remain. Neither command changes account records. Stop old application versions or other writers that bypass the canonical-email policy during rollout. The index protects the canonical email value; it is not a database-side whitespace-normalization expression.

Registration also verifies index readiness on its first use per collection/client. While preflight is blocked it returns a safe **503** and does not insert an account. Valid existing-user login is independent of index preparation. Database/index failures fail closed; no in-memory lock is used as a substitute for MongoDB uniqueness.

## Verification

The four authentication audit probes are now ordinary tests, with their `expectedFailure` decorators removed: invalid email, empty fields, password suffix distinction, and concurrent registration. The two unrelated memory expected failures remain unchanged.

Focused coverage includes malformed/missing/empty/type-invalid fields, username controls and bounds, email case/whitespace handling, duplicate signup, Unicode/ASCII 72-byte boundaries and the 1,024-byte cap, malformed Unicode, significant password spaces, old bcrypt login, unchanged legacy records/JWT subjects, ambiguous old identities, safe duplicate-key errors, blocked preflight, unique-index options/reuse, and index-write failures. Tests use isolated storage and no live model calls.

A separate **real MongoDB integration check** used a fresh UUID-named temporary collection, not the production `users` collection. It verified:

- A real unique email index and two concurrent API registrations: **200 / 400**, exactly one account.
- A long Unicode password accepted exactly and rejected with a different suffix after byte 72.
- A legacy bcrypt account with mixed-case/whitespace email successfully signing in with its record unchanged.
- Cleanup of only that newly created temporary collection, verified after the test.

The normal in-memory concurrent test models atomic storage inserts because mongomock's unique-check/insert pair is not itself thread-safe. Both HTTP requests still pass their lookups before the storage race; the separate real-Mongo test establishes the actual database guarantee.

### Backend regression tests

**Final result: 67 tests in 56.919 seconds; 65 passed, two pre-existing memory expected failures, zero unexpected failures/errors/skips.** All 13 focused authentication tests and all four formerly expected-failing authentication audit probes passed as normal tests. The two remaining expected failures concern AF-04/AF-06 memory behavior and were deliberately left unchanged.

The explicit module list is `backend.test_auth_security`, `backend.test_chat_workspace`, `backend.test_document_rag`, `backend.test_rag_evaluation`, `backend.test_observability`, and `backend.test_audit_regressions`. The final run used pre-import in-memory Mongo/Chroma isolation and blocked real Groq/Exa dispatches. Unrestricted discovery of the legacy live-call demo scripts was not used. Temporary detailed results are in `%TEMP%\agentflow-auth-fixes-20261122\backend-tests.json` and `backend-tests.log`; the real-database check is in `real-mongo-results.json` in that directory.

For a direct rerun, keep the new authentication module first so its isolated application imports precede the older modules:

```powershell
.\venv\Scripts\python.exe -m unittest backend.test_auth_security backend.test_chat_workspace backend.test_document_rag backend.test_rag_evaluation backend.test_observability backend.test_audit_regressions -v
```

### Python compilation

`venv\Scripts\python.exe -m compileall -q backend` — PASS.

### Frontend checks

No frontend source, styles, dependency, or configuration was modified for these fixes. Frontend checks were not rerun for this backend-only change.

### Git whitespace

`git diff --check` and whitespace/conflict-marker checks on newly added files — PASS. No commit, push, branch change, credential change, JWT-secret change, or Atlas network change was made. Chat, RAG, LangGraph, and observability behavior were not modified.
