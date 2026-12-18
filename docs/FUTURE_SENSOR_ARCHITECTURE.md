# Future Sensor Architecture & Hybrid Deployment Concept

> **Status:** Architecture & Planning Document (Not Implemented in Hackathon MVP)
>
> This document defines the target real-world hybrid sensor architecture for **SUB-SURFACE** and strictly separates **what is implemented in the current hackathon MVP** from **proposed future hardware, firmware, and contract capabilities**.
>
> **Important:** UWB ranging, automatic BIM reconstruction, live physical sensor drivers, and field-tested deep-buried detection depth are **not implemented** in this codebase.

---

## 1. Implemented MVP vs. Proposed Future Capabilities

| Capability | Current Hackathon MVP (`ui/`, `part_a/`, `part_b/`, `routing/`) | Proposed Future Real-World Architecture |
|---|---|---|
| **Sensor input** | File-based ingestion (multi-channel WAV, CSV, NPY/NPZ) + sidecar JSON/CSV sensor coordinates (`io/read_sensors.py`, `io/read_positions.py`) | Hybrid live acquisition: portable rescue-deployed array + surviving pre-installed structural nodes |
| **Sensor identity** | Positional index (`0..N-1`) or `sensors[]` coordinates in `scene.json` / `detection.json` | Permanent unique hardware IDs (`sensor_id`) bound to waveform channels and optional BIM coordinates |
| **Sensor availability** | Assumes uploaded channels correspond to active sensors; fails loudly (`NOT COMPUTABLE`) if data is missing or malformed | Explicit per-sensor availability states (`active`, `unreachable`, `degraded`, `unknown`) without conflating unreachable with destroyed |
| **Position source & uncertainty** | User/fixture-supplied coordinates `[x, y, z]` with optional jittered synthetic benchmarks | Validated current coordinates `[x, y, z]` with position uncertainty radius/covariance and optional original pre-disaster installation coordinates |
| **Relocalization** | Manual measurement / sidecar coordinate entry | Post-disaster UWB / total-station / SLAM-assisted relocalization where line-of-sight or RF penetration permits |
| **Geometry source** | Procedural rubble (`part_b/scene.py`) or uploaded mesh/block-list (`io/read_scene.py`) | Optional pre-disaster BIM baseline + post-disaster LiDAR / photogrammetry / GPR surface & void acquisition |
| **Detection output** | 3D TDOA residual likelihood cloud + `SURVIVOR CANDIDATE` / `DECOY REJECTED` / `NO SOURCE` / `NOT COMPUTABLE` + R1–R5 rules | Same honest decision enum; explicit `insufficient_sensor_data` and `uncertain_sensor_positions` degradation reasons |
| **Routing output** | Voxelized void connectivity + risk-aware A* candidate path, or explicit `NO_FEASIBLE_ROUTE` / `BREACH_REQUIRED` | Same candidate-route framing; unknown geometry explicitly separated from confirmed traversable space |

---

## 2. Hybrid Sensor Architecture

The real-world SUB-SURFACE deployment model combines two complementary sensor tiers so rescue teams are never dependent on pre-installed building instrumentation alone:

### 2.1 Pre-Installed Building Sensors (Optional Tier)
- **Permanent Unique IDs:** Each embedded or surface-mounted structural node carries a permanent, factory-provisioned unique identifier (e.g., `BLDG-N04-F2-01`) persisted in non-volatile memory and logged in building maintenance records.
- **Optional Original BIM Association:** When available, a building's pre-disaster BIM or structural CAD model maps each `sensor_id` to its nominal installation coordinates `original_pos: [x, y, z]` and structural member ID.
- **Post-Disaster Reality:** Collapse displaces, rotates, buries, or severs pre-installed nodes. Therefore, **original installation coordinates must never be treated as current post-disaster coordinates without explicit post-disaster validation**.

