"""Group CODEBRIM images that show the same surface, for leakage-safe splits.

CODEBRIM file names carry no structure ID and image numbers are not shot order (see
CODEBRIM_INSPECTION.md section 7). This module links two images only when local features
agree on a single geometric mapping between them:

1. ORB keypoints on a contrast-equalised grayscale copy (long side ``long_side`` px).
2. Pairs: every pair by default (``top_k=0``). A thumbnail-correlation shortlist (``top_k > 0``)
   is available but missed 54-62 % of true links on a brute-force probe, so it is not the default.
3. Lowe ratio test, then a RANSAC homography. A pair is linked if it has at least
   ``min_inliers`` inliers whose bounding box covers at least ``min_spread`` of both images.
   Calibrated on CODEBRIM (1,017 source images, all 516,636 pairs, 2026-12-19): links of
   40-49 inliers were mostly the same spot on visual check, 30-39 about half, and the largest
   component stops growing quickly from 30 up. A false link only merges groups (worse split
   balance, no leakage); a missed link leaks, so the lower threshold 30 with spread 0.05 is used.
4. Linked images are merged transitively (union-find). Each component is one group.

Output CSV: image, group_id, group_size. ``codebrim_manifest(groups_csv=...)`` uses it as
``structure_id``. Requires ``opencv-python-headless`` (only this module imports cv2).

    python -m models.defect_cnn.codebrim_groups --images <original_dataset/images> \\
        --only-from <manifest_crops_meta.csv> --out <groups.csv>
    # or reuse saved pair results (rows i, j, matches, inliers, spread_i, spread_j over sorted names):
    python -m models.defect_cnn.codebrim_groups --images <...> --only-from <...> --out <groups.csv> \
        --from-pairs <pairs.npy>
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import time
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

LONG_SIDE = 768
N_FEATURES = 1500
MIN_INLIERS = 30
MIN_SPREAD = 0.05
RATIO = 0.8
RANSAC_PX = 6.0


def _gray(path: str, long_side: int) -> np.ndarray:
    with Image.open(path) as im:
        im.draft("L", (long_side, long_side))
        im = im.convert("L")
        s = long_side / max(im.size)
        if s < 1:
            im = im.resize((max(1, round(im.size[0] * s)), max(1, round(im.size[1] * s))), Image.BILINEAR)
        return np.asarray(im)


def thumbnail_vector(gray: np.ndarray) -> np.ndarray:
    t = np.asarray(Image.fromarray(gray).resize((32, 32), Image.BILINEAR), np.float32).ravel()
    t = (t - t.mean()) / (t.std() + 1e-6)
    return t / np.sqrt(len(t))


def extract(paths: Sequence[str], long_side: int = LONG_SIDE, n_features: int = N_FEATURES):
    """Return (thumbnail vectors [n, 1024], keypoints list, descriptors list, image sizes)."""
    import cv2

    orb = cv2.ORB_create(nfeatures=n_features, fastThreshold=10)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    thumbs, kps, descs, sizes = [], [], [], []
    for path in paths:
        g = _gray(path, long_side)
        thumbs.append(thumbnail_vector(g))
        k, d = orb.detectAndCompute(clahe.apply(g), None)
        kps.append(np.array([p.pt for p in k], np.float32) if k else np.zeros((0, 2), np.float32))
        descs.append(d if d is not None else np.zeros((0, 32), np.uint8))
        sizes.append((g.shape[1], g.shape[0]))
    return np.stack(thumbs), kps, descs, sizes


def verify(kp_a, desc_a, size_a, kp_b, desc_b, size_b) -> Dict[str, float]:
    """Ratio-test matches, RANSAC homography inliers, and inlier spread on each image."""
    import cv2

    out = {"matches": 0, "inliers": 0, "spread_a": 0.0, "spread_b": 0.0}
    if len(desc_a) < 10 or len(desc_b) < 10:
        return out
    knn = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(desc_a, desc_b, k=2)
    good = [p[0] for p in knn if len(p) == 2 and p[0].distance < RATIO * p[1].distance]
    out["matches"] = len(good)
    if len(good) < 8:
        return out
    a = kp_a[[m.queryIdx for m in good]]
    b = kp_b[[m.trainIdx for m in good]]
    H, mask = cv2.findHomography(a, b, cv2.RANSAC, RANSAC_PX, maxIters=2000, confidence=0.999)
    if H is None:
        return out
    inl = mask.ravel().astype(bool)
    out["inliers"] = int(inl.sum())
    if inl.sum() >= 3:
        for key, pts, (w, h) in (("spread_a", a[inl], size_a), ("spread_b", b[inl], size_b)):
            out[key] = float(np.ptp(pts[:, 0]) * np.ptp(pts[:, 1]) / (w * h))
    return out


def shortlist(thumbs: np.ndarray, top_k: int) -> List[Tuple[int, int]]:
    c = thumbs @ thumbs.T
    np.fill_diagonal(c, -np.inf)
    top = np.argsort(-c, axis=1)[:, :top_k]
    return sorted({(min(i, int(j)), max(i, int(j))) for i in range(len(thumbs)) for j in top[i]})


def is_link(result: Dict[str, float], min_inliers: int, min_spread: float) -> bool:
    return (result["inliers"] >= min_inliers
            and min(result["spread_a"], result["spread_b"]) >= min_spread)


def connected_groups(names: Sequence[str], links: Iterable[Tuple[int, int]], prefix: str = "CODEBRIM-g") -> Dict[str, str]:
    """Union-find over links. Group IDs are numbered by each group's first image name."""
    parent = list(range(len(names)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in links:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    roots = sorted({find(i) for i in range(len(names))}, key=lambda r: names[r])
    number = {r: k for k, r in enumerate(roots)}
    return {names[i]: f"{prefix}{number[find(i)]:05d}" for i in range(len(names))}


def write_groups(path: str, groups: Dict[str, str]) -> None:
    sizes: Dict[str, int] = {}
    for g in groups.values():
        sizes[g] = sizes.get(g, 0) + 1
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["image", "group_id", "group_size"])
        for name in sorted(groups):
            writer.writerow([name, groups[name], sizes[groups[name]]])


def read_groups(path: str) -> Dict[str, str]:
    with open(path, newline="", encoding="utf-8") as handle:
        return {row["image"]: row["group_id"] for row in csv.DictReader(handle)}


# ---- batch run (multiprocessing; workers hold the features) ----

_W: Dict = {}


def _init(kps, descs, sizes):
    import cv2

    cv2.setNumThreads(1)
    _W.update(kps=kps, descs=descs, sizes=sizes)


def _job(pair):
    i, j = pair
    r = verify(_W["kps"][i], _W["descs"][i], _W["sizes"][i], _W["kps"][j], _W["descs"][j], _W["sizes"][j])
    return i, j, r


def results_from_pairs(path: str, n_names: int) -> List[Tuple[int, int, Dict[str, float]]]:
    """Load saved verification rows (i, j, matches, inliers, spread_i, spread_j)."""
    arr = np.load(path)
    if arr.ndim != 2 or arr.shape[1] != 6:
        raise ValueError(f"{path}: expected rows of 6 values, got shape {arr.shape}")
    if len(arr) and int(arr[:, :2].max()) >= n_names:
        raise ValueError(f"{path}: pair index exceeds the {n_names} images given; names must match the saved run")
    return [(int(i), int(j), {"matches": int(m), "inliers": int(k), "spread_a": float(a), "spread_b": float(b)})
            for i, j, m, k, a, b in arr]


def run(images_dir: str, names: Sequence[str], out_csv: str, top_k: int = 0, min_inliers: int = MIN_INLIERS,
        min_spread: float = MIN_SPREAD, workers: int = 4, extra_pairs: Optional[Sequence[Tuple[int, int]]] = None,
        from_pairs: Optional[str] = None) -> dict:
    import multiprocessing as mp

    t0 = time.time()
    t_feat = 0.0
    if from_pairs:
        results = results_from_pairs(from_pairs, len(names))
        pairs = [(i, j) for i, j, _ in results]
    else:
        thumbs, kps, descs, sizes = extract([os.path.join(images_dir, n) for n in names])
        t_feat = time.time() - t0
        n = len(names)
        pairs = shortlist(thumbs, top_k) if top_k > 0 else [(i, j) for i in range(n) for j in range(i + 1, n)]
        if extra_pairs:
            pairs = sorted(set(pairs) | {(min(a, b), max(a, b)) for a, b in extra_pairs})
        if workers > 1:
            with mp.Pool(workers, initializer=_init, initargs=(kps, descs, sizes)) as pool:
                results = list(pool.imap_unordered(_job, pairs, chunksize=256))
        else:
            _init(kps, descs, sizes)
            results = [_job(p) for p in pairs]
    links = [(i, j) for i, j, r in results if is_link(r, min_inliers, min_spread)]
    groups = connected_groups(list(names), links)
    write_groups(out_csv, groups)
    sizes_hist: Dict[str, int] = {}
    for g in groups.values():
        sizes_hist[g] = sizes_hist.get(g, 0) + 1
    report = {
        "images": len(names),
        "pairs_checked": len(pairs),
        "links": len(links),
        "groups": len(set(groups.values())),
        "largest_group": max(sizes_hist.values()) if sizes_hist else 0,
        "singletons": sum(1 for v in sizes_hist.values() if v == 1),
        "params": {"top_k": top_k, "all_pairs": top_k <= 0, "from_pairs": from_pairs, "min_inliers": min_inliers, "min_spread": min_spread,
                   "long_side": LONG_SIDE, "n_features": N_FEATURES, "ratio": RATIO, "ransac_px": RANSAC_PX},
        "seconds": {"features": round(t_feat, 1), "total": round(time.time() - t0, 1)},
        "groups_csv": os.path.abspath(out_csv),
    }
    with open(os.path.splitext(out_csv)[0] + "_report.json", "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    return report


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m models.defect_cnn.codebrim_groups")
    parser.add_argument("--images", required=True, help="folder with the CODEBRIM images")
    parser.add_argument("--only-from", default=None, help="crops_meta CSV: group only its source images")
    parser.add_argument("--out", required=True, help="groups CSV to write")
    parser.add_argument("--top-k", type=int, default=0, help="0 = every pair (default); >0 = thumbnail shortlist")
    parser.add_argument("--min-inliers", type=int, default=MIN_INLIERS)
    parser.add_argument("--min-spread", type=float, default=MIN_SPREAD)
    parser.add_argument("--from-pairs", default=None, help="saved verification rows (.npy) instead of matching")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    args = parser.parse_args(argv)
    if args.only_from:
        with open(args.only_from, newline="", encoding="utf-8") as handle:
            names = sorted({row["source_image"] for row in csv.DictReader(handle)})
    else:
        names = sorted(f for f in os.listdir(args.images) if f.lower().endswith(".jpg"))
    report = run(args.images, names, args.out, args.top_k, args.min_inliers, args.min_spread, args.workers,
                 from_pairs=args.from_pairs)
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
