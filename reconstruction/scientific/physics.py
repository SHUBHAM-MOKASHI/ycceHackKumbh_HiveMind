"""PyBullet rigid-body adapter (DIRECT mode, deterministic, fixed timestep).

STATUS: written against the PyBullet API but NOT EXECUTED in this environment, because PyBullet has
no Windows wheel for the approved Python 3.13 and a source build needs Visual Studio Build Tools.
engine_status() reports this, and every simulation then returns NOT_COMPUTABLE. The code path is
covered by tests that skip while PyBullet is absent.

Modelling assumptions (documented in every result)
- Each structural object is a rigid oriented box. Mass from mass_kg, or density * volume.
- Fixed objects are static. Ground is an infinite static plane at z = 0 (application frame).
- Coulomb friction from each object's friction value; restitution 0; no damping.
- Gravity -9.81 m/s^2 along z. Contact resolution uses PyBullet's solver.
- This is rigid-body dynamics only. It does not model concrete fracture, bending or punching shear.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass

import numpy as np

from .contracts import ScientificError
from .scene_adapter import ScientificScene

GRAVITY_M_S2 = 9.81
INITIAL_SETTLE_TOL_M = 0.01  # movement during settling above this marks the initial state unstable


@dataclass(frozen=True)
class PhysicsConfig:
    timestep_s: float = 1.0 / 240.0
    solver_iterations: int = 50
    settle_steps: int = 480
    removal_steps: int = 960
    record_every: int = 24

    def validate(self) -> None:
        if not 0 < self.timestep_s <= 1 / 60:
            raise ScientificError("INVALID_INPUT", "timestep_s must be in (0, 1/60].")
        if self.solver_iterations < 1 or self.settle_steps < 1 or self.removal_steps < 1:
            raise ScientificError("INVALID_INPUT", "solver_iterations and step counts must be positive.")
        if self.record_every < 1:
            raise ScientificError("INVALID_INPUT", "record_every must be positive.")


def engine_status() -> dict:
    try:
        import pybullet  # noqa: F401
    except ImportError:
        return {
            "available": False,
            "reason": "PyBullet is not installed. No Windows wheel exists for Python 3.13 and a source build "
                      "needs Visual Studio Build Tools. Physics results are NOT_COMPUTABLE until it is installed.",
        }
    import pybullet

    return {"available": True, "version": getattr(pybullet, "__version__", "unknown"), "reason": "ok"}


def simulate(scene: ScientificScene, *, remove_id: str | None, config: PhysicsConfig) -> dict:
    """Runs a baseline and (optionally) a removal simulation. Requires PyBullet."""
    import pybullet as p

    config.validate()
    t0 = time.perf_counter()
    baseline = _run(p, scene, None, config)
    result = {
        "engine": "pybullet-DIRECT",
        "timestep_s": config.timestep_s,
        "solver_iterations": config.solver_iterations,
        "settle_steps": config.settle_steps,
        "removal_steps": config.removal_steps,
        "initial_settle_max_m": baseline["settle_max_m"],
        "initially_unstable": baseline["settle_max_m"] > INITIAL_SETTLE_TOL_M,
        "initial_positions": baseline["initial_positions"],
        "initial_contacts": baseline["contacts"],
    }
    if remove_id is not None:
        removed = _run(p, scene, remove_id, config)
        result["removed_id"] = remove_id
        result["frames"] = removed["frames"]
        result["baseline_frames"] = baseline["frames"]
        result["final_contacts"] = removed["contacts"]
        result["displacement_m"], result["rotation_rad"] = _displacements(baseline, removed, remove_id)
    result["simulation_duration_ms"] = (time.perf_counter() - t0) * 1000.0
    return result


def _run(p, scene: ScientificScene, remove_id, config: PhysicsConfig) -> dict:
    client = p.connect(p.DIRECT)
    try:
        p.setGravity(0, 0, -GRAVITY_M_S2, physicsClientId=client)
        p.setTimeStep(config.timestep_s, physicsClientId=client)
        p.setPhysicsEngineParameter(
            numSolverIterations=config.solver_iterations,
            deterministicOverlappingPairs=1,
            physicsClientId=client,
        )
        ground_shape = p.createCollisionShape(p.GEOM_PLANE, physicsClientId=client)
        ground = p.createMultiBody(0, ground_shape, physicsClientId=client)
        p.changeDynamics(ground, -1, lateralFriction=0.8, restitution=0.0, physicsClientId=client)

        bodies: dict[str, int] = {}
        initial_positions: dict[str, list[float]] = {}
        for oid in sorted(scene.objects):  # sorted for deterministic body creation order
            if oid == remove_id:
                continue
            obj = scene.objects[oid]
            half = (obj.dims / 2.0).tolist()
            shape = p.createCollisionShape(p.GEOM_BOX, halfExtents=half, physicsClientId=client)
            mass = 0.0 if obj.fixed else float(obj.mass())
            body = p.createMultiBody(
                baseMass=mass,
                baseCollisionShapeIndex=shape,
                basePosition=obj.center.tolist(),
                baseOrientation=obj.quat.tolist(),  # PyBullet uses [x, y, z, w]
                physicsClientId=client,
            )
            p.changeDynamics(
                body, -1,
                lateralFriction=float(obj.friction) if obj.friction is not None else 0.5,
                restitution=0.0, linearDamping=0.0, angularDamping=0.0,
                physicsClientId=client,
            )
            bodies[oid] = body
            initial_positions[oid] = obj.center.tolist()

        id_of = {b: oid for oid, b in bodies.items()}
        settle_max = 0.0
        for _ in range(config.settle_steps):
            p.stepSimulation(physicsClientId=client)
        for oid, body in bodies.items():
            pos, _ = p.getBasePositionAndOrientation(body, physicsClientId=client)
            settle_max = max(settle_max, float(np.linalg.norm(np.subtract(pos, initial_positions[oid]))))
        contacts_initial = _contacts(p, client, bodies, id_of)
        settled = {oid: _pose(p, client, b) for oid, b in bodies.items()}

        frames = []
        for step in range(1, config.removal_steps + 1):
            p.stepSimulation(physicsClientId=client)
            if step % config.record_every == 0 or step == config.removal_steps:
                frames.append(
                    {
                        "t_s": step * config.timestep_s,
                        "poses": {oid: _pose(p, client, b) for oid, b in bodies.items()},
                    }
                )
        final = {oid: _pose(p, client, b) for oid, b in bodies.items()}
        return {
            "settle_max_m": settle_max,
            "initial_positions": initial_positions,
            "settled": settled,
            "final": final,
            "frames": frames,
            "contacts": _contacts(p, client, bodies, id_of),
            "contacts_initial": contacts_initial,
        }
    finally:
        p.disconnect(client)


def _pose(p, client, body):
    pos, orn = p.getBasePositionAndOrientation(body, physicsClientId=client)
    return {"position": [float(v) for v in pos], "quat": [float(v) for v in orn]}


def _contacts(p, client, bodies, id_of) -> list[dict]:
    out = {}
    for oid, body in bodies.items():
        for c in p.getContactPoints(bodyA=body, physicsClientId=client):
            # PyBullet contact tuple: [2] other body id, [5] position on A, [7] normal on B, [9] normal force.
            # The only bodies in this world are scene objects and the ground plane, so anything that is
            # not a scene object is the ground.
            other = c[2]
            other_id = id_of.get(other, "ground")
            if other_id == oid:
                continue
            pair = tuple(sorted([oid, other_id]))
            normal_force = float(c[9])
            if normal_force <= 0:
                continue
            key = (pair, tuple(round(v, 4) for v in c[5]))
            out[key] = {
                "objects": list(pair),
                "position_m": [float(v) for v in c[5]],
                "normal": [float(v) for v in c[7]],
                "normal_force_N": normal_force,
            }
    return list(out.values())


def _displacements(baseline, removed, remove_id):
    disp, rot = {}, {}
    for oid, pose in removed["final"].items():
        base = baseline["final"][oid]
        disp[oid] = float(np.linalg.norm(np.subtract(pose["position"], base["position"])))
        dot = abs(float(np.dot(pose["quat"], base["quat"])))
        rot[oid] = 2.0 * math.acos(min(1.0, dot))
    return disp, rot