### 2.2 Portable Rescue-Deployed Sensor Fallback (Primary Field Tier)
- **Rapid Surface Deployment:** First responders deploy 6–8+ portable geophone/piezo-seismic and acoustic sensors across the accessible rubble surface, spaced at least as wide as the target search depth to preserve TDOA aperture.
- **Self-Contained Operation:** The portable array operates independently of any building power, cellular network, or pre-installed infrastructure, ensuring full functionality at uninstrumented sites or when pre-installed nodes are destroyed or unreachable.
- **Hybrid Fusion:** Surviving pre-installed nodes that remain reachable and pass position validation can be fused with the portable surface array to improve depth aperture (especially if surviving nodes sit deeper within the collapse).

---

## 3. Local Synchronized Waveform Acquisition

TDOA localization at concrete/rubble wave velocities (~300–3500 m/s) requires sub-millisecond timing accuracy across channels:
- **Portable Array:** Wired or hardware-PPS/PTP-synchronized multi-channel DAQ sampling at `>= 48 kHz` (`float32[n_sensors, n_samples]`), eliminating clock drift between portable channels.
- **Hybrid Pre-Installed + Portable Nodes:** If surviving wireless pre-installed nodes are integrated, they require local time-synchronization beacons (e.g., IEEE 802.15.4 / UWB timestamping or PPS sync) or explicit clock-offset calibration. Channels with unverified synchronization must be flagged as `uncertain` or excluded from TDOA cross-correlation.
- **Waveform-to-Sensor Binding:** Every waveform channel must map explicitly to a `sensor_id` rather than relying on implicit array order, so missing or dropped channels never silently shift coordinates onto the wrong sensor.

---

## 4. Post-Disaster Sensor Relocalization & UWB Feasibility

### 4.1 Relocalization Requirement
Pre-installed sensors shift during collapse. Before a surviving pre-installed sensor's waveform can be used in 3D TDOA localization, its **current** post-disaster position `current_pos` must be estimated and validated relative to the rescue team's local rubble coordinate frame.

### 4.2 UWB Feasibility and Through-Concrete Limitations
Ultra-Wideband (UWB, IEEE 802.15.4a/z) is a candidate technology for short-range relative ranging between portable surface anchors and surviving embedded nodes, **subject to severe physical constraints**:
- **Attenuation & Multipath:** Reinforced concrete, rebar cages, wet masonry, and air-concrete interfaces cause heavy RF attenuation, pulse dispersion, and non-line-of-sight (NLOS) multipath bias.
- **Ranging Bias:** NLOS propagation through rubble delays the first-arriving RF path, producing positive range bias (overestimating distance) that degrades 3D trilateration.
- **No Guarantee of Fix:** Deeply buried nodes behind thick reinforced slabs or metal decking may be completely unreachable via UWB or yield unacceptably high position uncertainty.
- **Fallback:** When UWB ranging is unavailable or fails geometric dilution of precision (GDOP) / residual checks, the node's `current_pos` remains `unknown` (or `uncertain`), and the localization solver must rely on the portable surface array whose coordinates are directly surveyed (e.g., tape/laser/total-station/SLAM on the rubble surface).

---

## 5. Failure Modes, Power, Communication & Uncertainty

### 5.1 Backup Power and Local Communication Limitations
- Pre-installed nodes rely on finite battery/supercapacitor backup if mains power is lost during collapse.
- Local wireless links (sub-GHz, 2.4 GHz, UWB) face severe shadowing in collapsed reinforced concrete; mesh routing may partition.
- **Air-Gapped Constraint:** All field communication between sensors, DAQ, and the rescue console must remain strictly local (wired, LAN, or local RF) with zero reliance on internet or cloud services.

### 5.2 Sensor Destruction vs. Communication Failure
- **Critical Distinction:** An unreachable sensor must **never** automatically be classified as physically destroyed.
- A sensor may be `unreachable` due to RF shielding, severed cable, depleted backup battery, or local interference while remaining physically intact (or vice versa).
- The console must represent availability explicitly (`active`, `unreachable`, `degraded`, `unknown`) and avoid inferring physical destruction without direct evidence.

