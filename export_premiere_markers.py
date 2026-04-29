#!/usr/bin/env python3
"""
Export selects as Premiere Pro markers via FCP 7 XML.

Reads analysis JSONs and creates an XML file that Premiere can import
(File → Import) with markers on each clip at select timecodes.

Usage:
  uv run python export_premiere_markers.py
  uv run python export_premiere_markers.py --gold-only
  uv run python export_premiere_markers.py --character DON
"""

import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.dom import minidom
from urllib.parse import quote as urlquote

import pandas as pd

import config


def cache_id(video_path: Path) -> str:
    path_hash = hashlib.md5(str(video_path.resolve()).encode("utf-8")).hexdigest()[:8]
    return f"{video_path.stem}_{path_hash}"


TIMEBASE = 30  # 29.97 via ntsc=TRUE


def timecode_to_frames(timecode_str: str) -> int:
    """Convert HH:MM:SS or MM:SS to frame count at TIMEBASE fps."""
    try:
        parts = timecode_str.replace(".", ":").split(":")
        if len(parts) == 3:
            h, m, s = int(parts[0]), int(parts[1]), int(parts[2])
        elif len(parts) == 2:
            h, m, s = 0, int(parts[0]), int(parts[1])
        else:
            return 0
        return (h * 3600 + m * 60 + s) * TIMEBASE
    except Exception:
        return 0


def seconds_to_frames(seconds: float) -> int:
    return int(seconds * TIMEBASE)


MARKER_COLORS = {
    "GOLD": {"red": 255, "green": 215, "blue": 0},
    "GOOD": {"red": 0, "green": 180, "blue": 0},
    "ATMOSPHERE": {"red": 100, "green": 100, "blue": 255},
}


def path_to_url(filepath: str) -> str:
    """Convert a filesystem path to a file:// URL."""
    p = Path(filepath).resolve()
    return "file://localhost" + urlquote(str(p))


def build_clip_xml(clip_data: dict, file_id: str) -> ET.Element:
    """Build an xmeml <clip> element with markers."""
    clip = ET.SubElement(ET.Element("dummy"), "clip")
    clip.set("id", file_id)

    ET.SubElement(clip, "name").text = clip_data["filename"]

    duration_frames = seconds_to_frames(clip_data["duration"])
    ET.SubElement(clip, "duration").text = str(duration_frames)

    rate = ET.SubElement(clip, "rate")
    ET.SubElement(rate, "timebase").text = str(TIMEBASE)
    ET.SubElement(rate, "ntsc").text = "TRUE"

    # Add markers
    for sel in clip_data["selects"]:
        marker = ET.SubElement(clip, "marker")
        sel_type = sel.get("type", "")
        speaker = sel.get("speaker", "UNKNOWN")
        quote_text = sel.get("quote", "")
        why = sel.get("why", "")

        ET.SubElement(marker, "name").text = f"[{sel_type}] {speaker}: {quote_text[:60]}"
        comment_text = quote_text
        if why:
            comment_text += f"\n\nWhy: {why}"
        ET.SubElement(marker, "comment").text = comment_text

        in_frames = timecode_to_frames(sel.get("timecode", "00:00:00"))
        ET.SubElement(marker, "in").text = str(in_frames)
        ET.SubElement(marker, "out").text = str(in_frames + TIMEBASE)  # 1 second marker

        if sel_type in MARKER_COLORS:
            color = ET.SubElement(marker, "color")
            c = MARKER_COLORS[sel_type]
            ET.SubElement(color, "red").text = str(c["red"])
            ET.SubElement(color, "green").text = str(c["green"])
            ET.SubElement(color, "blue").text = str(c["blue"])
            ET.SubElement(color, "alpha").text = "255"

    # File reference
    file_el = ET.SubElement(clip, "file")
    file_el.set("id", f"file-{file_id}")
    ET.SubElement(file_el, "name").text = clip_data["filename"]
    ET.SubElement(file_el, "pathurl").text = path_to_url(clip_data["full_path"])
    ET.SubElement(file_el, "duration").text = str(duration_frames)
    frate = ET.SubElement(file_el, "rate")
    ET.SubElement(frate, "timebase").text = str(TIMEBASE)
    ET.SubElement(frate, "ntsc").text = "TRUE"

    return clip


