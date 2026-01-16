import sys
import time
import argparse
from pathlib import Path

# Add project root to path
sys.path.append(str(Path(__file__).parent.parent))

from config.settings import settings
from src.speech.stt import SarvamSTT
from src.speech.tts import SarvamTTS
from src.audio.capture import AudioCapture
from src.audio.player import AudioPlayer
from src.audio.utils import save_audio_to_file

def print_header(msg):
    print(f"\n{'='*60}\n{msg}\n{'='*60}")

def print_success(msg):
    print(f"[OK] {msg}")

def print_error(msg):
    print(f"[ERROR] {msg}")

def print_info(msg):
    print(f"[INFO] {msg}")

def check_api_key():
    if not settings.sarvam_api_key or settings.sarvam_api_key == "your-api-key-here":
        print_error("Sarvam API key not configured in .env")
        sys.exit(1)
    return settings.sarvam_api_key

def test_stt(file_path=None, language="en-IN"):
    """Test Speech-to-Text"""
    print_header("Testing Sarvam STT")
    api_key = check_api_key()
    
    stt = SarvamSTT(api_key)
    audio_data = None
    
    try:
        if file_path:
            print_info(f"Transcribing file: {file_path}")
            
            start_time = time.time()
            result = stt.transcribe_file(file_path, language_code=language)
            duration = time.time() - start_time
        else:
            print_info("Recording 5 seconds for transcription...")
            capture = AudioCapture()
            capture.start_recording()
            
            for i in range(5):
                print(f"Recording... {5-i}s", end="\r")
                time.sleep(1)
            print("Recording... Done!   ")
            
            audio_data = capture.stop_recording()
            capture.cleanup()
            
            start_time = time.time()
            result = stt.transcribe(audio_data, language_code=language)
            duration = time.time() - start_time

        print("\n[RESULT] Transcription Result:")
        print(f"   Transcript: \"{result['transcript']}\"")
        print(f"   Language:   {result['language_code']}")
        print(f"   Request ID: {result['request_id']}")
        print(f"   Time taken: {duration:.2f}s")
        
        print_success("STT Test Passed!")
        return result['transcript']
        
    except Exception as e:
        print_error(f"STT Failed: {e}")
        return None

def test_tts(text, speaker="anushka", output=None):
    """Test Text-to-Speech"""
    print_header("Testing Sarvam TTS")
    api_key = check_api_key()
    
    tts = SarvamTTS(api_key)
    
    try:
        print_info(f"Synthesizing text: \"{text}\"")
        print_info(f"Speaker: {speaker}")
        
        start_time = time.time()
        audio_bytes = tts.synthesize(text, speaker=speaker)
        duration = time.time() - start_time
        
        print(f"   Time taken: {duration:.2f}s")
        print(f"   Audio size: {len(audio_bytes) / 1024:.1f} KB")
        
        if output:
            save_audio_to_file(audio_bytes, output)
            print_success(f"Saved to: {output}")
        else:
            print_info("Playing result...")
            player = AudioPlayer()
            player.play(audio_bytes)
            player.cleanup()
            
        print_success("TTS Test Passed!")
        return audio_bytes
        
    except Exception as e:
        print_error(f"TTS Failed: {e}")
        return None

def test_voices():
    """List voices and generate samples"""
    print_header("Testing Sarvam Voices")
    api_key = check_api_key()
    tts = SarvamTTS(api_key)
    
    sample_dir = Path("data/voice_samples")
    sample_dir.mkdir(parents=True, exist_ok=True)
    
    print("\n[VOICES] Available Voices:")
    for gender, voices in tts.SPEAKERS.items():
        print(f"\n   {gender.title()}:")
        for voice in voices:
            print(f"   - {voice}")
            
    print("\n[GEN] Generating samples...")
    
    try:
        all_voices = tts.SPEAKERS["female"] + tts.SPEAKERS["male"]
        
        for i, voice in enumerate(all_voices):
            text = f"Hello! I am {voice}, referencing Sarvam AI."
            print(f"[{i+1}/{len(all_voices)}] Generating {voice}...", end="\r")
            
            audio = tts.synthesize(text, speaker=voice)
            
            filename = sample_dir / f"sample_{voice}.wav"
            save_audio_to_file(audio, filename)
            
        print("\n")
        print_success(f"Generated {len(all_voices)} samples in {sample_dir}")
        
    except Exception as e:
        print_error(f"Voice generation failed: {e}")

def full_test():
    """Complete Round-Trip Test"""
    print_header("Full Round-Trip Test (Latency Check)")
    
    # 1. Record
    print("\n[MIC] [Step 1] Recording (Say something short!)...")
    capture = AudioCapture()
    capture.start_recording()
    
    try:
        for i in range(5):
            print(f"   Recording... {5-i}s", end="\r")
            time.sleep(1)
        print("   Recording... Done!   ")
    except KeyboardInterrupt:
        pass
    finally:
        audio_data = capture.stop_recording()
        capture.cleanup()

    if not audio_data:
        print_error("No audio recorded")
        return

    # 2. STT
    print("\n[STT] [Step 2] Transcribing...")
    
    api_key = check_api_key()
    stt = SarvamSTT(api_key)
    tts = SarvamTTS(api_key)
    
    stt_start = time.time()
    try:
        stt_result = stt.transcribe(audio_data)
        stt_time = time.time() - stt_start
        transcript = stt_result["transcript"]
        
        print_info(f"Transcript: {transcript}")
        print(f"   STT Latency: {stt_time:.2f}s")
    except Exception as e:
        print_error(f"STT Step Failed: {e}")
        return

    if not transcript:
        print_error("Empty transcript")
        return

    # 3. TTS
    print(f"\n[TTS] [Step 3] Synthesizing response to: \"{transcript}\"")
    tts_start = time.time()
    try:
        # Echo back
        response_text = f"You said: {transcript}"
        audio_response = tts.synthesize(response_text)
        tts_time = time.time() - tts_start
        print(f"   TTS Latency: {tts_time:.2f}s")
    except Exception as e:
        print_error(f"TTS Step Failed: {e}")
        return

    # 4. Playback
    print("\n[PLAY] [Step 4] Playing response...")
    player = AudioPlayer()
    play_start = time.time()
    player.play(audio_response)
    player.cleanup()
    
    print_header("Test Summary")
    print(f"STT Time: {stt_time:.2f}s")
    print(f"TTS Time: {tts_time:.2f}s")
    print_success("Round trip successful!")

def main():
    parser = argparse.ArgumentParser(description="Sarvam AI Test Utility")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    
    # STT
    stt_parser = subparsers.add_parser("stt", help="Test Speech-to-Text")
    stt_parser.add_argument("--file", help="Audio file to transcribe")
    stt_parser.add_argument("--language", default="en-IN", help="Language code")
    
    # TTS
    tts_parser = subparsers.add_parser("tts", help="Test Text-to-Speech")
    tts_parser.add_argument("text", help="Text to synthesize")
    tts_parser.add_argument("--speaker", default="anushka", help="Speaker name")
    tts_parser.add_argument("--output", help="Output WAV file path")
    
    # Voices
    subparsers.add_parser("voices", help="List and sample voices")
    
    # Full Test
    subparsers.add_parser("full-test", help="Run full round-trip test")
    
    args = parser.parse_args()
    
    if args.command == "stt":
        test_stt(args.file, args.language)
    elif args.command == "tts":
        test_tts(args.text, args.speaker, args.output)
    elif args.command == "voices":
        test_voices()
    elif args.command == "full-test":
        full_test()
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
