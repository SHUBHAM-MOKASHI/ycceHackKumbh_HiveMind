"""CLI.

    python -m part_b.scenes generate --type v_shape --seed 42 --out out/scenes [--param gap_m=0.3 ...]
    python -m part_b.scenes sweep --type v_shape --seeds 0-19 --out out/scenes
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List, Optional

from part_b.scenes import registry
from part_b.scenes.common import SceneError, canonical_json


def _parse_param(text: str) -> tuple:
    if "=" not in text:
        raise SceneError(f"--param must be key=value, got {text!r}")
    key, raw = text.split("=", 1)
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        value = raw
    return key.strip(), value


def _write(scene: dict, out_dir: str) -> str:
    folder = os.path.join(out_dir, scene["scene_id"])
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "scene.json")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(canonical_json(scene))
    return path


def _seed_range(text: str) -> List[int]:
    if "-" in text:
        lo, hi = (int(v) for v in text.split("-", 1))
        return list(range(lo, hi + 1))
    return [int(v) for v in text.split(",")]


def _summary(scene: dict) -> Dict:
    return {
        "scene_id": scene["scene_id"],
        "blocks": len(scene["blocks"]),
        "debris_placed": scene["debris_placed"],
        "cavities": [
            {"id": c["id"], "volume_m3": round(c["volume_m3"], 3), "free_volume_m3": round(c["free_volume_m3"], 3),
             "inscribed_radius_m": None if c["section_inscribed_radius_m"] is None else round(c["section_inscribed_radius_m"], 3),
             "enclosure": c["enclosure"]}
            for c in scene["truth"]["cavities"]
        ],
        "openings": len(scene["truth"]["openings"]),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m part_b.scenes")
    sub = parser.add_subparsers(dest="cmd", required=True)
    gen = sub.add_parser("generate")
    gen.add_argument("--type", required=True, choices=sorted(registry.GENERATORS))
    gen.add_argument("--seed", type=int, default=0)
    gen.add_argument("--param", action="append", default=[])
    gen.add_argument("--out", required=True)
    sweep = sub.add_parser("sweep", help="random parameter variations, one scene per seed")
    sweep.add_argument("--type", required=True, choices=sorted(registry.SAMPLERS))
    sweep.add_argument("--seeds", required=True, help="e.g. 0-19 or 1,5,9")
    sweep.add_argument("--out", required=True)
    args = parser.parse_args(argv)

    try:
        if args.cmd == "generate":
            params = dict(_parse_param(p) for p in args.param)
            scene = registry.generate(args.type, params, args.seed)
            path = _write(scene, args.out)
            print(json.dumps({**_summary(scene), "path": path}, indent=2))
        else:
            results, rejected = [], []
            for seed in _seed_range(args.seeds):
                try:
                    scene = registry.sample(args.type, seed)
                except SceneError as exc:  # reported, never silently replaced
                    rejected.append({"seed": seed, "reason": str(exc)})
                    continue
                _write(scene, args.out)
                results.append(_summary(scene))
            report = {"type": args.type, "generated": len(results), "rejected": rejected, "scenes": results}
            os.makedirs(args.out, exist_ok=True)
            with open(os.path.join(args.out, f"sweep_{args.type}_{args.seeds}.json"), "w", encoding="utf-8") as handle:
                handle.write(canonical_json(report))
            print(json.dumps({k: v for k, v in report.items() if k != "scenes"}, indent=2))
    except SceneError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
