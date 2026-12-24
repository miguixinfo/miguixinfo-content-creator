"""AD-10: a credential is resolved by name, and its value is never shown, stored or copied.

The keychain is always a fake: no test reads the one of the operating system.
"""

import copy
import json
import pickle
import sys
from collections.abc import Mapping

import keyring
import keyring.errors
import pytest

from mcc.integrations.adapters.outbound.keychain import read_keychain
from mcc.integrations.application.credentials import CredentialResolver
from mcc.integrations.domain.credentials import ProxyInjected, Secret
from mcc.shared.api import CommandError, exit_code_for

# Built in two pieces, so that no scanner takes it for a real one.
VALUE = "sk_" + "4f9a1c7e2b8d6035" * 2
OTHER = "sk_" + "0b1d3f5a7c9e2468" * 2
VARIABLE = "MCC_SECRET_ELEVENLABS"


def resolver(
    env: Mapping[str, str] | None = None,
    keychain: Mapping[str, str] | None = None,
    mode: str = "keychain",
) -> CredentialResolver:
    stored = dict(keychain or {})
    return CredentialResolver(env or {}, stored.get, lambda: mode)


def value_of(credential: object) -> str:
    assert isinstance(credential, Secret)
    return credential.reveal()


@pytest.mark.parametrize("mode", ["keychain", "proxy"])
def test_the_variable_wins_over_the_keychain_and_the_proxy(mode: str) -> None:
    found = resolver({VARIABLE: VALUE}, {"ELEVENLABS": OTHER}, mode).resolve("ELEVENLABS")

    assert value_of(found) == VALUE


@pytest.mark.parametrize("mode", ["keychain", "proxy"])
@pytest.mark.parametrize("empty", [None, "", "  \n"])
def test_the_keychain_comes_before_the_proxy(mode: str, empty: str | None) -> None:
    env = {} if empty is None else {VARIABLE: empty}

    found = resolver(env, {"ELEVENLABS": OTHER}, mode).resolve("ELEVENLABS")

    assert value_of(found) == OTHER


def test_with_nothing_else_the_proxy_puts_it() -> None:
    assert resolver(mode="proxy").resolve("ELEVENLABS") == ProxyInjected("ELEVENLABS")


def test_with_nothing_else_and_no_proxy_it_is_missing_and_named() -> None:
    """INV-2.6: exit code 3, naming the variable."""
    with pytest.raises(CommandError) as raised:
        resolver().resolve("ELEVENLABS")

    assert (raised.value.code, exit_code_for(raised.value.code)) == ("CREDENTIAL_MISSING", 3)
    assert VARIABLE in raised.value.message + raised.value.hint
    assert raised.value.details == {"credential_ref": "ELEVENLABS"}


def test_a_trailing_line_break_is_not_part_of_the_value() -> None:
    assert value_of(resolver({VARIABLE: VALUE + "\n"}).resolve("ELEVENLABS")) == VALUE


@pytest.mark.parametrize("bad", [VALUE + " x", VALUE + "\nX-Other: 1", VALUE + "ñ", "a\x00b"])
def test_a_value_no_header_can_carry_is_refused_without_repeating_it(bad: str) -> None:
    with pytest.raises(CommandError) as raised:
        resolver({VARIABLE: bad}, mode="proxy").resolve("ELEVENLABS")

    error = raised.value
    assert error.code == "CREDENTIAL_MISSING"
    assert VALUE not in f"{error} {error.hint} {error.details}"
    assert error.__context__ is None


def test_a_name_that_is_not_a_reference_is_neither_looked_up_nor_repeated() -> None:
    with pytest.raises(CommandError) as raised:
        resolver(mode="proxy").resolve(VALUE)

    assert raised.value.code == "INVALID_CREDENTIAL_REF"
    assert VALUE not in f"{raised.value} {raised.value.hint} {raised.value.details}"


def test_a_secret_hides_its_value_and_is_neither_copied_nor_serialised() -> None:
    secret = Secret(VALUE)

    shown = f"{secret} {secret!r} {secret:>60} {[secret]} {ProxyInjected('X')}"
    assert VALUE not in shown
    assert not hasattr(secret, "__dict__")
    for attempt in (copy.copy, copy.deepcopy, pickle.dumps, json.dumps):
        with pytest.raises(TypeError):
            attempt(secret)


def test_the_keychain_entry_is_the_reference_under_mcc(monkeypatch: pytest.MonkeyPatch) -> None:
    stored = {("mcc", "ELEVENLABS"): VALUE}
    monkeypatch.setattr(keyring, "get_password", lambda *entry: stored.get(entry))

    assert read_keychain("ELEVENLABS") == VALUE
    assert read_keychain("OTHER") is None


@pytest.mark.parametrize(
    "failure", [keyring.errors.NoKeyringError, keyring.errors.KeyringLocked, RuntimeError]
)
def test_a_keychain_that_does_not_work_holds_nothing(
    monkeypatch: pytest.MonkeyPatch, failure: type[Exception]
) -> None:
    def broken(service: str, username: str) -> str:
        raise failure("no backend")

    monkeypatch.setattr(keyring, "get_password", broken)

    assert read_keychain("ELEVENLABS") is None


def test_without_the_keyring_library_nothing_breaks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "keyring", None)

    assert read_keychain("ELEVENLABS") is None
