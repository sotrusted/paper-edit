#!/usr/bin/env python3
"""
Taxonomy enrichment pass.

Reads existing analysis JSONs and adds fine-grained subcategories + visual
descriptions by sending frames to the vision model. Does NOT replace existing
fields — adds new ones alongside them.

New fields added to each analysis JSON:
  - subcategory: fine-grained editorial taxonomy
  - visual_description: 2-3 sentence description of what's in the frames
  - vision_suggested_name: alternative filename from visual context

Usage:
  uv run python enrich_taxonomy.py                       # batch, transcript-only, all clips
  uv run python enrich_taxonomy.py --interactive         # one-by-one with contact sheets
  uv run python enrich_taxonomy.py --limit 50            # do 50 clips
  uv run python enrich_taxonomy.py --reprocess           # redo all, even already enriched
  uv run python enrich_taxonomy.py --vision              # use vision API (costs money)
  uv run python enrich_taxonomy.py --dry-run             # show what would be processed
  uv run python enrich_taxonomy.py --folder "1022"       # only clips from folders matching pattern
  uv run python enrich_taxonomy.py --category CANDID     # only clips with this category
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
from openai import OpenAI

import config


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler(config.OUTPUT_DIR / "enrich_taxonomy.log"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger(__name__)

VISION_MODEL = "gpt-4o-mini"
TRANSCRIPT_MODEL = "gpt-4o-mini"
FRAMES_PER_CLIP = 8  # more frames = better contact sheet
CONTACT_SHEET_DIR = config.OUTPUT_DIR / "contact_sheets"

# ================= TAXONOMY =================
SUBCATEGORIES = [
    # Interviews / narration
    "INTERVIEW_DON_TOM_NARRATION",
    "INTERVIEW_HECTOR",
    "INTERVIEW_MIKE_ZOOM",
    "INTERVIEW_NANCY",
    "INTERVIEW_FREDDIE",
    "INTERVIEW_GORDON",
    "INTERVIEW_MARIA_NALI",
    "INTERVIEW_OTHER_SUBJECT",

    # Zoom / phone
    "ZOOM_MIKE",
    "ZOOM_OTHER",
    "PHONE_CALL_HECTOR",
    "PHONE_CALL_MIKE",
    "PHONE_CALL_OTHER",

    # Verite — Hector's house
    "VERITE_HECTOR_UPSTAIRS",
    "VERITE_HECTOR_BASEMENT_SHRINE",
    "VERITE_HECTOR_KITCHEN",
    "VERITE_HECTOR_YARD_SHED",
    "VERITE_HECTOR_RITUAL_CEREMONY",
    "VERITE_HECTOR_CASUAL",

    # Verite — other locations
    "VERITE_GERMANTOWN_APT",
    "VERITE_COURTHOUSE",
    "VERITE_CHINESE_BUFFET",
    "VERITE_CLUB",
    "VERITE_JERSEY_MIKE",
    "VERITE_OTHER_INTERIOR",
    "VERITE_OTHER_EXTERIOR",

    # Confessional / direct address
    "CONFESSIONAL_DON_SOLO",
    "CONFESSIONAL_TOM_SOLO",
    "CONFESSIONAL_DON_TOM_DEBRIEF",
    "CONFESSIONAL_DON_TOM_EMOTIONAL",

    # Driving / transit
    "DRIVING_DASHCAM_SILENT",
    "DRIVING_CONVERSATION",
    "DRIVING_ARRIVING_DEPARTING",
    "DRIVING_SCENERY",

    # B-roll
    "BROLL_WILMINGTON",
    "BROLL_GERMANTOWN",
    "BROLL_HECTOR_HOUSE_EXTERIOR",
    "BROLL_LANDSCAPE_HIGHWAY",
    "BROLL_DETAIL_OBJECTS",
    "BROLL_CITY_STREET",

    # Found footage / archival
    "FOUND_FOOTAGE_FFR",
    "FOUND_FOOTAGE_HI8_CAMCORDER",
    "FOUND_FOOTAGE_PHONE_VIDEO",
    "FOUND_FOOTAGE_PHOTOS",

    # Production / BTS
    "PRODUCTION_EDITING_SESSION",
    "PRODUCTION_STRATEGY_PLANNING",
    "PRODUCTION_BTS_SETUP",
    "PRODUCTION_FAKE_DOCUMENTARY",

    "UNKNOWN",
]

SUBCATEGORY_DISPLAY = "\n".join(f"  [{i:2d}] {s}" for i, s in enumerate(SUBCATEGORIES))


# ================= CACHE PATH RESOLUTION =================

def cache_id(video_path: Path) -> str:
    """Match ingest_footage.py's cache_id: '{filestem}_{hash8}'."""
    path_hash = hashlib.md5(str(video_path.resolve()).encode("utf-8")).hexdigest()[:8]
    return f"{video_path.stem}_{path_hash}"