def main():
    parser = argparse.ArgumentParser(description="Export selects as Premiere markers (FCP XML).")
    parser.add_argument("--gold-only", action="store_true", help="Only GOLD selects")
    parser.add_argument("--character", type=str, default="", help="Only clips with this character")
    parser.add_argument("--csv", action="store_true", help="Also export CSV")
    args = parser.parse_args()

    if not config.INVENTORY_CSV.exists():
        print(f"Error: {config.INVENTORY_CSV} not found.")
        sys.exit(1)

    df = pd.read_csv(config.INVENTORY_CSV)

    # Collect clips with their selects
    clips_with_selects = []
    total_markers = 0

    for _, row in df.iterrows():
        video_path = Path(row["Full Path"])
        cid = cache_id(video_path)

        analysis_file = config.ANALYSIS_CACHE / f"{cid}.json"
        if not analysis_file.exists():
            continue

        try:
            with open(analysis_file) as f:
                analysis = json.load(f)
        except Exception:
            continue

        # Character filter
        if args.character:
            char_upper = args.character.upper()
            all_chars = set()
            for key in ("characters_visible", "characters_heard_only", "characters_heard"):
                val = analysis.get(key, [])
                if isinstance(val, list):
                    all_chars.update(c.upper() for c in val)
            if char_upper not in all_chars:
                continue

        selects = analysis.get("selects", [])
        if not selects:
            continue

        if args.gold_only:
            selects = [s for s in selects if s.get("type") == "GOLD"]
            if not selects:
                continue

        duration = float(row.get("Duration (s)", 60)) if pd.notna(row.get("Duration (s)")) else 60

        clips_with_selects.append({
            "filename": row["File Name"],
            "full_path": str(video_path),
            "duration": duration,
            "category": analysis.get("category", ""),
            "content_density": analysis.get("content_density", ""),
            "selects": selects,
        })
        total_markers += len(selects)

    if not clips_with_selects:
        print("No markers to export.")
        return

    # Build FCP 7 XML as a sequence (Premiere imports these more reliably than bins)
    xmeml = ET.Element("xmeml")
    xmeml.set("version", "5")

    seq = ET.SubElement(xmeml, "sequence")
    ET.SubElement(seq, "name").text = "Selects Markers"

    # Calculate total duration
    total_frames = sum(seconds_to_frames(c["duration"]) for c in clips_with_selects)
    ET.SubElement(seq, "duration").text = str(total_frames)

    rate = ET.SubElement(seq, "rate")
    ET.SubElement(rate, "timebase").text = str(TIMEBASE)
    ET.SubElement(rate, "ntsc").text = "TRUE"

    media = ET.SubElement(seq, "media")
    video = ET.SubElement(media, "video")
    track = ET.SubElement(video, "track")

    timeline_pos = 0
    file_ids = {}

    for i, clip_data in enumerate(clips_with_selects):
        clip_frames = seconds_to_frames(clip_data["duration"])
        clipitem = ET.SubElement(track, "clipitem")
        clipitem.set("id", f"clipitem-{i}")

        ET.SubElement(clipitem, "name").text = clip_data["filename"]
        ET.SubElement(clipitem, "duration").text = str(clip_frames)

        ci_rate = ET.SubElement(clipitem, "rate")
        ET.SubElement(ci_rate, "timebase").text = str(TIMEBASE)
        ET.SubElement(ci_rate, "ntsc").text = "TRUE"

        ET.SubElement(clipitem, "start").text = str(timeline_pos)
        ET.SubElement(clipitem, "end").text = str(timeline_pos + clip_frames)
        ET.SubElement(clipitem, "in").text = "0"
        ET.SubElement(clipitem, "out").text = str(clip_frames)

        # Add markers to clipitem
        for sel in clip_data["selects"]:
            marker = ET.SubElement(clipitem, "marker")
            sel_type = sel.get("type", "")
            speaker = sel.get("speaker", "UNKNOWN")
            quote_text = sel.get("quote", "")
            why = sel.get("why", "")

            ET.SubElement(marker, "name").text = f"[{sel_type}] {speaker}: {quote_text[:60]}"
            comment_text = quote_text
            if why:
                comment_text += f"\n\nWhy: {why}"
            ET.SubElement(marker, "comment").text = comment_text

            in_frames = timecode_to_frames(sel.get("timecode", "00:00:00"))
            ET.SubElement(marker, "in").text = str(in_frames)
            ET.SubElement(marker, "out").text = "-1"

        # File reference (reuse if same path)
        fp = clip_data["full_path"]
        if fp not in file_ids:
            file_ids[fp] = f"file-{i}"
            file_el = ET.SubElement(clipitem, "file")
            file_el.set("id", file_ids[fp])
            ET.SubElement(file_el, "name").text = clip_data["filename"]
            ET.SubElement(file_el, "pathurl").text = path_to_url(fp)
            ET.SubElement(file_el, "duration").text = str(clip_frames)
            frate = ET.SubElement(file_el, "rate")
            ET.SubElement(frate, "timebase").text = str(TIMEBASE)
            ET.SubElement(frate, "ntsc").text = "TRUE"
        else:
            file_el = ET.SubElement(clipitem, "file")
            file_el.set("id", file_ids[fp])

        timeline_pos += clip_frames

    # Pretty print
    rough = ET.tostring(xmeml, encoding="unicode")
    parsed = minidom.parseString(rough)
    pretty = parsed.toprettyxml(indent="  ", encoding="UTF-8")

    with open(config.PREMIERE_MARKERS_XML, "wb") as f:
        f.write(pretty)

    print(f"Exported {total_markers} markers across {len(clips_with_selects)} clips")
    print(f"  → {config.PREMIERE_MARKERS_XML}")
    if args.gold_only:
        print("  (GOLD selects only)")

    # Type breakdown
    type_counts = {}
    for c in clips_with_selects:
        for s in c["selects"]:
            t = s.get("type", "UNKNOWN")
            type_counts[t] = type_counts.get(t, 0) + 1
    print(f"\nBy type:")
    for t, count in sorted(type_counts.items(), key=lambda x: -x[1]):
        print(f"  {t}: {count}")

    # Also write CSV if requested
    if args.csv:
        marker_rows = []
        for c in clips_with_selects:
            for sel in c["selects"]:
                marker_rows.append({
                    "Marker Name": f"[{sel.get('type','')}] {sel.get('speaker','')}: {sel.get('quote','')[:50]}",
                    "Description": f"{sel.get('quote','')}\n\nWhy: {sel.get('why','')}",
                    "In": sel.get("timecode", "00:00:00"),
                    "File": c["filename"],
                })
        markers_df = pd.DataFrame(marker_rows)
        markers_df.to_csv(config.PREMIERE_MARKERS_CSV, index=False)
        print(f"\nAlso exported CSV → {config.PREMIERE_MARKERS_CSV}")


if __name__ == "__main__":
    main()
