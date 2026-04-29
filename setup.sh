#!/bin/bash
# Setup script for ALM Paper Edit Pipeline

set -e

echo "========================================"
echo "ALM Paper Edit Pipeline Setup"
echo "========================================"
echo ""

# Check for uv
if ! command -v uv &> /dev/null; then
    echo "Error: uv not found"
    echo "Install with: curl -LsSf https://astral.sh/uv/install.sh | sh"
    exit 1
fi

# Check for ffmpeg
if ! command -v ffmpeg &> /dev/null; then
    echo "Error: ffmpeg not found"
    echo "Install with:"
    echo "  Mac:   brew install ffmpeg"
    echo "  Linux: sudo apt install ffmpeg"
    exit 1
fi

echo "✓ Prerequisites found (uv, ffmpeg)"
echo ""

# Check for / install whisper-cpp
if ! command -v whisper-cli &> /dev/null; then
    echo "whisper-cli not found. Installing whisper-cpp..."
    if command -v brew &> /dev/null; then
        brew install whisper-cpp
    else
        echo "Error: brew not found. Install whisper-cpp manually:"
        echo "  https://github.com/ggerganov/whisper.cpp"
        exit 1
    fi
fi
echo "✓ whisper-cli found"
echo ""

# Download whisper model if missing
MODELS_DIR="$(cd "$(dirname "$0")" && pwd)/models"
mkdir -p "$MODELS_DIR"

WHISPER_MODEL="${WHISPER_MODEL:-medium}"
MODEL_FILE="$MODELS_DIR/ggml-${WHISPER_MODEL}.bin"

if [ ! -f "$MODEL_FILE" ]; then
    echo "Downloading ggml-${WHISPER_MODEL}.bin model..."
    curl -L --progress-bar \
        "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-${WHISPER_MODEL}.bin" \
        -o "$MODEL_FILE"
    echo "✓ Model downloaded to $MODEL_FILE"
else
    echo "✓ Whisper model already exists: $MODEL_FILE"
fi
echo ""

# Install Python dependencies
echo "Installing dependencies..."
uv sync
echo "✓ Dependencies installed"
echo ""

# Create necessary directories
mkdir -p cache/audio cache/transcripts cache/analysis cache/metadata output
echo "✓ Directory structure created"
echo ""

# Check for API key
if [ -z "$OPENAI_API_KEY" ]; then
    echo "⚠ Warning: OPENAI_API_KEY not set"
    echo "Export it with: export OPENAI_API_KEY='sk-...'"
    echo ""
else
    echo "✓ OPENAI_API_KEY found"
    echo ""
fi

echo "========================================"
echo "Setup Complete!"
echo "========================================"
echo ""
echo "Next steps:"
echo "1. Edit config.py and set SOURCE_DIR to your footage location"
echo "2. Export OPENAI_API_KEY if not already set"
echo "3. Run: uv run python ingest_footage.py"
echo ""



