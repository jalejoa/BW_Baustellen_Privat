"""
M1.6 -- visual inspection of predictions vs. imagery/ground truth on
held-out test tiles, the explicit verification criterion in
docs/plan_baulanderschliessung.md ("inspección visual de predicciones vs
imagen real en al menos 10 tiles no vistos"). Adapted from the thesis
repo's src/visualize_unet.py (M1.0 audit row 18: overlay logic reused
as-is -- the thesis was already binary, so the "categorical palette"
caveat M1.0 recorded doesn't apply now that this project's model reverted
to binary too).

For each tile: RGB image (percentile-stretched, bands 6/4/2 = R/G/B),
ground-truth mask, predicted mask, and a TP/FP/FN overlay (green/red/blue)
-- plus a montage of all sampled tiles per model.

Run against both trained checkpoints with the same seed so the exact same
test tiles are compared side by side:
  /home/ayala/masterthesis/venv/bin/python3 src/visualize.py --out_name unet_pilot_v1
  /home/ayala/masterthesis/venv/bin/python3 src/visualize.py --out_name unet_pilot_baseline
"""
import argparse
import json
import random
from pathlib import Path

import numpy as np
import torch
import matplotlib.pyplot as plt
from torch.amp import autocast

from config import DATA_DIR
from model import UNet, set_seed
from train import PILOT_DIR, TilesDataset, load_ids, read_tif

RGB_BANDS_1BASED = [6, 4, 2]  # PlanetScope 8-band: R=6, G=4, B=2


def _percentile_stretch(img, p_low=2, p_high=98, eps=1e-8):
    out = np.empty_like(img, dtype=np.float32)
    for c in range(img.shape[-1]):
        lo = np.percentile(img[..., c], p_low)
        hi = np.percentile(img[..., c], p_high)
        out[..., c] = (img[..., c] - lo) / (hi - lo + eps)
    return np.clip(out, 0.0, 1.0)


def _make_rgb(arr_chw, rgb_bands_1based=RGB_BANDS_1BASED):
    idx = [b - 1 for b in rgb_bands_1based]
    rgb = np.stack([arr_chw[idx[0]], arr_chw[idx[1]], arr_chw[idx[2]]], axis=-1)
    return _percentile_stretch(rgb)


def _overlay_tpfpfn(rgb, gt, pred, alpha=0.45):
    tp = (pred == 1) & (gt == 1)
    fp = (pred == 1) & (gt == 0)
    fn = (pred == 0) & (gt == 1)

    overlay = rgb.copy()
    col_tp = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    col_fp = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    col_fn = np.array([0.0, 0.4, 1.0], dtype=np.float32)
    for mask, col in [(tp, col_tp), (fp, col_fp), (fn, col_fn)]:
        if mask.any():
            overlay[mask] = (1 - alpha) * overlay[mask] + alpha * col
    return np.clip(overlay, 0.0, 1.0)


