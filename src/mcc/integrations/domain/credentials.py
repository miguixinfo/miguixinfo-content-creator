"""What a credential resolves to (AD-10): a value that hides itself, or the word that the
proxy adds it on the way out."""

import re
from dataclasses import dataclass
from typing import Final, NoReturn, final

SECRET_PREFIX: Final = "MCC_SECRET_"
# What an HTTP header carries whole: printable ASCII without spaces.
_HEADER_VALUE: Final = re.compile(r"[\x21-\x7e]+")


def variable_of(ref: str) -> str:
    return f"{SECRET_PREFIX}{ref}"


def fits_a_header(value: str) -> bool:
    return _HEADER_VALUE.fullmatch(value) is not None


@final
class Secret:
    """The value of a credential. It is not shown, copied, pickled or serialised (INV-2).

    Only the adapter that sends it asks for it, with `reveal`, right into the header.
    """

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "Secret(***)"

    def __format__(self, spec: str) -> str:
        return format(repr(self), spec)

    def __reduce__(self) -> NoReturn:
        raise TypeError("a secret is neither copied nor stored")


@dataclass(frozen=True)
class ProxyInjected:
    """The request goes without authentication header: the proxy of the cloud adds it."""

    ref: str


type Credential = Secret | ProxyInjected
