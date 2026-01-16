import re
from typing import ClassVar
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, field_validator, HttpUrl

class BackendSettings(BaseSettings):
    backend_url: HttpUrl = Field(..., description="URL of the backend service")
    user_email: str = Field(..., description="User email for authentication")
    user_password: str = Field(..., description="User password for authentication")

    @field_validator("user_email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        # Basic email regex to avoid external dependency constraint issues
        email_regex = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
        if not re.match(email_regex, v):
            raise ValueError("Invalid email format")
        return v

class SarvamSettings(BaseSettings):
    sarvam_api_key: str = Field(..., description="API key for Sarvam AI")

class AudioSettings(BaseSettings):
    audio_sample_rate: int = Field(16000, description="Audio sample rate in Hz")
    audio_channels: int = Field(1, description="Number of audio channels")
    audio_chunk_size: int = Field(1024, description="Audio chunk size")
    silence_threshold: int = Field(500, description="Amplitude threshold for silence detection")
    silence_duration: float = Field(1.5, description="Duration of silence to stop recording (seconds)")
    max_recording_time: int = Field(30, description="Maximum recording duration (seconds)")

class AppSettings(BaseSettings):
    log_level: str = Field("INFO", description="Logging level")
    session_file: str = Field("data/session.json", description="Path to session storage file")

class Settings(BackendSettings, SarvamSettings, AudioSettings, AppSettings):
    """
    Main Settings class combining all configuration groups.
    Loads from root .env file (parent directory).
    """
    model_config = SettingsConfigDict(
        env_file="../.env",  # Use root .env file
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False
    )

# Export a single instance
try:
    settings = Settings()
except Exception as e:
    # Print friendly error message for missing config
    print(f"Configuration Error: {e}")
    # We don't exit here to allow importing for type checking, 
    # but runtime usage will fail if instantiated again or if using this broken instance effectively.
    # However, for a singleton pattern, we might want to let it bubble up during app startup.
    # Re-raising is safer for the app to crash early.
    raise
