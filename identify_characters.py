#!/usr/bin/env python3
"""
Character identification using Claude Haiku vision + single reference sheet.

Sends one labeled face reference sheet + clip frames to Claude Haiku to identify
who is visible in each clip. Updates analysis JSONs with `characters_visible` field.

Usage:
  uv run python identify_characters.py                    # batch all clips
  uv run python identify_characters.py --limit 50         # first 50
  uv run python identify_characters.py --folder "1022"    # clips from matching folders
  uv run python identify_characters.py --reprocess        # redo already-identified
  uv run python identify_characters.py --video-only       # skip audio-only files
  uv run python identify_characters.py --dry-run          # preview
"""

import argparse
import base64
import hashlib
import json
import logging
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import pandas as pd
from tqdm import tqdm

import config

try:
    import anthropic
except ImportError:
    print("Error: anthropic package not installed. Run: uv pip install anthropic")
    sys.exit(1)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler(config.OUTPUT_DIR / "identify_characters.log"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger(__name__)

MODEL = "claude-haiku-4-5-20251001"
FRAMES_PER_CLIP = 4
REFERENCE_SHEET = Path(__file__).parent / "faces" / "reference_sheet.jpg"

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mts", ".mxf", ".avi", ".mkv", ".m4v"}

SYSTEM_PROMPT = """You identify people in documentary footage by comparing clip frames against a labeled reference sheet of faces.

RULES:
1. Only identify someone if you can CLEARLY match them to a face in the reference sheet. Do NOT guess.
2. DON and TOM look similar — DON is stockier with a rounder face, TOM is thinner with a more angular face.
3. HECTOR changes appearance dramatically (bandana, no bandana, long beard, clean-shaven). Constants: slim build, arm/chest tattoos, beaded necklace.
4. STEVE (huge bald gym guy) and FREDDIE (smaller, gray beard, leather couch) are different people.
5. MIKE (goatee, glasses, mic/armchair) and GORDON (white hair, office/tie) are different people.
6. If someone is visible but doesn't match any reference face, say "UNKNOWN_PERSON".
7. For people heard on audio but not visible, list them in characters_heard_only.
8. "MIKE" or "UNKNOWN" in existing transcript analysis usually means DON or TOM.

Return JSON only — no other text:
{"characters_visible": ["NAME", ...], "characters_heard_only": ["NAME", ...], "confidence": "HIGH/MEDIUM/LOW", "notes": "brief description of who/where"}"""


def cache_id(video_path: Path) -> str:
    path_hash = hashlib.md5(str(video_path.resolve()).encode("utf-8")).hexdigest()[:8]
    return f"{video_path.stem}_{path_hash}"


def resolve_analysis_path(video_path: Path) -> Path:
    return config.ANALYSIS_CACHE / f"{cache_id(video_path)}.json"


def resolve_transcript_path(video_path: Path) -> Path:
    return config.TRANSCRIPT_CACHE / f"{cache_id(video_path)}.json"


def encode_image_b64(image_path: Path) -> str:
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def extract_frames(video_path: Path, n_frames: int = FRAMES_PER_CLIP) -> list[Path]:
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

    tmpdir = tempfile.mkdtemp(prefix="charid_")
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
            "-vf", "scale=640:-1",
            str(out_path),
        ]
        try:
            subprocess.run(cmd, capture_output=True, check=True, timeout=15)
            if out_path.exists() and out_path.stat().st_size > 0:
                frame_paths.append(out_path)
        except Exception:
            pass

    return frame_paths


def cleanup_frames(frame_paths: list[Path]):
    for fp in frame_paths:
        try:
            fp.unlink()
        except Exception:
            pass
    if frame_paths:
        try:
            frame_paths[0].parent.rmdir()
        except Exception:
            pass


