#!/usr/bin/env python3
"""
Logical Man Paper Edit Pipeline
Main ingestion script that processes raw footage into searchable metadata
"""

import argparse
import base64
import hashlib
import json
import logging
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from tqdm import tqdm

from openai import OpenAI

import config


class NoAudioStreamError(RuntimeError):
    """Raised when a video has no detectable audio stream."""


class AudioExtractionError(RuntimeError):
    """Raised when ffmpeg fails to extract audio."""

# ================= LOGGING SETUP =================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(config.LOG_FILE),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

def parse_args():
    """Parse CLI arguments for toy runs and inventory-only mode."""
    parser = argparse.ArgumentParser(description="Ingest and analyze Logical Man footage.")
    parser.add_argument(
        "--max-files",
        type=int,
        default=config.DEFAULT_MAX_FILES,
        help="Limit the number of videos to process (0 = process all). "
             "Defaults to the MAX_FILES env var/config.DEFAULT_MAX_FILES."
    )
    parser.add_argument(
        "--inventory-only",
        action="store_true",
        help="Only refresh the metadata inventory without running transcription/analysis."
    )
    parser.add_argument(
        "--refresh-inventory",
        action="store_true",
        help="Force rebuilding the footage inventory even if a cached CSV exists."
    )
    parser.add_argument(
        "--transcripts-only",
        action="store_true",
        help="Extract audio + Whisper transcripts but skip GPT analysis."
    )
    parser.add_argument(
        "--whisper-model",
        type=str,
        default=None,
        help="Override the Whisper model name (default from config)."
    )
    parser.add_argument(
        "--include-hector",
        action="store_true",
        help="Process folders listed in config.HECTOR_FOLDER_NAMES instead of skipping them."
    )
    parser.add_argument(
        "--reanalyze",
        action="store_true",
        help="Re-run LLM analysis on all files (uses cached transcripts, regenerates analysis)."
    )
    parser.add_argument(
        "--retranscribe",
        action="store_true",
        help="Re-run transcription AND analysis from scratch (re-extracts audio too)."
    )
    parser.add_argument(
        "--source-dir",
        type=str,
        default=None,
        help="Override SOURCE_DIR from config. Useful for processing audio files from a different directory."
    )
    parser.add_argument(
        "--files",
        nargs="+",
        type=str,
        default=None,
        help="Process only these specific files (by filename, not full path). "
             "Matched against files found in SOURCE_DIR. Example: --files 'mike he stole her audio.MP3' '160323_0107.MP3'"
    )
    return parser.parse_args()

# ================= INITIALIZATION =================
def initialize_services(analysis_enabled: bool, skip_whisper_check: bool = False):
    """Validate whisper.cpp setup and optionally initialize OpenAI client."""
    client = None

    if analysis_enabled:
        if not config.OPENAI_API_KEY:
            logger.error("OPENAI_API_KEY not set. Export it as an environment variable or add to .env.")
            raise ValueError("Missing OPENAI_API_KEY")
        client = OpenAI(api_key=config.OPENAI_API_KEY)

    if not skip_whisper_check:
        if not shutil.which(config.WHISPER_CPP_BIN):
            raise FileNotFoundError(
                f"whisper-cli not found at '{config.WHISPER_CPP_BIN}'. "
                "Install with: brew install whisper-cpp"
            )

        if not config.WHISPER_MODEL_PATH.exists():
            raise FileNotFoundError(
                f"Whisper model not found at '{config.WHISPER_MODEL_PATH}'. "
                "Download with: ./setup.sh"
            )

        logger.info(f"Using whisper.cpp: {shutil.which(config.WHISPER_CPP_BIN)}")
        logger.info(f"Whisper model: {config.WHISPER_MODEL_PATH}")

    return client

# ================= CACHE MIGRATION =================
def migrate_cache_files(video_files: list[Path]) -> int:
    """Rename old flat cache files ({stem}.ext) to new format ({stem}_{hash8}.ext).

    This preserves existing transcripts/audio/analysis so they don't need to
    be regenerated after the cache_id change. Returns number of files migrated.
    """
    migrated = 0
    for video_path in video_files:
        old_stem = video_path.stem
        new_stem = cache_id(video_path)
        if old_stem == new_stem:
            continue
        for cache_dir, ext in [
            (config.AUDIO_CACHE, ".wav"),
            (config.TRANSCRIPT_CACHE, ".json"),
            (config.ANALYSIS_CACHE, ".json"),
        ]:
            old_path = cache_dir / f"{old_stem}{ext}"
            new_path = cache_dir / f"{new_stem}{ext}"
            if old_path.exists() and not new_path.exists():
                old_path.rename(new_path)
                migrated += 1
    return migrated


# ================= AUDIO EXTRACTION =================
def is_audio_file(file_path: Path) -> bool:
    """Return True if the file is a native audio format (not video)."""
    return file_path.suffix.lower() in {ext.lower() for ext in config.AUDIO_EXTENSIONS}


