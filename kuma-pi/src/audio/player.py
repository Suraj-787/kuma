import wave
import time
import threading
import io
import struct
import math
import sounddevice as sd
import numpy as np
from typing import List, Dict, Any, Optional, Union
from pathlib import Path

from config.settings import settings
from src.core.logger import logger

class AudioDeviceError(Exception):
    """Raised when no output device is found or device is invalid."""
    pass

class AudioFormatError(Exception):
    """Raised when audio data/file format is invalid."""
    pass

class PlaybackError(Exception):
    """Raised when audio playback fails."""
    pass

class AudioPlayer:
    def __init__(self):
        """
        Initialize AudioPlayer with settings from config.
        Uses sounddevice for cross-platform audio playback.
        """
        self._default_sample_rate = settings.audio_sample_rate
        self._default_channels = settings.audio_channels
        self._chunk_size = settings.audio_chunk_size
        
        self._lock = threading.Lock()
        self._playback_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._is_playing_flag = False
        
        self._volume = 0.7
        
        # Verify audio system is available
        try:
            devices = sd.query_devices()
            if len(devices) == 0:
                logger.warning("No audio devices found")
        except Exception as e:
            logger.error(f"Error checking audio devices: {e}")
            
        logger.info(f"AudioPlayer initialized with sounddevice (vol={self._volume})")

    def list_devices(self) -> List[Dict[str, Any]]:
        """
        Return list of available output devices.
        
        Returns:
            List of dictionaries containing device info.
        """
        devices = []
        try:
            all_devices = sd.query_devices()
            for i, dev in enumerate(all_devices):
                max_channels = dev.get('max_output_channels', 0)
                if max_channels > 0:
                    devices.append({
                        "index": i,
                        "name": dev.get("name"),
                        "channels": max_channels,
                        "default_rate": int(dev.get("default_samplerate", 44100))
                    })
        except Exception as e:
            logger.error(f"Error listing output devices: {e}")
            
        return devices

    def set_volume(self, level: float) -> None:
        """
        Set playback volume (software scaling).
        
        Args:
            level: Float between 0.0 and 1.0
        """
        if not 0.0 <= level <= 1.0:
            logger.warning(f"Invalid volume level: {level}, clamping to valid range.")
            level = max(0.0, min(1.0, level))
            
        with self._lock:
            self._volume = level
            logger.debug(f"Volume set to {level}")

    def is_playing(self) -> bool:
        """Return True if audio is currently playing."""
        return self._is_playing_flag

    def stop(self) -> None:
        """Stop current playback immediately."""
        with self._lock:
            if not self._is_playing_flag:
                return
            
            logger.info("Stopping playback")
            self._stop_event.set()
        
        # Stop sounddevice playback
        try:
            sd.stop()
        except Exception as e:
            logger.warning(f"Error stopping sounddevice: {e}")
        
        # Wait for thread to finish if running
        if self._playback_thread and self._playback_thread.is_alive():
            self._playback_thread.join(timeout=2.0)
            if self._playback_thread.is_alive():
                logger.warning("Playback thread did not stop gracefully")

    def play(self, audio_data: bytes, block: bool = True) -> None:
        """
        Play audio from WAV bytes.
        
        Args:
            audio_data: WAV formatted bytes
            block: If True, blocks until playback finishes
        """
        if not audio_data:
            logger.warning("Empty audio data provided")
            return

        # Ensure any previous playback is stopped
        self.stop()
        
        try:
            # Validate WAV header and get params
            with io.BytesIO(audio_data) as wav_file:
                with wave.open(wav_file, 'rb') as wf:
                    params = wf.getparams()
                    frames = wf.readframes(params.nframes)
                    
            if block:
                self._play_stream(frames, params)
            else:
                self._stop_event.clear()
                self._playback_thread = threading.Thread(
                    target=self._play_stream,
                    args=(frames, params)
                )
                self._playback_thread.daemon = True
                self._playback_thread.start()
                
        except wave.Error as e:
            logger.error(f"Invalid WAV format: {e}")
            raise AudioFormatError(f"Invalid WAV data: {e}")
        except Exception as e:
            logger.error(f"Playback failed: {e}")
            raise PlaybackError(f"Failed to play audio: {e}")

    def play_file(self, file_path: str, block: bool = True) -> None:
        """
        Load audio file and play.
        
        Args:
            file_path: Path to WAV file
            block: If True, blocks until playback finishes
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Audio file not found: {file_path}")
            
        try:
            with open(path, 'rb') as f:
                data = f.read()
            self.play(data, block=block)
        except Exception as e:
            logger.error(f"Failed to read file {file_path}: {e}")
            raise

    def _play_stream(self, frames: bytes, params: Any) -> None:
        """Internal method to handle audio stream writing using sounddevice."""
        try:
            with self._lock:
                self._is_playing_flag = True
            
            # Convert bytes to numpy array
            sample_width = params.sampwidth
            nchannels = params.nchannels
            framerate = params.framerate
            
            # Determine dtype based on sample width
            if sample_width == 1:
                dtype = np.uint8
            elif sample_width == 2:
                dtype = np.int16
            elif sample_width == 4:
                dtype = np.int32
            else:
                raise AudioFormatError(f"Unsupported sample width: {sample_width}")
            
            # Convert bytes to numpy array
            audio_array = np.frombuffer(frames, dtype=dtype)
            
            # Reshape for multiple channels
            if nchannels > 1:
                audio_array = audio_array.reshape(-1, nchannels)
            
            # Convert to float for volume scaling
            if dtype == np.uint8:
                audio_float = (audio_array.astype(np.float32) - 128) / 128.0
            elif dtype == np.int16:
                audio_float = audio_array.astype(np.float32) / 32768.0
            elif dtype == np.int32:
                audio_float = audio_array.astype(np.float32) / 2147483648.0
            
            # Apply volume scaling
            if self._volume != 1.0:
                audio_float = audio_float * self._volume
            
            # Play using sounddevice
            logger.info(f"Starting sounddevice playback: {len(audio_float)} samples at {framerate}Hz")
            sd.play(audio_float, samplerate=framerate)
            logger.info("Sounddevice playback started, waiting for completion...")
            
            # Wait for playback to complete (or stop event)
            while sd.get_stream().active:
                if self._stop_event.is_set():
                    sd.stop()
                    break
                time.sleep(0.05)
            
            # Wait for playback to fully complete
            if not self._stop_event.is_set():
                sd.wait()
                
        except sd.PortAudioError as e:
            logger.error(f"Audio device error: {e}")
            raise AudioDeviceError(f"Audio device error: {e}")
        except Exception as e:
            logger.error(f"Unexpected playback error: {e}")
            if threading.current_thread() == threading.main_thread():
                raise PlaybackError(str(e))
                
        finally:
            with self._lock:
                self._is_playing_flag = False

    def cleanup(self) -> None:
        """Clean up audio resources."""
        self.stop()
        logger.info("AudioPlayer cleaned up")

if __name__ == "__main__":
    try:
        player = AudioPlayer()
        print("Output Devices:", player.list_devices())
        player.cleanup()
    except Exception as e:
        print(f"Init failed: {e}")
