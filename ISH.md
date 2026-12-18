# Ish: Frontend, Sync, Docs and Demo

**Your role:** the rescue console the judges look at and click, plus the small fixes and
presentation work. You never need the real Python modules to start: build everything against
`fixtures/*.json` and the API stubs, then switch to the live API when it is ready.

**Read first:** [IMPLEMENTATION_PLAN_v3.md](docs/IMPLEMENTATION_PLAN_v3.md) §4 (the JSON shapes you
render) and §9 (the stage test, which is mostly your screen).

**You own:** `ui/`, `sync/`, `README.md`, doc tidy-ups, demo script, PPT.

**You depend on:** Sneh's `fixtures/` (14:00), Shub's API (15:00 stubs, 23:30 real).

**Rules:** zero CDN links, zero Google Fonts, no external images. Everything is bundled by Vite.
Keep the look clinical (NDRF console): no casualty imagery, no distress audio (rulebook §4.2).
Wording: "possible buried source", "relative likelihood", "potentially critical block",
"engineer review required". Never "confirmed person", "guaranteed safe".

---

## ▶ START NOW (13:30–14:00)

1. **Doc fixes (10 min):** §0 below.
2. **F0:** Vite + Three.js skeleton (§1). Until Sneh pushes `fixtures/` at 14:00, draw 5 hand-made
   boxes so you are not waiting. Then load `fixtures/scene.json`.

## Your feature queue (do in this order)

Each item is your screen for one feature. Build every screen against `fixtures/` first (mock
mode), then switch it to the live API when Shub says the endpoint is real.

| # | Feature | Your piece | Spec | Needs from | Done when | By |
|---:|---|---|---|---|---|---|
| 1 | **F0** | Doc fixes; Vite + Three.js; blocks from `scene.json`, RED/AMBER/GREEN colours, orbit camera, click-to-select, mock mode | §0–3 | Sneh's fixtures, Shub's API stub | Fixture scene visible and clickable through the API | **15:00** |
| 2 | **F5** | Big OFFLINE / NETWORK DETECTED badge polling `/api/netcheck`; Vite config with zero CDN | §5 (status badge) | Shub's netcheck | Badge visible | **15:30** |
| 3 | **F1** | **Interactive keystone removal:** select → "Simulate removal" → fade → animate frames → recolour → reset; block panel | §4 | `fixtures/removal.json`, later `/api/remove` | Works on fixtures; live by 23:30 | **19:00** |
| 4 | **F2** | Detection panel (file pickers, decision, estimate), likelihood cloud + ellipsoid in 3D, sensor markers, waveform panel with arrival markers | §5 | `fixtures/detection.json`, later `/api/detect` | Cloud renders; waveform strips show | **21:30** |
| 5 | **F4** | Force panel (λ_max, FoS PASS/FAIL, critical contact highlighted), rescuer marker (click to place), "Recommend shoring" → pins + λ before → after | §5 | `fixtures/structural.json`, later `/api/shoring` | Pins and both λ values show | **23:30** |
| 6 | **F1 + F2 live** | Switch removal and detection from fixtures to the live API at integration | — | Shub items 2–3 | Real demo scene, real frames | **00:30** |
| 7 | **F6** | Route line, entry-hole rings, length/clearance/risk readout, banner for NO_FEASIBLE_ROUTE / BREACH_REQUIRED | §5 | `fixtures/route.json`, later `/api/route` | Route or banner shows | **01:30** |
| 8 | **F3** | Decision banner: DECOY REJECTED + which rule (R1–R5 ✓/✗) and RF probability | §5 | `/api/detect` with decoy | Generator file shows the rejection reason | **02:00** |
| 9 | **F9** | `sync/`: y-webrtc with LAN signalling, y-indexeddb, shared ops; test on 2 physical devices | §6 | — | Phone + laptop share a removal action | **04:30** |
| 10 | **F7 + F10** | Readable error banners for bad files; provenance tags; polish; README; `docs/DEMO_SCRIPT.md`; PPT | §5, §7 | — | Demo rehearsed twice | **08:30** |

