"""Robustness checks on the base solve (spec Sec. 13 steps 7-8; Phase 8 step 15 gate).

Pruning check: re-solve with looser route pruning (L_max 900 km, rho 1.6). Candidate-threshold check:
re-solve with every state's top city as a candidate (threshold 0). Each passes if both solves have a
solution, the opened hub set (hub and size) is unchanged and total cost moves by at most 0.5%.
Otherwise the larger setting is adopted and the change is recorded.
"""
from __future__ import annotations

from dataclasses import dataclass

from hubnet.optimize.results import SolveResult

COST_TOLERANCE = 0.005


@dataclass(frozen=True)
class RobustnessCheck:
    name: str
    base_status: str
    alt_status: str
    base_hubs: tuple[tuple[str, str], ...]
    alt_hubs: tuple[tuple[str, str], ...]
    base_cost: float | None
    alt_cost: float | None
    cost_change: float | None          # (alt - base) / base
    passed: bool


def _hubs(result: SolveResult) -> tuple[tuple[str, str], ...]:
    if not result.has_solution:
        return ()
    return tuple(sorted(zip(result.hubs["hub_id"], result.hubs["size"])))


def compare_solves(name: str, base: SolveResult, alt: SolveResult, tolerance: float = COST_TOLERANCE) -> RobustnessCheck:
    """Sec. 13 rule: same opened hubs and |cost change| <= tolerance, both solves with a solution."""
    both = base.has_solution and alt.has_solution
    change = (alt.objective - base.objective) / base.objective if both else None
    passed = both and _hubs(base) == _hubs(alt) and abs(change) <= tolerance
    return RobustnessCheck(name, base.status, alt.status, _hubs(base), _hubs(alt),
                           base.objective, alt.objective, change, bool(passed))
