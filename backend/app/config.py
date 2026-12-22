from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    agent_name: str = "Mira"

    groq_api_key: str = ""
    groq_base_url: str | None = None
    # Cheapest first. Groq counts limits per model, so the next one steps in when
    # a limit is reached.
    chat_models: str = "openai/gpt-oss-20b,openai/gpt-oss-120b"
    safety_models: str = "openai/gpt-oss-safeguard-20b,openai/gpt-oss-120b,openai/gpt-oss-20b"
    # The gate sees each message before the main model does. Its own model, so that it
    # doesn't use up the allowance for replies.
    gate_models: str = "qwen/qwen3.8-27b,openai/gpt-oss-120b"
    context_limit: int = 100_000
    safety_timeout_s: float = 2.5
    gate_timeout_s: float = 1.5

    # Limits for each person, so that one can't use up the Groq allowance for all.
    turns_a_minute: int = 20
    turns_a_day: int = 150
    starts_a_minute: int = 6
    starts_a_day: int = 60
    idle_minutes: float = 10  # without a word from them, the conversation is closed
    longest_minutes: float = 120

    deepgram_api_key: str = ""
    deepgram_ws_url: str = "wss://api.deepgram.com"
    deepgram_stt_model: str = "flux-general-en"
    deepgram_voice: str = "flux-hannah-en"
    deepgram_opt_out: bool = True
    # People pause to think when they talk about hard things, so wait for more
    # certainty than Deepgram's default (0.7) before taking a turn.
    eot_threshold: float = 0.8
    eot_timeout_ms: int = 6000
    # Set to e.g. 0.5 to start drafting before the turn is certain to be over.
    # Replies come faster but use more Groq requests. 0 turns it off.
    eager_eot_threshold: float = 0

    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_db: str = "psychology_agent"
    encryption_key: str = ""

    # Sends the sign-up codes.
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = ""
    brevo_api_key: str = ""  # used instead of SMTP when set

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_threads: int | None = None  # 1 saves memory on a small server
    model_cache: Path = ENV_FILE.parent / ".models"

    frontend_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    cookie_secure: bool = False

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.frontend_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