def identify_with_vision(
    client: anthropic.Anthropic,
    video_path: Path,
    frame_paths: list[Path],
    existing_analysis: dict,
    transcript_text: str,
    ref_sheet_b64: str,
) -> dict:
    """Send reference sheet + clip frames to Claude for character ID."""

    content = []

    # Reference sheet (single image, ~1500 tokens)
    content.append({
        "type": "text",
        "text": "REFERENCE SHEET — labeled faces of all known characters:",
    })
    content.append({
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": "image/jpeg",
            "data": ref_sheet_b64,
        },
    })

    # Clip context
    chars_heard = existing_analysis.get("characters_heard", [])
    content.append({
        "type": "text",
        "text": (
            f"\nCLIP TO IDENTIFY:\n"
            f"Filename: {video_path.name}\n"
            f"Folder: {video_path.parent.name}\n"
            f"Category: {existing_analysis.get('category', '?')}\n"
            f"Summary: {str(existing_analysis.get('summary', ''))[:200]}\n"
            f"Characters heard (transcript, may be wrong): {chars_heard}\n"
            f"\nTranscript excerpt:\n{transcript_text[:1000] if transcript_text else '(none)'}\n"
            f"\nFrames from this clip:"
        ),
    })

    # Clip frames
    for fp in frame_paths:
        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/jpeg",
                "data": encode_image_b64(fp),
            },
        })

    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=250,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": content}],
        )
        text = response.content[0].text
        if "{" in text:
            json_str = text[text.index("{"):text.rindex("}") + 1]
            return json.loads(json_str)
        logger.warning(f"No JSON for {video_path.name}: {text[:100]}")
        return {}
    except Exception as e:
        logger.error(f"API error for {video_path.name}: {e}")
        return {}


def identify_transcript_only(
    client: anthropic.Anthropic,
    video_path: Path,
    existing_analysis: dict,
    transcript_text: str,
) -> dict:
    """For audio-only files, identify speakers from transcript."""

    prompt = (
        f"Identify who is speaking in this documentary audio clip.\n\n"
        f"Known characters: DON (=DJ), TOM, HECTOR, MIKE (Pulcinella), FREDDIE, STEVE, "
        f"GORDON, JOE, MARIA, NALI, WOLF, DUKE, WILL, INES, LUNA, RUBY, OSCAR, "
        f"ACHILEA, NICO, TAL, JOHN, NICK, JUDGE\n\n"
        f"Filename: {video_path.name}\n"
        f"Folder: {video_path.parent.name}\n"
        f"Category: {existing_analysis.get('category', '?')}\n"
        f"Summary: {str(existing_analysis.get('summary', ''))[:300]}\n"
        f"Current characters_heard (MAY BE WRONG): {existing_analysis.get('characters_heard', [])}\n\n"
        f"Transcript:\n{transcript_text[:3000] if transcript_text else '(none)'}\n\n"
        f"Note: 'MIKE' or 'UNKNOWN' in existing analysis usually = DON or TOM. DON = DJ.\n\n"
        f"Return JSON only:\n"
        f'{{\"characters_heard_only\": [\"NAME\", ...], \"confidence\": \"HIGH/MEDIUM/LOW\", \"notes\": \"reasoning\"}}'
    )

    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}],
        )
        text = response.content[0].text
        if "{" in text:
            json_str = text[text.index("{"):text.rindex("}") + 1]
            return json.loads(json_str)
        return {}
    except Exception as e:
        logger.error(f"Transcript error for {video_path.name}: {e}")
        return {}