### 5.3 Position Uncertainty & Visualization Rules
- **Validated Coordinates Only:** 3D sensor markers may only be rendered at **validated current coordinates**.
- **No Unknown Markers at Origin or Old BIM Coords:** A sensor with unknown current position must not be rendered as an accurate 3D marker, and original installation coordinates must not be substituted for current coordinates without validation.
- **Uncertainty Representation:** When `position_uncertainty_m` is supplied, the UI and solver must surface it (e.g., uncertainty sphere/ring or text readout) and propagate it into detection confidence/computability.

---

## 6. Detection & Geometry Acquisition Limitations

### 6.1 Deep Buried-Source Detection Limitations
- **Acoustic/Seismic Attenuation:** High-frequency knocking/tapping attenuates rapidly across concrete-air-rubble interfaces. Deeply buried or weakly coupled sources may fall below the noise floor.
- **Sound-Producing Source Only:** The system detects **sound-producing sources** (tapping, scratching, vocalization), not heartbeats or unconscious casualties.
- **No Detection != No Survivors:** `NO SOURCE` or `NOT COMPUTABLE` must never be interpreted or presented as "no survivors present." Further search and secondary methods are always required.

### 6.2 Additional Geometry Acquisition Requirements
- **Sensors Alone Are Insufficient:** Sensor coordinates alone cannot determine rubble block geometry, contact stability, structural load paths, or extraction crawlspace clearance.
- **Required Geometry Inputs:** Structural analysis (`part_b`) and extraction routing (`routing/`) require validated post-disaster 3D rubble geometry (e.g., LiDAR scan, photogrammetry mesh, or surveyed block model), optionally informed by pre-disaster BIM.
- **Unknown vs. Traversable Space:** Areas not observed by geometry acquisition must be treated as **unknown geometry**, never as confirmed traversable void space. Candidate extraction routes must always be labeled as **candidate routes requiring engineer review**, never guaranteed safe routes.

---

## 7. Proposed Schema Extensions (For Teammate Approval)

> **Note:** Existing shared schemas (`schemas/`) are owned by Sneh and Shub and must not be modified unilaterally. The table below documents the compatibility gap between the current MVP contracts and the hybrid sensor architecture for team review.

| Area | Current MVP Contract | Gap for Hybrid Sensor Architecture | Proposed Extension (Optional / Backward-Compatible) |
|---|---|---|---|
| **Sensor Identity** | Implicit index in `sensors[]` | No permanent `sensor_id` | Add `sensor_id: string` on each sensor object |
| **Deployment Type** | Not represented | Cannot distinguish portable vs. pre-installed | Add `deployment_type: "portable" \| "pre_installed"` |
| **Availability State** | Implicitly assumed active | Cannot represent unreachable/degraded sensors | Add `availability: "active" \| "unreachable" \| "degraded" \| "unknown"` (and optional `status_reason: string`) |
| **Coordinates & Validity** | Single `pos: [x, y, z]` | Cannot separate original BIM pos from validated current pos | Keep `pos` for validated current position (nullable if unknown); add `original_pos?: [x, y, z]`, `pos_valid?: boolean`, `position_uncertainty_m?: number` |
| **Waveform Mapping** | Channel index `0..N-1` | Cannot bind arbitrary channels to `sensor_id` | Add `channel_sensor_ids?: string[]` in `detection` / upload metadata |
| **Detection Failure Context** | `decision` + `reason` | Existing enum (`SURVIVOR CANDIDATE`, `DECOY REJECTED`, `NO SOURCE`, `NOT COMPUTABLE`) is sufficient; sub-reasons helpful | Keep `decision` enum unchanged; optionally populate `failure_code?: "INSUFFICIENT_SENSOR_DATA" \| "UNCERTAIN_SENSOR_POSITIONS" \| "FURTHER_SEARCH_REQUIRED"` alongside `reason` |
