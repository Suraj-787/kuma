import time
import threading
import io
import wave
import struct
import math
import sounddevice as sd
import numpy as np
from typing import List, Dict, Any, Optional

from config.settings import settings
from src.core.logger import logger, log_audio_info

class AudioDeviceError(Exception):
    """Raised when no input device is found or device is invalid."""
    pass

class AudioBufferError(Exception):
    """Raised when audio buffer related errors occur."""
    pass

class AudioCapture:
    def __init__(self):
        """
        Initialize AudioCapture with settings from config.
        Uses sounddevice for audio capture.
        """
        self._sample_rate = settings.audio_sample_rate
        self._channels = settings.audio_channels
        self._chunk_size = settings.audio_chunk_size
        
        self._frames: List[bytes] = []
        self._is_recording = False
        self._record_thread: Optional[threading.Thread] = None
        self._stream: Optional[sd.InputStream] = None
        
        # Check if any device is available
        try:
            devices = sd.query_devices()
            if len(devices) == 0:
                logger.warning("No audio devices found")
        except Exception as e:
            logger.error(f"Error checking audio devices: {e}")

        logger.info(f"AudioCapture initialized with sounddevice: {self._sample_rate}Hz, {self._channels}ch")

    def list_devices(self) -> List[Dict[str, Any]]:
        """
        Return list of available input devices.
        
        Returns:
            List of dictionaries containing device index, name, channels, and sample rate.
        """
        devices = []
        try:
            all_devices = sd.query_devices()
            for i, dev in enumerate(all_devices):
                max_channels = dev.get('max_input_channels', 0)
                if max_channels > 0:
                    devices.append({
                        "index": i,
                        "name": dev.get("name"),
                        "channels": max_channels,
                        "default_rate": int(dev.get("default_samplerate", 44100))
                    })
        except Exception as e:
            logger.error(f"Error listing devices: {e}")
            
        return devices

    def start_recording(self) -> None:
        """
        Start capturing audio to buffer in a separate thread.
        Uses non-blocking capture with sounddevice.
        """
        if self._is_recording:
            logger.warning("Recording already in progress")
            return

        try:
            self._frames = []
            
            def audio_callback(indata, frames, time_info, status):
                """Callback for sounddevice input stream."""
                if status:
                    logger.warning(f"Audio callback status: {status}")
                # Convert numpy array to bytes (int16)
                audio_bytes = (indata * 32767).astype(np.int16).tobytes()
                self._frames.append(audio_bytes)
            
            self._stream = sd.InputStream(
                samplerate=self._sample_rate,
                channels=self._channels,
                dtype=np.float32,
                blocksize=self._chunk_size,
                callback=audio_callback
            )
            
            self._stream.start()
            self._is_recording = True
            logger.info("Started background recording with sounddevice")
            
        except sd.PortAudioError as e:
            if "Invalid number of channels" in str(e):
                logger.error(f"Audio device configuration error: {e}")
                raise AudioDeviceError(f"Invalid device configuration (rate={self._sample_rate}, ch={self._channels})")
            elif "No Default Input Device" in str(e) or "no input" in str(e).lower():
                logger.error("No default microphone found")
                raise AudioDeviceError("No microphone detected")
            else:
                logger.error(f"Failed to start recording: {e}")
                raise AudioDeviceError(f"Could not open input device: {e}")
        except Exception as e:
            logger.error(f"Unexpected error starting recording: {e}")
            raise

    def stop_recording(self) -> bytes:
        """
        Stop audio capture and return WAV bytes.
        
        Returns:
            bytes: WAV formatted audio data
        """
        if not self._is_recording:
            return b""
            
        logger.info("Stopping recording")
        self._is_recording = False
        
        if self._stream:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as e:
                logger.error(f"Error closing stream: {e}")
            finally:
                self._stream = None
        
        # Small delay to ensure all callbacks have completed
        time.sleep(0.1)

        return self._create_wav_bytes(self._frames)

    def record_until_silence(self, silence_threshold: int = 500, silence_duration: float = 1.5, max_duration: int = 30) -> bytes:
        """
        Record audio until silence is detected or max duration is reached.
        
        Args:
            silence_threshold: RMS amplitude threshold for silence (0-32767)
            silence_duration: Seconds of silence to trigger stop
            max_duration: Maximum recording time in seconds
            
        Returns:
            bytes: WAV formatted audio data
        """
        # Ensure no background recording is active
        if self._is_recording:
             logger.warning("Stopping active background recording to start silence-detection recording")
             self.stop_recording()

        logger.info(f"Recording until silence (thresh={silence_threshold}, dur={silence_duration}s, max={max_duration}s)")
        
        frames: List[bytes] = []
        
        # Calculations
        chunk_duration = self._chunk_size / self._sample_rate
        chunks_for_silence = int(max(1, silence_duration / chunk_duration))
        max_chunks = int(max(1, max_duration / chunk_duration))
        
        consecutive_silent_chunks = 0
        start_time = time.time()
        
        try:
            # Record audio using sounddevice blocking mode
            recording = sd.rec(
                frames=self._chunk_size * max_chunks,
                samplerate=self._sample_rate,
                channels=self._channels,
                dtype=np.float32,
                blocking=False
            )
            
            # Process chunks and check for silence
            for chunk_idx in range(max_chunks):
                # Wait for chunk to be available
                time.sleep(chunk_duration)
                
                # Get current chunk
                start_sample = chunk_idx * self._chunk_size
                end_sample = min((chunk_idx + 1) * self._chunk_size, len(recording))
                chunk_data = recording[start_sample:end_sample]
                
                # Sanitize audio data (remove NaN/inf values)
                chunk_clean = np.nan_to_num(chunk_data, nan=0.0, posinf=0.0, neginf=0.0)
                
                # Convert to int16 bytes (clip to prevent overflow)
                chunk_clipped = np.clip(chunk_clean, -1.0, 1.0)
                audio_bytes = (chunk_clipped * 32767).astype(np.int16).tobytes()
                frames.append(audio_bytes)
                
                # Calculate RMS for silence detection (with clipping to prevent overflow)
                if len(chunk_clean) > 0:
                    chunk_clipped_rms = np.clip(chunk_clean, -1.0, 1.0)
                    rms = np.sqrt(np.mean(chunk_clipped_rms ** 2)) * 32767
                else:
                    rms = 0
                
                # Show audio level feedback
                if rms < silence_threshold:
                    consecutive_silent_chunks += 1
                    print(f"[Silence: {consecutive_silent_chunks}/{chunks_for_silence}, RMS: {int(rms)}]    ", end='\r', flush=True)
                else:
                    consecutive_silent_chunks = 0
                    print(f"[🎤 Recording... RMS: {int(rms)}]        ", end='\r', flush=True)
                
                if consecutive_silent_chunks >= chunks_for_silence:
                    logger.debug(f"Silence detected ({silence_duration}s), stopping.")
                    sd.stop()
                    break
            
            # Ensure recording is stopped
            sd.stop()
                
        except sd.PortAudioError as e:
            logger.error(f"Failed to record with sounddevice: {e}")
            raise AudioDeviceError(f"No microphone detected or invalid config: {e}")
        except Exception as e:
            logger.error(f"Error during silence recording: {e}")
            sd.stop()
            
        final_duration = time.time() - start_time
        log_audio_info(final_duration, self._sample_rate, self._channels)
        
        return self._create_wav_bytes(frames)

    def _create_wav_bytes(self, frames: List[bytes]) -> bytes:
        """Convert raw PCM frames to WAV bytes."""
        buffer = io.BytesIO()
        try:
            with wave.open(buffer, 'wb') as wf:
                wf.setnchannels(self._channels)
                wf.setsampwidth(2)  # 16-bit audio (2 bytes)
                wf.setframerate(self._sample_rate)
                wf.writeframes(b''.join(frames))
            return buffer.getvalue()
        except Exception as e:
            logger.error(f"Error creating WAV: {e}")
            raise AudioBufferError(f"Failed to create WAV data: {e}")

    def terminate(self) -> None:
        """Stop recording and cleanup resources."""
        if self._is_recording:
            self.stop_recording()
        logger.info("AudioCapture terminated")

    def cleanup(self) -> None:
        """Alias for terminate() for compatibility."""
        self.terminate()

# Self-test block (optional, but good for quick verify if run directly)
if __name__ == "__main__":
    try:
        capture = AudioCapture()
        print("Devices:", capture.list_devices())
        capture.cleanup()
    except Exception as e:
        print(f"Init failed: {e}")
