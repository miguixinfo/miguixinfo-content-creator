"""Public facade of mcc.voice.

`speak` pays for one paragraph, once: it needs the budget of the project and returns the audio
and the time of each character. It keeps nothing; whoever asks stores what was paid.

The rest reads what a voice left in the folder of a video, from bytes the caller has read:
`voice/take-0n.wav` (`audio_name`), `voice/timings.json` and `voice/review.json`, which says
which take counts.
"""

from mcc.voice.application.review import REVIEW_NAME, TIMINGS_NAME, audio_name
from mcc.voice.application.speak import SpeechOrder, Spoken
from mcc.voice.domain.cache import MAX_ENTRY_BYTES, stored_voice_problem
from mcc.voice.domain.review import Review
from mcc.voice.domain.script import SCRIPT_FILE, ScriptSheet
from mcc.voice.domain.speech import Alignment, Speech, SpeechRequest
from mcc.voice.domain.timings import TAIL_S, Phrase, Timings, phrase_texts
from mcc.voice.wiring import script_sheet, speak, voice_review, voice_timings

__all__ = [
    "MAX_ENTRY_BYTES",
    "REVIEW_NAME",
    "SCRIPT_FILE",
    "TAIL_S",
    "TIMINGS_NAME",
    "Alignment",
    "Phrase",
    "Review",
    "ScriptSheet",
    "Speech",
    "SpeechOrder",
    "SpeechRequest",
    "Spoken",
    "Timings",
    "audio_name",
    "phrase_texts",
    "script_sheet",
    "speak",
    "stored_voice_problem",
    "voice_review",
    "voice_timings",
]
