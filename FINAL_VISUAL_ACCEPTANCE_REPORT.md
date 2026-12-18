# SUB-SURFACE — Final Visual Acceptance Report (Real Disaster Photographs)

- **Date:** 2026-12-19 (local, +05:30)
- **Workspace:** `C:\Users\Shubham\OneDrive\Desktop\YCCE_HackKumbh-photo3d`
- **Branch:** `feat/photo-to-3d` (HEAD `d774e9a`, uncommitted work preserved)
- **Frontend URL:** `http://localhost:5180/` (Site Reconstruction workspace, module `09`)
- **Backend URL:** `http://127.0.0.1:8000` (`reconstruction.dev_server:app`, restarted to load latest `SCALE_GATE`)
- **Git:** Nothing committed, pushed, merged, reset, or stashed.

---

## 1. Real Disaster-Site Photographs & Permissions

Four authentic, non-AI-generated disaster/rubble photographs were acquired from Wikimedia Commons and stored locally under `docs/verification/real-photos/` (documented in `docs/verification/real-photos/IMAGE_SOURCES.md`):

| # | Local File | Collapse Type | License & Attribution | Source URL |
|---|---|---|---|---|
| 1 | `01-pancake-collapse-mexico-1985.jpg` | Pancake collapse (8-story RC building) | Public domain · United States Geological Survey (USGS) | `https://commons.wikimedia.org/wiki/File:1985_Mexico_Earthquake_-_Eight-story_building_collapsed.jpg` |
| 2 | `02-leanto-collapse-hualien-2024.jpg` | Lean-to / tilted building collapse (Uranus Building) | CC BY 2.0 · Official Photo by Shufu Liu / Office of the President, ROC (Taiwan) | `https://commons.wikimedia.org/wiki/File:Rescue_workers_near_the_semi-collapsed_ten-story_Uranus_Building_on_Xuanyuan_Road_after_the_2024_Hualien_earthquake.jpg` |
| 3 | `03-partial-rc-collapse-izmir-2020.jpg` | Partial reinforced-concrete building collapse | Public domain · Oğulcan Bakiler (Voice of America) | `https://commons.wikimedia.org/wiki/File:2020_Aegean_Sea_earthquake_collapsed_building.jpg` |
| 4 | `04-debris-field-rubble-ruins.jpg` | Irregular concrete rubble & debris field | CC BY-SA 2.0 · Trevor Littlewood (Geograph) | `https://commons.wikimedia.org/wiki/File:Concrete_rubble_and_ruins_-_geograph.org.uk_-_7751896.jpg` |

---

## 2. Measured Real-Photograph Reconstruction Results

Tested live in headless Chrome (`1920×1080`) against `http://localhost:5180/` and local `Depth-Anything-V2-Small-hf` on CPU (`reconstruction.dev_server:app` on `127.0.0.1:8000`):

| Photograph | Dimensions | Depth Inference | Point Cloud | Mesh Vertices | Mesh Triangles | Total Wall Time | Browser Errors |
|---|---|---:|---:|---:|---:|---:|---:|
| `01-pancake-collapse-mexico-1985.jpg` | `1920×1270` | `1566.4 ms` (cache hit) | `97,286` pts (`1239 ms`) | `33,152` | `49,549` | `2074 ms` | `0` |
| `02-leanto-collapse-hualien-2024.jpg` | `1920×1451` | `1725.9 ms` (cache hit) | `111,511` pts (`1820 ms`) | `37,856` | `41,701` | `2735 ms` | `0` |
| `03-partial-rc-collapse-izmir-2020.jpg` | `1280×1920` | `1766.2 ms` (cache hit) | `98,272` pts (`1265 ms`) | `75,264` | `121,905` | `2569 ms` | `0` |
| `04-debris-field-rubble-ruins.jpg` | `1920×1440` | `1295.5 ms` (cache hit) | `110,574` pts (`1295 ms`) | `37,632` | `43,051` | `2269 ms` | `0` |

*(Cold-cache first run on `01-pancake-collapse-mexico-1985.jpg` took `20,853 ms` end-to-end while warming the CPU model; subsequent runs and cache hits completed in `2.0–2.7 s`.)*

