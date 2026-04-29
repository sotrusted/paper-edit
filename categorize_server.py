#!/usr/bin/env python3
"""
Web-based clip categorization tool.

Review AI-suggested categories and assign each clip to the edit folder tree.
Decisions are saved to output/clip_categories.json.

Usage:
  uv run python categorize_server.py
  uv run python categorize_server.py --port 8898
"""

import hashlib
import json
import urllib.parse
from datetime import datetime
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

import pandas as pd

import config

CONTACT_SHEET_DIR = config.OUTPUT_DIR / "contact_sheets"
CATEGORIES_FILE = config.OUTPUT_DIR / "clip_categories.json"
FLAGGED_FILE = config.OUTPUT_DIR / "flagged_categories.json"


def cache_id(video_path: Path) -> str:
    path_hash = hashlib.md5(str(video_path.resolve()).encode("utf-8")).hexdigest()[:8]
    return f"{video_path.stem}_{path_hash}"


def load_categories() -> dict:
    if CATEGORIES_FILE.exists():
        with open(CATEGORIES_FILE, "r") as f:
            return json.load(f)
    return {}


def save_categories(cats: dict) -> None:
    with open(CATEGORIES_FILE, "w") as f:
        json.dump(cats, f, indent=2)


def load_flagged() -> list:
    if FLAGGED_FILE.exists():
        with open(FLAGGED_FILE, "r") as f:
            return json.load(f)
    return []


def save_flagged(flagged: list) -> None:
    with open(FLAGGED_FILE, "w") as f:
        json.dump(flagged, f, indent=2)


def suggest_categories(analysis: dict, folder_path: str) -> list[str]:
    """Generate ranked category path suggestions based on analysis data."""
    suggestions = []
    category = analysis.get("category", "UNKNOWN").upper()
    chars = [c.upper() for c in analysis.get("characters_heard", []) if c.upper() not in ("UNKNOWN",)]
    chars_visible = [c.upper() for c in analysis.get("characters_visible", []) if c.upper() not in ("UNKNOWN", "UNKNOWN_PERSON")]
    all_chars = list(dict.fromkeys(chars + chars_visible))  # dedupe, preserve order
    folder_lower = folder_path.lower()

    # Character to subfolder mapping
    char_map = {
        "HECTOR": "hector", "MIKE": "mike", "GORDON": "gordon",
        "NANCY": "nancy", "FREDDIE": "freddie", "MARIA": "maria_nali",
        "NALI": "maria_nali", "STEVE": "steve", "TAL": "tal",
        "DON": "don_tom", "TOM": "don_tom", "DJ": "don_tom",
        "WOLF": "wolf", "DAVE": "mike",
    }

    # Location detection from folder path
    def detect_location():
        if "wilmington" in folder_lower or "1006" in folder_lower or "1009" in folder_lower:
            return "wilmington"
        if "german" in folder_lower:
            return "germantown"
        if "hector" in folder_lower:
            return "hectors_house"
        if "beach" in folder_lower:
            return "beach"
        if "nyc" in folder_lower or "new york" in folder_lower:
            return "nyc"
        if "philly" in folder_lower or "philadelphia" in folder_lower:
            return "philly"
        if "driv" in folder_lower or "gopro" in folder_lower:
            return "driving"
        return None

    # Trip detection
    def detect_trip():
        if "trip 2" in folder_lower or "2023.10" in folder_lower:
            return "trip_2"
        if "first trip" in folder_lower or "2022.11" in folder_lower or "230307" in folder_lower:
            return "trip_1"
        return "other"

    # Primary character subfolder
    primary_char_sub = "other"
    if all_chars:
        primary_char_sub = char_map.get(all_chars[0], "other")

    # Build suggestions based on category
    if category == "INTERVIEW":
        suggestions.append(f"INTERVIEW/{primary_char_sub}")
        # Add alternatives for other characters
        for c in all_chars[1:3]:
            sub = char_map.get(c, "other")
            alt = f"INTERVIEW/{sub}"
            if alt not in suggestions:
                suggestions.append(alt)
        suggestions.append("INTERVIEW/other")

    elif category == "CANDID":
        suggestions.append(f"CANDID/{primary_char_sub}")
        if primary_char_sub != "hector" and "HECTOR" in all_chars:
            suggestions.append("CANDID/hector")
        if primary_char_sub != "don_tom":
            suggestions.append("CANDID/don_tom")
        suggestions.append("CANDID/group")

    elif category == "RITUAL":
        if "drum" in folder_lower:
            suggestions.append("RITUAL/drums")
        elif "sacrifice" in folder_lower or "shed" in folder_lower or "basement" in folder_lower:
            suggestions.append("RITUAL/sacrifices")
        elif "ceremon" in folder_lower:
            suggestions.append("RITUAL/ceremonies")
        else:
            suggestions.append("RITUAL/ceremonies")
        suggestions.append("RITUAL/drums")
        suggestions.append("RITUAL/sacrifices")

    elif category == "B_ROLL":
        loc = detect_location()
        if loc:
            suggestions.append(f"B_ROLL/{loc}")
        suggestions.append("B_ROLL/establishing")
        loc2 = detect_location()
        if loc2 and f"B_ROLL/{loc2}" not in suggestions:
            suggestions.append(f"B_ROLL/{loc2}")
        suggestions.append("B_ROLL/other")

    elif category == "DRIVING":
        trip = detect_trip()
        suggestions.append(f"DRIVING/{trip}")
        loc = detect_location()
        if loc and loc == "driving":
            suggestions.append(f"B_ROLL/driving")
        suggestions.append("DRIVING/other")

    elif category == "META":
        if "voice memo" in folder_lower or "voice_memo" in folder_lower:
            suggestions.append("META/voice_memos")
        elif "edit" in folder_lower:
            suggestions.append("META/editing")
        elif "plan" in folder_lower or "talk" in folder_lower:
            suggestions.append("META/don_tom_talking")
        else:
            suggestions.append("META/don_tom_talking")
        suggestions.append("META/voice_memos")
        suggestions.append("META/planning")

    elif category == "PHONE_CALL":
        suggestions.append(f"PHONE_CALL/{primary_char_sub}")
        suggestions.append("PHONE_CALL/other")

    elif category == "ARCHIVAL":
        if "ffr" in folder_lower:
            suggestions.append("ARCHIVAL/ffr")
        elif "rtb" in folder_lower:
            suggestions.append("ARCHIVAL/rtb")
        else:
            suggestions.append("ARCHIVAL/internet")
        suggestions.append("ARCHIVAL/other")

    else:
        # UNKNOWN — guess from folder/chars
        suggestions.append(f"B_ROLL/other")
        if all_chars:
            suggestions.append(f"CANDID/{primary_char_sub}")
        suggestions.append("META/other")

    # Deduplicate while preserving order
    seen = set()
    deduped = []
    for s in suggestions:
        if s not in seen:
            seen.add(s)
            deduped.append(s)

    return deduped[:4]


