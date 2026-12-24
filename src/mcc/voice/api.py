"""Public facade of mcc.voice.

`speak` pays for one paragraph, once: it needs the budget of the project and returns the audio
and the time of each character. It keeps nothing; whoever asks stores what was paid.
"""

from mcc.voice.application.speak import SpeechOrder, Spoken
from mcc.voice.domain.speech import Alignment, Speech, SpeechRequest
from mcc.voice.wiring import speak

__all__ = ["Alignment", "Speech", "SpeechOrder", "SpeechRequest", "Spoken", "speak"]
