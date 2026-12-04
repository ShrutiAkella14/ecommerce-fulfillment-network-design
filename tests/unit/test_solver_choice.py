"""CN-80: HiGHS is the default solver, CBC stays selectable, and both give the same answers on Fixture H.

Fixture H hand values: M1 = 920 (k1 via H), M2 with 90% within 7 days = 926.67, M2 above the 0.9167
ceiling Infeasible, hub fixed cost x 20 = 1,300 (no hub). HiGHS also reports its MIP gap (<= 1e-4).
"""
import pandas as pd
import pulp
import pytest

from hubnet.config import SOLVERS, ConfigError, load_base, project_root
from hubnet.kpis import status_fields
from hubnet.optimize.models import ModelData, ModelDataError, SolverSettings, TimedCBC, solve_hub_network
from hubnet.sensitivity import solver_settings


def fixture_h():
    return ModelData(
        commodities=pd.DataFrame({"flow_id": ["k1", "k2"], "origin_state": ["O", "O"], "n": [60.0, 30.0],
                                  "w": [600.0, 300.0], "c_dir": [900.0, 400.0], "p_7": [0.50, 0.80]}),
        routes=pd.DataFrame({"flow_id": ["k1", "k2"], "hub_id": ["H", "H"], "c_last": [300.0, 350.0],
                             "p_7": [0.90, 0.95]}),
        lanes=pd.DataFrame({"origin_state": ["O"], "hub_id": ["H"], "trip_cost": [50.0]}),
        hubs=pd.DataFrame({"hub_id": ["H"], "size": ["S"], "fixed_cost": [100.0], "capacity_parcels": [1000.0]}),
        parcel_cost=1.0, kg_per_trip=500.0, min_trips=1.0, d_values=(7,))

CASES = [({}, 920.0), ({"service_floor": (7, 0.9)}, 926.6667), ({"service_floor": (7, 0.95)}, None)]


@pytest.mark.parametrize("kwargs, cost", CASES)
def test_highs_and_cbc_agree(kwargs, cost):
    h = solve_hub_network(fixture_h(), settings=SolverSettings(name="highs"), **kwargs)
    c = solve_hub_network(fixture_h(), settings=SolverSettings(name="cbc"), **kwargs)
    assert h.status == c.status == ("Infeasible" if cost is None else "Optimal")
    if cost is not None:
        assert h.objective == pytest.approx(cost, abs=1e-3) and c.objective == pytest.approx(cost, abs=1e-3)
        assert h.hubs.to_dict("records") == c.hubs.to_dict("records") == [{"hub_id": "H", "size": "S"}]
    assert (h.settings["solver"], c.settings["solver"]) == ("highs", "cbc")


def test_highs_is_the_default_and_reports_its_gap():
    s = SolverSettings()
    assert s.name == "highs" and isinstance(s.solver(), pulp.HiGHS)
    assert isinstance(SolverSettings(name="cbc").solver(), TimedCBC)
    r = solve_hub_network(fixture_h().scaled("hub_fixed_cost", 20.0))
    assert r.is_optimal and r.objective == pytest.approx(1300.0) and r.hubs.empty
    m1 = solve_hub_network(fixture_h())
    assert 0 <= status_fields(m1)["mip_gap"] <= 1e-4 and m1.settings["warm_start"] is False
    assert status_fields(solve_hub_network(fixture_h(), settings=SolverSettings(name="cbc")))["mip_gap"] is None
    with pytest.raises(ModelDataError, match="unknown solver 'gurobi'"):
        SolverSettings(name="gurobi").solver()


def test_base_config_names_the_solver(tmp_path):
    root = project_root()
    assert load_base(root).solver == "highs" and SOLVERS == ("highs", "cbc")
    assert solver_settings(load_base(root)) == SolverSettings()
    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    (tmp_path / "config").mkdir()
    text = (root / "config" / "base.yaml").read_text(encoding="utf-8").replace("name: highs", "name: gurobi")
    (tmp_path / "config" / "base.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="solver.name must be one of"):
        load_base(tmp_path)
