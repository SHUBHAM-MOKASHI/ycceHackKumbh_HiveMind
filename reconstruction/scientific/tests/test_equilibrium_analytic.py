"""Analytical benchmarks for the rigid-block equilibrium LP.

Each expected value is derived by hand from force and moment equilibrium of the stated geometry, NOT from
the solver. Notation: block of weight W on the ground, centre at (0, 0, 1), height 2 m. Ground contacts at
(+-a, 0, 0) with normal +z. A vertical load P at horizontal offset e from the centre (top surface, z = 2).
Moment about the centre gives f_R - f_L = lam*P*e/a, and vertical equilibrium gives f_L + f_R = W + lam*P.
"""

import numpy as np
import pytest

from reconstruction.scientific import equilibrium as eq

G = eq.GRAVITY_M_S2
UP = np.array([0.0, 0.0, 1.0])


def _block(weight_N, centre=(0.0, 0.0, 1.0)):
    return {"BLK": eq.Body("BLK", weight_N / G, np.array(centre, float), True)}


def _ground(a, mu=0.6, f_max=None, ident=None):
    return eq.Contact(ident or f"G{a:+.2f}", "BLK", eq.GROUND_ID, np.array([a, 0.0, 0.0]), UP, mu, f_max)


def _load(P, e=0.0, direction=(0.0, 0.0, -1.0), z=2.0):
    return eq.Load("L", "BLK", np.array([e, 0.0, z]), np.array(direction, float) * P)


def _lam(bodies, contacts, P, e=0.0, direction=(0.0, 0.0, -1.0), z=2.0):
    scaled = [_load(P, e, direction, z)]
    return eq.solve(bodies, contacts, [], scaled)


# ---- stable and symmetric ------------------------------------------------------------------

def test_symmetric_two_contact_block_multiplier_matches_hand_calculation():
    # Each contact limited to F: (W + lam P)/2 <= F  =>  lam = (2F - W)/P = (3000-1000)/1000 = 2.0
    sol = _lam(_block(1000.0), [_ground(-0.5, f_max=1500.0), _ground(0.5, f_max=1500.0)], P=1000.0)
    assert sol.status == "OK"
    assert sol.multiplier == pytest.approx(2.0, abs=1e-6)
    assert sol.limiting_mode == "COMPRESSIVE_CONTACT_LIMIT"
    assert sol.self_weight_feasible is True


def test_vertical_force_balance_holds_at_the_reported_multiplier():
    sol = _lam(_block(1000.0), [_ground(-0.5, f_max=1500.0), _ground(0.5, f_max=1500.0)], P=1000.0)
    total_normal = sum(c["normal_force_N"] for c in sol.contact_forces)
    assert total_normal == pytest.approx(1000.0 + sol.multiplier * 1000.0, rel=1e-6)


def test_four_symmetric_corner_contacts_share_load_equally():
    # Four contacts each carry (W + lam P)/4 <= F  =>  lam = (4F - W)/P = (3000-1000)/1000 = 2.0
    bodies = _block(1000.0)
    contacts = [eq.Contact(f"C{i}", "BLK", eq.GROUND_ID, np.array([x, y, 0.0]), UP, 0.6, 750.0)
                for i, (x, y) in enumerate([(-0.5, -0.5), (0.5, -0.5), (-0.5, 0.5), (0.5, 0.5)])]
    sol = _lam(bodies, contacts, P=1000.0)
    assert sol.status == "OK"
    assert sol.multiplier == pytest.approx(2.0, abs=1e-6)


# ---- eccentric loading ---------------------------------------------------------------------

def test_eccentric_load_reduces_multiplier_by_factor_one_plus_e_over_a():
    # lam = (2F - W) / (P (1 + e/a)) = 2000 / (1000 * 1.5) = 4/3
    sol = _lam(_block(1000.0), [_ground(-0.5, f_max=1500.0), _ground(0.5, f_max=1500.0)], P=1000.0, e=0.25)
    assert sol.status == "OK"
    assert sol.multiplier == pytest.approx(4.0 / 3.0, abs=1e-6)


def test_eccentric_load_on_single_central_support_has_zero_multiplier():
    # A single contact at the centre cannot resist any moment from an offset load: lam must be 0.
    sol = _lam(_block(1000.0), [_ground(0.0, f_max=5000.0)], P=1000.0, e=0.25)
    assert sol.status == "OK"
    assert sol.multiplier == pytest.approx(0.0, abs=1e-9)


# ---- sliding and overturning ---------------------------------------------------------------

def _horizontal_block(mu, a=0.5, H=1000.0, weight=1000.0):
    bodies = _block(weight)
    contacts = [_ground(-a, mu=mu), _ground(a, mu=mu)]
    # Horizontal load at the centre of mass (height 1 m). Vertical reaction total is W.
    scaled = [eq.Load("H", "BLK", np.array([0.0, 0.0, 1.0]), np.array([H, 0.0, 0.0]))]
    return eq.solve(bodies, contacts, [], scaled)


def test_sliding_limit_is_mu_times_weight_over_horizontal_load():
    # Sliding: lam*H <= mu*W  =>  lam = 0.3*1000/1000 = 0.3.  Overturning would allow W*a/(H*h) = 0.5, so
    # sliding governs.
    sol = _horizontal_block(mu=0.3)
    assert sol.status == "OK"
    assert sol.multiplier == pytest.approx(0.3, abs=1e-6)
    assert sol.limiting_mode == "SLIDING_FRICTION_LIMIT"


