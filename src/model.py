"""
U-Net architecture + loss/metric functions for binary road segmentation.

Adapted from the thesis repo's src/model.py (M1.0 audit row 10: the
architecture is reusable near-as-is now that the model reverted to binary,
2026-09-01 -- in_channels=8, out_channels=1, same shape as the thesis's own
binary building-detection setup; the multi-class "Adapt" verdict M1.0
recorded no longer applies).

The loss extends the thesis's plain 50/50 bce_dice_loss with the scheme
decided in docs/phase-1/m1.6-class-imbalance-question.md and confirmed by
/council on 2026-09-01 (tempered 1/sqrt(frequency) weighted BCE + Dice),
plus two safeguards the council flagged and nobody disputed:
  - an explicit Dice smoothing epsilon (needed for the 72/581 genuine
    background-only pilot tiles, where Dice would otherwise be
    undefined/unstable -- not an edge case at >10% of the dataset), and
  - a BCE:Dice balance weight (alpha) that gets logged by the caller via
    run_config.json instead of being an unrecorded inherited constant.
"""
import random
from pathlib import Path

import numpy as np
import rasterio
import torch
import torch.nn as nn
import torch.nn.functional as F


def set_seed(s=42):
    random.seed(s)
    np.random.seed(s)
    torch.manual_seed(s)
    torch.cuda.manual_seed_all(s)


class DoubleConv(nn.Module):
    def __init__(self, in_c, out_c):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(in_c, out_c, 3, padding=1), nn.BatchNorm2d(out_c), nn.ReLU(inplace=True),
            nn.Conv2d(out_c, out_c, 3, padding=1), nn.BatchNorm2d(out_c), nn.ReLU(inplace=True)
        )

    def forward(self, x):
        return self.net(x)


class UNet(nn.Module):
    """4-level encoder-decoder U-Net for binary segmentation.

    Input:  (B, in_channels, H, W)
    Output: (B, 1, H, W) -- raw logits, apply sigmoid for probabilities.
    """
    def __init__(self, in_channels=8, base_c=64):
        super().__init__()
        self.d1 = DoubleConv(in_channels, base_c)
        self.p1 = nn.MaxPool2d(2)
        self.d2 = DoubleConv(base_c, base_c * 2)
        self.p2 = nn.MaxPool2d(2)
        self.d3 = DoubleConv(base_c * 2, base_c * 4)
        self.p3 = nn.MaxPool2d(2)
        self.d4 = DoubleConv(base_c * 4, base_c * 8)
        self.p4 = nn.MaxPool2d(2)

        self.b = DoubleConv(base_c * 8, base_c * 16)

        self.u4 = nn.ConvTranspose2d(base_c * 16, base_c * 8, 2, stride=2)
        self.c4 = DoubleConv(base_c * 16, base_c * 8)
        self.u3 = nn.ConvTranspose2d(base_c * 8, base_c * 4, 2, stride=2)
        self.c3 = DoubleConv(base_c * 8, base_c * 4)
        self.u2 = nn.ConvTranspose2d(base_c * 4, base_c * 2, 2, stride=2)
        self.c2 = DoubleConv(base_c * 4, base_c * 2)
        self.u1 = nn.ConvTranspose2d(base_c * 2, base_c, 2, stride=2)
        self.c1 = DoubleConv(base_c * 2, base_c)

        self.out = nn.Conv2d(base_c, 1, 1)

    def forward(self, x):
        d1 = self.d1(x);  p1 = self.p1(d1)
        d2 = self.d2(p1); p2 = self.p2(d2)
        d3 = self.d3(p2); p3 = self.p3(d3)
        d4 = self.d4(p3); p4 = self.p4(d4)
        b  = self.b(p4)
        u4 = self.u4(b);  c4 = self.c4(torch.cat([u4, d4], dim=1))
        u3 = self.u3(c4); c3 = self.c3(torch.cat([u3, d3], dim=1))
        u2 = self.u2(c3); c2 = self.c2(torch.cat([u2, d2], dim=1))
        u1 = self.u1(c2); c1 = self.c1(torch.cat([u1, d1], dim=1))
        return self.out(c1)


