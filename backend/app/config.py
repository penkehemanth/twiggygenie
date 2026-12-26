import os
import secrets
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
DATASET_DIR = ROOT_DIR / "twiggy_genie_v1"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Twiggy Genie"
    debug: bool = False
    database_url: str = f"sqlite:///{(ROOT_DIR / 'twiggy.db').as_posix()}"

    # If JWT_SECRET is not set in .env, generate a fresh cryptographically random secret per process
    jwt_secret: str = secrets.token_urlsafe(48)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24

    # Explicit CORS allow-list (comma-separated)
    cors_origins: str = "http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:5173,http://localhost:5173"

    # Portal passcodes (override via .env in production)
    partner_passcode: str = "partner123"
    rider_passcode: str = "rider123"
    ops_passcode: str = "opsadmin123"
    otp_dev_echo: bool = True  # Only used when Twilio SMS credentials are not configured

    # Twilio SMS / Verify for real mobile OTP delivery
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""
    twilio_verify_service_sid: str = ""

    # Firebase Phone Authentication (free real mobile SMS OTP + reCAPTCHA)
    firebase_api_key: str = ""
    firebase_auth_domain: str = ""
    firebase_project_id: str = ""
    firebase_storage_bucket: str = ""
    firebase_messaging_sender_id: str = ""
    firebase_app_id: str = ""

    # Free Gmail / SMTP Email OTP delivery
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_name: str = "Twiggy Genie"

    # Optional LLM configuration (OpenAI-compatible endpoint: Ollama, Gemini, Groq, OpenRouter, OpenAI)
    llm_provider: str = "auto"  # auto | ollama | gemini | groq | openrouter | openai | deterministic
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""
    ollama_base_url: str = "http://127.0.0.1:11434/v1"
    ollama_model: str = "llama3.2:latest"
    gemini_api_key: str = ""
    groq_api_key: str = ""
    openrouter_api_key: str = ""
    openai_api_key: str = ""

    # Order simulator & guardrails
    order_sim_interval_seconds: float = 4.0
    confirmation_ttl_seconds: int = 600
    high_value_threshold: int = 2000

    # Juspay Hyperswitch open-source payment orchestration
    hyperswitch_mode: str = "auto"  # auto | live | sandbox
    hyperswitch_base_url: str = ""  # e.g. http://127.0.0.1:8080 or https://sandbox.hyperswitch.io
    hyperswitch_api_key: str = ""
    hyperswitch_publishable_key: str = "pk_snd_twiggy_local"
    hyperswitch_profile_id: str = ""
    hyperswitch_webhook_secret: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        space_host = os.environ.get("SPACE_HOST", "").strip()
        if space_host:
            hf_origin = f"https://{space_host}"
            if hf_origin not in origins:
                origins.append(hf_origin)
        return origins


settings = Settings()
