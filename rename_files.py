#!/usr/bin/env python3
"""
Interactive file rename tool with vision fallback.

Reads the inventory CSV, shows clips where the LLM suggested a filename,
and lets you approve or reject each one. On rejection, extracts frames
from the clip, sends them to GPT-4o for visual analysis, and generates
a new suggested name based on visual + transcript context.

Approved renames are applied and logged to a mapping file for later
reconciliation. Skips are also logged so re-runs don't re-ask.

Usage: uv run python rename_files.py [--dry-run] [--reset] [--no-vision]
"""

import argparse
import base64
import json
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import pandas as pd
from openai import OpenAI

import config


RENAME_LOG = config.OUTPUT_DIR / "rename_log.json"
TRANSCRIPT_PREVIEW_LINES = 8
VISION_FRAMES = 5  # number of frames to extract per clip
VISION_MODEL = "gpt-4o-mini"


def load_rename_log() -> dict:
    """Load existing rename mappings."""
    if RENAME_LOG.exists():
        with open(RENAME_LOG, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"renames": [], "skips": [], "vision_skips": [], "created_at": datetime.now().isoformat()}


def save_rename_log(log: dict) -> None:
    with open(RENAME_LOG, "w", encoding="utf-8") as f:
        json.dump(log, f, indent=2)


def get_transcript_head(transcript_cache_path: str, n_lines: int = TRANSCRIPT_PREVIEW_LINES) -> str:
    """Read the first few lines of the transcript for context."""
    try:
        p = Path(transcript_cache_path)
        if not p.exists():
            return "(transcript not found)"
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        full_text = data.get("full_text", "")
        lines = [l for l in full_text.strip().splitlines() if l.strip()]
        preview = "\n".join(lines[:n_lines])
        if len(lines) > n_lines:
            preview += "\n    ..."
        return preview
    except Exception:
        return "(could not read transcript)"


def get_full_transcript(transcript_cache_path: str) -> str:
    """Read full transcript text."""
    try:
        p = Path(transcript_cache_path)
        if not p.exists():
            return ""
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("full_text", "")
    except Exception:
        return ""


def extract_frames(video_path: Path, n_frames: int = VISION_FRAMES) -> list[Path]:
    """Extract evenly-spaced frames from a video clip. Returns list of temp JPEG paths."""
    # Get duration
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

    # Calculate timestamps (skip first and last 5%)
    start = duration * 0.05
    end = duration * 0.95
    interval = (end - start) / max(n_frames - 1, 1)
    timestamps = [start + i * interval for i in range(n_frames)]

    tmpdir = tempfile.mkdtemp(prefix="rename_frames_")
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


