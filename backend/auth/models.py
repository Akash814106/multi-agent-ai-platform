import re
import unicodedata

from pydantic import BaseModel, Field, field_validator


MAX_PASSWORD_BYTES = 1024
LOCAL_PART = re.compile(r"[a-z0-9!#$%&'*+/=?^_`{|}~.-]+", re.ASCII)
DOMAIN_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII)


def normalize_email(value: str) -> str:
    return value.strip().lower()


def validate_email(value: str) -> str:
    """Accept bounded, unquoted ASCII mailboxes; no DNS/deliverability lookup."""
    value = normalize_email(value)
    local, separator, domain = value.partition("@")
    labels = domain.split(".")
    if (len(value) > 254 or not separator or not 1 <= len(local) <= 64
            or not LOCAL_PART.fullmatch(local) or local.startswith(".") or local.endswith(".")
            or ".." in local or len(labels) < 2 or labels[-1].isdigit()
            or any(not DOMAIN_LABEL.fullmatch(label) for label in labels)):
        raise ValueError("Enter a valid email address.")
    return value


def validate_password(value: str) -> str:
    # Do not trim or normalize a password: spaces and Unicode are significant.
    try:
        size = len(value.encode("utf-8"))
    except UnicodeEncodeError:
        raise ValueError("Enter a valid Unicode password.") from None
    if not value.strip() or "\0" in value or size > MAX_PASSWORD_BYTES:
        raise ValueError("Enter a nonblank password of at most 1,024 UTF-8 bytes.")
    return value


class RegisterRequest(BaseModel):

    username: str = Field(min_length=1, max_length=80)

    email: str = Field(min_length=1, max_length=320)

    password: str = Field(min_length=1, max_length=MAX_PASSWORD_BYTES, repr=False)

    @field_validator("username")
    @classmethod
    def username_valid(cls, value):
        value = value.strip()
        if not value or any(unicodedata.category(c).startswith("C") for c in value):
            raise ValueError("Enter a nonblank username without control characters.")
        return value

    _email_valid = field_validator("email")(validate_email)
    _password_valid = field_validator("password")(validate_password)


class LoginRequest(BaseModel):

    email: str = Field(min_length=1, max_length=320)

    password: str = Field(min_length=1, max_length=MAX_PASSWORD_BYTES, repr=False)

    _email_valid = field_validator("email")(validate_email)
    _password_valid = field_validator("password")(validate_password)
