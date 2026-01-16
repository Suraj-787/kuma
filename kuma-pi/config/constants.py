from enum import Enum, auto
from typing import Dict, Tuple
from pathlib import Path

# -----------------------------------------------------------------------------
# Directory Constants
# -----------------------------------------------------------------------------
AUDIO_DIR: Path = Path("data/audio")
"""Directory for storing recorded audio files."""

# Ensure directory exists
AUDIO_DIR.mkdir(parents=True, exist_ok=True)

# -----------------------------------------------------------------------------
# Audio Constants
# -----------------------------------------------------------------------------
DEFAULT_SAMPLE_RATE: int = 16000
"""Default audio sample rate in Hz."""

DEFAULT_CHANNELS: int = 1
"""Default number of audio channels (1 for mono)."""

DEFAULT_CHUNK_SIZE: int = 1024
"""Default audio chunk size for reading/writing streams."""

# -----------------------------------------------------------------------------
# API Timeouts
# -----------------------------------------------------------------------------
STT_TIMEOUT: float = 10.0
"""Timeout in seconds for Speech-to-Text API requests."""

TTS_TIMEOUT: float = 30.0
"""Timeout in seconds for Text-to-Speech API requests."""

BACKEND_TIMEOUT: float = 120.0
"""Timeout in seconds for Backend service requests."""

# -----------------------------------------------------------------------------
# Sarvam AI API Constants
# -----------------------------------------------------------------------------
SARVAM_STT_ENDPOINT: str = "https://api.sarvam.ai/speech-to-text"
"""Endpoint URL for Sarvam AI Speech-to-Text API."""

SARVAM_TTS_ENDPOINT: str = "https://api.sarvam.ai/text-to-speech"
"""Endpoint URL for Sarvam AI Text-to-Speech API."""

SARVAM_STT_MODEL: str = "saarika:v2.5"
"""Model identifier for Sarvam STT."""

SARVAM_TTS_MODEL: str = "bulbul:v2"
"""Model identifier for Sarvam TTS."""

DEFAULT_LANGUAGE: str = "en-IN"
"""Default language code (BCP-47) for speech processing."""

DEFAULT_SPEAKER: str = "anushka"
"""Default speaker voice for TTS."""

# -----------------------------------------------------------------------------
# Application States
# -----------------------------------------------------------------------------
class AppState(Enum):
    """Enumeration of application states."""
    IDLE = auto()
    """System is idle, waiting for activation."""
    
    LISTENING = auto()
    """System is actively recording audio."""
    
    PROCESSING = auto()
    """System is processing audio (STT) or backend logic."""
    
    THINKING = auto()
    """System is waiting for AI response."""
    
    SPEAKING = auto()
    """System is playing back audio (TTS)."""
    
    ERROR = auto()
    """System encountered an error."""

# -----------------------------------------------------------------------------
# LED Colors
# -----------------------------------------------------------------------------
STATE_COLORS: Dict[AppState, Tuple[int, int, int]] = {
    AppState.IDLE: (0, 0, 0),          # Off
    AppState.LISTENING: (0, 255, 0),   # Green
    AppState.PROCESSING: (0, 0, 255),  # Blue
    AppState.THINKING: (255, 0, 255),  # Purple
    AppState.SPEAKING: (0, 255, 255),  # Cyan
    AppState.ERROR: (255, 0, 0),       # Red
}
"""Mapping of application states to RGB color tuples (0-255)."""
