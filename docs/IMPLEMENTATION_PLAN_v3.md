# Project SUB-SURFACE — Implementation Plan

**Track:** SDG-03 · Zero-connectivity under-debris life localization and structural bearing-capacity OS
**Event:** HackKumbh 2026, YCCE Nagpur · 18–19 December 2026
**Team size assumed:** 3 developers (M1 / M2 / M3)
**Plan revision:** v3 — adds requirement-coverage audit against handbook pp. 38–40
**Freeze deadline:** 07:30, 19 Dec (submission 09:00)

---

## 0. Immediate actions

### 0.1 Send this message to the organising committee NOW

The handbook does not specify the format of the 2 blind multi-sensor files, and your entire
localizer is useless without sensor coordinates. Global rules forbid requesting the inputs in
advance; they do **not** forbid asking about the schema.

> For SDG-03, what file format will the 2 blind multi-sensor files use, and how will sensor
> positions and sampling rate be supplied alongside them?

Ten minutes of effort, largest single risk reduction available today. Do not wait for the reply
before building — build the permissive adapter in §9 regardless.

### 0.2 Changelog from v2

If you have already read v2, these are the changes:

1. **New §9 — judge-input ingestion.** Previously untracked. The handbook says "**Load**/reconstruct
   a 3D collapsed rubble scene"; v2 only generated scenes procedurally.
2. **New §10 — tactical UI requirements.** v2 omitted three named deliverables: interactive
   keystone removal (which **is** the live stage test), shoring pins, and live force readouts.
3. **§14 schedule** — M3's 19:30–23:30 block reordered to put interactive removal ahead of polish.
4. **§12 traceability matrix** — four rows added.
5. **§15 acceptance criteria** — interactive removal added to the 05:30 rehearsal gate.

---

## 1. How to use this document

Sections 2–3 are decisions already made — do not relitigate them.
Section 4 contains the corrected mechanics; read it before writing `capacity.py`.
Sections 9 and 10 are the gaps found in the coverage audit — they are not optional.
Section 14 is the hour-by-hour schedule. Section 15 is what "done" means at each checkpoint.

If you are behind, go to Section 17 (scope cuts) and cut from the top of the list.

---

## 2. Scoring context

| Rubric criterion | Points |
|---|---:|
| Structural stability, keystones, bearing capacity (Part B) | 30 |
| Physics-valid through-debris life localization (Part A) | 25 |
| 3D void, entry-hole and safe evacuation routing (Part B) | 20 |
| Zero-connectivity offline and systems engineering | 15 |
| Rescue Commander 3D tactical UX | 10 |
| **Total** | **100** |

Hard pass/fail gates (failing any one voids the run):

- 100% offline execution in Airplane Mode
- Localize buried signals 2–8 m depth at −5 to −10 dB SNR
- **0% false alarms** on empty-rubble generator decoys
- Keystone labelling (removal causing > 5 cm displacement)
- **FoS >= 2.0** after recommended shoring under 200 kg rescuer load

**The live stage test, verbatim:** Airplane Mode demo processing 2 blind multi-sensor files
(1 buried signal in flood noise, 1 empty rubble generator decoy), plus a **live removal simulation
of a RED keystone slab** and 200 kg rescuer load verification.

A second, separate rubric applies at the presentation (rulebook §8.2): Innovation & Creativity,
Technical Execution, Practical Applicability, Presentation & Team Coordination.
5 minutes to present, 3 minutes Q&A, official PPT template mandatory.

---

## 3. Architectural decisions (locked)

### 3.1 Generate the rubble scene procedurally — and also accept one

No geometry dataset is specified by the handbook (RescueNet is UAV imagery, Landslide4Sense is
satellite). Build the scene in PyBullet: drop N slabs/beams from a collapsed-frame initial
condition, let it settle, freeze transforms to JSON.

This gives three things otherwise unobtainable:

1. **Ground-truth keystone labels** — brute-force every block offline, measure displacement of the rest.
2. **Deterministic seeds** — mandated by the handbook; `seed=42` regenerates the identical pile.
3. **Exact contact graph** — required input for bearing-capacity analysis.

Procedural generation is unambiguously own work under rulebook §3.1.

**But generation is not sufficient** — see §9. The handbook's in-scope text says "load/reconstruct",
so an import path is mandatory too.

### 3.2 Two separate structural engines

Do not try to get displacement and Factor of Safety from one solver.

