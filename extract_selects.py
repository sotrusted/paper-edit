#!/usr/bin/env python3
"""
Extract timecoded quotes from text-edit.md and produce textedit_selects.json.

Two-pass approach:
Pass 1: Extract from AVAILABLE FOOTAGE / SOURCE CLIPS sections (clean clip→quote associations)
Pass 2: Extract from PROPOSED CUT sections (inline clip references)

In proposed cuts, clips are referenced various ways:
  - SPEAKER (clip_name, TC): "quote"
  - SPEAKER (clip_name [TC]): "quote"
  - (clip_name [TC]): "quote"
  - (clip_name, TC): "quote"
  - SPEAKER (clip_name): followed by quotes with [TC] or (TC)
  - SYNC (clip_name, TC): "quote"
  - clip name mentioned in prose, then SPEAKER [TC]: "quote" follows
"""

import re
import json
from collections import defaultdict

INPUT_FILE = "/Users/basic/alm-paperedit/text-edit.md"
OUTPUT_FILE = "/Users/basic/alm-paperedit/output/textedit_selects.json"

KNOWN_SPEAKERS = {
    'DON', 'TOM', 'MIKE', 'HECTOR', 'GORDON', 'NANCY', 'FREDDIE', 'WOLF',
    'ELENA', 'DJ', 'INES', 'JOE', 'NICO', 'DUKE', 'LUNA', 'ALEJANDRO',
    'ALICIA', 'LT', 'JOHN', 'DAVE', 'STRANGER', 'FLIGHT_ATTENDANT',
    'STEVE', 'TAL', 'SPEAKER', 'VOICEMAIL', 'CLERK', 'MARIA', 'NALI',
    'FREDDY',
}

SPEAKER_MAP = {'DJ': 'DON', 'FREDDY': 'FREDDIE'}

TC_RE = r'(\d{1,2}:\d{2}:\d{2})'

# Known clip name patterns (used to find clip refs in prose)
# Will be populated from AVAILABLE FOOTAGE sections
known_clips = set()


def tc_to_sec(tc):
    parts = tc.split(':')
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    elif len(parts) == 2:
        return int(parts[0]) * 60 + int(parts[1])
    return 0


def norm(name):
    if not name:
        return None
    name = re.sub(r'\.(MTS|MP4|mp4|MOV|mov|MXF|m4a|mp3|wav|MP3|WAV)$', '', name)
    name = name.strip().strip('"\'')
    # Remove trailing duration like "(16:29)" or "(8:33)" or "(26:02, HIGH)"
    name = re.sub(r'\s*\(\d+:\d+(?:,\s*\w+)?\)\s*$', '', name)
    # Remove trailing "(27:20" (incomplete paren)
    name = re.sub(r'\s*\(\d+:\d+\s*$', '', name)
    # Remove trailing "(cont.)" or "(continued)"
    name = re.sub(r'\s*\(cont\.?\)\s*$', '', name, flags=re.IGNORECASE)
    name = re.sub(r'\s*\(continued\)\s*$', '', name, flags=re.IGNORECASE)
    # Remove trailing " — Description" or " - description"
    name = re.sub(r'\s*[\u2014\-]+\s+.*$', '', name)
    # Remove trailing " —" or " -" alone
    name = re.sub(r'\s*[\u2014\-]+\s*$', '', name)
    return name.strip() if name.strip() else None


def parse_source_name(line):
    """Parse Source: or [PRI] lines for clip name."""
    s = line.strip()
    # Source: NAME (PRIORITY...) or Source: NAME (duration) — ...
    m = re.match(r'Source:\s*(.+)', s)
    if m:
        name = m.group(1).strip()
        # Remove *** annotations
        name = re.sub(r'\s*\*{3}.*$', '', name)
        # Remove (HIGH/MED/LOW ...) priority annotations
        name = re.sub(r'\s*\((?:HIGH|MED|LOW|MEDIUM)\b[^)]*\)\s*$', '', name)
        # Remove (duration) like (8:33) or (16:29)
        name = re.sub(r'\s*\(\d+:\d+\)\s*$', '', name)
        # Remove " — description"
        name = re.sub(r'\s*[\u2014]\s+.*$', '', name)
        name = re.sub(r'\s*\s--\s+.*$', '', name)
        return norm(name)
    # [HIGH/MED/LOW] NAME (description)
    m = re.match(r'\[(HIGH|MED|LOW|MEDIUM)\]\s+(.+?)(?:\s*\(|$)', s)
    if m:
        name = m.group(2).strip()
        name = re.sub(r'\s*[\u2014\-]+\s.*$', '', name)
        return norm(name)
    return None


