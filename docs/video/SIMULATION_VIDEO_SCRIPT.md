# SUB-SURFACE: animated explainer, script

**Format:** 2D animation, 1280 × 720, about 2 min 20 s. Captions are burned in; the narration below can be
recorded as a voice-over.
**Files:** `sub_surface_story.html` (the animation, plays in any browser, with a scrubber) and
`sub_surface_story.mp4` (rendered from the same animation).

> **Honesty note shown in the video:** the sensor "hive mind" (embedded building sensors that survive the
> collapse and relay messages neighbour to neighbour) is a **proposed concept**. Today's prototype runs
> the Part A localisation and false-alarm rules on uploaded sensor recordings, and runs Part B
> (keystones, voids, routes, shoring) in simulation. All numbers in the video are illustrative.

---

| # | Time | Picture | Caption / narration |
|---|---|---|---|
| 1 | 0:00–0:07 | Title card | **SUB-SURFACE: finding and reaching a survivor under rubble.** A concept animation of Part A (life detection) and Part B (structural analysis and safe route). |
| 2 | 0:07–0:17 | A four-storey building in cross-section. Small sensor dots are embedded in its floors and columns. Faint lines join neighbouring sensors. | "This building has small vibration sensors built into its floors and columns. Each sensor can talk to the sensors next to it." |
| 3a | 0:17–0:25 | The ground shakes and the building collapses. The left floor slab cracks and leans against the standing column. The rest falls into a pile. | "An earthquake hits and the building collapses." |
| 3b | 0:25–0:33 | A person appears trapped in the triangular void under the leaning slab. Sensors fail one by one (grey with ✕) until half are dead. | "A person is trapped in a void under a leaning slab. About half of the sensors are destroyed, but the other half still work." |
| 4 | 0:33–0:45 | The victim taps. Rings spread through the rubble. Each live sensor flashes as the ring reaches it, and shows its arrival time. | "The survivor taps on the concrete. The vibration spreads through the rubble. The closest sensors feel it first, and each one records the exact time it arrived." |
| 5a | 0:45–0:57 | The rescue base (gateway) arrives at the edge. A beacon spreads from the base, sensor to sensor. Each sensor lights up with its hop count and an arrow to its **parent**, the neighbour it heard first. | "The surviving sensors act as a hive mind. The rescue base sends a beacon. It hops from sensor to sensor, and each sensor remembers which neighbour it heard first: its parent. Together they form a tree that leads back to the base." |
| 5b | 0:57–0:68 | Message packets travel from the sensors that felt the tap, hop by hop along parent arrows, around the dead sensors, to the base. | "Each sensor that felt the tap sends its timing report to its parent. The parent forwards it, and so on, hop by hop around the dead sensors, until it reaches the base." |
| 6 | 1:08–1:17 | At the base, the parent chains are traced backwards (yellow) to the four sensors that heard the tap first. They glow as the **target cluster**. | "At the base, we trace the parent chains backwards to the sensors that heard the tap first. Those are the sensors closest to the victim: the target cluster." |
| 7a | 1:17–1:28 | For each pair of cluster sensors, a curve of equal time difference appears. The curves cross at one point. A crosshair and an uncertainty ellipse shrink onto the victim. | "Each pair of sensors gives a time difference, and every time difference draws a curve. Where the curves cross is the survivor. That's Part A's localisation (TDOA)." |
| 7b | 1:28–1:38 | A generator on the surface hums. The R4 check flags it as a pure tone, so it is DECOY_REJECTED. Then the five checks R1–R5 tick green for the tap, and the result is SURVIVOR_CANDIDATE with an estimated depth. | "Five physics checks guard against false alarms. A generator's hum is a pure tone, so it is rejected. The tap passes all five checks: it is a survivor candidate, about 2.6 m under the rubble surface." |
| 8a | 1:38–1:46 | **Part B.** Sensors fade out and the debris is analysed. Each block is removed in simulation, one at a time. Removing the standing column drops the slab onto the void, so the column turns RED (keystone). The leaning slab turns AMBER and the loose pile GREEN. | "Part B asks: what is holding this up? Each block is removed in simulation. If removing it brings others down, it's a keystone, shown red. Never touch those." |
| 8b | 1:46–1:51 | The void is filled in cyan. The crack in the slab gets a green ring: **opening 0.7 m, PASSABLE**. | "We map the empty spaces and the openings into them. This crack is wide enough for a rescuer." |
| 8c | 1:51–2:00 | A* search cells spread from the surface, through the crack, towards the victim. Then the route is drawn as a tube with a clearance band, and it stays away from the red keystone. | "The route planner searches only through open, supported space with clearance for a rescuer, keeps away from keystones, and checks the final path for collisions." |
| 8d | 2:00–2:03 | An orange shoring prop is placed under the leaning slab. | "A shoring prop is added under the slab, so the void stays open even if the rubble shifts." |
| 9 | 2:03–2:12 | A rescuer crawls along the route to the victim. Contact is made. | "The rescue team follows the candidate route and reaches the survivor." |
| 10 | 2:12–2:20 | End card: the pipeline, sensors → hive-mind relay → localisation → keystones → voids → safe route, plus the honesty note. | "SUB-SURFACE: offline, on one laptop. Concept animation; every real decision needs an engineer's review." |

## How each scene maps to the code

| Scene | What it shows | Status in the repository |
|---|---|---|
| 2, 5, 6 | Embedded sensors, neighbour-to-neighbour relay, parent tree, back-tracking | **Proposed** (see `docs/FUTURE_SENSOR_ARCHITECTURE.md`); not implemented |
| 4, 7a | Arrival times, then TDOA localisation | **Implemented**: `part_a/tdoa.py` (GCC-PHAT), `part_a/locate.py` |
| 7b | False-alarm checks R1–R5 | **Implemented**: `part_a/decoy.py` |
| 8a | Keystones by removal simulation | **Implemented**: `part_b/physics/` (PyBullet) and the LP in `part_b/capacity/` |
| 8b | Voids and openings | **Implemented**: `part_b/voids/` |
| 8c | A* route with clearance | **Implemented**: `part_b/routing/` |
| 8d | Shoring props | **Implemented** in simulation: `part_b/capacity/` (shoring) |

## Re-rendering the video
1. Open `sub_surface_story.html` in a browser. Press **Space** to play or pause, or drag the bar to scrub.
2. To render the MP4, use the capture script (`render_video.mjs` and `frames_to_mp4.py` in this folder).
   It steps the animation frame by frame at 30 fps in headless Edge, then OpenCV writes the MP4.
