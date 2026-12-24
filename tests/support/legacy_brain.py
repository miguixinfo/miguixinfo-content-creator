"""A synthetic `cerebro/` with the layout of the real one and invented content."""

from pathlib import Path

from tests.support.legacy import legacy, write

HANDLE = "@cuenta.inventada"


def header(name: str, status: str, summary: str, extra: str = "") -> str:
    return (
        f"---\nnombre: {name}\nestado: {status}\n{extra}"
        f"actualizado: 2026-03-01\nresumen: {summary}\n---\n"
    )


def card(name: str, status: str = "en-uso", body: str = "Texto inventado.", **kw: str) -> str:
    return header(name, status, kw.get("summary", "Resumen inventado"), kw.get("extra", "")) + (
        f"\n## Datos\n{body}\n"
    )


SCOPE = "nicho: faros\nred: todas\n"
# Source path -> (content, destination).
CARDS: dict[str, tuple[str, str]] = {
    "aprendizajes/faro-alto.md": (
        card("Un faro alto se ve", "hipotesis", extra=SCOPE),
        "projects/cuenta-inventada/brain/learnings/faro-alto.md",
    ),
    "nichos/faros.md": (
        card("Faros", "probando", "Con espacios al final.   \r\nY CRLF."),
        "projects/cuenta-inventada/brain/niche.md",
    ),
    "nichos/puentes.md": (card("Puentes", "candidato"), "brain/niches/puentes.md"),
    "herramientas/voz.md": (card("Voz"), "projects/cuenta-inventada/brain/voice.md"),
    "herramientas/montaje.md": (card("Montaje"), "brain/tools/montaje.md"),
    "plataformas/red-propia.md": (
        card("Red propia", body=f"La cuenta es {HANDLE}."),
        "projects/cuenta-inventada/brain/platforms/red-propia.md",
    ),
    "plataformas/red-general.md": (card("Red general"), "brain/platforms/red-general.md"),
}
REPLACED = {
    "INDICE.md": "generated",
    "cerebro.py": "replaced_by_mcc",
    "LEEME.md": "replaced",
    "plantillas/aprendizaje.md": "replaced",
    "plantillas/herramienta.md": "replaced",
    "plantillas/nicho.md": "replaced",
    "plantillas/plataforma.md": "replaced",
    "plantillas/video.json": "replaced",
}


def legacy_brain(root: Path) -> Path:
    legacy(root)
    for name, (content, _) in CARDS.items():
        write(root, f"cerebro/{name}", content.encode("utf-8"))
    for name in REPLACED:
        write(root, f"cerebro/{name}", "Inventado.\n")
    return root