def encode_image_b64(image_path: Path) -> str:
    """Read an image and return base64-encoded string."""
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def vision_suggest_name(
    client: OpenAI,
    video_path: Path,
    frame_paths: list[Path],
    transcript_text: str,
    existing_analysis: dict | None = None,
) -> dict:
    """Send frames + transcript to vision model, get a suggested name + visual description."""

    # Build image content blocks
    image_blocks = []
    for fp in frame_paths:
        b64 = encode_image_b64(fp)
        image_blocks.append({
            "type": "image_url",
            "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "low"},
        })

    # Truncate transcript for the prompt
    transcript_preview = transcript_text[:3000] if transcript_text else "(no transcript)"

    existing_summary = ""
    if existing_analysis:
        existing_summary = f"\nExisting AI summary: {existing_analysis.get('summary', 'none')}"
        existing_summary += f"\nExisting category: {existing_analysis.get('category', 'none')}"
        existing_summary += f"\nExisting characters: {existing_analysis.get('characters_heard', [])}"

    system_msg = f"""You are helping organize documentary footage. You'll see frames from a video clip
plus its transcript. Based on the VISUAL content and transcript, provide:

1. A descriptive filename (lowercase_with_underscores, keep original extension: {video_path.suffix})
   - Format: what_is_happening_who_where{video_path.suffix}
   - Be specific: "don_tom_on_couch_discussing_mike" not "conversation"
   - Include location if identifiable: "hectors_basement", "car_driving", "germantown_apt"
   - Include people if identifiable: don, tom, hector, mike, freddie, maria, nancy

2. A brief visual description (2-3 sentences) of what you see in the frames —
   who's visible, where they are, lighting, camera angle, notable objects.

3. A subcategory from this taxonomy:
   INTERVIEW_DON_TOM_NARRATION, INTERVIEW_HECTOR, INTERVIEW_OTHER_SUBJECT,
   ZOOM_MIKE, ZOOM_OTHER, PHONE_CALL,
   VERITE_HECTOR_HOUSE_UPSTAIRS, VERITE_HECTOR_HOUSE_BASEMENT, VERITE_HECTOR_HOUSE_KITCHEN,
   VERITE_HECTOR_HOUSE_YARD, VERITE_HECTOR_RITUAL, VERITE_GERMANTOWN,
   VERITE_OTHER_INTERIOR, VERITE_OTHER_EXTERIOR,
   CONFESSIONAL_DON, CONFESSIONAL_TOM, CONFESSIONAL_DON_TOM_DEBRIEF,
   DRIVING_DASHCAM, DRIVING_CONVERSATION, DRIVING_ARRIVING_DEPARTING,
   BROLL_WILMINGTON, BROLL_GERMANTOWN, BROLL_HECTOR_HOUSE, BROLL_LANDSCAPE, BROLL_DETAIL,
   FOUND_FOOTAGE_FFR, FOUND_FOOTAGE_HI8, FOUND_FOOTAGE_PHONE,
   PRODUCTION_EDITING, PRODUCTION_STRATEGY, PRODUCTION_BTS,
   UNKNOWN

{existing_summary}

Return JSON only:
{{"suggested_name": "...", "visual_description": "...", "subcategory": "..."}}"""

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
            temperature=0.3,
            max_tokens=500,
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        print(f"  Vision API error: {e}")
        return {}


def save_vision_to_analysis(analysis_cache_path: str, vision_result: dict) -> None:
    """Append vision data to the existing analysis JSON so it's not wasted."""
    try:
        p = Path(analysis_cache_path)
        if p.exists():
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
        else:
            data = {}

        data["visual_description"] = vision_result.get("visual_description", "")
        data["subcategory"] = vision_result.get("subcategory", "")
        data["vision_suggested_name"] = vision_result.get("suggested_name", "")

        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print(f"  Warning: could not save vision data to analysis cache: {e}")


