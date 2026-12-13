"""Unit test for the SQL build plan (no database needed)."""

from hubnet.sqlrun import build_plan


def test_build_plan_order_and_excludes_raw(tmp_path):
    for rel in [
        "00_schemas.sql",
        "10_raw/10_raw_tables.sql",
        "20_stg/21_b.sql",
        "20_stg/20_a.sql",
        "40_core/40_core_functions.sql",
        "90_dq/90_checks.sql",
        "95_access/95_reader.sql",
    ]:
        path = tmp_path / "sql" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("select 1;", encoding="ascii")
    plan = [p.relative_to(tmp_path / "sql").as_posix() for p in build_plan(tmp_path)]
    assert plan == [
        "00_schemas.sql",
        "20_stg/20_a.sql",
        "20_stg/21_b.sql",
        "40_core/40_core_functions.sql",
        "90_dq/90_checks.sql",
        "95_access/95_reader.sql",
    ]
