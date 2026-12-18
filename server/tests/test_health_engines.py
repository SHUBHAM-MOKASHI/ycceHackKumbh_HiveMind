"""Health flags must agree with the scientific engine status they describe."""

from fastapi.testclient import TestClient

from server.app import app


def test_health_engine_flags_match_scientific_status() -> None:
    client = TestClient(app)
    health = client.get("/api/health").json()
    engines = client.get("/api/reconstruction/scientific/status").json()["engines"]

    modules = health["scientific_modules"]
    assert modules["physics_rapier"] is bool(engines["physics"]["available"])
    assert modules["route_planner"] is bool(engines["route_planner"]["available"])
    assert modules["structural_assessment"] is bool(
        engines["equilibrium"]["available"] and engines["load_assessment"]["available"] and engines["shoring"]["available"]
    )
    # Placeholder package names from the earlier, unimplemented layout must not be reported.
    assert "part_a" not in modules and "part_b" not in modules and "routing" not in modules
    assert health["execution_readiness"]["routing"] in {"READY", "NOT_AVAILABLE"}
    assert "NOT_IMPLEMENTED" not in health["execution_readiness"].values()
