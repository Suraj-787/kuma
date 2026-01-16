import wave
import io
import os
import struct
import math
import subprocess
import tempfile
import numpy as np
from typing import Dict, Union, Any, Optional
from pathlib import Path

from src.core.logger import logger


def convert_to_wav(audio_data: bytes, source_format: str = "mp3") -> bytes:
    """
    Convert audio data from various formats to WAV using ffmpeg.
    
    Args:
        audio_data: Raw audio bytes
        source_format: Format of input data (mp3, ogg, flv, etc.)
        
    Returns:
        bytes: WAV formatted audio data
    """
    try:
        # Write input to temp file
        with tempfile.NamedTemporaryFile(suffix=f'.{source_format}', delete=False) as tmp_in:
            tmp_in.write(audio_data)
            tmp_in_path = tmp_in.name
        
        # Create output temp file
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as tmp_out:
            tmp_out_path = tmp_out.name
        
        try:
            # Use ffmpeg to convert
            cmd = [
                'ffmpeg', '-y', '-i', tmp_in_path,
                '-ar', '16000',  # Sample rate
                '-ac', '1',      # Mono
                '-acodec', 'pcm_s16le',  # 16-bit PCM
                tmp_out_path
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            if result.returncode != 0:
                raise RuntimeError(f"ffmpeg failed: {result.stderr}")
            
            # Read the WAV file
            with open(tmp_out_path, 'rb') as f:
                wav_bytes = f.read()
            
            logger.debug(f"Converted audio from {source_format} to wav")
            return wav_bytes
            
        finally:
            # Clean up temp files
            if os.path.exists(tmp_in_path):
                os.unlink(tmp_in_path)
            if os.path.exists(tmp_out_path):
                os.unlink(tmp_out_path)
        
    except Exception as e:
        logger.error(f"Failed to convert audio: {e}")
        raise ValueError(f"Audio conversion failed: {e}")


def resample_audio(audio_data: bytes, target_rate: int = 16000) -> bytes:
    """
    Resample WAV audio to a target sample rate using ffmpeg.
    Useful when device captures at 48kHz but API expects 16kHz.
    
    Args:
        audio_data: WAV formatted bytes
        target_rate: Target sample rate in Hz (default: 16000)
        
    Returns:
        bytes: Resampled WAV audio data
    """
    try:
        # Check current sample rate
        with io.BytesIO(audio_data) as wav_file:
            with wave.open(wav_file, 'rb') as wf:
                current_rate = wf.getframerate()
        
        # If already at target rate, return as-is
        if current_rate == target_rate:
            return audio_data
        
        logger.debug(f"Resampling audio from {current_rate}Hz to {target_rate}Hz")
        
        # Write input to temp file
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as tmp_in:
            tmp_in.write(audio_data)
            tmp_in_path = tmp_in.name
        
        # Create output temp file
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as tmp_out:
            tmp_out_path = tmp_out.name
        
        try:
            # Use ffmpeg to resample
            cmd = [
                'ffmpeg', '-y', '-i', tmp_in_path,
                '-ar', str(target_rate),  # Target sample rate
                '-ac', '1',               # Mono
                '-acodec', 'pcm_s16le',   # 16-bit PCM
                tmp_out_path
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            if result.returncode != 0:
                raise RuntimeError(f"ffmpeg resampling failed: {result.stderr}")
            
            # Read the resampled WAV file
            with open(tmp_out_path, 'rb') as f:
                resampled_bytes = f.read()
            
            return resampled_bytes
            
        finally:
            # Clean up temp files
            if os.path.exists(tmp_in_path):
                os.unlink(tmp_in_path)
            if os.path.exists(tmp_out_path):
                os.unlink(tmp_out_path)
        
    except Exception as e:
        logger.error(f"Failed to resample audio: {e}")
        # Return original if resampling fails
        return audio_data


def get_audio_duration(audio_data: bytes) -> float:
    """
    Calculate duration of WAV audio in seconds.
    
    Args:
        audio_data: WAV formatted bytes
        
    Returns:
        float: Duration in seconds
    """
    try:
        with io.BytesIO(audio_data) as wav_file:
            with wave.open(wav_file, 'rb') as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                duration = frames / float(rate)
                return duration
    except Exception as e:
        logger.error(f"Failed to calculate duration: {e}")
        return 0.0


def get_audio_info(audio_data: bytes) -> Dict[str, Any]:
    """
    Extract metadata from WAV audio.
    
    Args:
        audio_data: WAV formatted bytes
        
    Returns:
        dict: detailed info including rate, channels, duration
    """
    try:
        with io.BytesIO(audio_data) as wav_file:
            with wave.open(wav_file, 'rb') as wf:
                channels = wf.getnchannels()
                rate = wf.getframerate()
                width = wf.getsampwidth()
                frames = wf.getnframes()
                duration = frames / float(rate)
                
                return {
                    "channels": channels,
                    "sample_rate": rate,
                    "sample_width": width,
                    "frames": frames,
                    "duration": duration,
                    "format": "wav"
                }
    except Exception as e:
        logger.error(f"Failed to get audio info: {e}")
        raise ValueError(f"Invalid audio data: {e}")


def validate_audio_format(audio_data: bytes, expected_rate: int = 16000, expected_channels: int = 1) -> bool:
    """
    Validate that audio matches required format configuration.
    
    Args:
        audio_data: WAV formatted bytes
        expected_rate: Required sample rate
        expected_channels: Required channel count
        
    Returns:
        bool: True if valid
    """
    try:
        info = get_audio_info(audio_data)
        
        is_valid = (
            info["sample_rate"] == expected_rate and
            info["channels"] == expected_channels
        )
        
        if not is_valid:
            logger.warning(
                f"Audio format mismatch. Expected {expected_rate}Hz/{expected_channels}ch, "
                f"got {info['sample_rate']}Hz/{info['channels']}ch"
            )
            
        return is_valid
        
    except Exception:
        return False


def save_audio_to_file(audio_data: bytes, file_path: Union[str, Path]) -> None:
    """
    Save raw audio bytes to a file.
    Creates parent directories if missing.
    
    Args:
        audio_data: Audio bytes to save
        file_path: Destination path
    """
    try:
        path = Path(file_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(path, 'wb') as f:
            f.write(audio_data)
        
        logger.debug(f"Saved audio to {path}")
        
    except Exception as e:
        logger.error(f"Failed to save audio to file: {e}")
        raise IOError(f"Could not save file: {e}")


def load_audio_from_file(file_path: Union[str, Path]) -> bytes:
    """
    Load audio bytes from a file.
    
    Args:
        file_path: Source path
        
    Returns:
        bytes: Raw file content
    """
    try:
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {path}")
            
        with open(path, 'rb') as f:
            data = f.read()
            
        return data
        
    except Exception as e:
        logger.error(f"Failed to load audio from file: {e}")
        raise


def adjust_volume(audio_data: bytes, volume_factor: float) -> bytes:
    """
    Adjust volume of WAV audio data using numpy.
    
    Args:
        audio_data: WAV formatted bytes
        volume_factor: Multiplier for volume (0.0 to 2.0 recommended)
        
    Returns:
        bytes: Volume-adjusted WAV data
    """
    if volume_factor < 0.0:
        logger.warning("Negative volume factor, clamping to 0.0")
        volume_factor = 0.0
        
    if volume_factor == 1.0:
        return audio_data
        
    try:
        # Read WAV file
        with io.BytesIO(audio_data) as wav_in:
            with wave.open(wav_in, 'rb') as wf:
                params = wf.getparams()
                frames = wf.readframes(params.nframes)
        
        # Convert to numpy array
        if params.sampwidth == 1:
            dtype = np.uint8
        elif params.sampwidth == 2:
            dtype = np.int16
        elif params.sampwidth == 4:
            dtype = np.int32
        else:
            raise ValueError(f"Unsupported sample width: {params.sampwidth}")
        
        audio_array = np.frombuffer(frames, dtype=dtype)
        
        # Apply volume
        audio_float = audio_array.astype(np.float64) * volume_factor
        
        # Clip to prevent overflow
        if dtype == np.uint8:
            audio_float = np.clip(audio_float, 0, 255)
        elif dtype == np.int16:
            audio_float = np.clip(audio_float, -32768, 32767)
        elif dtype == np.int32:
            audio_float = np.clip(audio_float, -2147483648, 2147483647)
        
        new_frames = audio_float.astype(dtype).tobytes()
        
        # Write back to WAV
        with io.BytesIO() as wav_out:
            with wave.open(wav_out, 'wb') as wf:
                wf.setparams(params)
                wf.writeframes(new_frames)
            return wav_out.getvalue()
            
    except Exception as e:
        logger.error(f"Failed to adjust volume: {e}")
        # Return original on failure to be safe
        return audio_data