def extract_from_available(lines):
    """Pass 1: Extract selects from AVAILABLE FOOTAGE / SOURCE CLIPS sections."""
    results = defaultdict(list)
    seen = set()
    current_clip = None
    in_available = False

    for line in lines:
        s = line.strip()

        # Section detection
        if s.startswith('AVAILABLE FOOTAGE:') or s.startswith('SOURCE CLIPS:'):
            in_available = True
            current_clip = None
            continue
        if any(s.startswith(x) for x in ['PROPOSED CUT:', 'PROPOSED CUT', "WHAT'S MISSING",
                                          'EDITORIAL REASONING:', 'NOVEL CONTEXT',
                                          'SCENE OUTLINE BULLET:']):
            in_available = False
            current_clip = None
            continue
        if re.match(r'#{3,}', s) or (s.startswith('***') and 'END' in s):
            in_available = False
            current_clip = None
            continue

        if not in_available:
            # Also handle "Source:" outside of explicit AVAILABLE sections (intermezzo etc)
            if s.startswith('Source:') or re.match(r'\[(HIGH|MED|LOW|MEDIUM)\]', s):
                name = parse_source_name(line)
                if name:
                    current_clip = name
                    known_clips.add(name)
                    in_available = True  # Start treating as available section
            continue

        # New clip
        name = parse_source_name(line)
        if name:
            current_clip = name
            known_clips.add(name)

        if not current_clip:
            continue

        # Extract SPEAKER (TC): "quote"
        for m in re.finditer(r'\b([A-Z_/]+)\s+\(' + TC_RE + r'\)\s*:\s*["\u201c](.+?)(?:["\u201d]|$)', s):
            sp = m.group(1)
            if sp in KNOWN_SPEAKERS:
                tc, quote = m.group(2), m.group(3).rstrip('""\u201d')
                secs = tc_to_sec(tc)
                key = (current_clip, secs, quote[:30])
                if key not in seen:
                    seen.add(key)
                    results[current_clip].append({
                        'type': 'EDIT', 'speaker': SPEAKER_MAP.get(sp, sp),
                        'quote': quote, 'why': '', 'seconds': secs
                    })

        # (TC): "quote" — anonymous
        for m in re.finditer(r'(?:^|(?<=[^A-Za-z]))\(' + TC_RE + r'\)\s*:\s*["\u201c](.+?)(?:["\u201d]|$)', s):
            tc, quote = m.group(1), m.group(2).rstrip('""\u201d')
            secs = tc_to_sec(tc)
            key = (current_clip, secs, quote[:30])
            if key not in seen:
                seen.add(key)
                results[current_clip].append({
                    'type': 'EDIT', 'speaker': 'UNKNOWN',
                    'quote': quote, 'why': '', 'seconds': secs
                })

        # [TC] SPEAKER: "quote" or [TC] "quote"
        for m in re.finditer(r'\[' + TC_RE + r'\]\s+([A-Z_]+)\s*:\s*["\u201c](.+?)(?:["\u201d]|$)', s):
            tc = m.group(1)
            sp = m.group(2)
            quote = m.group(3).rstrip('""\u201d')
            secs = tc_to_sec(tc)
            key = (current_clip, secs, quote[:30])
            if key not in seen:
                seen.add(key)
                results[current_clip].append({
                    'type': 'EDIT', 'speaker': SPEAKER_MAP.get(sp, sp) if sp in KNOWN_SPEAKERS else sp,
                    'quote': quote, 'why': '', 'seconds': secs
                })

        for m in re.finditer(r'\[' + TC_RE + r'\]\s*["\u201c](.+?)(?:["\u201d]|$)', s):
            tc, quote = m.group(1), m.group(2).rstrip('""\u201d')
            secs = tc_to_sec(tc)
            key = (current_clip, secs, quote[:30])
            if key not in seen:
                seen.add(key)
                results[current_clip].append({
                    'type': 'EDIT', 'speaker': 'UNKNOWN',
                    'quote': quote, 'why': '', 'seconds': secs
                })

        # HECTOR: "quote" at [TC] — less common
        for m in re.finditer(r'\[' + TC_RE + r'\]\s+HECTOR:\s*["\u201c](.+?)(?:["\u201d]|$)', s):
            tc, quote = m.group(1), m.group(2).rstrip('""\u201d')
            secs = tc_to_sec(tc)
            key = (current_clip, secs, quote[:30])
            if key not in seen:
                seen.add(key)
                results[current_clip].append({
                    'type': 'EDIT', 'speaker': 'HECTOR',
                    'quote': quote, 'why': '', 'seconds': secs
                })

    return results, seen


