#!/usr/bin/env python3
"""Re-analyze clips that have transcripts but missing analysis cache files.
Uses vision fallback for thin transcripts, vision supplement for all video clips."""

import hashlib
import json
import logging
import sys
from pathlib import Path

from openai import OpenAI
from tqdm import tqdm

import config
from ingest_footage import (
    analyze_with_llm,
    cache_id,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

import pandas as pd


def main():
    client = OpenAI(api_key=config.OPENAI_API_KEY)
    df = pd.read_csv(config.INVENTORY_CSV)

    analysis_dir = config.ANALYSIS_CACHE
    transcript_dir = config.TRANSCRIPT_CACHE

    # Find clips with transcript but no analysis
    to_analyze = []
    for _, row in df.iterrows():
        full_path = row.get("Full Path", "")
        if not full_path:
            continue
        video_path = Path(full_path)
        cid = cache_id(video_path)

        analysis_path = analysis_dir / f"{cid}.json"
        transcript_path = transcript_dir / f"{cid}.json"

        if analysis_path.exists():
            continue  # already has analysis

        if not transcript_path.exists():
            continue  # no transcript to work with (and we need video_path for vision)

        rel_path = row.get("Relative Path", video_path.name)

        # Load transcript
        with open(transcript_path) as f:
            td = json.load(f)

        to_analyze.append({
            "video_path": video_path,
            "filename": video_path.name,
            "rel_path": rel_path,
            "analysis_path": analysis_path,
            "transcript_text": td.get("full_text", ""),
            "language": td.get("language", "en"),
        })

    print(f"Found {len(to_analyze)} clips needing analysis")

    if not to_analyze:
        print("Nothing to do.")
        return

    success = 0
    failed = 0
    for item in tqdm(to_analyze, desc="Analyzing"):
        try:
            result = analyze_with_llm(
                client,
                item["transcript_text"],
                item["filename"],
                item["analysis_path"],
                relative_path=item["rel_path"],
                video_path=item["video_path"],
                language=item["language"],
            )
            if result:
                success += 1
            else:
                failed += 1
        except Exception as e:
            logger.error(f"Error on {item['filename']}: {e}")
            failed += 1

    print(f"\nDone: {success} succeeded, {failed} failed")


if __name__ == "__main__":
    main()
