"""
Stage 5 of the pretraining dataset pipeline (M1.6) -- per-band mean/std from
train tiles, reused as-is from build_pretrain_dataset.py::compute_norm()
(M1.0 audit verdict b: reuse the z-score method, recompute the values on
this dataset). Two-pass algorithm: per-tile mean and mean-of-squares,
averaged across tiles, var = E[X^2] - E[X]^2.
"""
import json
from pathlib import Path

import numpy as np
import rasterio

from config import DATA_DIR

TILES_DIR = DATA_DIR / "pretraining" / "pilot" / "tiles"
IMAGES_DIR = TILES_DIR / "images"
TRAIN_SPLIT = TILES_DIR / "splits" / "train.txt"
OUT_JSON = DATA_DIR / "pretraining" / "pilot" / "stats" / "norm_stats_pilot_8b.json"


def main():
    train_ids = [ln.strip() for ln in TRAIN_SPLIT.read_text().splitlines() if ln.strip()]
    print(f"[norm] computing stats over {len(train_ids)} train tiles")

    means, sqs = [], []
    n_bands = None
    for tid in train_ids:
        with rasterio.open(IMAGES_DIR / f"{tid}.tif") as src:
            arr = src.read().astype(np.float32)  # [C, H, W]
        if n_bands is None:
            n_bands = arr.shape[0]
        x = arr.reshape(n_bands, -1)
        means.append(x.mean(axis=1))
        sqs.append((x ** 2).mean(axis=1))

    m = np.mean(np.stack(means), axis=0)
    v = np.mean(np.stack(sqs), axis=0) - m ** 2
    s = np.sqrt(np.maximum(v, 1e-8))

    stats = {"mean": m.tolist(), "std": s.tolist()}
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(stats, indent=2), encoding="utf-8")

    print(f"[norm] {n_bands} bands:")
    for i in range(n_bands):
        print(f"[norm]   band {i+1}: mean={m[i]:.2f} std={s[i]:.2f}")
    print(f"[norm] Stats saved: {OUT_JSON}")


if __name__ == "__main__":
    main()