def main():
    parser = argparse.ArgumentParser(description="Approve/reject AI-suggested filenames with vision fallback.")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be renamed without doing it.")
    parser.add_argument("--reset", action="store_true", help="Clear all previous decisions and start fresh.")
    parser.add_argument("--no-vision", action="store_true", help="Disable vision fallback on rejection.")
    args = parser.parse_args()

    if not config.INVENTORY_CSV.exists():
        print(f"Error: {config.INVENTORY_CSV} not found. Run ingest_footage.py first.")
        sys.exit(1)

    df = pd.read_csv(config.INVENTORY_CSV)

    # Initialize OpenAI client for vision fallback
    client = None
    if not args.no_vision:
        if not config.OPENAI_API_KEY:
            print("Warning: OPENAI_API_KEY not set. Vision fallback disabled.")
            args.no_vision = True
        else:
            client = OpenAI(api_key=config.OPENAI_API_KEY)

    # Filter to rows with a suggested filename
    has_suggestion = df["Suggested Filename"].notna() & (df["Suggested Filename"].str.strip() != "")
    candidates = df[has_suggestion].copy()

    if candidates.empty:
        print("No filename suggestions found. Run analysis first.")
        return

    rename_log = load_rename_log()

    if args.reset:
        rename_log = {"renames": [], "skips": [], "vision_skips": [], "created_at": datetime.now().isoformat()}
        save_rename_log(rename_log)
        print("Reset all previous decisions.\n")

    # Ensure all lists exist
    for key in ("skips", "vision_skips"):
        if key not in rename_log:
            rename_log[key] = []

    already_decided = (
        {r["old_path"] for r in rename_log["renames"]}
        | set(rename_log["skips"])
        | set(rename_log.get("vision_skips", []))
    )
    candidates = candidates[~candidates["Full Path"].isin(already_decided)]

    if candidates.empty:
        total_approved = len(rename_log["renames"])
        total_skipped = len(rename_log["skips"]) + len(rename_log.get("vision_skips", []))
        print(f"All suggestions already reviewed ({total_approved} approved, {total_skipped} skipped).")
        print(f"Use --reset to start over.")
        return

    vision_status = "ON" if not args.no_vision else "OFF"
    print(f"\n{'='*70}")
    print(f"  {len(candidates)} files with suggested renames")
    print(f"  Vision fallback: {vision_status}")
    print(f"  [1] = approve  [0] = reject (→ vision)  [e] = edit  [q] = quit")
    print(f"{'='*70}\n")

    approved = 0
    skipped = 0

    clip_num = 0
    total_candidates = len(candidates)

    for _, row in candidates.iterrows():
        clip_num += 1
        old_path = Path(row["Full Path"])
        suggested = row["Suggested Filename"].strip()
        ext = old_path.suffix

        # Show context — VERBOSE
        print(f"\n  {'━'*66}")
        print(f"  \033[1m[{clip_num}/{total_candidates}]\033[0m")
        print(f"  {'━'*66}")
        print(f"  File:      \033[33m{old_path.name}\033[0m")
        print(f"  Folder:    {row['Parent Folder']}")
        print(f"  Full path: {row['Full Path']}")

        # Duration and size
        duration = row.get("Duration", "")
        size = row.get("Size (MB)", "")
        if pd.notna(duration) and duration:
            print(f"  Duration:  {duration}")
        if pd.notna(size) and size:
            print(f"  Size:      {size} MB")

        # Category, characters, density
        category = row.get("Category", "")
        density = row.get("Content Density", "")
        characters = row.get("Characters Heard", "")
        hector_state = row.get("Hector State", "")
        language = row.get("Language Mix", "")
        if pd.notna(category) and category:
            print(f"  Category:  {category}", end="")
            if pd.notna(density) and density:
                print(f"  |  Density: {density}", end="")
            print()
        if pd.notna(characters) and characters:
            print(f"  People:    {characters}")
        if pd.notna(hector_state) and hector_state and hector_state != "N_A":
            print(f"  Hector:    {hector_state}")
        if pd.notna(language) and language:
            print(f"  Language:  {language}")

        # Summary
        if row.get("Summary") and pd.notna(row["Summary"]):
            summary = str(row["Summary"])
            print(f"  \033[36mSummary:\033[0m  {summary[:200]}")

        # Themes
        themes = row.get("Themes", "")
        if pd.notna(themes) and themes:
            print(f"  Themes:    {themes}")

        # Suggested name (the thing they're deciding on)
        print()
        print(f"  \033[32m→ Suggested: \033[1m{suggested}\033[0m")
        print()

        # Show transcript — more lines
        transcript_path = row.get("Transcript Cache", "")
        if transcript_path and pd.notna(transcript_path):
            preview = get_transcript_head(str(transcript_path), n_lines=12)
            print(f"  Transcript:")
            for line in preview.splitlines():
                print(f"    \033[90m{line}\033[0m")
        print()

        while True:
            choice = input("  [1] approve  [0] reject  [e] edit  [q] quit → ").strip().lower()
            if choice in ("1", "0", "e", "q"):
                break
            print("  Invalid input.")

        if choice == "q":
            print(f"\nStopped. Approved {approved}, skipped {skipped} this session.")
            break

        if choice == "e":
            # Manual name entry
            manual = input(f"  Enter name (without extension, ext={ext}): ").strip()
            if not manual:
                print("  Empty name, skipping.\n")
                rename_log["skips"].append(str(old_path))
                save_rename_log(rename_log)
                skipped += 1
                continue
            suggested = manual + ext
            # Fall through to approve

        if choice == "0" and not args.no_vision:
            # === VISION FALLBACK ===
            print(f"\n  Extracting {VISION_FRAMES} frames for vision analysis...")
            frame_paths = extract_frames(old_path, VISION_FRAMES)

            if not frame_paths:
                print("  Could not extract frames. Skipping.")
                rename_log["skips"].append(str(old_path))
                save_rename_log(rename_log)
                skipped += 1
                print()
                continue

            # Load existing analysis for extra context
            analysis_cache = str(row.get("Analysis Cache", ""))
            existing_analysis = None
            if analysis_cache and pd.notna(analysis_cache) and Path(analysis_cache).exists():
                try:
                    with open(analysis_cache, "r") as f:
                        existing_analysis = json.load(f)
                except Exception:
                    pass

            # Get transcript for vision context
            transcript_text = ""
            if transcript_path and pd.notna(transcript_path):
                transcript_text = get_full_transcript(str(transcript_path))

            print("  Calling vision API...")
            vision_result = vision_suggest_name(
                client, old_path, frame_paths, transcript_text, existing_analysis
            )

            # Clean up temp frames
            for fp in frame_paths:
                try:
                    fp.unlink()
                except Exception:
                    pass

            if not vision_result:
                print("  Vision returned no result. Skipping.")
                rename_log["skips"].append(str(old_path))
                save_rename_log(rename_log)
                skipped += 1
                print()
                continue

            # Save vision data to analysis cache (never wasted)
            if analysis_cache and pd.notna(analysis_cache):
                save_vision_to_analysis(analysis_cache, vision_result)

            vision_name = vision_result.get("suggested_name", "")
            visual_desc = vision_result.get("visual_description", "")
            subcategory = vision_result.get("subcategory", "")

            print(f"\n  \033[36mVision result:\033[0m")
            print(f"  Suggested: \033[1m{vision_name}\033[0m")
            print(f"  Visual:    {visual_desc}")
            print(f"  Subcat:    {subcategory}")
            print()

            while True:
                choice2 = input("  [1] approve vision name  [0] skip  [e] edit  [q] quit → ").strip().lower()
                if choice2 in ("1", "0", "e", "q"):
                    break
                print("  Invalid input.")

            if choice2 == "q":
                print(f"\nStopped. Approved {approved}, skipped {skipped} this session.")
                return

            if choice2 == "0":
                rename_log["vision_skips"].append(str(old_path))
                save_rename_log(rename_log)
                skipped += 1
                print()
                continue

            if choice2 == "e":
                manual = input(f"  Enter name (without extension, ext={ext}): ").strip()
                if not manual:
                    print("  Empty name, skipping.\n")
                    rename_log["vision_skips"].append(str(old_path))
                    save_rename_log(rename_log)
                    skipped += 1
                    continue
                suggested = manual + ext
            else:
                suggested = vision_name

        elif choice == "0":
            # No vision, just skip
            rename_log["skips"].append(str(old_path))
            save_rename_log(rename_log)
            skipped += 1
            print()
            continue

        # === APPLY RENAME ===
        new_path = old_path.parent / suggested

        if not args.dry_run:
            if not old_path.exists():
                print(f"  Warning: {old_path} not found, skipping.\n")
                rename_log["skips"].append(str(old_path))
                save_rename_log(rename_log)
                skipped += 1
                continue
            if new_path.exists():
                print(f"  Warning: {new_path} already exists, skipping.\n")
                rename_log["skips"].append(str(old_path))
                save_rename_log(rename_log)
                skipped += 1
                continue
            old_path.rename(new_path)

        rename_log["renames"].append({
            "old_path": str(old_path),
            "new_path": str(new_path),
            "old_name": old_path.name,
            "new_name": suggested,
            "parent_folder": row.get("Parent Folder", ""),
            "approved_at": datetime.now().isoformat(),
            "dry_run": args.dry_run,
        })
        save_rename_log(rename_log)

        action = "Would rename" if args.dry_run else "Renamed"
        print(f"  ✓ {action}: {old_path.name} → {suggested}\n")
        approved += 1

    total_approved = len(rename_log["renames"])
    total_skipped = len(rename_log["skips"]) + len(rename_log.get("vision_skips", []))
    print(f"\nThis session: {approved} approved, {skipped} skipped")
    print(f"All time:     {total_approved} approved, {total_skipped} skipped")
    print(f"Rename log:   {RENAME_LOG}")


if __name__ == "__main__":
    main()