| Output | Engine | Rationale |
|---|---|---|
| Keystone reference label (> 5 cm) | PyBullet rigid-body dynamics | Displacement is native to a physics engine |
| Keystone prediction | LP static admissibility | Different formulation — avoids circular benchmark |
| Bearing capacity + FoS | Rigid-block limit analysis (`scipy.optimize.linprog`) | Transparent, auditable, millisecond runtime |
| Shoring verification | OpenSeesPy (optional stretch) | Only if ahead of schedule at 03:30 |

The rubric explicitly names PyBullet as acceptable computational mechanics, so
**PyBullet + LP fully satisfies the tool requirement.** OpenSeesPy is not on the critical path.

### 3.3 Contract-first integration

Lock the JSON schemas in hour one. Every module emits schema-valid *fake* output by 14:00, so the
full chain renders end-to-end by 15:00. Real modules are then swapped in one at a time.

Rationale: you are never more than one module away from a demoable system. Deferring first
integration to late night is the most common way hackathon teams lose a working demo.

---

## 4. Repository layout

```
subsurface/
├── README.md                 # one-command offline setup + run
├── EVAL_REPORT.md            # handbook template, headings verbatim
├── THIRD_PARTY.md            # rulebook 3.1 disclosure
├── Makefile                  # make eval INPUT=<judge_file>
├── requirements.lock         # pinned
├── vendor/                   # pip wheels + npm tarballs, committed
├── seeds/                    # frozen scene JSONs + synthetic waveform sets
├── schemas/
│   ├── scene.schema.json
│   ├── detection.schema.json
│   └── structural.schema.json
├── io/                       # JUDGE INPUT ADAPTERS — see §9
│   ├── read_sensors.py       # multi-channel WAV / CSV / NPY -> canonical array
│   ├── read_positions.py     # sidecar JSON / CSV -> sensor coordinates
│   ├── read_scene.py         # OBJ / PLY / PCD / block-list -> scene.json
│   └── validate.py           # schema check, loud readable failure
├── part_a/
│   ├── synth.py              # heterogeneous forward model (OWN WORK)
│   ├── tdoa.py               # GCC-PHAT + sub-sample interpolation
│   ├── locate.py             # 3D grid search, closed-form slowness
│   ├── features.py           # decoy discriminating features
│   ├── decoy.py              # RandomForest + physics AND-gate
│   └── train_decoy.py
├── part_b/
│   ├── scene.py              # procedural rubble, seeded, defect classes assigned
│   ├── reference.py          # PyBullet removal sweep -> ground-truth labels
│   ├── capacity.py           # LP limit analysis, FoS, shoring search
│   └── defects.py            # YOLO defect classification -> strength factor
├── routing/
│   ├── voxelize.py           # mesh -> occupancy grid
│   ├── voids.py              # connected components, entry-hole detection
│   └── route.py              # risk-aware A*, explicit no-route case
├── ui/                       # Three.js single page, production build, zero CDN
└── sync/                     # y-webrtc + local signaling server
```

---

## 5. Corrected structural mechanics — READ BEFORE CODING `capacity.py`

### 5.1 What was wrong

An earlier draft of this plan proposed:

```
FoS = sum(contact capacities) / demand
```

**This is not a valid Factor of Safety for a block assembly.** It ignores force distribution,
moment equilibrium, friction, sliding, eccentric loading, local contact failure, overturning and
shoring buckling. A table with four strong legs and one broken leg does not become safe by summing
the remaining legs' strength.

### 5.2 Correct formulation: lower-bound limit analysis

Use a **load-multiplier LP**. This is the static (safe) theorem of plasticity, so the result is
provably conservative — a strong point for Q&A.

**Variables.** For each contact `c` between two blocks (or block-to-ground), take the contact
polygon's `k` vertices (typically 4). At vertex `j`:

- `n_cj >= 0` — normal force (compression only; blocks cannot pull)
- `t1_cj, t2_cj` — tangential forces, linearised Coulomb friction:
  `|t1_cj| <= mu * n_cj / sqrt(2)` and `|t2_cj| <= mu * n_cj / sqrt(2)`
  (inner approximation of the friction cone — conservative)

Plus one scalar `lambda`.

**Constraints.** For every block `b`, full 6-DOF equilibrium — three force and three moment
equations taken about the block centroid:

```
A_b . x  =  W_b  +  lambda * L_b
```

