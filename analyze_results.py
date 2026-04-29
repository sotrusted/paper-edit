#!/usr/bin/env python3
"""
Generate statistics and insights from processed footage
"""

import pandas as pd
from pathlib import Path
from datetime import timedelta
from collections import Counter
import config

def parse_duration(duration_str):
    """Parse HH:MM:SS to seconds"""
    try:
        if pd.isna(duration_str) or duration_str == '':
            return 0
        parts = duration_str.split(':')
        if len(parts) == 3:
            h, m, s = parts
            return int(h) * 3600 + int(m) * 60 + int(s)
        return 0
    except:
        return 0

def analyze():
    """Generate comprehensive statistics"""

    if not config.MASTER_CSV.exists():
        print(f"Error: {config.MASTER_CSV} not found")
        print("Run ingest_footage.py first!")
        return

    df = pd.read_csv(config.MASTER_CSV)

    # Calculate total duration
    df['duration_seconds'] = df['Duration'].apply(parse_duration)
    total_seconds = df['duration_seconds'].sum()
    total_duration = str(timedelta(seconds=int(total_seconds)))

    # Calculate total size
    total_size_mb = df['Size (MB)'].sum()
    total_size_gb = total_size_mb / 1024

    print(f"\n{'='*80}")
    print("LOGICAL MAN - FOOTAGE ANALYSIS")
    print(f"{'='*80}\n")

    print(f"OVERVIEW")
    print(f"   Total clips:       {len(df)}")
    print(f"   Total duration:    {total_duration} ({total_seconds/3600:.1f} hours)")
    print(f"   Total size:        {total_size_gb:.1f} GB")
    print(f"   Avg clip length:   {timedelta(seconds=int(total_seconds/len(df)))}")
    print()

    # Category breakdown
    print(f"CATEGORIES")
    category_counts = df['Category'].value_counts()
    for cat, count in category_counts.items():
        cat_duration = df[df['Category'] == cat]['duration_seconds'].sum()
        cat_hours = cat_duration / 3600
        pct = (count / len(df)) * 100
        print(f"   {cat:20} {count:3} clips ({pct:5.1f}%) - {cat_hours:.1f}h")
    print()

    # Content density breakdown
    print(f"CONTENT DENSITY")
    density_counts = df['Content Density'].value_counts()
    for density, count in density_counts.items():
        pct = (count / len(df)) * 100
        print(f"   {density:20} {count:3} clips ({pct:5.1f}%)")
    print()

    # Hector state
    print(f"HECTOR STATE (when present)")
    hector_df = df[~df['Hector State'].isin(['N_A', 'ABSENT'])]
    if not hector_df.empty:
        hector_counts = hector_df['Hector State'].value_counts()
        for state, count in hector_counts.items():
            pct = (count / len(hector_df)) * 100
            print(f"   {state:20} {count:3} clips ({pct:5.1f}%)")
    print()

    # Language mix
    print(f"LANGUAGE MIX")
    lang_counts = df['Language Mix'].value_counts()
    for lang, count in lang_counts.items():
        pct = (count / len(df)) * 100
        print(f"   {lang:20} {count:3} clips ({pct:5.1f}%)")
    print()

    # Top themes
    print(f"TOP THEMES")
    all_themes = []
    for themes_str in df['Themes'].dropna():
        themes = [t.strip() for t in themes_str.split(',') if t.strip()]
        all_themes.extend(themes)

    theme_counts = Counter(all_themes)
    for theme, count in theme_counts.most_common(15):
        print(f"   {theme:30} {count:3} clips")
    print()

    # Quick filters
    print(f"QUICK FILTERS")
    print(f"   HIGH density:      {len(df[df['Content Density'] == 'HIGH'])}")
    print(f"   RITUAL clips:      {len(df[df['Category'] == 'RITUAL'])}")
    print(f"   Interviews:        {len(df[df['Category'] == 'INTERVIEW'])}")
    print(f"   Hector MANIC:      {len(df[df['Hector State'] == 'MANIC'])}")
    print(f"   Hector PERFORMING: {len(df[df['Hector State'] == 'PERFORMING'])}")
    print(f"   SPANGLISH:         {len(df[df['Language Mix'] == 'SPANGLISH'])}")
    print()

    print(f"{'='*80}\n")

if __name__ == "__main__":
    analyze()
