"""Speech to text on this machine, so recordings never go to an outside AI service."""

import asyncio
import io
import threading
from functools import lru_cache

from faster_whisper import WhisperModel

from src.config.settings import get_settings

# Hinglish is spoken Hindi. English is left to detection, because "en" is also our
# default when the customer's language is unknown.
WHISPER_LANGUAGES = {"hi": "hi", "hinglish": "hi", "ta": "ta"}

_one_at_a_time = threading.Lock()


@lru_cache(maxsize=1)
def _model() -> WhisperModel:
    # On the CPU, because the chat model already uses the GPU.
    return WhisperModel(
        get_settings().whisper_model, device="cpu", compute_type="int8"
    )


async def transcribe(audio: bytes, language: str | None) -> tuple[str, str]:
    """Return the transcript and its language. The text is empty for silence."""
    return await asyncio.to_thread(_transcribe, audio, language)


def _transcribe(audio: bytes, language: str | None) -> tuple[str, str]:
    with _one_at_a_time:
        segments, info = _model().transcribe(
            io.BytesIO(audio),
            language=WHISPER_LANGUAGES.get(language),
            vad_filter=True,
        )
        text = " ".join(segment.text.strip() for segment in segments)
    return text.strip(), info.language