- `W_b` — dead-load wrench (self weight), 6-vector of force and moment
- `L_b` — live-load wrench: 200 kg rescuer = 200 * 9.81 = **1962 N** applied at a point on the
  route, attributed to the block supporting it

**Capacity.** `n_cj <= sigma_c * a_cj`

- `a_cj` — tributary area of vertex `j`
- `sigma_c` — compressive strength degraded by the defect class detected on that face (see §8)

**Objective.** `maximize lambda`

```
FoS_live = lambda_max          GATE: lambda_max >= 2.0
```

Dead loads remain in the equilibrium model; `lambda` multiplies only the rescuer load.

### 5.3 State your convention explicitly

The handbook's "verified FoS >= 2.0 after recommended shoring under 200 kg rescuer load" is
ambiguous. **Write the convention above verbatim into EVAL_REPORT.md §3.** An explicitly stated
convention is defensible whether or not organisers clarify. Ask the organising committee if they
are reachable; do not block on the answer.

### 5.4 Derived capabilities (free)

**Keystone prediction.** Remove block `i`, rebuild the LP with `lambda = 0` (dead load only), solve.

- Infeasible => no statically admissible load path exists => **RED**
- Feasible but `lambda_max` collapses below margin => **AMBER**
- Otherwise => **GREEN**

**Automatic shoring placement search.** A shoring prop is a new high-capacity contact between a
block and ground. Greedy loop:

1. Enumerate candidate prop positions (void-adjacent, reachable from the route)
2. For each, insert the contact and solve for `lambda_max`
3. Select the position maximising `delta lambda_max`
4. Repeat until `lambda_max >= 2.0` or candidates exhausted

Report the prop set and the final `lambda_max`. Recompute capacity after **every** proposed
intervention — never report a pre-shoring number as the result.

### 5.5 Implementation note

The problem is an LP, so `scipy.optimize.linprog` solves it in milliseconds. This matters: the
keystone sweep and shoring search call it thousands of times.

---

## 6. Non-circular benchmark methodology

### 6.1 Separate prediction from reference

| | Engine | Physics |
|---|---|---|
| **Prediction** | LP static admissibility | Lower-bound plasticity, friction cones |
| **Reference** | PyBullet dynamic drop test | Rigid-body dynamics, > 5 cm displacement |

Different formulations with different failure modes. If prediction and reference were the same
algorithm, F1 would be trivially 1.0 and meaningless.

### 6.2 Held-out scenes

- Seeds **0–99** — tuning, threshold selection, feature fitting
- Seeds **100–199** — held out; reported F1 only
- Judge input — never touched before the stage run

Document this split boundary in EVAL_REPORT.md §2.

### 6.3 Reference sensitivity analysis

Re-run the PyBullet reference at:

- timestep `dt` in {1/240, 1/480}
- friction `mu` in {0.5, 0.7, 0.9}

Report label stability. If labels flip under timestep change, **say so** — that is a known
limitation, not a defect to hide.

### 6.4 Honest framing

Write "simulated benchmark" in EVAL_REPORT, never "verified real-world ground truth". A photograph
of a crack cannot determine actual remaining concrete strength, and a rigid-body sim does not
establish real-world rescue safety. Display uncertainty. Judges on a disaster-rescue track will
respect the distinction and penalise the overclaim.

---

## 7. Part A — localization

### 7.1 The sub-sample interpolation gotcha

P-wave speed in concrete is ~3500 m/s. At 48 kHz sampling, **one sample = 7.3 cm of path
difference**. With sensors on a ~2 m surface aperture resolving a source 2–8 m down, raw
integer-sample GCC-PHAT yields metres of error.

Two mandatory mitigations:

1. **Sub-sample peak refinement** — parabolic fit on the three samples around the correlation peak,
   or 8–16x zero-padded IFFT upsampling of the cross-correlation. ~10 lines; moves the headline
   number more than anything else in Part A.
2. **Grid search, not closed form.** Skip Chan/Fang. Coarse 10 cm search over the rubble volume
   minimising summed TDOA residual across all sensor pairs, then local 1 cm refinement.
   Note: 1 cm grid resolution does **not** imply 1 cm accuracy — report measured error, not grid step.

Spread the sensor array at least as wide as the expected depth. A coplanar surface array has poor
vertical resolution (GDOP); a 1 m aperture hunting an 8 m target will not converge.

### 7.2 Avoid the inverse crime

Generating with velocity `v` and inverting with the same `v` produces excellent dev numbers that
collapse on the judge's file. The forward model must be deliberately richer than the inverse.