def test_overturning_limit_is_weight_times_half_base_over_moment_arm():
    # Overturning: contact on the far side separates at lam*H*h = W*a  =>  lam = 1000*0.5/(1000*1.0) = 0.5.
    # Friction would allow 0.8, so separation governs.
    sol = _horizontal_block(mu=0.8)
    assert sol.status == "OK"
    assert sol.multiplier == pytest.approx(0.5, abs=1e-6)
    assert sol.limiting_mode == "CONTACT_SEPARATION"


def test_sliding_result_is_finite_without_any_declared_strength():
    # Friction alone bounds the multiplier. This is a rigid-block finite value, NOT a bearing capacity.
    sol = _horizontal_block(mu=0.3)
    assert np.isfinite(sol.multiplier)
    assert all(c["compressive_limit_N"] is None for c in sol.contact_forces)


# ---- unbounded, infeasible and invalid -----------------------------------------------------

def test_unbounded_when_no_compressive_strength_is_declared():
    # With no compressive limit, vertical load can be carried without bound: no finite multiplier.
    sol = _lam(_block(1000.0), [_ground(-0.5), _ground(0.5)], P=1000.0)
    assert sol.status == "UNBOUNDED"
    assert sol.multiplier is None


def test_unsupported_block_is_infeasible():
    sol = eq.solve(_block(1000.0), [], [], [_load(1000.0)])
    assert sol.status == "INFEASIBLE"
    assert sol.multiplier is None
    assert "no modelled supporting contact" in sol.message


def test_contact_limit_below_self_weight_is_infeasible_at_zero_load():
    # Two supports, each capped at 100 N, cannot carry 1000 N of self-weight.
    sol = _lam(_block(1000.0), [_ground(-0.5, f_max=100.0), _ground(0.5, f_max=100.0)], P=1000.0)
    assert sol.status == "INFEASIBLE"
    assert sol.self_weight_feasible is False


def test_missing_friction_is_refused_not_defaulted():
    with pytest.raises(eq.ScientificError) as exc:
        eq.solve(_block(1000.0), [_ground(-0.5, mu=float("nan")), _ground(0.5)], [], [_load(1000.0)])
    assert exc.value.code == "MISSING_FRICTION"


def test_missing_mass_on_movable_body_is_refused():
    bodies = {"BLK": eq.Body("BLK", None, np.array([0.0, 0.0, 1.0]), True)}
    with pytest.raises(eq.ScientificError) as exc:
        eq.solve(bodies, [_ground(-0.5), _ground(0.5)], [], [_load(1000.0)])
    assert exc.value.code == "MISSING_MASS"


def test_load_on_fixed_body_is_refused():
    bodies = {"BLK": eq.Body("BLK", 100.0, np.array([0.0, 0.0, 1.0]), False)}
    with pytest.raises(eq.ScientificError) as exc:
        eq.solve(bodies, [_ground(-0.5)], [], [_load(1000.0)])
    assert exc.value.code == "INVALID_LOAD"


def test_residuals_are_reported_and_within_tolerance():
    sol = _lam(_block(1000.0), [_ground(-0.5, f_max=1500.0), _ground(0.5, f_max=1500.0)], P=1000.0, e=0.1)
    assert sol.residual_valid is True
    assert sol.residual_force_N <= eq.RESIDUAL_TOL_REL * 3000.0
    assert sol.residual_moment_Nm is not None


# ---- entry versus return -------------------------------------------------------------------

def test_entry_and_return_configurations_give_independent_multipliers():
    # Same structure, entry load 500 N, return load 1000 N. lam scales inversely with load: ratio 2.
    bodies = _block(1000.0)
    contacts = [_ground(-0.5, f_max=2000.0), _ground(0.5, f_max=2000.0)]
    entry = _lam(bodies, contacts, P=500.0)
    ret = _lam(bodies, contacts, P=1000.0)
    assert entry.multiplier == pytest.approx((4000.0 - 1000.0) / 500.0, abs=1e-6)
    assert ret.multiplier == pytest.approx((4000.0 - 1000.0) / 1000.0, abs=1e-6)
    assert entry.multiplier == pytest.approx(2.0 * ret.multiplier, rel=1e-9)


# ---- Rapier contact cross-check: analytic total, not solver output ------------------------

def test_rapier_settled_ground_reactions_sum_to_total_self_weight():
    """Independent check of the contact adapter: Rapier's normal ground reactions for the supported slab must
    sum to the analytic total weight of the bodies they support (800 + 800 + 2400 kg)."""
    from reconstruction.scientific import benchmarks, physics, scene_adapter
    from reconstruction.scientific.rapier import provider as rapier

    if not rapier.engine_status()["available"]:
        pytest.skip("Rapier engine unavailable")
    scene = scene_adapter.from_contract(benchmarks._support_scene())
    sim = rapier.simulate(scene, remove_id=None, config=physics.PhysicsConfig())
    ground_sum = sum(c["normal_force_N"] for c in sim["initial_contacts"] if "ground" in c["objects"])
    total_weight = (800.0 + 800.0 + 2400.0) * G
    assert ground_sum == pytest.approx(total_weight, rel=0.02)
