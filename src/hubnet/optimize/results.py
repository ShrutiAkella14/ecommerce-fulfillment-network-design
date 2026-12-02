"""Solve results and their status vocabulary (spec Sec. 12, "Solver and status").

Only a proven-optimal solve is Optimal. A time-limited incumbent is Feasible and labelled with its
gap. Infeasible, NotSolved and Error results carry no cost and no KPIs: version 1 reported the cost
of infeasible solutions as if they were valid, and this module makes that impossible.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

STATUSES = ("Optimal", "Feasible", "Infeasible", "NotSolved", "Error")
COST_PARTS = ("direct", "last_leg", "first_mile_handling", "linehaul", "fixed")


class ResultError(ValueError):
    """A SolveResult that breaks the status rules."""


@dataclass(frozen=True)
class SolveResult:
    model: str                                  # "M0", "M1" or "M2"
    status: str                                 # one of STATUSES
    sol_status: int | None = None               # PuLP sol_status (1 optimal, 2 feasible, 0 none, -1 infeasible)
    objective: float | None = None
    costs: dict[str, float] = field(default_factory=dict)       # COST_PARTS -> BRL/yr
    service: dict[int, float] = field(default_factory=dict)     # D -> share of shipments within D days
    flows: pd.DataFrame | None = None           # flow_id, route ('direct' or hub_id), share
    hubs: pd.DataFrame | None = None            # hub_id, size of each opened hub
    lanes: pd.DataFrame | None = None           # origin_state, hub_id, trips, active
    seconds: float | None = None
    settings: dict = field(default_factory=dict)
    max_binary_deviation: float | None = None   # largest |y - round(y)|, |v - round(v)| (identity 5)

    def __post_init__(self):
        if self.status not in STATUSES:
            raise ResultError(f"status must be one of {STATUSES}, got {self.status!r}")
        if self.has_solution:
            if self.objective is None or set(self.costs) != set(COST_PARTS):
                raise ResultError(f"a {self.status} result needs an objective and every cost part")
        elif self.objective is not None or self.costs or self.service or self.flows is not None:
            raise ResultError(f"a {self.status} result must carry no cost, service or flows")

    @property
    def has_solution(self) -> bool:
        return self.status in ("Optimal", "Feasible")

    @property
    def is_optimal(self) -> bool:
        return self.status == "Optimal"