**Forward (`synth.py`):**

| Material | Approx. wave velocity (m/s) |
|---|---|
| Air (voids) | 343 |
| Water | 1480 |
| Waterlogged soil / mud | ~1600 (highly variable) |
| Concrete | 3000–4500 |
| Steel / rebar | 5000–6000 |

- Per-block material assignment, first-arrival ray tracing through the heterogeneous field
- 2–3 multipath reflections
- Frequency-dependent absorption plus geometric spreading
- Sensor position jitter sigma ~ 2 cm; clock jitter sigma ~ 50 us
- Floodwater and generator noise at −5 to −10 dB SNR

**Inverse (`locate.py`):** homogeneous effective velocity, deliberately mismatched. Then report
localisation error **as a function of velocity mismatch** — this ablation earns marks under
"velocity modeling" and is honest about what cannot be known from the judge's file.

### 7.3 Closed-form slowness — 4D search reduced to 3D

Do not add velocity as a fourth grid dimension. Residual at slowness `s = 1/v` is:

```
R(s) = sum_over_pairs ( tau_pq  -  s * delta_d_pq )^2
```

Linear in `s`, so the optimum has a closed form per cell:

```
s* = sum(tau_pq * delta_d_pq) / sum(delta_d_pq^2)
```

Procedure: precompute `dist_i` once per sensor as a 3D array, then evaluate `s*` and `R(s*)`
vectorised over the whole grid.

Benefits: 3D search instead of 4D, **and** a per-cell velocity estimate as a byproduct.
A 10 x 10 x 8 m volume at 10 cm resolution is ~800k cells and runs in seconds in numpy.

### 7.4 The output is a cloud, not a point

The residual field over the grid **is** the uncertainty map. A tight low-residual blob means
confident; a blob smeared vertically is the honest and typical result, because surface arrays have
poor depth resolution. Render the cloud. A single confident pin on a rescue console is the worst
thing you could ship.

### 7.5 Decoy rejection that is not degenerate

**The failure mode to avoid:** a system that rejects every signal scores 0% false alarms and saves
nobody. Machinery can produce repetitive knocking and coherent, localisable vibration, so
"impulsive vs. continuous" alone is insufficient.

**Features (classical, fast) — `features.py`:**

1. Spectral flatness / entropy
2. **Harmonic product spectrum peak ratio** — generators show a strong harmonic comb at firing
   frequency; single best discriminator
3. Envelope kurtosis (impulsive => high)
4. Envelope autocorrelation periodicity (steady machine vs. irregular human bursts)
5. Cross-sensor coherence at peak frequency
6. TDOA residual at best-fit location (physics)
7. Best-fit depth — surface vs. buried
8. Arrival-cluster count
9. Zero-crossing rate variance

**Model priority:**

| Priority | Model | Note |
|---|---|---|
| 1 | Features + RandomForest(n=200) | Trains in seconds, inspectable importances, no GPU |
| 2 | Physics-based filtering | Residual threshold, solution inside rubble volume |
| 3 | Small CNN | Only if ahead of schedule at 03:30 |
| Final | Combined physics AND ML decision | Both must agree |

Do not start with a CNN. ESC-50 and UrbanSound8K contain **no** "human tapping under concrete"
class; a CNN on borrowed proxy classes is both weaker and slower than handcrafted features.

**Report both numbers, always:**

| Metric | Target |
|---|---:|
| False alarms on decoys | 0 / N |
| Survivor detection recall | > 0.90 |

Include the full ROC in EVAL_REPORT. Tune thresholds on the dev split only.

### 7.6 State the limitation out loud

You detect a **sound-producing source**, not a heartbeat. An unconscious casualty makes no sound.
Say this in the PPT and in Q&A. "Life detection" is an overclaim this system cannot support, and
claiming it invites exactly the question you cannot answer.

---

## 8. Defect classification (mandatory, not optional)

The handbook requires defect classification feeding defect-degraded structural capacity. It is a
scored component.

**Procedural generation closes the loop:** assign each block a defect class when building the
scene. Render block faces from the PyBullet scene; the classifier's job is to recover the known
class from the image. Classifier ground truth comes free from the same generator.

- Fine-tune **YOLOv8n** on Roboflow's pre-labelled CODEBRIM mirror
  (classes: crack, corrosion/rebar, efflorescence, spalling) — ~30 min, M2
- Map class -> documented, conservative strength-reduction factor feeding `sigma_c` in §5.2
- **Display uncertainty as a range**, not a measurement

