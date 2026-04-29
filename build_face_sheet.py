#!/usr/bin/env python3
"""
Build a single labeled reference contact sheet from faces/ folder.
Picks best 1-2 images per character, labels them, tiles into one image.
"""

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

FACES_DIR = Path(__file__).parent / "faces"
OUTPUT = Path(__file__).parent / "faces" / "reference_sheet.jpg"

SELECTIONS = [
    # Main cast — 2 refs each for the tricky ones
    ("don_01_closeup_red_wall.png", "DON"),
    ("don_08_tiedye_long_hair.png", "DON (early)"),
    ("tom_08_warm_smile.png", "TOM"),
    ("tom .png", "TOM (alt)"),
    ("hector_05_tank_top_necklace_couch.png", "HECTOR"),
    ("hector 2.png", "HECTOR (beard)"),
    ("hector .png", "HECTOR (home)"),
    ("mike.png", "MIKE"),
    ("mike 1.png", "MIKE (mic)"),
    ("freddie 2.png", "FREDDIE"),
    ("steve.png", "STEVE"),
    ("gordon.png", "GORDON"),
    # Secondary cast
    ("joe 1.png", "JOE"),
    ("maria.png", "MARIA"),
    ("nali .png", "NALI"),
    ("wolf.png", "WOLF"),
    ("duke.png", "DUKE"),
    ("will.png", "WILL"),
    ("ines.png", "INES"),
    ("luna.png", "LUNA"),
    ("ruby .png", "RUBY"),
    ("oscar.png", "OSCAR"),
    ("achilea.png", "ACHILEA"),
    ("nico.png", "NICO"),
    ("tal.png", "TAL"),
    ("john.png", "JOHN"),
    ("nick.png", "NICK"),
    ("judge.png", "JUDGE"),
]

CELL_W = 200
IMG_H = 200
LABEL_H = 30
CELL_H = IMG_H + LABEL_H
COLS = 7
BG_COLOR = (0, 0, 0)
LABEL_COLOR = (255, 255, 255)


def main():
    # Verify
    missing = [f for f, _ in SELECTIONS if not (FACES_DIR / f).exists()]
    if missing:
        print(f"Missing: {missing}")
        return

    n = len(SELECTIONS)
    rows = (n + COLS - 1) // COLS

    # Try to load a monospace font
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 14)
    except Exception:
        font = ImageFont.load_default()

    # Create canvas
    canvas = Image.new("RGB", (COLS * CELL_W, rows * CELL_H), BG_COLOR)
    draw = ImageDraw.Draw(canvas)

    for idx, (fname, label) in enumerate(SELECTIONS):
        col = idx % COLS
        row = idx // COLS
        x0 = col * CELL_W
        y0 = row * CELL_H

        # Load and resize face image
        img = Image.open(FACES_DIR / fname).convert("RGB")
        # Fit within CELL_W x IMG_H maintaining aspect ratio
        img.thumbnail((CELL_W, IMG_H), Image.LANCZOS)

        # Center in cell
        paste_x = x0 + (CELL_W - img.width) // 2
        paste_y = y0 + (IMG_H - img.height) // 2
        canvas.paste(img, (paste_x, paste_y))

        # Draw label centered below image
        bbox = draw.textbbox((0, 0), label, font=font)
        text_w = bbox[2] - bbox[0]
        text_x = x0 + (CELL_W - text_w) // 2
        text_y = y0 + IMG_H + 6
        draw.text((text_x, text_y), label, fill=LABEL_COLOR, font=font)

    canvas.save(OUTPUT, quality=90)
    size_kb = OUTPUT.stat().st_size / 1024
    print(f"Done: {OUTPUT} ({size_kb:.0f} KB, {COLS}x{rows} grid, {n} faces)")

    import subprocess
    subprocess.Popen(["open", str(OUTPUT)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