def run_visualization(out_name, split="test", ckpt="best.pth", threshold=0.5,
                       n_samples=12, seed=42, cpu=False, base_c=None,
                       save_dir=None, make_montage=True):
    set_seed(seed)

    images_dir = PILOT_DIR / "tiles" / "images"
    masks_dir = PILOT_DIR / "tiles" / "masks"
    splits_dir = PILOT_DIR / "tiles" / "splits"
    stats_path = PILOT_DIR / "stats" / "norm_stats_pilot_8b.json"

    outdir = DATA_DIR / "models" / "road_pretrain" / out_name
    cfg_path = outdir / "run_config.json"
    if base_c is None:
        base_c = 64
        if cfg_path.exists():
            base_c = json.loads(cfg_path.read_text()).get("base_c", base_c)

    ids_all = load_ids(splits_dir / f"{split}.txt")
    if not ids_all:
        raise RuntimeError(f"No ids found for split={split}")
    n = min(n_samples, len(ids_all))
    ids = random.sample(ids_all, k=n)

    save_dir_path = Path(save_dir) if save_dir else outdir / "viz" / split
    save_dir_path.mkdir(parents=True, exist_ok=True)

    stats = json.loads(stats_path.read_text())
    mean, std = stats["mean"], stats["std"]

    device = torch.device("cuda" if (torch.cuda.is_available() and not cpu) else "cpu")
    device_type = device.type
    amp_on = device_type == "cuda"

    ds = TilesDataset(ids, images_dir, masks_dir, mean, std, augment=False)

    model = UNet(in_channels=len(mean), base_c=base_c).to(device)
    ckpt_candidate = Path(ckpt)
    ckpt_path = ckpt_candidate if ckpt_candidate.exists() else outdir / ckpt
    if not ckpt_path.exists():
        raise FileNotFoundError(f"Checkpoint not found: {ckpt_path}")
    state = torch.load(ckpt_path, map_location=device)
    model.load_state_dict(state["model"])
    model.eval()

    saved = []
    for i in range(n):
        x_t, y_t, tid = ds[i]
        x = x_t.unsqueeze(0).to(device)
        y = y_t.squeeze(0).numpy().astype(np.uint8)

        with torch.no_grad():
            with autocast(device_type=device_type, enabled=amp_on):
                logits = model(x)
            probs = torch.sigmoid(logits)[0, 0].float().cpu().numpy()
        pred = (probs >= threshold).astype(np.uint8)

        raw = read_tif(images_dir / f"{tid}.tif").astype(np.float32)
        rgb = _make_rgb(raw)
        overlay = _overlay_tpfpfn(rgb, gt=y, pred=pred)

        tp = int(((pred == 1) & (y == 1)).sum())
        fp = int(((pred == 1) & (y == 0)).sum())
        fn = int(((pred == 0) & (y == 1)).sum())

        fig = plt.figure(figsize=(14, 4))
        for j, (arr, title, kwargs) in enumerate([
            (rgb, f"{tid}\nRGB bands {RGB_BANDS_1BASED}", {}),
            (y, "GT mask", {"vmin": 0, "vmax": 1}),
            (pred, f"Pred (thr={threshold:.2f})", {"vmin": 0, "vmax": 1}),
            (overlay, f"Overlay TP/FP/FN\nTP={tp:,} FP={fp:,} FN={fn:,}", {}),
        ]):
            ax = plt.subplot(1, 4, j + 1)
            ax.imshow(arr, **kwargs)
            ax.set_title(title)
            ax.axis("off")
        plt.tight_layout()

        out_png = save_dir_path / f"{tid}_viz.png"
        fig.savefig(out_png, dpi=300, bbox_inches="tight")
        plt.close(fig)
        saved.append(str(out_png))

    montage_path = None
    if make_montage and n > 0:
        cols = min(3, n)
        rows = int(np.ceil(n / cols))
        fig = plt.figure(figsize=(9 * cols, 2.6 * rows))
        for j in range(n):
            img = plt.imread(saved[j])
            ax = plt.subplot(rows, cols, j + 1)
            ax.imshow(img)
            ax.axis("off")
        plt.tight_layout()
        montage_path = save_dir_path / f"montage_{split}_{out_name}.png"
        fig.savefig(montage_path, dpi=300, bbox_inches="tight")
        plt.close(fig)

    print(f"[viz] {out_name} ({split}): {n} tiles -> {save_dir_path}")
    if montage_path:
        print(f"[viz] montage: {montage_path}")

    return {
        "out_name": out_name, "split": split, "ckpt": str(ckpt_path),
        "n_samples": n, "selected_ids": ids, "save_dir": str(save_dir_path),
        "saved_pngs": saved, "montage": str(montage_path) if montage_path else None,
    }


def parse_args():
    ap = argparse.ArgumentParser(description="Visualize U-Net road predictions vs. GT (M1.6)")
    ap.add_argument("--out_name", type=str, required=True)
    ap.add_argument("--split", type=str, choices=["val", "test"], default="test")
    ap.add_argument("--ckpt", type=str, default="best.pth")
    ap.add_argument("--threshold", type=float, default=0.5)
    ap.add_argument("--n_samples", type=int, default=12)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--cpu", action="store_true")
    ap.add_argument("--base_c", type=int, default=None)
    ap.add_argument("--save_dir", type=str, default=None)
    ap.add_argument("--no_montage", action="store_true")
    return ap.parse_args()


if __name__ == "__main__":
    a = parse_args()
    run_visualization(
        out_name=a.out_name, split=a.split, ckpt=a.ckpt, threshold=a.threshold,
        n_samples=a.n_samples, seed=a.seed, cpu=a.cpu, base_c=a.base_c,
        save_dir=a.save_dir, make_montage=(not a.no_montage),
    )
