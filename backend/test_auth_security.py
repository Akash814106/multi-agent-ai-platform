"""AF-01/02/03 tests. Import the audit module first for isolated app storage."""
import copy
import json
import unittest
from unittest.mock import patch

from passlib.hash import bcrypt
from pymongo.errors import DuplicateKeyError, OperationFailure

from backend import test_audit_regressions as audit
from backend.auth.accounts import AccountIdentityError, EMAIL_INDEX, ensure_email_index, inspect_email_risks
from backend.auth.auth import hash_password, pwd_context, verify_password
from backend.auth.jwt_handler import verify_access_token
from backend.auth.models import MAX_PASSWORD_BYTES


class AuthSecurityTests(unittest.TestCase):
    # Reuse isolation/helpers without collecting unrelated audit test cases.
    setUp = audit.AuditRegressionTests.setUp
    register = audit.AuditRegressionTests.register


class AuthValidationTests(AuthSecurityTests):
    def test_invalid_emails_and_types_never_insert(self):
        for email in ("bad", "@example.com", "a@", "a@@example.com", ".a@example.com",
                      "a..b@example.com", "a.@example.com", "a b@example.com", "a@-example.com",
                      "a@example..com", "a@example.com\nBcc:x@example.com", "a" * 65 + "@example.com",
                      None, 12, {}, "x@" + "a" * 64 + ".com", "a@127.0.0.1"):
            with self.subTest(case_type=type(email).__name__):
                result = self.register(email=email)
                self.assertEqual(result.status_code, 422)
        self.assertEqual(self.users.count_documents({}), 0)

    def test_invalid_usernames_and_passwords_never_insert(self):
        for username in ("", "  ", "a" * 81, "a\0b", "a\nb", "\u200b"):
            self.assertEqual(self.register(username=username).status_code, 422)
        for password in ("", "  ", "\0", "x" * (MAX_PASSWORD_BYTES + 1), "é" * 513):
            result = self.register(password=password)
            self.assertEqual(result.status_code, 422)
            self.assertEqual(result.json()["detail"], "Enter a nonblank password of at most 1,024 UTF-8 bytes.")
        malformed_unicode = self.client.post("/register", content=json.dumps({
            "username": "Audit", "email": "audit@example.invalid", "password": "\ud800",
        }), headers={"Content-Type": "application/json"})
        self.assertEqual(malformed_unicode.status_code, 422)
        self.assertEqual(self.users.count_documents({}), 0)

    def test_registration_and_login_normalize_email_without_normalizing_password(self):
        password = "  sécret space  "
        self.assertEqual(self.register(username="  Test User  ", email="  Mixed@Example.COM  ", password=password).status_code, 200)
        stored = self.users.find_one({})
        self.assertEqual((stored["email"], stored["username"]), ("mixed@example.com", "Test User"))
        self.assertEqual(pwd_context.identify(stored["password"]), "bcrypt_sha256")
        login = self.client.post("/login", json={"email": " MIXED@EXAMPLE.COM ", "password": password})
        self.assertEqual(login.status_code, 200)
        self.assertEqual(self.client.post("/login", json={"email": "mixed@example.com", "password": password.strip()}).status_code, 401)
        self.assertEqual(self.register(email="MIXED@example.COM").status_code, 400)

    def test_unicode_byte_boundaries_and_distinct_suffixes(self):
        for password in ("a" * 72, "a" * 73, "é" * 36, "é" * 37, "🌊" * 18,
                         "🌊" * 18 + "x", "a" * 71 + "é", "é" * 512):
            hashed = hash_password(password)
            self.assertTrue(verify_password(password, hashed))
            self.assertFalse(verify_password(password[:-1] + "different", hashed))
        first = "🌊" * 18 + "first"
        self.assertEqual(self.register(password=first).status_code, 200)
        self.assertEqual(self.client.post("/login", json={"email": "audit@example.invalid", "password": first}).status_code, 200)
        self.assertEqual(self.client.post("/login", json={"email": "audit@example.invalid", "password": "🌊" * 18 + "other"}).status_code, 401)

    def test_legacy_login_preserves_account_hash_id_and_subject(self):
        # A valid short legacy password remains accepted; no new strength policy.
        password = "é" * 36
        row = {"_id": "legacy-id", "email": " Legacy@Example.COM ", "username": "Legacy", "password": bcrypt.hash(password)}
        self.users.insert_one(row)
        before = copy.deepcopy(self.users.find_one({}))
        response = self.client.post("/login", json={"email": "legacy@example.com", "password": password})
        self.assertEqual(response.status_code, 200)
        claims = verify_access_token(response.json()["access_token"])
        self.assertEqual((claims["user_id"], claims["sub"]), (row["_id"], row["email"]))
        self.assertEqual(self.users.find_one({}), before)
        self.assertEqual(self.register(email=" LEGACY@example.com ").status_code, 400)
        self.assertEqual(self.users.count_documents({}), 1)

    def test_legacy_bcrypt_over_limit_is_refused_instead_of_truncated(self):
        hashed = bcrypt.hash("a" * 72)
        self.assertTrue(verify_password("a" * 72, hashed))
        self.assertFalse(verify_password("a" * 72 + "suffix", hashed))
        self.assertFalse(verify_password("é" * 37, bcrypt.hash("é" * 36)))
        self.assertFalse(verify_password("valid", "not-a-hash"))

    def test_login_accepts_existing_short_valid_password(self):
        self.users.insert_one({"username": "Old", "email": "old@example.com", "password": bcrypt.hash("x")})
        self.assertEqual(self.client.post("/login", json={"email": " OLD@example.com ", "password": "x"}).status_code, 200)


