"""Unit tests for hubnet.bi: identifier validation and query building (no database)."""
import pytest

from hubnet.bi import BiViewError, view_query


def test_view_query_selects_all_columns():
    assert view_query("v_lane_performance") == 'SELECT * FROM bi."v_lane_performance"'


def test_view_query_selects_named_columns_in_order():
    assert view_query("v_dim_state", ["state", "region_code"]) == (
        'SELECT "state", "region_code" FROM bi."v_dim_state"'
    )


@pytest.mark.parametrize(
    "name",
    ["lane_performance", "v_lane; DROP TABLE core.fact_order", "mart.v_x", 'v_"x"', "V_UPPER", ""],
)
def test_view_query_rejects_names_outside_the_bi_pattern(name):
    with pytest.raises(BiViewError):
        view_query(name)


@pytest.mark.parametrize("columns", [[], ["state; --"], ["State"]])
def test_view_query_rejects_bad_column_lists(columns):
    with pytest.raises(BiViewError):
        view_query("v_dim_state", columns)
