"""Email identity lookup and non-destructive unique-index preparation."""
import re
from collections import Counter
from functools import lru_cache
from threading import Lock

from backend.auth.models import normalize_email, validate_email


EMAIL_INDEX = "unique_account_email"
index_lock = Lock()


class AccountIdentityError(Exception):
    """Existing records or index options require administrator review."""


def usable_email_index(spec):
    return (spec.get("key") == [("email", 1)] and spec.get("unique")
            and not spec.get("sparse") and not spec.get("partialFilterExpression"))


def find_account(collection, email):
    # Preserve legacy spelling/whitespace, IDs, hashes and JWT subjects. Every
    # new write is canonical; this fallback avoids rewriting old account data.
    matches = list(collection.find({"email": {
        "$regex": r"^\s*" + re.escape(normalize_email(email)) + r"\s*$", "$options": "i",
    }}).limit(2))
    if len(matches) > 1:
        raise AccountIdentityError("Ambiguous email identity.")
    return matches[0] if matches else None


def inspect_email_risks(collection):
    """Read email fields only; return counts, never addresses or passwords."""
    counts = Counter()
    total = invalid = noncanonical = 0
    for row in collection.find({}, {"email": 1, "_id": 0}):
        total += 1
        email = row.get("email")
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
        if risks["invalid_email_records"] or risks["duplicate_email_groups"]:
            raise AccountIdentityError("Existing email records require review before registration.")
        indexes = collection.index_information()
        current = indexes.get(EMAIL_INDEX)
        if current is not None and not usable_email_index(current):
            raise AccountIdentityError("Email index options require review.")
        for name, spec in indexes.items():
            if usable_email_index(spec):
                return name
        return collection.create_index([("email", 1)], unique=True, name=EMAIL_INDEX)
