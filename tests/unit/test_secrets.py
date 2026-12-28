"""INV-2: the one detector of credentials, a shape at a time.

Every sample is built here, so that no credential is ever written in the repository.
"""

import pytest

from mcc.shared.api import has_secret_prefix, looks_secret, looks_secret_strict, shown

VALUE = "Ab3dEf6h" + "Ij9lMn2pQr5tUv8x"


@pytest.mark.parametrize(
    "sample",
    [
        f"ver https://a.es/?{name}={VALUE}"
        for name in ("key", "sig", "token", "signature", "secret", "password", "access_token")
    ]
    + [
        "https://a.es/?v=1&sig=" + "abcdefghijklmnop",
        f"Bearer: {VALUE}",
        f"bearer {VALUE}",
        f"key: {VALUE}",
        f"client_key={VALUE}",
        f"app token: {VALUE}",
        f"secret_value: {VALUE}",
        f"password: {VALUE}",
        f"| token | {VALUE} |",
        "glpat-" + VALUE,
        "npm_" + VALUE + VALUE,
        "GOCSPX-" + VALUE,
        "ya29." + VALUE,
        "SG." + VALUE + "." + VALUE,
        "sk-" + VALUE,
        "ghp_" + VALUE,
        "github_pat_" + VALUE,
        "xoxb-" + VALUE,
        "hf_" + VALUE,
        "AKIA" + "ABCDEFGH" * 2,
        "AIza" + VALUE,
        "EAA" + VALUE,
        "IG" + "QWRP" * 9,
        "1234567|" + VALUE,
        "eyJhbGciOiJI.eyJzdWIi",
        "-----BEGIN RSA " + "PRIVATE KEY-----",
        "-----BEGIN " + "PRIVATE KEY-----",
        "https://usuario:clave@a.es/x",
    ],
)
def test_each_shape_of_credential(sample: str) -> None:
    assert looks_secret(sample)
    assert looks_secret_strict(sample)


@pytest.mark.parametrize(
    "harmless",
    [
        "La clave del éxito es publicar cada día; el secreto está en el gancho.",
        "La clave: publicar cada día. Bearer authentication.",
        "https://a.es/watch?v=abc",
        "https://a.es/?utm_source=x",
        "https://a.es/?keyword=luna",
        "https://a.es/?v=Ab3dEf6hIj9lMn2pQr5t",
        "| token | caduca a los 60 días |",
        "sha256: " + "0f" * 32,
        "0f" * 32,
        # The hexadecimal identifiers of `mcc`, which may begin with «eaa».
        "eaa" + "0f" * 14 + "0",
        "gen:eaa" + "0f" * 30 + "0",
        "remote_sha256:eaa" + "0f" * 30 + "0",
        "npm_config_registry y SG. García",
    ],
)
def test_what_is_not_a_credential(harmless: str) -> None:
    assert not looks_secret(harmless)


@pytest.mark.parametrize("unit", ["?key=", "bearer ", "| token ", "key:", "SG.", "ya29."])
def test_a_hostile_text_does_not_hang_the_detector(unit: str) -> None:
    looks_secret_strict(unit * (200_000 // len(unit)))


def test_an_identifier_that_looks_secret_is_not_shown() -> None:
    assert shown("viajes-en-moto") == "viajes-en-moto"
    for value in ("ghp_" + VALUE, "sk-abc123", "sk-" + VALUE.lower()):
        assert shown(value) == "[oculto]"
    assert has_secret_prefix("SK_LIVE_ABC")
    assert not has_secret_prefix("HF_TOKEN")
