# Scene import (external 3D files → Part B block scenes)

Status: **implemented** (`part_b/scenes/importer.py`, `POST /api/scenes/import`, scene panel →
"Import geometry"). Tested on synthetic files only; no judges' file has been seen yet.

## What it accepts

| Format | Read as | How blocks are formed |
|---|---|---|
| `.json` with `blocks: [{id, dims, pos, quat, fixed?, mass?}]` | exact boxes | one block per entry (geometry_source `exact`) |
| `.obj`, `.stl` (ASCII / binary), `.ply` with faces (ASCII / binary little-endian) | triangle mesh | vertices welded, split into connected components; each component → oriented box from its area-weighted face normals |
| `.xyz`, `.csv`, `.txt`, `.ply` without faces | point cloud | DBSCAN clusters (eps 0.15 m, ≥ 10 points); each cluster → the smaller of an upright minimum-footprint box and a PCA box |
| `.glb`, `.gltf` | mesh | only if `trimesh` is installed (it is not, by choice) |

Limit 50 MB per upload.

## Options

`up_axis` (`z`, or `y` to rotate a y-up file), `scale` (file units → metres), `fixed_ids`
(comma-separated block ids treated as fixed supports), `fix_ground_contact` (fix every block that
touches the ground), `drop_ground` (default on: a flat, wide bottom part thinner than 0.3 m is the
ground and is removed), `settle` (default on).

## What happens

1. Read and convert to z-up metres; if the lowest point is below z = 0 or more than 5 cm above it,
   the scene is shifted so that it sits at z = 0.
2. Components / clusters → boxes; parts smaller than 5 cm in any dimension are dropped and listed.
3. Block ids `block_001…` follow the order of the parts in the file, so the same file always gives
   the same ids.
4. Mass = box volume × 2,400 kg/m³ (ASSUMED); material UNKNOWN.
5. Reported in `import`: format, sha256, method, dropped parts with reasons, per-block
   `fill_ratio` (mesh volume / box volume; below 0.6 is flagged: the box over-fills the part),
   open meshes, and interpenetrating block pairs with their overlap depth.
6. The scene is settled in PyBullet like a generated one and stored under
   `data/scenes/import-<name>-<sha8>/`. Keystones, voids, structural, shoring and routing then work
   unchanged.

Provenance tag `IMPORTED`; `truth` is `null`, so no F1 or void IoU can be computed on an imported
scene.

## Limits

* **One box per connected part.** An L-shaped or broken slab that is one mesh becomes one box; the
  fill ratio warns about it. A single fused mesh of a whole pile becomes one block and is useless:
  the file must contain separate parts (or be pre-segmented).
* Overlapping boxes are reported, not resolved; PyBullet pushes them apart during settling.
* No textures, materials or reinforcement are read.
* A point cloud of touching blocks can merge into one cluster; lower `cluster_eps_m` for dense scans.

## Example

`part_b/scenes/samples/table_with_block.obj` (synthetic): ground plane, two posts, a slab on the
posts and a block on the slab. With fixed ids `block_001, block_002`, the keystone analysis marks
both posts KEYSTONE and the block on the slab SAFE_UNDER_TEST (`server/tests/test_partb_api.py`).
