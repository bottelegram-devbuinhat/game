#!/usr/bin/env python3
"""Enhance soft renders: light denoise, CLAHE on dark images, two-scale unsharp mask.

Usage: python3 Tools/art/enhance_images.py [--ratio 0.6] [--dry-run]
Selects images whose edge variance is below ratio * median and rewrites them in place (webp q95).
Originals remain recoverable through git.
"""
from __future__ import annotations

import argparse
import glob
import statistics
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent


def edge_var(gray: np.ndarray) -> float:
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def enhance(bgr: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    out = cv2.fastNlMeansDenoisingColored(bgr, None, 3, 3, 5, 15)
    if gray.mean() < 70:
        lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        l = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(l)
        out = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)
    f = out.astype(np.float32)
    fine = f - cv2.GaussianBlur(f, (0, 0), 1.2)
    coarse = f - cv2.GaussianBlur(f, (0, 0), 3.0)
    f = f + 1.1 * fine + 0.45 * coarse
    return np.clip(f, 0, 255).astype(np.uint8)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ratio", type=float, default=0.6)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    files = sorted(glob.glob(str(ROOT / "renders" / "buoc_0*" / "*.webp")))
    scores = {}
    for f in files:
        g = cv2.imread(f, cv2.IMREAD_GRAYSCALE)
        scores[f] = edge_var(g)
    med = statistics.median(scores.values())
    soft = [f for f, v in scores.items() if v < args.ratio * med]
    print(f"{len(files)} images, median={med:.1f}, soft(<{args.ratio}*median)={len(soft)}")
    if args.dry_run:
        return 0
    for f in soft:
        bgr = cv2.imread(f, cv2.IMREAD_COLOR)
        res = enhance(bgr)
        cv2.imwrite(f, res, [cv2.IMWRITE_WEBP_QUALITY, 95])
        print(f"  {Path(f).name}: {scores[f]:.1f} -> {edge_var(cv2.cvtColor(res, cv2.COLOR_BGR2GRAY)):.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
