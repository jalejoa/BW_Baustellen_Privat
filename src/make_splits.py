"""
Stage 4 of the pretraining dataset pipeline (M1.5) -- spatial train/val/test
split. M1.0 audit verdict c: REWRITE, neither thesis split (random by tile,
random by site) is acceptable -- both leak spatial autocorrelation between
neighbouring tiles across splits (see docs/phase-1/m1.0-thesis-pipeline-audit.md).
This assigns coarse grid BLOCKS wholesale to train/val/test, so no val/test
tile sits next to a train tile.

Block grid defined over the FULL BW VRT extent (absolute pixel coordinates
in the big grid), not just the pilot window -- per the user's suggestion, so
the same block grid is directly reusable once M1.4b/M1.5 scale to statewide
data; for now only blocks that contain at least one kept pilot tile get
assigned to a split.

Block size: BLOCK_SIZE_TILES x BLOCK_SIZE_TILES tiles (default 4x4 =
2048x2048 px, ~9.8x9.8 km at Planet resolution) -- large enough that
neighbouring blocks in different splits aren't texturally near-identical,
small enough to give enough blocks for a reasonable 70/15/15 assignment.
(Originally sized with rare-class -- autobahn -- coverage in mind; the
model is binary now, see rasterize_mask.py, but the block size choice
still stands.)
"""
import json
import random
from collections import defaultdict

import rasterio

from config import DATA_DIR

TILES_DIR = DATA_DIR / "pretraining" / "pilot" / "tiles"
TILE_IDS_JSON = TILES_DIR / "tile_ids.json"
MASKS_DIR = TILES_DIR / "masks"
WINDOW_JSON = DATA_DIR / "pretraining" / "pilot" / "pilot_window.json"
OUT_SPLITS_DIR = TILES_DIR / "splits"

TILE_SIZE = 512
BLOCK_SIZE_TILES = 4  # 4x4 tiles per block (~9.8x9.8 km)

TRAIN_FRAC = 0.70
VAL_FRAC = 0.15
SEED = 42

CLASS_NAME = {1: "road"}


def block_id(top: int, left: int, row_off: int, col_off: int) -> tuple:
    """Block coordinates in the FULL BW grid's absolute pixel space."""
    abs_row = row_off + top
    abs_col = col_off + left
    block_px = BLOCK_SIZE_TILES * TILE_SIZE
    return (abs_row // block_px, abs_col // block_px)


def main():
    tile_ids = json.loads(TILE_IDS_JSON.read_text())
    win_info = json.loads(WINDOW_JSON.read_text())
    row_off, col_off = win_info["row_off"], win_info["col_off"]

    blocks = defaultdict(list)
    for tid in tile_ids:
        _, top_s, left_s = tid.split("_")
        bid = block_id(int(top_s), int(left_s), row_off, col_off)
        blocks[bid].append(tid)

    block_ids = list(blocks.keys())
    random.Random(SEED).shuffle(block_ids)

    n_total = len(tile_ids)
    target = {
        "train": TRAIN_FRAC * n_total,
        "val": VAL_FRAC * n_total,
        "test": (1 - TRAIN_FRAC - VAL_FRAC) * n_total,
    }
    counts = {"train": 0, "val": 0, "test": 0}
    splits = {"train": [], "val": [], "test": []}

    for bid in block_ids:
        deficits = {s: target[s] - counts[s] for s in counts}
        chosen = max(deficits, key=deficits.get)
        splits[chosen].extend(blocks[bid])
        counts[chosen] += len(blocks[bid])

    OUT_SPLITS_DIR.mkdir(parents=True, exist_ok=True)
    for split, ids in splits.items():
        (OUT_SPLITS_DIR / f"{split}.txt").write_text("\n".join(sorted(ids)), encoding="utf-8")

    print(f"[splits] {len(block_ids)} blocks ({BLOCK_SIZE_TILES}x{BLOCK_SIZE_TILES} tiles each) -> "
          + " | ".join(f"{k}: {len(v)} tiles ({100.0*len(v)/n_total:.1f}%)" for k, v in splits.items()))

    print("[splits] Per-class tile presence per split (tiles containing >=1 px of that class):")
    for split, ids in splits.items():
        presence = {v: 0 for v in CLASS_NAME}
        for tid in ids:
            with rasterio.open(MASKS_DIR / f"{tid}_mask.tif") as src:
                m = src.read(1)
            for v in CLASS_NAME:
                if (m == v).any():
                    presence[v] += 1
        print(f"[splits]   {split} (n={len(ids)}): " + ", ".join(
            f"{name}={presence[v]}" for v, name in CLASS_NAME.items()))

    print(f"[splits] Written to {OUT_SPLITS_DIR}")


if __name__ == "__main__":
    main()
