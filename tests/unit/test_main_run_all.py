"""hubnet run-all (Phase 10 step 18g, CN-81 part B): runs the stages in pipeline order on the named database,
stops at --until, and stops at the first stage that fails. The stage commands are replaced by recorders."""
import pytest

import hubnet.__main__ as cli
from hubnet.__main__ import STAGES, build_parser, main

COMMANDS = {
    "load": "_cmd_load", "build-sql": "_cmd_build_sql", "check": "_cmd_check", "fit-freight": "_cmd_fit_freight",
    "fit-transit": "_cmd_fit_transit", "forecast": "_cmd_forecast", "inputs": "_cmd_inputs",
    "sensitivity": "_cmd_sensitivity", "scenarios": "_cmd_scenarios", "no-speedup": "_cmd_no_speedup",
    "kpis": "_cmd_kpis",
}


@pytest.fixture
def calls(monkeypatch):
    """Replace every stage command; record (stage, database, args). A stage in `fail` returns 1."""
    log, fail = [], set()

    def recorder(stage):
        def run(*args):
            log.append((stage, cli.os.environ["PGDATABASE"], args))
            return 1 if stage in fail else 0
        return run

    for stage, name in COMMANDS.items():
        monkeypatch.setattr(cli, name, recorder(stage))
    monkeypatch.setenv("PGDATABASE", "olist_network")
    return log, fail


def test_stages_are_the_documented_run_order():
    assert STAGES == tuple(COMMANDS)
    assert ("load -> build-sql -> check -> fit-freight -> fit-transit -> forecast -> inputs -> sensitivity -> scenarios "
            "-> no-speedup -> kpis") in build_parser().description


def test_database_is_required_and_until_must_be_a_stage(capsys):
    with pytest.raises(SystemExit):
        build_parser().parse_args(["run-all"])
    with pytest.raises(SystemExit):
        build_parser().parse_args(["run-all", "--database", "x_test", "--until", "optimize"])
    args = build_parser().parse_args(["run-all", "--database", "x_test"])
    assert (args.command, args.database, args.until) == ("run-all", "x_test", "kpis")


def test_runs_every_stage_in_order_on_the_named_database(calls, capsys):
    log, _ = calls
    assert main(["run-all", "--database", "olist_network_test"]) == 0
    assert [stage for stage, _, _ in log] == list(STAGES)
    assert {db for _, db, _ in log} == {"olist_network_test"}
    assert dict((stage, args) for stage, _, args in log)["sensitivity"] == (["all"],)
    out = capsys.readouterr().out
    assert "run-all complete: 11 stages on olist_network_test." in out


def test_until_stops_after_that_stage(calls, capsys):
    log, _ = calls
    assert main(["run-all", "--database", "olist_network_test", "--until", "inputs"]) == 0
    assert [stage for stage, _, _ in log] == list(STAGES[:7])


def test_first_failing_stage_stops_the_run_and_sets_the_exit_code(calls, capsys):
    log, fail = calls
    fail.add("check")
    assert main(["run-all", "--database", "olist_network_test"]) == 1
    assert [stage for stage, _, _ in log] == ["load", "build-sql", "check"]
    out = capsys.readouterr().out
    assert "check        FAILED" in out and "run-all STOPPED at check; later stages were not run." in out