### Verification Coverage per Photograph
- Uploaded through `<input type="file">`, ran local Depth Anything inference, generated relative-depth PNG, RGB point cloud, and photo-textured visible-surface mesh (`meshCols = 224`).
- Verified all 8 rendering modes (`Photo Realism`, `Point Cloud`, `Depth`, `Structural`, `Hybrid`, `Risk Analysis`, `Wireframe`, `Section View`) and structural annotation (`Suggest planar slab (AI)` → `AI-SLAB-01` marked `AI_ESTIMATED`, `UNVERIFIED`).
- Captured side-by-side (`-split.png`) and 3D (`-3d.png`) screenshots in `docs/verification/real-photos/screenshots/`.

---

## 3. Visual Quality Observations & Defect Fix

- **Defect Found & Fixed:** Initial real-photo testing showed the 3D mesh appearing small inside a large cyan bounding box because `cloudData.bounds` included far-background pixels near `y = 20`, causing `fitView('iso')` to zoom out too far. Updated `sceneCenterAndRadius()` in `ui/src/reconstruction/viewer.js` to frame `surfaceMesh.geometry.boundingSphere` (which already excludes the far-depth sky cap) before falling back to `cloudData.bounds`.
- **Visual Observations:**
  - **Recognizable Geometry & Texture Alignment:** All four reconstructed scenes preserve the photographed building outlines, rubble piles, and original surface colors without replacing the site with generic colored cubes.
  - **Discontinuities & Single-View Limitations:** `discontinuityRatio = 0.12` and `farClip = 0.05` cleanly separate foreground machinery/responders and sky from the collapsed structure, leaving honest depth-occlusion gaps behind foreground objects rather than fabricating hidden surfaces.

---

## 4. Scientific Gate & Backend Verification

- **Restarted Outdated Backend:** Detected an older `uvicorn` process (`PID 2968`) on port `8000` that lacked `validation.require_metric_scene`. Stopped it and restarted `reconstruction.dev_server:app` from `C:\Users\Shubham\.venvs\subsurface-recon\Scripts\python.exe`.
- **Verified `SCALE_GATE`:** Sending a `RELATIVE_ONLY` scene with `OPERATOR_METRIC_HYPOTHESIS` and `units: "m"` to `POST /api/reconstruction/scientific/route` returned **HTTP `422`** with `code: "SCALE_GATE"` (`"Scale status 'RELATIVE_ONLY' does not support metric computation in OPERATOR_METRIC_HYPOTHESIS..."`).

---

## 5. Recommended Demonstration Photograph & Reproduction Steps

- **Recommended Primary Demo Photo:** `docs/verification/real-photos/02-leanto-collapse-hualien-2024.jpg` (CC BY 2.0, Office of the President, ROC Taiwan) — produces the strongest 3D depth separation between the tilted multi-story building, foreground crane/excavator, and street plane (`111,511` points, `37,856` vertices, `41,701` triangles).
- **Important Separation:** Keep photographic reconstruction (visual-only, `RELATIVE_ONLY`) strictly separate from synthetic scientific benchmarks (`SYNTH-PASSAGE-1.0M`, `SYNTH-SLAB-ON-PIERS`) used for 3D A* routing, Rapier3D removal, and before/after reassessment.

### Exact Steps to Reproduce
1. Start backend (`C:\Users\Shubham\.venvs\subsurface-recon\Scripts\python.exe -m uvicorn reconstruction.dev_server:app --host 127.0.0.1 --port 8000`).
2. Start frontend (`npm --prefix ui run dev -- --port 5180 --strictPort`) and open `http://localhost:5180/` → **09 Site Reconstruction**.
3. Upload `docs/verification/real-photos/02-leanto-collapse-hualien-2024.jpg` → click **Reconstruct** → switch between `Split: Photo | 3D` and all 8 rendering modes.
4. For metric routing, Rapier3D removal, and reassessment, load `SYNTH-SLAB-ON-PIERS` from **Synthetic engineering benchmark** in Stage 4.