**If you fall behind:** keep items 1–8 and 10. Item 9 (sync) is the first thing to drop.

## Detailed specs per area

The sections below are the reference for each queue item.

---

## 0. Minor fixes first (15 minutes)

- `README.md` links `docs/PLAN.md`, which does not exist. Move `PLAN.md` → `docs/PLAN.md`.
- Rename `SUBSURFACE_IMPLEMENTATION_PLAN (1).md` → `docs/IMPLEMENTATION_PLAN_v3.md` (no spaces).
- Add `docs/MODULE_REPO_MAP.md` (the file shared in chat).
- In README add links to `docs/IMPLEMENTATION_PLAN_v3.md` and the three team files.

## 1. Setup

```bash
cd ui
npm create vite@latest . -- --template vanilla
npm install three yjs y-webrtc y-indexeddb
npm run dev          # http://localhost:5173
```

`vite.config.js`: proxy `/api` → `http://127.0.0.1:8000`; `build.outDir = "dist"`.
Copy `fixtures/*.json` into `ui/public/fixtures/` so the UI runs even with no backend
(`?mock=1` loads fixtures instead of calling the API).

Libraries:
- Three.js: https://github.com/mrdoob/three.js. Examples to copy from:
  `OrbitControls`, `InstancedMesh`, `Raycaster`, `Points`.
  https://threejs.org/examples/#webgl_instancing_raycast
- Yjs: https://github.com/yjs/yjs · y-webrtc: https://github.com/yjs/y-webrtc ·
  y-indexeddb: https://github.com/yjs/y-indexeddb

## 2. File structure

```
ui/src/
  main.js          app bootstrap, state store, mode switching
  api.js           fetch wrappers for every endpoint in §4.6 (+ mock mode)
  scene3d.js       renderer, camera, OrbitControls, lights, ground grid, axes
  blocks.js        build meshes from scene.json, colour by risk, raycast select, apply poses
  cloud.js         likelihood cloud as THREE.Points (size/opacity by weight) + ellipsoid
  route.js         THREE.Line / TubeGeometry for route.path, entry-hole markers
  shoring.js       prop cylinders from structural.shoring.props
  panels/
    status.js      airplane/offline badge, git hash, run id
    block.js       selected block: risk, displacement, margin, λ_without, defect, residual capacity
    detection.js   decision, reason, rules R1–R5 ticks, estimate ± ellipsoid
    waveform.js    <canvas> per channel from detection.waveform_preview, arrival markers
    force.js       λ_max, FoS gate, critical contact, 1962 N rescuer load
  sync.js          Yjs doc + y-webrtc provider (LAN only)
  style.css
```

## 3. The 3D view

- One `THREE.Mesh` per block (`BoxGeometry(dims)`), position from `pos`, rotation from `quat`
  (`mesh.quaternion.set(x, y, z, w)`). Store `mesh.userData.id = block.id`.
- **Coordinates:** our data is z-up; Three.js is y-up. Set `camera.up.set(0, 0, 1)` and keep data
  as-is (simplest), and make the ground grid lie in the XY plane (`grid.rotateX(Math.PI/2)`).
- Colours: RED `#d62828`, AMBER `#f6aa1c`, GREEN `#2a9d8f`, unknown `#8d99ae`. Selected: white
  outline (`EdgesGeometry` + `LineSegments`). A legend in the corner.
