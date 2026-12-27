from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", case_sensitive=False, extra="ignore", env_ignore_empty=True
    )

    app_name: str | None
    debug: bool = False
    api_key: str | None = None
    base_api_uri: str | None
    postgresql_uri: str | None
    env: str

    # A hosted model with an OpenAI-style API, such as https://api.groq.com/openai/v1.
    # Without a URL, the local Ollama model is used.
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None  # one model, or several separated by commas

    # Phone calls stay off until all four are set.
    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    twilio_from_number: str | None = None
    public_base_url: str | None = None  # where Twilio can reach this app

    # Lets an outside scheduler call /api/intake/tick. Off until it is set.
    cron_secret: str | None = None
    # Set by Vercel, which stops a server between requests.
    vercel: str | None = None

    whisper_model: str = "small"

    # Used for the cost per rescued shipment. It is not shown until both are set.
    cost_per_message_inr: float | None = None
    cost_per_call_inr: float | None = None
    # What a seller pays when one parcel is returned. Used for the money saved.
    return_cost_inr: float = 150


@lru_cache(maxsize=1)
def get_settings():
    return Settings()
