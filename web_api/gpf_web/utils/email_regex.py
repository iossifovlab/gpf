import re

EMAIL_REGEX = (
    r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+(\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*@("
    r"[a-z0-9]+(-+[a-z0-9]+)*\.)+[a-z0-9]+(-+[a-z0-9]+)*")


MAX_EMAIL_LENGTH = 254  # RFC 5321 limit of an address


def is_email_valid(email: str) -> bool:
    if len(email) > MAX_EMAIL_LENGTH:
        return False
    return bool(re.search(EMAIL_REGEX, email))
