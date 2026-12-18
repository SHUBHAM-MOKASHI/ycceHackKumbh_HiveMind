# Keystone predictor evaluation (LP vs removal simulation)

**What this measures:** agreement of the rigid-equilibrium LP keystone predictor with the PyBullet single-block removal test.  
**What it is not:** not validated against physical ground truth; both are models of synthetic scenes.

Scenes evaluated: 40 (excluded: 0); blocks: 280; reference labels: {'KEYSTONE': 59, 'SAFE_UNDER_TEST': 212, 'INCONCLUSIVE': 9}; mu = 0.7.

| Subset | TP | FP | FN | TN | Precision | Recall | F1 | Accuracy |
|---|---|---|---|---|---|---|---|---|
| all | 59 | 0 | 0 | 212 | 1.000 | 1.000 | 1.000 | 1.000 |
| a_frame | 21 | 0 | 0 | 109 | 1.000 | 1.000 | 1.000 | 1.000 |
| v_shape | 38 | 0 | 0 | 103 | 1.000 | 1.000 | 1.000 | 1.000 |

Positive class = KEYSTONE. INCONCLUSIVE reference rows are excluded.

No disagreements on the evaluated blocks.

## How to read this result

Agreement is perfect on these scenes, but the scenes make it easy. Do not read it as a
predictor accuracy.

* **Mostly obvious cases.** 58 of 59 reference keystones are walls (V-shape, 38) or supports
  (A-frame, 20) carrying a slab; one is a debris block. Slabs and debris resting on top are almost
  always safe to remove in both models.
* **No borderline cases.** The smallest reference keystone displacement is 0.170 m and the largest
  SAFE_UNDER_TEST displacement is 0.00045 m, far from the 0.05 m threshold on both sides. Nothing
  tests behaviour near the threshold.
* **Two generators only** (V-shape and A-frame, seeds 0–19 each, default parameters), both settled
  in the same engine. Real rubble with irregular contacts, crushing or interlocking is not covered.
* **Inconclusive scene.** All 9 INCONCLUSIVE rows come from one scene (v_shape seed 17), where the
  control run drifted more than 1 cm, so the removal test could not be judged. The LP predicted
  KEYSTONE for its walls and slabs and returned ERROR for `debris_04`; these rows are excluded.

What it does show: on these generator families the quick LP check (milliseconds per block) gives
the same keystone answer as the full removal simulation (about 1–3 s per block). The LP is therefore
a reasonable fast screen there, with the simulation kept as the reference. A harder benchmark with
borderline geometry and more scene families is still needed before claiming more.

## Reproduce

```bash
# settled scenes: one folder per scene with scene_settled.json (part_b.scenes sweep output)
D:/venvs/subsurface/Scripts/python.exe -m part_b.eval.keystones <sweep_dir> keystone_eval.json --md keystone_eval.md
```

Run on 2026-12-19 over 40 scenes (280 blocks), wall time 178 s, with the image matcher using 10
cores at the same time.