def road_pos_weight(train_ids, msk_dir, road_value=1):
    """BCE pos_weight = sqrt(background_pixels / road_pixels), the tempered
    (1/sqrt-frequency) scheme from m1.6-class-imbalance-question.md --
    computed empirically over the given training tile IDs rather than
    hardcoded (the ~5.7 figure documented there came from the full
    581-tile dataset; this recomputes it on whichever split is passed in,
    which is the authoritative source for an actual training run).
    """
    road_px = 0
    total_px = 0
    for tid in train_ids:
        with rasterio.open(Path(msk_dir) / f"{tid}_mask.tif") as src:
            m = src.read(1)
        road_px += int((m == road_value).sum())
        total_px += m.size
    if road_px == 0:
        raise ValueError("No road pixels found in training split -- cannot compute pos_weight.")
    bg_px = total_px - road_px
    return float(np.sqrt(bg_px / road_px))


def bce_dice_loss(logits, targets, pos_weight=None, dice_smooth=1.0, alpha=0.5):
    """Weighted BCE + Dice loss for binary segmentation.

    logits:  (B, 1, H, W) -- raw model output
    targets: (B, 1, H, W) -- float in {0, 1}
    pos_weight: scalar, BCE weight on the positive (road) class. None means
        plain unweighted BCE -- the council-recommended parallel baseline
        (see m1.6-class-imbalance-question.md, "Concrete plan", point 4).
    dice_smooth: explicit epsilon in the Dice term.
    alpha: BCE:Dice balance (alpha * bce + (1 - alpha) * dice).

    Returns (loss, bce, dice) so the training loop can log the BCE and
    Dice components separately (council recommendation, to diagnose which
    term dominates the gradient).
    """
    pw = None
    if pos_weight is not None:
        pw = torch.as_tensor(pos_weight, dtype=logits.dtype, device=logits.device)
    bce = F.binary_cross_entropy_with_logits(logits, targets, pos_weight=pw)

    probs = torch.sigmoid(logits)
    num = 2.0 * (probs * targets).sum(dim=(2, 3)) + dice_smooth
    den = probs.pow(2).sum(dim=(2, 3)) + targets.pow(2).sum(dim=(2, 3)) + dice_smooth
    dice = (1.0 - (num / den)).mean()

    loss = alpha * bce + (1.0 - alpha) * dice
    return loss, bce.detach(), dice.detach()


@torch.no_grad()
def iou_f1_from_logits(logits, targets, thr=0.5, eps=1e-7):
    """Mean-per-image IoU, F1, precision, recall from raw logits."""
    probs = torch.sigmoid(logits)
    preds = (probs >= thr).float()
    inter = (preds * targets).sum(dim=(2, 3))
    union = (preds + targets - preds * targets).sum(dim=(2, 3))
    iou = (inter + eps) / (union + eps)
    tp = inter
    fp = (preds * (1 - targets)).sum(dim=(2, 3))
    fn = ((1 - preds) * targets).sum(dim=(2, 3))
    precision = (tp + eps) / (tp + fp + eps)
    recall = (tp + eps) / (tp + fn + eps)
    f1 = (2 * tp + eps) / (2 * tp + fp + fn + eps)
    return iou.mean().item(), f1.mean().item(), precision.mean().item(), recall.mean().item()


@torch.no_grad()
def false_positive_rate_on_negatives(logits, targets, thr=0.5):
    """Pixel-level false positives/total, restricted to images in the
    batch whose target mask is all-zero (genuine negative tiles) -- lets
    the caller accumulate (fp, total) across batches and divide once at
    the end. Returns (0, 0) if the batch has no negative tiles.
    """
    is_negative = targets.sum(dim=(1, 2, 3)) == 0
    if not is_negative.any():
        return 0, 0
    probs = torch.sigmoid(logits[is_negative])
    preds = (probs >= thr).float()
    return preds.sum().item(), preds.numel()