def build_clips_data() -> list[dict]:
    """Build clips data for the categorization viewer."""
    df = pd.read_csv(config.INVENTORY_CSV)
    analysis_cache = config.ANALYSIS_CACHE
    transcript_cache = config.TRANSCRIPT_CACHE

    clips = []
    for _, row in df.iterrows():
        video_path = Path(row["Full Path"])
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

        if not analysis:
            continue

        # Load transcript preview
        transcript_preview = ""
        transcript_file = transcript_cache / f"{cid}.json"
        if transcript_file.exists():
            try:
                with open(transcript_file) as f:
                    text = json.load(f).get("full_text", "")
                lines = [l for l in text.strip().splitlines() if l.strip()][:6]
                transcript_preview = "\n".join(lines)
            except Exception:
                pass

        # Contact sheet
        cs_file = CONTACT_SHEET_DIR / f"{cid}_contact.jpg"
        cs_relative = cs_file.name if cs_file.exists() else None

        # Folder display
        folder_short = ""
        parts = video_path.parts
        for i, p in enumerate(parts):
            if "ssd" in p.lower() or "volumes" in p.lower():
                folder_short = "/".join(parts[i+1:-1]) if i + 1 < len(parts) - 1 else ""
                break
        if not folder_short:
            folder_short = video_path.parent.name

        chars = analysis.get("characters_heard", [])
        chars_visible = analysis.get("characters_visible", [])
        all_chars = list(set(
            (chars if isinstance(chars, list) else []) +
            (chars_visible if isinstance(chars_visible, list) else [])
        ))

        # Generate suggestions
        suggestions = suggest_categories(analysis, str(video_path))

        # Count selects
        selects = analysis.get("selects", [])
        gold_count = sum(1 for s in selects if s.get("type") == "GOLD")
        good_count = sum(1 for s in selects if s.get("type") == "GOOD")
        atmo_count = sum(1 for s in selects if s.get("type") == "ATMOSPHERE")

        clips.append({
            "filename": row["File Name"],
            "full_path": str(video_path),
            "folder": str(video_path.parent),
            "folder_short": folder_short,
            "duration": float(row.get("Duration (s)", -1)) if pd.notna(row.get("Duration (s)")) else -1,
            "category": analysis.get("category", "UNKNOWN"),
            "content_density": analysis.get("content_density", ""),
            "summary": analysis.get("summary", ""),
            "characters": ", ".join(all_chars),
            "themes": ", ".join(analysis.get("themes", [])) if isinstance(analysis.get("themes"), list) else "",
            "section_id": analysis.get("section_id", ""),
            "language_mix": analysis.get("language_mix", ""),
            "hector_state": analysis.get("hector_state", ""),
            "transcript_preview": transcript_preview,
            "selects_summary": f"{gold_count}G {good_count}+ {atmo_count}A" if selects else "none",
            "suggestions": suggestions,
            "contact_sheet": cs_relative,
        })

    return clips


