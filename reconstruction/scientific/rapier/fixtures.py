"""Synthetic rigid-body scenes with expected outcomes derived from their geometry and masses.

Every scene is labelled SYNTHETIC_BENCHMARK. They check the software's physics, not a real structure.
Expected outcomes are stated from geometry before the simulation runs:
- Two piers carry a slab whose centre lies between them, so the structure is stable.
- Removing one pier leaves the slab's centre of mass outside the remaining pier, so it tips and falls.
- A block on the ground with no contact to the slab is removed without moving the slab.
- A block placed 0.35 m above the slab falls during settling, so the initial state is unstable.
"""

from __future__ import annotations

import math


def _box(oid, otype, center, dims, *, fixed=True, mass=None, friction=0.6, quat=(0.0, 0.0, 0.0, 1.0)):
    return {
        "id": oid,
        "type": otype,
        "position": list(center),
        "rotation": list(quat),
        "dimensions": list(dims),
        "provenance": "SYNTHETIC_BENCHMARK",
        "verification_status": "UNVERIFIED",
        "material": "benchmark material",
        "density_kg_m3": None,
        "mass_kg": mass,
        "friction": friction,
        "fixed": fixed,
        "support_conditions": ["ground"] if fixed else [],
        "source_images": [],
        "notes": "synthetic physics benchmark geometry",
    }


def _contract(scene_id, objects):
    return {
        "contract": "SUBSURFACE.structural_scene",
        "contract_version": "1.0",
        "scene_id": scene_id,
        "scene_revision": 0,
        "scale": {"status": "OPERATOR_ESTIMATED", "reason": "synthetic benchmark; metres by construction"},
        "source_cloud_sha256": None,
        "analysis_mode": "SYNTHETIC_BENCHMARK",
        "units": "m",
        "regions": [],
        "evidence": [],
        "objects": list(objects),
        "scientific_results": "NOT_COMPUTED",
        "limitations": ["Synthetic benchmark; not validation against a real structure."],
    }


def _slab_on_piers(extra=()):
    objs = [
        _box("PIER-L", "column", (-1.5, 0.0, 0.5), (0.6, 0.6, 1.0), fixed=False, mass=2000.0),
        _box("PIER-R", "column", (1.5, 0.0, 0.5), (0.6, 0.6, 1.0), fixed=False, mass=2000.0),
        _box("SLAB", "slab", (0.0, 0.0, 1.15), (4.0, 2.0, 0.3), fixed=False, mass=1500.0),
    ]
    return _contract("SYNTH-SLAB-ON-PIERS", objs + list(extra))


def stable_structure():
    """Two piers under a slab. Nothing moves during settling."""
    return _slab_on_piers()


def critical_pier():
    """Removing PIER-L leaves the slab's centre outside PIER-R, so the slab tips and falls."""
    return _slab_on_piers(), "PIER-L"


def non_supporting_block():
    """A block on the ground, clear of the slab. Removing it must not move the slab."""
    chair = _box("CHAIR", "rubble_block", (0.0, 2.0, 0.2), (0.4, 0.4, 0.4), fixed=False, mass=60.0)
    return _slab_on_piers([chair]), "CHAIR"


def initially_unstable():
    """A 0.5 m block floating 0.35 m above the slab falls during settling."""
    floater = _box("FLOATER", "rubble_block", (0.0, 0.0, 1.3 + 0.25 + 0.35), (0.5, 0.5, 0.5), fixed=False, mass=80.0)
    return _slab_on_piers([floater])


def rotated_block():
    """A 45-degree block resting on the ground. Its centre must settle at half its height, and its yaw must hold."""
    q = (0.0, 0.0, math.sin(math.radians(22.5)), math.cos(math.radians(22.5)))
    block = _box("ROT", "rubble_block", (0.0, 0.0, 0.3), (0.6, 0.6, 0.6), fixed=False, mass=50.0, quat=q)
    return _contract("SYNTH-ROTATED-BLOCK", [block])


def missing_mass():
    """A dynamic block with no mass or density. Physics must refuse, not invent a mass."""
    block = _box("NOMASS", "rubble_block", (0.0, 0.0, 0.3), (0.6, 0.6, 0.6), fixed=False, mass=None)
    block["density_kg_m3"] = None
    return _contract("SYNTH-NO-MASS", [block])