- Click: `Raycaster` on pointer up (ignore if the mouse moved > 4 px, so orbiting doesn't select).
- Toggle buttons: show/hide blocks (or make them 30% transparent to see voids), cloud, route,
  sensors, props.
- Sensors as small cones on the surface; entry holes as rings.

## 4. Interactive keystone removal (stage test, top priority)

Flow (v3 §10.1):
1. User selects a block → the block panel shows its current risk and a **"Simulate removal"**
   button.
2. `POST /api/remove {scene_id, block_id}` → `removal.json`.
3. Fade the removed block out over 0.3 s.
4. Animate `frames`: interpolate each moved block's pose between frames with
   `requestAnimationFrame` (play at real time, with a "replay" button).
5. Recolour all blocks from `removal.structural.blocks`; show `max_displacement_cm` and the
   moved blocks in the panel, with "RED: removal causes > 5 cm displacement" wording.
6. "Reset scene" button restores the original.
7. Show a spinner and disable the button while the request runs; on error show the API's
   `reason` text in red, never a blank screen.

Test it with `fixtures/removal.json` before the API exists.

## 5. Other panels

- **Detection:** file pickers for waveform file(s) + positions file → `POST /api/detect`. Show
  decision in big text (SURVIVOR CANDIDATE / DECOY REJECTED / NO SOURCE / NOT COMPUTABLE), the
  reason, R1–R5 as ✓/✗, the estimate and ellipsoid axes. Render the cloud in 3D.
- **Waveform (v3 §10.3):** canvas, one strip per sensor, vertical marker at `arrivals[i].t_s`.
- **Force (v3 §10.3):** λ_max large, gate "FoS ≥ 2.0: PASS/FAIL", critical contact id (highlight
  it in 3D), rescuer load 1962 N with a marker at `rescuer.point` (click a surface point to move it,
  then `POST /api/structural`).
- **Shoring (v3 §10.2):** "Recommend shoring" → `POST /api/shoring`; draw props as grey cylinders
  from `base` to `top`; show λ before → after side by side.
- **Route:** "Plan route" → `POST /api/route`; draw the path; show length, min clearance,
  cumulative risk, collisions; if `status` is not OK, show the reason in a clear banner.
- **Status badge (v3 §10.5):** poll `/api/netcheck` every 10 s; big green "OFFLINE ✓ ISOLATED" or
  amber "NETWORK DETECTED". This is stage theatre for a 15-point criterion; make it large.
- **Provenance:** small tag next to each number (LIVE / SYNTHETIC-BENCH / ASSUMPTION).

## 6. `sync/`: squad sync over LAN (v3 §12)

- `sync/signaling.js`: run y-webrtc's bundled signalling server:
  `PORT=4444 node node_modules/y-webrtc/bin/server.js`.
- `ui/src/sync.js`:
  ```js
  import * as Y from 'yjs'
  import { WebrtcProvider } from 'y-webrtc'
  import { IndexeddbPersistence } from 'y-indexeddb'
  const doc = new Y.Doc()
  new IndexeddbPersistence('subsurface', doc)
  const host = location.hostname
  new WebrtcProvider('subsurface-op', doc, { signaling: [`ws://${host}:4444`] })  // NO public defaults
  ```
- Shared state: `ops` (Y.Array of actions: removed blocks, props, rescuer point, notes),
  `labels` (Y.Map blockId → risk), `target` (Y.Map). Waveforms are **not** synced.
- Fallback branch: y-websocket.
- **Test on 2 real devices** (phone + laptop on one hotspot, mobile data off). Two tabs do not
  count. Record the result for EVAL_REPORT.
- Check: `grep -r "signaling.yjs.dev\|y-webrtc-signaling" ui/dist` must return nothing.

## 7. Demo script and PPT (07:30–09:00)

Demo order = IMPLEMENTATION_PLAN §9. Write it as `docs/DEMO_SCRIPT.md`, with who clicks what and
what to say, and time it to fit the 5-minute slot with the PPT.

PPT (official template): problem → system diagram → Part A results → Part B results (λ before/after,
keystone F1) → routing → offline proof → limitations ("detects a sound-producing source, not a
heartbeat"; "simulated decision support, not certified safety") → team.

## Definition of done (Ish)

- [ ] `npm run build` → `ui/dist` with no external URLs
- [ ] Works in mock mode and against the live API
- [ ] Someone else can click a RED block and watch the removal, then reset
- [ ] Shoring pins, λ before/after, waveform and force panels show real data
- [ ] Offline badge correct in Airplane Mode
- [ ] Two physical devices sync an action
- [ ] README runs from a clean clone; demo script and PPT rehearsed twice
