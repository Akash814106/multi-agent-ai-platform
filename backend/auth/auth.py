from passlib.context import CryptContext
from backend.auth.models import validate_password

pwd_context = CryptContext(
    # New hashes use Passlib's versioned HMAC-SHA256 + bcrypt composition.
    # Existing bcrypt hashes remain readable and are never rewritten on login.
    schemes=["bcrypt_sha256", "bcrypt"],
    deprecated="auto"
)


def hash_password(password: str):
    return pwd_context.hash(validate_password(password))


def verify_password(
    plain_password: str,
    hashed_password: str
):
    try:
        validate_password(plain_password)
        if pwd_context.identify(hashed_password) == "bcrypt" and len(plain_password.encode("utf-8")) > 72:
            # A legacy bcrypt hash cannot distinguish any suffix after byte 72.
            # Refuse ambiguous input rather than silently authenticating it.
            return False
        return pwd_context.verify(plain_password, hashed_password)
    except (ValueError, TypeError):
        return False