class AccountIndexTests(AuthSecurityTests):
    def test_preflight_counts_normalized_collisions_without_mutation(self):
        self.users.insert_many([
            {"email": "same@example.com"}, {"email": " SAME@EXAMPLE.COM "}, {"email": "bad"}, {},
        ])
        before = list(self.users.find({}))
        with patch.object(self.users, "create_index") as create:
            risks = inspect_email_risks(self.users)
            self.assertEqual(risks, {"accounts": 4, "invalid_email_records": 2,
                                     "noncanonical_email_records": 1, "duplicate_email_groups": 1,
                                     "accounts_in_duplicate_groups": 2})
            with self.assertRaises(AccountIdentityError):
                ensure_email_index(self.users)
            create.assert_not_called()
        self.assertEqual(list(self.users.find({})), before)
        self.assertEqual(self.register(email="new@example.com").status_code, 503)
        self.assertEqual(list(self.users.find({})), before)

    def test_unique_index_enforces_insertion_and_is_idempotent(self):
        ensure_email_index(self.users)
        ensure_email_index(self.users)
        info = self.users.index_information()[EMAIL_INDEX]
        self.assertTrue(info["unique"])
        self.assertEqual(info["key"], [("email", 1)])
        self.users.insert_one({"email": "same@example.com"})
        with self.assertRaises(DuplicateKeyError):
            self.users.insert_one({"email": "same@example.com"})

    def test_duplicate_key_response_is_safe_and_index_errors_fail_closed(self):
        ensure_email_index(self.users)
        with patch.object(self.users, "insert_one", side_effect=DuplicateKeyError("private database details")):
            result = self.register()
        self.assertEqual((result.status_code, result.json()), (400, {"detail": "Email already exists"}))
        self.assertNotIn("private", result.text)
        ensure_email_index.cache_clear()
        # This isolated mock fixture must actually need an index write.
        self.users.drop_index(EMAIL_INDEX)
        with patch.object(self.users, "create_index", side_effect=OperationFailure("private database details")):
            result = self.register()
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("private", result.text)
        self.assertEqual(self.users.count_documents({}), 0)

    def test_existing_index_options_are_not_silently_replaced(self):
        self.users.create_index([("email", 1)], name=EMAIL_INDEX)
        with self.assertRaises(AccountIdentityError):
            ensure_email_index(self.users)
        self.assertFalse(self.users.index_information()[EMAIL_INDEX].get("unique", False))

    def test_equivalent_existing_unique_index_is_reused(self):
        self.users.create_index([("email", 1)], unique=True, name="existing_email_unique")
        with patch.object(self.users, "create_index") as create:
            self.assertEqual(ensure_email_index(self.users), "existing_email_unique")
            create.assert_not_called()

    def test_ambiguous_legacy_login_does_not_select_or_modify_an_account(self):
        self.users.insert_many([
            {"email": "same@example.com", "password": hash_password("first")},
            {"email": " SAME@example.com ", "password": hash_password("second")},
        ])
        before = list(self.users.find({}))
        response = self.client.post("/login", json={"email": "same@example.com", "password": "first"})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(list(self.users.find({})), before)


if __name__ == "__main__":
    unittest.main()
