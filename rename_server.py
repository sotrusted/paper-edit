#!/usr/bin/env python3
"""
Web-based interactive file rename server.

Serves the contact sheet viewer with rename controls. Approve/deny/edit
suggested filenames from the browser. Renames are applied to disk and
logged to output/rename_log.json.

Usage:
  uv run python rename_server.py                # start on port 8899
  uv run python rename_server.py --port 9000    # custom port
  uv run python rename_server.py --dry-run      # log only, don't rename
"""

import argparse
import hashlib
import json
import os
import sys
import urllib.parse
from datetime import datetime
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

import pandas as pd

import config

CONTACT_SHEET_DIR = config.OUTPUT_DIR / "contact_sheets"
RENAME_LOG = config.OUTPUT_DIR / "rename_log.json"
FLAGGED_SUMMARIES_FILE = config.OUTPUT_DIR / "flagged_summaries.json"


def cache_id(video_path: Path) -> str:
    path_hash = hashlib.md5(str(video_path.resolve()).encode("utf-8")).hexdigest()[:8]
    return f"{video_path.stem}_{path_hash}"


def load_rename_log() -> dict:
    if RENAME_LOG.exists():
        with open(RENAME_LOG, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"renames": [], "skips": [], "created_at": datetime.now().isoformat()}


def save_rename_log(log: dict) -> None:
    with open(RENAME_LOG, "w", encoding="utf-8") as f:
        json.dump(log, f, indent=2)


