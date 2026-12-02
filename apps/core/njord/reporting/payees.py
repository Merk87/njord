"""Who was paid, or who paid: a bank description reduced to the name of the other party."""

import re

MAX_WORDS = 5
UNNAMED = "Unnamed"
_PREFIXES = (
    "direct debit to",
    "bill payment to",
    "card payment to",
    "card purchase",
    "standing order to",
    "faster payment to",
    "received from",
    "payment from",
    "transfer to",
)
_DETAIL = re.compile(r"\s+(?:to:|card:|reference:|ref:)\s*.*$", re.IGNORECASE)
_TRAILING_ON = re.compile(r"\s+on(?:\s+\d{1,2}\s+[A-Za-z]{3,9})?$", re.IGNORECASE)


def payee(description: str) -> str:
    text = " ".join(description.split())
    lowered = text.lower()
    for prefix in _PREFIXES:
        if lowered.startswith(prefix) and (len(text) == len(prefix) or text[len(prefix)] == " "):
            text = text[len(prefix) :].strip()
            break
    text = _DETAIL.sub("", text)
    text = _TRAILING_ON.sub("", text)
    words = [w for w in text.split() if not w.isdigit() and "*" not in w]
    return " ".join(words[:MAX_WORDS]) or UNNAMED


def payee_key(description: str) -> str:
    return payee(description).upper()
