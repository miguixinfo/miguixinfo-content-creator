"""A synthetic old studio with the layout of the real one and invented content.

The names of its voices are those of `voz.py`, written again here: if the importer changed
one field of a script, the voice would not be found.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

from tests.support import elevenlabs
from tests.support.legacy import card, write

ROOT = Path(__file__).resolve().parents[2]
VOICES = {"tony": "851ejYcv2BoNPjrkw93G", "fernando": "dlGxemPxFMTY7iXagmOj"}
GORDO = "¿No te ha tocado el Gordo? Era casi imposible"
TWINS = "¿Qué pasaría si miraras un faro?"
# Invented scenes; they only call what their piece defines.
BODY = 'montar([[0,(u,t)=>{noche(t);bola(540,640,200,"7")}]]);\n'
NIGHT_BODY = "montar([[0,(u,t)=>{cielo();pueblo(t)}]]);\n"
PLAIN = "montar([[0,(u,t)=>{g.fillRect(0,0,u*9,9)}]]);\n"
OWN_NIGHT = "const noche=(v)=>{g.fillRect(0,0,v,9)};\nmontar([[0,(u,t)=>{noche(t)}]]);\n"

SCRIPTS: dict[str, dict[str, Any]] = {
    "10": {
        "titulo": GORDO,
        "voz": "tony",
        "toma_unica": True,
        "modelo": "eleven_multilingual_v2",
        "ajustes": {"stability": 1.0, "similarity_boost": 0.5, "style": 0},
        "velocidad_eleven": 1.1,
        "semilla": 1,
        "parrafos": ["Nadie ha visto el faro.", "Ni uno solo, ni dos."],
    },
    # Matched by its own title, paragraph by paragraph and with no settings.
    "11": {
        "titulo": "Sin archivo",
        "voz": "Fernando",
        "parrafos": ["El primer párrafo.", "El segundo, también."],
    },
    "12": {
        "titulo": "Dos faros",
        "voz": "tony",
        "velocidad_eleven": 1,
        "parrafos": ["Hay dos faros."],
    },
    "2": {"titulo": TWINS, "parrafos": ["No tiene voz elegida."]},
    "21": {"titulo": TWINS, "voz": "fernando", "parrafos": ["La voz del segundo."]},
    "venus-largo": {
        "titulo": "Bajamos al faro",
        "velocidad": 1.2,
        "capitulos": [
            {"titulo": "Uno", "parrafos": ["Primera parte.", "Sigue la parte."]},
            {"titulo": "Dos", "parrafos": ["Segunda parte."]},
        ],
    },
}
SCENES = {
    "videos/10.body.js": BODY,
    "videos/11.js": PLAIN,
    "videos/12.body.js": NIGHT_BODY,
    "videos/2.js": PLAIN,
    "videos/21.js": PLAIN,
    "videos/venus-largo.js": OWN_NIGHT,
}
NOT_COPIED = {
    "LEEME.md": "notes",
    "motor.js": "in_repository",
    "videos/_loteria.js": "in_repository",
    "videos/_noche.js": "in_repository",
    "videos/1-index.html": "before_engine",
    "videos/10.js": "built_from_body",
    "assets/gsap.min.js": "from_npm",
    "voz.py": "replaced_by_mcc",
    "montar.sh": "replaced_by_mcc",
    "fotos.mjs": "replaced_by_mcc",
    "meta.json": "replaced",
    "package.json": "replaced",
    "hyperframes.json": "replaced",
}


def key(voice: str, body: dict[str, Any]) -> str:
    written = json.dumps([VOICES[voice], body], sort_keys=True)
    return f"{voice}-{hashlib.sha256(written.encode()).hexdigest()[:16]}.json"


def voices_of(script: dict[str, Any]) -> dict[str, str]:
    """The cache files `voz.py` would have left for a script, and the text of each."""
    voice = script["voz"].lower()
    texts = script["parrafos"]
    if script.get("toma_unica"):
        texts = [" ".join(texts)]
    settings = dict(script.get("ajustes", {}))
    if "velocidad_eleven" in script:
        settings["speed"] = script["velocidad_eleven"]
    found = {}
    for text in texts:
        body: dict[str, Any] = {"text": text, "model_id": "eleven_multilingual_v2"}
        if "semilla" in script:
            body["seed"] = script["semilla"]
        if settings:
            body["voice_settings"] = settings
        found[key(voice, body)] = text
    return found


def cached() -> dict[str, str]:
    """Every stored voice of the studio; one of them no script uses."""
    found: dict[str, str] = {}
    for name in ("10", "11", "12", "21"):
        found |= voices_of(SCRIPTS[name])
    text = "Nadie usa ya esta voz."
    found[key("tony", {"text": text, "model_id": "eleven_multilingual_v2"})] = text
    return found


def piece(name: str) -> bytes:
    return (ROOT / "studio" / "pieces" / f"{name}.js").read_bytes()


def studio(root: Path) -> Path:
    for name, script in SCRIPTS.items():
        write(root, f"videos/{name}.json", script)
    for path, code in SCENES.items():
        write(root, path, code)
    write(root, "videos/_loteria.js", piece("loteria"))
    write(root, "videos/_noche.js", piece("noche"))
    write(root, "videos/10.js", piece("loteria") + BODY.encode())
    write(root, "videos/1-index.html", "<html>antes del motor</html>")
    write(root, "motor.js", (ROOT / "studio/engine/v1/motor.js").read_bytes())
    write(root, "assets/f.woff2", b"invented typeface \x00\x01")
    write(root, "assets/gsap.min.js", "/* gsap */")
    for name in ("voz.py", "montar.sh", "fotos.mjs", "meta.json", "package.json"):
        write(root, name, "inventado\n")
    write(root, "hyperframes.json", "{}")
    write(root, "LEEME.md", "# Estudio inventado\n")
    for name, text in cached().items():
        write(root, f"cache-voz/{name}", elevenlabs.body(text))
    return root


def legacy_cards(root: Path) -> None:
    """The card the fixed title table is for, added to the synthetic legacy folder."""
    write(root, "cerebro/videos/2026-03-06-el-gordo.json", card("¿No te ha tocado el Gordo?"))
