# Rescue Mode (default interface)

Rescue Mode is the default view of the SUB-SURFACE console. It is a four-step guided workflow for field teams. The technical console (GCC-PHAT, solvers, CSV schemas, voxel sizes, physics settings) is unchanged and is reached with **Advanced Mode** in the top bar.

Branch: `feat/rescue-mode` (from `integration/sub-surface-final`). Nothing on `main`, `ish/frontend` or the teammate's `feat/photo-to-3d` worktree was modified.

## Workflow

1. **Upload photo** (JPEG/PNG, up to 25 MB), or choose the labelled synthetic demo site.
2. **Analyze Disaster Site**. For a photo: depth (Depth Anything V2, local CPU) → RGB point cloud → AI-estimated visible-surface mesh. Each step shows its state. A failed step shows the backend reason and no geometry is invented.
3. **Rescue inputs**. The proposed rescue load (default 200 kg) and optional extra return mass (casualty or stretcher, default 0). Everything else is shown under "Known automatically" or as missing.
4. **Rescue dashboard**. Values come only from backend responses:
   - Modelled additional load capacity (kg), only when the rigid-block load assessment is bounded **and** contact compressive limits were declared. Otherwise NOT COMPUTABLE with the reason. A load edited after the last calculation shows "Recalculate", never the old number.
   - Entry and return multipliers (λ) from the load assessment.
   - Candidate Rescue Route (3D A*, geometric only), always labelled "field verification required". The word "safe" is never used for a route.
   - Critical blocks (modelled constraint set only): red = in the limiting constraint set; green = lower modelled risk within this model only; gray = not assessed. Blocks are shown only when a scene has blocks.
   - Suggested shoring, possible survivor location: NOT ASSESSED (see below).
   - Limitations and missing information, always visible.

## Provenance labels

- `SYNTHETIC BENCHMARK`: the demo site `SYNTH-SLAB-ON-PIERS` (`ui/public/fixtures/benchmarks/physics-slab-on-piers.json`). Its contact compressive limits (50 kN per pier-to-slab contact) are a **synthetic demo declaration**, not a material property, and are labelled as such on the dashboard.
- `PHOTO-DERIVED · RELATIVE · NOT METRIC`: anything computed from one photograph. Photo sites never get a capacity, route, entry/return or shoring result.

## Scientific rules enforced

- `rescue-model.js` decides what may be displayed. It never converts CNN confidence into strength, never uses photo depth as metres, and never reports an unbounded multiplier as a capacity.
- Photo-only sites: capacity, entry/return, route and shoring are NOT COMPUTABLE with the reason. No fabricated scale or hidden geometry.

## What is wired and what is not (Rescue Mode, this branch)

| Capability | Rescue Mode | Notes |
|---|---|---|
| Depth, point cloud, visible-surface mesh from a photo | Wired, verified in a browser on a real photo | Needs torchvision in the Python environment (see below) |
| Rigid-block load assessment (capacity, λ) | Wired for the synthetic demo site | Photo sites: NOT COMPUTABLE |
| 3D candidate route (A*) | Wired for the synthetic demo site | Photo sites: NOT COMPUTABLE |
| Block risk colours | Wired from the load-assessment constraint set | Needs a scene with blocks |
| Rapier collapse/removal simulation | **Not wired** | Available in Advanced Mode (Site Reconstruction → Block removal) |
| SciPy equilibrium (standalone) | **Not wired** | Used indirectly through the load assessment |
| Operator block identification and scale entry | **Not wired** | Available in Advanced Mode (Site Reconstruction → Annotate structure) |
| Hypothetical shoring evaluation | **Not wired** | NOT ASSESSED; needs operator-defined supports |
| Acoustic survivor localisation | **Not wired** | NOT ASSESSED; needs a recording (Advanced Mode) |
| CNN concrete defect detection | **Not wired** | No validated checkpoint in this repository |
| Multiple photos per site | **Not supported** | The backend analyses one view at a time |

## Verification

- UI unit tests: `cd ui && node --test test/*.test.js` → 129/129 pass (115 existing + 14 new in `test/rescue-model.test.js`).
- Production build: `cd ui && npx vite build` → succeeds.
- Backend tests (no Python code changed): the full run before torchvision was installed gave 387 passed, 3 skipped, 1 failed (`test_real_cpu_inference_produces_relative_depth_and_caches`, missing torchvision). That one test passes when run alone after installing torchvision. The full suite was not re-run after that install.
- Browser end-to-end (Chrome, local backend): default view, synthetic workflow (capacity 8,493.7 kg at 200 kg; stale marking and recalculation at 350 kg), photo workflow (depth, cloud and mesh done; NOT COMPUTABLE for science), Advanced Mode round-trip, and **no external requests**.

## Environment notes

- Real depth inference needs `torchvision` (the Depth Anything V2 image processor imports it). `torchvision 0.29.2` matches the `torch 2.14.0+cpu` in the project venv. `requirements` do not list it yet.
- The project venv (`.venv`) is local and git-ignored. Its creation is documented in the commit message.
- The Advanced Mode console fetches optional fixtures (`/fixtures/*.json`) that are not in the repository. Those 404s are expected and pre-existing.