def resolve_analysis_path(video_path: Path) -> Path:
    """Compute the correct analysis cache path from a video's full path."""
    return config.ANALYSIS_CACHE / f"{cache_id(video_path)}.json"


def resolve_transcript_path(video_path: Path) -> Path:
    """Compute the correct transcript cache path from a video's full path."""
    return config.TRANSCRIPT_CACHE / f"{cache_id(video_path)}.json"


# ================= FRAME EXTRACTION =================

def extract_frames(video_path: Path, n_frames: int = FRAMES_PER_CLIP) -> list[Path]:
    """Extract evenly-spaced frames from a video clip."""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        duration = float(result.stdout.strip())
    except Exception:
        return []

    if duration <= 0:
        return []

    start = duration * 0.05
    end = duration * 0.95
    interval = (end - start) / max(n_frames - 1, 1)
    timestamps = [start + i * interval for i in range(n_frames)]

    tmpdir = tempfile.mkdtemp(prefix="enrich_frames_")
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
            str(out_path),
        ]
        try:
            subprocess.run(cmd, capture_output=True, check=True)
            if out_path.exists() and out_path.stat().st_size > 0:
                frame_paths.append(out_path)
        except Exception:
            pass

    return frame_paths


def make_contact_sheet(frame_paths: list[Path], output_path: Path, cols: int = 4) -> bool:
    """Tile extracted frames into a single contact sheet image using ffmpeg."""
    if not frame_paths:
        return False

    n = len(frame_paths)
    rows = (n + cols - 1) // cols

    # Build ffmpeg filter for tiling
    inputs = []
    filter_parts = []

    for i, fp in enumerate(frame_paths):
        inputs.extend(["-i", str(fp)])
        # Scale each frame to 480px wide, maintain aspect ratio
        filter_parts.append(f"[{i}]scale=480:-1,pad=480:270:(ow-iw)/2:(oh-ih)/2:black[s{i}]")

    # Pad to fill grid if needed
    pad_count = rows * cols - n
    for i in range(pad_count):
        # Use last frame as filler (will be cropped out visually)
        filter_parts.append(f"[{n - 1}]scale=480:-1,pad=480:270:(ow-iw)/2:(oh-ih)/2:black,drawbox=0:0:480:270:black:fill[s{n + i}]")

    # Build xstack layout
    stream_labels = "".join(f"[s{i}]" for i in range(rows * cols))
    # xstack layout: grid positions
    layout_parts = []
    for r in range(rows):
        for c in range(cols):
            layout_parts.append(f"{c * 480}_{r * 270}")
    layout = "|".join(layout_parts)

    filter_str = ";".join(filter_parts) + f";{stream_labels}xstack=inputs={rows * cols}:layout={layout}"

    cmd = ["ffmpeg", "-y"] + inputs + [
        "-filter_complex", filter_str,
        "-frames:v", "1",
        str(output_path),
    ]

    try:
        subprocess.run(cmd, capture_output=True, check=True, timeout=30)
        return output_path.exists()
    except Exception as e:
        logger.debug(f"Contact sheet failed: {e}")
        return False


