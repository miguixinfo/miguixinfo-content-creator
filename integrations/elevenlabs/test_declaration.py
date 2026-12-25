"""E09-REQ-01.3: the declaration says what `mcc.voice` does."""

from pathlib import Path
from urllib.parse import urlsplit

import yaml

from mcc.voice.adapters.outbound.elevenlabs import BASE_URL
from mcc.voice.domain.speech import CREDENTIAL_REF, PROVIDER, UNIT


def test_declaration_matches_the_voice() -> None:
    text = (Path(__file__).parent / "integration.yaml").read_text("utf-8")
    declared = yaml.safe_load(text)

    assert declared["id"] == PROVIDER
    assert declared["cost"] == {"kind": "metered", "unit": UNIT, "estimate": "per_unit"}
    assert declared["credentials"] == [{"ref": CREDENTIAL_REF, "required": True}]
    assert declared["domains"] == [urlsplit(BASE_URL).netloc]