A fixed strength-reduction table is acceptable as a documented modelling assumption, but it does
**not** replace automatic classification. Declare the pretrained YOLO backbone in `THIRD_PARTY.md`.

Accept a judge-supplied defect photograph through the §9 adapter, not only rendered faces.

---

## 9. Judge-input ingestion — GAP CLOSED IN v3

### 9.1 Why this is mandatory

The handbook's Part B in-scope text reads "**Load**/reconstruct a 3D collapsed rubble scene", and
lists concrete-defect imagery among the inputs. Procedural generation alone does not satisfy
"load". Separately, the global rules state that judge inputs are provided **at the stage** — so the
first time your parser meets a real judge file will be in front of judges.

### 9.2 Build permissively, fail loudly

`io/read_sensors.py` — accept all of:

- one multi-channel WAV
- N single-channel WAVs with a channel-order convention
- CSV with a header row (one column per sensor, or long format with a channel column)
- NumPy `.npy` / `.npz`

Normalise everything to one canonical in-memory form: `float32[n_sensors, n_samples]` plus
`fs` in Hz.

`io/read_positions.py` — accept sidecar JSON or CSV giving sensor coordinates. Handle both
`[x, y, z]` metres and millimetres (detect by magnitude), and record which frame convention was
assumed.

`io/read_scene.py` — accept OBJ, PLY, PCD, or a block-list JSON. Voxelize meshes and point clouds,
segment into blocks, derive the contact graph. Produce a valid `scene.json`.

`io/validate.py` — check against `schemas/`, and on failure print exactly what was expected versus
what was found. A readable parse error on stage is recoverable; a silent mislocation is not.

### 9.3 Defaults when metadata is absent

If the judge file carries no sampling rate, no sensor positions, or no units, the system must say
so in plain text on screen and fall back to documented defaults — never guess silently. Log every
assumption it made into the run output so the EVAL_REPORT command is reproducible.

### 9.4 Owner and timing

M3, in the 19:30–23:30 block. Test it against deliberately malformed files before the 05:30
rehearsal.

---

## 10. Tactical UI requirements — GAP CLOSED IN v3

The 10-point UX criterion names "unmistakable Red/Amber/Green structural risk clarity, live
waveform/force readouts, field usability". The required-outputs list names "buried-life probability
clouds, red/green overlays, shoring pins". The live stage test names interactive keystone removal.
All four below are named deliverables, not polish.

### 10.1 Interactive keystone removal — this IS the stage test

Judges will want to pick a block and watch it come out. Required flow:

1. Click a block in the 3D view
2. Re-run the LP with that block removed
3. Stream the PyBullet displacement frames into the view
4. Update the Red/Amber/Green colour map from the new solve

Every backend piece already exists; this is wiring, roughly 2 hours. Without it you will be
*describing* a capability on the one gate that is explicitly a *demonstration*.

**Priority: ahead of all other UI work.**

### 10.2 Shoring pins

Render the output of the §5.4 greedy search as placed props in the 3D view, with the
pre-shoring and post-shoring `lambda_max` shown side by side.

### 10.3 Live waveform and force readouts

- Waveform panel: raw channels, with the detected arrival marked per sensor
- Force panel: current `lambda_max`, critical contact, and the 1962 N rescuer load as applied

### 10.4 Probability cloud

Render the residual field from §7.4 as a point cloud or isosurface, not a marker. Confidence must
be visible at a glance.

### 10.5 Airplane-Mode indicator

A large, unambiguous status element showing network state. This is 15 seconds of stage theatre that
directly evidences a 15-point criterion — put it in the demo script.

---

## 11. Routing

Route cost function:

```
cost = w1 * (1 / clearance)
     + w2 * sum(keystone_risk of overhead blocks)
     + w3 * path_length
```

- Clearance via `scipy.ndimage.distance_transform_edt` on the occupancy grid
- Check diagonal moves for corner collisions
- Minimum clearance = rescuer crawl radius (~0.3 m)
- **Return "no feasible route" explicitly** when clearance or risk thresholds cannot be met
  anywhere. A rescue tool that always answers is a rescue tool that lies.

A route can have adequate physical space while passing beneath unstable debris — clearance alone is
insufficient, which is why overhead keystone risk enters the cost.

**Connectivity test first.** Label connected components of free space. If the entry-hole component
and the victim component are not the same component, no crawlable path exists and the system must
report that breaching is required rather than drawing a line through solid concrete.