def extract_audio(video_path: Path, audio_path: Path) -> None:
    """
    Extract/convert to 16kHz mono WAV for Whisper processing.
    Works with both video files (extracts audio track) and audio files (converts format).
    """
    if audio_path.exists() and config.SKIP_EXISTING:
        return

    if not is_audio_file(video_path) and not has_audio_stream(video_path):
        raise NoAudioStreamError("No audio stream detected")

    # For audio files, don't use -map 0:a:0 (some formats don't label streams)
    if is_audio_file(video_path):
        cmd = [
            'ffmpeg', '-y', '-v', 'error', '-i', str(video_path),
            '-ar', '16000', '-ac', '1',
            str(audio_path)
        ]
    else:
        cmd = [
            'ffmpeg', '-y', '-v', 'error', '-i', str(video_path),
            '-ar', '16000', '-ac', '1', '-map', '0:a:0',
            str(audio_path)
        ]

    try:
        subprocess.run(cmd, check=True, capture_output=True)
    except subprocess.CalledProcessError as e:
        raise AudioExtractionError(str(e)) from e

# ================= TRANSCRIPTION =================
def transcribe_audio(audio_path: Path, transcript_path: Path) -> dict:
    """
    Transcribe audio using whisper.cpp CLI.
    Returns dict with language, full_text, and segments.
    """
    if transcript_path.exists() and config.SKIP_EXISTING:
        with open(transcript_path, 'r', encoding='utf-8') as f:
            return json.load(f)

    logger.info(f"Transcribing: {audio_path.name}")

    with tempfile.TemporaryDirectory() as tmp_dir:
        output_stem = Path(tmp_dir) / "whisper_out"

        cmd = [
            config.WHISPER_CPP_BIN,
            '-m', str(config.WHISPER_MODEL_PATH),
            '-f', str(audio_path),
            '--output-json',
            '--output-file', str(output_stem),
            '-l', 'auto',
            '--beam-size', '5',
        ]

        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as e:
            logger.error(f"whisper-cli failed for {audio_path.name}: {e.stderr}")
            raise

        whisper_json_path = Path(f"{output_stem}.json")
        with open(whisper_json_path, 'r', encoding='utf-8') as f:
            whisper_data = json.load(f)

    # Convert whisper.cpp JSON to our internal format
    language = whisper_data.get("result", {}).get("language", "unknown")
    transcription = whisper_data.get("transcription", [])

    full_text = ""
    seg_list = []

    for seg in transcription:
        offsets = seg.get("offsets", {})
        start_sec = offsets.get("from", 0) / 1000.0
        end_sec = offsets.get("to", 0) / 1000.0
        text = seg.get("text", "").strip()

        start_time = str(timedelta(seconds=int(start_sec)))
        full_text += f"[{start_time}] {text}\n"
        seg_list.append({
            "start": start_sec,
            "end": end_sec,
            "text": text
        })

    duration = seg_list[-1]["end"] if seg_list else 0.0

    result = {
        "language": language,
        "language_probability": 0.0,  # whisper.cpp does not report this
        "duration": duration,
        "full_text": full_text,
        "segments": seg_list
    }

    # Cache the transcript
    with open(transcript_path, 'w', encoding='utf-8') as f:
        json.dump(result, f, indent=2)

    return result

# ================= AI ANALYSIS =================
def _call_llm(client: OpenAI, transcript_text: str, filename: str, relative_path: str = "",
              chunk_label: str = "", video_path: Path | None = None) -> dict | None:
    """Send a single transcript (or chunk) to the LLM. Returns parsed JSON or None.
    If video_path is provided, extracts frames and includes them for visual context.
    """
    label = f"{filename} {chunk_label}".strip()

    # Build section-aware prompt
    section_id, section_brief = config.get_section_context(relative_path or filename)
    section_block = ""
    if section_brief:
        section_block = (
            f"\n\n═══ EDITORIAL CONTEXT FOR THIS CLIP ═══\n"
            f"Film section: {section_id}\n"
            f"{section_brief}\n"
            f"═══════════════════════════════════════\n\n"
            f"Use this editorial context to inform your selects. GOLD selects should be moments "
            f"that serve THIS section's narrative needs. The 'why' field should reference how "
            f"the moment fits the section's editorial focus."
        )

    # Extract frames for visual context (video files only, first chunk only)
    frame_paths = []
    if video_path and not chunk_label:
        frame_paths = _extract_vision_frames(video_path, n_frames=3)
    elif video_path and chunk_label:
        pass  # Only send frames with the first chunk to save tokens

    try:
        if frame_paths:
            # Multimodal message: text + images
            image_content = []
            for fp in frame_paths:
                with open(fp, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("utf-8")
                image_content.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "low"}
                })

            user_content = [
                {"type": "text", "text": (
                    f"File path: {relative_path or filename}{section_block}\n\n"
                    f"Here are frames from the video for visual context (use these to identify characters, "
                    f"settings, and visual details — but base your quotes and selects on the TRANSCRIPT below):\n"
                )},
                *image_content,
                {"type": "text", "text": f"\nTRANSCRIPT:\n{transcript_text}"},
            ]
            logger.info(f"Analyzing with {config.AI_MODEL} + vision: {label} [section={section_id}] ({len(frame_paths)} frames)")
        else:
            user_content = f"File path: {relative_path or filename}{section_block}\n\nTRANSCRIPT:\n{transcript_text}"
            logger.info(f"Analyzing with {config.AI_MODEL}: {label} [section={section_id}]")

        response = client.chat.completions.create(
            model=config.AI_MODEL,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": config.SYSTEM_PROMPT},
                {"role": "user", "content": user_content}
            ],
            temperature=0.3,
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        logger.error(f"Error analyzing {label}: {e}")
        return None
    finally:
        # Clean up temp frames
        for fp in frame_paths:
            fp.unlink(missing_ok=True)
        if frame_paths:
            frame_paths[0].parent.rmdir()


