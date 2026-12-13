"""`hubnet freeze` (Phase 12, step 20a): the comparison of config/final_runs.yaml with model.final_run, and the
command line. The database part runs in tests/integration/test_freeze_store.py."""
import pytest

from hubnet import freeze as fz
from hubnet.__main__ import build_parser, main
from hubnet.export import FinalRun

A, B, C = FinalRun(116, "fit-freight", "freight"), FinalRun(615, "scenarios", "scen"), FinalRun(908, "kpis", "kpis")


def test_differences_names_missing_extra_and_changed_runs():
    assert fz.differences([A, B], [A, B]) == []
    assert fz.differences([A, B], [B, FinalRun(116, "fit-freight", "other role"), C]) == [
        "run 908 is in model.final_run but not in final_runs.yaml",
        "run 116 differs: yaml (fit-freight, freight) vs table (fit-freight, other role)"]
    assert fz.differences([A, C], [A]) == ["run 908 is in final_runs.yaml but not in model.final_run"]


def test_parser_has_freeze_with_check():
    assert build_parser().parse_args(["freeze"]).check is False
    assert build_parser().parse_args(["freeze", "--check"]).check is True


class FakeConn:
    def __init__(self, table=True):
        self.table, self.committed, self.rolled_back = table, False, False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        outer = self

        class Result:
            def fetchone(self):
                return ("model.final_run" if outer.table else None,)
        return Result()

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


@pytest.fixture
def fake(monkeypatch):
    import hubnet.db as db
    conn = FakeConn()
    monkeypatch.setattr(db, "connect", lambda *a, **k: conn)
    return conn


def test_cli_freeze_commits_and_prints_the_runs(monkeypatch, fake, capsys):
    monkeypatch.setattr(fz, "freeze", lambda conn, final: list(final))
    assert main(["freeze"]) == 0
    out = capsys.readouterr().out
    assert fake.committed and "model.final_run now holds 9 frozen runs" in out and "  908  kpis" in out


def test_cli_freeze_refusal_rolls_back(monkeypatch, fake, capsys):
    def refuse(conn, final):
        raise fz.FreezeError("frozen run 908 (kpis): status FAIL, not PASS")
    monkeypatch.setattr(fz, "freeze", refuse)
    assert main(["freeze"]) == 1
    assert fake.rolled_back and not fake.committed
    assert "freeze refused (nothing changed): frozen run 908 (kpis): status FAIL, not PASS" in capsys.readouterr().out


def test_cli_check_reports_differences(monkeypatch, fake, capsys):
    monkeypatch.setattr(fz, "stored", lambda conn: [])
    assert main(["freeze", "--check"]) == 1
    out = capsys.readouterr().out
    assert "DIFFERENT run 116 is in final_runs.yaml but not in model.final_run" in out and "9 difference(s)." in out


def test_cli_without_the_table_asks_for_build_sql(monkeypatch, capsys):
    import hubnet.db as db
    monkeypatch.setattr(db, "connect", lambda *a, **k: FakeConn(table=False))
    assert main(["freeze"]) == 1
    assert "model.final_run does not exist; run: hubnet build-sql" in capsys.readouterr().out
