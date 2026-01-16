#!/usr/bin/env python3
"""Play startup beep when the system starts"""
import sounddevice as sd
import numpy as np
import time

def play_startup_beep():
    """Play a two-tone startup beep"""
    sample_rate = 48000
    duration = 0.15
    
    # First tone: 880Hz (A5)
    t1 = np.linspace(0, duration, int(sample_rate * duration))
    tone1 = np.sin(2 * np.pi * 880 * t1) * 0.3
    
    # Second tone: 440Hz (A4)
    t2 = np.linspace(0, duration, int(sample_rate * duration))
    tone2 = np.sin(2 * np.pi * 440 * t2) * 0.3
    
    # Play first tone
    audio1 = (tone1 * 32767).astype(np.int16)
    sd.play(audio1, samplerate=sample_rate)
    sd.wait()
    
    time.sleep(0.05)
    
    # Play second tone
    audio2 = (tone2 * 32767).astype(np.int16)
    sd.play(audio2, samplerate=sample_rate)
    sd.wait()
    
    print("✓ Startup beep played successfully")

if __name__ == "__main__":
    try:
        play_startup_beep()
    except Exception as e:
        print(f"Could not play startup beep: {e}")
