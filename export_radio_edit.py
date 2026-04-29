#!/usr/bin/env python3
"""
Export a radio edit transcript — all transcripts in one document with
filenames, timecodes, and metadata for each clip.

Output: a single markdown file that can be searched, printed, or shared.

Usage:
  uv run python export_radio_edit.py                       # all clips
  uv run python export_radio_edit.py --folder "1022"       # matching folder
  uv run python export_radio_edit.py --character HECTOR    # clips with this character
  uv run python export_radio_edit.py --category INTERVIEW  # by category
  uv run python export_radio_edit.py --min-duration 30     # skip short clips
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

import config


def cache_id(video_path: Path) -> str:
    path_hash = hashlib.md5(str(video_path.resolve()).encode("utf-8")).hexdigest()[:8]
    return f"{video_path.stem}_{path_hash}"


def format_duration(seconds: float) -> str:
    if seconds < 0:
        return "??:??"
    m = int(seconds // 60)
    s = int(seconds % 60)
    return f"{m}:{s:02d}"


def main():
    parser = argparse.ArgumentParser(description="Export radio edit transcript.")
    parser.add_argument("--folder", type=str, default="", help="Filter by folder pattern")
    parser.add_argument("--character", type=str, default="", help="Filter by character (visible or heard)")
    parser.add_argument("--category", type=str, default="", help="Filter by category")
    parser.add_argument("--subcategory", type=str, default="", help="Filter by subcategory")
    parser.add_argument("--min-duration", type=float, default=0, help="Min clip duration in seconds")
    parser.add_argument("--output", type=str, default="", help="Output path (default: output/radio_edit.md)")
    args = parser.parse_args()

    if not config.INVENTORY_CSV.exists():
        print(f"Error: {config.INVENTORY_CSV} not found.")
        sys.exit(1)

    df = pd.read_csv(config.INVENTORY_CSV)
    output_path = Path(args.output) if args.output else config.OUTPUT_DIR / "radio_edit.md"

    clips = []
    for _, row in df.iterrows():
        video_path = Path(row["Full Path"])
        cid = cache_id(video_path)

        # Load analysis
        analysis_file = config.ANALYSIS_CACHE / f"{cid}.json"
        analysis = {}
        if analysis_file.exists():
            try:
                with open(analysis_file) as f:
                    analysis = json.load(f)
            except Exception:
                pass

        # Load transcript
        transcript_file = config.TRANSCRIPT_CACHE / f"{cid}.json"
        transcript_text = ""
        if transcript_file.exists():
            try:
                with open(transcript_file) as f:
                    transcript_text = json.load(f).get("full_text", "")
            except Exception:
                pass

        if not transcript_text.strip():
            continue

        duration = float(row.get("Duration (s)", 0)) if pd.notna(row.get("Duration (s)")) else 0

        # Filters
        if args.min_duration and duration < args.min_duration:
            continue
        if args.folder and args.folder.lower() not in str(video_path.parent).lower():
            continue
        if args.category and analysis.get("category", "").upper() != args.category.upper():
            continue
        if args.subcategory and analysis.get("subcategory", "").upper() != args.subcategory.upper():
            continue
        if args.character:
            char_upper = args.character.upper()
            all_chars = set()
            for key in ("characters_visible", "characters_heard_only", "characters_heard"):
                val = analysis.get(key, [])
                if isinstance(val, list):
                    all_chars.update(c.upper() for c in val)
            if char_upper not in all_chars:
                continue

        clips.append({
            "filename": row["File Name"],
            "path": video_path,
            "duration": duration,
            "category": analysis.get("category", ""),
            "subcategory": analysis.get("subcategory", ""),
            "summary": analysis.get("summary", ""),
            "characters_visible": analysis.get("characters_visible", []),
            "characters_heard_only": analysis.get("characters_heard_only", []),
            "transcript": transcript_text,
        })

    if not clips:
        print("No clips match the filters.")
        return

    # Build document
    lines = []
    lines.append("# Radio Edit Transcript")
    lines.append("")

    # Filters summary
    filters = []
    if args.folder:
        filters.append(f"folder={args.folder}")
    if args.character:
        filters.append(f"character={args.character}")
    if args.category:
        filters.append(f"category={args.category}")
    if args.subcategory:
        filters.append(f"subcategory={args.subcategory}")
    if args.min_duration:
        filters.append(f"min_duration={args.min_duration}s")
    if filters:
        lines.append(f"Filters: {', '.join(filters)}")
    lines.append(f"{len(clips)} clips, {format_duration(sum(c['duration'] for c in clips))} total")
    lines.append("")
    lines.append("---")
    lines.append("")

    for i, clip in enumerate(clips):
        dur = format_duration(clip["duration"])
        chars_vis = ", ".join(clip["characters_visible"]) if clip["characters_visible"] else ""
        chars_heard = ", ".join(clip["characters_heard_only"]) if clip["characters_heard_only"] else ""

        lines.append(f"## [{i+1}] {clip['filename']}")
        meta = f"**{dur}** | {clip['category']}"
        if clip["subcategory"]:
            meta += f" / {clip['subcategory']}"
        if chars_vis:
            meta += f" | Visible: {chars_vis}"
        if chars_heard:
            meta += f" | Heard: {chars_heard}"
        lines.append(meta)

        if clip["summary"]:
            lines.append(f"*{clip['summary']}*")
        lines.append("")

        # Folder path (shortened)
        folder = str(clip["path"].parent)
        lines.append(f"`{folder}`")
        lines.append("")

        lines.append(clip["transcript"])
        lines.append("")
        lines.append("---")
        lines.append("")

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    size_mb = output_path.stat().st_size / (1024 * 1024)
    print(f"Done: {output_path} ({len(clips)} clips, {size_mb:.1f} MB)")


if __name__ == "__main__":
    main()
