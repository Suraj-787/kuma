"""
Full End-to-End Integration Test: STT -> Backend -> TTS -> Playback
Uses an actual audio file, transcribes it, sends to Kuma, and speaks the response.
"""
import sys
import asyncio
from pathlib import Path
import time
import subprocess
import tempfile
import os

# Add project root to path
sys.path.append(str(Path(__file__).parent.parent))

import io

from config.settings import settings
from src.backend.auth import BackendAuth
from src.backend.client import BackendClient
from src.backend.streaming import SSEStreamHandler
from src.speech.stt import SarvamSTT
from src.speech.tts import SarvamTTS
from src.audio.player import AudioPlayer


def print_header(msg):
    print(f"\n{'='*60}\n{msg}\n{'='*60}")

def print_success(msg):
    print(f"[OK] {msg}")

def print_error(msg):
    print(f"[ERROR] {msg}")

def print_info(msg):
    print(f"[INFO] {msg}")


def convert_mp3_to_wav(mp3_path: str) -> bytes:
    """Convert MP3 file to WAV bytes using ffmpeg directly."""
    print_info(f"Converting {mp3_path} to WAV format using ffmpeg...")
    
    # Create a temporary WAV file
    with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as tmp_file:
        tmp_wav_path = tmp_file.name
    
    try:
        # Use ffmpeg to convert MP3 to WAV (mono, 16kHz, 16-bit)
        cmd = [
            'ffmpeg', '-y', '-i', mp3_path,
            '-ar', '16000',  # Sample rate
            '-ac', '1',      # Mono
            '-acodec', 'pcm_s16le',  # 16-bit PCM
            tmp_wav_path
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg failed: {result.stderr}")
        
        # Read the WAV file
        with open(tmp_wav_path, 'rb') as f:
            wav_bytes = f.read()
        
        print_success(f"Converted to WAV: {len(wav_bytes)} bytes")
        return wav_bytes
        
    finally:
        # Clean up temp file
        if os.path.exists(tmp_wav_path):
            os.unlink(tmp_wav_path)


async def run_full_integration():
    print_header("Full STT -> Backend -> TTS Integration Test")

    # Check for audio file
    audio_file = Path(__file__).parent / "test.mp3"
    if not audio_file.exists():
        print_error(f"Audio file not found: {audio_file}")
        return
    
    print_success(f"Found audio file: {audio_file}")

    # 1. Convert MP3 to WAV
    try:
        wav_data = convert_mp3_to_wav(str(audio_file))
    except Exception as e:
        print_error(f"Failed to convert audio: {e}")
        print_info("Make sure ffmpeg is installed: winget install ffmpeg")
        return

    # 2. STT - Transcribe the audio
    print_header("Step 1: Speech-to-Text (Sarvam STT)")
    try:
        if not settings.sarvam_api_key:
            print_error("Sarvam API key not configured")
            return
            
        stt = SarvamSTT(settings.sarvam_api_key)
        
        print_info("Transcribing audio...")
        start_time = time.time()
        result = await stt.transcribe(wav_data)
        duration = time.time() - start_time
        
        transcript = result.get("transcript", "")
        
        if not transcript:
            print_error("No transcript received")
            return
            
        print_success(f"Transcription complete in {duration:.2f}s")
        print(f"\n>>> Transcribed Text: \"{transcript}\"\n")
        
        await stt.aclose()
        
    except Exception as e:
        print_error(f"STT failed: {e}")
        return

    # 3. Authenticate with backend
    print_header("Step 2: Backend Authentication")
    try:
        auth = BackendAuth(str(settings.backend_url))
        result = auth.login(settings.user_email, settings.user_password)
        token = result.get("token")
        
        if not token:
            raise RuntimeError("No token received")
            
        print_success("Authentication successful")
        
    except Exception as e:
        print_error(f"Authentication failed: {e}")
        return

    # 4. Send to backend
    print_header("Step 3: Sending to Kuma Backend")
    client = BackendClient(str(settings.backend_url), token)
    stream_handler = SSEStreamHandler()

    accumulated_text = ""
    received_chat_id = None

    def on_start(data):
        nonlocal received_chat_id
        received_chat_id = data.get('chatId')
        print_info(f"Chat ID: {received_chat_id}")

    def on_text(text):
        nonlocal accumulated_text
        accumulated_text += text
        print(text, end="", flush=True)

    def on_end():
        print("\n[END] Stream finished")

    callbacks = {
        "on_start": on_start,
        "on_text": on_text,
        "on_end": on_end,
    }

    try:
        print_info(f'Sending transcribed text: "{transcript}"')
        response = await client.stream_message(transcript)
        print("\n--- AI Response ---")
        await stream_handler.process_stream(response, callbacks)
        print("\n-------------------")
    except Exception as e:
        print_error(f"Streaming failed: {e}")
        return

    # Fallback polling if no text received
    if not accumulated_text.strip() and received_chat_id:
        print_info("Polling for response...")
        max_attempts = 20  # Increased for long-running tool calls like deepResearch
        for attempt in range(max_attempts):
            await asyncio.sleep(2)
            try:
                chat_data = await client.get_chat(received_chat_id)
                messages = chat_data.get("chat", {}).get("messages", [])
                print_info(f"Attempt {attempt + 1}/{max_attempts} - Found {len(messages)} messages")
                
                for msg in reversed(messages):
                    if msg.get("role") == "assistant":
                        accumulated_text = msg.get("content", "")
                        print_success(f"Retrieved via polling (attempt {attempt + 1})")
                        print(f"\n{accumulated_text[:500]}...")
                        break
                if accumulated_text.strip():
                    break
            except Exception as e:
                print_error(f"Polling error: {e}")
                break

    if not accumulated_text.strip():
        print_error("No response received from backend")
        return

    # 5. TTS - Convert response to speech
    print_header("Step 4: Text-to-Speech (Sarvam TTS)")
    try:
        tts = SarvamTTS(settings.sarvam_api_key)
        
        # Limit text length for TTS
        text_to_speak = accumulated_text[:500]
        if len(accumulated_text) > 500:
            text_to_speak += "..."
        
        print_info(f'Synthesizing speech for: "{text_to_speak[:100]}..."')
        
        start_time = time.time()
        audio_bytes = await tts.synthesize(text_to_speak)
        duration = time.time() - start_time
        
        await tts.aclose()
        
        print_success(f"TTS generated {len(audio_bytes)} bytes in {duration:.2f}s")
        
        # Save for reference
        output_file = Path(__file__).parent.parent / "data" / "full_integration_result.wav"
        output_file.parent.mkdir(exist_ok=True)
        with open(output_file, "wb") as f:
            f.write(audio_bytes)
        print_success(f"Audio saved to {output_file}")
        
    except Exception as e:
        print_error(f"TTS failed: {e}")
        return

    # 6. Play the audio
    print_header("Step 5: Audio Playback")
    try:
        player = AudioPlayer()
        print_info("Playing AI response...")
        player.play(audio_bytes, block=True)
        player.cleanup()
        print_success("Playback complete!")
        
    except Exception as e:
        print_error(f"Playback failed: {e}")
        print_info("Audio was saved to file, you can play it manually.")

    print_header("Full Integration Test Complete!")
    print(f"""
Summary:
- Input: {audio_file.name}
- Transcription: "{transcript}"
- AI Response: "{accumulated_text[:100]}..."
- TTS Audio: {len(audio_bytes)} bytes
    """)


if __name__ == "__main__":
    asyncio.run(run_full_integration())
