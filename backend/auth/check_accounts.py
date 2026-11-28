"""Default is read-only: python -m backend.auth.check_accounts.

--create-index explicitly enables index creation after repeating preflight.
Neither mode modifies, merges, or deletes any user record.
"""
import argparse
import json

from pymongo.errors import PyMongoError

from backend.auth.accounts import AccountIdentityError, ensure_email_index, inspect_email_risks, registration_blocked


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create-index", action="store_true")
    args = parser.parse_args()
    try:
        from backend.auth.database import client, users_collection
        try:
            risks = inspect_email_risks(users_collection)
            print(json.dumps(risks))
            if registration_blocked(risks):
                print("BLOCKED: review existing account identities manually; no records changed.")
                return 1
            if risks["unaddressable_email_records"]:
                print("Legacy blank/missing/null email records are preserved; new registrations still require valid email addresses.")
            if args.create_index:
                ensure_email_index(users_collection)
                print("Unique email index verified. No account records changed.")
            else:
                print("Read-only preflight complete. No index or account records changed.")
            return 0
        finally:
            client.close()
    except (PyMongoError, AccountIdentityError, ValueError) as error:
        # Database exception strings can include credentials, addresses and URIs.
        print("Account preflight unavailable or blocked (" + type(error).__name__ + "). No account records changed.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
