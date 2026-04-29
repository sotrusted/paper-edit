#!/usr/bin/env python3
"""
Test script to validate setup without processing real footage
"""

import sys
import subprocess
from pathlib import Path

def check_command(cmd, name):
    """Check if a command exists"""
    import shutil
    if shutil.which(cmd):
        print(f"✓ {name} found")
        return True
    else:
        print(f"✗ {name} not found")
        return False

def check_whisper_cpp():
    """Check if whisper.cpp CLI and model are available"""
    import shutil
    ok = True

    if shutil.which("whisper-cli"):
        print("✓ whisper-cli found")
    else:
        print("✗ whisper-cli not found (run: brew install whisper-cpp)")
        ok = False

    try:
        import config
        if config.WHISPER_MODEL_PATH.exists():
            print(f"✓ Whisper model found: {config.WHISPER_MODEL_PATH.name}")
        else:
            print(f"✗ Whisper model not found at {config.WHISPER_MODEL_PATH}")
            print("  → Run ./setup.sh to download the model")
            ok = False
    except Exception as e:
        print(f"✗ Could not check model path: {e}")
        ok = False

    return ok

def check_imports():
    """Check if Python dependencies are installed"""
    try:
        import openai
        print("✓ openai installed")
    except ImportError:
        print("✗ openai not installed (run: uv sync)")
        return False

    try:
        import pandas
        print("✓ pandas installed")
    except ImportError:
        print("✗ pandas not installed (run: uv sync)")
        return False

    try:
        import tqdm
        print("✓ tqdm installed")
    except ImportError:
        print("✗ tqdm not installed (run: uv sync)")
        return False

    return True

def check_env():
    """Check environment variables"""
    import os
    
    if os.getenv('OPENAI_API_KEY'):
        print("✓ OPENAI_API_KEY is set")
        return True
    else:
        print("⚠ OPENAI_API_KEY not set")
        return False

def check_config():
    """Check if config.py has been customized"""
    try:
        import config
        
        if config.SOURCE_DIR == "/path/to/your/4TB/drive":
            print("⚠ SOURCE_DIR still set to default placeholder")
            print("  → Edit config.py and set your actual footage path")
            return False
        else:
            source_path = Path(config.SOURCE_DIR)
            if source_path.exists():
                print(f"✓ SOURCE_DIR configured and exists: {config.SOURCE_DIR}")
                return True
            else:
                print(f"⚠ SOURCE_DIR configured but path doesn't exist: {config.SOURCE_DIR}")
                print("  → Check if your drive is mounted")
                return False
    except Exception as e:
        print(f"✗ Error checking config: {e}")
        return False

def main():
    print("=" * 60)
    print("ALM Paper Edit Pipeline - Setup Validation")
    print("=" * 60)
    print()
    
    print("1. Checking system dependencies...")
    ffmpeg_ok = check_command('ffmpeg', 'FFmpeg')
    ffprobe_ok = check_command('ffprobe', 'FFprobe')
    print()

    print("2. Checking whisper.cpp...")
    whisper_ok = check_whisper_cpp()
    print()

    print("3. Checking Python dependencies...")
    imports_ok = check_imports()
    print()

    print("4. Checking environment variables...")
    env_ok = check_env()
    print()

    print("5. Checking configuration...")
    config_ok = check_config()
    print()

    print("=" * 60)
    all_ok = ffmpeg_ok and ffprobe_ok and whisper_ok and imports_ok and env_ok and config_ok
    if all_ok:
        print("✓ Setup complete! Ready to run pipeline.")
        print()
        print("Next step:")
        print("  uv run python ingest_footage.py")
        return 0
    else:
        print("⚠ Setup incomplete. Address the issues above.")
        print()
        if not (ffmpeg_ok and ffprobe_ok):
            print("Install FFmpeg:")
            print("  Mac:   brew install ffmpeg")
            print("  Linux: sudo apt install ffmpeg")
        if not whisper_ok:
            print("Install whisper.cpp:")
            print("  Mac:   brew install whisper-cpp")
            print("  Model: ./setup.sh")
        if not imports_ok:
            print("Install Python dependencies:")
            print("  uv sync")
        if not env_ok:
            print("Set API key:")
            print("  export OPENAI_API_KEY='sk-...'")
        if not config_ok:
            print("Configure source directory:")
            print("  Edit config.py and set SOURCE_DIR")
        return 1
    
    print("=" * 60)

if __name__ == "__main__":
    sys.exit(main())