---

## 12. Offline architecture and P2P sync

### 12.1 Genuine peer-to-peer

The handbook specifies "local peer-to-peer squad sync (Yjs/Automerge over local LAN)".
`y-websocket` is client-server — it works without internet but is not P2P.

`y-webrtc` ships its own signalling server. Run it on the LAN:

```js
new WebrtcProvider('subsurface', ydoc, {
  signaling: ['ws://192.168.1.10:4444'], // private LAN only
  peerOpts: { config: { iceServers: [] } } // no public STUN/TURN
})
```

Data channels are peer-to-peer; only signalling touches the local box. The app removes upstream
public signaling and ICE defaults at build time and rejects non-local signaling hosts. An optional
room passphrase requires a secure browser context (HTTPS or localhost). Persist with `y-indexeddb`.

### 12.2 Test two scenarios separately

| Scenario | Expected result |
|---|---|
| Airplane Mode, single machine | Entire core pipeline runs |
| Isolated LAN, no internet | 2+ real devices synchronize |

**Two browser tabs do not demonstrate multi-device squad sync.** Use a phone and a laptop on one
hotspot with cellular disabled. Record both results in EVAL_REPORT.

### 12.3 Offline packaging

- `pip download -r requirements.lock -d vendor/` — commit the wheels
- Production frontend build (`vite build`) to static assets, **zero CDN references**
- Model checkpoints committed locally
- `make offline-install` script, smoke-tested on a clean clone
- The stage demo runs on **your** laptop in Airplane Mode; cross-platform wheel compatibility is a
  secondary risk. Do not burn hours on it, but do verify the clean-clone path.

---

## 13. Requirement traceability matrix

| Handbook requirement | Module | Metric | Owner |
|---|---|---|---|
| Air-gapped execution | packaging, `sync/` | 0 network calls during eval | M3 |
| 3D localization 2–8 m, −5…−10 dB | `tdoa.py`, `locate.py` | Mean Euclidean error (m) | M1 |
| 0% decoy false alarms | `decoy.py` | FP rate **+ recall** | M1 |
| Buried-life probability cloud | `locate.py`, `ui/` | Residual field rendered | M1 / M3 |
| Keystone identification | `capacity.py` (LP) vs `reference.py` | F1 on held-out seeds | M2 |
| **Live RED keystone removal** | `ui/`, `capacity.py` | Judge clicks block, sim runs | **M3** |
| Residual bearing capacity | `capacity.py`, `defects.py` | Degraded `sigma_c` per contact | M2 |
| FoS >= 2.0 after shoring @ 200 kg | `capacity.py` shoring search | `lambda_max` | M2 |
| **Shoring pins rendered** | `ui/` | Props shown, pre/post `lambda_max` | **M3** |
| **Live waveform / force readouts** | `ui/` | Panels present and updating | **M3** |
| Entry-hole -> victim routing | `voids.py`, `route.py` | Clearance-verified path, or explicit none | M3 |
| Defect classification | `defects.py` | Class accuracy vs procedural labels | M2 |
| **Load/reconstruct supplied scene** | `io/read_scene.py` | Valid `scene.json` from OBJ/PLY/JSON | **M3** |
| **Arbitrary judge-file ingestion** | `io/` | Schema-validated, loud failure | **M3** |
| P2P squad sync | `sync/` | 2-device isolated-LAN sync | M3 |
| Reproducibility | `Makefile` | `make eval` from frozen commit | all |
| Ablation + runtime/memory | `EVAL_REPORT.md` | §4, §5 complete | all |

Rows in bold were added in v3.

---

## 14. Task allocation and schedule

### 14.1 Allocation — 3 developers

| Member | Responsibility |
|---|---|
| **M1** | Signal processing, localization, decoy rejection (all of `part_a/`) |
| **M2** | Physics, keystones, bearing capacity, shoring, defect classification (all of `part_b/`) |
| **M3** | 3D UI, routing, **judge-input adapters**, integration, offline sync, packaging |
| **Shared** | Benchmarks, EVAL_REPORT, THIRD_PARTY, PPT |

M3 is the heaviest seat in v3. If anyone finishes early, they go to M3 — specifically to §10.1.

### 14.2 Schedule — 18 Dec to 19 Dec 07:30 freeze

**Done / in progress · Contracts**
Repo init. `THIRD_PARTY.md` skeleton. The three JSON schemas committed. Organiser message sent (§0.1).

