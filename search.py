#!/usr/bin/env python3
"""
Quick search utility for the master CSV
Usage: python search.py "monkey"
"""

import sys
import pandas as pd
from pathlib import Path
import config

def search_footage(query: str):
    """
    Search the master CSV for footage matching query.
    """
    if not config.MASTER_CSV.exists():
        print(f"Error: {config.MASTER_CSV} not found")
        print("Run ingest_footage.py first!")
        return

    df = pd.read_csv(config.MASTER_CSV)

    # Search across multiple columns
    mask = (
        df['Summary'].str.contains(query, case=False, na=False) |
        df['Themes'].str.contains(query, case=False, na=False) |
        df['Characters Heard'].str.contains(query, case=False, na=False) |
        df['Selects'].str.contains(query, case=False, na=False)
    )

    results = df[mask]

    if results.empty:
        print(f"No results found for: {query}")
        return

    print(f"\n{'='*80}")
    print(f"Found {len(results)} clips matching '{query}'")
    print(f"{'='*80}\n")

    for idx, row in results.iterrows():
        print(f"  {row['File Name']}")
        print(f"   Category: {row['Category']} | Density: {row['Content Density']} | Duration: {row['Duration']}")
        print(f"   Themes: {row['Themes']}")
        print(f"   Summary: {row['Summary']}")

        # Show if selects contain the query
        if query.lower() in str(row['Selects']).lower():
            print(f"   -> Contains matching select")

        print()

def list_by_category():
    """
    Show breakdown by category.
    """
    if not config.MASTER_CSV.exists():
        print(f"Error: {config.MASTER_CSV} not found")
        return

    df = pd.read_csv(config.MASTER_CSV)

    print(f"\n{'='*80}")
    print("FOOTAGE BREAKDOWN BY CATEGORY")
    print(f"{'='*80}\n")

    category_counts = df['Category'].value_counts()

    for category, count in category_counts.items():
        print(f"{category:25} {count:3} clips")

    print(f"\n{'Total:':<25} {len(df):3} clips")

def list_by_density():
    """
    Show breakdown by content density.
    """
    if not config.MASTER_CSV.exists():
        print(f"Error: {config.MASTER_CSV} not found")
        return

    df = pd.read_csv(config.MASTER_CSV)

    print(f"\n{'='*80}")
    print("FOOTAGE BREAKDOWN BY CONTENT DENSITY")
    print(f"{'='*80}\n")

    density_counts = df['Content Density'].value_counts()

    for density, count in density_counts.items():
        print(f"{density:25} {count:3} clips")

def list_themes():
    """
    Show breakdown by theme frequency.
    """
    if not config.MASTER_CSV.exists():
        print(f"Error: {config.MASTER_CSV} not found")
        return

    df = pd.read_csv(config.MASTER_CSV)

    print(f"\n{'='*80}")
    print("THEME FREQUENCY")
    print(f"{'='*80}\n")

    from collections import Counter
    all_themes = []
    for themes_str in df['Themes'].dropna():
        themes = [t.strip() for t in themes_str.split(',') if t.strip()]
        all_themes.extend(themes)

    theme_counts = Counter(all_themes)
    for theme, count in theme_counts.most_common():
        print(f"   {theme:30} {count:3} clips")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python search.py 'monkey'        - Search for clips")
        print("  python search.py --categories    - List by category")
        print("  python search.py --density       - List by content density")
        print("  python search.py --themes        - List by theme frequency")
        sys.exit(1)

    arg = sys.argv[1]

    if arg == "--categories":
        list_by_category()
    elif arg == "--density":
        list_by_density()
    elif arg == "--themes":
        list_themes()
    else:
        search_footage(arg)