def _is_thin_transcript(transcript_text: str, language: str = "en") -> bool:
    """Check if transcript is too thin to be usable (needs pure vision fallback).
    Wrong-language clips with substantial text still go through normal path
    (transcript + vision frames) since the transcript content is usually real
    even when Whisper misidentifies the language.
    Also catches Whisper hallucinations where the same line repeats endlessly.
    """
    text = transcript_text.strip()
    if not text:
        return True
    word_count = len(text.split())
    if word_count < config.THIN_TRANSCRIPT_THRESHOLD:
        return True
    # Wrong language with very few words = Whisper hallucination, use pure vision
    if language not in config.EXPECTED_LANGUAGES and word_count < 50:
        return True
    # Repetition detection: if >60% of lines are identical, it's a Whisper hallucination
    # (e.g. "St. John's Church, 1860 N. St, Mesa, AZ 85201" repeated 50 times)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if len(lines) >= 5:
        # Strip timestamps like [0:01:30] before comparing
        import re
        stripped = [re.sub(r'^\[[\d:]+\]\s*', '', l) for l in lines]
        from collections import Counter
        most_common_count = Counter(stripped).most_common(1)[0][1]
        if most_common_count / len(stripped) > 0.6:
            return True
    return False


def _extract_vision_frames(video_path: Path, n_frames: int = 4) -> list[Path]:
    """Extract evenly-spaced frames from a video for vision analysis."""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=10)
        duration = float(result.stdout.strip())
    except Exception:
        return []

    if duration <= 0:
        return []

    start = duration * 0.05
    end = duration * 0.95
    interval = (end - start) / max(n_frames - 1, 1)
    timestamps = [start + i * interval for i in range(n_frames)]

    tmpdir = tempfile.mkdtemp(prefix="vision_frames_")
    frame_paths = []

    for i, ts in enumerate(timestamps):
        h = int(ts // 3600)
        m = int((ts % 3600) // 60)
        s = ts % 60
        tc = f"{h:02d}:{m:02d}:{s:06.3f}"
        out_path = Path(tmpdir) / f"frame_{i:02d}.jpg"
        cmd = [
            "ffmpeg", "-y", "-ss", tc,
            "-i", str(video_path),
            "-frames:v", "1", "-q:v", "3",
            "-vf", "scale=768:-1",
            str(out_path),
        ]
        try:
            subprocess.run(cmd, capture_output=True, check=True, timeout=15)
            if out_path.exists() and out_path.stat().st_size > 0:
                frame_paths.append(out_path)
        except Exception:
            pass

    return frame_paths


def _call_llm_vision(client: OpenAI, video_path: Path, filename: str, relative_path: str = "") -> dict | None:
    """Analyze a clip using vision (frames) instead of transcript. For clips with no usable audio."""
    frame_paths = _extract_vision_frames(video_path)
    if not frame_paths:
        logger.warning(f"Could not extract frames from {filename}")
        return None

    # Build section-aware context
    section_id, section_brief = config.get_section_context(relative_path or filename)
    section_block = ""
    if section_brief:
        section_block = (
            f"\n\n═══ EDITORIAL CONTEXT FOR THIS CLIP ═══\n"
            f"Film section: {section_id}\n"
            f"{section_brief}\n"
            f"═══════════════════════════════════════\n\n"
            f"Use this context to inform your description, but DO NOT fabricate dialogue."
        )

    # Encode frames as base64
    image_content = []
    for fp in frame_paths:
        with open(fp, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("utf-8")
        image_content.append({
            "type": "image_url",
            "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "low"}
        })

    user_content = [
        {"type": "text", "text": f"File path: {relative_path or filename}{section_block}\n\nThis clip has NO USABLE AUDIO. Analyze the visual content from these {len(frame_paths)} frames:"},
        *image_content,
    ]

    try:
        logger.info(f"Vision analysis with {config.AI_VISION_MODEL}: {filename} [section={section_id}] ({len(frame_paths)} frames)")
        response = client.chat.completions.create(
            model=config.AI_VISION_MODEL,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": config.VISION_SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            temperature=0.3,
        )
        result = json.loads(response.choices[0].message.content)
        result["vision_analysis"] = True
        return result
    except Exception as e:
        logger.error(f"Vision analysis error for {filename}: {e}")
        return None
    finally:
        # Clean up temp frames
        for fp in frame_paths:
            fp.unlink(missing_ok=True)
        if frame_paths:
            frame_paths[0].parent.rmdir()


def _split_transcript(text: str, max_len: int, overlap: int = 2000) -> list[str]:
    """Split transcript into overlapping chunks at line boundaries."""
    if len(text) <= max_len:
        return [text]

    chunks = []
    start = 0
    while start < len(text):
        end = start + max_len
        if end >= len(text):
            chunks.append(text[start:])
            break
        # Find a newline near the boundary to split cleanly
        split_at = text.rfind('\n', start + max_len - 5000, end)
        if split_at <= start:
            split_at = end
        chunks.append(text[start:split_at])
        start = split_at - overlap  # overlap so selects near boundaries aren't lost
    return chunks


def _merge_analyses(parts: list[dict]) -> dict:
    """Merge multiple chunk analyses into a single result."""
    if len(parts) == 1:
        return parts[0]

    # Pick summary from the first chunk (it has the opening context)
    merged = dict(parts[0])

    # Union selects, deduplicate by timecode+quote
    all_selects = []
    seen = set()
    for p in parts:
        for s in p.get("selects", []):
            key = (s.get("timecode", ""), s.get("quote", "")[:60])
            if key not in seen:
                seen.add(key)
                all_selects.append(s)
    all_selects.sort(key=lambda s: s.get("timecode", "00:00:00"))
    merged["selects"] = all_selects

    # Union themes
    all_themes = []
    seen_themes = set()
    for p in parts:
        for t in p.get("themes", []):
            if t not in seen_themes:
                seen_themes.add(t)
                all_themes.append(t)
    merged["themes"] = all_themes

    # Union characters
    all_chars = []
    seen_chars = set()
    for p in parts:
        for c in p.get("characters_heard", []):
            if c not in seen_chars:
                seen_chars.add(c)
                all_chars.append(c)
    merged["characters_heard"] = all_chars

    # Pick the highest content density
    density_order = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}
    best_density = max(parts, key=lambda p: density_order.get(p.get("content_density", "LOW"), 0))
    merged["content_density"] = best_density["content_density"]

    # Concatenate technical notes
    notes = [p.get("technical_note", "") for p in parts if p.get("technical_note")]
    merged["technical_note"] = " | ".join(dict.fromkeys(notes))  # dedupe while preserving order

    logger.info(f"Merged {len(parts)} chunks: {len(merged['selects'])} selects, {len(merged['themes'])} themes")
    return merged


def analyze_with_llm(client: OpenAI, transcript_text: str, filename: str, analysis_path: Path,
                     relative_path: str = "", video_path: Path | None = None, language: str = "en") -> dict:
    """
    Send transcript to LLM for structured metadata extraction.
    Long transcripts are split into chunks, analyzed separately, and merged.
    Falls back to vision analysis for video clips with thin/empty transcripts.
    Returns parsed JSON with summary, categories, selects, etc.
    """
    if analysis_path.exists() and config.SKIP_EXISTING:
        with open(analysis_path, 'r', encoding='utf-8') as f:
            return json.load(f)

    # Check if transcript is thin — fall back to vision for video files
    if _is_thin_transcript(transcript_text, language):
        is_video = video_path and video_path.suffix.lower() in {e.lower() for e in config.VIDEO_EXTENSIONS}
        if is_video:
            logger.info(f"Thin transcript for {filename} (lang={language}, words={len(transcript_text.split())}) — using vision fallback")
            analysis = _call_llm_vision(client, video_path, filename, relative_path)
            if analysis:
                section_id, _ = config.get_section_context(relative_path or filename)
                if section_id != "UNKNOWN":
                    analysis["section_id"] = section_id
                with open(analysis_path, 'w', encoding='utf-8') as f:
                    json.dump(analysis, f, indent=2)
                return analysis
            logger.warning(f"Vision fallback also failed for {filename}")
            return None
        else:
            logger.warning(f"Thin transcript for audio-only {filename} — skipping")
            return None

    chunks = _split_transcript(transcript_text, config.MAX_TRANSCRIPT_LENGTH)

    if len(chunks) > 1:
        logger.info(f"Long transcript for {filename}: splitting into {len(chunks)} chunks")

    parts = []
    for i, chunk in enumerate(chunks):
        chunk_label = f"(chunk {i+1}/{len(chunks)})" if len(chunks) > 1 else ""
        result = _call_llm(client, chunk, filename, relative_path, chunk_label, video_path=video_path)
        if result:
            parts.append(result)

    if not parts:
        logger.error(f"All chunks failed for {filename}")
        return None

    analysis = _merge_analyses(parts)

    # Stamp section ID from folder mapping
    section_id, _ = config.get_section_context(relative_path or filename)
    if section_id != "UNKNOWN":
        analysis["section_id"] = section_id

    # Cache the merged analysis
    with open(analysis_path, 'w', encoding='utf-8') as f:
        json.dump(analysis, f, indent=2)

    return analysis

# ================= FILE DISCOVERY =================
def discover_video_files(source_dir: Path) -> list[Path]:
    """
    Recursively find all media files (video + audio) in source directory.
    """
    logger.info(f"Scanning for media files in: {source_dir}")

    if not source_dir.exists():
        logger.error(f"Source directory does not exist: {source_dir}")
        return []

    if not source_dir.is_dir():
        logger.error(f"Source path is not a directory: {source_dir}")
        return []

    valid_extensions = {ext.lower() for ext in config.MEDIA_EXTENSIONS}

    def is_hidden(path: Path) -> bool:
        """Return True if any path component is hidden (dotfile)."""
        try:
            parts = path.relative_to(source_dir).parts
        except ValueError:
            parts = path.parts
        return any(part.startswith('.') for part in parts if part and part != os.path.sep)

    media_files = [
        path for path in source_dir.rglob("*")
        if path.is_file()
        and path.suffix.lower() in valid_extensions
        and not is_hidden(path)
    ]

    logger.info(f"Found {len(media_files)} media files")
    return sorted(media_files)

# ================= FILE FILTERS =================
def is_hector_clip(video_path: Path) -> bool:
    """Return True if the clip lives inside a Hector-specific folder."""
    path_lower = str(video_path).lower()
    for folder_name in getattr(config, "HECTOR_FOLDER_NAMES", []):
        if folder_name.lower() in path_lower:
            return True
    return False


def has_audio_stream(video_path: Path) -> bool:
    """Check whether the video contains at least one audio stream."""
    cmd = [
        'ffprobe', '-v', 'error',
        '-select_streams', 'a',
        '-show_entries', 'stream=index',
        '-of', 'csv=p=0',
        str(video_path)
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return bool(result.stdout.strip())
    except subprocess.CalledProcessError:
        return False

# ================= CACHE PATH HELPERS =================
def cache_id(video_path: Path) -> str:
    """Return a unique, human-readable cache stem: '{filestem}_{hash8}'.

    Uses an 8-char hash of the full resolved path so that files with the
    same name in different folders (e.g. 00005.MTS in 4 directories)
    each get their own cache entry.
    """
    path_hash = hashlib.md5(str(video_path.resolve()).encode('utf-8')).hexdigest()[:8]
    return f"{video_path.stem}_{path_hash}"


# ================= METADATA EXTRACTION =================
def metadata_cache_path(video_path: Path) -> Path:
    """Return the cache path for a video's metadata."""
    return config.METADATA_CACHE / f"{cache_id(video_path)}.json"


def load_metadata_cache(cache_path: Path, stat_info: os.stat_result | None) -> dict | None:
    """Load cached metadata if it matches the current file mtime/size."""
    try:
        with open(cache_path, 'r', encoding='utf-8') as f:
            payload = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    
    if not isinstance(payload, dict):
        return None
    
    if stat_info is None:
        return payload.get("metadata")
    
    if (
        payload.get("source_mtime") == stat_info.st_mtime
        and payload.get("source_size") == stat_info.st_size
    ):
        return payload.get("metadata")
    
    return None


def save_metadata_cache(cache_path: Path, metadata: dict, stat_info: os.stat_result | None) -> None:
    """Persist metadata + source stats for cache reuse."""
    if stat_info is None:
        return
    
    payload = {
        "metadata": metadata,
        "source_mtime": stat_info.st_mtime,
        "source_size": stat_info.st_size,
        "cached_at": current_timestamp()
    }
    
    try:
        with open(cache_path, 'w', encoding='utf-8') as f:
            json.dump(payload, f, indent=2)
    except OSError as exc:
        logger.debug(f"Failed to write metadata cache for {cache_path.name}: {exc}")


def get_file_metadata(video_path: Path, use_cache: bool = True) -> dict:
    """
    Extract basic metadata from video file using ffprobe.
    """
    cache_path = metadata_cache_path(video_path)
    try:
        stat_info = video_path.stat()
    except OSError:
        stat_info = None
    
    if use_cache and cache_path.exists():
        cached_metadata = load_metadata_cache(cache_path, stat_info)
        if cached_metadata:
            return cached_metadata
    
    cmd = [
        'ffprobe', '-v', 'error',
        '-show_entries', 'format=duration,size:format_tags=creation_time',
        '-of', 'json',
        str(video_path)
    ]
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        data = json.loads(result.stdout)
        
        duration = float(data.get('format', {}).get('duration', 0))
        size_bytes = int(data.get('format', {}).get('size', 0))
        creation_time = data.get('format', {}).get('tags', {}).get('creation_time', '')
        
        metadata = {
            'duration': duration,
            'duration_formatted': str(timedelta(seconds=int(duration))),
            'size_mb': round(size_bytes / (1024 * 1024), 2),
            'creation_time': creation_time
        }
        
        if use_cache:
            save_metadata_cache(cache_path, metadata, stat_info)
        
        return metadata
    except Exception as e:
        logger.warning(f"Could not extract metadata from {video_path.name}: {e}")
        return {}

# ================= METADATA INVENTORY =================
def current_timestamp() -> str:
    """Return Eastern Time timestamp in ISO format."""
    try:
        from zoneinfo import ZoneInfo
        eastern = ZoneInfo("America/New_York")
        return datetime.now(eastern).isoformat()
    except Exception:
        return datetime.now().isoformat()


def safe_relative_path(file_path: Path, source_dir: Path) -> str:
    """Safely compute the path relative to the source directory."""
    try:
        return str(file_path.relative_to(source_dir))
    except ValueError:
        return str(file_path)


INVENTORY_COLUMNS = [
    "File Name",
    "Relative Path",
    "Full Path",
    "Parent Folder",
    "Extension",
    "Size (MB)",
    "Duration",
    "Creation Time",
    "Manual Date",
    "Modified Time",
    "Setting(s)",
    "Camera",
    "Lens / Notes",
    "Audio Cache",
    "Transcript Cache",
    "Analysis Cache",
    "Status",
    "Last Processed",
    "Summary",
    "Content Density",
    "Category",
    "Characters Heard",
    "Themes",
    "Hector State",
    "Language",
    "Language Mix",
    "Technical Note",
    "Selects",
    "Suggested Filename",
    "Processing Notes",
]


def inventory_path_for_source(source_dir: Path) -> Path:
    """Return a source-dir-specific inventory CSV path.

    e.g. source_dir ending in 'videos' → footage_inventory_videos.csv
         source_dir ending in 'audio recordings' → footage_inventory_audio_recordings.csv
    """
    slug = source_dir.name.lower().replace(" ", "_").replace("-", "_")
    if not slug or slug == ".":
        slug = "default"
    return config.OUTPUT_DIR / f"footage_inventory_{slug}.csv"


def _backup_inventory(csv_path: Path) -> None:
    """Copy existing inventory to inventory_versions/ with a timestamp."""
    if not csv_path.exists():
        return
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = config.INVENTORY_VERSIONS_DIR / f"{csv_path.stem}_{ts}.csv"
    import shutil as _shutil
    _shutil.copy2(csv_path, backup)
    logger.info(f"Backed up inventory → {backup.name}")


def write_inventory(inventory_df: pd.DataFrame, csv_path: Path | None = None) -> None:
    """Persist the inventory dataframe to disk with consistent columns.

    Backs up the previous version before overwriting.
    """
    if inventory_df is None:
        return
    target = csv_path or config.INVENTORY_CSV
    _backup_inventory(target)
    df = normalize_inventory_frame(inventory_df)
    df.to_csv(target, index=False)


def build_inventory_rows(video_files: list[Path], source_dir: Path, desc: str) -> pd.DataFrame:
    """Generate inventory rows for the provided files."""
    rows = []
    for video_path in tqdm(video_files, desc=desc):
        metadata = get_file_metadata(video_path) or {}
        try:
            stat_info = video_path.stat()
            modified_time = datetime.fromtimestamp(stat_info.st_mtime).isoformat()
            size_mb_fallback = round(stat_info.st_size / (1024 * 1024), 2)
        except OSError:
            modified_time = ""
            size_mb_fallback = ""
        
        size_mb = metadata.get('size_mb')
        if size_mb in (None, '', 0):
            size_mb = size_mb_fallback
        
        rows.append({
            "File Name": video_path.name,
            "Relative Path": safe_relative_path(video_path, source_dir),
            "Full Path": str(video_path.resolve()),
            "Parent Folder": safe_relative_path(video_path.parent, source_dir),
            "Extension": video_path.suffix.lower(),
            "Size (MB)": size_mb,
            "Duration": metadata.get('duration_formatted', ''),
            "Creation Time": metadata.get('creation_time', ''),
            "Manual Date": "",
            "Modified Time": modified_time,
            "Setting(s)": "",
            "Camera": "",
            "Lens / Notes": "",
            "Audio Cache": str(config.AUDIO_CACHE / f"{cache_id(video_path)}.wav"),
            "Transcript Cache": str(config.TRANSCRIPT_CACHE / f"{cache_id(video_path)}.json"),
            "Analysis Cache": str(config.ANALYSIS_CACHE / f"{cache_id(video_path)}.json"),
            "Status": "pending",
            "Last Processed": "",
            "Summary": "",
            "Content Density": "",
            "Category": "",
            "Characters Heard": "",
            "Themes": "",
            "Hector State": "",
            "Language": "",
            "Language Mix": "",
            "Technical Note": "",
            "Selects": "",
            "Suggested Filename": "",
            "Processing Notes": "",
        })
    
    inventory_df = pd.DataFrame(rows, columns=INVENTORY_COLUMNS)
    if "Full Path" in inventory_df.columns:
        inventory_df.set_index("Full Path", inplace=True, drop=False)
    return inventory_df


def build_metadata_inventory(video_files: list[Path], source_dir: Path) -> pd.DataFrame:
    """Fully rebuild the inventory CSV."""
    inventory_df = build_inventory_rows(video_files, source_dir, desc="Building inventory")
    write_inventory(inventory_df)
    logger.info(f"Metadata inventory saved: {config.INVENTORY_CSV}")
    return inventory_df


def load_inventory_dataframe() -> pd.DataFrame | None:
    """Load inventory CSV if it exists."""
    if not config.INVENTORY_CSV.exists():
        return None
    df = pd.read_csv(config.INVENTORY_CSV)
    if "Full Path" in df.columns:
        df.set_index("Full Path", inplace=True, drop=False)
    return normalize_inventory_frame(df)


def normalize_inventory_frame(df: pd.DataFrame | None) -> pd.DataFrame:
    """Ensure inventory dataframe contains all expected columns as strings."""
    if df is None:
        df = pd.DataFrame(columns=INVENTORY_COLUMNS)
    df = df.copy()
    for column in INVENTORY_COLUMNS:
        if column not in df.columns:
            df[column] = ""
        df[column] = df[column].astype(str, errors='ignore')
    return df[INVENTORY_COLUMNS]


def merge_inventory(existing_df: pd.DataFrame | None, new_rows: pd.DataFrame) -> pd.DataFrame:
    """Merge new inventory rows into the existing dataframe."""
    existing_df = normalize_inventory_frame(existing_df)
    new_rows = normalize_inventory_frame(new_rows)
    if existing_df.empty:
        return new_rows
    combined = pd.concat([existing_df, new_rows])
    combined = combined[~combined.index.duplicated(keep='last')]
    return combined


def update_inventory_entry(inventory_df: pd.DataFrame, video_path: Path, updates: dict):
    """Update a single row in the inventory and persist it."""
    if inventory_df is None or inventory_df.empty:
        return
    
    file_key = str(video_path.resolve())
    if file_key not in inventory_df.index:
        return
    
    for column, value in updates.items():
        if column not in inventory_df.columns:
            continue
        inventory_df.at[file_key, column] = value
    
    write_inventory(inventory_df)

# ================= MAIN PIPELINE =================
def process_file(
    video_path: Path,
    client: OpenAI | None,
    source_dir: Path | None = None,
    analysis_enabled: bool = True,
    force_reanalyze: bool = False,
    force_retranscribe: bool = False,
) -> tuple[dict | None, str, str]:
    """
    Process a single video file through the complete pipeline.
    Returns a data row for the CSV.
    """
    filename = video_path.name
    cid = cache_id(video_path)
    rel_path = safe_relative_path(video_path, source_dir) if source_dir else filename

    logger.info(f"Processing: {rel_path}")

    # Define cache paths (use cache_id to avoid collisions across folders)
    audio_path = config.AUDIO_CACHE / f"{cid}.wav"
    transcript_path = config.TRANSCRIPT_CACHE / f"{cid}.json"
    analysis_path = config.ANALYSIS_CACHE / f"{cid}.json"

    # Clear caches as needed for re-runs
    if force_retranscribe:
        for p in [audio_path, transcript_path, analysis_path]:
            p.unlink(missing_ok=True)
    elif force_reanalyze:
        analysis_path.unlink(missing_ok=True)

    is_video = video_path.suffix.lower() in {e.lower() for e in config.VIDEO_EXTENSIONS}

    # Step 1: Extract audio
    no_audio = False
    try:
        extract_audio(video_path, audio_path)
    except NoAudioStreamError as exc:
        if is_video and analysis_enabled:
            logger.info(f"No audio stream in {filename} — will use vision analysis")
            no_audio = True
        else:
            logger.warning(f"Skipping {filename} - {exc}")
            return None, "no_audio", str(exc)
    except AudioExtractionError as exc:
        logger.warning(f"Failed audio extraction for {filename}: {exc}")
        return None, "audio_error", f"Audio extraction failed: {exc}"

    # Step 2: Transcribe (skip if no audio stream)
    transcript_data = {'full_text': '', 'language': 'unknown', 'segments': [], 'duration': 0.0}
    if not no_audio:
        transcript_data = transcribe_audio(audio_path, transcript_path)

    transcript_language = transcript_data.get('language', 'en')

    if not transcript_data['full_text'].strip() and not is_video:
        logger.warning(f"Skipping {filename} - empty transcript (audio-only)")
        return None, "empty_transcript", "Transcript contained no speech"

    # Step 3: AI Analysis (optional)
    # For video files with thin/empty transcripts, analyze_with_llm will use vision fallback
    analysis = {}
    if analysis_enabled:
        analysis = analyze_with_llm(
            client,
            transcript_data['full_text'],
            filename,
            analysis_path,
            relative_path=rel_path,
            video_path=video_path,
            language=transcript_language,
        )
        
        if not analysis:
            logger.warning(f"Skipping {filename} - analysis failed")
            return None, "analysis_error", "LLM analysis failed"
    
    # Step 4: Get file metadata
    metadata = get_file_metadata(video_path)
    
    # Step 5: Compile data row
    row = {
        "File Name": filename,
        "Path": str(video_path),
        "Duration": metadata.get('duration_formatted', ''),
        "Size (MB)": metadata.get('size_mb', ''),
        "Creation Time": metadata.get('creation_time', ''),
        "Summary": analysis.get('summary', ''),
        "Content Density": analysis.get('content_density', ''),
        "Category": analysis.get('category', 'UNKNOWN'),
        "Characters Heard": ", ".join(analysis.get('characters_heard', [])),
        "Themes": ", ".join(analysis.get('themes', [])),
        "Hector State": analysis.get('hector_state', 'N_A'),
        "Language": transcript_data.get('language', 'unknown'),
        "Language Mix": analysis.get('language_mix', ''),
        "Technical Note": analysis.get('technical_note', ''),
        "Selects": json.dumps(analysis.get('selects', [])),
        "Suggested Filename": analysis.get('suggested_filename') or "",
    }
    
    final_status = "processed" if analysis_enabled else "transcribed"
    return row, final_status, ""

def main():
    """
    Main entry point for the pipeline.
    """
    args = parse_args()
    
    logger.info("=" * 60)
    logger.info("LOGICAL MAN PAPER EDIT PIPELINE")
    logger.info("=" * 60)
    source_dir_str = args.source_dir or config.SOURCE_DIR
    logger.info(f"Using source directory: {source_dir_str}")

    source_dir = Path(source_dir_str)

    # Use source-dir-aware inventory path (so audio and video don't collide)
    if args.source_dir:
        config.INVENTORY_CSV = inventory_path_for_source(source_dir)
    logger.info(f"Inventory CSV: {config.INVENTORY_CSV}")

    video_files = discover_video_files(source_dir)

    # Filter to specific files if --files is provided
    if args.files:
        target_names = {name.lower() for name in args.files}
        video_files = [f for f in video_files if f.name.lower() in target_names]
        logger.info(f"--files filter: {len(video_files)} files matched out of {len(target_names)} requested")

    if not video_files:
        logger.error("No media files found. Check SOURCE_DIR in config.py")
        return

    # Migrate old flat cache names → new {stem}_{hash8} format
    migrated = migrate_cache_files(video_files)
    if migrated:
        logger.info(f"Migrated {migrated} cache files to new naming scheme.")

    inventory_df = None
    if config.INVENTORY_CSV.exists() and not args.refresh_inventory:
        inventory_df = load_inventory_dataframe()
        if inventory_df is not None:
            missing_files = [
                vf for vf in video_files
                if str(vf.resolve()) not in inventory_df.index
            ]
            if missing_files:
                logger.info(f"Inventory missing {len(missing_files)} files. Updating entries.")
                new_rows = build_inventory_rows(missing_files, source_dir, desc="Updating inventory")
                inventory_df = merge_inventory(inventory_df, new_rows)
                write_inventory(inventory_df)
                logger.info("Inventory updated with new files.")
            else:
                logger.info("Loaded existing inventory (use --refresh-inventory to rebuild).")
        else:
            logger.info("Inventory file unreadable. Rebuilding.")
            inventory_df = build_metadata_inventory(video_files, source_dir)
    else:
        inventory_df = build_metadata_inventory(video_files, source_dir)
    
    if args.inventory_only:
        logger.info("Inventory-only mode. Skipping transcription/analysis.")
        return
    
    # Override whisper model path if --whisper-model provided
    if args.whisper_model:
        config.WHISPER_MODEL_PATH = config.WHISPER_MODELS_DIR / f"ggml-{args.whisper_model}.bin"

    # Filter files (skip Hector folders unless opted in, and skip already processed/transcribed)
    hector_disabled = not args.include_hector

    # Determine which statuses count as "done" based on flags
    if args.retranscribe:
        # Redo everything — nothing counts as done
        completed_statuses = set()
        logger.info("--retranscribe: will redo transcription + analysis for all files.")
    elif args.reanalyze:
        # Only skip files that have no transcript yet; re-do analysis on transcribed/processed
        completed_statuses = {"no_audio", "empty_transcript"}
        logger.info("--reanalyze: will re-run LLM analysis on all transcribed files.")
    else:
        completed_statuses = {"processed", "transcribed", "no_audio", "empty_transcript"}

    files_to_process = []
    skipped_hector = 0
    already_done = 0

    for video_path in video_files:
        file_key = str(video_path.resolve())

        if hector_disabled and is_hector_clip(video_path):
            skipped_hector += 1
            update_inventory_entry(
                inventory_df,
                video_path,
                {
                    "Status": "skipped_hector",
                    "Processing Notes": "Skipped due to Hector folder filter"
                }
            )
            continue

        status_value = ""
        if inventory_df is not None and file_key in inventory_df.index:
            status_value = str(inventory_df.at[file_key, "Status"]).lower()

        if status_value in completed_statuses:
            already_done += 1
            continue

        files_to_process.append(video_path)

    logger.info(
        f"Processing queue prepared: {len(files_to_process)} pending "
        f"({already_done} already finished, {skipped_hector} Hector skips)."
    )

    if not files_to_process:
        logger.info("Nothing to process. Use --include-hector, --reanalyze, or --retranscribe if needed.")
        return
    
    max_files = args.max_files
    if max_files > 0:
        logger.info(f"Processing limited subset of {max_files} files (toy run)")
        files_to_process = files_to_process[:max_files]
    
    # Initialize services
    analysis_enabled = not args.transcripts_only
    try:
        client = initialize_services(analysis_enabled=analysis_enabled, skip_whisper_check=args.reanalyze)
    except Exception as e:
        logger.error(f"Initialization failed: {e}")
        return
    
    data_rows = []
    for video_path in tqdm(files_to_process, desc="Processing footage", total=len(files_to_process)):
        try:
            status_active = "processing"
            if not analysis_enabled:
                status_active = "processing_transcripts"
            update_inventory_entry(inventory_df, video_path, {"Status": status_active})
            
            row, result_status, note = process_file(
                video_path, client,
                source_dir=source_dir,
                analysis_enabled=analysis_enabled,
                force_reanalyze=args.reanalyze,
                force_retranscribe=args.retranscribe,
            )
            if row and analysis_enabled:
                data_rows.append(row)
            
            if row:
                update_payload = {
                    "Status": result_status,
                    "Last Processed": current_timestamp(),
                    "Language": row.get("Language", ""),
                    "Technical Note": row.get("Technical Note", "")
                }
                
                if analysis_enabled:
                    update_payload.update({
                        "Summary": row.get("Summary", ""),
                        "Content Density": row.get("Content Density", ""),
                        "Category": row.get("Category", ""),
                        "Characters Heard": row.get("Characters Heard", ""),
                        "Themes": row.get("Themes", ""),
                        "Hector State": row.get("Hector State", ""),
                        "Language Mix": row.get("Language Mix", ""),
                        "Selects": row.get("Selects", ""),
                        "Suggested Filename": row.get("Suggested Filename", ""),
                        "Processing Notes": "",
                    })
                else:
                    update_payload["Processing Notes"] = "Transcripts only run"
                
                update_inventory_entry(inventory_df, video_path, update_payload)
            else:
                update_inventory_entry(
                    inventory_df,
                    video_path,
                    {
                        "Status": result_status or "error",
                        "Processing Notes": note or "Processing returned no data"
                    }
                )
        except Exception as e:
            logger.error(f"Error processing {video_path.name}: {e}", exc_info=True)
            update_inventory_entry(
                inventory_df,
                video_path,
                {
                    "Status": "error",
                    "Processing Notes": f"Exception: {e}"
                }
            )
            continue
    
    # Export to CSV (only when analysis runs)
    if analysis_enabled:
        if data_rows:
            df = pd.DataFrame(data_rows)
            df.to_csv(config.MASTER_CSV, index=False)
            logger.info(f"✓ Master index saved: {config.MASTER_CSV}")
            logger.info(f"✓ Processed {len(data_rows)} files successfully")
        else:
            logger.error("No files were processed successfully")
    else:
        logger.info("Transcripts-only run complete (no master CSV generated).")
    
    logger.info("=" * 60)
    logger.info("PIPELINE COMPLETE")
    logger.info("=" * 60)

if __name__ == "__main__":
    main()