**12:30–14:00 · Stubs**
Each member stubs their modules to emit schema-valid fake data. M3 wires the chain.

**14:00–15:00 · First integration (already)**
Fake data flows end to end; UI renders it.
*If this is not working at 15:00, stop everything and fix it. Nothing downstream matters.*

**15:00–19:00 · Real core, pass 1**
- M1 — `synth.py` heterogeneous forward model; 100 dev + 100 held-out cases
- M2 — `scene.py` with procedural defect assignment; `reference.py` removal sweep -> labels
- M3 — `voxelize.py`, `voids.py`, entry-hole detection, connectivity test, risk-aware A*

**19:00–19:30 · Checkpoint + dinner**
Dev waveforms exist. Keystone labels exist. Routes compute.

**19:30–23:30 · Real core, pass 2**
- M1 — GCC-PHAT + sub-sample interp + closed-form-slowness grid search -> **first error number**
- M2 — `capacity.py` LP with 6-DOF equilibrium and friction cones -> **first lambda_max**
- M3 — **(a) interactive keystone removal (§10.1) first**, then (b) `io/` adapters (§9),
  then (c) probability cloud and Red/Amber/Green overlays

**23:30–00:30 · Second integration**
Real modules, one dev file, start to finish.

**00:30–03:30 · Sleep rotation**
One sleeps, two work. Rotate at 02:00, again at 03:30.
- M1 — decoy features + RandomForest + ROC
- M2 — greedy shoring search; YOLO defect fine-tune
- M3 — shoring pins, waveform and force readouts (§10.2–10.3)

**03:30–05:30 · Third integration + sensitivity runs**
Reference stability sweep (§6.3), velocity-mismatch ablation (§7.2), runtime and memory benchmarks.
M3 tests `io/` against deliberately malformed files.

**05:30–06:30 · Airplane-Mode dress rehearsal**
Wi-Fi physically off. Two blind-style files, **live keystone removal by someone who did not build
it**, 200 kg load check, 2-device isolated-LAN sync.

**06:30–07:30 · Freeze prep**
EVAL_REPORT final numbers. THIRD_PARTY complete. Clean-clone offline install test.

**07:30 · Tag the freeze commit. No code after this point.**

**07:30–08:30 · Two timed PPT run-throughs against the 5-minute limit. Demo script rehearsal.**

---

## 15. Acceptance criteria

| Time | Criterion | Severity |
|---|---|---|
| 15:00 | Fake data traverses the full chain and renders in the UI | **hard gate** |
| 19:30 | Dev waveform set and keystone label set on disk | hard gate |
| 23:30 | One localisation error number and one `lambda_max`, both logged with seeds | hard gate |
| 23:30 | **Judge can click a RED block and see the removal simulate** | **hard gate** |
| 03:30 | Decoy ROC with **recall** reported, not just FP rate | hard gate |
| 05:30 | `io/` parses a malformed file with a readable error, not a crash | hard gate |
| 06:30 | Zero network calls observed in Airplane Mode; 2 physical devices synced | **hard gate** |
| 07:30 | `make eval INPUT=<file>` reproduces the headline number on a clean clone | **hard gate** |

---

## 16. Target numbers for EVAL_REPORT.md

| Metric | Aim for | Gate |
|---|---:|---|
| 3D localization error, −5 dB | < 0.5 m mean Euclidean | — |
| 3D localization error, −10 dB | < 1.0 m mean Euclidean | — |
| Decoy false alarms | 0 / N | **hard fail if > 0** |
| Survivor detection recall | > 0.90 | report always |
| Keystone F1 (held-out seeds) | > 0.80 | — |
| Post-shoring `lambda_max` @ 1962 N | >= 2.0 | **hard fail if < 2.0** |
| Network calls during eval | 0 | **hard fail if > 0** |

Log the seed with every run. Average across the seed count the track requires. Record peak memory,
cold-start and per-input latency (EVAL_REPORT §5).

---

## 17. Scope cuts — take from the top

1. CNN decoy classifier — RandomForest is the deliverable
2. OpenSeesPy verification — PyBullet + LP already satisfy the rubric
3. YOLO defect fine-tune — fall back to procedural defect labels plus documented degradation table,
   declared as a modelling assumption
4. RRT* — plain A* on the voxel grid is sufficient
5. Multipath reflections in the forward model — keep heterogeneous velocity, drop reflections
6. `io/read_scene.py` mesh import — keep the sensor-file adapters, document scene import as
   procedural-only (weakens the "load/reconstruct" claim; cut only if desperate)