def main():
    parser = argparse.ArgumentParser(description="Identify characters using Claude Haiku vision.")
    parser.add_argument("--limit", type=int, default=0, help="Max clips (0 = all)")
    parser.add_argument("--reprocess", action="store_true", help="Redo already-identified")
    parser.add_argument("--folder", type=str, default="", help="Filter by folder pattern")
    parser.add_argument("--category", type=str, default="", help="Filter by category")
    parser.add_argument("--video-only", action="store_true", help="Skip audio-only files")
    parser.add_argument("--dry-run", action="store_true", help="Preview only")
    args = parser.parse_args()

    api_key = os.getenv("ANTHROPIC_API_KEY", "")
    if not api_key:
        print("Error: ANTHROPIC_API_KEY not set. Add to .env: ANTHROPIC_API_KEY=sk-ant-...")
        sys.exit(1)

    if not config.INVENTORY_CSV.exists():
        print(f"Error: {config.INVENTORY_CSV} not found.")
        sys.exit(1)

    if not REFERENCE_SHEET.exists():
        print(f"Error: {REFERENCE_SHEET} not found. Run: uv run python build_face_sheet.py")
        sys.exit(1)

    client = anthropic.Anthropic(api_key=api_key)

    # Load reference sheet once
    ref_sheet_b64 = encode_image_b64(REFERENCE_SHEET)
    ref_size_kb = REFERENCE_SHEET.stat().st_size / 1024
    print(f"Reference sheet: {ref_size_kb:.0f} KB ({REFERENCE_SHEET.name})")

    df = pd.read_csv(config.INVENTORY_CSV)

    # Build clip list
    clips = []
    for _, row in df.iterrows():
        video_path = Path(row["Full Path"])
        analysis_path = resolve_analysis_path(video_path)

        if not analysis_path.exists():
            continue

        try:
            with open(analysis_path) as f:
                analysis = json.load(f)
        except Exception:
            continue

        if not args.reprocess and analysis.get("characters_visible") is not None:
            continue

        if args.folder and args.folder.lower() not in str(video_path.parent).lower():
            continue
        if args.category and analysis.get("category", "").upper() != args.category.upper():
            continue

        is_video = video_path.suffix.lower() in VIDEO_EXTENSIONS
        if args.video_only and not is_video:
            continue

        transcript_text = ""
        tp = resolve_transcript_path(video_path)
        if tp.exists():
            try:
                with open(tp) as f:
                    transcript_text = json.load(f).get("full_text", "")
            except Exception:
                pass

        clips.append({
            "video_path": video_path,
            "analysis_path": analysis_path,
            "analysis": analysis,
            "transcript": transcript_text,
            "is_video": is_video,
            "row": row,
        })

    if args.limit > 0:
        clips = clips[:args.limit]

    video_count = sum(1 for c in clips if c["is_video"])
    audio_count = len(clips) - video_count
    print(f"\n{len(clips)} clips to identify ({video_count} video, {audio_count} audio-only)")

    # Cost estimate
    # Reference sheet ~1500 tokens, 4 frames ~1200 tokens, text ~1000 tokens = ~3700 input/video
    # Audio-only: ~2000 input
    # Haiku: $0.80/M input, $4/M output
    est_input = video_count * 3700 + audio_count * 2000
    est_output = len(clips) * 150
    est_cost = est_input / 1e6 * 0.80 + est_output / 1e6 * 4.0
    print(f"Estimated cost: ${est_cost:.2f}")

    if args.dry_run:
        for clip in clips[:30]:
            v = "V" if clip["is_video"] else "A"
            print(f"  [{v}] {clip['row']['File Name']} | {clip['analysis'].get('category', '?')}")
        if len(clips) > 30:
            print(f"  ... and {len(clips) - 30} more")
        return

    if not clips:
        print("Nothing to do.")
        return

    processed = 0
    errors = 0

    for clip in tqdm(clips, desc="Identifying"):
        video_path = clip["video_path"]
        analysis_path = clip["analysis_path"]
        existing = clip["analysis"]
        transcript_text = clip["transcript"]

        if clip["is_video"] and video_path.exists():
            frame_paths = extract_frames(video_path, FRAMES_PER_CLIP)
            if frame_paths:
                result = identify_with_vision(
                    client, video_path, frame_paths, existing,
                    transcript_text, ref_sheet_b64,
                )
                cleanup_frames(frame_paths)
            else:
                result = identify_transcript_only(client, video_path, existing, transcript_text)
        else:
            result = identify_transcript_only(client, video_path, existing, transcript_text)

        if not result:
            errors += 1
            continue

        # Save
        for key in ("characters_visible", "characters_heard_only", "confidence", "notes"):
            if key in result:
                existing[f"character_id_{key}" if key in ("confidence", "notes") else key] = result[key]
        existing["character_id_at"] = datetime.now().isoformat()
        existing["character_id_model"] = MODEL

        try:
            with open(analysis_path, "w") as f:
                json.dump(existing, f, indent=2)
            processed += 1
        except Exception as e:
            logger.error(f"Write error {analysis_path}: {e}")
            errors += 1

    print(f"\nDone. Processed: {processed}, Errors: {errors}")


if __name__ == "__main__":
    main()
