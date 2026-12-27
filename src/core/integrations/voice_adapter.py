"""Places calls through Twilio, which reads out a question and records the answer."""

import base64
import hashlib
import hmac
from urllib.parse import urlsplit
from xml.sax.saxutils import escape, quoteattr

import httpx

from src.config.settings import get_settings

API_HOST = "api.twilio.com"
MAX_ANSWER_SECONDS = 60
# Twilio has no Tamil voice, so callers must give Tamil customers English text.
VOICES = {"en": "en-IN", "hi": "hi-IN", "hinglish": "hi-IN"}
HANG_UP = "<Response><Hangup/></Response>"


def calls_enabled() -> bool:
    settings = get_settings()
    return all(
        (
            settings.twilio_account_sid,
            settings.twilio_auth_token,
            settings.twilio_from_number,
            settings.public_base_url,
        )
    )


def public_url(path: str) -> str:
    return get_settings().public_base_url.rstrip("/") + path


class VoiceAdapter:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        settings = get_settings()
        self.account_sid = settings.twilio_account_sid
        self.from_number = settings.twilio_from_number
        self.auth = (settings.twilio_account_sid, settings.twilio_auth_token)

    async def call(self, to: str, text: str, language: str, callback_url: str) -> str:
        """Start a call and return its id.

        Not retried: Twilio has no idempotency key, so a retry could ring twice.
        """
        url = quoteattr(callback_url)
        twiml = (
            f'<Response><Say language="{VOICES[language]}">{escape(text)}</Say>'
            f'<Record maxLength="{MAX_ANSWER_SECONDS}" action={url} '
            f"recordingStatusCallback={url}/></Response>"
        )
        response = await self.client.post(
            f"https://{API_HOST}/2010-04-01/Accounts/{self.account_sid}/Calls.json",
            auth=self.auth,
            data={
                "To": to,
                "From": self.from_number,
                "Twiml": twiml,
                "StatusCallback": callback_url,
            },
        )
        response.raise_for_status()
        return response.json()["sid"]

    async def download_recording(self, recording_url: str) -> bytes:
        parts = urlsplit(recording_url)
        if parts.scheme != "https" or parts.hostname != API_HOST:
            raise ValueError("The recording is not hosted by Twilio")
        response = await self.client.get(
            recording_url, auth=self.auth, follow_redirects=True, timeout=30.0
        )
        response.raise_for_status()
        return response.content


def is_from_twilio(url: str, form: dict[str, str], signature: str) -> bool:
    """Check X-Twilio-Signature: HMAC-SHA1 of the URL and the sorted form fields."""
    signed = url + "".join(f"{name}{form[name]}" for name in sorted(form))
    digest = hmac.new(
        get_settings().twilio_auth_token.encode(), signed.encode(), hashlib.sha1
    ).digest()
    return hmac.compare_digest(base64.b64encode(digest), signature.encode())
