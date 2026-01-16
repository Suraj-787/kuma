import sys
import time
import argparse
from pathlib import Path

# Add project root to path
sys.path.append(str(Path(__file__).parent.parent))

from src.audio.capture import AudioCapture, AudioDeviceError
from src.audio.player import AudioPlayer, AudioDeviceError as PlayerDeviceError
from src.audio.utils import save_audio_to_file

def print_header(msg):
    print(f"\n{'='*50}\n{msg}\n{'='*50}")

def print_success(msg):
    print(f"[OK] {msg}")

def print_error(msg):
    print(f"[ERROR] {msg}")

def print_info(msg):
    print(f"[INFO] {msg}")

def test_devices():
    """List available audio devices"""
    print_header("Testing Audio Devices")
    
    try:
        # Check input devices
        capture = AudioCapture()
        input_devices = capture.list_devices()
        
        print("\n[INPUT] Devices:")
        if not input_devices:
            print("   No input devices found!")
        else:
            for dev in input_devices:
                print(f"   [{dev['index']}] {dev['name']} (Channels: {dev['channels']})")
        
        capture.cleanup()

        # Check output devices
        player = AudioPlayer()
        output_devices = player.list_devices()
        
        print("\n[OUTPUT] Devices:")
        if not output_devices:
            print("   No output devices found!")
        else:
            for dev in output_devices:
                print(f"   [{dev['index']}] {dev['name']} (Channels: {dev['channels']})")
                
        player.cleanup()
        
    except Exception as e:
        print_error(f"Device test failed: {e}")

def test_capture(duration=5, output_file="test_recording.wav"):
    """Test microphone capture"""
    print_header("Testing Audio Capture")
    
    capture = None
    try:
        capture = AudioCapture()
        print_info(f"Recording for {duration} seconds...")
        print(f"   Saving to: {output_file}")
        
        capture.start_recording()
        
        # Show progress bar
        for i in range(duration):
            sys.stdout.write(f"\rRecording: [{'#' * (i+1)}{'-' * (duration-i-1)}] {i+1}/{duration}s")
            sys.stdout.flush()
            time.sleep(1)
            
        sys.stdout.write("\n")
        
        audio_data = capture.stop_recording()
        
        if not audio_data:
            print_error("captured empty audio data")
            return
            
        save_audio_to_file(audio_data, output_file)
        
        size_kb = len(audio_data) / 1024
        print_success(f"Recording complete! Size: {size_kb:.1f} KB")
        
    except AudioDeviceError as e:
        print_error(f"Microphone error: {e}")
    except Exception as e:
        print_error(f"Capture failed: {e}")
    finally:
        if capture:
            capture.cleanup()

def test_playback(input_file):
    """Test audio playback"""
    print_header("Testing Audio Playback")
    
    if not Path(input_file).exists():
        print_error(f"File not found: {input_file}")
        return

    player = None
    try:
        player = AudioPlayer()
        print_info(f"Playing file: {input_file}")
        
        # Non-blocking play to show dots
        player.play_file(input_file, block=False)
        
        print("Playing", end="", flush=True)
        while player.is_playing():
            print(".", end="", flush=True)
            time.sleep(0.5)
        print("\n")
            
        print_success("Playback complete!")
        
    except PlayerDeviceError as e:
        print_error(f"Speaker error: {e}")
    except Exception as e:
        print_error(f"Playback failed: {e}")
    finally:
        if player:
            player.cleanup()

def test_loopback(duration=5):
    """Test full loopback (Capture -> Save -> Play)"""
    print_header("Testing Audio Loopback")
    
    temp_file = "data/test_loopback.wav"
    
    # 1. Capture
    print("\n[Step 1/2] Recording...")
    test_capture(duration, temp_file)
    
    if not Path(temp_file).exists():
        print_error("Loopback failed at capture step")
        return
        
    time.sleep(1) # Brief pause
    
    # 2. Playback
    print("\n[Step 2/2] Playing back...")
    test_playback(temp_file)
    
    print_success("Loopback test finished successfully!")

def main():
    parser = argparse.ArgumentParser(description="Kuma Pi Audio Test Utility")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    
    # Devices command
    subparsers.add_parser("devices", help="List audio devices")
    
    # Capture command
    cap_parser = subparsers.add_parser("capture", help="Test recording")
    cap_parser.add_argument("--duration", type=int, default=5, help="Recording duration in seconds")
    cap_parser.add_argument("--output", type=str, default="output.wav", help="Output WAV file")
    
    # Playback command
    play_parser = subparsers.add_parser("playback", help="Test playback")
    play_parser.add_argument("--input", type=str, required=True, help="Input WAV file to play")
    
    # Loopback command
    loop_parser = subparsers.add_parser("loopback", help="Test loopback (Record + Play)")
    loop_parser.add_argument("--duration", type=int, default=5, help="Recording duration in seconds")
    
    args = parser.parse_args()
    
    if args.command == "devices":
        test_devices()
    elif args.command == "capture":
        test_capture(args.duration, args.output)
    elif args.command == "playback":
        test_playback(args.input)
    elif args.command == "loopback":
        test_loopback(args.duration)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
