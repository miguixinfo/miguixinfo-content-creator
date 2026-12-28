"""The one detector of what looks like a credential (INV-2), for every module.

`looks_secret` is for prose with links to its sources, where a long run alone means nothing:
what counts is a known shape, `bearer`, a user or a key in a URL, or a secret's name before a
value. `looks_secret_strict` is for text copied from elsewhere, where in doubt it is left out.
"""

import re
from typing import Final

# Parameters of a URL that carry a credential when their value is long.
_PARAMETERS: Final = "key|sig|token|signature|secret|password|access_token"
# A parameter whose name holds any of these carries a credential, whatever its value.
_PARAMETER_WORDS: Final = (
    "auth",
    "credential",
    "key",
    "password",
    "passwd",
    "secret",
    "session",
    "sig",
    "signature",
    "token",
)

_SECRET: Final = re.compile(
    r"\b(sk|pk|rk)[-_](?=[A-Za-z0-9_-]{0,200}?\d)[A-Za-z0-9_-]{16,}"
    r"|\b(ghp|gho|ghs|ghu|ghr|github_pat|hf|xox[a-z])[-_][A-Za-z0-9_-]{8,}"
    r"|\bglpat-[A-Za-z0-9_-]{16,}|(?-i:\bnpm_)[A-Za-z0-9]{20,}"
    r"|(?-i:\bGOCSPX-)[A-Za-z0-9_-]{16,}|(?-i:\bya29\.)[A-Za-z0-9_-]{16,}"
    r"|(?-i:\bSG\.)[A-Za-z0-9_-]{16,}"
    r"|(?-i:\bAKIA[0-9A-Z]{16}\b)|\bAIza[A-Za-z0-9_-]{16,}"
    # Meta writes `EAA` in capitals: in lowercase it is how one in 4096 of the hexadecimal
    # identifiers of `mcc` begins.
    r"|(?-i:\bEAA)[A-Za-z0-9]{16,}|(?-i:\bIG)[A-Za-z0-9_-]{32,}"
    # An application token is written `id|secret`.
    r"|\b\d{5,}\|[A-Za-z0-9_-]{16,}"
    r"|\beyJ[A-Za-z0-9_-]{8,300}\.eyJ"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY"
    r"|\bbearer[\s:=\"'`*]{1,8}(?=[A-Za-z._~+/=-]{0,200}?\d)[A-Za-z0-9._~+/=-]{8,}"
    r"|://[^/\s?#()\[\]<>\"']*@"
    rf"|[?&#]({_PARAMETERS})=[^&\s\"'<>()\[\]]{{12,}}"
    r"|(token|key|secret|password|passwd|clave|contraseña)[A-Za-z0-9_-]{0,20}"
    # `|` is the cell of a table.
    r"[\"'`* \t]*[:=|][\"'`*_ \t]*(?!https?://)"
    r"(?=[^\s\"'`]{0,200}?[A-Za-z])(?=[^\s\"'`]{0,200}?\d)[^\s\"'`]{12,}",
    re.IGNORECASE,
)
# What only the strict reading adds: the same hints with shorter or poorer values.
_HINT: Final = re.compile(
    r"\b(sk|pk|rk|ghp|gho|ghs|xox[a-z])[-_][A-Za-z0-9_-]{8,}"
    r"|[A-Za-z0-9]{6,}\|(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{20,}"
    r"|\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"
    r"|(token|api[-_ ]?key|secret|password|passwd|clave|contraseña)\s*[:=]\s*\S{6,}"
    r"|://[^/\s]*@",
    re.IGNORECASE,
)
# A run that no word of a language is: long, with letters and digits together.
_RUN: Final = re.compile(r"[A-Za-z0-9+/=]{16,}")
_LONG: Final = 32
# How keys and tokens of well-known services begin, for values that are only a name.
_PREFIX: Final = re.compile(
    r"(sk|pk|rk|ghp|gho|ghs|glpat|gocspx|xox[a-z])[-_]", re.IGNORECASE
)  # What tells a name with digits, as `imagegeneration002`, from a random value.
_IDENTIFIER: Final = re.compile(r"[a-z0-9_.-]+")
_HEX: Final = re.compile(r"[0-9a-f]{16,}")
_UNBROKEN: Final = re.compile(r"[a-z0-9]{32,}")
# The names inside a path or a sentence.
_WORDS: Final = re.compile(r"[^\w.+=-]+")

REDACTED: Final = "[oculto]"


def looks_secret(value: str) -> bool:
    return _SECRET.search(value) is not None


def looks_secret_strict(value: str) -> bool:
    if looks_secret(value) or _HINT.search(value):
        return True
    return any(
        len(run) >= _LONG or (any(c.isdigit() for c in run) and any(c.isalpha() for c in run))
        for run in _RUN.findall(value)
    )


def has_secret_prefix(value: str) -> bool:
    return _PREFIX.match(value) is not None


def is_plain_identifier(word: str) -> bool:
    """Lowercase and digits, as the name of a model: no prefix of a key, not hexadecimal
    and no very long run, so the strict reading would take it for a key by mistake."""
    return (
        _IDENTIFIER.fullmatch(word) is not None
        and not has_secret_prefix(word)
        and _HEX.search(word) is None
        and _UNBROKEN.search(word) is None
    )


def is_credential_parameter(name: str) -> bool:
    return any(word in name.lower() for word in _PARAMETER_WORDS)


def shown(identifier: str) -> str:
    """An identifier as it can be said back: a secret typed in its place is not repeated."""
    secret = has_secret_prefix(identifier) or looks_secret(identifier)
    return REDACTED if secret else identifier


def shown_found(name: str) -> str:
    """A name found on disk, or a text that says it, as it can be said back: it is shown, so
    that it can be fixed, unless a word of it has the shape of a key or looks random."""
    words = _WORDS.split(name)
    random = any(looks_secret_strict(w) and not is_plain_identifier(w) for w in words)
    return REDACTED if random else shown(name)