def encode_image_b64(image_path: Path) -> str:
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


# ================= DISPLAY =================

def format_duration(seconds: float) -> str:
    if seconds < 0:
        return "??:??"
    m = int(seconds // 60)
    s = int(seconds % 60)
    return f"{m}:{s:02d}"


def get_transcript_text(video_path: Path) -> str:
    """Load transcript text using computed cache path."""
    tp = resolve_transcript_path(video_path)
    if tp.exists():
        try:
            with open(tp, "r", encoding="utf-8") as f:
                return json.load(f).get("full_text", "")
        except Exception:
            pass
    return ""


def display_clip_verbose(row: pd.Series, analysis: dict, transcript_text: str):
    """Print detailed clip info for interactive review."""
    video_path = Path(row["Full Path"])

    # Header
    print("\n" + "=" * 80)
    print(f"  FILE: {row['File Name']}")
    print(f"  PATH: {video_path.parent}")
    print("=" * 80)

    # Metadata row
    duration_str = format_duration(row.get("Duration (s)", -1))
    size_mb = row.get("Size (MB)", 0)
    size_str = f"{size_mb:.0f}MB" if pd.notna(size_mb) else "?"
    fmt = video_path.suffix.upper().lstrip(".")
    print(f"  Duration: {duration_str}  |  Size: {size_str}  |  Format: {fmt}")
    print()

    # Existing analysis
    cat = analysis.get("category", "?")
    density = analysis.get("content_density", "?")
    chars = analysis.get("characters_heard", [])
    themes = analysis.get("themes", [])
    hector = analysis.get("hector_state", "N_A")
    lang = analysis.get("language_mix", "?")
    summary = analysis.get("summary", "(no summary)")

    print(f"  CATEGORY:  {cat}")
    print(f"  DENSITY:   {density}  |  LANGUAGE: {lang}  |  HECTOR: {hector}")
    if chars:
        print(f"  CHARACTERS: {', '.join(chars)}")
    if themes:
        print(f"  THEMES:    {', '.join(themes)}")
    print()
    print(f"  SUMMARY: {summary}")
    print()

    # Existing subcategory (if reprocessing)
    existing_sub = analysis.get("subcategory")
    if existing_sub:
        print(f"  CURRENT SUBCATEGORY: {existing_sub}")
        existing_vis = analysis.get("visual_description")
        if existing_vis:
            print(f"  VISUAL DESC: {existing_vis}")
        print()

    # Selects / key quotes
    selects = analysis.get("selects", [])
    if selects:
        print("  SELECTS:")
        for sel in selects[:5]:
            tc = sel.get("timecode", "")
            quote = sel.get("quote", "")[:80]
            speaker = sel.get("speaker", "?")
            sel_type = sel.get("type", "")
            print(f"    [{tc}] {speaker}: \"{quote}\" ({sel_type})")
        if len(selects) > 5:
            print(f"    ... +{len(selects) - 5} more")
        print()

    # Transcript preview
    if transcript_text:
        lines = [l for l in transcript_text.strip().splitlines() if l.strip()]
        preview = lines[:12]
        print("  TRANSCRIPT (first 12 lines):")
        for line in preview:
            print(f"    {line[:100]}")
        if len(lines) > 12:
            print(f"    ... ({len(lines)} lines total)")
    else:
        print("  TRANSCRIPT: (none)")
    print()


# ================= AI ENRICHMENT =================

def enrich_with_vision(
    client: OpenAI,
    video_path: Path,
    frame_paths: list[Path],
    existing_analysis: dict,
    transcript_text: str,
) -> dict:
    """Send frames + context to vision model for subcategory + visual description."""

    image_blocks = []
    for fp in frame_paths:
        b64 = encode_image_b64(fp)
        image_blocks.append({
            "type": "image_url",
            "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "low"},
        })

    transcript_preview = transcript_text[:2000] if transcript_text else "(no transcript)"
    subcategory_list = "\n".join(f"  {s}" for s in SUBCATEGORIES)

    system_msg = f"""You are categorizing documentary footage into a fine-grained editorial taxonomy.
You'll see frames from a video clip, its transcript excerpt, and existing AI analysis.

Based on ALL available context (visual + audio + metadata), return:

1. subcategory: Choose the BEST match from this taxonomy:
{subcategory_list}

2. visual_description: 2-3 sentences describing what you SEE in the frames.
   Who is visible, where they are, camera angle, lighting, notable objects.
   Be specific about people: "two young men on a couch" → "Don (long dark hair, left)
   and Tom (red polo, right) on a brown couch with IKEA shelf behind them."

3. suggested_name: A descriptive filename. Format: lowercase_with_underscores{video_path.suffix}

Existing analysis:
  Summary: {existing_analysis.get('summary', 'none')}
  Category: {existing_analysis.get('category', 'none')}
  Characters: {existing_analysis.get('characters_heard', [])}
  Hector state: {existing_analysis.get('hector_state', 'N_A')}

Return JSON only:
{{"subcategory": "...", "visual_description": "...", "suggested_name": "..."}}"""

    content = [{"type": "text", "text": f"Filename: {video_path.name}\nFolder: {video_path.parent.name}\n\nTranscript:\n{transcript_preview}"}]
    content.extend(image_blocks)

    try:
        response = client.chat.completions.create(
            model=VISION_MODEL,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_msg},
                {"role": "user", "content": content},
            ],
            temperature=0.2,
            max_tokens=400,
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        logger.error(f"Vision API error for {video_path.name}: {e}")
        return {}


