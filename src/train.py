"""
M1.6 -- U-Net training/eval entry point for binary road detection (pilot
area). Adapted from the thesis repo's src/pretrain_unet.py (M1.0 audit:
training-loop pattern -- AdamW, no scheduler, AMP, early stopping on val
IoU, best/last checkpointing -- reused as-is; the loss is the weighted
BCE+Dice combo decided in docs/phase-1/m1.6-class-imbalance-question.md,
confirmed by /council on 2026-09-01, not the thesis's plain 50/50
bce_dice_loss).

Two loss modes (--loss_mode), runnable against the SAME dataset/splits so
they're directly comparable -- the council's recommended parallel baseline
(m1.6-class-imbalance-question.md, "Concrete plan", point 4):
  - "tempered" (default): BCE pos_weight = sqrt(bg_px/road_px), computed
    from the actual train split (should land close to the ~5.7 already
    documented for the full 581-tile set) + Dice, alpha=0.5.
  - "plain": unweighted BCE + Dice, alpha=0.5 -- cheap baseline to check
    empirically whether tempering helps over this simpler default, instead
    of assuming it does because it's inherited from the old multi-class
    (480:1) setup.

Metrics logged per epoch (train + val): total loss, BCE component, Dice
component (separately -- council's diagnostic recommendation, to see which
term dominates the gradient), IoU, F1, precision, recall (precision/recall
kept separate from F1 as a cheap proxy for the still-open
thin-road-recall-vs-IoU question -- whichever Michael eventually picks,
the data is already there). False-positive rate on the genuine negative
tiles (0% road, 72/581 in the pilot set) is reported at eval time
(--mode eval), not per-epoch -- too few negative tiles per batch to make a
per-epoch number meaningful.

Run with the project's geo/ML venv, not the ayala env (see
jaar-road-detection-status memory):
  /home/ayala/masterthesis/venv/bin/python3 src/train.py --mode train

Logs scalars + hparams to TensorBoard under each run's output dir. All
`--out_name` runs share the same parent dir, so one TensorBoard instance
covers every run (e.g. the tempered vs. plain baseline comparison):
  tensorboard --logdir data/models/road_pretrain
"""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import rasterio
import torch
from torch.utils.data import DataLoader, Dataset
from torch.utils.tensorboard import SummaryWriter

from config import DATA_DIR
from model import (
    UNet,
    bce_dice_loss,
    false_positive_rate_on_negatives,
    iou_f1_from_logits,
    road_pos_weight,
    set_seed,
)

PILOT_DIR = DATA_DIR / "pretraining" / "pilot"
METRIC_KEYS = ["loss", "bce", "dice", "iou", "f1", "precision", "recall"]


def read_tif(path):
    with rasterio.open(path) as src:
        return src.read()


def load_ids(split_txt):
    return [ln.strip() for ln in Path(split_txt).read_text(encoding="utf-8").splitlines() if ln.strip()]


class TilesDataset(Dataset):
    def __init__(self, ids, img_dir, msk_dir, mean, std, augment=False):
        self.ids = ids
        self.img_dir = Path(img_dir)
        self.msk_dir = Path(msk_dir)
        self.augment = augment
        self.mean = np.array(mean, dtype=np.float32)[:, None, None]
        self.std = np.array(std, dtype=np.float32)[:, None, None]

    def __len__(self):
        return len(self.ids)

    def __getitem__(self, idx):
        tid = self.ids[idx]
        img = read_tif(self.img_dir / f"{tid}.tif").astype(np.float32)  # [C,H,W]
        msk = read_tif(self.msk_dir / f"{tid}_mask.tif").astype(np.uint8)  # [1,H,W]
        if msk.ndim == 3:
            msk = msk[0]
        msk = (msk > 0).astype(np.float32)[None, ...]

        if self.augment:
            import random
            if random.random() < 0.5:
                img = img[:, :, ::-1].copy(); msk = msk[:, :, ::-1].copy()
            if random.random() < 0.5:
                img = img[:, ::-1, :].copy(); msk = msk[:, ::-1, :].copy()
            if random.random() < 0.3:
                img = np.rot90(img, k=1, axes=(1, 2)).copy(); msk = np.rot90(msk, k=1, axes=(1, 2)).copy()

        img = (img - self.mean) / (self.std + 1e-8)
        return torch.from_numpy(img), torch.from_numpy(msk), tid


