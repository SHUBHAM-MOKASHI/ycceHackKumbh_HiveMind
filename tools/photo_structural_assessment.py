"""Photo -> damage zones -> image-shaped frame model -> physics stability, for one or more photos.

    D:/venvs/subsurface/Scripts/python.exe -m tools.photo_structural_assessment <out_dir> <image> [<image> ...]
        [--floors N] [--bays N]

Standalone: does not call or change the running server. Physics runs in the PyBullet env through
part_b.physics.client (a subprocess), exactly as the server does.

Pipeline per image (every step is labelled in the output):
  1. ZONES (CNN, VISIBLE OBSERVATION): the CODEBRIM defect CNN is slid over the photo (128 px tiles,
     stride 64). Per cell: RED = spalling or exposed reinforcement above its tuned threshold;
     AMBER = crack or corrosion above threshold, or a severe class inside its uncertain band;
     GREEN = no class flagged; GREY = flat region (sky, plain panels) not assessed.
     The CNN was trained on close-up concrete crops, so on whole-building photos this is indicative.
  2. FRAME (ASSUMPTION): floors and bays are estimated from the photo's horizontal / vertical edge
     periodicity (or given with --floors / --bays). A rigid block frame is built with that layout
     (bay 5 m, storey 3 m, depth 4 m). Each column / slab is mapped to its strip of the photo.
     A member whose strip is mostly RED is assumed LOST (removed); mostly AMBER = DAMAGED (kept).
  3. STABILITY (SIMULATION-DERIVED): the frame without the lost members is released under gravity in
     PyBullet. Members that move > 5 cm = UNSTABLE (RED), 1-5 cm = MARGINAL (AMBER), else STABLE
     (GREEN). Then each remaining ground-floor column is removed in turn (keystone test).
None of this is a structural safety assessment; it needs an engineer's review.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from models.defect_cnn.evaluate import load_checkpoint, sigmoid
from part_b.physics import client as phys
from part_b.scenes.common import make_block

ROOT = Path(__file__).resolve().parents[1]
CKPT = ROOT / "models/defect_cnn/checkpoints/best.pt"
THR = json.loads((ROOT / "models/defect_cnn/checkpoints/thresholds.json").read_text())
TILE, STRIDE, MAX_SIDE = 128, 64, 1024
USE_PHYSICS = False  # --physics: rigid-block PyBullet release instead of the load-path check
BAY, STOREY, DEPTH, COL_W, SLAB_T = 5.0, 3.0, 4.0, 0.45, 0.35
COLORS = {"RED": (220, 38, 38), "AMBER": (245, 158, 11), "GREEN": (22, 163, 74), "GREY": (100, 116, 139)}
I = [0.0, 0.0, 0.0, 1.0]


def font(size, bold=False):
    for f in (("segoeuib.ttf" if bold else "segoeui.ttf"), "arial.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


# ---------------------------------------------------------------- 1. zones
def zone_map(img: Image.Image, model, meta):
    w, h = img.size
    gray = np.asarray(img.convert("L"), dtype=np.float32)
    xs = list(range(0, max(1, w - TILE) + 1, STRIDE)); ys = list(range(0, max(1, h - TILE) + 1, STRIDE))
    if xs[-1] + TILE < w: xs.append(w - TILE)
    if ys[-1] + TILE < h: ys.append(h - TILE)
    boxes = [(x, y) for y in ys for x in xs]
    mean = torch.tensor(meta["mean"]).view(1, 3, 1, 1); std = torch.tensor(meta["std"]).view(1, 3, 1, 1)
    arr = np.asarray(img, dtype=np.float32) / 255.0
    batch = torch.from_numpy(np.stack([arr[y:y + TILE, x:x + TILE] for x, y in boxes])).permute(0, 3, 1, 2)
    with torch.no_grad():
        probs = sigmoid(model((batch - mean) / std).numpy())
    classes = meta["classes"]
    # average tile probabilities onto a STRIDE-sized cell grid
    nx, ny = math.ceil(w / STRIDE), math.ceil(h / STRIDE)
    acc = np.zeros((ny, nx, len(classes))); cnt = np.zeros((ny, nx, 1))
    for (x, y), p in zip(boxes, probs):
        acc[y // STRIDE:(y + TILE) // STRIDE, x // STRIDE:(x + TILE) // STRIDE] += p
        cnt[y // STRIDE:(y + TILE) // STRIDE, x // STRIDE:(x + TILE) // STRIDE] += 1
    cellp = acc / np.maximum(cnt, 1)
    t = THR["thresholds"]; band = THR.get("uncertain_bands", {})
    zones = np.empty((ny, nx), dtype=object); reasons = {}
    for j in range(ny):
        for i in range(nx):
            tex = gray[j * STRIDE:(j + 1) * STRIDE, i * STRIDE:(i + 1) * STRIDE]
            if tex.size == 0 or tex.std() < 9.0:
                zones[j, i] = "GREY"; continue
            p = dict(zip(classes, cellp[j, i]))
            if p["exposed_reinforcement"] >= t["exposed_reinforcement"] or p["spalling"] >= t["spalling"]:
                zones[j, i] = "RED"
            elif (p["crack"] >= t["crack"] or p["corrosion"] >= t["corrosion"]
                  or p["spalling"] >= band.get("spalling", [t["spalling"]])[0]
                  or p["exposed_reinforcement"] >= band.get("exposed_reinforcement", [t["exposed_reinforcement"]])[0]):
                zones[j, i] = "AMBER"
            else:
                zones[j, i] = "GREEN"
            reasons[(j, i)] = max(classes, key=lambda c: p[c] / t[c])
    return zones, cellp, classes


def overlay(img, zones):
    w, h = img.size
    ny, nx = zones.shape
    small = Image.new("RGBA", (nx, ny))
    for j in range(ny):
        for i in range(nx):
            c = COLORS[zones[j, i]]
            small.putpixel((i, j), (*c, 40 if zones[j, i] == "GREY" else 130))
    big = small.resize((nx * STRIDE, ny * STRIDE), Image.BILINEAR).crop((0, 0, w, h)).filter(ImageFilter.GaussianBlur(10))
    return Image.alpha_composite(img.convert("RGBA"), big)


# ---------------------------------------------------------------- 2. frame from the image
def periodicity(profile: np.ndarray, lo: int, hi: int):
    x = profile - profile.mean()
    ac = np.correlate(x, x, "full")[len(x) - 1:]
    if ac[0] <= 0: return None
    ac = ac / ac[0]
    best, lag = 0.15, None
    for k in range(lo, min(hi, len(ac) - 1)):
        if ac[k] > ac[k - 1] and ac[k] >= ac[k + 1] and ac[k] > best:
            best, lag = ac[k], k
    return lag


def building_box(zones):
    m = zones != "GREY"
    rows = np.where(m.mean(1) >= 0.3)[0]; cols = np.where(m.mean(0) >= 0.3)[0]
    if len(rows) < 2 or len(cols) < 2:
        return 0, 0, zones.shape[1] * STRIDE, zones.shape[0] * STRIDE
    return cols[0] * STRIDE, rows[0] * STRIDE, (cols[-1] + 1) * STRIDE, (rows[-1] + 1) * STRIDE


def estimate_grid(img, box, floors=None, bays=None):
    x0, y0, x1, y1 = box
    g = np.asarray(img.convert("L"), dtype=np.float32)[y0:y1, x0:x1]
    note = {}
    if floors is None:
        prof = np.abs(np.diff(g, axis=0)).mean(1)
        lag = periodicity(np.convolve(prof, np.ones(5) / 5, "same"), max(8, (y1 - y0) // 14), (y1 - y0) // 2)
        floors = int(np.clip(round((y1 - y0) / lag), 3, 8)) if lag else 4
        note["floors"] = f"edge periodicity {lag} px" if lag else "no periodicity found; default 4"
    else:
        note["floors"] = "given"
    if bays is None:
        prof = np.abs(np.diff(g, axis=1)).mean(0)
        lag = periodicity(np.convolve(prof, np.ones(5) / 5, "same"), max(8, (x1 - x0) // 14), (x1 - x0) // 2)
        bays = int(np.clip(round((x1 - x0) / lag), 2, 6)) if lag else 4
        note["bays"] = f"edge periodicity {lag} px" if lag else "no periodicity found; default 4"
    else:
        note["bays"] = "given"
    return floors, bays, note


def member_regions(box, floors, bays):
    """Image strip of each member. Floor f=0 is the ground storey (bottom of the photo box)."""
    x0, y0, x1, y1 = box
    bw, fh = (x1 - x0) / bays, (y1 - y0) / floors
    yb = lambda f: y1 - f * fh  # image y of floor line f (0 = ground)
    regs = {}
    for f in range(floors):
        for i in range(bays + 1):
            cx = x0 + i * bw
            regs[f"C{f}_{i}"] = (cx - bw / 6, yb(f + 1), cx + bw / 6, yb(f))
        for j in range(bays):
            regs[f"S{f}_{j}"] = (x0 + j * bw, yb(f + 1) - fh / 6, x0 + (j + 1) * bw, yb(f + 1) + fh / 6)
    return regs


def member_state(zones, reg):
    x0, y0, x1, y1 = reg
    i0, i1 = int(max(0, x0) // STRIDE), int(math.ceil(x1 / STRIDE)); j0, j1 = int(max(0, y0) // STRIDE), int(math.ceil(y1 / STRIDE))
    cells = zones[j0:j1, i0:i1].ravel()
    if cells.size == 0: return "UNKNOWN", {}
    frac = {z: float(np.mean(cells == z)) for z in COLORS}
    if frac["GREY"] > 0.5: return "UNKNOWN", frac
    seen = 1 - frac["GREY"]
    if frac["RED"] / seen >= 0.5: return "LOST", frac
    if (frac["RED"] + frac["AMBER"]) / seen >= 0.4: return "DAMAGED", frac
    return "INTACT", frac


def frame_scene(name, floors, bays, states):
    blocks, H = [], STOREY
    for f in range(floors):
        zb = f * H
        for i in range(bays + 1):
            bid = f"C{f}_{i}"
            if states[bid] != "LOST":
                blocks.append(make_block(bid, "column", [COL_W, DEPTH, H - SLAB_T], [i * BAY, 0, zb + (H - SLAB_T) / 2], I, False))
        for j in range(bays):
            bid = f"S{f}_{j}"
            if states[bid] != "LOST":
                blocks.append(make_block(bid, "slab", [BAY, DEPTH, SLAB_T], [j * BAY + BAY / 2, 0, zb + H - SLAB_T / 2], I, False))
    span = bays * BAY
    return {"schema_version": 1, "scene_id": f"photo-{name}-{floors}x{bays}", "units": "m", "frame": "z_up",
            "collapse_type": "photo_frame", "bounds": {"min": [-30, -30, 0], "max": [span + 30, 30, floors * H + 10]},
            "blocks": blocks, "contacts": [], "settle": {"status": "NOT_RUN"}, "observation": {"method": "none", "scan_origins": []},
            "sensors": []}


def load_path(states, floors, bays):
    """Conservative progressive-collapse check on the frame (no bridging over a lost column).

    Column (f, i) stands if it is not lost and the column below stands (f = 0 stands on the ground).
    Slab (f, j) stands if it is not lost and both columns of storey f under its ends stand.
    Standing members next to a failed member, or marked DAMAGED, are MARGINAL (load redistributed).
    """
    up = {}
    for f in range(floors):
        for i in range(bays + 1):
            b = f"C{f}_{i}"
            up[b] = states[b] != "LOST" and (f == 0 or up[f"C{f-1}_{i}"])
        for j in range(bays):
            b = f"S{f}_{j}"
            up[b] = states[b] != "LOST" and up[f"C{f}_{j}"] and up[f"C{f}_{j+1}"]
    def nbrs(b):
        f, k = map(int, b[1:].split("_"))
        if b[0] == "C":
            return [f"S{f}_{k-1}", f"S{f}_{k}", f"S{f-1}_{k-1}", f"S{f-1}_{k}", f"C{f+1}_{k}", f"C{f-1}_{k}"]
        return [f"C{f}_{k}", f"C{f}_{k+1}", f"S{f}_{k-1}", f"S{f}_{k+1}"]
    out = {}
    for b, ok in up.items():
        if states[b] == "LOST":
            continue
        if not ok:
            out[b] = {"label": "UNSTABLE", "why": "support path to the ground is broken"}
        elif states[b] == "DAMAGED" or any(n in up and not up[n] for n in nbrs(b)):
            out[b] = {"label": "MARGINAL", "why": "damaged, or carries load from a failed neighbour"}
        else:
            out[b] = {"label": "STABLE", "why": "continuous support path to the ground"}
    return out


def criticality(states, floors, bays):
    """Members that lose support if one more standing ground-floor column is lost."""
    base = sum(1 for v in load_path(states, floors, bays).values() if v["label"] == "UNSTABLE")
    res = {}
    for i in range(bays + 1):
        b = f"C0_{i}"
        if states[b] == "LOST":
            continue
        st = dict(states); st[b] = "LOST"
        extra = sum(1 for v in load_path(st, floors, bays).values() if v["label"] == "UNSTABLE") - base
        res[b] = extra
    return res


# ---------------------------------------------------------------- 3. drawing
def draw_frame(states, stab, floors, bays, title, size=(620, 520), ks=None):
    im = Image.new("RGB", size, (11, 18, 32)); d = ImageDraw.Draw(im)
    d.text((16, 12), title, fill=(226, 232, 240), font=font(18, True))
    m, top = 40, 60
    sx = (size[0] - 2 * m) / (bays * BAY); sz = (size[1] - top - 70) / (floors * STOREY); s = min(sx, sz)
    ox = (size[0] - bays * BAY * s) / 2; gy = size[1] - 60
    d.rectangle([0, gy, size[0], size[1]], fill=(42, 34, 25))
    P = lambda x, z: (ox + x * s, gy - z * s)
    def col_of(bid):
        if states[bid] == "LOST": return None
        lab = stab.get(bid, {}).get("label")
        return COLORS.get({"UNSTABLE": "RED", "MARGINAL": "AMBER", "STABLE": "GREEN"}.get(lab, "GREY"))
    for f in range(floors):
        for i in range(bays + 1):
            bid = f"C{f}_{i}"; a = P(i * BAY - COL_W / 2, f * STOREY); b = P(i * BAY + COL_W / 2, (f + 1) * STOREY - SLAB_T)
            c = col_of(bid); box = [a[0], b[1], b[0], a[1]]
            if c is None: d.rectangle(box, outline=(248, 113, 113), width=1); d.line([box[0], box[1], box[2], box[3]], fill=(248, 113, 113))
            else: d.rectangle(box, fill=c, outline=(15, 23, 42))
            if ks and bid in ks and ks[bid] == "KEYSTONE": d.rectangle([box[0] - 3, box[1] - 3, box[2] + 3, box[3] + 3], outline=(255, 255, 255), width=2)
        for j in range(bays):
            bid = f"S{f}_{j}"; a = P(j * BAY, (f + 1) * STOREY - SLAB_T); b = P((j + 1) * BAY, (f + 1) * STOREY)
            c = col_of(bid); box = [a[0], b[1], b[0], a[1]]
            if c is None: d.rectangle(box, outline=(248, 113, 113), width=1)
            else: d.rectangle(box, fill=c, outline=(15, 23, 42))
    lx = 16
    for lab, c in (("STABLE", "GREEN"), ("MARGINAL" if not USE_PHYSICS else "MARGINAL 1-5 cm", "AMBER"), ("UNSTABLE" if not USE_PHYSICS else "UNSTABLE >5 cm", "RED"), ("LOST (red outline)", None)):
        if c: d.rectangle([lx, size[1] - 34, lx + 14, size[1] - 20], fill=COLORS[c])
        else: d.rectangle([lx, size[1] - 34, lx + 14, size[1] - 20], outline=(248, 113, 113))
        d.text((lx + 20, size[1] - 37), lab, fill=(226, 232, 240), font=font(13)); lx += 150
    return im


def legend_bar(w, text_lines):
    im = Image.new("RGB", (w, 30 + 22 * len(text_lines)), (11, 18, 32)); d = ImageDraw.Draw(im)
    for k, t in enumerate(text_lines):
        d.text((14, 10 + 22 * k), t, fill=(203, 213, 225) if k else (251, 191, 36), font=font(15, k == 0))
    return im


# ---------------------------------------------------------------- main
def observer_overlay(img, regs, states):
    over = Image.new("RGBA", img.size, (0, 0, 0, 0)); d = ImageDraw.Draw(over)
    for bid, r in regs.items():
        c = {"LOST": COLORS["RED"], "DAMAGED": COLORS["AMBER"], "INTACT": COLORS["GREEN"]}.get(states[bid], COLORS["GREY"])
        d.rectangle(r, fill=(*c, 120 if states[bid] != "INTACT" else 70), outline=(*c, 255), width=2)
    return Image.alpha_composite(img.convert("RGBA"), over)


def assess(path: Path, out: Path, model, meta, floors=None, bays=None, ann=None):
    t0 = time.time()
    name = path.stem.replace(" ", "_")
    img = Image.open(path).convert("RGB")
    if max(img.size) > MAX_SIDE:
        k = MAX_SIDE / max(img.size); img = img.resize((round(img.size[0] * k), round(img.size[1] * k)), Image.LANCZOS)
    zones, cellp, classes = zone_map(img, model, meta)
    assessed = zones[zones != "GREY"]
    zfrac = {z: round(float(np.mean(assessed == z)), 3) if assessed.size else 0.0 for z in ("RED", "AMBER", "GREEN")}
    if ann:  # observer-marked damage (the CNN cannot localise damage on whole-building photos)
        W0, H0 = img.size; fx = ann["box"]
        box = (fx[0] * W0, fx[1] * H0, fx[2] * W0, fx[3] * H0)
        floors, bays = ann["floors"], ann["bays"]; gnote = {"floors": "observer", "bays": "observer"}
        regs = member_regions(box, floors, bays)
        states = {b: ("LOST" if b in ann.get("lost", []) else "DAMAGED" if b in ann.get("damaged", []) else "INTACT") for b in regs}
        fracs = {}
    else:
        box = building_box(zones)
        floors, bays, gnote = estimate_grid(img, box, floors, bays)
        regs = member_regions(box, floors, bays)
        states, fracs = {}, {}
        for bid, r in regs.items():
            states[bid], fracs[bid] = member_state(zones, r)

    scene = frame_scene(name, floors, bays, states)
    stab, ks, phys_note, crit = {}, {}, None, {}
    if not USE_PHYSICS:
        stab = load_path(states, floors, bays)
        crit = criticality(states, floors, bays)
        settle_status = "LOAD-PATH CHECK (no bridging)"
        ks = {b: ("KEYSTONE" if n >= floors else "CRITICAL" if n > 0 else "LOW") for b, n in crit.items()}
    else:
        scene = frame_scene(name, floors, bays, states)
        stab, ks, phys_note = {}, {}, None
        try:
            res = phys.run_job({"op": "settle", "scene": scene, "params": {"max_s": 6.0}}, timeout_s=400)
            settled = {b["id"]: b for b in res["blocks"]}
            for b in scene["blocks"]:
                s = settled.get(b["id"])
                dmv = float(np.linalg.norm(np.array(s["pos"]) - np.array(b["pos"]))) if s else 99.0
                stab[b["id"]] = {"displacement_m": round(dmv, 3), "label": "UNSTABLE" if dmv > 0.05 else "MARGINAL" if dmv > 0.01 else "STABLE"}
            settle_status = res.get("settle", {}).get("status")
            # keystone test on standing ground-floor columns of the released structure
            cands = [f"C0_{i}" for i in range(bays + 1) if states[f"C0_{i}"] != "LOST" and stab.get(f"C0_{i}", {}).get("label") == "STABLE"]
            if cands:
                kr = phys.run_job({"op": "keystones", "scene": res, "candidates": cands, "params": {"max_s": 6.0}}, timeout_s=900)
                ks = {r["removed_block_id"]: r["label"] for r in kr["blocks"]}
        except phys.PhysicsUnavailable as exc:
            phys_note = f"physics not run: {exc}"; settle_status = "NOT_RUN"

    counts = {lab: sum(1 for v in stab.values() if v["label"] == lab) for lab in ("STABLE", "MARGINAL", "UNSTABLE")}
    lost = sorted(b for b, s in states.items() if s == "LOST")
    n_members = len(states)
    verdict = ("COLLAPSE PROPAGATES in the model" if counts["UNSTABLE"] > 0 else
               "STANDS in the model (with lost members removed)")

    # ---- images
    ov = observer_overlay(img, regs, states) if ann else overlay(img, zones); d = ImageDraw.Draw(ov)
    x0, y0, x1, y1 = box; d.rectangle(box, outline=(103, 232, 249), width=2)
    for bid, r in regs.items():
        st = states[bid]
        if st == "LOST": d.rectangle(r, outline=(255, 255, 255), width=2)
    zones_img = ov.convert("RGB")
    zones_img.save(out / f"{name}_zones.png")
    lab_img = img.copy().convert("RGBA"); d2 = ImageDraw.Draw(lab_img)
    for bid, r in regs.items():
        st = states[bid]; lab = stab.get(bid, {}).get("label")
        c = {"UNSTABLE": COLORS["RED"], "MARGINAL": COLORS["AMBER"], "STABLE": COLORS["GREEN"]}.get(lab, COLORS["GREY"])
        if st == "LOST": c = (255, 255, 255)
        d2.rectangle(r, outline=c, width=3)
    frame_img = draw_frame(states, stab, floors, bays, f"Frame model {floors} floors x {bays} bays · " + ("after gravity (PyBullet)" if USE_PHYSICS else "load-path stability"), ks=ks)
    W = 1240
    bx0, by0, bx1, by1 = box; mx, my = 0.08 * (bx1 - bx0), 0.08 * (by1 - by0)
    crop = (max(0, int(bx0 - mx)), max(0, int(by0 - my)), min(img.size[0], int(bx1 + mx)), min(img.size[1], int(by1 + my)))
    zi = zones_img.crop(crop); zi.thumbnail((615, 500)); li = lab_img.convert("RGB").crop(crop); li.thumbnail((615, 500))
    head = legend_bar(W, [f"{path.name}  ·  {verdict}",
                          "Damage zones marked by an observer on the photo: RED = member destroyed, AMBER = damaged, GREEN = intact" if ann else
                          f"Visible-damage zones (CNN, indicative): RED {zfrac['RED']:.0%} · AMBER {zfrac['AMBER']:.0%} · GREEN {zfrac['GREEN']:.0%} of assessed area; grey = not assessed",
                          *([f"Observer note: {ann['source']}"] if ann and ann.get('source') else []),
                          f"Members: {n_members}, marked or assumed LOST: {len(lost)} · result: {counts['STABLE']} stable, {counts['MARGINAL']} marginal, {counts['UNSTABLE']} unstable"
                          + (f" · keystone columns: {sum(1 for v in ks.values() if v == 'KEYSTONE')}/{len(ks)}" if ks else ""),
                          ("Not a safety assessment: idealised rigid frame with the photo's layout; observer marks; engineer review required." if ann else
                           "Not a safety assessment: CNN out of distribution on building photos; frame layout and LOST rule are assumptions; engineer review required.")])
    sheet = Image.new("RGB", (W, head.size[1] + 530 * 2), (5, 8, 15))
    sheet.paste(head, (0, 0))
    y = head.size[1] + 5
    sheet.paste(zi, (0, y)); sheet.paste(li, (620, y))
    lbl = ImageDraw.Draw(sheet)
    lbl.rectangle([0, y, zi.size[0], y + 26], fill=(5, 8, 15)); lbl.rectangle([620, y, 620 + li.size[0], y + 26], fill=(5, 8, 15))
    lbl.text((8, y + 4), "1  Damage zones on the photo" + (" (observer)" if ann else " (CNN)"), fill=(255, 255, 255), font=font(16, True))
    lbl.text((628, y + 4), "2  Members mapped to the photo (colour = stability)", fill=(255, 255, 255), font=font(16, True))
    sheet.paste(frame_img, (0, y + 530));
    # member table
    tb = Image.new("RGB", (620, 520), (11, 18, 32)); dt = ImageDraw.Draw(tb)
    dt.text((16, 12), "3  Result", fill=(226, 232, 240), font=font(18, True))
    lines = [f"Floors x bays: {floors} x {bays}  ({gnote['floors']}; {gnote['bays']})",
             f"Settle status: {settle_status}",
             f"Members LOST (removed): {', '.join(lost) if lost else 'none'}"[:90],
             f"UNSTABLE (RED): {', '.join(sorted(k for k, v in stab.items() if v['label'] == 'UNSTABLE')) or 'none'}"[:90],
             "Ground-floor columns, extra members lost if removed: " + (", ".join(f"{k} +{n}" for k, n in crit.items()) if crit else
              ("Ground-floor keystone test: " + (", ".join(f"{k} {v}" for k, v in ks.items()) if ks else "not run")))]
    for k, t in enumerate(lines):
        for m, part in enumerate([t[i:i + 72] for i in range(0, len(t), 72)][:3]):
            dt.text((16, 50 + k * 66 + m * 20), part, fill=(203, 213, 225), font=font(14))
    if USE_PHYSICS:
        dt.text((16, 400), "GREEN = moved < 1 cm in this simulation, not 'safe'.", fill=(251, 191, 36), font=font(14))
        dt.text((16, 422), "Rigid blocks, friction 0.7, no material strength (FoS NOT ASSESSABLE).", fill=(251, 191, 36), font=font(14))
    else:
        dt.text((16, 380), "GREEN = continuous support path to the ground; not 'safe'.", fill=(251, 191, 36), font=font(14))
        dt.text((16, 402), "AMBER = damaged or carrying load from a failed neighbour.", fill=(251, 191, 36), font=font(14))
        dt.text((16, 424), "RED = support path broken (conservative: no bridging assumed).", fill=(251, 191, 36), font=font(14))
        dt.text((16, 446), "No material strength: FoS NOT ASSESSABLE. Engineer review required.", fill=(251, 191, 36), font=font(14))
    if phys_note: dt.text((16, 450), phys_note[:80], fill=(248, 113, 113), font=font(14))
    sheet.paste(tb, (620, y + 530))
    sheet.save(out / f"{name}_assessment.png")

    report = {"image": str(path), "verdict": verdict, "zones_fraction_of_assessed": zfrac,
              "building_box_px": box, "floors": floors, "bays": bays, "grid_estimate": gnote,
              "members": {b: {"state": states[b], **stab.get(b, {}), "keystone_test": ks.get(b)} for b in states},
              "counts_after_release": counts, "lost_members": lost, "settle_status": settle_status,
              "provenance": {"zones": "OBSERVER-MARKED on the photo" if ann else "CNN VISIBLE OBSERVATION (out of distribution on building photos)",
                             "frame": "ASSUMPTION: layout given by the observer" if ann else "ASSUMPTION: layout from image edge periodicity; LOST = >=50% RED strip",
                             "stability": "SIMULATION-DERIVED (PyBullet rigid blocks)" if USE_PHYSICS else "LOAD-PATH CHECK (conservative, no bridging over a lost column)"},
              "ground_column_criticality": crit,
              "physics_note": phys_note, "elapsed_s": round(time.time() - t0, 1)}
    (out / f"{name}_report.json").write_text(json.dumps(report, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    print(f"{path.name}: {floors}x{bays}, zones {zfrac}, lost {len(lost)}, {counts}, keystones {ks}, {report['elapsed_s']} s")
    return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("out"); ap.add_argument("images", nargs="+")
    ap.add_argument("--floors", type=int); ap.add_argument("--bays", type=int)
    ap.add_argument("--annotations", help="JSON: {image file name: {box:[x0,y0,x1,y1] fractions, floors, bays, lost:[ids], damaged:[ids], source}}")
    ap.add_argument("--physics", action="store_true", help="rigid-block PyBullet release (unconnected blocks: tall frames topple as a whole)")
    a = ap.parse_args(argv)
    global USE_PHYSICS; USE_PHYSICS = a.physics
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    model, meta = load_checkpoint(str(CKPT), torch.device("cpu")); model.eval()
    anns = json.loads(Path(a.annotations).read_text(encoding="utf-8")) if a.annotations else {}
    reps = [assess(Path(p), out, model, meta, a.floors, a.bays, anns.get(Path(p).name)) for p in a.images]
    (out / "summary.json").write_text(json.dumps([{k: r[k] for k in ("image", "verdict", "zones_fraction_of_assessed", "floors", "bays", "counts_after_release", "lost_members")} for r in reps], indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
