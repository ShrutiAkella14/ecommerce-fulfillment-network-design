"""Command-line entry point, run as ``hubnet`` or ``python -m hubnet``.

The command line is the presentation layer: it prints results for the user.
Library modules log; they never print.
Run order: hubnet load -> hubnet build-sql -> hubnet check -> hubnet fit-freight -> hubnet fit-transit
           -> hubnet forecast -> hubnet inputs -> hubnet sensitivity --sweep SW1 (then the other sweeps)
           -> hubnet scenarios -> hubnet no-speedup (CN-83 transit variant) -> hubnet kpis (CN-84 K29 / K30).
hubnet run-all --database NAME runs that whole chain in order (Phase 10, CN-81 part B) and stops at the
first stage that fails; --until STAGE stops early.
"""

import argparse
import logging
import os
import sys
import time
from datetime import datetime, timezone

from hubnet import __version__

# The run order of the pipeline; `hubnet run-all` runs these stages in this order.
STAGES = ("load", "build-sql", "check", "fit-freight", "fit-transit", "forecast", "inputs", "sensitivity",
          "scenarios", "no-speedup", "kpis")
EXPORT_HELP = ("Phase 11: write the frozen runs of config/final_runs.yaml (and the aggregate marts) to outputs/tables/*.csv "
               "and outputs/run_manifest.json; read-only on the database")


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser. Commands are added as each pipeline stage is built."""
    parser = argparse.ArgumentParser(
        prog="hubnet",
        description="Hub-network decision support pipeline (Olist). Run order: load -> build-sql -> check -> fit-freight -> fit-transit -> forecast -> inputs -> sensitivity -> scenarios -> no-speedup -> kpis (or all of them: run-all).",
    )
    parser.add_argument("--version", action="version", version=f"hubnet {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    commands.add_parser("load", help="verify the 9 raw CSVs (R03), load them into the raw schema (R02, R01) and log the checks")
    commands.add_parser("build-sql", help="rebuild the stg, ref, core, mart, bi and dq layers from sql/ (run after load)")
    commands.add_parser("check", help="run all data-quality checks (S01-S13, G2-G7) and log them to dq.check_result (run after build-sql)")
    commands.add_parser("fit-freight", help="validate and fit the freight model, check gates (a)-(c), store the run in the model tables (run after check)")
    commands.add_parser("fit-transit", help="validate and fit the transit-time model, check gates (a)-(c), store the run in the model tables (run after check)")
    commands.add_parser("forecast", help="evaluate naive / MA(3) / SES / Holt by region, select, forecast the design year with its band and growth g, store the run (run after check)")
    commands.add_parser("inputs", help="build the network-model inputs from the latest PASS freight, transit and forecast runs, check the step-13 gate, store them (run after forecast)")
    sens = commands.add_parser("sensitivity", help="run sweeps of config/sensitivity.yaml on the latest PASS freight, "
                               "transit and forecast runs, check every solve, store points and switch points (run after inputs)")
    sens.add_argument("--sweep", nargs="+", required=True, metavar="ID",
                      help="sweep ids (SW1 ... SW9, DM1) or 'all'; SW1 first, it fixes V_scale")
    commands.add_parser("scenarios", help="run scenarios S00-S09 of config/scenarios.yaml at both volume levels and the "
                        "Sec. 13 robustness checks, check every solve, store the results (run after sensitivity SW1)")
    commands.add_parser("no-speedup", help="CN-83 transit variant: S00, S01, S08 and the SW9 frontier with the design "
                        "transit step held at the July 2018 level (phi 0), compared with the latest PASS scenarios and "
                        "sensitivity runs; S00 / S01 cost must not change (run after scenarios)")
    frz = commands.add_parser("freeze", help="Phase 12: load config/final_runs.yaml into model.final_run, the runs the bi "
                              "model views show (each must be PASS and of the listed command)")
    frz.add_argument("--check", action="store_true",
                     help="compare model.final_run with config/final_runs.yaml; change nothing; exit 1 on a difference")
    commands.add_parser("figures", help="Phase 11: draw the 10 final figures from outputs/tables (checked against "
                        "run_manifest.json) into outputs/figures/*.png and outputs/figures/figures.json; no database")
    exp = commands.add_parser("export", help=EXPORT_HELP)
    exp.add_argument("--check", action="store_true",
                     help="export to memory and compare with the files in outputs/ (nothing is written); exit 1 on any difference")
    commands.add_parser("kpis", help="CN-84: K29 mean purchase-to-delivery days and K30 tonne-km / average haul for "
                        "every solved case of the latest PASS scenarios and no-speedup runs, from their stored flows "
                        "(no re-solve); recomputed service shares must equal the stored ones (run after no-speedup)")
    run_all = commands.add_parser("run-all", help="run the whole chain load -> kpis (sensitivity: all sweeps) on "
                                  "the named database, stopping at the first stage that fails")
    run_all.add_argument("--database", required=True, metavar="NAME",
                         help="database to build into (sets PGDATABASE for this run), e.g. olist_network_test")
    run_all.add_argument("--until", choices=STAGES, default=STAGES[-1], metavar="STAGE",
                         help=f"last stage to run (default {STAGES[-1]}); one of: {', '.join(STAGES)}")
    cmp = commands.add_parser("compare", help="compare two databases table by table (data layers) and, with --runs, "
                              "the model results of paired runs; exit 1 if anything differs")
    cmp.add_argument("--left", required=True, metavar="DB", help="first database, e.g. olist_network")
    cmp.add_argument("--right", required=True, metavar="DB", help="second database, e.g. olist_network_test")
    cmp.add_argument("--runs", nargs="*", default=[], metavar="LEFT=RIGHT",
                     help="model run pairs to compare, e.g. 116=1 117=2 (left run id = right run id)")
    return parser


def _print_results(results) -> None:
    for r in results:
        print(f"{r.check_id:<4} {r.table:<34} {'PASS' if r.passed else 'FAIL'}  {r.detail}")


def _count(value) -> str:
    return "" if value is None else f"{value:,}"


def _print_dq(results) -> None:
    print(f"{'ID':<4} {'SEV':<5} {'STATUS':<6} {'FAILED':>9} {'OF':>10}  {'EXPECTED':<9} OBJECT")
    for r in results:
        print(f"{r.check_id:<4} {r.severity:<5} {r.status:<6} {_count(r.rows_failed):>9} "
              f"{_count(r.rows_checked):>10}  {r.threshold:<9} {r.object}")


def _log_raw_checks(results) -> None:
    """Write the R checks to the dq log. A logging problem is reported, never allowed to hide the load result."""
    import psycopg

    from hubnet.db import DatabaseConfigError
    from hubnet.dq import DataQualityError, raw_check_rows, record_results

    try:
        run_id, _ = record_results("load", raw_check_rows(results))
    except DataQualityError as exc:
        print(f"Logged as dq run {exc.run_id} (FAIL).")
    except (psycopg.Error, DatabaseConfigError) as exc:
        print(f"WARNING: the checks could not be written to the dq log: {exc}")
    else:
        print(f"Logged as dq run {run_id} (PASS).")


def _now() -> datetime:
    """When a model command begins its work: stored as model.run.started_at (Phase 11, step 19b)."""
    return datetime.now(timezone.utc)


def _cmd_load() -> int:
    from hubnet.ingest import RawLoadError, load_raw

    try:
        results = load_raw()
    except RawLoadError as exc:
        _print_results(exc.results)
        print("\nRaw load FAILED: nothing was committed.")
        _log_raw_checks(exc.results)
        return 1
    _print_results(results)
    print(f"\nRaw load complete: {len(results)} checks passed.")
    _log_raw_checks(results)
    return 0


def _cmd_build_sql() -> int:
    from hubnet.config import project_root
    from hubnet.db import SqlFileError
    from hubnet.sqlrun import build_all

    root = project_root()
    try:
        plan = build_all(root)
    except SqlFileError as exc:
        print(f"build-sql FAILED, nothing was committed:\n{exc}")
        return 1
    for path in plan:
        print(f"ran  {path.relative_to(root).as_posix()}")
    print(f"\nbuild-sql complete: {len(plan)} files.")
    return 0


def _cmd_check() -> int:
    from hubnet.dq import DataQualityError, DqSetupError, run_checks

    try:
        run_id, results = run_checks()
    except DqSetupError as exc:
        print(f"check could not start: {exc}")
        return 1
    except DataQualityError as exc:
        _print_dq(exc.results)
        print(f"\n{exc}")
        return 1
    _print_dq(results)
    print(f"\ndq run {run_id}: all {len(results)} checks passed.")
    return 0


def freight_summary(result) -> list[str]:
    """Lines printed by fit-freight: the three gates, the final fit and the distance elasticities."""
    ev = {(e["model"], e["group_key"]): e for e in result.eval if e["group_key"] == "all"}
    b0, fm1 = ev[("B0", "all")], ev[("FM1", "all")]
    groups = [e for e in result.eval if e["group_key"] != "all"]
    failing = [f"{e['group_key']}={e['group_value']} ({e['total_error_pct']:+.1f}%)" for e in groups if not e["passes"]]
    mark = {True: "PASS", False: "FAIL"}
    f = result.fit
    coef = {c["term"]: c["estimate"] for c in result.coef}
    slope, edges, parts = coef["ln_km"], [0, *f["distance_knots_km"]], []
    for i, low in enumerate(edges):
        if i > 0:
            slope += coef[f"ln_km_over_{low}"]
        high = edges[i + 1] if i + 1 < len(edges) else None
        parts.append(f"{low}-{high} km {slope:.3f}" if high else f"{low}+ km {slope:.3f}")
    return [
        f"Gate (a) FM1 MAE below B0 MAE      {mark[result.gates['a']]}  R$ {fm1['mae']:.2f} vs R$ {b0['mae']:.2f}",
        f"Gate (b) FM1 total error within 5% {mark[result.gates['b']]}  {fm1['total_error_pct']:+.1f}%",
        f"Gate (c) no gated group beyond 10% {mark[result.gates['c']]}  "
        f"{sum(e['gated'] for e in groups)} gated groups" + (f"; failing: {', '.join(failing)}" if failing else ""),
        f"Final fit {f['fit_first_month']} to {f['fit_last_month']}: {f['n_parcels']:,} parcels, "
        f"R2(log) {f['r2_log']:.3f}, design level {f['design_level_factor']:.4f}",
        f"Elasticities: weight {coef['ln_kg']:.3f}; items {coef['ln_items']:.3f}; distance " + ", ".join(parts),
    ]


def _cmd_fit_freight() -> int:
    from hubnet import db
    from hubnet.config import project_root
    from hubnet.freight_run import run_freight
    from hubnet.model_store import save_freight_run

    started = _now()
    raw = db.read_sql("SELECT * FROM mart.shipment_model_frame WHERE include_in_freight_fit")
    if raw.empty:
        print("fit-freight could not start: no freight-fit rows in mart.shipment_model_frame; run: hubnet build-sql")
        return 1
    result = run_freight(raw)
    with db.connect() as conn:
        run_id = save_freight_run(conn, result, project_root(), started_at=started)
        conn.commit()
    for line in freight_summary(result):
        print(line)
    status = "PASS" if result.passed else "FAIL"
    print(f"\nmodel run {run_id} ({status}): {result.note}.")
    return 0 if result.passed else 1


def transit_summary(result) -> list[str]:
    """Lines printed by fit-transit: the three gates, the final fit and the two main effects."""
    import math

    mark = {True: "PASS", False: "FAIL"}
    mae = {e["model"]: e["mae_days"] for e in result.eval if e["group_key"] == "all"}
    overall = [c for c in result.calibration if c["group_key"] == "all"]
    worst = max(overall, key=lambda c: abs(c["diff_pp"]))
    region = [c for c in result.calibration if c["group_key"] != "all"]
    failing = [f"{c['group_value']} D={c['d_days']} ({c['diff_pp']:+.1f})" for c in region if not c["passes"]]
    gated = len({c["group_value"] for c in region if c["gated"]})
    f = result.fit
    coef = {c["term"]: c["estimate"] for c in result.coef}
    return [
        f"Gate (a) TM1 MAE within 5% of T0      {mark[result.gates['a']]}  {mae['TM1']:.2f} d vs {mae['T0']:.2f} d",
        f"Gate (b) calibration within 5 points  {mark[result.gates['b']]}  worst {worst['diff_pp']:+.1f} at D={worst['d_days']}",
        f"Gate (c) regions within 10 points     {mark[result.gates['c']]}  {gated} gated regions"
        + (f"; failing: {', '.join(failing)}" if failing else ""),
        f"Final fit {f['fit_first_month']} to {f['fit_last_month']}: {f['n_parcels']:,} parcels, R2(log) {f['r2_log']:.3f}, "
        f"design shift {f['design_shift']:+.4f} (x{math.exp(f['design_shift']):.3f} days), {f['n_resid']:,} residuals",
        f"Effects: distance elasticity {coef['ln_km']:.3f}; same state x{math.exp(coef['same_state']):.3f} days",
    ]


def _cmd_fit_transit() -> int:
    from hubnet import db
    from hubnet.config import project_root
    from hubnet.model_store import save_transit_run
    from hubnet.transit_run import run_transit

    started = _now()
    raw = db.read_sql("SELECT * FROM mart.shipment_model_frame WHERE include_in_transit_fit")
    if raw.empty:
        print("fit-transit could not start: no transit-fit rows in mart.shipment_model_frame; run: hubnet build-sql")
        return 1
    result = run_transit(raw)
    with db.connect() as conn:
        run_id = save_transit_run(conn, result, project_root(), started_at=started)
        conn.commit()
    for line in transit_summary(result):
        print(line)
    status = "PASS" if result.passed else "FAIL"
    print(f"\nmodel run {run_id} ({status}): {result.note}.")
    return 0 if result.passed else 1


def forecast_summary(result) -> list[str]:
    """Lines printed by forecast: the structural checks, then one line per series."""
    mark = {True: "PASS", False: "FAIL"}
    lines = ["Checks: " + ", ".join(f"{name} {mark[ok]}" for name, ok in result.checks.items())]
    for s in result.summary:
        lines.append(
            f"{s['series']:<3} {s['method']:<5} MASE {s['mean_mase']:.2f}  band +-{s['band_mape_pct']:.1f}%  "
            f"annual {s['annual_low']:,.0f} / {s['annual_central']:,.0f} / {s['annual_high']:,.0f}  "
            f"g {s['g_low']:.3f} / {s['g_central']:.3f} / {s['g_high']:.3f}  "
            f"design {s['design_kg_central'] / 1000:,.1f} t")
    return lines


def _cmd_forecast() -> int:
    from hubnet import db
    from hubnet.config import project_root
    from hubnet.forecast_run import run_forecast
    from hubnet.model_store import save_forecast_run

    started = _now()
    demand = db.read_sql("SELECT month_start, region_code, shipments FROM mart.demand_monthly_region "
                         "ORDER BY month_start, region_code")
    base = db.read_sql("SELECT m.region_code, sum(m.shipments) AS shipments, sum(m.kg) AS kg "
                       "FROM mart.demand_monthly_region m "
                       "WHERE m.month_start IN (SELECT DISTINCT month_start FROM core.dim_date WHERE is_base_year) "
                       "GROUP BY m.region_code")
    last = db.read_sql("SELECT to_char(max(month_start), 'YYYY-MM') AS m FROM core.dim_date WHERE is_analysis_window")
    if demand.empty or base.empty:
        print("forecast could not start: mart.demand_monthly_region is empty; run: hubnet build-sql")
        return 1
    result = run_forecast(demand, base, str(last.loc[0, "m"]))
    with db.connect() as conn:
        run_id = save_forecast_run(conn, result, project_root(), started_at=started)
        conn.commit()
    for line in forecast_summary(result):
        print(line)
    status = "PASS" if result.passed else "FAIL"
    print(f"\nmodel run {run_id} ({status}): {result.note}.")
    return 0 if result.passed else 1


def inputs_summary(ni, runs) -> list[str]:
    """Lines printed by inputs: the gate checks, sources, network size, unit costs, M0 and flags."""
    s, c = ni.summary, ni.costs
    failed = [name for name, ok in ni.checks.items() if not ok]
    lines = [f"Checks: {len(ni.checks) - len(failed)} of {len(ni.checks)} pass"
             + (f"; failing: {', '.join(failed)}" if failed else ""),
             f"Sources: freight run {runs['fit-freight']}, transit run {runs['fit-transit']}, forecast run "
             f"{runs['forecast']}; volume x{ni.settings['volume']:g}, growth {ni.settings['growth_case']}",
             f"Commodities {s['commodities']:,.0f}; design-year shipments {s['design_shipments']:,.0f}, "
             f"billable {s['design_billable_kg'] / 1000:,.1f} t",
             f"Network: {s['candidate_hubs']:.0f} candidate hubs, {s['lanes']:.0f} lanes, {s['routes_kept']:,.0f} routes "
             f"(excluded by range {s['routes_excluded_range']:.0f}); hub option for "
             f"{100 * s['share_shipments_with_hub_option']:.1f}% of shipments",
             f"Unit costs: first mile R$ {c.first_mile_per_parcel:.4f} + handling R$ {c.handling_per_parcel:.4f} per parcel; "
             f"truck {c.kg_per_trip:,.0f} kg/trip, {c.min_trips_per_year:.0f} trips/yr minimum; "
             f"hub S R$ {c.hub('S').fixed_cost / 1e6:.2f}M/yr, L R$ {c.hub('L').fixed_cost / 1e6:.2f}M/yr",
             f"M0 (all direct, modeled) R$ {s['m0_cost']:,.0f}/yr vs observed base-year freight "
             f"R$ {s['observed_base_freight']:,.0f} (x{s['m0_vs_observed']:.3f})",
             "M0 service within D days: " + " | ".join(
                 f"{d} d {100 * s[f'm0_service_{d}']:.1f}%" for d in ni.settings["d_values"]),
             f"Flags: fallback commodities {s['fallback_commodities']:.0f}, handoff substituted "
             f"{s['handoff_imputed_commodities']:.0f}, unseen-region direct parcels {s['unseen_region_direct_parcels']:.0f}, "
             f"routes from unseen-region hubs {s['routes_unseen_region']:.0f}"]
    return lines


def _cmd_inputs() -> int:
    from hubnet import db
    from hubnet.config import ConfigError, load_base, project_root
    from hubnet.model_store import latest_pass_run, save_network_inputs
    from hubnet.network_inputs import build_inputs, read_inputs, storage_rows, typed_values
    from hubnet.params import load_parameters, resolve_pointer
    from hubnet.sensitivity import snapshot_rows

    started = _now()
    root = project_root()
    try:
        params = load_parameters(root)
        base = load_base(root)
    except ConfigError as exc:
        print(f"inputs could not start: {exc}")
        return 1
    with db.connect() as conn:
        runs = {c: latest_pass_run(conn, c) for c in ("fit-freight", "fit-transit", "forecast")}
        missing = [c for c, r in runs.items() if r is None]
        if missing:
            print(f"inputs could not start: no PASS run of {', '.join(missing)}; run those commands first")
            return 1
        rent = float(resolve_pointer(conn, params["hub.rent"], "value"))
    frames = read_inputs(db.read_sql, runs["fit-freight"], runs["fit-transit"], runs["forecast"])
    ni = build_inputs(frames, typed_values(params), rent)
    failed = [name for name, ok in ni.checks.items() if not ok]
    note = "all checks pass" if not failed else "failed check(s): " + ", ".join(failed)
    with db.connect() as conn:
        run_id = save_network_inputs(conn, storage_rows(ni, runs, rent), ni.passed, note, root,
                                     snapshot=snapshot_rows(params, {"hub.rent": rent}, base, runs), started_at=started)
        conn.commit()
    for line in inputs_summary(ni, runs):
        print(line)
    status = "PASS" if ni.passed else "FAIL"
    print(f"\nmodel run {run_id} ({status}): {note}.")
    return 0 if ni.passed else 1


def _cmd_sensitivity(sweep_ids: list[str]) -> int:
    from hubnet import db
    from hubnet.config import ConfigError, load_base, load_sensitivity, project_root
    from hubnet.model_store import latest_pass_run, save_sensitivity_run
    from hubnet.network_inputs import read_inputs, typed_values
    from hubnet.params import load_parameters, resolve_pointer
    from hubnet.sensitivity import network_builder, run_sweeps, sensitivity_summary, snapshot_rows

    started = _now()
    root = project_root()
    try:
        params = load_parameters(root)
        base = load_base(root)
        sweeps = load_sensitivity(root, base, params)
    except ConfigError as exc:
        print(f"sensitivity could not start: {exc}")
        return 1
    asked = [s.upper() for s in sweep_ids]
    chosen = list(sweeps) if asked == ["ALL"] else asked
    unknown = [s for s in chosen if s not in sweeps]
    if unknown or len(set(chosen)) != len(chosen):
        print(f"sensitivity could not start: unknown or repeated sweep id(s) {', '.join(unknown) or ', '.join(chosen)}; "
              f"choose from {', '.join(sweeps)} or all")
        return 1
    with db.connect() as conn:
        runs = {c: latest_pass_run(conn, c) for c in ("fit-freight", "fit-transit", "forecast")}
        missing = [c for c, r in runs.items() if r is None]
        if missing:
            print(f"sensitivity could not start: no PASS run of {', '.join(missing)}; run those commands first")
            return 1
        rent = float(resolve_pointer(conn, params["hub.rent"], "value"))
    frames = read_inputs(db.read_sql, runs["fit-freight"], runs["fit-transit"], runs["forecast"])
    build = network_builder(frames, typed_values(params), rent)
    result = run_sweeps([sweeps[s] for s in chosen], build, base, snapshot_rows(params, {"hub.rent": rent}, base, runs))
    with db.connect() as conn:
        run_id = save_sensitivity_run(conn, result, root, started_at=started)
        conn.commit()
    for line in sensitivity_summary(result):
        print(line)
    status = "PASS" if result.passed else "FAIL"
    print(f"\nmodel run {run_id} ({status}): {result.note}.")
    return 0 if result.passed else 1


def _cmd_scenarios() -> int:
    from hubnet import db
    from hubnet.config import ConfigError, load_base, load_scenarios, project_root
    from hubnet.model_store import latest_pass_run, save_scenario_run
    from hubnet.network_inputs import read_inputs, typed_values
    from hubnet.params import load_parameters, resolve_pointer
    from hubnet.scenarios import network_builder, robustness_cases, run_scenarios, scenario_summary
    from hubnet.sensitivity import snapshot_rows

    started = _now()
    root = project_root()
    try:
        params = load_parameters(root)
        base = load_base(root)
        specs = load_scenarios(root, base, params)
    except ConfigError as exc:
        print(f"scenarios could not start: {exc}")
        return 1
    with db.connect() as conn:
        runs = {c: latest_pass_run(conn, c) for c in ("fit-freight", "fit-transit", "forecast")}
        missing = [c for c, r in runs.items() if r is None]
        if missing:
            print(f"scenarios could not start: no PASS run of {', '.join(missing)}; run those commands first")
            return 1
        rent = float(resolve_pointer(conn, params["hub.rent"], "value"))
    frames = read_inputs(db.read_sql, runs["fit-freight"], runs["fit-transit"], runs["forecast"])
    build = network_builder(frames, typed_values(params), rent)
    result = run_scenarios(specs, build, base, snapshot_rows(params, {"hub.rent": rent}, base, runs),
                           robustness=robustness_cases(params))
    with db.connect() as conn:
        run_id = save_scenario_run(conn, result, root, started_at=started)
        conn.commit()
    for line in scenario_summary(result):
        print(line)
    status = "PASS" if result.passed else "FAIL"
    print(f"\nmodel run {run_id} ({status}): {result.note}.")
    return 0 if result.passed else 1


def _read_rows(read, sql: str, run_id: int) -> list[dict]:
    """Rows of one stored run as dicts: numeric as float, SQL NULL as None (never NaN)."""
    from hubnet.network_inputs import _decimals_to_float

    frame = _decimals_to_float(read(sql, {"run": int(run_id)}))
    return frame.astype(object).where(frame.notna(), None).to_dict("records")


def _cmd_no_speedup() -> int:
    from hubnet import db
    from hubnet import no_speedup as ns
    from hubnet.config import ConfigError, load_base, load_scenarios, load_sensitivity, project_root
    from hubnet.model_store import latest_pass_run, latest_pass_sweep_run, save_no_speedup_run
    from hubnet.network_inputs import NetworkInputError, design_shift_at, read_inputs, typed_values
    from hubnet.params import load_parameters, resolve_pointer
    from hubnet.scenarios import network_builder as scenario_builder
    from hubnet.sensitivity import network_builder as sweep_builder
    from hubnet.sensitivity import snapshot_rows

    started = _now()
    root = project_root()
    try:
        params = load_parameters(root)
        base = load_base(root)
        specs = ns.select_scenarios(load_scenarios(root, base, params))
        sweep = ns.check_sweep(load_sensitivity(root, base, params)[ns.SWEEP_ID])
    except (ConfigError, ns.NoSpeedupError) as exc:
        print(f"no-speedup could not start: {exc}")
        return 1
    with db.connect() as conn:
        runs = {c: latest_pass_run(conn, c) for c in ("fit-freight", "fit-transit", "forecast")}
        base_runs = {"scenarios": latest_pass_run(conn, "scenarios"), "sensitivity": latest_pass_sweep_run(conn, ns.SWEEP_ID)}
        missing = [c for c, r in {**runs, **base_runs}.items() if r is None]
        if missing:
            print(f"no-speedup could not start: no PASS run of {', '.join(missing)} (sensitivity: one with SW9); "
                  "run those commands first")
            return 1
        rent = float(resolve_pointer(conn, params["hub.rent"], "value"))
    base_summary = _read_rows(db.read_sql, "SELECT * FROM model.scenario_summary WHERE run_id = :run", base_runs["scenarios"])
    base_points = _read_rows(db.read_sql, "SELECT * FROM model.sensitivity_point WHERE run_id = :run AND sweep_id = 'SW9'",
                             base_runs["sensitivity"])
    snaps = {c: _read_rows(db.read_sql, "SELECT param_key, value FROM model.param_snapshot WHERE run_id = :run", r)
             for c, r in base_runs.items()}
    frames = read_inputs(db.read_sql, runs["fit-freight"], runs["fit-transit"], runs["forecast"])
    fit_row = frames["transit_fit"].iloc[0]
    coef = dict(zip(frames["transit_coef"]["term"], frames["transit_coef"]["estimate"].astype(float)))
    try:
        shifts = (float(fit_row["design_shift"]), design_shift_at(fit_row, coef, ns.VARIANT_PHI))
        snapshot = ns.variant_snapshot(snapshot_rows(params, {"hub.rent": rent}, base, runs), *shifts, base_runs)
    except (NetworkInputError, ns.NoSpeedupError) as exc:
        print(f"no-speedup could not start: {exc}")
        return 1
    for command, rows in snaps.items():
        bad = ns.snapshot_mismatches(rows, snapshot)
        if bad:
            print(f"no-speedup could not start: base {command} run {base_runs[command]} was made with other settings "
                  f"({', '.join(bad[:8])}); re-run hubnet {command} first")
            return 1
    values = typed_values(params)
    result = ns.run_variant(specs, sweep, scenario_builder(frames, values, rent, transit_phi=ns.VARIANT_PHI),
                            sweep_builder(frames, values, rent, transit_phi=ns.VARIANT_PHI), base, snapshot,
                            base_summary, shifts)
    with db.connect() as conn:
        run_id = save_no_speedup_run(conn, result, root, started_at=started)
        conn.commit()
    for line in ns.comparison_lines(result, base_summary, base_points, base_runs):
        print(line)
    status = "PASS" if result.passed else "FAIL"
    print(f"\nmodel run {run_id} ({status}): {result.note}.")
    return 0 if result.passed else 1


def _cmd_kpis() -> int:
    from hubnet import db
    from hubnet import route_kpis as rk
    from hubnet.config import ConfigError, load_base, load_scenarios, project_root, scenario_factors
    from hubnet.model_store import latest_pass_run, save_kpi_run
    from hubnet.network_inputs import read_inputs, typed_values
    from hubnet.params import load_parameters, resolve_pointer
    from hubnet.scenarios import _overrides
    from hubnet.sensitivity import snapshot_rows

    started = _now()
    root = project_root()
    try:
        params = load_parameters(root)
        base = load_base(root)
        specs = load_scenarios(root, base, params)
    except ConfigError as exc:
        print(f"kpis could not start: {exc}")
        return 1
    with db.connect() as conn:
        runs = {c: latest_pass_run(conn, c) for c in ("fit-freight", "fit-transit", "forecast")}
        sources = {c: latest_pass_run(conn, c) for c in rk.SOURCE_COMMANDS}
        missing = [c for c, r in {**runs, **sources}.items() if r is None]
        if missing:
            print(f"kpis could not start: no PASS run of {', '.join(missing)}; run those commands first")
            return 1
        rent = float(resolve_pointer(conn, params["hub.rent"], "value"))
    snapshot = snapshot_rows(params, {"hub.rent": rent}, base, {**runs, **sources})
    loaded = []
    for command, run_id in sources.items():
        snap = _read_rows(db.read_sql, "SELECT param_key, value FROM model.param_snapshot WHERE run_id = :run", run_id)
        bad = rk.snapshot_mismatches(snap, snapshot)
        if bad:
            print(f"kpis could not start: {command} run {run_id} was made with other settings "
                  f"({', '.join(bad[:8])}); re-run hubnet {command} first")
            return 1
        summary = _read_rows(db.read_sql, "SELECT * FROM model.scenario_summary WHERE run_id = :run "
                             "ORDER BY scenario_id, volume_level", run_id)
        flows: dict = {}
        for f in _read_rows(db.read_sql, "SELECT scenario_id, volume_level, flow_id, route, hub_id, shipments "
                            "FROM model.scenario_flow WHERE run_id = :run", run_id):
            flows.setdefault((f["scenario_id"], f["volume_level"]), []).append(f)
        try:
            phi = rk.source_phi(command, snap)
        except rk.RouteKpiError as exc:
            print(f"kpis could not start: {exc}")
            return 1
        loaded.append(rk.Source(int(run_id), command, summary, flows, phi))
    frames = read_inputs(db.read_sql, runs["fit-freight"], runs["fit-transit"], runs["forecast"])
    values = typed_values(params)
    try:
        result = rk.run_route_kpis(
            loaded, lambda sid: _overrides(scenario_factors(specs, sid)),
            lambda phi, ov: rk.route_tables(frames, {**values, **dict(ov)}, rent, transit_phi=phi), snapshot)
    except rk.RouteKpiError as exc:
        print(f"kpis could not run: {exc}")
        return 1
    with db.connect() as conn:
        run_id = save_kpi_run(conn, result, root, started_at=started)
        conn.commit()
    for line in rk.kpi_lines(result, loaded):
        print(line)
    status = "PASS" if result.passed else "FAIL"
    print(f"\nmodel run {run_id} ({status}): {result.note}.")
    return 0 if result.passed else 1


def _cmd_export(check: bool) -> int:
    import psycopg

    from hubnet import db
    from hubnet import export as ex
    from hubnet.config import ConfigError, load_base, project_root

    root = project_root()
    try:
        final = ex.load_final_runs(root)
        base = load_base(root)
    except (ex.ExportError, ConfigError) as exc:
        print(f"export could not start: {exc}")
        return 1
    if not check:
        head, clean = ex.git_state(root)
        if clean is False:
            print("export could not start: uncommitted changes outside outputs/; commit first (git status)")
            return 1
    with db.connect() as conn:
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ      # one consistent snapshot
        conn.read_only = True
        try:
            result = ex.build_export(conn, root, final, solver=ex.solver_settings(base))
        except ex.ExportError as exc:
            print(f"export refused (nothing written): {exc}")
            return 1
        conn.rollback()
    out = root / ex.OUT_DIR
    if check:
        diffs = ex.compare_export(result, out)
        for line in diffs:
            print(f"  DIFFERENT {line}")
        n = len(result.files)
        print(f"export check: {n - sum(d.endswith('content differs') for d in diffs)} of {n} tables identical; "
              + ("outputs/ matches the database." if not diffs else f"{len(diffs)} difference(s)."))
        return 0 if not diffs else 1
    ex.write_export(result, out)
    for line in ex.export_lines(result):
        print(line)
    print(f"Wrote {ex.OUT_DIR.as_posix()}/{ex.TABLES_DIR}/ and {ex.OUT_DIR.as_posix()}/{ex.MANIFEST} "
          f"(commit {result.manifest['export']['commit']}).")
    return 0


def _cmd_freeze(check: bool) -> int:
    from hubnet import db
    from hubnet import freeze as fz
    from hubnet.config import project_root
    from hubnet.export import ExportError, load_final_runs

    root = project_root()
    try:
        final = load_final_runs(root)
    except ExportError as exc:
        print(f"freeze could not start: {exc}")
        return 1
    with db.connect() as conn:
        if conn.execute("SELECT to_regclass('model.final_run')").fetchone()[0] is None:
            print("freeze could not start: model.final_run does not exist; run: hubnet build-sql")
            return 1
        if check:
            diffs = fz.differences(final, fz.stored(conn))
            for line in diffs:
                print(f"  DIFFERENT {line}")
            print("model.final_run matches config/final_runs.yaml." if not diffs else f"{len(diffs)} difference(s).")
            return 0 if not diffs else 1
        try:
            rows = fz.freeze(conn, final)
        except fz.FreezeError as exc:
            conn.rollback()
            print(f"freeze refused (nothing changed): {exc}")
            return 1
        conn.commit()
    for r in rows:
        print(f"  {r.run_id:>5}  {r.command:<12} {r.role}")
    print(f"model.final_run now holds {len(rows)} frozen runs from config/final_runs.yaml.")
    return 0


def _cmd_figures() -> int:
    from hubnet import figures as fg
    from hubnet.config import project_root

    out = project_root() / "outputs"
    try:
        index = fg.write_figures(out)
    except fg.FigureError as exc:
        print(f"figures could not be drawn (nothing written): {exc}")
        return 1
    for item in index:
        print(f"{item['file']:<34} {item['title']}")
    print(f"Wrote {len(index)} figures and outputs/{fg.FIG_DIR}/{fg.INDEX}.")
    return 0


def _cmd_compare(left: str, right: str, runs: list[str]) -> int:
    from hubnet.compare import CompareError, compare, parse_pairs, summary

    try:
        diffs = compare(left, right, parse_pairs(runs))
    except CompareError as exc:
        print(f"compare could not run: {exc}")
        return 1
    print(f"compare {left} (left) with {right} (right)")
    for line in summary(diffs):
        print(line)
    return 0 if all(d.same for d in diffs) else 1


def _cmd_run_all(database: str, until: str) -> int:
    """Run STAGES up to `until` on `database`; print one line per stage with its exit code and minutes."""
    os.environ["PGDATABASE"] = database          # db.load_settings() never overrides an environment variable
    runners = {
        "load": _cmd_load, "build-sql": _cmd_build_sql, "check": _cmd_check,
        "fit-freight": _cmd_fit_freight, "fit-transit": _cmd_fit_transit, "forecast": _cmd_forecast,
        "inputs": _cmd_inputs, "sensitivity": lambda: _cmd_sensitivity(["all"]), "scenarios": _cmd_scenarios,
        "no-speedup": _cmd_no_speedup, "kpis": _cmd_kpis,
    }
    print(f"run-all on database {database}, stages {STAGES[0]} -> {until}")
    done: list[tuple[str, int, float]] = []
    for stage in STAGES[: STAGES.index(until) + 1]:
        print(f"\n===== run-all: {stage} =====", flush=True)
        start = time.perf_counter()
        code = runners[stage]()
        done.append((stage, code, (time.perf_counter() - start) / 60))
        if code != 0:
            break
    print("\n===== run-all summary =====")
    for stage, code, minutes in done:
        print(f"{stage:<12} {'OK' if code == 0 else 'FAILED':<7} {minutes:7.1f} min")
    failed = [stage for stage, code, _ in done if code != 0]
    if failed:
        print(f"run-all STOPPED at {failed[0]}; later stages were not run.")
        return done[-1][1]
    print(f"run-all complete: {len(done)} stages on {database}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and run the chosen command. Returns the process exit code."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "load":
        return _cmd_load()
    if args.command == "build-sql":
        return _cmd_build_sql()
    if args.command == "check":
        return _cmd_check()
    if args.command == "fit-freight":
        return _cmd_fit_freight()
    if args.command == "fit-transit":
        return _cmd_fit_transit()
    if args.command == "forecast":
        return _cmd_forecast()
    if args.command == "inputs":
        return _cmd_inputs()
    if args.command == "sensitivity":
        return _cmd_sensitivity(args.sweep)
    if args.command == "scenarios":
        return _cmd_scenarios()
    if args.command == "no-speedup":
        return _cmd_no_speedup()
    if args.command == "kpis":
        return _cmd_kpis()
    if args.command == "export":
        return _cmd_export(args.check)
    if args.command == "figures":
        return _cmd_figures()
    if args.command == "freeze":
        return _cmd_freeze(args.check)
    if args.command == "run-all":
        return _cmd_run_all(args.database, args.until)
    if args.command == "compare":
        return _cmd_compare(args.left, args.right, args.runs)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
