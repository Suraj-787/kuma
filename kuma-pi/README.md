# kuma-pi

A Raspberry Pi voice assistant project for the Kuma AI ecosystem.
This project integrates with a backend service and Sarvam AI for speech processing.

## Setup

1. Install system dependencies:
   ```bash
   sudo apt-get install python3-pyaudio portaudio19-dev
   ```

2. Create a virtual environment and install Python dependencies:
   ```bash
   python -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

3. Configure environment variables:
   ```bash
   cp .env.example .env
   # Edit .env with your credentials and API keys
   ```

## Usage

Run the main application:
```bash
python main.py
```

## Testing

Run test scripts:
```bash
python scripts/test_audio.py
python scripts/test_sarvam.py
```