def enrich_with_transcript_only(
    client: OpenAI,
    video_path: Path,
    existing_analysis: dict,
    transcript_text: str,
) -> dict:
    """Subcategorize using transcript + existing analysis only (no vision, cheaper)."""

    transcript_preview = transcript_text[:3000] if transcript_text else "(no transcript)"
    subcategory_list = "\n".join(f"  {s}" for s in SUBCATEGORIES)

    prompt = f"""Categorize this documentary clip into a fine-grained subcategory.

Filename: {video_path.name}
Folder: {video_path.parent.name}

Existing analysis:
  Summary: {existing_analysis.get('summary', 'none')}
  Category: {existing_analysis.get('category', 'none')}
  Characters: {existing_analysis.get('characters_heard', [])}
  Hector state: {existing_analysis.get('hector_state', 'N_A')}

Transcript:
{transcript_preview}

Choose the BEST subcategory from:
{subcategory_list}

Return JSON only:
{{"subcategory": "..."}}"""

    try:
        response = client.chat.completions.create(
            model=TRANSCRIPT_MODEL,
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=100,
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        logger.error(f"Transcript-only API error for {video_path.name}: {e}")
        return {}


# ================= SAVE =================

def save_enrichment(analysis_path: Path, existing: dict, result: dict) -> bool:
    """Merge enrichment result into existing analysis and save."""
    for key in ("subcategory", "visual_description", "suggested_name", "vision_suggested_name"):
        if key in result:
            existing[key] = result[key]

    existing["taxonomy_enriched_at"] = datetime.now().isoformat()

    try:
        with open(analysis_path, "w") as f:
            json.dump(existing, f, indent=2)
        return True
    except Exception as e:
        logger.error(f"Failed to write {analysis_path}: {e}")
        return False


# ================= INTERACTIVE MODE =================

def interactive_mode(clips: list[dict], client: OpenAI, use_vision: bool):
    """Process clips one-by-one with verbose display and contact sheet."""
    CONTACT_SHEET_DIR.mkdir(parents=True, exist_ok=True)

    total = len(clips)
    processed = 0
    skipped = 0
    manual = 0

    print(f"\n{'=' * 80}")
    print(f"  INTERACTIVE TAXONOMY ENRICHMENT — {total} clips")
    print(f"  Vision: {'ON (will extract frames + call API)' if use_vision else 'OFF (transcript only)'}")
    print(f"{'=' * 80}")
    print()
    print("  Controls:")
    print("    [enter]  = accept AI suggestion")
    print("    [number] = pick subcategory by number (0-{})".format(len(SUBCATEGORIES) - 1))
    print("    [text]   = type a subcategory name directly")
    print("    s        = skip this clip")
    print("    v        = toggle vision ON for this clip (extract frames + contact sheet)")
    print("    l        = list all subcategories")
    print("    q        = quit")
    print()

    for idx, clip in enumerate(clips):
        video_path = clip["video_path"]
        analysis_path = clip["analysis_path"]
        existing = clip["analysis"]
        transcript_text = clip["transcript"]
        row = clip["row"]

        # Display verbose info
        display_clip_verbose(row, existing, transcript_text)

        # Try to get AI suggestion
        ai_result = {}
        frame_paths = []
        contact_sheet_path = None

        # Extract frames and make contact sheet if this is a video file
        is_video = video_path.suffix.lower() in (".mp4", ".mov", ".mts", ".avi", ".mkv", ".m4v", ".mpg", ".mpeg")
        if is_video and video_path.exists():
            print("  Extracting frames for contact sheet...")
            frame_paths = extract_frames(video_path, FRAMES_PER_CLIP)
            if frame_paths:
                cs_name = f"{video_path.stem}_{cache_id(video_path)[-8:]}_contact.jpg"
                contact_sheet_path = CONTACT_SHEET_DIR / cs_name
                if make_contact_sheet(frame_paths, contact_sheet_path):
                    print(f"  Contact sheet: {contact_sheet_path}")
                    # Open in preview
                    try:
                        subprocess.Popen(["open", str(contact_sheet_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    except Exception:
                        pass
                else:
                    contact_sheet_path = None
                    print("  (contact sheet generation failed)")
            else:
                print("  (no frames extracted — audio-only or file not accessible)")

        # Get AI suggestion
        if use_vision and frame_paths:
            print("  Calling vision API...")
            ai_result = enrich_with_vision(client, video_path, frame_paths, existing, transcript_text)
        else:
            print("  Calling transcript-only API...")
            ai_result = enrich_with_transcript_only(client, video_path, existing, transcript_text)

        suggested_sub = ai_result.get("subcategory", "UNKNOWN")
        visual_desc = ai_result.get("visual_description", "")
        suggested_name = ai_result.get("suggested_name", "")

        print(f"\n  AI SUGGESTION: {suggested_sub}")
        if visual_desc:
            print(f"  VISUAL DESC:   {visual_desc}")
        if suggested_name:
            print(f"  SUGGESTED NAME: {suggested_name}")
        print()
        print(f"  [{idx + 1}/{total}]  Accept [enter], number, type name, (s)kip, (v)ision, (l)ist, (q)uit")

        while True:
            try:
                choice = input("  > ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n\nQuitting.")
                _print_stats(processed, skipped, manual, total)
                # Clean up frames
                _cleanup_frames(frame_paths)
                return

            if choice == "q":
                print("\nQuitting.")
                _print_stats(processed, skipped, manual, total)
                _cleanup_frames(frame_paths)
                return

            if choice == "s":
                skipped += 1
                print("  → Skipped")
                break

            if choice == "l":
                print()
                print(SUBCATEGORY_DISPLAY)
                print()
                continue

            if choice == "v":
                # Force vision for this clip
                if not frame_paths and is_video and video_path.exists():
                    print("  Extracting frames...")
                    frame_paths = extract_frames(video_path, FRAMES_PER_CLIP)
                    if frame_paths:
                        cs_name = f"{video_path.stem}_{cache_id(video_path)[-8:]}_contact.jpg"
                        contact_sheet_path = CONTACT_SHEET_DIR / cs_name
                        if make_contact_sheet(frame_paths, contact_sheet_path):
                            print(f"  Contact sheet: {contact_sheet_path}")
                            try:
                                subprocess.Popen(["open", str(contact_sheet_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                            except Exception:
                                pass

                if frame_paths:
                    print("  Calling vision API...")
                    ai_result = enrich_with_vision(client, video_path, frame_paths, existing, transcript_text)
                    suggested_sub = ai_result.get("subcategory", "UNKNOWN")
                    visual_desc = ai_result.get("visual_description", "")
                    suggested_name = ai_result.get("suggested_name", "")
                    print(f"\n  VISION SUGGESTION: {suggested_sub}")
                    if visual_desc:
                        print(f"  VISUAL DESC:       {visual_desc}")
                    if suggested_name:
                        print(f"  SUGGESTED NAME:    {suggested_name}")
                    print()
                else:
                    print("  (no frames available — audio-only file)")
                continue

            # Accept AI suggestion
            if choice == "":
                final_sub = suggested_sub
            elif choice.isdigit():
                num = int(choice)
                if 0 <= num < len(SUBCATEGORIES):
                    final_sub = SUBCATEGORIES[num]
                else:
                    print(f"  Invalid number (0-{len(SUBCATEGORIES) - 1})")
                    continue
            else:
                # Check if it matches a subcategory name
                upper = choice.upper().replace(" ", "_").replace("-", "_")
                matches = [s for s in SUBCATEGORIES if upper in s or s in upper]
                if len(matches) == 1:
                    final_sub = matches[0]
                elif len(matches) > 1:
                    print(f"  Ambiguous — matches: {', '.join(matches)}")
                    continue
                elif upper in SUBCATEGORIES:
                    final_sub = upper
                else:
                    # Accept as custom subcategory
                    final_sub = upper
                    print(f"  (custom subcategory: {final_sub})")

            # Build result to save
            save_result = {"subcategory": final_sub}
            if visual_desc:
                save_result["visual_description"] = visual_desc
            if suggested_name:
                save_result["suggested_name"] = suggested_name

            if save_enrichment(analysis_path, existing, save_result):
                if final_sub != suggested_sub:
                    manual += 1
                    print(f"  → Saved: {final_sub} (overrode AI: {suggested_sub})")
                else:
                    processed += 1
                    print(f"  → Saved: {final_sub}")
            else:
                print("  → ERROR saving")
            break

        # Clean up frames
        _cleanup_frames(frame_paths)

    _print_stats(processed, skipped, manual, total)


def _cleanup_frames(frame_paths: list[Path]):
    for fp in frame_paths:
        try:
            fp.unlink()
        except Exception:
            pass
    # Remove tmpdir if empty
    if frame_paths:
        try:
            frame_paths[0].parent.rmdir()
        except Exception:
            pass


def _print_stats(processed, skipped, manual, total):
    print(f"\n{'=' * 40}")
    print(f"  Accepted AI:  {processed}")
    print(f"  Manual:       {manual}")
    print(f"  Skipped:      {skipped}")
    print(f"  Remaining:    {total - processed - skipped - manual}")
    print(f"{'=' * 40}")


# ================= BATCH MODE =================

def batch_mode(clips: list[dict], client: OpenAI, use_vision: bool):
    """Process all clips automatically with tqdm progress."""
    from tqdm import tqdm

    processed = 0
    errors = 0

    for clip in tqdm(clips, desc="Enriching"):
        video_path = clip["video_path"]
        analysis_path = clip["analysis_path"]
        existing = clip["analysis"]
        transcript_text = clip["transcript"]

        if use_vision:
            frame_paths = []
            is_video = video_path.suffix.lower() in (".mp4", ".mov", ".mts", ".mxf", ".avi", ".mkv", ".m4v")
            if is_video and video_path.exists():
                frame_paths = extract_frames(video_path, 5)

            if frame_paths:
                result = enrich_with_vision(client, video_path, frame_paths, existing, transcript_text)
                _cleanup_frames(frame_paths)
            else:
                result = enrich_with_transcript_only(client, video_path, existing, transcript_text)
        else:
            result = enrich_with_transcript_only(client, video_path, existing, transcript_text)

        if not result:
            errors += 1
            continue

        if save_enrichment(analysis_path, existing, result):
            processed += 1
        else:
            errors += 1

    print(f"\nDone. Processed: {processed}, Errors: {errors}")


# ================= MAIN =================

def main():
    parser = argparse.ArgumentParser(description="Enrich analysis JSONs with fine-grained taxonomy.")
    parser.add_argument("--limit", type=int, default=0, help="Max clips to process (0 = all)")
    parser.add_argument("--reprocess", action="store_true", help="Redo clips that already have subcategory")
    parser.add_argument("--vision", action="store_true", help="Use vision API (extracts frames, costs money)")
    parser.add_argument("--interactive", action="store_true", help="One-by-one interactive mode with contact sheets")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be processed")
    parser.add_argument("--folder", type=str, default="", help="Only process clips from folders matching this pattern")
    parser.add_argument("--category", type=str, default="", help="Only process clips with this existing category")
    args = parser.parse_args()

    if not config.INVENTORY_CSV.exists():
        print(f"Error: {config.INVENTORY_CSV} not found.")
        sys.exit(1)

    if not config.OPENAI_API_KEY:
        print("Error: OPENAI_API_KEY not set.")
        sys.exit(1)

    client = OpenAI(api_key=config.OPENAI_API_KEY)
    df = pd.read_csv(config.INVENTORY_CSV)

    # Build clip list with resolved paths
    clips = []
    skipped_no_analysis = 0

    for _, row in df.iterrows():
        video_path = Path(row["Full Path"])
        analysis_path = resolve_analysis_path(video_path)

        # Must have analysis file
        if not analysis_path.exists():
            skipped_no_analysis += 1
            continue

        # Load analysis
        try:
            with open(analysis_path, "r") as f:
                analysis = json.load(f)
        except Exception:
            continue

        # Filter: already enriched?
        if not args.reprocess and analysis.get("subcategory"):
            continue

        # Filter: folder pattern
        if args.folder:
            folder_str = str(video_path.parent).lower()
            if args.folder.lower() not in folder_str:
                continue

        # Filter: category
        if args.category:
            if analysis.get("category", "").upper() != args.category.upper():
                continue

        # Load transcript
        transcript_text = get_transcript_text(video_path)

        clips.append({
            "video_path": video_path,
            "analysis_path": analysis_path,
            "analysis": analysis,
            "transcript": transcript_text,
            "row": row,
        })

    if args.limit > 0:
        clips = clips[:args.limit]

    mode_str = "vision" if args.vision else "transcript-only"
    if args.interactive:
        mode_str += " + interactive"
    print(f"\n{len(clips)} clips to enrich ({mode_str})")
    if skipped_no_analysis:
        print(f"  ({skipped_no_analysis} clips skipped — no analysis cache file found)")

    if args.dry_run:
        for clip in clips[:30]:
            row = clip["row"]
            cat = clip["analysis"].get("category", "?")
            summary = clip["analysis"].get("summary", "")
            if not summary:
                summary = ""
            print(f"  {row['File Name']} | {cat} | {str(summary)[:80]}")
        if len(clips) > 30:
            print(f"  ... and {len(clips) - 30} more")
        return

    if not clips:
        print("Nothing to do.")
        return

    if args.interactive:
        interactive_mode(clips, client, args.vision)
    else:
        batch_mode(clips, client, args.vision)


if __name__ == "__main__":
    main()
