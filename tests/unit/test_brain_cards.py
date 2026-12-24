"""E03-REQ-03.6, 03.8, 05, 06 and INV-9.1: the rules of a knowledge card."""

from datetime import date, timedelta
from typing import Any

import pytest

from mcc.brain.adapters.outbound.cards import CardFiles
from mcc.brain.application.cards import read_card
from mcc.brain.domain.cards import CardType, is_stale
from mcc.brain.domain.figures import has_unsourced_figure, unsourced_lines
from mcc.shared.api import CommandError, looks_secret

TODAY = date(2026, 12, 24)
HEADER: dict[str, Any] = {
    "schema_version": 1,
    "name": "Ficha inventada",
    "status": "en-uso",
    "updated": "2026-12-01",
    "summary": "Resumen inventado.",
}
LEARNING: dict[str, Any] = HEADER | {
    "status": "hipotesis",
    "scope": {"project_id": "viajes", "platform": "instagram", "niche": None},
}


def text(header: dict[str, Any], body: str = "Cuerpo.\n") -> bytes:
    lines = [f"{key}: {_yaml(value)}" for key, value in header.items()]
    return "\n".join(["---", *lines, "---", body]).encode()


def _yaml(value: object) -> str:
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {_yaml(v)}" for k, v in value.items()) + "}"
    return "null" if value is None else str(value)


def read(content: bytes, card_type: CardType = CardType.TOOL, project: str | None = None) -> Any:
    return read_card(CardFiles(), content, "tools/x.md", card_type, project, TODAY)


def refused(content: bytes, card_type: CardType = CardType.TOOL, project: str | None = None) -> str:
    with pytest.raises(CommandError) as failure:
        read(content, card_type, project)
    assert failure.value.code == "CARD_INVALID"
    assert failure.value.details["path"] == "tools/x.md"
    return str(failure.value.details.get("field"))


def test_a_valid_card_keeps_its_date_and_body_lines() -> None:
    card = read(text(HEADER))

    assert (card.name, card.updated, card.first_body_line) == (
        "Ficha inventada",
        date(2026, 12, 1),
        8,
    )
    assert card.body == "Cuerpo.\n"


@pytest.mark.parametrize(
    "updated", [None, "2026-02-30", str(TODAY + timedelta(days=1)), "ayer", "2026-12-01T10:00:00"]
)
def test_a_card_without_a_real_past_date_is_not_valid(updated: str | None) -> None:
    header = {k: v for k, v in HEADER.items() if k != "updated"}

    assert refused(text(header | ({} if updated is None else {"updated": updated}))) == "updated"


def test_today_is_a_valid_date() -> None:
    assert read(text(HEADER | {"updated": str(TODAY)})).updated == TODAY


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"status": "activo"}, "status"),
        ({"name": '"  "'}, "name"),
        ({"summary": 3}, "summary"),
        ({"schema_version": 2}, "schema_version"),
        ({"schema_version": "true"}, "schema_version"),
        ({"expires_after_days": 91}, "expires_after_days"),
        ({"expires_after_days": 0}, "expires_after_days"),
        ({"expires_after_day": 30}, "expires_after_day"),
        ({"scope": {"project_id": "viajes"}}, "scope"),
    ],
)
def test_a_header_that_breaks_the_schema_names_the_field(
    change: dict[str, Any], field: str
) -> None:
    assert refused(text(HEADER | change)) == field


@pytest.mark.parametrize("card_type", [CardType.PLATFORM, CardType.TOOL, CardType.NICHE])
def test_those_that_expire_admit_at_most_90_days(card_type: CardType) -> None:
    status = "activo" if card_type == CardType.NICHE else "en-uso"
    header = HEADER | {"status": status, "expires_after_days": 90}

    assert read(text(header), card_type).expires_after_days == 90
    assert refused(text(header | {"expires_after_days": 91}), card_type) == "expires_after_days"


def test_a_learning_belongs_to_its_project() -> None:
    assert read(text(LEARNING), CardType.LEARNING, "viajes").scope is not None
    assert refused(text(LEARNING), CardType.LEARNING, "astro") == "scope.project_id"
    assert refused(text(HEADER | {"status": "hipotesis"}), CardType.LEARNING, "viajes") == "scope"


@pytest.mark.parametrize(
    "content",
    [
        b"sin cabecera\n",
        b"---\nname: a\n",
        b"---\n- a\n---\n",
        b"\xff\xfe",
        text(HEADER).replace(b"name:", b"name: a\nname:"),
        b"---\na: &a [x, x]\nb: [" + b"*a, " * 20 + b"*a]\n---\n",
        text(HEADER, "x" * (256 * 1024)),
    ],
    ids=["no-header", "unclosed", "list", "not-utf8", "duplicate", "aliases", "too-big"],
)
def test_a_hostile_file_is_not_a_card(content: bytes) -> None:
    refused(content)


@pytest.mark.parametrize(
    ("days", "expires", "stale"),
    [(90, None, False), (91, None, True), (30, 30, False), (31, 30, True)],
)
def test_a_card_is_stale_the_day_after_its_term(
    days: int, expires: int | None, stale: bool
) -> None:
    updated = TODAY - timedelta(days=days)

    for card_type in (CardType.PLATFORM, CardType.TOOL, CardType.NICHE):
        assert is_stale(card_type, updated, expires, TODAY) is stale


def test_a_learning_or_a_method_without_term_is_never_stale() -> None:
    year_ago = TODAY - timedelta(days=365)

    assert not is_stale(CardType.LEARNING, year_ago, 1, TODAY)
    assert not is_stale(CardType.METHOD, year_ago, None, TODAY)


