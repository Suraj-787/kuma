import sys
import asyncio
from pathlib import Path
import time

# Add project root to path
sys.path.append(str(Path(__file__).parent.parent))

from config.settings import settings
from src.backend.auth import BackendAuth
from src.backend.client import BackendClient
from src.backend.session import SessionManager
from src.backend.streaming import SSEStreamHandler
from src.speech.tts import SarvamTTS


def print_header(msg):
    print(f"\n{'='*60}\n{msg}\n{'='*60}")

def print_success(msg):
    print(f"[OK] {msg}")

def print_error(msg):
    print(f"[ERROR] {msg}")

def print_info(msg):
    print(f"[INFO] {msg}")


async def run_text_integration():
    print_header("KumaPi Text-Only Integration Test")

    # 1. Direct Auth (Skip SessionManager for speed)
    print_info("Authenticating via Login...")
    try:
        auth = BackendAuth(str(settings.backend_url))
        # Force login every time for test speed/reliability
        result = auth.login(settings.user_email, settings.user_password)
        token = result.get("token")
        
        if not token:
             raise RuntimeError("Login failed: No token received")
             
        print_success("Authentication successful (Direct Login)")

    except Exception as e:
        print_error(f"Authentication failed: {e}")
        return

    # 2. Setup Client
    client = BackendClient(str(settings.backend_url), token)
    stream_handler = SSEStreamHandler()

    # 4. Send message
    message = "Send an email to 1si23ad038@sit.ac.in with subject 'Hi from Kuma' and body 'Hello! This is a test email from Kuma AI assistant.'"
    print_info(f'Sending message: "{message}"')

    accumulated_text = ""
    received_chat_id = None

    def on_start(data):
        nonlocal received_chat_id
        received_chat_id = data.get('chatId')
        print(f"\n[START] Chat ID: {received_chat_id}")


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
        response = await client.stream_message(message)
        print("\n--- AI Response ---")
        await stream_handler.process_stream(response, callbacks)
        print("\n-------------------")
    except Exception as e:
        print_error(f"Streaming failed: {e}")
        return

    # FALLBACK: If no text received via stream, poll the chat endpoint
    if not accumulated_text.strip() and received_chat_id:
        print_info("Stream closed without text. Polling chat endpoint for response...")
        
        max_poll_attempts = 10
        poll_interval = 2.0  # seconds
        
        for attempt in range(max_poll_attempts):
            try:
                await asyncio.sleep(poll_interval)
                chat_data = await client.get_chat(received_chat_id)
                
                # Look for the latest assistant message
                messages = chat_data.get("chat", {}).get("messages", [])
                for msg in reversed(messages):
                    if msg.get("role") == "assistant":
                        accumulated_text = msg.get("content", "")
                        print_success(f"Retrieved response via polling (attempt {attempt + 1})")
                        print(f"\n{accumulated_text}")
                        break
                
                if accumulated_text.strip():
                    break
                    
                print_info(f"Polling attempt {attempt + 1}/{max_poll_attempts} - waiting for response...")
                    
            except Exception as poll_error:
                print_error(f"Polling error: {poll_error}")
                break

    if not accumulated_text.strip():
        print_error("No response text received")
        return

    # 5. TTS test
    print_info("Testing Sarvam TTS with response text...")

    try:
        if not settings.sarvam_api_key or "your-api-key" in settings.sarvam_api_key:
            print_error("Sarvam API key not configured")
            return

        tts = SarvamTTS(settings.sarvam_api_key)

        text_to_speak = accumulated_text[:200]
        if len(accumulated_text) > 200:
            text_to_speak += "..."

        print_info(f'Synthesizing: "{text_to_speak}"')

        start_time = time.time()
        audio_bytes = await tts.synthesize(text_to_speak)
        await tts.aclose()
        duration = time.time() - start_time

        Path("data").mkdir(exist_ok=True)
        output_file = "data/test_integration_result.wav"

        with open(output_file, "wb") as f:
            f.write(audio_bytes)

        print_success(f"TTS generated {len(audio_bytes)} bytes in {duration:.2f}s")
        print_success(f"Audio saved to {output_file}")

    except Exception as e:
        print_error(f"TTS Synthesis failed: {e}")

    print_header("Test Complete")


if __name__ == "__main__":
    asyncio.run(run_text_integration())
