#!/usr/bin/env python3
"""
Generate contact sheets for all video clips in the inventory.

Extracts 8 evenly-spaced frames from each video and tiles them into a
single JPEG contact sheet. Skips audio-only files and already-generated sheets.

Usage:
  uv run python generate_contact_sheets.py                 # all videos
  uv run python generate_contact_sheets.py --limit 50      # first 50
  uv run python generate_contact_sheets.py --folder "1022"  # matching folder
  uv run python generate_contact_sheets.py --force          # regenerate all
  uv run python generate_contact_sheets.py --serve          # generate + start web viewer
"""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd
from tqdm import tqdm

import config


FRAMES_PER_CLIP = 8
CONTACT_SHEET_DIR = config.OUTPUT_DIR / "contact_sheets"
VIDEO_EXTENSIONS = {".mp4", ".mov", ".mts", ".mxf", ".avi", ".mkv", ".m4v", ".mpg", ".mpeg"}


def cache_id(video_path: Path) -> str:
    path_hash = hashlib.md5(str(video_path.resolve()).encode("utf-8")).hexdigest()[:8]
    return f"{video_path.stem}_{path_hash}"


def contact_sheet_path(video_path: Path) -> Path:
    return CONTACT_SHEET_DIR / f"{cache_id(video_path)}_contact.jpg"


def extract_frames(video_path: Path, n_frames: int = FRAMES_PER_CLIP) -> list[Path]:
    """Extract evenly-spaced frames from a video clip."""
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

    tmpdir = tempfile.mkdtemp(prefix="cs_frames_")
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
            "-vf", "scale=480:-1",
            str(out_path),
        ]
        try:
            subprocess.run(cmd, capture_output=True, check=True, timeout=15)
            if out_path.exists() and out_path.stat().st_size > 0:
                frame_paths.append(out_path)
        except Exception:
            pass

    return frame_paths


def make_contact_sheet(frame_paths: list[Path], output_path: Path, cols: int = 4) -> bool:
    """Tile frames into a grid using ffmpeg xstack."""
    if not frame_paths:
        return False

    n = len(frame_paths)
    rows = (n + cols - 1) // cols
    total_cells = rows * cols

    inputs = []
    filter_parts = []

    for i, fp in enumerate(frame_paths):
        inputs.extend(["-i", str(fp)])
        filter_parts.append(f"[{i}]scale=480:270:force_original_aspect_ratio=decrease,pad=480:270:(ow-iw)/2:(oh-ih)/2:black[s{i}]")

    # Pad empty cells with black frames
    if n < total_cells:
        # Create a black frame for padding
        for i in range(n, total_cells):
            filter_parts.append(f"color=black:s=480x270:d=1[s{i}]")

    stream_labels = "".join(f"[s{i}]" for i in range(total_cells))
    layout_parts = []
    for r in range(rows):
        for c in range(cols):
            layout_parts.append(f"{c * 480}_{r * 270}")
    layout = "|".join(layout_parts)

    filter_str = ";".join(filter_parts) + f";{stream_labels}xstack=inputs={total_cells}:layout={layout}"

    cmd = ["ffmpeg", "-y"] + inputs + [
        "-filter_complex", filter_str,
        "-frames:v", "1",
        "-q:v", "3",
        str(output_path),
    ]

    try:
        subprocess.run(cmd, capture_output=True, check=True, timeout=30)
        return output_path.exists() and output_path.stat().st_size > 0
    except Exception:
        return False


def process_one_clip(video_path: Path, output: Path) -> tuple[str, bool]:
    """Extract frames and build contact sheet for one clip. Returns (name, success)."""
    frame_paths = extract_frames(video_path)
    if not frame_paths:
        return (video_path.name, False)

    success = make_contact_sheet(frame_paths, output)

    # Clean up temp frames
    for fp in frame_paths:
        try:
            fp.unlink()
        except Exception:
            pass
    try:
        frame_paths[0].parent.rmdir()
    except Exception:
        pass

    return (video_path.name, success)


def generate_viewer_html(clips_data: list[dict]) -> Path:
    """Generate an HTML page that displays all contact sheets with clip metadata."""
    html_path = CONTACT_SHEET_DIR / "viewer.html"

    # Build JSON data for the viewer
    viewer_data = json.dumps(clips_data, indent=2)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ALM Contact Sheets</title>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ background: #1a1a1a; color: #e0e0e0; font-family: 'SF Mono', 'Menlo', 'Monaco', monospace; font-size: 13px; }}