@pytest.mark.parametrize(
    ("body", "lines"),
    [
        ("Cuesta 5 dólares ([precios](https://example.com/p)).", []),
        ("Cuesta 5 dólares.", [1]),
        ("Revisado el 2026-03-02, el 2/3/2026, en marzo de 2026 y el 3 de mayo.", []),
        ("Desde 2026 usamos MP4, H264 y la v2.", []),
        ("## Límite de 90\n\n`max 30`\n\n```\n10\n```\n\nVer https://example.com/2026/15", []),
        ("Sube un 30%\ny dura 15 s.\n\nOtro párrafo: https://example.com", [1, 2]),
        ("Fuente: https://example.com\nSon 40 euros.\n\nSon 50.", [4]),
        ("- Uno de 10 https://example.com\n- Otro de 20\n  con 30 más\n1. Sin cifras", [2, 3]),
        ("| a | 10 | https://example.com |\n| b | 20 | |", [2]),
        ("<!-- 10 -->\nTreinta, son 30. [x](../a-2.md)", [2]),
        ("```x``` en línea\nSon 30.", [2]),
        ("Un `<!--` suelto.\nSon 30.", [2]),
    ],
)
def test_a_figure_without_an_external_source_is_an_estimate(body: str, lines: list[int]) -> None:
    assert unsourced_lines(body) == lines
    assert unsourced_lines(body, 10) == [line + 9 for line in lines]


@pytest.mark.parametrize(
    "secret",
    [
        "sk-proj-Ab3dEf6hIj9lMn2pQr5t",
        "sk_0a1b2c3d4e5f6a7b8c9d0e1f",
        "ghp_Ab3dEf6hIj9lMn2pQr5tUv8x",
        "AIzaSyAb3dEf6hIj9lMn2pQr5t",
        "Authorization: Bearer abc123def456",
        "https://usuario:clave@example.com/x",
        "token: " + "Ab3dEf6hIj9lMn2p",
        "eyJhbGciOiJIUzI1.eyJzdWIiOiIxMjM0",
        '**API key**: "Ab3dEf6hIj9lMn2p"',
        "https://example.com/?access_token=" + "Ab3dEf6hIj9lMn2p",
    ],
)
def test_a_credential_makes_the_card_invalid_without_repeating_it(secret: str) -> None:
    assert looks_secret(secret)
    for content in (text(HEADER, f"{secret}\n"), text(HEADER | {"summary": f"'{secret}'"})):
        with pytest.raises(CommandError) as failure:
            read(content)
        error = failure.value
        said = f"{error.message} {error.hint} {error.details}"
        assert "Ab3dEf6h" not in said and "abc123" not in said and "0a1b2c" not in said
        assert "usuario:clave" not in said


@pytest.mark.parametrize(
    "harmless",
    [
        "https://help.example.com/hc/es/articles/360001234567890-Requisitos-de-los-Reels-2026",
        "voice_id: 21m00Tcm4TlvDq8ikWAM",
        "token: MCC_SECRET_INSTAGRAM_PRINCIPAL",
        "La clave: publicar cada día. Bearer authentication.",
        "https://www.tiktok.com/@cuenta/video/7300000000000000000",
    ],
)
def test_a_long_link_and_a_voice_identifier_pass(harmless: str) -> None:
    assert not looks_secret(harmless)
    assert read(text(HEADER, f"{harmless}\n"))


@pytest.mark.parametrize("unit", ["sk-", "eyJ-", "<!--", "`", "](", "token=a "])
def test_a_hostile_body_does_not_hang_the_checks(unit: str) -> None:
    body = unit * (200_000 // len(unit))

    looks_secret(body)
    unsourced_lines(body)


def test_a_secret_in_a_comment_of_the_header_is_found_in_the_whole_text() -> None:
    comment = "# " + "ghp_" + "Ab3dEf6hIj9lMn2pQr5tUv8x\n"
    content = text(HEADER).replace(b"---\n", f"---\n{comment}".encode(), 1)

    with pytest.raises(CommandError) as failure:
        read(content)

    assert failure.value.details["field"] == "header"
    assert "Ab3dEf6h" not in f"{failure.value.message} {failure.value.details}"


@pytest.mark.parametrize(
    ("repeated", "field"),
    [("name: otro", "name"), ("ghp_Ab3dEf6hIj9lMn2pQr5t: 1\n" * 2, "header")],
    ids=["field", "secret-key"],
)
def test_a_repeated_key_names_file_and_field(repeated: str, field: str) -> None:
    content = text(HEADER).replace(b"---\n", f"---\n{repeated.strip()}\n".encode(), 1)

    with pytest.raises(CommandError) as failure:
        read(content)

    error = failure.value
    assert (error.code, error.details["field"]) == ("CARD_INVALID", field)
    assert error.details["path"]
    assert "Ab3dEf6h" not in f"{error.message} {error.details}"


@pytest.mark.parametrize(
    ("line", "figure"),
    [
        ("en 2024 vídeos", True),
        ("En mayo 2000 euros", True),
        ("Van 1000-20 euros", True),
        ("de 2024 seguidores", True),
        ("Son 2000-20 en total", True),
        ("En 2024 € gastados", True),
        ("Sube en 2024.", False),
        ("Nació en 2024 y sigue", False),
        ("La norma de 2025, vigente", False),
        ("Revisado el 2026-03-02 y en mayo de 2026.", False),
    ],
)
def test_a_year_needs_a_clear_date_context(line: str, figure: bool) -> None:
    assert unsourced_lines(line) == ([1] if figure else [])


def test_the_estimate_detector_also_takes_a_summary() -> None:
    assert has_unsourced_figure("# 3 trucos")
    assert has_unsourced_figure("Cuesta 5 euros.")
    assert not has_unsourced_figure("Cuesta 5 euros (https://example.com/p).")
    assert not has_unsourced_figure("Editor de vídeo.")
