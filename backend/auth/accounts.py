"""Email identity lookup and non-destructive unique-index preparation."""
from collections import Counter
from functools import lru_cache
from threading import Lock

from backend.auth.models import normalize_email, validate_email


EMAIL_INDEX = "unique_account_email"
EMAIL_FILTER = {"email": {"$type": "string", "$gt": ""}}
index_lock = Lock()


class AccountIdentityError(Exception):
    """Existing records or index options require administrator review."""


def usable_email_index(spec):
    return (spec.get("key") == [("email", 1)] and spec.get("unique")
            and not spec.get("sparse")
            and spec.get("partialFilterExpression") in (None, EMAIL_FILTER)
            and (spec.get("collation") or {}).get("locale", "simple") == "simple")


def registration_blocked(risks):
    # A missing/null/empty scalar has no valid email identity to reserve. All
    # other malformed values (including arrays) still require manual review.
    return (risks["invalid_email_records"] > risks["unaddressable_email_records"]
            or risks["duplicate_email_groups"] > 0)


def find_account(collection, email):
    # Apply exactly the same normalization to legacy identities as to new
    # requests, including Unicode whitespace/case. Scan identity metadata only;
    # fetch a password hash only for the unique matching account. This avoids
    # a legacy backfill and preserves original IDs and JWT subjects.
    canonical = normalize_email(email)
    matches = []
    for row in collection.find({}, {"email": 1}):
        if isinstance(row.get("email"), str) and normalize_email(row["email"]) == canonical:
            matches.append(row["_id"])
            if len(matches) > 1:
                raise AccountIdentityError("Ambiguous email identity.")
    return collection.find_one({"_id": matches[0]}) if matches else None


def inspect_email_risks(collection):
    """Read email fields only; return counts, never addresses or passwords."""
    counts = Counter()
    total = invalid = noncanonical = unaddressable = 0
    for row in collection.find({}, {"email": 1, "_id": 0}):
        total += 1
        email = row.get("email")
        if email is None or email == "":
            invalid += 1
            unaddressable += 1
            continue
        if not isinstance(email, str):
            invalid += 1
            continue
        normalized = normalize_email(email)
        counts[normalized] += 1
        noncanonical += email != normalized
        try:
            validate_email(email)
        except ValueError:
            invalid += 1
    duplicates = [count for count in counts.values() if count > 1]
    return {
        "accounts": total, "invalid_email_records": invalid,
        "unaddressable_email_records": unaddressable,
        "noncanonical_email_records": noncanonical,
        "duplicate_email_groups": len(duplicates), "accounts_in_duplicate_groups": sum(duplicates),
    }


@lru_cache(maxsize=16)
def ensure_email_index(collection):
    # Cache only a successful check for this collection/client. Never cache a
    # blocked preflight or index error. MongoDB's unique constraint, not this
    # process-local lock, resolves concurrent inserts across API instances.
    with index_lock:
        risks = inspect_email_risks(collection)
        if registration_blocked(risks):
            raise AccountIdentityError("Existing email records require review before registration.")
        indexes = collection.index_information()
        current = indexes.get(EMAIL_INDEX)
        if current is not None and not usable_email_index(current):
            raise AccountIdentityError("Email index options require review.")
        for name, spec in indexes.items():
            if usable_email_index(spec):
                return name
        return collection.create_index(
            [("email", 1)], unique=True, name=EMAIL_INDEX,
            partialFilterExpression=EMAIL_FILTER, collation={"locale": "simple"},
        )
