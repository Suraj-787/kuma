import sys
from pathlib import Path
from loguru import logger
from config.settings import settings

# -----------------------------------------------------------------------------
# Configuration
# -----------------------------------------------------------------------------

# Ensure logs directory exists
LOG_DIR = Path("logs")
LOG_DIR.mkdir(parents=True, exist_ok=True)

# Remove default handler
logger.remove()

# Define Log Format
LOG_FORMAT = (
    "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
    "<level>{level: <8}</level> | "
    "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
    "<level>{message}</level>"
)

# 1. Console Handler
logger.add(
    sys.stderr,
    level=settings.log_level.upper(),
    format=LOG_FORMAT,
    colorize=True,
    backtrace=True,
    diagnose=True,
)

# 2. File Handler (Main Log)
logger.add(
    LOG_DIR / "app.log",
    rotation="10 MB",
    retention=5,
    level=settings.log_level.upper(),
    format=LOG_FORMAT,
    compression="zip",
    enqueue=True,  # Thread-safe for async
)

# 3. File Handler (Error Log)
logger.add(
    LOG_DIR / "errors.log",
    rotation="10 MB",
    retention=5,
    level="ERROR",
    format=LOG_FORMAT,
    compression="zip",
    enqueue=True,
    backtrace=True,
    diagnose=True,
)


# -----------------------------------------------------------------------------
# Helper Functions
# -----------------------------------------------------------------------------

def log_state_transition(from_state, to_state):
    """
    Log application state transitions.
    
    Args:
        from_state (AppState): Previous state
        to_state (AppState): New state
    """
    logger.info(f"State Transition: {from_state.name} -> {to_state.name}")


def log_api_call(endpoint: str, method: str, duration: float, status: str = "success"):
    """
    Log external API calls with timing metrics.
    
    Args:
        endpoint (str): API endpoint URL
        method (str): HTTP method
        duration (float): Time taken in seconds
        status (str): Outcome of the call
    """
    msg = f"API Call: {method} {endpoint} | Duration: {duration:.3f}s | Status: {status}"
    if status == "success":
        logger.debug(msg)
    else:
        logger.warning(msg)


def log_audio_info(duration: float, sample_rate: int, channels: int):
    """
    Log details about captured or processed audio.
    
    Args:
        duration (float): Audio duration in seconds
        sample_rate (int): Sample rate in Hz
        channels (int): Number of channels
    """
    logger.debug(
        f"Audio Info: {duration:.2f}s | {sample_rate}Hz | {channels}ch"
    )

# Export configured logger
__all__ = ["logger", "log_state_transition", "log_api_call", "log_audio_info"]