def extract_from_proposed(lines, seen):
    """Pass 2: Extract selects from PROPOSED CUT sections using inline clip references."""
    results = defaultdict(list)
    in_proposed = False
    proposed_clip = None  # clip context within a proposed cut time block

    for line in lines:
        s = line.strip()

        if s.startswith('PROPOSED CUT:') or s.startswith('PROPOSED CUT'):
            in_proposed = True
            proposed_clip = None
            continue
        if any(s.startswith(x) for x in ['AVAILABLE FOOTAGE:', 'SOURCE CLIPS:',
                                          "WHAT'S MISSING", 'EDITORIAL REASONING:',
                                          'SECTION', 'NOVEL CONTEXT',
                                          'SCENE OUTLINE BULLET:']):
            if 'TIMING SUMMARY' in s or 'EDITORIAL' in s or 'NOVEL' in s or 'SOURCE' in s or 'AVAILABLE' in s:
                in_proposed = False
                proposed_clip = None
                continue
        if re.match(r'#{3,}', s) or (s.startswith('***') and 'END' in s):
            in_proposed = False
            proposed_clip = None
            continue
        if re.match(r'={5,}$', s):
            in_proposed = False
            proposed_clip = None
            continue

        if not in_proposed:
            continue

        # Time block header: "08:55 - 09:10" or "XX:XX - XX:XX" — may reset clip context
        if re.match(r'\s*\d+:\d+\s*-?\s*\d*:?\d*\s+', s):
            proposed_clip = None  # Reset at each time block

        # Look for inline clip references and extract clips + quotes

        # Pattern A: SPEAKER (clip_name, TC): "quote"
        for m in re.finditer(r'([A-Z_]+)\s*\(([^)]+?),\s*' + TC_RE + r'\)\s*:?\s*["\u201c](.+?)(?:["\u201d]|$)', s):
            sp = m.group(1)
            if sp in KNOWN_SPEAKERS:
                clip = norm(m.group(2).strip())
                tc = m.group(3)
                quote = m.group(4).rstrip('""\u201d')
                if clip:
                    proposed_clip = clip
                    secs = tc_to_sec(tc)
                    key = (clip, secs, quote[:30])
                    if key not in seen:
                        seen.add(key)
                        results[clip].append({
                            'type': 'EDIT', 'speaker': SPEAKER_MAP.get(sp, sp),
                            'quote': quote, 'why': '', 'seconds': secs
                        })

        # Pattern B: SPEAKER (clip_name [TC]): "quote"
        for m in re.finditer(r'([A-Z_]+)\s*\(([^)\[\]]+?)\s*\[' + TC_RE + r'\]\)\s*:?\s*["\u201c](.+?)(?:["\u201d]|$)', s):
            sp = m.group(1)
            if sp in KNOWN_SPEAKERS:
                clip = norm(m.group(2).strip().rstrip(','))
                tc = m.group(3)
                quote = m.group(4).rstrip('""\u201d')
                if clip:
                    proposed_clip = clip
                    secs = tc_to_sec(tc)
                    key = (clip, secs, quote[:30])
                    if key not in seen:
                        seen.add(key)
                        results[clip].append({
                            'type': 'EDIT', 'speaker': SPEAKER_MAP.get(sp, sp),
                            'quote': quote, 'why': '', 'seconds': secs
                        })

        # Pattern C: (clip_name [TC]): "quote" — no speaker
        for m in re.finditer(r'(?<![A-Z])\(([^)\[\]]+?)\s*\[' + TC_RE + r'\]\)\s*:?\s*["\u201c](.+?)(?:["\u201d]|$)', s):
            clip = norm(m.group(1).strip().rstrip(','))
            tc = m.group(2)
            quote = m.group(3).rstrip('""\u201d')
            if clip:
                proposed_clip = clip
                secs = tc_to_sec(tc)
                key = (clip, secs, quote[:30])
                if key not in seen:
                    seen.add(key)
                    results[clip].append({
                        'type': 'EDIT', 'speaker': 'UNKNOWN',
                        'quote': quote, 'why': '', 'seconds': secs
                    })

        # Pattern D: (clip_name, TC): "quote" — no speaker prefix
        for m in re.finditer(r'(?<![A-Z])\(([^)]+?),\s*' + TC_RE + r'\)\s*:?\s*["\u201c](.+?)(?:["\u201d]|$)', s):
            clip = norm(m.group(1).strip())
            tc = m.group(2)
            quote = m.group(3).rstrip('""\u201d')
            if clip:
                proposed_clip = clip
                secs = tc_to_sec(tc)
                key = (clip, secs, quote[:30])
                if key not in seen:
                    seen.add(key)
                    results[clip].append({
                        'type': 'EDIT', 'speaker': 'UNKNOWN',
                        'quote': quote, 'why': '', 'seconds': secs
                    })

        # Pattern E: SYNC (clip_name, TC): "quote"
        for m in re.finditer(r'SYNC\s*\(([^)]+?),\s*' + TC_RE + r'\)\s*:?\s*["\u201c](.+?)(?:["\u201d]|$)', s):
            clip = norm(m.group(1).strip())
            tc = m.group(2)
            quote = m.group(3).rstrip('""\u201d')
            if clip:
                proposed_clip = clip
                secs = tc_to_sec(tc)
                key = (clip, secs, quote[:30])
                if key not in seen:
                    seen.add(key)
                    results[clip].append({
                        'type': 'EDIT', 'speaker': 'UNKNOWN',
                        'quote': quote, 'why': '', 'seconds': secs
                    })

        # Pattern F: Look for known clip names in the line that set context
        # e.g., "DON (mike tapes call 1):" or "(GOPR9615):" or "Over: 10-4 leaving abq"
        for clip in known_clips:
            if clip in s and len(clip) > 4:
                proposed_clip = clip
                break

        # Pattern G: SPEAKER (clip_name): "quote" (no TC in parens, but followed by TC)
        for m in re.finditer(r'([A-Z_]+)\s*\(([^)]{4,})\)\s*:?\s*["\u201c](.+?)(?:["\u201d]|$)', s):
            sp = m.group(1)
            maybe_clip = norm(m.group(2).strip())
            if sp in KNOWN_SPEAKERS and maybe_clip and maybe_clip in known_clips:
                proposed_clip = maybe_clip

        # Pattern H: Within a time block, SPEAKER (TC): "quote" or [TC] "quote"
        # uses proposed_clip context
        if proposed_clip:
            # SPEAKER (TC): "quote"
            for m in re.finditer(r'\b([A-Z_]+)\s+\(' + TC_RE + r'\)\s*:\s*["\u201c](.+?)(?:["\u201d]|$)', s):
                sp = m.group(1)
                if sp in KNOWN_SPEAKERS:
                    tc = m.group(2)
                    quote = m.group(3).rstrip('""\u201d')
                    secs = tc_to_sec(tc)
                    key = (proposed_clip, secs, quote[:30])
                    if key not in seen:
                        seen.add(key)
                        results[proposed_clip].append({
                            'type': 'EDIT', 'speaker': SPEAKER_MAP.get(sp, sp),
                            'quote': quote, 'why': '', 'seconds': secs
                        })

            # [TC] SPEAKER: "quote" or [TC] "quote"
            for m in re.finditer(r'\[' + TC_RE + r'\]\s*(?:([A-Z_]+)\s*:\s*)?["\u201c](.+?)(?:["\u201d]|$)', s):
                tc = m.group(1)
                sp = m.group(2) if m.group(2) else 'UNKNOWN'
                quote = m.group(3).rstrip('""\u201d')
                secs = tc_to_sec(tc)
                key = (proposed_clip, secs, quote[:30])
                if key not in seen:
                    seen.add(key)
                    results[proposed_clip].append({
                        'type': 'EDIT', 'speaker': SPEAKER_MAP.get(sp, sp) if sp in KNOWN_SPEAKERS else sp,
                        'quote': quote, 'why': '', 'seconds': secs
                    })

            # INTERCUT: SPEAKER (TC): "quote"
            for m in re.finditer(r'INTERCUT:\s*([A-Z_]+)\s*\(' + TC_RE + r'\)\s*:\s*["\u201c](.+?)(?:["\u201d]|$)', s):
                sp = m.group(1)
                if sp in KNOWN_SPEAKERS:
                    tc = m.group(2)
                    quote = m.group(3).rstrip('""\u201d')
                    secs = tc_to_sec(tc)
                    key = (proposed_clip, secs, quote[:30])
                    if key not in seen:
                        seen.add(key)
                        results[proposed_clip].append({
                            'type': 'EDIT', 'speaker': SPEAKER_MAP.get(sp, sp),
                            'quote': quote, 'why': '', 'seconds': secs
                        })

    return results