def load_flagged_summaries() -> list[str]:
    if FLAGGED_SUMMARIES_FILE.exists():
        with open(FLAGGED_SUMMARIES_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_flagged_summaries(flagged: list[str]) -> None:
    with open(FLAGGED_SUMMARIES_FILE, "w", encoding="utf-8") as f:
        json.dump(flagged, f, indent=2)


def _is_generic_filename(stem: str) -> bool:
    """Check if a filename stem is generic/uninformative (camera-default or just numbers).
    Returns True for names like: 00012, IMG_4207, AA015101, REC_0001, MVI_3842,
    GX010045, CLIP0001, video1732462382, ZOOM0004_LR, etc.
    Returns False for descriptive names like: 230308_dj_talking, hector_drums_night, etc.
    """
    import re
    s = stem.strip()
    # Pure numbers (00012, 00080)
    if re.fullmatch(r'\d+', s):
        return True
    # Camera prefix + numbers: IMG_1234, MVI_1234, DSC_1234, REC_0001, CLIP0001, GX010045
    if re.fullmatch(r'(?i)(IMG|MVI|DSC|REC|DJI|GX|GP|CLIP|MOV|VID|P)\d*[_\-]?\d+', s):
        return True
    # Panasonic MXF: AA012301, AA015101
    if re.fullmatch(r'(?i)AA\d{4,}', s):
        return True
    # video + unix timestamp: video1732462382
    if re.fullmatch(r'(?i)video\d{8,}', s):
        return True
    # ZOOM recorder: ZOOM0004_LR, ZOOM0020_LR-0005
    if re.fullmatch(r'(?i)ZOOM\d+.*', s):
        return True
    # Audio recorder defaults: 081010-000, 141114_0005, 160918_0129, 150111_0057
    if re.fullmatch(r'\d{6,8}[_\-]\d{3,4}', s):
        return True
    # Just a date prefix with no description: 230308, 221118
    if re.fullmatch(r'\d{6}', s):
        return True
    # Number with single generic word: 00017 tom working (borderline but let it through)
    # Summer Shenanigans... (descriptive, skip)
    return False


def build_clips_data() -> list[dict]:
    """Build the full clips data array for the viewer."""
    df = pd.read_csv(config.INVENTORY_CSV)
    analysis_cache = config.ANALYSIS_CACHE
    transcript_cache = config.TRANSCRIPT_CACHE

    clips = []
    for _, row in df.iterrows():
        video_path = Path(row["Full Path"])
        cid = cache_id(video_path)

        # Include clips under raw/ or audio recordings
        path_str = str(video_path)
        if "/raw/" not in path_str and "/audio" not in path_str.lower():
            continue

        # Load analysis
        analysis = {}
        analysis_file = analysis_cache / f"{cid}.json"
        if analysis_file.exists():
            try:
                with open(analysis_file) as f:
                    analysis = json.load(f)
            except Exception:
                pass

        if not analysis.get("selects"):
            continue

        # Only include clips with generic/uninformative filenames
        fname = row["File Name"]
        stem = Path(fname).stem
        if not _is_generic_filename(stem):
            continue

        # Load transcript
        transcript_full = ""
        transcript_preview = ""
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

        # Contact sheet
        cs_file = CONTACT_SHEET_DIR / f"{cid}_contact.jpg"
        cs_relative = cs_file.name if cs_file.exists() else None

        # Folder display
        folder_full = str(video_path.parent)
        folder_short = ""
        parts = video_path.parts
        for i, p in enumerate(parts):
            if "ssd" in p.lower() or "volumes" in p.lower():
                folder_short = "/".join(parts[i+1:-1]) if i + 1 < len(parts) - 1 else ""
                break
        if not folder_short:
            folder_short = video_path.parent.name

        chars_heard = analysis.get("characters_heard", [])
        themes = analysis.get("themes", [])
        chars_visible = analysis.get("characters_visible", [])
        chars_heard_only = analysis.get("characters_heard_only", [])
        all_chars = set()
        if isinstance(chars_visible, list):
            all_chars.update(chars_visible)
        if isinstance(chars_heard_only, list):
            all_chars.update(chars_heard_only)
        if isinstance(chars_heard, list):
            all_chars.update(chars_heard)
        all_chars.discard("UNKNOWN_PERSON")
        all_chars.discard("UNKNOWN")

        clips.append({
            "filename": row["File Name"],
            "full_path": str(video_path),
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
            "char_confidence": analysis.get("character_id_confidence", ""),
            "char_notes": analysis.get("character_id_notes", ""),
            "themes": ", ".join(themes) if isinstance(themes, list) else str(themes),
            "transcript_preview": transcript_preview,
            "transcript_full": transcript_full,
            "selects": analysis.get("selects", []),
            "technical_note": analysis.get("technical_note", ""),
            "language_mix": analysis.get("language_mix", ""),
            "section_id": analysis.get("section_id", ""),
            "suggested_filename": analysis.get("suggested_filename") or "",
            "clip_date": (config.extract_clip_date(str(video_path)) or "")[2:] or "",  # YYMMDD
            "contact_sheet": cs_relative,
        })

    return clips


def generate_rename_viewer(clips_data: list[dict], rename_log: dict, dry_run: bool = False) -> str:
    """Generate the full HTML viewer with rename controls."""
    viewer_data = json.dumps(clips_data)
    decided_paths = set()
    for r in rename_log.get("renames", []):
        decided_paths.add(r["old_path"])
    for s in rename_log.get("skips", []):
        decided_paths.add(s)
    decided_json = json.dumps(list(decided_paths))
    flagged_json = json.dumps(load_flagged_summaries())
    dry_run_js = "true" if dry_run else "false"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ALM Rename Tool</title>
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
.header h1 {{ font-size: 16px; color: #fff; margin-right: 12px; white-space: nowrap; }}
.header input, .header select {{
    background: #2a2a2a; color: #e0e0e0; border: 1px solid #444;
    padding: 6px 10px; border-radius: 4px; font-family: inherit; font-size: 13px;
}}
.header input {{ width: 300px; }}
.header select {{ min-width: 140px; }}
.mode-btn {{
    padding: 6px 14px; border-radius: 4px; font-family: inherit; font-size: 13px;
    cursor: pointer; font-weight: bold; border: 2px solid;
}}
.mode-btn.active {{ background: #2a5a2a; color: #70e070; border-color: #70e070; }}
.mode-btn.inactive {{ background: #2a2a2a; color: #888; border-color: #444; }}
.stats {{ color: #888; margin-left: auto; white-space: nowrap; }}

.grid {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(500px, 1fr));
    gap: 16px; padding: 16px;
}}

.card {{
    background: #222; border: 1px solid #333; border-radius: 6px;
    overflow: hidden; cursor: pointer; transition: border-color 0.2s;
}}
.card:hover {{ border-color: #666; }}
.card.has-suggestion {{ border-left: 3px solid #f0d050; }}
.card.decided {{ opacity: 0.4; }}
.card img {{ width: 100%; display: block; }}
.card-meta {{ padding: 10px 12px; }}
.card-meta .filename {{ color: #fff; font-weight: bold; font-size: 14px; margin-bottom: 4px; }}
.card-meta .suggested {{ color: #f0d050; font-size: 12px; margin-bottom: 4px; }}
.card-meta .folder {{ color: #888; font-size: 11px; margin-bottom: 6px; word-break: break-all; }}
.card-meta .tags {{ display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 6px; }}
.tag {{ padding: 2px 8px; border-radius: 3px; font-size: 11px; font-weight: bold; }}
.tag.category {{ background: #2a4a6a; color: #7cb3e0; }}
.tag.subcategory {{ background: #4a3a2a; color: #e0b070; }}
.tag.density-HIGH {{ background: #2a5a2a; color: #70e070; }}
.tag.density-MEDIUM {{ background: #5a5a2a; color: #e0e070; }}
.tag.density-LOW {{ background: #5a2a2a; color: #e07070; }}
.tag.hector {{ background: #4a2a5a; color: #c070e0; }}
.tag.duration {{ background: #333; color: #aaa; }}
.tag.char-visible {{ background: #2a5a4a; color: #70e0b0; }}
.tag.char-heard {{ background: #3a3a5a; color: #a0a0e0; }}
.tag.section {{ background: #3a3a3a; color: #c0c0c0; }}
.tag.lang {{ background: #2a3a4a; color: #90b0d0; }}
.tag.select-GOLD {{ background: #5a4a1a; color: #f0d050; }}
.tag.select-GOOD {{ background: #2a4a2a; color: #80d080; }}
.tag.select-ATMOSPHERE {{ background: #3a3a4a; color: #9090c0; }}
.tag.rename-status {{ background: #5a4a1a; color: #f0d050; }}
.card-meta .summary {{ color: #bbb; font-size: 12px; line-height: 1.4; margin-bottom: 6px; }}
.card-meta .themes {{ color: #777; font-size: 11px; }}
.card-meta .transcript-preview {{ color: #888; font-size: 11px; margin-top: 6px; white-space: pre-wrap; max-height: 60px; overflow: hidden; }}

/* Detail Panel */
.detail-overlay {{
    display: none; position: fixed; top: 0; left: 0; width: 100vw; height: 100vh;
    background: rgba(0,0,0,0.7); z-index: 300;
}}
.detail-overlay.open {{ display: block; }}
.detail-panel {{
    position: fixed; top: 0; right: 0;
    width: 55vw; min-width: 600px; max-width: 900px;
    height: 100vh; z-index: 310;
    background: #1a1a1a; border-left: 2px solid #444;
    overflow-y: auto;
    transform: translateX(100%); transition: transform 0.25s ease;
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

.detail-body {{ padding: 16px; }}
.detail-body .detail-img {{
    width: 100%; border-radius: 4px; margin-bottom: 16px; cursor: pointer;
}}
.detail-body .detail-img.zoomed {{
    position: fixed; top: 0; left: 0; width: 100vw; height: 100vh;
    object-fit: contain; z-index: 400; background: rgba(0,0,0,0.95); border-radius: 0;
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

/* Rename controls */
.rename-box {{
    background: #1a1a0a; border: 2px solid #5a4a1a; border-radius: 6px;
    padding: 16px; margin-bottom: 20px;
}}
.rename-box h3 {{ color: #f0d050; margin-bottom: 12px; border-bottom-color: #5a4a1a; }}
.rename-box .current-name {{ color: #888; margin-bottom: 8px; }}
.rename-box .rename-input {{
    width: 100%; background: #222; color: #f0d050; border: 1px solid #444;
    padding: 8px 12px; border-radius: 4px; font-family: inherit; font-size: 16px;
    font-weight: bold; margin-bottom: 12px; box-sizing: border-box;
}}
.rename-box .rename-input:focus {{
    border-color: #f0d050; outline: none;
}}
.btn-regen {{
    background: #2a2a4a; color: #7cb3e0; border: 1px solid #7cb3e0; cursor: pointer;
    padding: 8px 14px; border-radius: 4px; font-family: inherit; font-size: 13px;
    white-space: nowrap; flex-shrink: 0; transition: all 0.2s;
}}
.btn-regen:hover {{ background: #3a3a6a; }}
.btn-regen:disabled {{ opacity: 0.5; cursor: wait; }}
.btn-flag-summary {{
    background: transparent; border: 1px solid #555; color: #888; cursor: pointer;
    padding: 2px 8px; border-radius: 4px; font-size: 14px; flex-shrink: 0;
    transition: all 0.2s;
}}
.btn-flag-summary:hover {{ border-color: #e07070; color: #e07070; }}
.btn-flag-summary.flagged {{ background: #e07070; color: #fff; border-color: #e07070; }}
.rename-actions {{
    display: flex; gap: 10px; align-items: center;
}}
.rename-actions button {{
    padding: 10px 24px; border-radius: 4px; font-family: inherit;
    font-size: 14px; font-weight: bold; cursor: pointer; border: 2px solid;
    transition: all 0.15s;
}}
.btn-approve {{ background: #2a5a2a; color: #70e070; border-color: #70e070; }}
.btn-approve:hover {{ background: #3a7a3a; }}
.btn-deny {{ background: #5a2a2a; color: #e07070; border-color: #e07070; }}
.btn-deny:hover {{ background: #7a3a3a; }}
.btn-edit {{ background: #3a3a2a; color: #e0e070; border-color: #e0e070; }}
.btn-edit:hover {{ background: #4a4a3a; }}
.rename-actions .shortcut {{ color: #666; font-size: 11px; }}
.rename-status-msg {{
    margin-top: 10px; padding: 8px 12px; border-radius: 4px;
    font-weight: bold; display: none;
}}
.rename-status-msg.success {{ display: block; background: #1a3a1a; color: #70e070; }}
.rename-status-msg.skipped {{ display: block; background: #3a1a1a; color: #e07070; }}
.rename-status-msg.error {{ display: block; background: #3a1a1a; color: #e07070; }}

/* Selects */
.select-item {{
    background: #222; border: 1px solid #333; border-radius: 4px;
    padding: 10px 12px; margin-bottom: 8px;
}}
.select-item .select-header {{ display: flex; gap: 8px; align-items: center; margin-bottom: 4px; }}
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
</style>
</head>
<body>

<div class="header">
    <h1>ALM Rename Tool</h1>
    <button class="mode-btn active" id="renameMode" onclick="toggleRenameMode()">
        Rename Mode: ON
    </button>
    <input type="text" id="search" placeholder="Search filename, summary, transcript...">
    <select id="filterCategory"><option value="">All categories</option></select>
    <select id="filterFolder"><option value="">All folders</option></select>
    <select id="filterCharacter"><option value="">All characters</option></select>
    <span class="stats" id="stats"></span>
</div>

<div class="grid" id="grid"></div>

<div class="detail-overlay" id="detailOverlay"></div>
<div class="detail-panel" id="detailPanel">
    <div class="detail-close">
        <div class="detail-nav">
            <button onclick="navDetail(-1)" title="Previous (Left arrow)">&#9664; Prev</button>
            <button onclick="navDetail(1)" title="Next (Right arrow)">Next &#9654;</button>
        </div>
        <button onclick="closeDetail()">Close (Esc)</button>
    </div>
    <div class="detail-body" id="detailBody"></div>
</div>

<script>
const CLIPS = {viewer_data};
const DRY_RUN = {dry_run_js};
let decidedPaths = new Set({decided_json});
let flaggedSummaries = new Set({flagged_json});
let renameMode = true;
let currentDetailIdx = -1;
let visibleIndices = [];

function esc(s) {{ if (!s) return ''; return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }}
function formatDuration(s) {{
    if (!s || s < 0) return '??:??';
    return Math.floor(s/60) + ':' + String(Math.floor(s%60)).padStart(2,'0');
}}

// Build filters
const categories = [...new Set(CLIPS.map(c => c.category).filter(Boolean))].sort();
const folders = [...new Set(CLIPS.map(c => c.folder_short).filter(Boolean))].sort();
const allChars = [...new Set(CLIPS.flatMap(c => c.all_characters || []).filter(Boolean))].sort();

const catSelect = document.getElementById('filterCategory');
categories.forEach(c => {{ const o = document.createElement('option'); o.value = c; o.textContent = c; catSelect.appendChild(o); }});
const folderSelect = document.getElementById('filterFolder');
folders.forEach(c => {{ const o = document.createElement('option'); o.value = c; o.textContent = c; folderSelect.appendChild(o); }});
const charSelect = document.getElementById('filterCharacter');
allChars.forEach(c => {{ const o = document.createElement('option'); o.value = c; o.textContent = c; charSelect.appendChild(o); }});

function toggleRenameMode() {{
    renameMode = !renameMode;
    const btn = document.getElementById('renameMode');
    btn.textContent = 'Rename Mode: ' + (renameMode ? 'ON' : 'OFF');
    btn.className = 'mode-btn ' + (renameMode ? 'active' : 'inactive');
    renderClips();
}}

function renderClips() {{
    const search = document.getElementById('search').value.toLowerCase();
    const catFilter = catSelect.value;
    const folderFilter = folderSelect.value;
    const charFilter = charSelect.value;

    const grid = document.getElementById('grid');
    grid.innerHTML = '';
    visibleIndices = [];
    let shown = 0;
    let needsReview = 0;

    CLIPS.forEach((clip, idx) => {{
        // In rename mode, only show clips with suggestions that haven't been decided
        if (renameMode) {{
            if (!clip.suggested_filename) return;
            if (decidedPaths.has(clip.full_path)) return;
        }}
        if (catFilter && clip.category !== catFilter) return;
        if (folderFilter && clip.folder_short !== folderFilter) return;
        if (charFilter && !(clip.all_characters || []).includes(charFilter)) return;
        if (search) {{
            const haystack = [clip.filename, clip.summary, clip.folder, clip.characters,
                clip.characters_visible, clip.characters_heard_only, clip.themes,
                clip.transcript_full, clip.suggested_filename].join(' ').toLowerCase();
            if (!haystack.includes(search)) return;
        }}

        shown++;
        visibleIndices.push(idx);
        if (clip.suggested_filename && !decidedPaths.has(clip.full_path)) needsReview++;

        const card = document.createElement('div');
        const isDecided = decidedPaths.has(clip.full_path);
        card.className = 'card' + (clip.suggested_filename ? ' has-suggestion' : '') + (isDecided ? ' decided' : '');
        card.onclick = () => openDetail(idx);

        let tagsHtml = '';
        if (clip.category) tagsHtml += `<span class="tag category">${{esc(clip.category)}}</span>`;
        if (clip.subcategory) tagsHtml += `<span class="tag subcategory">${{esc(clip.subcategory)}}</span>`;
        if (clip.content_density) tagsHtml += `<span class="tag density-${{clip.content_density}}">${{clip.content_density}}</span>`;
        tagsHtml += `<span class="tag duration">${{formatDuration(clip.duration)}}</span>`;

        let charTagsHtml = '';
        if (clip.characters_visible) {{
            clip.characters_visible.split(', ').filter(Boolean).forEach(c => {{
                charTagsHtml += `<span class="tag char-visible">${{esc(c)}}</span>`;
            }});
        }}

        let metaHtml = `<div class="filename">${{esc(clip.filename)}}</div>`;
        if (clip.suggested_filename) {{
            metaHtml += `<div class="suggested">&#8594; ${{esc(clip.suggested_filename)}}</div>`;
        }}
        metaHtml += `<div class="folder">${{esc(clip.folder_short)}}</div>`;
        metaHtml += `<div class="tags">${{tagsHtml}}</div>`;
        if (charTagsHtml) metaHtml += `<div class="tags">${{charTagsHtml}}</div>`;
        if (clip.summary) metaHtml += `<div class="summary">${{esc(clip.summary)}}</div>`;

        let imgHtml = '';
        if (clip.contact_sheet) {{
            imgHtml = `<img src="${{clip.contact_sheet}}" alt="${{esc(clip.filename)}}" loading="lazy">`;
        }} else {{
            imgHtml = `<div style="height:100px;background:#111;display:flex;align-items:center;justify-content:center;color:#555">Audio only</div>`;
        }}

        card.innerHTML = imgHtml + `<div class="card-meta">${{metaHtml}}</div>`;
        grid.appendChild(card);
    }});

    document.getElementById('stats').textContent = renameMode
        ? `${{shown}} to review | ${{decidedPaths.size}} decided`
        : `${{shown}} / ${{CLIPS.length}} clips`;
}}

function openDetail(idx) {{
    currentDetailIdx = idx;
    const clip = CLIPS[idx];
    const body = document.getElementById('detailBody');
    let h = '';

    // ─── RENAME CONTROLS (top of panel) ───
    if (clip.suggested_filename && !decidedPaths.has(clip.full_path)) {{
        // Build date-prefixed suggested name
        const ext = clip.filename.substring(clip.filename.lastIndexOf('.'));
        let sugName = clip.suggested_filename;
        // If suggested name exists, apply date prefix
        if (sugName && clip.clip_date) {{
            // Strip any existing YYMMDD or YYYYMMDD prefix from suggested name
            const stripped = sugName.replace(/^\\d{{6,8}}[_\\s-]?/, '');
            sugName = clip.clip_date + '_' + stripped;
        }} else if (sugName && !clip.clip_date) {{
            // No date available, leave as-is
        }}

        h += `<div class="rename-box" id="renameBox">`;
        h += `<h3>Rename Suggestion</h3>`;
        h += `<div class="current-name">Current: <strong>${{esc(clip.filename)}}</strong></div>`;
        if (clip.clip_date) {{
            h += `<div style="color:#7cb3e0;font-size:12px;margin-bottom:4px">Date: ${{clip.clip_date}}</div>`;
        }} else {{
            h += `<div style="color:#e07070;font-size:12px;margin-bottom:4px">No date detected</div>`;
        }}
        h += `<div style="display:flex;gap:8px;align-items:center;margin-bottom:12px">`;
        h += `<input class="rename-input" id="renameInput" value="${{esc(sugName)}}" placeholder="Enter filename..." style="margin-bottom:0;flex:1">`;
        h += `<button class="btn-regen" id="regenBtn" onclick="regenerateName()" title="Regenerate name using vision">&#x1f441; Regen</button>`;
        h += `</div>`;
        h += `<div class="rename-actions">`;
        h += `<button class="btn-approve" onclick="doRename('approve')">&#10003; Approve <span class="shortcut">[1]</span></button>`;
        h += `<button class="btn-deny" onclick="doRename('skip')">&#10007; Skip <span class="shortcut">[2]</span></button>`;
        h += `</div>`;
        h += `<div class="rename-status-msg" id="renameStatus"></div>`;
        h += `</div>`;
    }} else if (decidedPaths.has(clip.full_path)) {{
        h += `<div class="rename-box" style="border-color:#333;background:#1a1a1a">`;
        h += `<h3 style="color:#666">Already Reviewed</h3>`;
        h += `</div>`;
    }}

    // Contact sheet
    if (clip.contact_sheet) {{
        h += `<img class="detail-img" src="${{clip.contact_sheet}}" alt="${{esc(clip.filename)}}" onclick="this.classList.toggle('zoomed')">`;
    }}

    // Title + folder
    h += `<h2>${{esc(clip.filename)}}</h2>`;
    h += `<div class="detail-folder">${{esc(clip.folder)}}</div>`;
    if (clip.summary) {{
        const flagged = flaggedSummaries.has(clip.full_path);
        h += `<div class="detail-summary" style="display:flex;align-items:flex-start;gap:8px">`;
        h += `<span style="flex:1">${{esc(clip.summary)}}</span>`;
        h += `<button class="btn-flag-summary ${{flagged ? 'flagged' : ''}}" onclick="toggleFlagSummary()" title="${{flagged ? 'Unflag summary' : 'Flag summary as wrong'}}">&#9873;</button>`;
        h += `</div>`;
    }}

    // Tags
    let tags = '';
    if (clip.category) tags += `<span class="tag category">${{esc(clip.category)}}</span>`;
    if (clip.subcategory) tags += `<span class="tag subcategory">${{esc(clip.subcategory)}}</span>`;
    if (clip.content_density) tags += `<span class="tag density-${{clip.content_density}}">${{clip.content_density}}</span>`;
    if (clip.section_id) tags += `<span class="tag section">${{esc(clip.section_id)}}</span>`;
    if (clip.language_mix) tags += `<span class="tag lang">${{esc(clip.language_mix)}}</span>`;
    if (clip.hector_state && clip.hector_state !== 'N_A') tags += `<span class="tag hector">H:${{esc(clip.hector_state)}}</span>`;
    tags += `<span class="tag duration">${{formatDuration(clip.duration)}}</span>`;
    h += `<div class="detail-tags">${{tags}}</div>`;

    // Characters
    let charTags = '';
    if (clip.characters_visible) clip.characters_visible.split(', ').filter(Boolean).forEach(c => {{ charTags += `<span class="tag char-visible">${{esc(c)}}</span>`; }});
    if (clip.characters_heard_only) clip.characters_heard_only.split(', ').filter(Boolean).forEach(c => {{ charTags += `<span class="tag char-heard">${{esc(c)}} (voice)</span>`; }});
    if (charTags) {{
        h += `<div class="detail-section"><h3>Characters</h3><div class="detail-tags">${{charTags}}</div>`;
        if (clip.char_notes) h += `<div style="color:#8a8;font-style:italic;margin-top:4px">${{esc(clip.char_notes)}}</div>`;
        h += `</div>`;
    }}

    // Themes
    if (clip.themes) {{
        h += `<div class="detail-section"><h3>Themes</h3><div class="detail-tags">`;
        clip.themes.split(', ').filter(Boolean).forEach(t => {{ h += `<span class="tag subcategory">${{esc(t)}}</span>`; }});
        h += `</div></div>`;
    }}

    // Technical note
    if (clip.technical_note) {{
        h += `<div class="detail-section"><h3>Technical Notes</h3><div style="color:#a88;font-size:12px">${{esc(clip.technical_note)}}</div></div>`;
    }}

    // Selects
    const selects = clip.selects || [];
    if (selects.length > 0) {{
        h += `<div class="detail-section"><h3>Selects (${{selects.length}})</h3>`;
        const typeOrder = {{'GOLD': 0, 'GOOD': 1, 'ATMOSPHERE': 2}};
        [...selects].sort((a,b) => (typeOrder[a.type]||9) - (typeOrder[b.type]||9)).forEach(s => {{
            h += `<div class="select-item"><div class="select-header">`;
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
        let transcriptHtml = esc(clip.transcript_full);
        const goldQuotes = selects.filter(s => s.type === 'GOLD').map(s => s.quote).filter(Boolean);
        goldQuotes.forEach(q => {{
            const escaped = esc(q);
            const needle = escaped.substring(0, Math.min(40, escaped.length));
            if (needle.length > 10) {{
                const i = transcriptHtml.indexOf(needle);
                if (i !== -1) {{
                    const end = transcriptHtml.indexOf('\\n', i + needle.length);
                    const actualEnd = end > i ? end : Math.min(i + escaped.length + 20, transcriptHtml.length);
                    transcriptHtml = transcriptHtml.substring(0, i) + '<mark>' + transcriptHtml.substring(i, actualEnd) + '</mark>' + transcriptHtml.substring(actualEnd);
                }}
            }}
        }});
        h += `<div class="detail-section"><h3>Full Transcript</h3><div class="transcript-full">${{transcriptHtml}}</div></div>`;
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
    document.querySelectorAll('.detail-img.zoomed').forEach(el => el.classList.remove('zoomed'));
    currentDetailIdx = -1;
}}

let lastNavPos = -1;  // track position in visibleIndices after decisions

function navDetail(dir) {{
    if (currentDetailIdx < 0) return;
    let pos = visibleIndices.indexOf(currentDetailIdx);
    // If current clip was removed (decided), use last known position
    if (pos < 0) pos = lastNavPos;
    if (pos < 0) return;
    const newPos = pos + dir;
    if (newPos >= 0 && newPos < visibleIndices.length) {{
        openDetail(visibleIndices[newPos]);
    }}
}}


async function regenerateName() {{
    if (currentDetailIdx < 0) return;
    const clip = CLIPS[currentDetailIdx];
    const btn = document.getElementById('regenBtn');
    const input = document.getElementById('renameInput');
    const statusEl = document.getElementById('renameStatus');
    if (btn) {{ btn.disabled = true; btn.textContent = '... analyzing'; }}
    if (statusEl) {{ statusEl.className = 'rename-status-msg'; statusEl.textContent = 'Extracting frames and analyzing with vision...'; }}
    try {{
        const resp = await fetch('/api/regenerate-name', {{
            method: 'POST',
            headers: {{ 'Content-Type': 'application/json' }},
            body: JSON.stringify({{ full_path: clip.full_path, filename: clip.filename }})
        }});
        const result = await resp.json();
        if (result.ok && result.suggested_filename) {{
            let newName = result.suggested_filename;
            // Apply date prefix
            if (clip.clip_date) {{
                const stripped = newName.replace(/^\d{{6,8}}[_\s-]?/, '');
                newName = clip.clip_date + '_' + stripped;
            }}
            if (input) input.value = newName;
            if (statusEl) {{ statusEl.className = 'rename-status-msg success'; statusEl.textContent = 'Regenerated via vision'; }}
        }} else {{
            if (statusEl) {{ statusEl.className = 'rename-status-msg error'; statusEl.textContent = result.error || 'Failed to regenerate'; }}
        }}
    }} catch (e) {{
        if (statusEl) {{ statusEl.className = 'rename-status-msg error'; statusEl.textContent = 'Network error: ' + e.message; }}
    }} finally {{
        if (btn) {{ btn.disabled = false; btn.innerHTML = '&#x1f441; Regen'; }}
    }}
}}

async function toggleFlagSummary() {{
    if (currentDetailIdx < 0) return;
    const clip = CLIPS[currentDetailIdx];
    try {{
        const resp = await fetch('/api/flag-summary', {{
            method: 'POST',
            headers: {{ 'Content-Type': 'application/json' }},
            body: JSON.stringify({{ full_path: clip.full_path }})
        }});
        const result = await resp.json();
        if (result.ok) {{
            if (result.flagged) {{
                flaggedSummaries.add(clip.full_path);
            }} else {{
                flaggedSummaries.delete(clip.full_path);
            }}
            // Update button state
            const btn = document.querySelector('.btn-flag-summary');
            if (btn) {{
                btn.classList.toggle('flagged', result.flagged);
                btn.title = result.flagged ? 'Unflag summary' : 'Flag summary as wrong';
            }}
        }}
    }} catch (e) {{
        console.error('Flag error:', e);
    }}
}}

async function doRename(action) {{
    if (currentDetailIdx < 0) return;
    const clip = CLIPS[currentDetailIdx];
    const statusEl = document.getElementById('renameStatus');

    // Get name from the editable input
    const renameInput = document.getElementById('renameInput');
    let newName = renameInput ? renameInput.value.trim() : clip.suggested_filename;
    if (!newName) {{ statusEl.className = 'rename-status-msg error'; statusEl.textContent = 'Name cannot be empty'; return; }}

    try {{
        const resp = await fetch('/api/rename', {{
            method: 'POST',
            headers: {{ 'Content-Type': 'application/json' }},
            body: JSON.stringify({{
                action: action,
                full_path: clip.full_path,
                old_name: clip.filename,
                new_name: newName,
            }})
        }});
        const result = await resp.json();

        if (result.ok) {{
            decidedPaths.add(clip.full_path);
            if (action === 'approve') {{
                statusEl.className = 'rename-status-msg success';
                statusEl.textContent = DRY_RUN
                    ? `[DRY RUN] Would rename to: ${{newName}}`
                    : `Renamed to: ${{newName}}`;
            }} else {{
                statusEl.className = 'rename-status-msg skipped';
                statusEl.textContent = 'Skipped';
            }}
            // Disable buttons
            document.querySelectorAll('.rename-actions button').forEach(b => b.disabled = true);
            // Find next clip BEFORE re-rendering (since current will be removed from list)
            const curPos = visibleIndices.indexOf(currentDetailIdx);
            const nextIdx = (curPos >= 0 && curPos + 1 < visibleIndices.length) ? visibleIndices[curPos + 1] : -1;
            lastNavPos = curPos;
            // Auto-advance after brief delay
            setTimeout(() => {{
                renderClips();
                if (nextIdx >= 0) {{
                    openDetail(nextIdx);
                }} else {{
                    closeDetail();
                }}
            }}, 300);
        }} else {{
            statusEl.className = 'rename-status-msg error';
            statusEl.textContent = result.error || 'Unknown error';
        }}
    }} catch (e) {{
        statusEl.className = 'rename-status-msg error';
        statusEl.textContent = 'Network error: ' + e.message;
    }}
}}

document.getElementById('detailOverlay').onclick = closeDetail;

document.addEventListener('keydown', (e) => {{
    // Don't intercept when editing
    const inRenameInput = e.target.id === 'renameInput';
    if (inRenameInput) {{
        if (e.key === 'Enter') {{ doRename('approve'); e.preventDefault(); }}
        if (e.key === 'Escape') {{ e.target.blur(); e.preventDefault(); }}
        return;
    }}
    if (e.key === 'Escape') {{
        const zoomed = document.querySelector('.detail-img.zoomed');
        if (zoomed) {{ zoomed.classList.remove('zoomed'); return; }}
        if (currentDetailIdx >= 0) {{ closeDetail(); return; }}
    }}
    if (currentDetailIdx >= 0) {{
        if (e.key === 'ArrowLeft') {{ e.preventDefault(); navDetail(-1); }}
        if (e.key === 'ArrowRight') {{ e.preventDefault(); navDetail(1); }}
        if (e.key === '1') {{ e.preventDefault(); doRename('approve'); }}
        if (e.key === '2') {{ e.preventDefault(); doRename('skip'); }}
        if (e.key === 'e' || e.key === 'E') {{ e.preventDefault(); document.getElementById('renameInput')?.focus(); document.getElementById('renameInput')?.select(); }}
    }}
}});

document.getElementById('search').addEventListener('input', renderClips);
catSelect.addEventListener('change', renderClips);
folderSelect.addEventListener('change', renderClips);
charSelect.addEventListener('change', renderClips);

renderClips();
// Auto-open first clip in rename mode
if (renameMode && visibleIndices.length > 0) {{
    openDetail(visibleIndices[0]);
}}
</script>
</body>
</html>"""


class RenameHandler(SimpleHTTPRequestHandler):
    """HTTP handler that serves static files + rename API."""

    dry_run = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(CONTACT_SHEET_DIR), **kwargs)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/" or parsed.path == "/rename.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            clips = build_clips_data()
            rename_log = load_rename_log()
            html = generate_rename_viewer(clips, rename_log, dry_run=self.dry_run)
            self.wfile.write(html.encode("utf-8"))
        else:
            super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/rename":
            content_len = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(content_len))
            result = self.handle_rename(body)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(result).encode("utf-8"))
        elif parsed.path == "/api/flag-summary":
            content_len = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(content_len))
            result = self.handle_flag_summary(body)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(result).encode("utf-8"))
        elif parsed.path == "/api/regenerate-name":
            content_len = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(content_len))
            result = self.handle_regenerate_name(body)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(result).encode("utf-8"))
        else:
            self.send_error(404)

    def handle_rename(self, body: dict) -> dict:
        action = body.get("action", "")
        full_path = body.get("full_path", "")
        old_name = body.get("old_name", "")
        new_name = body.get("new_name", "")

        rename_log = load_rename_log()

        if action == "skip":
            rename_log.setdefault("skips", []).append(full_path)
            save_rename_log(rename_log)
            print(f"  SKIP: {old_name}")
            return {"ok": True, "action": "skip"}

        if action == "approve":
            old_path = Path(full_path)
            new_path = old_path.parent / new_name

            if not self.dry_run:
                if not old_path.exists():
                    return {"ok": False, "error": f"File not found: {old_path.name}"}
                if new_path.exists():
                    return {"ok": False, "error": f"Target already exists: {new_name}"}
                try:
                    old_path.rename(new_path)
                except Exception as e:
                    return {"ok": False, "error": str(e)}

            rename_log.setdefault("renames", []).append({
                "old_path": str(old_path),
                "new_path": str(new_path),
                "old_name": old_name,
                "new_name": new_name,
                "approved_at": datetime.now().isoformat(),
                "dry_run": self.dry_run,
            })
            save_rename_log(rename_log)
            action_word = "[DRY] " if self.dry_run else ""
            print(f"  {action_word}RENAME: {old_name} -> {new_name}")
            return {"ok": True, "action": "approve", "new_name": new_name}

        return {"ok": False, "error": f"Unknown action: {action}"}

    def handle_flag_summary(self, body: dict) -> dict:
        full_path = body.get("full_path", "")
        flagged = load_flagged_summaries()
        if full_path in flagged:
            flagged.remove(full_path)
            save_flagged_summaries(flagged)
            print(f"  UNFLAG: {Path(full_path).name}")
            return {"ok": True, "flagged": False}
        else:
            flagged.append(full_path)
            save_flagged_summaries(flagged)
            print(f"  FLAG: {Path(full_path).name}")
            return {"ok": True, "flagged": True}

    def handle_regenerate_name(self, body: dict) -> dict:
        """Extract frames from video, send to GPT-4o vision, get a new filename."""
        import base64
        import subprocess
        import tempfile
        from openai import OpenAI

        full_path = body.get("full_path", "")
        filename = body.get("filename", "")
        video_path = Path(full_path)

        if not video_path.exists():
            return {"ok": False, "error": f"File not found: {filename}"}

        ext = video_path.suffix

        # Extract 4 frames
        try:
            cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                   "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)]
            result = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=10)
            duration = float(result.stdout.strip())
        except Exception:
            return {"ok": False, "error": "Could not read video duration"}

        if duration <= 0:
            return {"ok": False, "error": "Video has zero duration"}

        start = duration * 0.05
        end = duration * 0.95
        interval = (end - start) / 3
        timestamps = [start + i * interval for i in range(4)]

        tmpdir = tempfile.mkdtemp(prefix="regen_")
        frame_paths = []
        for i, ts in enumerate(timestamps):
            h = int(ts // 3600)
            m = int((ts % 3600) // 60)
            s = ts % 60
            tc = f"{h:02d}:{m:02d}:{s:06.3f}"
            out = Path(tmpdir) / f"frame_{i:02d}.jpg"
            cmd = ["ffmpeg", "-y", "-ss", tc, "-i", str(video_path),
                   "-frames:v", "1", "-q:v", "3", "-vf", "scale=768:-1", str(out)]
            try:
                subprocess.run(cmd, capture_output=True, check=True, timeout=15)
                if out.exists() and out.stat().st_size > 0:
                    frame_paths.append(out)
            except Exception:
                pass

        if not frame_paths:
            return {"ok": False, "error": "Could not extract frames"}

        # Build vision request
        image_content = []
        for fp in frame_paths:
            with open(fp, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("utf-8")
            image_content.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "low"}
            })

        # Also load transcript snippet if available
        cid = cache_id(video_path)
        transcript_snippet = ""
        tp = config.TRANSCRIPT_CACHE / f"{cid}.json"
        if tp.exists():
            try:
                with open(tp) as f:
                    text = json.load(f).get("full_text", "")
                # First 500 chars of transcript for context
                transcript_snippet = text.strip()[:500]
            except Exception:
                pass

        transcript_block = ""
        if transcript_snippet:
            transcript_block = f"\n\nTranscript excerpt (for context):\n{transcript_snippet}"

        user_content = [
            {"type": "text", "text": (
                f"Look at these frames from the video clip '{filename}' and suggest a descriptive filename.\n\n"
                f"Rules:\n"
                f"- Describe LITERALLY what you see: who is there, what they're doing, where they are\n"
                f"- Format: lowercase_with_underscores{ext}\n"
                f"- Keep it short (3-6 words max)\n"
                f"- Do NOT editorialize or interpret narrative significance\n"
                f"- Examples: 'don_tom_car_night_drive{ext}', 'hector_kitchen_cooking{ext}', 'wilmington_street_exterior{ext}'"
                f"{transcript_block}\n\n"
                f"Return ONLY a JSON object: {{\"suggested_filename\": \"the_name{ext}\"}}"
            )},
            *image_content,
        ]

        try:
            client = OpenAI(api_key=config.OPENAI_API_KEY)
            print(f"  REGEN: {filename} — sending {len(frame_paths)} frames to {config.AI_VISION_MODEL}")
            response = client.chat.completions.create(
                model=config.AI_VISION_MODEL,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": "You suggest descriptive filenames for video clips based on their visual content. Return only JSON."},
                    {"role": "user", "content": user_content},
                ],
                temperature=0.3,
            )
            result = json.loads(response.choices[0].message.content)
            new_name = result.get("suggested_filename", "")
            if new_name:
                print(f"  REGEN: {filename} -> {new_name}")
                # Also update the analysis cache
                af = config.ANALYSIS_CACHE / f"{cid}.json"
                if af.exists():
                    with open(af) as f:
                        analysis = json.load(f)
                    analysis["suggested_filename"] = new_name
                    with open(af, "w") as f:
                        json.dump(analysis, f, indent=2)
                return {"ok": True, "suggested_filename": new_name}
            return {"ok": False, "error": "No filename in response"}
        except Exception as e:
            print(f"  REGEN ERROR: {e}")
            return {"ok": False, "error": str(e)}
        finally:
            for fp in frame_paths:
                fp.unlink(missing_ok=True)
            Path(tmpdir).rmdir()

    def log_message(self, format, *args):
        # Suppress default access logs for static files
        if "/api/" in str(args[0]) if args else False:
            super().log_message(format, *args)


def main():
    parser = argparse.ArgumentParser(description="Web-based rename tool.")
    parser.add_argument("--port", type=int, default=8899, help="Port (default 8899)")
    parser.add_argument("--dry-run", action="store_true", help="Log renames without applying")
    args = parser.parse_args()

    RenameHandler.dry_run = args.dry_run

    import subprocess
    server = HTTPServer(("", args.port), RenameHandler)
    mode = " [DRY RUN]" if args.dry_run else ""
    print(f"\nALM Rename Tool{mode}")
    print(f"http://localhost:{args.port}/")
    print(f"Shortcuts: [1] approve  [2] skip  [E] edit  [Arrow] navigate")
    print(f"Press Ctrl+C to stop.\n")

    subprocess.Popen(
        ["open", f"http://localhost:{args.port}/"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        rename_log = load_rename_log()
        print(f"Total: {len(rename_log.get('renames', []))} renamed, {len(rename_log.get('skips', []))} skipped")


if __name__ == "__main__":
    main()
