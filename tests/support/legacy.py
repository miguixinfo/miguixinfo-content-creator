"""A synthetic legacy folder with the layout of the real one and invented content."""

import hashlib
import json
from pathlib import Path
from typing import Any

ROUTINE = """# Rutina diaria de contenido (@cuenta.inventada)

Encargo de Miguel (2026-03-02): el agente crea y publica sin visto bueno vídeo a vídeo.

## Cada mañana (09:39, Madrid)
1. Revisar la cola.

## Límites
- Un vídeo al día.
- ElevenLabs: hasta 1.000 créditos al día, 15.000 al mes. Apuntar el gasto abajo.
- Nada de salud, finanzas, política, personas reales reconocibles ni imágenes ajenas. Siempre.
"""
PUBLISHED_URL = "https://www.instagram.com/reel/AAAAbbbb111/"
PUBLISHED = "2026-03-03-un-faro"
QUEUED = "2026-03-04-dos-faros"
MISSING = "2026-03-05-sin-archivo"
CARDS = (PUBLISHED, QUEUED, MISSING)


def card(title: str, **changes: Any) -> dict[str, Any]:
    return {
        "titulo": title,
        "url": "",
        "publicado": "2026-03-03",
        "nicho": "faros",
        "red": "instagram",
        "tipo": "short",
        "formato": "mito-desmontado",
        "gancho": "pregunta",
        "duracion_s": 28,
        "mediciones": [],
        "notas": "Nota inventada.",
    } | changes


def write(root: Path, name: str, content: object) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    elif isinstance(content, str):
        path.write_text(content, encoding="utf-8")
    else:
        path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    return path


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def legacy(root: Path) -> Path:
    """Three cards: one published, one queued and one whose file is gone."""
    write(root, "diario/RUTINA.md", ROUTINE)
    published = write(root, f"diario/{PUBLISHED}.mp4", b"first video " * 1000)
    write(root, f"diario/{QUEUED}.mp4", b"second video " * 1000)
    write(root, "diario/reserva-faro.mp4", b"spare video")
    write(
        root,
        "diario/cola.json",
        [
            {
                "cuando": "2026-03-03T13:10",
                "video": f"diario/{PUBLISHED}.mp4",
                "texto": "publicacion/textos/uno.txt",
                "ficha": PUBLISHED,
                "enlace": PUBLISHED_URL,
            },
            {
                "cuando": "2026-03-04T13:10",
                "video": f"diario/{QUEUED}.mp4",
                "texto": "publicacion/textos/dos.txt",
                "ficha": QUEUED,
            },
        ],
    )
    write(
        root,
        "publicacion/publicados-instagram.json",
        [
            {
                "huella": sha256(published),
                "archivo": f"{PUBLISHED}.mp4",
                "contenedor": "1000",
                "estado": "publicado",
                "id": "2000",
                "enlace": PUBLISHED_URL,
            }
        ],
    )
    write(root, f"cerebro/videos/{PUBLISHED}.json", card("Un faro", url=PUBLISHED_URL))
    write(root, f"cerebro/videos/{QUEUED}.json", card("Dos faros"))
    write(root, f"cerebro/videos/{MISSING}.json", card("Sin archivo", duracion_s=20))
    write(root, "estudio/videos/1.json", {"titulo": "guion"})
    return root
