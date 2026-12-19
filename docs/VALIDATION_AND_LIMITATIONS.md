# Validation status and limitations (Part B)

Measured results are in `EVAL_REPORT.md`. This page says what kind of evidence each result is
and what it cannot support.

## What each result is validated against

| Output | Reference used | Validated against reality? |
|---|---|---|
| Defect CNN labels | CODEBRIM held-out test split (grouped, leakage-checked) | No: dataset images, not field inspection |
| Scene geometry (generated) | generator parameters | n/a: synthetic |
| Scene geometry (imported) | the uploaded file, approximated by boxes | No: depends on the file |
| Settling, removal, keystones | PyBullet rigid-body simulation | No |
| Keystone LP screen | removal simulation (F1 1.0 on easy synthetic scenes) | No |
| Rigid-equilibrium FoS (λ) | LP with stated μ and contact model | No |
| Bearing / material FoS | — | NOT_ASSESSABLE without sourced strength |
| FEM member check | — | UNAVAILABLE |
| Shoring | removal simulation with props as rigid boxes | No |
| Voids / openings | analytic truth of unsettled generated scenes (volume error −1.5 % to −3.3 %) | No |
| Opening depth / accessibility | — (unit tests on a tunnel of known size) | No |
| Routes | geometric re-check of the path (collisions, clearance every 5 cm) | No |

## Known modelling limits

* **Rigid blocks.** No cracking, crushing, yielding or reinforcement; a broken slab must be given as
  separate blocks.
* **Box geometry.** Generated and imported blocks are boxes; contacts are box-on-box.
* **Friction** μ = 0.7 (ASSUMED) everywhere unless supplied.
* **Keystone threshold** 0.05 m net displacement and the 1 cm baseline-drift rule are choices, not
  calibrated values. The benchmark scenes contain no borderline cases.
* **LP vs simulation** disagree on most shoring configurations (37 of 72 in the benchmark); the
  simulation decides, and neither is a physical test.
* **Props** are rigid, vertical, floor-fixed, 0.3–3.0 m, with no rated capacity: capacity and
  utilisation are NOT_ASSESSABLE.
* **Simulated scan** is an idealised line-of-sight model, not a LiDAR noise model.
* **Accessibility** uses a 0.3 m rescuer radius and a 1.2 m support rule (ASSUMED); the upper parts
  of tall cavities are excluded by that rule.
* **Routes** start outside an opening and may enter through a different one; use the opening's own
  status to judge that opening.
* **Part A** has a local MVP for WAV/NPY/NPZ/CSV waveforms and sensor-position JSON/CSV. It uses
  GCC-PHAT, multilateration and a rule gate; it has no real-file calibration or real-world
  validation. Route targets remain SYNTHETIC or MANUAL until a validated local detection is available.

## Needed before any field use

1. Surveyed geometry of real collapses, segmented into individual members.
2. Measured or sourced material strengths and friction coefficients.
3. Physical removal and shoring experiments to calibrate the threshold and the rigid-body results.
4. Real sensor scans to test void extraction and the observation model.
5. Rated shoring equipment data.
6. Review of every output by a qualified structural engineer. Nothing here is a certified design or
   a safety approval, and the system is not production-ready.