body.detail-open {{ overflow: hidden; }}

.header {{
    position: sticky; top: 0; z-index: 100;
    background: #111; border-bottom: 1px solid #333;
    padding: 12px 20px;
    display: flex; gap: 12px; align-items: center; flex-wrap: wrap;
}}
.header h1 {{ font-size: 16px; color: #fff; margin-right: 20px; white-space: nowrap; }}
.header input, .header select {{
    background: #2a2a2a; color: #e0e0e0; border: 1px solid #444;
    padding: 6px 10px; border-radius: 4px; font-family: inherit; font-size: 13px;
}}
.header input {{ width: 300px; }}
.header select {{ min-width: 140px; }}
.stats {{ color: #888; margin-left: auto; white-space: nowrap; }}

.grid {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(500px, 1fr));
    gap: 16px;
    padding: 16px;
}}

.card {{
    background: #222; border: 1px solid #333; border-radius: 6px;
    overflow: hidden; transition: border-color 0.2s; cursor: pointer;
}}
.card:hover {{ border-color: #666; }}

.card img {{ width: 100%; display: block; }}

.card-meta {{ padding: 10px 12px; }}
.card-meta .filename {{ color: #fff; font-weight: bold; font-size: 14px; margin-bottom: 4px; }}
.card-meta .folder {{ color: #888; font-size: 11px; margin-bottom: 6px; word-break: break-all; }}
.card-meta .tags {{ display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 6px; }}
.tag {{
    padding: 2px 8px; border-radius: 3px; font-size: 11px; font-weight: bold;
}}
.tag.category {{ background: #2a4a6a; color: #7cb3e0; }}
.tag.subcategory {{ background: #4a3a2a; color: #e0b070; }}
.tag.density-HIGH {{ background: #2a5a2a; color: #70e070; }}
.tag.density-MEDIUM {{ background: #5a5a2a; color: #e0e070; }}
.tag.density-LOW {{ background: #5a2a2a; color: #e07070; }}
.tag.hector {{ background: #4a2a5a; color: #c070e0; }}
.tag.duration {{ background: #333; color: #aaa; }}
.tag.char-visible {{ background: #2a5a4a; color: #70e0b0; }}
.tag.char-heard {{ background: #3a3a5a; color: #a0a0e0; }}
.tag.confidence-HIGH {{ background: #2a5a2a; color: #70e070; }}
.tag.confidence-MEDIUM {{ background: #5a5a2a; color: #e0e070; }}
.tag.confidence-LOW {{ background: #5a2a2a; color: #e07070; }}
.tag.section {{ background: #3a3a3a; color: #c0c0c0; }}
.tag.lang {{ background: #2a3a4a; color: #90b0d0; }}
.tag.select-GOLD {{ background: #5a4a1a; color: #f0d050; }}
.tag.select-GOOD {{ background: #2a4a2a; color: #80d080; }}
.tag.select-ATMOSPHERE {{ background: #3a3a4a; color: #9090c0; }}

.card-meta .summary {{ color: #bbb; font-size: 12px; line-height: 1.4; margin-bottom: 6px; }}
.card-meta .themes {{ color: #777; font-size: 11px; margin-top: 2px; }}
.card-meta .transcript-preview {{ color: #888; font-size: 11px; margin-top: 6px; white-space: pre-wrap; max-height: 60px; overflow: hidden; }}

/* ─── Detail Panel ─── */
.detail-overlay {{
    display: none;
    position: fixed; top: 0; left: 0; width: 100vw; height: 100vh;
    background: rgba(0,0,0,0.7); z-index: 300;
}}
.detail-overlay.open {{ display: block; }}

.detail-panel {{
    position: fixed; top: 0; right: 0;
    width: 55vw; min-width: 600px; max-width: 900px;
    height: 100vh; z-index: 310;
    background: #1a1a1a; border-left: 2px solid #444;
    overflow-y: auto;
    transform: translateX(100%);
    transition: transform 0.25s ease;
}}
.detail-panel.open {{ transform: translateX(0); }}

.detail-close {{
    position: sticky; top: 0; z-index: 320;
    background: #111; border-bottom: 1px solid #333;
    padding: 10px 16px;
    display: flex; justify-content: space-between; align-items: center;
}}
.detail-close button {{
    background: #333; color: #e0e0e0; border: 1px solid #555;
    padding: 6px 14px; border-radius: 4px; cursor: pointer;
    font-family: inherit; font-size: 13px;
}}
.detail-close button:hover {{ background: #444; }}
.detail-nav {{ display: flex; gap: 8px; }}
.detail-nav button {{ padding: 6px 10px; }}

.detail-body {{ padding: 16px; }}

.detail-body .detail-img {{
    width: 100%; border-radius: 4px; margin-bottom: 16px; cursor: pointer;
}}
.detail-body .detail-img.zoomed {{
    position: fixed; top: 0; left: 0; width: 100vw; height: 100vh;
    object-fit: contain; z-index: 400; background: rgba(0,0,0,0.95);
    border-radius: 0;
}}

.detail-body h2 {{ color: #fff; font-size: 18px; margin-bottom: 4px; }}
.detail-body .detail-folder {{ color: #888; font-size: 12px; margin-bottom: 12px; word-break: break-all; }}
.detail-body .detail-summary {{ color: #ccc; font-size: 14px; line-height: 1.5; margin-bottom: 16px; font-style: italic; }}
.detail-body .detail-tags {{ display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 12px; }}
.detail-body .detail-section {{ margin-bottom: 20px; }}
.detail-body .detail-section h3 {{
    color: #999; font-size: 12px; text-transform: uppercase; letter-spacing: 1px;
    margin-bottom: 8px; padding-bottom: 4px; border-bottom: 1px solid #333;
}}
.detail-body .detail-section .char-notes {{ color: #8a8; font-style: italic; margin-bottom: 8px; }}
.detail-body .detail-section .tech-note {{ color: #a88; font-size: 12px; }}

/* Selects */
.select-item {{
    background: #222; border: 1px solid #333; border-radius: 4px;
    padding: 10px 12px; margin-bottom: 8px;
}}
.select-item .select-header {{
    display: flex; gap: 8px; align-items: center; margin-bottom: 4px;
}}
.select-item .select-tc {{ color: #7cb3e0; font-weight: bold; }}
.select-item .select-speaker {{ color: #e0b070; }}
.select-item .select-quote {{ color: #ddd; font-size: 13px; line-height: 1.5; margin-bottom: 4px; }}
.select-item .select-why {{ color: #999; font-size: 12px; font-style: italic; }}

/* Transcript */
.transcript-full {{
    background: #111; border: 1px solid #333; border-radius: 4px;
    padding: 14px; white-space: pre-wrap; line-height: 1.6;
    color: #ccc; font-size: 13px; max-height: 600px; overflow-y: auto;
}}
.transcript-full mark {{
    background: #5a4a1a; color: #f0d050; padding: 1px 2px; border-radius: 2px;
}}

.hidden {{ display: none !important; }}
</style>
</head>
<body>

<div class="header">
    <h1>ALM Contact Sheets</h1>
    <input type="text" id="search" placeholder="Search filename, summary, characters, transcript...">
    <select id="filterCategory"><option value="">All categories</option></select>
    <select id="filterSubcategory"><option value="">All subcategories</option></select>
    <select id="filterFolder"><option value="">All folders</option></select>
    <select id="filterCharacter"><option value="">All characters</option></select>
    <select id="filterConfidence"><option value="">Any confidence</option><option value="HIGH">HIGH</option><option value="MEDIUM">MEDIUM</option><option value="LOW">LOW</option></select>
    <span class="stats" id="stats"></span>
</div>

<div class="grid" id="grid"></div>

<!-- Detail panel -->
<div class="detail-overlay" id="detailOverlay"></div>
<div class="detail-panel" id="detailPanel">
    <div class="detail-close">
        <div class="detail-nav">
            <button onclick="navDetail(-1)" title="Previous clip">Prev</button>
            <button onclick="navDetail(1)" title="Next clip">Next</button>
        </div>
        <button onclick="closeDetail()">Close (Esc)</button>
    </div>
    <div class="detail-body" id="detailBody"></div>
</div>

<script>
const CLIPS = {viewer_data};

let currentDetailIdx = -1;
let visibleIndices = [];

// Build filter options
const categories = [...new Set(CLIPS.map(c => c.category).filter(Boolean))].sort();
const subcategories = [...new Set(CLIPS.map(c => c.subcategory).filter(Boolean))].sort();
const folders = [...new Set(CLIPS.map(c => c.folder_short).filter(Boolean))].sort();

const catSelect = document.getElementById('filterCategory');
categories.forEach(c => {{ const o = document.createElement('option'); o.value = c; o.textContent = c; catSelect.appendChild(o); }});

const subSelect = document.getElementById('filterSubcategory');
subcategories.forEach(c => {{ const o = document.createElement('option'); o.value = c; o.textContent = c; subSelect.appendChild(o); }});

const folderSelect = document.getElementById('filterFolder');
folders.forEach(c => {{ const o = document.createElement('option'); o.value = c; o.textContent = c; folderSelect.appendChild(o); }});

const allChars = [...new Set(CLIPS.flatMap(c => c.all_characters || []).filter(Boolean))].sort();
const charSelect = document.getElementById('filterCharacter');
allChars.forEach(c => {{ const o = document.createElement('option'); o.value = c; o.textContent = c; charSelect.appendChild(o); }});

function esc(s) {{ if (!s) return ''; return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }}

function formatDuration(s) {{
    if (!s || s < 0) return '??:??';
    const m = Math.floor(s / 60);
    const sec = Math.floor(s % 60);
    return m + ':' + String(sec).padStart(2, '0');
}}

function renderClips() {{
    const search = document.getElementById('search').value.toLowerCase();
    const catFilter = catSelect.value;
    const subFilter = subSelect.value;
    const folderFilter = folderSelect.value;
    const charFilter = charSelect.value;
    const confFilter = document.getElementById('filterConfidence').value;

    const grid = document.getElementById('grid');
    grid.innerHTML = '';
    visibleIndices = [];
    let shown = 0;

    CLIPS.forEach((clip, idx) => {{
        if (catFilter && clip.category !== catFilter) return;
        if (subFilter && clip.subcategory !== subFilter) return;
        if (folderFilter && clip.folder_short !== folderFilter) return;
        if (charFilter && !(clip.all_characters || []).includes(charFilter)) return;
        if (confFilter && clip.char_confidence !== confFilter) return;
        if (search) {{
            const haystack = [clip.filename, clip.summary, clip.folder, clip.characters,
                clip.characters_visible, clip.characters_heard_only, clip.themes,
                clip.subcategory, clip.visual_description, clip.char_notes,
                clip.transcript_full].join(' ').toLowerCase();
            if (!haystack.includes(search)) return;
        }}

        shown++;
        visibleIndices.push(idx);

        const card = document.createElement('div');
        card.className = 'card';
        card.dataset.idx = idx;
        card.onclick = () => openDetail(idx);

        let tagsHtml = '';
        if (clip.category) tagsHtml += `<span class="tag category">${{esc(clip.category)}}</span>`;
        if (clip.subcategory) tagsHtml += `<span class="tag subcategory">${{esc(clip.subcategory)}}</span>`;
        if (clip.content_density) tagsHtml += `<span class="tag density-${{clip.content_density}}">${{clip.content_density}}</span>`;
        if (clip.hector_state && clip.hector_state !== 'N_A') tagsHtml += `<span class="tag hector">H:${{clip.hector_state}}</span>`;
        tagsHtml += `<span class="tag duration">${{formatDuration(clip.duration)}}</span>`;

        let charTagsHtml = '';
        if (clip.characters_visible) {{
            clip.characters_visible.split(', ').filter(Boolean).forEach(c => {{
                charTagsHtml += `<span class="tag char-visible">${{esc(c)}}</span>`;
            }});
        }}
        if (clip.characters_heard_only) {{
            clip.characters_heard_only.split(', ').filter(Boolean).forEach(c => {{
                charTagsHtml += `<span class="tag char-heard">${{esc(c)}} (voice)</span>`;
            }});
        }}

        let metaHtml = `<div class="filename">${{esc(clip.filename)}}</div>`;
        metaHtml += `<div class="folder">${{esc(clip.folder_short)}}</div>`;
        metaHtml += `<div class="tags">${{tagsHtml}}</div>`;
        if (charTagsHtml) metaHtml += `<div class="tags">${{charTagsHtml}}</div>`;
        if (clip.summary) metaHtml += `<div class="summary">${{esc(clip.summary)}}</div>`;
        if (clip.themes) metaHtml += `<div class="themes">Themes: ${{esc(clip.themes)}}</div>`;
        if (clip.transcript_preview) metaHtml += `<div class="transcript-preview">${{esc(clip.transcript_preview)}}</div>`;

        let imgHtml = '';
        if (clip.contact_sheet) {{
            imgHtml = `<img src="${{clip.contact_sheet}}" alt="${{esc(clip.filename)}}" loading="lazy">`;
        }} else {{
            imgHtml = `<div style="height:100px;background:#111;display:flex;align-items:center;justify-content:center;color:#555">Audio only</div>`;
        }}

        card.innerHTML = imgHtml + `<div class="card-meta">${{metaHtml}}</div>`;
        grid.appendChild(card);
    }});

    document.getElementById('stats').textContent = `${{shown}} / ${{CLIPS.length}} clips`;
}}

// ─── Detail panel ───

function openDetail(idx) {{
    currentDetailIdx = idx;
    const clip = CLIPS[idx];
    const body = document.getElementById('detailBody');
    let h = '';

    // Contact sheet image
    if (clip.contact_sheet) {{
        h += `<img class="detail-img" src="${{clip.contact_sheet}}" alt="${{esc(clip.filename)}}" onclick="this.classList.toggle('zoomed')">`;
    }}

    // Title + folder
    h += `<h2>${{esc(clip.filename)}}</h2>`;
    h += `<div class="detail-folder">${{esc(clip.folder)}}</div>`;

    // Summary
    if (clip.summary) h += `<div class="detail-summary">${{esc(clip.summary)}}</div>`;

    // Tags
    let tags = '';
    if (clip.category) tags += `<span class="tag category">${{esc(clip.category)}}</span>`;
    if (clip.subcategory) tags += `<span class="tag subcategory">${{esc(clip.subcategory)}}</span>`;
    if (clip.content_density) tags += `<span class="tag density-${{clip.content_density}}">${{clip.content_density}}</span>`;
    if (clip.section_id) tags += `<span class="tag section">${{esc(clip.section_id)}}</span>`;
    if (clip.language_mix) tags += `<span class="tag lang">${{esc(clip.language_mix)}}</span>`;
    if (clip.hector_state && clip.hector_state !== 'N_A') tags += `<span class="tag hector">H:${{esc(clip.hector_state)}}</span>`;
    tags += `<span class="tag duration">${{formatDuration(clip.duration)}}</span>`;
    if (clip.char_confidence) tags += `<span class="tag confidence-${{clip.char_confidence}}">ID:${{clip.char_confidence}}</span>`;
    h += `<div class="detail-tags">${{tags}}</div>`;

    // Characters
    let charTags = '';
    if (clip.characters_visible) {{
        clip.characters_visible.split(', ').filter(Boolean).forEach(c => {{
            charTags += `<span class="tag char-visible">${{esc(c)}}</span>`;
        }});
    }}
    if (clip.characters_heard_only) {{
        clip.characters_heard_only.split(', ').filter(Boolean).forEach(c => {{
            charTags += `<span class="tag char-heard">${{esc(c)}} (voice)</span>`;
        }});
    }}
    if (clip.characters && !clip.characters_visible && !clip.characters_heard_only) {{
        clip.characters.split(', ').filter(Boolean).forEach(c => {{
            charTags += `<span class="tag char-heard">${{esc(c)}}</span>`;
        }});
    }}
    if (charTags) {{
        h += `<div class="detail-section"><h3>Characters</h3><div class="detail-tags">${{charTags}}</div>`;
        if (clip.char_notes) h += `<div class="char-notes">${{esc(clip.char_notes)}}</div>`;
        h += `</div>`;
    }}

    // Themes
    if (clip.themes) {{
        h += `<div class="detail-section"><h3>Themes</h3>`;
        let themeTags = '';
        clip.themes.split(', ').filter(Boolean).forEach(t => {{
            themeTags += `<span class="tag subcategory">${{esc(t)}}</span>`;
        }});
        h += `<div class="detail-tags">${{themeTags}}</div></div>`;
    }}

    // Technical note
    if (clip.technical_note) {{
        h += `<div class="detail-section"><h3>Technical Notes</h3><div class="tech-note">${{esc(clip.technical_note)}}</div></div>`;
    }}

    // Suggested filename
    if (clip.suggested_filename) {{
        h += `<div class="detail-section"><h3>Suggested Filename</h3><code style="color:#70e070">${{esc(clip.suggested_filename)}}</code></div>`;
    }}

    // Selects
    const selects = clip.selects || [];
    if (selects.length > 0) {{
        h += `<div class="detail-section"><h3>Selects (${{selects.length}})</h3>`;
        // Sort: GOLD first, then GOOD, then ATMOSPHERE
        const typeOrder = {{'GOLD': 0, 'GOOD': 1, 'ATMOSPHERE': 2}};
        const sorted = [...selects].sort((a,b) => (typeOrder[a.type]||9) - (typeOrder[b.type]||9));
        sorted.forEach(s => {{
            h += `<div class="select-item">`;
            h += `<div class="select-header">`;
            h += `<span class="tag select-${{s.type || 'GOOD'}}">${{esc(s.type || '?')}}</span>`;
            if (s.timecode) h += `<span class="select-tc">${{esc(s.timecode)}}</span>`;
            if (s.speaker) h += `<span class="select-speaker">${{esc(s.speaker)}}</span>`;
            h += `</div>`;
            if (s.quote) h += `<div class="select-quote">"${{esc(s.quote)}}"</div>`;
            if (s.why) h += `<div class="select-why">${{esc(s.why)}}</div>`;
            h += `</div>`;
        }});
        h += `</div>`;
    }}

    // Full transcript
    if (clip.transcript_full) {{
        // Highlight GOLD select quotes in the transcript
        let transcriptHtml = esc(clip.transcript_full);
        const goldQuotes = selects.filter(s => s.type === 'GOLD').map(s => s.quote).filter(Boolean);
        goldQuotes.forEach(q => {{
            const escaped = esc(q);
            // Try to find a substring match (first 40 chars to handle minor differences)
            const needle = escaped.substring(0, Math.min(40, escaped.length));
            if (needle.length > 10) {{
                const idx = transcriptHtml.indexOf(needle);
                if (idx !== -1) {{
                    // Find the end of the full quote or a reasonable chunk
                    const endIdx = Math.min(idx + escaped.length + 20, transcriptHtml.length);
                    const matchEnd = transcriptHtml.indexOf('\\n', idx + needle.length);
                    const actualEnd = matchEnd > idx ? Math.min(matchEnd, endIdx) : endIdx;
                    const matchText = transcriptHtml.substring(idx, actualEnd);
                    transcriptHtml = transcriptHtml.substring(0, idx) + '<mark>' + matchText + '</mark>' + transcriptHtml.substring(actualEnd);
                }}
            }}
        }});
        h += `<div class="detail-section"><h3>Full Transcript</h3>`;
        h += `<div class="transcript-full">${{transcriptHtml}}</div>`;
        h += `</div>`;
    }} else {{
        h += `<div class="detail-section"><h3>Transcript</h3><div style="color:#666">No transcript available</div></div>`;
    }}

    body.innerHTML = h;
    document.getElementById('detailPanel').classList.add('open');
    document.getElementById('detailOverlay').classList.add('open');
    document.body.classList.add('detail-open');
    document.getElementById('detailPanel').scrollTop = 0;
}}

function closeDetail() {{
    document.getElementById('detailPanel').classList.remove('open');
    document.getElementById('detailOverlay').classList.remove('open');
    document.body.classList.remove('detail-open');
    // Remove any zoomed images
    document.querySelectorAll('.detail-img.zoomed').forEach(el => el.classList.remove('zoomed'));
    currentDetailIdx = -1;
}}

function navDetail(dir) {{
    if (currentDetailIdx < 0) return;
    const pos = visibleIndices.indexOf(currentDetailIdx);
    if (pos < 0) return;
    const newPos = pos + dir;
    if (newPos >= 0 && newPos < visibleIndices.length) {{
        openDetail(visibleIndices[newPos]);
    }}
}}

document.getElementById('detailOverlay').onclick = closeDetail;

document.addEventListener('keydown', (e) => {{
    if (e.key === 'Escape') {{
        const zoomed = document.querySelector('.detail-img.zoomed');
        if (zoomed) {{ zoomed.classList.remove('zoomed'); return; }}
        if (currentDetailIdx >= 0) {{ closeDetail(); return; }}
    }}
    if (currentDetailIdx >= 0) {{
        if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {{ e.preventDefault(); navDetail(-1); }}
        if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {{ e.preventDefault(); navDetail(1); }}
    }}
}});

document.getElementById('search').addEventListener('input', renderClips);
catSelect.addEventListener('change', renderClips);
subSelect.addEventListener('change', renderClips);
folderSelect.addEventListener('change', renderClips);
charSelect.addEventListener('change', renderClips);
document.getElementById('filterConfidence').addEventListener('change', renderClips);

renderClips();
</script>
</body>
</html>"""

    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)
    return html_path


def main():
    parser = argparse.ArgumentParser(description="Generate contact sheets for video clips.")
    parser.add_argument("--limit", type=int, default=0, help="Max clips (0 = all)")
    parser.add_argument("--folder", type=str, default="", help="Only clips from folders matching pattern")
    parser.add_argument("--category", type=str, default="", help="Only clips with this category")
    parser.add_argument("--force", action="store_true", help="Regenerate existing contact sheets")
    parser.add_argument("--serve", action="store_true", help="Start localhost viewer after generating")
    parser.add_argument("--viewer-only", action="store_true", help="Just rebuild HTML + serve (no frame extraction)")
    parser.add_argument("--workers", type=int, default=4, help="Parallel workers for frame extraction")
    args = parser.parse_args()

    if not config.INVENTORY_CSV.exists():
        print(f"Error: {config.INVENTORY_CSV} not found.")
        sys.exit(1)

    CONTACT_SHEET_DIR.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(config.INVENTORY_CSV)

    # Build clip list
    all_clips = []
    to_generate = []

    for _, row in df.iterrows():
        video_path = Path(row["Full Path"])

        # Skip non-video files
        if video_path.suffix.lower() not in VIDEO_EXTENSIONS:
            # Still include in viewer data but without contact sheet
            all_clips.append({"row": row, "video_path": video_path, "cs_path": None, "is_video": False})
            continue

        # Filter
        if args.folder:
            if args.folder.lower() not in str(video_path.parent).lower():
                continue
        if args.category:
            cat = str(row.get("Category", "")).upper()
            if cat != args.category.upper():
                continue

        cs_path = contact_sheet_path(video_path)
        clip_info = {"row": row, "video_path": video_path, "cs_path": cs_path, "is_video": True}
        all_clips.append(clip_info)

        if not args.viewer_only:
            if args.force or not cs_path.exists():
                to_generate.append(clip_info)

    if args.limit > 0:
        to_generate = to_generate[:args.limit]

    # Generate contact sheets
    if to_generate and not args.viewer_only:
        print(f"\nGenerating {len(to_generate)} contact sheets ({args.workers} workers)...")
        successes = 0
        failures = 0

        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = {}
            for clip in to_generate:
                f = executor.submit(process_one_clip, clip["video_path"], clip["cs_path"])
                futures[f] = clip

            for f in tqdm(as_completed(futures), total=len(futures), desc="Contact sheets"):
                name, success = f.result()
                if success:
                    successes += 1
                else:
                    failures += 1

        print(f"Done: {successes} generated, {failures} failed (audio-only or unreadable)")
    elif args.viewer_only:
        print("Skipping generation, building viewer only...")
    else:
        print("All contact sheets already exist. Use --force to regenerate.")

    # Build viewer data
    print("Building viewer HTML...")
    viewer_clips = []
    analysis_cache = config.ANALYSIS_CACHE
    transcript_cache = config.TRANSCRIPT_CACHE

    for clip in all_clips:
        row = clip["row"]
        video_path = clip["video_path"]
        cid = cache_id(video_path)

        # Load analysis
        analysis = {}
        analysis_file = analysis_cache / f"{cid}.json"
        if analysis_file.exists():
            try:
                with open(analysis_file) as f:
                    analysis = json.load(f)
            except Exception:
                pass

        # Load transcript (full + preview)
        transcript_preview = ""
        transcript_full = ""
        transcript_file = transcript_cache / f"{cid}.json"
        if transcript_file.exists():
            try:
                with open(transcript_file) as f:
                    text = json.load(f).get("full_text", "")
                transcript_full = text.strip()
                lines = [l for l in transcript_full.splitlines() if l.strip()][:8]
                transcript_preview = "\n".join(lines)
            except Exception:
                pass

        # Contact sheet path (relative for HTML)
        cs_relative = None
        if clip["cs_path"] and clip["cs_path"].exists():
            cs_relative = clip["cs_path"].name

        # Folder display
        folder_full = str(video_path.parent)
        # Extract the meaningful part of the folder path
        folder_short = ""
        parts = video_path.parts
        for i, p in enumerate(parts):
            if "alm" in p.lower() or "ssd" in p.lower() or "volumes" in p.lower():
                folder_short = "/".join(parts[i+1:-1]) if i + 1 < len(parts) - 1 else ""
                break
        if not folder_short:
            folder_short = video_path.parent.name

        chars_heard = analysis.get("characters_heard", [])
        themes = analysis.get("themes", [])
        chars_visible = analysis.get("characters_visible", [])
        chars_heard_only = analysis.get("characters_heard_only", [])
        char_confidence = analysis.get("character_id_confidence", "")
        char_notes = analysis.get("character_id_notes", "")

        # Merge all character names for search/filter
        all_chars = set()
        if isinstance(chars_visible, list):
            all_chars.update(chars_visible)
        if isinstance(chars_heard_only, list):
            all_chars.update(chars_heard_only)
        if isinstance(chars_heard, list):
            all_chars.update(chars_heard)
        # Remove generic unknowns from filter
        all_chars.discard("UNKNOWN_PERSON")
        all_chars.discard("UNKNOWN")

        viewer_clips.append({
            "filename": row["File Name"],
            "folder": folder_full,
            "folder_short": folder_short,
            "duration": float(row.get("Duration (s)", -1)) if pd.notna(row.get("Duration (s)")) else -1,
            "category": analysis.get("category", str(row.get("Category", ""))),
            "subcategory": analysis.get("subcategory", ""),
            "content_density": analysis.get("content_density", ""),
            "hector_state": analysis.get("hector_state", ""),
            "summary": analysis.get("summary", ""),
            "characters": ", ".join(chars_heard) if isinstance(chars_heard, list) else str(chars_heard),
            "characters_visible": ", ".join(chars_visible) if isinstance(chars_visible, list) else "",
            "characters_heard_only": ", ".join(chars_heard_only) if isinstance(chars_heard_only, list) else "",
            "all_characters": sorted(all_chars),
            "char_confidence": char_confidence,
            "char_notes": char_notes,
            "themes": ", ".join(themes) if isinstance(themes, list) else str(themes),
            "visual_description": analysis.get("visual_description", ""),
            "transcript_preview": transcript_preview,
            "transcript_full": transcript_full,
            "selects": analysis.get("selects", []),
            "technical_note": analysis.get("technical_note", ""),
            "language_mix": analysis.get("language_mix", ""),
            "section_id": analysis.get("section_id", ""),
            "suggested_filename": analysis.get("suggested_filename", ""),
            "contact_sheet": cs_relative,
        })

    html_path = generate_viewer_html(viewer_clips)
    print(f"Viewer HTML: {html_path}")
    print(f"Total clips in viewer: {len(viewer_clips)} ({sum(1 for c in viewer_clips if c['contact_sheet'])} with contact sheets)")

    if args.serve or args.viewer_only:
        import http.server
        import functools

        port = 8899
        print(f"\nServing at http://localhost:{port}/viewer.html")
        print("Press Ctrl+C to stop.\n")

        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(CONTACT_SHEET_DIR))
        with http.server.HTTPServer(("", port), handler) as httpd:
            try:
                # Open in browser
                subprocess.Popen(["open", f"http://localhost:{port}/viewer.html"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                httpd.serve_forever()
            except KeyboardInterrupt:
                print("\nStopped.")


if __name__ == "__main__":
    main()
