# Final Completion Report: Rescue Mode Phase 2 (partial)

Status: **partial completion**. The verified P0 pieces are listed below. Items not listed as verified are not done, and nothing in this report should be read as a certified or safe result.

Branch: `feat/rescue-phase2` (based on `origin/integration/sub-surface-final` at `11200f4`, which contains the merged Rescue Mode PR #2).
Commits on this branch: `8626664` (Phase 2 calibration and annotation), plus the commit that adds geometric contact checks, editable block positions, and the friction rule (see `git log`).

## Verified

| Area | Result | Evidence |
|---|---|---|
| Operator two-point scale calibration | Working. Scale is labelled OPERATOR-ESTIMATED, "not a verified measured scene". | Browser run on the real photo `03-partial-rc-collapse-izmir-2020.jpg` (test distance declared by the script, not a measurement). |
| Block annotation (dimensions, centre, mass/density, friction, material, support, bearing limit) | Working. Blank properties stay missing and block the run. Friction is required for every block, because the backend requires it for any body in contact. | UI unit tests; browser run. |
| Geometric support-contact pre-check | Working. A declared support that is not touching (vertical gap above 0.05 m) or does not overlap in plan is flagged, and the run is blocked. | UI unit tests (floating slab, off-plan slab, unplaced support). |
| Editable block positions (X, Y, Z in metres) | Working. Editing a position clears the previous assessment. | Code path reviewed; covered by build, not by a browser test. |
| Backend load assessment, geometrically consistent slab on column | `OK`, entry multiplier 17.98. Rapier cross-check gives 14,715 N on the contact, equal to 1500 kg × 9.81 m/s². | `verify_hypothesis_backend.py` against `/api/reconstruction/scientific/load-assessment` on 8010. Output: `hypothesis-backend.json` in the scratchpad. |
| Backend, slab floating 0.5 m above its support | `INFEASIBLE`. The contact is excluded because there is no horizontal face contact. The UI pre-check flagged the same problem. | Same run. |
| Backend, slab with no declared mass | `NOT_COMPUTABLE`, with `mass_or_density` listed for SLAB-1. | Same run. |
| Synthetic benchmark (slab on piers, 200 kg and 350 kg) | 8,493.7 kg and 8,343.7 kg additional-capacity figures, as before. | `e2e_rescue.py` (see the e2e section below). |

## Not done (blockers and deferrals)

- **P0 candidate rescue route for hypotheses:** not integrated. The Rescue dashboard shows NOT ASSESSED. A route needs operator-declared free corridors, which are not yet collected.
- **P0 critical-block removal simulation and P0 shoring in Rescue Mode:** not exposed. The backend endpoints exist (`/removal`, `/removal/reassess-structural`, `/shoring-evaluation`), but no UI was built or tested in this session.
- **P0 unified dashboard, and 1920×1080 and 1366×768 layout tests:** not done.
- **P0 full offline verification with external network disabled:** not done. Offline is only verified with `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` plus the browser network-request check. `OFFLINE_ASSETS.md` is a teammate file and was not changed.
- **P1 CODEBRIM defect CNN:** **MODEL UNAVAILABLE.** `models/defect_cnn/checkpoints/best.pt` is gitignored and is not present in any worktree on this machine. `/api/health` reports `model_available: false`. No substitute checkpoint was used.
- **P1 acoustic localization:** backend exists and is unchanged. The Rescue UI integration was not done, and no new acoustic evaluation was run this session. Earlier reported baseline (about 3.33% candidate recall and 7.67% decoy false-positive rate) is not re-verified here.
- **P1 LAN synchronization:** no `feat/offline-lan-sync` branch exists in the remote (`git branch -r` lists none). Not started.
- **P1 OpenSeesPy and CivilEngPy:** not installed and not evaluated. Installing a new dependency needs your approval first. No slab benchmark was run, so no bending, shear, or punching claim is made.
- **Merge:** nothing merged. Not merged to `main`, not merged to the integration branch. A PR is pending your approval.

## Verification runs

- UI unit tests: `node --test test/*.test.js` → 142 pass, 0 fail (run after the final UI change).
- Frontend production build: `npx vite build` succeeds.
- Backend tests: `pytest server/tests reconstruction models/defect_cnn/tests -q` → **389 passed, 3 skipped, 0 failed** (about 39 min on this CPU).
- End-to-end browser run (`e2e_rescue.py`, Chrome, port 8010): **17/17 checks pass**, 0 console errors, 0 bad responses, 0 external requests. Covers the synthetic benchmark (8,493.7 kg at 200 kg; 8,343.7 kg at 350 kg) and the real-photo path (98,272 points; hypothesis refused without calibration).

## Scientific limits (unchanged)

- A single photograph gives relative depth. Scale comes only from one operator-entered distance.
- Blocks, masses, friction, and contact limits are operator declarations, not measurements.
- Results are rigid-block equilibrium of declared bodies. They are not reinforced-concrete bending, shear, or punching assessments.
- Unknown space is never free. No route is certified safe.
- The photographed structure is not claimed to match the hypothesis scene.

## Final sprint update (2026-12-19)

- **Integration:** `feat/rescue-phase2` fast-forwards `integration/sub-surface-final` (no conflicts; the integration branch was an ancestor). Teammate branches not changed. Not merged to `main`.
- **Candidate route for operator hypotheses:** NOT integrated in Rescue Mode. Reached through the Advanced "Candidate rescue route" button (existing route planner, its own scene). The Rescue hypothesis is not transferred.
- **Critical blocks, removal, shoring:** NOT built into Rescue Mode. Reached through the Advanced "Assess critical blocks", "Evaluate shoring" buttons (existing tools, their own scenes).
- **Acoustic:** "Detect possible survivor" opens the existing Advanced Life Detection module. Candidate only; no new experiments; earlier limitations stand (recall about 3.33% and decoy false-positive rate 7.67% on the heterogeneous synthetic baseline, not re-run).
- **CNN:** MODEL UNAVAILABLE (checkpoint absent; health endpoint reports `model_available: false`).
- **Verification after the final change:** 17/17 browser checks pass (0 console errors, 0 bad responses, 0 external requests). UI tests 142/142. Backend unchanged since the full run (389 passed, 3 skipped, 0 failed).
- **Not done:** a run with the network physically disconnected; 1920×1080 and 1366×768 layout checks; LAN synchronization; OpenSeesPy/CivilEngPy (deferred, not installed).