**Never cut:** Airplane-Mode proof · interactive keystone removal · recall reported alongside FP ·
the held-out seed split · `make eval` one-command reproducibility.

### 17.1 If you are somehow ahead at 04:00

Add a **macro pre-triage layer** using Landslide4Sense and RescueNet, both named in the handbook's
approved datasets but absent from the mandatory in-scope list. It widens the system from one rubble
pile to a city block — which rubble field to search first. This is the highest-value remaining
*innovation* addition, and innovation is scored separately under rulebook §8.2.

Live piezo/accelerometer input is explicitly optional in the track spec and carries no stated
points. Skip it.

---

## 18. Compliance notes

### 18.1 Rulebook §3.1 vs handbook SDG-03 matrix

These are reconcilable and there is no conflict:

- Handbook SDG-03 matrix: from-scratch training **not required**; local/offline open models allowed
- Rulebook §3.1: built from scratch during the hackathon; pre-existing work must be **disclosed**
- Rulebook §3.2: open-source libraries and tools permitted **with proper citations**

Therefore: `pip install`-able libraries and open weights are permitted, with citation and
disclosure. Forking a donor *application* codebase and wiring a UI onto it is not.

**Library (fine, cite):** pyroomacoustics, ObsPy, SciPy, PyBullet, OpenSeesPy, pathfinding3d,
Open3D/octomap, numpy, scikit-learn, yjs / y-webrtc / y-indexeddb, Three.js.

**Application (use as declared baseline only, do not build on):** LOKI, beampower, QuakeMigrate,
enveloc, Building-Crack-Detection, concreteIn_inpection_VGGF.

**Datasets are not code** — CODEBRIM, CSSC, ESC-50, UrbanSound8K are inputs the handbook names.
Fine-tuning on them yourself is own work. Downloading someone's trained checkpoint is pre-existing
work: permitted for SDG-03, but must be declared.

### 18.2 THIRD_PARTY.md structure

Commit at repo root, link from README. One table: dependency, version, license, one line on what it
does for you. Separately list any pretrained weights with their origin. ~20 minutes of work that
removes an entire category of judging risk.

### 18.3 Rulebook §4.2 — content

Prohibits violent themes and offensive content. For a disaster-rescue UI this is a design note:
keep victim representation abstract — probability clouds, signal confidence, coordinates. No
casualty imagery, no simulated distress audio in the demo. A clinical NDRF-console aesthetic serves
both this clause and the rubric's "unmistakable Red/Amber/Green structural risk clarity".

### 18.4 Integrity

Never fabricate results, hardcode judge outputs, ship lookup tables keyed to stage inputs, tune on
blind data, or claim that simulated structural results establish real-world rescue safety.

---

## 19. Q&A preparation

**"Why is your localizer not just LOKI?"**
Traveltime-stacking grid search implemented ourselves; Grigoli et al. cited as the method
reference; their package run only as a declared comparison baseline.

**"How do you know your keystone labels are right?"**
Brute-force removal sweep in the physics engine, seeded and reproducible — computed, not asserted.
Prediction uses a different formulation (LP static admissibility) from the reference (rigid-body
dynamics), evaluated on held-out seeds, with sensitivity to timestep and friction reported.

**"Is your FoS a real engineering Factor of Safety?"**
It is a lower-bound limit-analysis load multiplier on the 1962 N rescuer live load, with dead loads
retained in the equilibrium model, under linearised Coulomb friction and defect-degraded contact
capacity. Conservative by the static theorem of plasticity. Convention stated in EVAL_REPORT §3.

**"Your decoy gate rejects everything, doesn't it?"**
Survivor recall is reported alongside false-alarm rate, with the full ROC. [Quote your numbers.]

**"Can it detect an unconscious person?"**
No. It detects a sound-producing source, not a heartbeat. Stated as a limitation, not hidden.

**"Does this prove the rubble is safe to enter?"**
No. It is a simulated decision-support tool with documented modelling assumptions and displayed
uncertainty. It does not establish real-world structural safety.

---

## 20. The three things that decide the score

1. The **LP equilibrium formulation** in `capacity.py` (§5) — 30 points
2. **Sub-sample interpolation** in `tdoa.py` (§7.1) — largest single lever on Part A error
3. **Interactive keystone removal** in the UI (§10.1) — it is the live stage test

Stop planning. Start coding.
