# ALM Paper Edit Pipeline

Automated footage ingestion and metadata extraction for the "Logical Man" documentary. Uses Whisper for transcription (handles Spanglish) and GPT-4o for structured analysis.

## What It Does

1. **Crawls** your 4TB footage drive
2. **Extracts** audio from video files (FFmpeg)
3. **Transcribes** using Whisper large-v3 (best for mixed Spanish/English)
4. **Analyzes** transcripts with GPT-4o using the project's Context Bible
5. **Outputs** a searchable CSV with categories, vibes, quotes, and timecodes

## Requirements

- Python 3.10+
- [uv](https://github.com/astral-sh/uv) (package manager)
- FFmpeg
- OpenAI API key
- NVIDIA GPU recommended (CPU works but slower on Mac)

## Quick Start

```bash
# 1. Run setup
./setup.sh

# 2. Set your API key
export OPENAI_API_KEY="sk-..."

# 3. Edit config.py to set SOURCE_DIR to your footage location

# 4. Validate setup
uv run python test_setup.py

# 5. Run the pipeline
uv run python ingest_footage.py
```

## Files

| File | Purpose |
|------|---------|
| `ingest_footage.py` | Main pipeline - processes all footage |
| `config.py` | All settings: paths, API keys, Context Bible |
| `search.py` | Search the generated CSV for keywords |
| `analyze_results.py` | Generate statistics from processed footage |
| `export_premiere_markers.py` | Export key quotes as Premiere Pro markers |
| `test_setup.py` | Validate your setup before running |

## Configuration

Edit `config.py` to customize:

```python
# Your footage location
SOURCE_DIR = "/Volumes/YOUR_DRIVE/footage"

# AI model (gpt-4o recommended, gpt-4o-mini for cheaper)
AI_MODEL = "gpt-4o"

# Whisper model (large-v3 best for Spanglish)
WHISPER_MODEL = "large-v3"
```

## Usage

### Process Footage

```bash
uv run python ingest_footage.py
```

This creates `output/logical_man_master_index.csv` with:
- File name, path, duration, size
- Category (INTERVIEW_HECTOR, RITUAL, META_PROCESS, etc.)
- Emotional vibe (MANIC, BOREDOM, TENSE, etc.)
- Hector's state (LUCID, MANIC, ABSENT)
- Summary, topics, key quotes with timecodes

### Search Footage

```bash
# Search for clips mentioning "monkey"
uv run python search.py "monkey"

# List clips by category
uv run python search.py --categories

# List clips by vibe
uv run python search.py --vibes
```

### Analyze Results

```bash
uv run python analyze_results.py
```

Shows total duration, category breakdown, vibe distribution, top topics.

### Export Premiere Markers

```bash
uv run python export_premiere_markers.py
```

Creates `output/premiere_markers.csv` - import into Premiere Pro to add markers at key quote timecodes.

## Categories

| Category | Description |
|----------|-------------|
| `INTERVIEW_HECTOR` | Sit-down or direct interview with Hector |
| `INTERVIEW_MIKE` | Interview/call with Mike Pulcinella |
| `CANDID_HECTOR` | Unscripted Hector (rants, Facebook Live, dancing) |
| `RITUAL` | Santeria ceremonies, sacrifices, drums |
| `META_PROCESS` | Filmmakers discussing the project/travel/editing |
| `ARCHIVAL` | FFR clips, 1968 footage, old Pulcinella media |
| `B_ROLL_SCENIC` | Beautiful establishing shots |
| `B_ROLL_GRIMY` | Hector's house, Germantown apt, shed |
| `UNKNOWN` | Couldn't categorize |

## Caching

All intermediate files are cached:
- `cache/audio/` - Extracted WAV files
- `cache/transcripts/` - Whisper JSON output
- `cache/analysis/` - GPT-4o analysis JSON

Set `SKIP_EXISTING = False` in config.py to reprocess.

## Cost Estimate

- **Whisper**: Free (runs locally)
- **GPT-4o**: ~$0.01-0.05 per clip depending on transcript length
- For 500 clips: expect ~$10-25 in API costs

## Troubleshooting

**"No video files found"**
- Check SOURCE_DIR in config.py
- Ensure drive is mounted

**"OPENAI_API_KEY not set"**
- `export OPENAI_API_KEY="sk-..."`

**Whisper is slow**
- On Mac: Uses CPU, takes ~1-2x realtime
- With NVIDIA GPU: Much faster (0.1x realtime)

**Spanglish transcription issues**
- large-v3 is the best available; mid-sentence switching will be imperfect
- Focus on keyword searchability, not perfect transcripts
