"""
Wake word detection using Vosk offline speech recognition.
Listens continuously for wake words like "Hello Kuma" or "Hey Kuma".
"""
import json
import sounddevice as sd
import numpy as np
import vosk
from pathlib import Path
from src.core.logger import logger

class WakeWordDetector:
    """Vosk-based wake word detector."""
    
    def __init__(self, model_path: str = None):
        """
        Initialize wake word detector.
        
        Args:
            model_path: Path to Vosk model directory
        """
        self.model = None
        self.recognizer = None
        self.wake_words = ["hello kuma", "hey kuma", "hello", "kuma"]
        
        # Default model path
        if model_path is None:
            model_path = str(Path.home() / ".cache" / "vosk" / "vosk-model-small-en-in-0.4")
        
        self.model_path = model_path
        
    def start(self):
        """Initialize and start the wake word detector."""
        try:
            if not Path(self.model_path).exists():
                raise FileNotFoundError(
                    f"Vosk model not found at {self.model_path}. "
                    f"Download from https://alphacephei.com/vosk/models"
                )
            
            # Load Vosk model
            self.model = vosk.Model(self.model_path)
            
            # Create recognizer with 16kHz sample rate (Vosk requirement)
            self.recognizer = vosk.KaldiRecognizer(self.model, 16000)
            self.recognizer.SetWords(True)
            
            logger.info(f"Wake word detector initialized. Wake words: {', '.join(self.wake_words)}")
            
        except Exception as e:
            logger.error(f"Failed to initialize wake word detector: {e}")
            raise

    def listen_for_wake_word(self) -> bool:
        """
        Listen for wake word continuously.
        
        Returns:
            bool: True when wake word is detected
        """
        if not self.recognizer:
            raise RuntimeError("Wake word detector not initialized. Call start() first.")

        try:
            logger.info("Listening for wake word...")
            print("🎤 Say 'Hello Kuma' or 'Hey Kuma' to activate...")
            
            # Use callback-based approach for continuous audio
            audio_queue = []
            
            # Use default input device (works through PipeWire/PulseAudio)
            device_id = None
            try:
                default_input = sd.query_devices(kind='input')
                logger.info(f"Using input device: {default_input['name']}")
            except Exception as e:
                logger.warning(f"Could not query default device: {e}")
            
            def audio_callback(indata, frames, time, status):
                """Callback for audio stream."""
                if status:
                    logger.warning(f"Audio status: {status}")
                # Copy audio data to queue
                audio_queue.append(indata.copy())
            
            # Start audio stream at 16kHz (Vosk requirement)
            with sd.InputStream(
                device=device_id,
                samplerate=16000,
                channels=1,
                dtype=np.int16,
                blocksize=4000,  # 0.25 seconds of audio
                callback=audio_callback
            ):
                logger.info("Wake word detection active...")
                
                while True:
                    # Wait for audio data
                    if not audio_queue:
                        sd.sleep(10)
                        continue
                    
                    # Get audio chunk
                    audio_data = audio_queue.pop(0)
                    
                    # Convert to bytes
                    audio_bytes = audio_data.tobytes()
                    
                    # Process audio
                    if self.recognizer.AcceptWaveform(audio_bytes):
                        result = json.loads(self.recognizer.Result())
                        text = result.get("text", "").lower()
                        
                        if text:
                            print(f"[Heard: '{text}']", flush=True)
                            
                            # Check if any wake word is in the text
                            for wake_word in self.wake_words:
                                if wake_word in text:
                                    logger.info(f"Wake word '{wake_word}' detected in: '{text}'")
                                    print(f"✨ Wake word detected: '{text}'", flush=True)
                                    # Clear the queue before returning
                                    audio_queue.clear()
                                    return True
                    else:
                        # Partial result (for debugging)
                        partial = json.loads(self.recognizer.PartialResult())
                        text = partial.get("partial", "").lower()
                        if text:
                            # Show partial results for feedback
                            print(f"[Listening: {text}]", end='\r', flush=True)
                        
        except KeyboardInterrupt:
            logger.info("Wake word detection stopped by user")
            return False
        except Exception as e:
            logger.error(f"Error during wake word detection: {e}")
            raise

    def stop(self) -> None:
        """Stop and cleanup wake word detector."""
        if self.recognizer:
            self.recognizer = None
            logger.info("Wake word detector stopped")
        # Give audio device time to release
        import time
        time.sleep(0.2)


# Convenience function
def wait_for_wake_word() -> bool:
    """
    Wait for wake word detection.
    
    Returns:
        bool: True when wake word is detected
    """
    detector = WakeWordDetector()
    detector.start()
    
    try:
        detected = detector.listen_for_wake_word()
        return detected
    finally:
        detector.stop()