def _jsonable(obj):
    if isinstance(obj, Path):
        return str(obj)
    if hasattr(obj, "item"):
        try:
            return obj.item()
        except Exception:
            pass
    return obj


def save_run_config(args, outdir, extra=None):
    cfg = {k: _jsonable(v) for k, v in vars(args).items()}
    cfg["timestamp"] = datetime.now().isoformat(timespec="seconds")
    if extra:
        for k, v in extra.items():
            cfg[k] = _jsonable(v)
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "run_config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return cfg


def _new_acc():
    return {k: 0.0 for k in METRIC_KEYS}


def run_train(args):
    set_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() and not args.cpu else "cpu")
    device_type = device.type
    print(f"Device: {device_type}")

    images_dir = PILOT_DIR / "tiles" / "images"
    masks_dir = PILOT_DIR / "tiles" / "masks"
    splits_dir = PILOT_DIR / "tiles" / "splits"
    stats_path = PILOT_DIR / "stats" / "norm_stats_pilot_8b.json"

    stats = json.loads(stats_path.read_text())
    mean, std = stats["mean"], stats["std"]

    train_ids = load_ids(splits_dir / "train.txt")
    val_ids = load_ids(splits_dir / "val.txt")
    ds_tr = TilesDataset(train_ids, images_dir, masks_dir, mean, std, augment=True)
    ds_va = TilesDataset(val_ids, images_dir, masks_dir, mean, std, augment=False)

    pos_weight = None
    if args.loss_mode == "tempered":
        pos_weight = road_pos_weight(train_ids, masks_dir)
        print(f"[loss] tempered mode: BCE pos_weight = sqrt(bg_px/road_px) on train split = {pos_weight:.3f}")
    else:
        print("[loss] plain mode: unweighted BCE (council-recommended parallel baseline)")

    nw = args.num_workers
    dl_tr = DataLoader(ds_tr, batch_size=args.batch_size, shuffle=True, num_workers=nw,
                        pin_memory=(device_type == "cuda"), persistent_workers=(nw > 0))
    dl_va = DataLoader(ds_va, batch_size=args.batch_size, shuffle=False, num_workers=nw,
                        pin_memory=(device_type == "cuda"), persistent_workers=(nw > 0))

    model = UNet(in_channels=len(mean), base_c=args.base_c).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.wd)

    scheduler = None
    if args.lr_schedule == "plateau":
        scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
            optimizer, mode="max", factor=args.lr_factor, patience=args.lr_patience)
        print(f"[lr] ReduceLROnPlateau: factor={args.lr_factor}, patience={args.lr_patience} (monitors val_iou)")
    elif args.lr_schedule == "cosine":
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=args.epochs)
        print(f"[lr] CosineAnnealingLR: T_max={args.epochs}")

    from torch.amp import GradScaler, autocast
    scaler = GradScaler(enabled=(device_type == "cuda"))

    outdir = DATA_DIR / "models" / "road_pretrain" / args.out_name
    outdir.mkdir(parents=True, exist_ok=True)
    save_run_config(args, outdir, extra={"pos_weight": pos_weight, "in_channels": len(mean)})

    tb_dir = outdir / "tensorboard"
    writer = SummaryWriter(log_dir=str(tb_dir))

    print("\n=== Training outputs ===")
    print(f"Run directory : {outdir}")
    print(f"Best model    : {outdir / 'best.pth'}")
    print(f"Last model    : {outdir / 'last.pth'}")
    print(f"History file  : {outdir / 'history.npy'}")
    print(f"Run config    : {outdir / 'run_config.json'}")
    print(f"TensorBoard   : {tb_dir}  (view with: tensorboard --logdir {outdir.parent})")
    print("========================\n")

    history = {"epoch": []}
    for k in METRIC_KEYS:
        history[f"train_{k}"] = []
        history[f"val_{k}"] = []

    best_val = -1.0
    best_val_f1 = -1.0
    bad_epochs = 0
    min_delta = 0.001

    for epoch in range(1, args.epochs + 1):
        t0 = time.time()
        model.train()
        acc = _new_acc()
        n = 0
        for img, msk, _ in dl_tr:
            img = img.to(device, non_blocking=True)
            msk = msk.to(device, non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            with autocast(device_type=device_type, enabled=(device_type == "cuda")):
                logits = model(img)
                loss, bce, dice = bce_dice_loss(logits, msk, pos_weight=pos_weight,
                                                 dice_smooth=args.dice_smooth, alpha=args.alpha)
            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()

            bs = img.size(0)
            iou, f1, prec, rec = iou_f1_from_logits(logits.detach(), msk)
            acc["loss"] += loss.item() * bs
            acc["bce"] += bce.item() * bs
            acc["dice"] += dice.item() * bs
            acc["iou"] += iou * bs
            acc["f1"] += f1 * bs
            acc["precision"] += prec * bs
            acc["recall"] += rec * bs
            n += bs
        for k in acc:
            acc[k] /= max(1, n)

        model.eval()
        vacc = _new_acc()
        vn = 0
        with torch.no_grad():
            for img, msk, _ in dl_va:
                img = img.to(device, non_blocking=True)
                msk = msk.to(device, non_blocking=True)
                with autocast(device_type=device_type, enabled=(device_type == "cuda")):
                    logits = model(img)
                    loss, bce, dice = bce_dice_loss(logits, msk, pos_weight=pos_weight,
                                                     dice_smooth=args.dice_smooth, alpha=args.alpha)
                bs = img.size(0)
                iou, f1, prec, rec = iou_f1_from_logits(logits, msk)
                vacc["loss"] += loss.item() * bs
                vacc["bce"] += bce.item() * bs
                vacc["dice"] += dice.item() * bs
                vacc["iou"] += iou * bs
                vacc["f1"] += f1 * bs
                vacc["precision"] += prec * bs
                vacc["recall"] += rec * bs
                vn += bs
        for k in vacc:
            vacc[k] /= max(1, vn)

        current_lr = optimizer.param_groups[0]["lr"]
        if scheduler is not None:
            if args.lr_schedule == "plateau":
                scheduler.step(vacc["iou"])
            else:
                scheduler.step()

        for k in METRIC_KEYS:
            writer.add_scalars(k, {"train": acc[k], "val": vacc[k]}, epoch)
        writer.add_scalar("lr", current_lr, epoch)

        elapsed = time.time() - t0
        gpu_log = ""
        if device_type == "cuda":
            torch.cuda.synchronize()
            mem = torch.cuda.memory_allocated() / (1024 ** 3)
            gpu_log = f" | GPU mem {mem:.2f}G"

        print(f"Epoch {epoch:03d} | {elapsed:.1f}s | lr {current_lr:.2e} | "
              f"train loss {acc['loss']:.4f} (bce {acc['bce']:.4f} dice {acc['dice']:.4f}) "
              f"iou {acc['iou']:.3f} f1 {acc['f1']:.3f} | "
              f"val loss {vacc['loss']:.4f} (bce {vacc['bce']:.4f} dice {vacc['dice']:.4f}) "
              f"iou {vacc['iou']:.3f} f1 {vacc['f1']:.3f}{gpu_log}")

        torch.save({"epoch": epoch, "model": model.state_dict(), "opt": optimizer.state_dict()},
                   outdir / "last.pth")
        if vacc["iou"] > best_val + min_delta:
            best_val = vacc["iou"]
            best_val_f1 = vacc["f1"]
            bad_epochs = 0
            torch.save({"epoch": epoch, "model": model.state_dict(), "opt": optimizer.state_dict(),
                        "val_iou": best_val}, outdir / "best.pth")
            print(f"  -> new best val IoU: {best_val:.3f} (checkpoint saved)")
        else:
            bad_epochs += 1

        history["epoch"].append(epoch)
        for k in METRIC_KEYS:
            history[f"train_{k}"].append(acc[k])
            history[f"val_{k}"].append(vacc[k])

        if epoch >= args.min_epochs and bad_epochs >= args.patience:
            print(f"Early stopping: no improvement for {bad_epochs} epochs.")
            break

    np.save(outdir / "history.npy", history)
    print(f"[train] history saved: {outdir / 'history.npy'}")

    writer.add_hparams(
        {
            "loss_mode": args.loss_mode,
            "alpha": args.alpha,
            "dice_smooth": args.dice_smooth,
            "lr_schedule": args.lr_schedule,
            "pos_weight": pos_weight if pos_weight is not None else 0.0,
            "lr": args.lr,
            "base_c": args.base_c,
            "batch_size": args.batch_size,
        },
        {"hparam/best_val_iou": best_val, "hparam/best_val_f1": best_val_f1},
    )
    writer.close()


def run_eval(args):
    from torch.amp import autocast
    set_seed(args.seed)

    images_dir = PILOT_DIR / "tiles" / "images"
    masks_dir = PILOT_DIR / "tiles" / "masks"
    splits_dir = PILOT_DIR / "tiles" / "splits"
    stats_path = PILOT_DIR / "stats" / "norm_stats_pilot_8b.json"

    outdir = DATA_DIR / "models" / "road_pretrain" / args.out_name
    base_c = args.base_c
    cfg_path = outdir / "run_config.json"
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text())
        base_c = cfg.get("base_c", base_c)

    ckpt_candidate = Path(args.ckpt)
    ckpt_path = ckpt_candidate if ckpt_candidate.exists() else outdir / args.ckpt
    if not ckpt_path.exists():
        raise FileNotFoundError(f"Checkpoint not found: {ckpt_path}")

    device = torch.device("cuda" if torch.cuda.is_available() and not args.cpu else "cpu")
    device_type = device.type
    print(f"Eval device: {device_type} | split: {args.split} | threshold: {args.threshold}")
    print(f"Checkpoint: {ckpt_path}")

    ids = load_ids(splits_dir / f"{args.split}.txt")
    print(f"Num tiles in {args.split}: {len(ids)}")
    stats = json.loads(stats_path.read_text())
    mean, std = stats["mean"], stats["std"]

    ds = TilesDataset(ids, images_dir, masks_dir, mean, std, augment=False)
    dl = DataLoader(ds, batch_size=args.batch_size, shuffle=False, num_workers=args.num_workers,
                     pin_memory=(device_type == "cuda"))

    model = UNet(in_channels=len(mean), base_c=base_c).to(device)
    ckpt = torch.load(ckpt_path, map_location=device)
    if "model" not in ckpt:
        raise KeyError(f"Checkpoint missing 'model' key: {ckpt_path}")
    model.load_state_dict(ckpt["model"])
    model.eval()

    thr = float(args.threshold)
    TP = FP = FN = 0
    sum_iou = sum_f1 = 0.0
    n = 0
    neg_fp = 0
    neg_total = 0

    with torch.no_grad():
        for img, msk, _ in dl:
            img = img.to(device, non_blocking=True)
            msk = msk.to(device, non_blocking=True)
            with autocast(device_type=device_type, enabled=(device_type == "cuda")):
                logits = model(img)

            iou_b, f1_b, _, _ = iou_f1_from_logits(logits, msk, thr=thr)
            bs = img.size(0)
            sum_iou += iou_b * bs
            sum_f1 += f1_b * bs
            n += bs

            probs = torch.sigmoid(logits)
            pred = (probs >= thr).int()
            gt = (msk >= 0.5).int()
            TP += (pred & gt).sum().item()
            FP += (pred & (1 - gt)).sum().item()
            FN += ((1 - pred) & gt).sum().item()

            fp_neg, total_neg = false_positive_rate_on_negatives(logits, msk, thr=thr)
            neg_fp += fp_neg
            neg_total += total_neg

    mean_iou = sum_iou / max(1, n)
    mean_f1 = sum_f1 / max(1, n)
    precision = TP / (TP + FP + 1e-8)
    recall = TP / (TP + FN + 1e-8)
    f1_pr = 2 * precision * recall / (precision + recall + 1e-8)

    print(f"{args.split.upper()} IoU (mean): {mean_iou:.3f}")
    print(f"{args.split.upper()} F1  (mean): {mean_f1:.3f}")
    print(f"{args.split.upper()} Precision: {precision:.3f}")
    print(f"{args.split.upper()} Recall   : {recall:.3f}")
    print(f"{args.split.upper()} F1(PR)    : {f1_pr:.3f}")
    print(f"TP={TP:,} | FP={FP:,} | FN={FN:,}")
    if neg_total > 0:
        fp_rate = neg_fp / neg_total
        print(f"False-positive rate on genuine negative tiles: {fp_rate:.5f} "
              f"({int(neg_fp):,} / {neg_total:,} px)")
    else:
        fp_rate = None
        print("No genuine negative tiles in this split -- nothing to report for FP-on-negatives.")

    result = {
        "split": args.split, "threshold": thr, "iou": float(mean_iou), "f1": float(mean_f1),
        "precision": float(precision), "recall": float(recall), "f1_pr": float(f1_pr),
        "fp_rate_on_negatives": fp_rate,
        "tp": int(TP), "fp": int(FP), "fn": int(FN), "ckpt": str(ckpt_path),
    }
    (outdir / f"eval_{args.split}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def parse_args():
    ap = argparse.ArgumentParser(description="U-Net training/eval for pilot road detection (M1.6)")
    ap.add_argument("--mode", choices=["train", "eval"], default="train")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--cpu", action="store_true", help="Force CPU even if CUDA is available")

    ap.add_argument("--batch_size", type=int, default=16)
    ap.add_argument("--num_workers", type=int, default=4)

    ap.add_argument("--base_c", type=int, default=64)

    ap.add_argument("--loss_mode", choices=["tempered", "plain"], default="tempered",
                     help="tempered = 1/sqrt(freq) weighted BCE + Dice (current plan); "
                          "plain = unweighted BCE + Dice (council-recommended parallel baseline)")
    ap.add_argument("--alpha", type=float, default=0.5, help="BCE:Dice balance (alpha*bce + (1-alpha)*dice)")
    ap.add_argument("--dice_smooth", type=float, default=1.0, help="Explicit Dice smoothing epsilon")

    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--min_epochs", type=int, default=20)
    ap.add_argument("--patience", type=int, default=12)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--wd", type=float, default=1e-4)

    ap.add_argument("--lr_schedule", choices=["none", "plateau", "cosine"], default="none",
                     help="none = constant lr (original default); plateau = ReduceLROnPlateau "
                          "on val_iou; cosine = CosineAnnealingLR over --epochs")
    ap.add_argument("--lr_factor", type=float, default=0.5, help="ReduceLROnPlateau lr multiplier")
    ap.add_argument("--lr_patience", type=int, default=5,
                     help="ReduceLROnPlateau epochs without val_iou improvement before dropping lr")

    ap.add_argument("--out_name", type=str, default="unet_pilot_v1",
                     help="Folder name under data/models/road_pretrain/")

    ap.add_argument("--split", choices=["val", "test"], default="test")
    ap.add_argument("--ckpt", type=str, default="best.pth", help="Checkpoint filename or full path")
    ap.add_argument("--threshold", type=float, default=0.5)

    return ap.parse_args()


if __name__ == "__main__":
    args = parse_args()
    if args.mode == "train":
        run_train(args)
    else:
        run_eval(args)