def main():
    with open(INPUT_FILE, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    # Pass 1: Available footage sections
    avail_results, seen = extract_from_available(lines)

    # Pass 2: Proposed cut sections
    proposed_results = extract_from_proposed(lines, seen)

    # Merge
    all_results = defaultdict(list)
    for d in [avail_results, proposed_results]:
        for clip, selects in d.items():
            all_results[clip].extend(selects)

    # Build output with per-clip dedup
    output = []
    for filename in sorted(all_results.keys()):
        selects = sorted(all_results[filename], key=lambda x: x['seconds'])
        # Dedup: if same seconds and quotes share first 25 chars, keep the longer one
        deduped = []
        for s in selects:
            found_dup = False
            for j, existing in enumerate(deduped):
                if existing['seconds'] == s['seconds'] and \
                   existing['quote'][:25] == s['quote'][:25]:
                    # Keep the longer quote
                    if len(s['quote']) > len(existing['quote']):
                        deduped[j] = s
                    found_dup = True
                    break
            if not found_dup:
                deduped.append(s)
        output.append({'filename': filename, 'selects': deduped})

    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    # Stats
    total_clips = len(output)
    total_selects = sum(len(e['selects']) for e in output)
    speaker_counts = defaultdict(int)
    for e in output:
        for s in e['selects']:
            speaker_counts[s['speaker']] += 1

    print(f"Written to: {OUTPUT_FILE}")
    print(f"\n{'='*60}")
    print(f"TEXTEDIT SELECTS EXTRACTION STATS")
    print(f"{'='*60}")
    print(f"Total clips:   {total_clips}")
    print(f"Total selects: {total_selects}")
    print(f"  from AVAILABLE FOOTAGE: {sum(len(v) for v in avail_results.values())}")
    print(f"  from PROPOSED CUT:      {sum(len(v) for v in proposed_results.values())}")
    print(f"\nBreakdown by speaker:")
    print(f"{'-'*40}")
    for speaker, count in sorted(speaker_counts.items(), key=lambda x: -x[1]):
        print(f"  {speaker:25s} {count:4d}")
    print(f"{'-'*40}")
    print(f"  {'TOTAL':25s} {total_selects:4d}")

    print(f"\nTop 25 clips by select count:")
    print(f"{'-'*60}")
    sorted_clips = sorted(output, key=lambda x: -len(x['selects']))
    for entry in sorted_clips[:25]:
        print(f"  {entry['filename'][:50]:50s} {len(entry['selects']):4d}")
    print(f"{'='*60}")


if __name__ == '__main__':
    main()
