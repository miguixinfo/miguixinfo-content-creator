"""E03-REQ-01.2: what names the account is never general. Invented names only."""

import pytest

from mcc.migration.domain import knowledge

# Three different strings, so that dropping any one matcher fails a test.
MARKS = knowledge.Marks(
    handle="@faro.vigia",
    name="Cuenta Inventada",
    project_id="proyecto-costa",
    folders=("/mnt/project-files", "/datos/real", "/datos/enlace"),
    slugs=("un-faro",),
    posts=("https://www.instagram.com/reel/AAAAbbbb111/",),
)


@pytest.mark.parametrize(
    "text",
    [
        # Handle
        "Es @faro.vigia.",
        "Es faro.vigia",
        "Es @farovigia",
        "https://www.instagram.com/faro.vigia/",
        # Account name
        "Cuenta\nInventada",
        "Cuenta\r\n> Inventada",
        "Cuenta  Inventada",
        "Cuenta\xa0Inventada",
        "**Cuenta** Inventada",
        # Project id
        "El proyecto-costa.",
        # Old folders
        "`./diario/x.md`",
        "../estudio/voz.py",
        "../../cerebro/nichos",
        "~/project-files/diario/x",
        "(/publicacion/textos)",
        # The source, as resolved and as given
        "En /datos/real/notas.",
        "En /datos/enlace/notas.",
        # Its videos
        "Como en https://www.instagram.com/reel/AAAAbbbb111/",
        "instagram.com/p/AAAAbbbb111",
        "El vídeo un-faro.",
        "cerebro2 2026-03-03-un-faro.json",
    ],
)
def test_it_names_the_account(text: str) -> None:
    assert knowledge.names_the_account(text, MARKS)


@pytest.mark.parametrize(
    "text",
    [
        "Un texto general sobre faros.",
        "Cuenta los pasos. Luego, inventada la idea.",
        "https://example.com/blog/diario/entrada",
        "midiario/x",
        "Un faro de costa.",
        "un-farolillo y un-faro-alto",
        "https://www.instagram.com/reel/ZZZZyyyy999/",
        "/datos/otra",
    ],
)
def test_it_does_not_name_the_account(text: str) -> None:
    assert not knowledge.names_the_account(text, MARKS)


def test_a_repeated_field_is_refused_by_its_name() -> None:
    text = "---\nnombre: A\nnombre: B\nestado: en-uso\n---\n"

    with pytest.raises(knowledge.Refused) as refused:
        knowledge.card(text, learning=False)

    assert (refused.value.reason, refused.value.field) == ("duplicate_field", "nombre")


def test_a_byte_order_mark_does_not_hide_the_header() -> None:
    header = "---\nnombre: A\nestado: en-uso\nactualizado: 2026-03-01\nresumen: B\n---\n"

    card = knowledge.card(f"\ufeff{header}Cuerpo \ufeff.\r\n", learning=False)

    assert (card.name, card.body) == ("A", "Cuerpo \ufeff.\r\n")
