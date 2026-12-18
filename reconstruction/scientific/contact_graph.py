"""Contact and support graph from actual physics contacts.

Three kinds of relation are kept apart:
- GEOMETRIC_CONTACT: two bodies touch in the settled state, with no modelled load.
- MODELLED_LOAD_TRANSFER: the settled solver carries a positive normal force between the bodies. The
  direction (lower to upper) comes from the settled poses. The load is modelled, not measured.
- UNVERIFIED_SUPPORT_HYPOTHESIS: a declared support_conditions entry with no modelled load path. Such
  entries are never promoted to verified supports.

Verified supports are never inferred from photos, and a geometric contact is never reported as support.
"""

from __future__ import annotations

from collections import defaultdict

from .contracts import ScientificError


def build(scene, sim: dict) -> dict:
    """sim: a settled-state result from rapier.simulate(scene, remove_id=None, ...)."""
    edges = []
    for c in sim["initial_contacts"]:
        a, b = c["objects"]
        load = bool(c.get("load_transferring"))
        lower, upper = c.get("lower_body"), c.get("upper_body")
        kind = "MODELLED_LOAD_TRANSFER" if load else "GEOMETRIC_CONTACT"
        edges.append({
            "objects": [a, b],
            "kind": kind,
            "normal_force_N": c.get("normal_force_N"),
            "normal": c.get("normal"),
            "position_m": c.get("position_m"),
            "lower_body": lower if load else None,
            "upper_body": upper if load else None,
        })

    load_pairs = {tuple(sorted(e["objects"])) for e in edges if e["kind"] == "MODELLED_LOAD_TRANSFER"}
    hypotheses = []
    for oid, obj in scene.objects.items():
        for cond in obj.support_conditions:
            if cond == "ground":
                matched = any(p == tuple(sorted((oid, "ground"))) for p in load_pairs)
            else:
                matched = tuple(sorted((oid, cond))) in load_pairs
            hypotheses.append({
                "object": oid,
                "declared_support": cond,
                "status": "DECLARED_AND_MODELLED_LOAD" if matched else "UNVERIFIED_SUPPORT_HYPOTHESIS",
                "verified": False,
            })

    return {
        "scene_id": scene.scene_id,
        "scene_revision": scene.revision,
        "engine": sim.get("engine"),
        "engine_version": sim.get("engine_version"),
        "edges": edges,
        "declared_support_hypotheses": hypotheses,
        "summary": {
            "geometric_contacts": sum(1 for e in edges if e["kind"] == "GEOMETRIC_CONTACT"),
            "modelled_load_transfers": sum(1 for e in edges if e["kind"] == "MODELLED_LOAD_TRANSFER"),
            "unverified_support_hypotheses": sum(1 for h in hypotheses if h["status"] == "UNVERIFIED_SUPPORT_HYPOTHESIS"),
        },
        "limitations": [
            "Load transfer is the modelled solver force in the settled state, not a measurement.",
            "Geometric contact alone is not treated as support.",
            "Declared supports with no modelled load are unverified hypotheses.",
        ],
    }


def dependents(graph: dict, block_id: str) -> dict:
    """Objects that rest on block_id through modelled load transfer, directly or indirectly."""
    above = defaultdict(set)
    for e in graph["edges"]:
        if e["kind"] == "MODELLED_LOAD_TRANSFER" and e["lower_body"] and e["upper_body"]:
            above[e["lower_body"]].add(e["upper_body"])
    if block_id not in above and not any(block_id in e["objects"] for e in graph["edges"]):
        raise ScientificError("INVALID_INPUT", f"No contacts recorded for {block_id!r}.")
    direct = sorted(above.get(block_id, set()))
    seen, frontier = set(), list(direct)
    while frontier:
        node = frontier.pop()
        if node in seen:
            continue
        seen.add(node)
        frontier.extend(above.get(node, set()))
    return {
        "block_id": block_id,
        "direct_dependents": direct,
        "indirect_dependents": sorted(seen - set(direct)),
        "basis": "MODELLED_LOAD_TRANSFER edges from the settled solver state",
    }
