"""Static checks on sql/70_model/71_bi_model_views.sql (Phase 12, step 20b; no database needed)."""
import re

from hubnet import bi
from hubnet.config import project_root

SQL = project_root() / "sql" / "70_model" / "71_bi_model_views.sql"
VIEW = re.compile(r"CREATE VIEW bi\.(v_[a-z0-9_]+) AS(.*?);", re.S)


def _views() -> dict[str, str]:
    return {m.group(1): m.group(2) for m in VIEW.finditer(SQL.read_text(encoding="utf-8"))}


def test_the_file_defines_exactly_the_listed_model_views():
    assert sorted(_views()) == sorted(bi.MODEL_VIEWS)


def test_every_model_view_reads_only_frozen_runs():
    assert [name for name, body in _views().items() if "model.final_run" not in body] == []


def test_every_model_table_join_is_gated_by_a_frozen_run():
    """Each model.<table> a view reads (other than run / final_run) is joined to model.final_run on its run_id."""
    for name, body in _views().items():
        tables = set(re.findall(r"model\.([a-z_]+) (\w+)", body)) - {("final_run", "f"), ("final_run", "fk"),
                                                                       ("final_run", "fi")}
        for table, alias in tables:
            if table in ("run", "final_run"):
                continue
            assert re.search(rf"ON f\w*\.run_id = {alias}\.run_id", body), f"{name}: model.{table} {alias} not gated"
