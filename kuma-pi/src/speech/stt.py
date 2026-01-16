import httpx
import time
import asyncio
from typing import Dict, Any, Tuple, Optional
from pathlib import Path

from config.settings import settings
from config.constants import (
    SARVAM_STT_ENDPOINT,
    SARVAM_STT_MODEL,
    STT_TIMEOUT,
    DEFAULT_LANGUAGE
)
from src.core.logger import logger, log_api_call
from src.audio.utils import get_audio_duration, load_audio_from_file, resample_audio

class AuthenticationError(Exception):
    """Raised when API key is invalid."""
    pass

class AudioTooLongError(Exception):
    """Raised when audio duration exceeds limit."""
    pass

class TranscriptionError(Exception):
    """Raised when transcription fails."""
    pass

class SarvamSTT:
    def __init__(self, api_key: str = None):
        """
        Initialize Sarvam STT client.
        
        Args:
            api_key: Sarvam AI API subscription key (optional, uses settings if None)
        """
        self.api_key = api_key or settings.sarvam_api_key
        self.timeout = STT_TIMEOUT
        # We don't keep a persistent client here because of multipart boundaries 
        # and async context management complexity for simple single-shot requests.
        # But for performance and connection pooling, a persistent client is better.
        # Let's use a persistent AsyncClient.
        self.client = httpx.AsyncClient(timeout=self.timeout)
        logger.info("SarvamSTT client initialized")

    async def aclose(self):
        """Close the async client."""
        await self.client.aclose()

    def _prepare_request(self, audio_data: bytes, language_code: str) -> Tuple[Dict, Dict, Dict]:
        """
        Prepare request headers, files, and data.
        
        Returns:
            Tuple of (headers, files, data)
        """
        headers = {
            "api-subscription-key": self.api_key
        }
        
        # httpx/requests file format: (filename, content, content_type)
        files = {
            'file': ('audio.wav', audio_data, 'audio/wav')
        }
        
        data = {
            'model': SARVAM_STT_MODEL,
            'language_code': language_code
        }
        
        return headers, files, data

    async def transcribe(self, audio_data: bytes, language_code: str = "en-IN") -> Dict[str, Any]:
        """
        Transcribe audio bytes using Sarvam STT API.
        
        Args:
            audio_data: WAV audio bytes
            language_code: BCP-47 language code (default: en-IN)
            
        Returns:
            Dictionary containing transcript, language_code, and request_id
        """
        # Resample to 16kHz if needed (Sarvam expects 16kHz)
        audio_data = resample_audio(audio_data, target_rate=16000)
        
        # Validation
        duration = get_audio_duration(audio_data)
        if duration > 30:
            raise AudioTooLongError(f"Audio duration {duration:.1f}s exceeds 30s limit")
            
        headers, files, data = self._prepare_request(audio_data, language_code)
        
        start_time = time.time()
        attempt = 0
        max_retries = 3
        
        while attempt < max_retries:
            try:
                # Note: httpx.AsyncClient.post with files
                # We reuse the client.
                response = await self.client.post(
                    SARVAM_STT_ENDPOINT,
                    headers=headers,
                    files=files,
                    data=data
                )
                
                duration = time.time() - start_time
                
                # Check for success
                response.raise_for_status()
                
                result = response.json()
                log_api_call(SARVAM_STT_ENDPOINT, "POST", duration, "success")
                logger.info(f"Transcription successful: {result.get('transcript', '')[:50]}...")
                
                return {
                    "transcript": result.get("transcript"),
                    "language_code": result.get("language_code", language_code),
                    "request_id": result.get("request_id")
                }
                
            except httpx.HTTPStatusError as e:
                status_code = e.response.status_code
                log_api_call(SARVAM_STT_ENDPOINT, "POST", time.time() - start_time, f"error_{status_code}")
                
                if status_code == 401:
                    logger.error("Invalid API key")
                    raise AuthenticationError("Invalid Sarvam API key")
                elif status_code == 413:
                    logger.error("Audio payload too large")
                    raise AudioTooLongError("Audio payload exceeds limit")
                elif status_code == 429:
                    logger.warning(f"Rate limited (429). Retry {attempt + 1}/{max_retries}")
                    attempt += 1
                    await asyncio.sleep(2 ** attempt)  # Exponential backoff
                elif status_code >= 500:
                    logger.warning(f"Server error ({status_code}). Retry {attempt + 1}/{max_retries}")
                    attempt += 1
                    await asyncio.sleep(1)
                else:
                    logger.error(f"API Error: {e.response.text}")
                    raise TranscriptionError(f"API request failed: {e}")
                    
            except httpx.RequestError as e:
                log_api_call(SARVAM_STT_ENDPOINT, "POST", time.time() - start_time, "network_error")
                logger.warning(f"Network error: {e}. Retry {attempt + 1}/{max_retries}")
                attempt += 1
                await asyncio.sleep(1)
                
            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                raise TranscriptionError(f"Unexpected error during transcription: {e}")
        
        # If exhausted retries
        raise TranscriptionError(f"Failed to transcribe after {max_retries} attempts")

    async def transcribe_file(self, file_path: str, language_code: str = "en-IN") -> Dict[str, Any]:
        """
        Helper to transcribe audio from a file.
        
        Args:
            file_path: Path to audio file
            language_code: Language code
        """
        try:
            audio_data = load_audio_from_file(file_path)
            return await self.transcribe(audio_data, language_code)
        except Exception as e:
            logger.error(f"Failed to transcribe file {file_path}: {e}")
            raise

if __name__ == "__main__":
    # Quick sanity check logic if run directly
    pass
