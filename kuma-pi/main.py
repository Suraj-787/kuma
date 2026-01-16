import asyncio
import signal
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

# Core & Config
from config.settings import settings
from config.constants import AppState, AUDIO_DIR
from src.core.logger import logger
from src.core.state import state_machine

# Audio & Speech
from src.audio.capture import AudioCapture
from src.audio.player import AudioPlayer
from src.audio.utils import save_audio_to_file
from src.speech.stt import SarvamSTT
from src.speech.tts import SarvamTTS

# Backend
from src.backend.auth import BackendAuth
from src.backend.client import BackendClient
from src.backend.streaming import SSEStreamHandler
from src.backend.session import SessionManager

class VoiceAssistant:
    def __init__(self):
        """Initialize Voice Assistant and all components."""
        self.running = False
        self._shutdown_event = asyncio.Event()
        self.wake_word_detector = None  # Reuse detector
        self.conversation_mode = False  # Continuous listening mode
        self.last_activity_time = None  # Track last interaction
        self.conversation_timeout = 5.0  # Seconds before requiring wake word
        
        # Generate beep sound (440Hz tone)
        self.beep_audio = self._generate_beep()
        
        # Initialize State Machine matches global instance
        self.state_machine = state_machine
        
        # Initialize Components
        try:
            self.session = SessionManager()
            self.capture = AudioCapture()
            self.player = AudioPlayer()
            self.stt = SarvamSTT()
            self.tts = SarvamTTS()
            self.auth = BackendAuth(str(settings.backend_url))
            self.stream_handler = SSEStreamHandler()
            
            # Client initialized later after token check
            self.client: Optional[BackendClient] = None
            
            # State variables
            self.current_transcript: Optional[str] = None
            self.current_response: str = ""
            self.accumulated_audio: Optional[bytes] = None
            self.last_audio_file: Optional[str] = None
            
            logger.info("Voice Assistant components initialized")
            
        except Exception as e:
            logger.critical(f"Failed to initialize components: {e}")
            sys.exit(1)

    def _generate_beep(self) -> bytes:
        """Generate a 440Hz beep sound."""
        import numpy as np
        sample_rate = 48000
        duration = 0.2
        frequency = 440
        
        t = np.linspace(0, duration, int(sample_rate * duration))
        audio = np.sin(2 * np.pi * frequency * t) * 0.3
        return (audio * 32767).astype(np.int16).tobytes()
    
    def play_beep(self):
        """Play beep sound."""
        try:
            import sounddevice as sd
            import numpy as np
            audio_array = np.frombuffer(self.beep_audio, dtype=np.int16)
            sd.play(audio_array, samplerate=48000)
            sd.wait()
        except Exception as e:
            logger.warning(f"Could not play beep: {e}")


        # Setup Signal Handlers
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, self._signal_handler)
            except ValueError:
                # signal.signal works only in main thread
                pass

    def _signal_handler(self, sig, frame):
        """Handle interrupt signals."""
        print("\nRequesting graceful shutdown...")
        self.running = False
        self._shutdown_event.set()

    async def initialize(self) -> bool:
        """Perform startup checks and authentication."""
        print("Initializing KumaPi Voice Assistant...")
        
        # 1. Audio Check
        try:
            input_devs = self.capture.list_devices()
            output_devs = self.player.list_devices()
            if not input_devs or not output_devs:
                logger.error("Audio devices missing")
                print("❌ No audio devices found!")
                return False
            print("✅ Audio devices detected")
        except Exception as e:
            logger.error(f"Audio check failed: {e}")
            return False

        # 2. Authentication
        try:
            token = self.session.get_jwt_token()
            user_id = self.session._data.get("user_id") # Accessing protected attr for simplicity or add getter
            
            # Validate existing token
            if token and self.auth.validate_token(token):
                logger.info("Using stored session token")
                print("✅ Session restored")
            else:
                logger.info("Authenticating with credentials...")
                auth_data = self.auth.login(settings.user_email, settings.user_password)
                token = auth_data["token"]
                user_id = auth_data["user"]["id"]
                self.session.set_jwt_token(token, user_id)
                print("✅ Authentication successful")
                
            # Initialize Client with valid token
            self.client = BackendClient(str(settings.backend_url), token)
            
        except Exception as e:
            logger.error(f"Authentication failed: {e}")
            print(f"❌ Authentication failed: {e}")
            return False

        # 3. State Callbacks
        self._register_state_callbacks()
        
        print("✅ Initialization complete")
        return True

    def _register_state_callbacks(self):
        """Register logging and cleanup callbacks."""
        # Example: Log entry to states
        for state in AppState:
            self.state_machine.register_callback(
                state, 
                on_enter=lambda s=state: logger.debug(f"Entered state: {s.name}")
            )

    async def run(self):
        """Main application loop."""
        if not await self.initialize():
            return

        self.running = True
        self.state_machine.transition_to(AppState.IDLE)
        
        logger.info("Starting main loop")
        print("\n🤖 KumaPi is ready!")
        
        while self.running:
            try:
                current_state = self.state_machine.get_current_state()
                
                if current_state == AppState.IDLE:
                    await self.handle_idle()
                elif current_state == AppState.LISTENING:
                    await self.handle_listening()
                elif current_state == AppState.PROCESSING:
                    await self.handle_processing()
                elif current_state == AppState.THINKING:
                    await self.handle_thinking()
                elif current_state == AppState.SPEAKING:
                    await self.handle_speaking()
                elif current_state == AppState.ERROR:
                    await self.handle_error(Exception("Unknown state error")) # Should have been passed via var usually
                
                # Small sleep to prevent tight loop if state handling is instantaneous
                # But handlers usually await IO
                await asyncio.sleep(0.01)
                
            except Exception as e:
                logger.error(f"Main loop error: {e}", exc_info=True)
                self.state_machine.transition_to(AppState.ERROR)
                await self.handle_error(e)

        self.shutdown()

    async def handle_idle(self):
        """Wait for wake word or timeout in conversation mode."""
        # Check conversation mode timeout
        if self.conversation_mode:
            if self.last_activity_time:
                elapsed = time.time() - self.last_activity_time
                if elapsed >= self.conversation_timeout:
                    # Timeout - exit conversation mode
                    print(f"\n⏱️  Conversation timeout ({self.conversation_timeout}s)")
                    self.conversation_mode = False
                    self.last_activity_time = None
                else:
                    # Still in conversation mode - play beep and listen
                    print(f"\n🔔 Ready for next question... (timeout in {int(self.conversation_timeout - elapsed)}s)")
                    self.play_beep()
                    await asyncio.sleep(0.3)
                    
                    if self.state_machine.transition_to(AppState.LISTENING):
                        self.last_activity_time = time.time()
                    return
        
        # Not in conversation mode - need wake word
        if not self.wake_word_detector:
            from src.audio.wakeword import WakeWordDetector
            self.wake_word_detector = WakeWordDetector()
            try:
                self.wake_word_detector.start()
                print("\n✓ Wake word detector initialized")
            except Exception as e:
                print(f"\n❌ Failed to initialize wake word: {e}")
                self.running = False
                return
        
        print(f"\n[{datetime.now().strftime('%H:%M:%S')}] 🎧 Say 'Hello Kuma' to start...")
        
        try:
            loop = asyncio.get_running_loop()
            detected = await loop.run_in_executor(None, self.wake_word_detector.listen_for_wake_word)
            
            if detected:
                print("✓ Wake word detected!")
                self.play_beep()
                await asyncio.sleep(0.3)
                
                # Enter conversation mode
                self.conversation_mode = True
                self.last_activity_time = time.time()
                
                if self.state_machine.transition_to(AppState.LISTENING):
                    pass
        except Exception as e:
            logger.error(f"Wake word detection error: {e}")
            await asyncio.sleep(1)

    async def handle_listening(self):
        """Record audio."""
        print(f"\n🔴 Listening... (3 seconds of silence to stop)")
        try:
            # Record with silence detection (using settings)
            audio_data = await asyncio.get_event_loop().run_in_executor(
                None,
                self.capture.record_until_silence,
                settings.silence_threshold,
                settings.silence_duration,
                settings.max_recording_time
            )
            
            if not audio_data or len(audio_data) < 1000: # Ignore clicks
                print("\n⏱️  No speech detected")
                self.state_machine.transition_to(AppState.IDLE)
                return

            self.accumulated_audio = audio_data
            
            # Save for debug/cache
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"rec_{timestamp}.wav"
            filepath = AUDIO_DIR / filename
            save_audio_to_file(audio_data, str(filepath))
            self.last_audio_file = str(filepath)
            
            self.state_machine.transition_to(AppState.PROCESSING)
            
        except Exception as e:
            logger.error(f"Recording failed: {e}")
            raise e

    async def handle_processing(self):
        """STT Processing."""
        print("⚡ Processing...")
        try:
            if not self.accumulated_audio:
                raise ValueError("No audio data to process")
                
            result = await self.stt.transcribe(self.accumulated_audio)
            
            # Extract transcript text from the result dictionary
            transcript = result.get("transcript", "") if isinstance(result, dict) else str(result)
            
            if not transcript or not transcript.strip():
                print("🤷 Could not understand audio")
                self.state_machine.transition_to(AppState.IDLE)
                return
                
            self.current_transcript = transcript
            print(f"🗣️  You: {transcript}")
            
            self.state_machine.transition_to(AppState.THINKING)
            
        except Exception as e:
            logger.error(f"STT failed: {e}")
            await self.handle_error(e)

    async def handle_thinking(self):
        """Backend Processing (Streaming)."""
        print("🧠 Thinking...", end="", flush=True)
        try:
            self.current_response = ""
            chat_id = self.session.get_current_chat_id()
            
            # Get current message count to detect new messages later
            existing_msg_count = 0
            if chat_id:
                try:
                    chat_data = await self.client.get_chat(chat_id)
                    existing_msg_count = len(chat_data.get("chat", {}).get("messages", []))
                except:
                    pass
            
            response = await self.client.stream_message(
                self.current_transcript, 
                chat_id=chat_id
            )
            
            print("\r🤖 AI: ", end="", flush=True)
            
            # Streaming callbacks
            def on_start(data):
                new_chat_id = data.get("chatId")
                if new_chat_id:
                    self.session.set_current_chat_id(new_chat_id)
                logger.debug(f"Stream started: {data}")
            
            def on_text(text):
                self.current_response += text
                print(text, end="", flush=True)
                logger.debug(f"Received text chunk: {text[:50]}...")
                
            def on_tool_call(data):
                print(f"\n🛠️  Tool: {data.get('name')}", end="... ")
                
            def on_tool_result(data):
                print("Done")
                print("🤖 AI: ", end="", flush=True) # Resume AI output line

            def on_end():
                pass

            callbacks = {
                "on_start": on_start,
                "on_text": on_text,
                "on_tool_call": on_tool_call,
                "on_tool_result": on_tool_result,
                "on_end": on_end
            }
            
            # Process stream
            await self.stream_handler.process_stream(response, callbacks)
            print() # Newline after response
            
            # If no response received (job-based processing), poll for result
            if not self.current_response and chat_id:
                logger.info("No streaming response received, polling for result...")
                print("⏳ Waiting for response...", end="", flush=True)
                
                # Poll up to 30 seconds
                for attempt in range(15):
                    await asyncio.sleep(2)
                    try:
                        chat_data = await self.client.get_chat(chat_id)
                        messages = chat_data.get("chat", {}).get("messages", [])
                        
                        # Only look at NEW messages (after the count we had before sending)
                        if len(messages) > existing_msg_count:
                            # Find the last assistant message among new messages
                            for msg in reversed(messages[existing_msg_count:]):
                                if msg.get("role") == "assistant":
                                    content = msg.get("content", "")
                                    if content:
                                        self.current_response = content
                                        print(f"\r🤖 AI: {content[:100]}{'...' if len(content) > 100 else ''}")
                                        logger.info(f"Retrieved response via polling (attempt {attempt + 1})")
                                        break
                        
                        if self.current_response:
                            break
                    except Exception as e:
                        logger.warning(f"Polling error: {e}")
                        
                if not self.current_response:
                    logger.warning("No response received after polling")
            
            # Transition to speaking if we have a response
            if self.current_response:
                self.state_machine.transition_to(AppState.SPEAKING)
            else:
                print("\n⚠️  No response received from backend")
                self.state_machine.transition_to(AppState.IDLE)
                
        except Exception as e:
            logger.error(f"Thinking failed: {e}")
            await self.handle_error(e)

    async def handle_speaking(self):
        """TTS & Playback."""
        # print("🔊 Speaking...") # Optional, user hears it anyway
        try:
            # Check for valid text
            if not self.current_response:
                self.state_machine.transition_to(AppState.IDLE)
                return

            # Synthesize
            audio_data = await self.tts.synthesize(self.current_response)
            
            if not audio_data:
                logger.warning("TTS returned no audio")
                self.state_machine.transition_to(AppState.IDLE)
                return

            # Play
            logger.info(f"Playing audio: {len(audio_data)} bytes")
            print("🔊 Speaking...")
            self.player.play(audio_data, block=True)
            logger.info("Audio playback completed")
            
            # Update last activity time
            self.last_activity_time = time.time()
            
            self.state_machine.transition_to(AppState.IDLE)
            
        except Exception as e:
            logger.error(f"Speaking failed: {e}")
            await self.handle_error(e)

    async def handle_error(self, error: Exception):
        """Error Recovery."""
        if self.state_machine.get_current_state() != AppState.ERROR:
             self.state_machine.transition_to(AppState.ERROR)
             
        print(f"\n❌ Error: {error}")
        
        # Play generic error message
        try:
            # In a real app, cache this audio to avoid API call during error
            # Or use a local beep
            err_audio = await self.tts.synthesize("Sorry, I encountered an error.")
            if err_audio:
                self.player.play(err_audio)
        except:
            pass
            
        state_machine.transition_to(AppState.IDLE)

    def shutdown(self):
        """Cleanup resources."""
        logger.info("Shutting down...")
        print("\n👋 Goodbye!")
        
        if self.client:
            asyncio.create_task(self.client.aclose())
        self.player.cleanup()
        self.capture.terminate()
        self.session.save()

if __name__ == "__main__":
    assistant = VoiceAssistant()
    try:
        asyncio.run(assistant.run())
    except KeyboardInterrupt:
        print("\nForce stopping...")
        try:
            assistant.shutdown()
        except:
            pass
    except Exception as e:
        logger.critical(f"Fatal error: {e}", exc_info=True)
