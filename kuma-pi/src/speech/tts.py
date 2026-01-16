import httpx
import time
import base64
import re
import asyncio
from typing import Dict, Any, List, AsyncGenerator, Optional
from collections import OrderedDict

from config.settings import settings
from config.constants import (
    SARVAM_TTS_ENDPOINT,
    SARVAM_TTS_MODEL,
    TTS_TIMEOUT,
    DEFAULT_LANGUAGE,
    DEFAULT_SPEAKER
)
from src.core.logger import logger, log_api_call

class SynthesisError(Exception):
    """Raised when TTS synthesis fails."""
    pass

class InvalidParameterError(Exception):
    """Raised when input parameters are invalid."""
    pass

class SarvamTTS:
    # Available speakers
    SPEAKERS = {
        "female": ["anushka", "manisha", "vidya", "arya"],
        "male": ["abhilash", "karun", "hitesh"]
    }
    
    # Flattened list for validation
    VALID_SPEAKERS = set(SPEAKERS["female"] + SPEAKERS["male"])

    def __init__(self, api_key: str = None):
        """
        Initialize Sarvam TTS client.
        
        Args:
             api_key: Sarvam AI API subscription key (optional, uses settings if None)
        """
        self.api_key = api_key or settings.sarvam_api_key
        self.timeout = TTS_TIMEOUT
        self.client = httpx.AsyncClient(timeout=self.timeout)
        
        # LRU Cache: text -> audio_bytes
        # OrderedDict allows popping first item (FIFO/LRU behavior)
        self._cache: OrderedDict = OrderedDict()
        self._cache_limit = 50
        
        # Define common phrases to pre-cache (lazy loading on first use)
        # We don't fetch them here to avoid blocking initialization
        self.common_phrases = [
            "Thinking...", 
            "Processing...", 
            "Done!", 
            "Error occurred"
        ]
        
        logger.info(f"SarvamTTS client initialized (Cache limit: {self._cache_limit})")

    async def aclose(self):
        """Close the async client."""
        await self.client.aclose()

    def _prepare_request(self, text: str, language_code: str, speaker: str, **kwargs) -> Dict[str, Any]:
        """
        Build and validate request payload.
        """
        if not text:
            raise ValueError("Text cannot be empty")
            
        if speaker not in self.VALID_SPEAKERS:
            raise InvalidParameterError(f"Invalid speaker: {speaker}. Available: {self.VALID_SPEAKERS}")
            
        # Validate optional params
        pitch = kwargs.get('pitch', 0.0)
        pace = kwargs.get('pace', 1.0)
        
        if not (-1.0 <= pitch <= 1.0):
             raise InvalidParameterError(f"Pitch must be between -1.0 and 1.0 (got {pitch})")
        
        if not (0.5 <= pace <= 2.0):
             raise InvalidParameterError(f"Pace must be between 0.5 and 2.0 (got {pace})")

        payload = {
            "text": text,
            "target_language_code": language_code,
            "speaker": speaker,
            "model": SARVAM_TTS_MODEL,
            "pitch": pitch,
            "pace": pace,
            "loudness": kwargs.get('loudness', 1.0),
            "speech_sample_rate": 24000,
            "enable_preprocessing": True
        }
        
        return payload

    def get_cached_audio(self, text: str) -> Optional[bytes]:
        """Retrieve audio from cache if available."""
        if text in self._cache:
            # Move to end (mark as recently used)
            self._cache.move_to_end(text)
            logger.debug(f"Cache hit for '{text[:20]}...'")
            return self._cache[text]
        return None

    def _cache_audio(self, text: str, audio_data: bytes):
        """Store audio in cache with LRU eviction."""
        if len(text) > 50:
            return  # Only cache short phrases
            
        if text in self._cache:
             self._cache.move_to_end(text)
        else:
            self._cache[text] = audio_data
            if len(self._cache) > self._cache_limit:
                self._cache.popitem(last=False) # Remove oldest
                
    async def synthesize(self, text: str, language_code: str = "en-IN", speaker: str = "anushka", 
                   pitch: float = 0.0, pace: float = 1.0, loudness: float = 1.0) -> bytes:
        """
        Synthesize text to speech.
        """
        # 1. Check Cache
        cached = self.get_cached_audio(text)
        if cached:
            return cached

        # 2. Prepare Payload
        try:
            payload = self._prepare_request(
                text=text, 
                language_code=language_code, 
                speaker=speaker, 
                pitch=pitch, 
                pace=pace, 
                loudness=loudness
            )
        except (ValueError, InvalidParameterError) as e:
            logger.error(f"Validation error: {e}")
            raise

        headers = {
            "api-subscription-key": self.api_key,
            "Content-Type": "application/json"
        }

        # 3. Call API with retries
        start_time = time.time()
        attempt = 0
        max_retries = 3
        
        while attempt < max_retries:
            try:
                response = await self.client.post(
                    SARVAM_TTS_ENDPOINT,
                    headers=headers,
                    json=payload
                )
                
                duration = time.time() - start_time
                
                if response.status_code == 401:
                    log_api_call(SARVAM_TTS_ENDPOINT, "POST", duration, "auth_error")
                    raise SynthesisError("Invalid API Key")
                    
                response.raise_for_status()
                
                result = response.json()
                
                # 4. Process Response
                if "audios" not in result or not result["audios"]:
                    raise SynthesisError("API returned no audio data")
                
                # Decode base64
                # Response format: { "audios": ["base64string"], ... }
                # The prompt explicitly warns: "base64-encoded audio in 'audios' array"
                try:
                    audio_b64 = result["audios"][0]
                    audio_bytes = base64.b64decode(audio_b64)
                except Exception as e:
                    raise SynthesisError(f"Failed to decode base64 audio: {e}")

                log_api_call(SARVAM_TTS_ENDPOINT, "POST", duration, "success")
                logger.info(f"Synthesized {len(text)} chars in {duration:.2f}s")
                
                # 5. Cache result
                self._cache_audio(text, audio_bytes)
                
                return audio_bytes

            except httpx.HTTPStatusError as e:
                status = e.response.status_code
                log_api_call(SARVAM_TTS_ENDPOINT, "POST", time.time() - start_time, f"error_{status}")
                if status == 429 or status >= 500:
                    logger.warning(f"Retry {attempt+1}/{max_retries} due to {status}")
                    attempt += 1
                    await asyncio.sleep(2 ** attempt)
                else:
                    logger.error(f"API Error: {e.response.text}")
                    raise SynthesisError(f"API request failed: {e}")
            except httpx.RequestError as e:
                logger.warning(f"Network error: {e}. Retry {attempt+1}")
                attempt += 1
                await asyncio.sleep(1)
            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                raise SynthesisError(f"Unexpected error: {e}")
                
        raise SynthesisError(f"Failed to synthesize after {max_retries} attempts")

    def _chunk_text(self, text: str, max_length: int = 500) -> List[str]:
        """
        Split text into sentences while keeping chunks under max_length.
        Preserves punctuation.
        """
        # Split by . ! ? while keeping the delimiter
        # Schema: split by ([.!?]+)
        parts = re.split(r'([.!?]+)', text)
        
        chunks = []
        current_chunk = ""
        
        # Better robust approach for chunking:
        sentences = []
        temp_sentence = ""
        
        # Iterate chars or use regex finditer for safer sentence extraction
        # Let's use a simpler heuristic for stability
        raw_sentences = re.split(r'(?<=[.!?])\s+', text)
        
        current_batch = ""
        
        for sentence in raw_sentences:
            if len(current_batch) + len(sentence) < max_length:
                current_batch += sentence + " "
            else:
                if current_batch:
                    chunks.append(current_batch.strip())
                current_batch = sentence + " "
                
        if current_batch:
            chunks.append(current_batch.strip())
            
        return chunks

    async def synthesize_streaming(self, text: str, **kwargs) -> AsyncGenerator[bytes, None]:
        """
        Synthesize long text by chunking and yielding audio parts.
        """
        chunks = self._chunk_text(text)
        logger.info(f"Streaming synthesis: {len(chunks)} chunks")
        
        for i, chunk in enumerate(chunks):
            if not chunk.strip():
                continue
            
            try:
                logger.debug(f"Processing chunk {i+1}/{len(chunks)}")
                audio = await self.synthesize(chunk, **kwargs)
                yield audio
            except Exception as e:
                logger.error(f"Failed to synthesize chunk {i+1}: {e}")
                # We optionally break or continue. 
                # For streaming, partial success is better than crash.
                continue

if __name__ == "__main__":
    pass