# Build flat list of all valid category paths for autocomplete
def get_all_category_paths() -> list[str]:
    paths = []
    for top, subs in config.EDIT_CATEGORIES.items():
        for sub in subs:
            paths.append(f"{top}/{sub}")
    return sorted(paths)


def generate_viewer_html(clips_data: list[dict], categories: dict, flagged: list) -> str:
    viewer_data = json.dumps(clips_data)
    categories_json = json.dumps(categories)
    flagged_json = json.dumps(flagged)
    all_paths_json = json.dumps(get_all_category_paths())

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Clip Categorization — Logical Man</title>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ background: #111; color: #ddd; font-family: 'SF Mono', 'Consolas', monospace; font-size: 13px; }}
.top-bar {{ background: #1a1a1a; padding: 10px 16px; border-bottom: 1px solid #333; display: flex; gap: 12px; align-items: center; flex-wrap: wrap; position: sticky; top: 0; z-index: 100; }}
.top-bar h1 {{ font-size: 15px; color: #f0d050; margin-right: 12px; }}
.top-bar input, .top-bar select {{ background: #222; color: #ddd; border: 1px solid #444; padding: 5px 10px; border-radius: 4px; font-family: inherit; font-size: 12px; }}
.top-bar input {{ width: 200px; }}
.stats {{ color: #888; font-size: 12px; margin-left: auto; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 8px; padding: 12px; }}
.card {{ background: #1a1a1a; border: 1px solid #333; border-radius: 6px; overflow: hidden; cursor: pointer; transition: border-color 0.2s; }}
.card:hover {{ border-color: #666; }}
.card.categorized {{ border-color: #2a5a2a; opacity: 0.6; }}
.card.flagged {{ border-color: #e07070; }}
.card img {{ width: 100%; display: block; }}
.card-meta {{ padding: 8px; }}
.card-meta .filename {{ font-weight: bold; font-size: 12px; color: #e0e0e0; margin-bottom: 4px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.card-meta .summary {{ color: #bbb; font-size: 11px; line-height: 1.3; margin-bottom: 4px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }}
.card-meta .tags {{ display: flex; flex-wrap: wrap; gap: 3px; }}
.card-meta .tag {{ padding: 1px 6px; border-radius: 3px; font-size: 10px; border: 1px solid #444; color: #aaa; }}
.tag.category {{ color: #7cb3e0; border-color: #7cb3e0; }}
.tag.cat-assigned {{ color: #70e070; border-color: #70e070; background: #1a3a1a; }}
.tag.selects {{ color: #f0d050; border-color: #f0d050; }}

/* Detail overlay */
.detail-overlay {{ display: none; position: fixed; top: 0; left: 0; right: 0; bottom: 0; background: rgba(0,0,0,0.85); z-index: 200; overflow-y: auto; }}
.detail-overlay.open {{ display: block; }}
.detail-body {{ max-width: 900px; margin: 0 auto; padding: 20px; }}
.detail-nav {{ display: flex; justify-content: space-between; margin-bottom: 16px; }}
.detail-nav button {{ background: #333; color: #ddd; border: 1px solid #555; padding: 8px 20px; border-radius: 4px; cursor: pointer; font-family: inherit; }}
.detail-nav button:hover {{ background: #444; }}
.detail-img {{ width: 100%; border-radius: 6px; margin-bottom: 16px; }}
.detail-summary {{ color: #ccc; font-size: 14px; line-height: 1.5; margin-bottom: 12px; font-style: italic; }}
.detail-tags {{ display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 16px; }}
.detail-tags .tag {{ padding: 2px 8px; border-radius: 3px; font-size: 11px; }}

/* Category box */
.cat-box {{ background: #1a1a2a; border: 2px solid #7cb3e0; border-radius: 8px; padding: 16px; margin-bottom: 16px; }}
.cat-box h3 {{ color: #7cb3e0; margin-bottom: 12px; font-size: 14px; }}
.cat-primary {{ display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }}
.cat-primary .path {{ color: #f0d050; font-size: 18px; font-weight: bold; }}
.cat-primary button {{ background: #2a5a2a; color: #70e070; border: 1px solid #70e070; padding: 8px 20px; border-radius: 4px; cursor: pointer; font-family: inherit; font-size: 14px; }}
.cat-primary button:hover {{ background: #3a7a3a; }}
.cat-secondary {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }}
.cat-secondary button {{ background: #222; color: #ddd; border: 1px solid #555; padding: 6px 14px; border-radius: 4px; cursor: pointer; font-family: inherit; font-size: 13px; }}
.cat-secondary button:hover {{ background: #333; border-color: #7cb3e0; color: #7cb3e0; }}
.cat-manual {{ display: flex; gap: 8px; align-items: center; margin-bottom: 12px; position: relative; }}
.cat-manual input {{ flex: 1; background: #222; color: #e0e0e0; border: 1px solid #444; padding: 8px 12px; border-radius: 4px; font-family: inherit; font-size: 14px; }}
.cat-manual input:focus {{ border-color: #7cb3e0; outline: none; }}
.cat-manual button {{ background: #2a4a5a; color: #7cb3e0; border: 1px solid #7cb3e0; padding: 8px 16px; border-radius: 4px; cursor: pointer; font-family: inherit; }}
.autocomplete-list {{ position: absolute; top: 100%; left: 0; right: 60px; background: #222; border: 1px solid #555; border-radius: 4px; max-height: 200px; overflow-y: auto; z-index: 300; display: none; }}
.autocomplete-list.open {{ display: block; }}
.autocomplete-item {{ padding: 6px 12px; cursor: pointer; font-size: 13px; }}
.autocomplete-item:hover, .autocomplete-item.selected {{ background: #333; color: #7cb3e0; }}
.cat-actions {{ display: flex; gap: 10px; }}
.cat-actions button {{ padding: 8px 20px; border-radius: 4px; cursor: pointer; font-family: inherit; font-size: 13px; }}
.btn-skip {{ background: #4a2a2a; color: #e07070; border: 1px solid #e07070; }}
.btn-skip:hover {{ background: #5a3a3a; }}
.btn-flag {{ background: transparent; color: #888; border: 1px solid #555; }}
.btn-flag:hover {{ border-color: #e07070; color: #e07070; }}
.btn-flag.flagged {{ background: #e07070; color: #fff; border-color: #e07070; }}
.cat-status {{ margin-top: 8px; font-size: 12px; padding: 4px 8px; border-radius: 4px; }}
.cat-status.success {{ color: #70e070; }}
.cat-status.error {{ color: #e07070; }}

.transcript-box {{ background: #0a0a0a; border: 1px solid #333; border-radius: 4px; padding: 12px; font-size: 12px; color: #999; max-height: 150px; overflow-y: auto; margin-bottom: 16px; white-space: pre-wrap; }}
.shortcut {{ color: #666; font-size: 11px; }}
</style>
</head>
<body>
<div class="top-bar">
    <h1>Clip Categorization</h1>
    <input type="text" id="search" placeholder="Search...">
    <select id="catFilter">
        <option value="">All categories</option>
        <option value="UNCATEGORIZED">Uncategorized</option>
        <option value="FLAGGED">Flagged</option>
    </select>
    <select id="densityFilter">
        <option value="">All density</option>
        <option value="HIGH">HIGH</option>
        <option value="MEDIUM">MEDIUM</option>
        <option value="LOW">LOW</option>
    </select>
    <div class="stats" id="stats"></div>
</div>
<div class="grid" id="grid"></div>
<div class="detail-overlay" id="detailOverlay">
    <div class="detail-body" id="detailBody"></div>
</div>

<script>
const CLIPS = {viewer_data};
const ALL_PATHS = {all_paths_json};
let assignedCategories = {categories_json};
let flaggedPaths = new Set({flagged_json});
let currentDetailIdx = -1;
let visibleIndices = [];
let lastNavPos = -1;
let acSelectedIdx = -1;

function esc(s) {{ if (!s) return ''; return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }}
function formatDuration(s) {{
    if (!s || s < 0) return '??:??';
    const m = Math.floor(s / 60), sec = Math.floor(s % 60);
    return m + ':' + String(sec).padStart(2, '0');
}}

function renderClips() {{
    const search = document.getElementById('search').value.toLowerCase();
    const catFilter = document.getElementById('catFilter').value;
    const densityFilter = document.getElementById('densityFilter').value;

    visibleIndices = [];
    let html = '';
    let totalCategorized = Object.keys(assignedCategories).length;
    let totalFlagged = flaggedPaths.size;

    CLIPS.forEach((clip, idx) => {{
        const assigned = assignedCategories[clip.full_path];
        const isFlagged = flaggedPaths.has(clip.full_path);

        // Filters
        if (catFilter === 'UNCATEGORIZED' && assigned) return;
        if (catFilter === 'FLAGGED' && !isFlagged) return;
        if (catFilter && catFilter !== 'UNCATEGORIZED' && catFilter !== 'FLAGGED') {{
            if (clip.category !== catFilter) return;
        }}
        if (densityFilter && clip.content_density !== densityFilter) return;
        if (search) {{
            const hay = [clip.filename, clip.summary, clip.folder_short, clip.characters, clip.themes, clip.category].join(' ').toLowerCase();
            if (!hay.includes(search)) return;
        }}

        visibleIndices.push(idx);

        let cardClass = 'card';
        if (assigned) cardClass += ' categorized';
        if (isFlagged) cardClass += ' flagged';

        let metaHtml = `<div class="filename">${{esc(clip.filename)}}</div>`;
        if (clip.summary) metaHtml += `<div class="summary">${{esc(clip.summary)}}</div>`;
        let tags = '';
        if (assigned) {{
            tags += `<span class="tag cat-assigned">${{esc(assigned)}}</span>`;
        }} else {{
            tags += `<span class="tag category">${{esc(clip.category)}}</span>`;
        }}
        if (clip.selects_summary && clip.selects_summary !== 'none') tags += `<span class="tag selects">${{clip.selects_summary}}</span>`;
        tags += `<span class="tag">${{formatDuration(clip.duration)}}</span>`;
        metaHtml += `<div class="tags">${{tags}}</div>`;

        html += `<div class="${{cardClass}}" onclick="openDetail(${{idx}})">`;
        if (clip.contact_sheet) {{
            html += `<img src="/sheets/${{clip.contact_sheet}}" loading="lazy">`;
        }}
        html += `<div class="card-meta">${{metaHtml}}</div></div>`;
    }});

    document.getElementById('grid').innerHTML = html;
    document.getElementById('stats').textContent = `${{visibleIndices.length}} shown | ${{totalCategorized}} categorized | ${{totalFlagged}} flagged | ${{CLIPS.length}} total`;
}}

function openDetail(idx) {{
    currentDetailIdx = idx;
    const clip = CLIPS[idx];
    const assigned = assignedCategories[clip.full_path];
    const isFlagged = flaggedPaths.has(clip.full_path);
    let h = '';

    h += `<div class="detail-nav">`;
    h += `<button onclick="navDetail(-1)">&#9664; Prev</button>`;
    h += `<button onclick="navDetail(1)">Next &#9654;</button>`;
    h += `<span style="margin:0 6px;color:#555">|</span>`;
    h += `<button onclick="navFolder(-1)">&#9664;&#9664; Prev Folder</button>`;
    h += `<button onclick="navFolder(1)">Next Folder &#9654;&#9654;</button>`;
    h += `<button onclick="closeDetail()">Close (Esc)</button>`;
    h += `</div>`;

    // Category box
    h += `<div class="cat-box" id="catBox">`;
    if (assigned) {{
        h += `<h3>Assigned: <span style="color:#70e070">${{esc(assigned)}}</span></h3>`;
    }} else {{
        h += `<h3>Assign Category</h3>`;
    }}

    // Primary suggestion
    const primary = clip.suggestions[0] || 'B_ROLL/other';
    h += `<div class="cat-primary">`;
    h += `<span class="path">${{esc(primary)}}</span>`;
    h += `<button onclick="assignCategory('${{primary}}')" ${{assigned ? 'disabled' : ''}}>Approve <span class="shortcut">[1]</span></button>`;
    h += `</div>`;

    // Secondary suggestions
    if (clip.suggestions.length > 1) {{
        h += `<div class="cat-secondary">`;
        clip.suggestions.slice(1).forEach(s => {{
            h += `<button onclick="assignCategory('${{s}}')" ${{assigned ? 'disabled' : ''}}>${{esc(s)}}</button>`;
        }});
        h += `</div>`;
    }}

    // Manual input with autocomplete
    h += `<div class="cat-manual">`;
    h += `<input id="manualCatInput" placeholder="Type category path..." value="" autocomplete="off">`;
    h += `<button onclick="assignFromInput()">Apply</button>`;
    h += `<div class="autocomplete-list" id="acList"></div>`;
    h += `</div>`;

    // Actions
    h += `<div class="cat-actions">`;
    h += `<button class="btn-skip" onclick="skipClip()">Skip <span class="shortcut">[2]</span></button>`;
    h += `<button class="btn-flag ${{isFlagged ? 'flagged' : ''}}" onclick="toggleFlag()">&#9873; Flag <span class="shortcut">[F]</span></button>`;
    h += `</div>`;
    h += `<div class="cat-status" id="catStatus"></div>`;
    h += `</div>`;

    // Contact sheet
    if (clip.contact_sheet) {{
        h += `<img class="detail-img" src="/sheets/${{clip.contact_sheet}}" alt="${{esc(clip.filename)}}">`;
    }}

    // Info
    h += `<h2 style="margin-bottom:8px">${{esc(clip.filename)}}</h2>`;
    h += `<div style="color:#888;margin-bottom:8px">${{esc(clip.folder_short)}}</div>`;
    if (clip.summary) h += `<div class="detail-summary">${{esc(clip.summary)}}</div>`;

    // Tags
    let tags = '';
    tags += `<span class="tag category">${{esc(clip.category)}}</span>`;
    if (clip.content_density) tags += `<span class="tag">${{clip.content_density}}</span>`;
    if (clip.section_id) tags += `<span class="tag">${{esc(clip.section_id)}}</span>`;
    if (clip.language_mix) tags += `<span class="tag">${{esc(clip.language_mix)}}</span>`;
    if (clip.characters) tags += `<span class="tag">${{esc(clip.characters)}}</span>`;
    if (clip.selects_summary && clip.selects_summary !== 'none') tags += `<span class="tag selects">${{clip.selects_summary}}</span>`;
    h += `<div class="detail-tags">${{tags}}</div>`;

    if (clip.transcript_preview) {{
        h += `<div class="transcript-box">${{esc(clip.transcript_preview)}}</div>`;
    }}

    document.getElementById('detailBody').innerHTML = h;
    document.getElementById('detailOverlay').classList.add('open');

    // Setup autocomplete
    const acInput = document.getElementById('manualCatInput');
    if (acInput) {{
        acInput.addEventListener('input', updateAutocomplete);
        acInput.addEventListener('keydown', handleAcKeydown);
    }}
}}

function closeDetail() {{
    document.getElementById('detailOverlay').classList.remove('open');
    currentDetailIdx = -1;
    acSelectedIdx = -1;
}}

function navDetail(dir) {{
    if (currentDetailIdx < 0) return;
    let pos = visibleIndices.indexOf(currentDetailIdx);
    if (pos < 0) pos = lastNavPos;
    if (pos < 0) return;
    const newPos = pos + dir;
    if (newPos >= 0 && newPos < visibleIndices.length) {{
        openDetail(visibleIndices[newPos]);
    }}
}}

function navFolder(dir) {{
    if (currentDetailIdx < 0) return;
    const curFolder = CLIPS[currentDetailIdx].folder;
    let pos = visibleIndices.indexOf(currentDetailIdx);
    if (pos < 0) pos = lastNavPos;
    if (pos < 0) return;
    let i = pos + dir;
    while (i >= 0 && i < visibleIndices.length) {{
        if (CLIPS[visibleIndices[i]].folder !== curFolder) {{
            openDetail(visibleIndices[i]);
            return;
        }}
        i += dir;
    }}
}}

function autoAdvance() {{
    const curPos = visibleIndices.indexOf(currentDetailIdx);
    lastNavPos = curPos;
    const nextIdx = (curPos >= 0 && curPos + 1 < visibleIndices.length) ? visibleIndices[curPos + 1] : -1;
    setTimeout(() => {{
        renderClips();
        if (nextIdx >= 0) openDetail(nextIdx);
        else closeDetail();
    }}, 200);
}}

async function assignCategory(path) {{
    if (currentDetailIdx < 0) return;
    const clip = CLIPS[currentDetailIdx];
    try {{
        const resp = await fetch('/api/categorize', {{
            method: 'POST',
            headers: {{ 'Content-Type': 'application/json' }},
            body: JSON.stringify({{ full_path: clip.full_path, category_path: path }})
        }});
        const result = await resp.json();
        if (result.ok) {{
            assignedCategories[clip.full_path] = path;
            const status = document.getElementById('catStatus');
            if (status) {{ status.className = 'cat-status success'; status.textContent = 'Assigned: ' + path; }}
            autoAdvance();
        }}
    }} catch (e) {{
        const status = document.getElementById('catStatus');
        if (status) {{ status.className = 'cat-status error'; status.textContent = 'Error: ' + e.message; }}
    }}
}}

function assignFromInput() {{
    const input = document.getElementById('manualCatInput');
    if (input && input.value.trim()) {{
        assignCategory(input.value.trim());
    }}
}}

async function skipClip() {{
    if (currentDetailIdx < 0) return;
    autoAdvance();
}}

async function toggleFlag() {{
    if (currentDetailIdx < 0) return;
    const clip = CLIPS[currentDetailIdx];
    try {{
        const resp = await fetch('/api/flag-category', {{
            method: 'POST',
            headers: {{ 'Content-Type': 'application/json' }},
            body: JSON.stringify({{ full_path: clip.full_path }})
        }});
        const result = await resp.json();
        if (result.ok) {{
            if (result.flagged) flaggedPaths.add(clip.full_path);
            else flaggedPaths.delete(clip.full_path);
            const btn = document.querySelector('.btn-flag');
            if (btn) btn.classList.toggle('flagged', result.flagged);
            renderClips();
        }}
    }} catch (e) {{}}
}}

// Autocomplete
function updateAutocomplete() {{
    const input = document.getElementById('manualCatInput');
    const list = document.getElementById('acList');
    if (!input || !list) return;
    const val = input.value.toLowerCase();
    acSelectedIdx = -1;
    if (!val) {{ list.classList.remove('open'); return; }}
    const matches = ALL_PATHS.filter(p => p.toLowerCase().includes(val));
    if (!matches.length) {{ list.classList.remove('open'); return; }}
    list.innerHTML = matches.map((m, i) => `<div class="autocomplete-item" data-idx="${{i}}" onclick="selectAc('${{m}}')">${{esc(m)}}</div>`).join('');
    list.classList.add('open');
}}

function selectAc(path) {{
    const input = document.getElementById('manualCatInput');
    if (input) input.value = path;
    document.getElementById('acList')?.classList.remove('open');
    acSelectedIdx = -1;
}}

function handleAcKeydown(e) {{
    const list = document.getElementById('acList');
    if (!list || !list.classList.contains('open')) {{
        if (e.key === 'Enter') {{ assignFromInput(); e.preventDefault(); }}
        return;
    }}
    const items = list.querySelectorAll('.autocomplete-item');
    if (e.key === 'ArrowDown') {{
        e.preventDefault();
        acSelectedIdx = Math.min(acSelectedIdx + 1, items.length - 1);
        items.forEach((it, i) => it.classList.toggle('selected', i === acSelectedIdx));
        if (items[acSelectedIdx]) items[acSelectedIdx].scrollIntoView({{ block: 'nearest' }});
    }} else if (e.key === 'ArrowUp') {{
        e.preventDefault();
        acSelectedIdx = Math.max(acSelectedIdx - 1, 0);
        items.forEach((it, i) => it.classList.toggle('selected', i === acSelectedIdx));
    }} else if (e.key === 'Enter') {{
        e.preventDefault();
        if (acSelectedIdx >= 0 && items[acSelectedIdx]) {{
            selectAc(items[acSelectedIdx].textContent);
            assignFromInput();
        }} else {{
            assignFromInput();
        }}
    }} else if (e.key === 'Escape') {{
        list.classList.remove('open');
        acSelectedIdx = -1;
        e.stopPropagation();
    }}
}}

document.getElementById('detailOverlay').onclick = function(e) {{
    if (e.target === this) closeDetail();
}};

document.addEventListener('keydown', (e) => {{
    // Don't intercept when typing in manual input
    if (e.target.id === 'manualCatInput') return;
    if (e.target.id === 'search') return;

    if (e.key === 'Escape') {{
        if (currentDetailIdx >= 0) {{ closeDetail(); return; }}
    }}
    if (currentDetailIdx >= 0) {{
        const clip = CLIPS[currentDetailIdx];
        const assigned = assignedCategories[clip.full_path];
        if (e.key === 'ArrowLeft' && e.shiftKey) {{ e.preventDefault(); navFolder(-1); }}
        else if (e.key === 'ArrowRight' && e.shiftKey) {{ e.preventDefault(); navFolder(1); }}
        else if (e.key === 'ArrowLeft') {{ e.preventDefault(); navDetail(-1); }}
        else if (e.key === 'ArrowRight') {{ e.preventDefault(); navDetail(1); }}
        if (e.key === '1' && !assigned) {{ e.preventDefault(); assignCategory(clip.suggestions[0] || 'B_ROLL/other'); }}
        if (e.key === '2') {{ e.preventDefault(); skipClip(); }}
        if (e.key === 'f' || e.key === 'F') {{ e.preventDefault(); toggleFlag(); }}
        if (e.key === 'e' || e.key === 'E') {{ e.preventDefault(); document.getElementById('manualCatInput')?.focus(); }}
    }}
}});

document.getElementById('search').addEventListener('input', renderClips);
document.getElementById('catFilter').addEventListener('change', renderClips);
document.getElementById('densityFilter').addEventListener('change', renderClips);

renderClips();
// Auto-open first uncategorized clip
const firstUncat = visibleIndices.find(i => !assignedCategories[CLIPS[i].full_path]);
if (firstUncat !== undefined) openDetail(firstUncat);
</script>
</body>
</html>"""


class CategorizeHandler(SimpleHTTPRequestHandler):
    clips_data = []
    html_cache = ""

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            categories = load_categories()
            flagged = load_flagged()
            html = generate_viewer_html(self.clips_data, categories, flagged)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html.encode("utf-8"))
        elif parsed.path.startswith("/sheets/"):
            filename = parsed.path.split("/")[-1]
            sheet_path = CONTACT_SHEET_DIR / filename
            if sheet_path.exists():
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.end_headers()
                self.wfile.write(sheet_path.read_bytes())
            else:
                self.send_error(404)
        else:
            self.send_error(404)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        content_len = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(content_len))

        if parsed.path == "/api/categorize":
            result = self.handle_categorize(body)
        elif parsed.path == "/api/flag-category":
            result = self.handle_flag(body)
        else:
            self.send_error(404)
            return

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(result).encode("utf-8"))

    def handle_categorize(self, body: dict) -> dict:
        full_path = body.get("full_path", "")
        category_path = body.get("category_path", "")
        if not full_path or not category_path:
            return {"ok": False, "error": "Missing path or category"}

        categories = load_categories()
        categories[full_path] = category_path
        save_categories(categories)
        print(f"  CATEGORIZE: {Path(full_path).name} -> {category_path}")
        return {"ok": True}

    def handle_flag(self, body: dict) -> dict:
        full_path = body.get("full_path", "")
        flagged = load_flagged()
        if full_path in flagged:
            flagged.remove(full_path)
            save_flagged(flagged)
            print(f"  UNFLAG: {Path(full_path).name}")
            return {"ok": True, "flagged": False}
        else:
            flagged.append(full_path)
            save_flagged(flagged)
            print(f"  FLAG: {Path(full_path).name}")
            return {"ok": True, "flagged": True}

    def log_message(self, format, *args):
        if "/api/" in str(args[0]) if args else False:
            super().log_message(format, *args)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Clip categorization tool.")
    parser.add_argument("--port", type=int, default=8898, help="Port (default 8898)")
    args = parser.parse_args()

    print("Building clips data...")
    clips = build_clips_data()
    print(f"Loaded {len(clips)} clips")

    categories = load_categories()
    print(f"Already categorized: {len(categories)}")

    CategorizeHandler.clips_data = clips

    server = HTTPServer(("", args.port), CategorizeHandler)
    print(f"\nCategorization tool: http://localhost:{args.port}")
    print("Shortcuts: 1=approve primary, 2=skip, F=flag, E=manual input, arrows=navigate")
    server.serve_forever()


if __name__ == "__main__":
    main()
