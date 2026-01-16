#!/usr/bin/env python3
"""Test if microphone is working and recording audio"""
import sounddevice as sd
import numpy as np

print("=" * 50)
print("MICROPHONE TEST")
print("=" * 50)
print("\n📢 Speak loudly into your microphone for 5 seconds!")
print("   Say: 'Hello, this is a test of my microphone'\n")

# Record 5 seconds at 48kHz (same as your settings)
duration = 5
sample_rate = 48000
print(f"🔴 Recording for {duration} seconds...\n")

recording = sd.rec(
    int(duration * sample_rate),
    samplerate=sample_rate,
    channels=1,
    dtype=np.float32,
    blocking=True
)

print("\n✅ Recording complete! Analyzing...\n")

# Analyze audio levels
max_amplitude = np.max(np.abs(recording))
mean_amplitude = np.mean(np.abs(recording))
rms = np.sqrt(np.mean(recording ** 2)) * 32767

print(f"Results:")
print(f"  Max amplitude: {max_amplitude:.4f}")
print(f"  Mean amplitude: {mean_amplitude:.4f}")
print(f"  RMS level: {int(rms)}")
print(f"  Current threshold: 200")
print()

# Per-second analysis
print("Per-second RMS levels:")
for i in range(duration):
    start = i * sample_rate
    end = (i + 1) * sample_rate
    chunk = recording[start:end]
    chunk_rms = np.sqrt(np.mean(chunk ** 2)) * 32767
    status = "🔴 SPEAKING" if chunk_rms > 200 else "⚪ silence"
    print(f"  Second {i+1}: RMS = {int(chunk_rms):4d}  {status}")

print()
print("=" * 50)
if rms > 200:
    print("✅ Microphone is WORKING!")
    print("   Your voice is being detected properly.")
elif rms > 50:
    print("⚠️  Microphone is working but LEVELS ARE LOW")
    print(f"   Suggested threshold: {int(rms * 0.5)}")
    print("   Try speaking louder or moving mic closer")
else:
    print("❌ Microphone is NOT WORKING!")
    print("   Possible issues:")
    print("   1. Wrong microphone selected")
    print("   2. Microphone is muted")
    print("   3. Permissions issue")
    print()
    print("   Try running: arecord -l")
print("=" * 50)
