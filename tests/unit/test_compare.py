"""hubnet compare (Phase 10, CN-81 part B): run pairing, the row text that is hashed, the summary, and that a
bad --runs value stops before any database work."""
import pytest

from hubnet.__main__ import build_parser, main
from hubnet.compare import EXCLUDED, CompareError, Fingerprint, TableDiff, parse_pairs, row_expression, summary


def test_pairs_parse_and_bad_pairs_are_refused():
    assert parse_pairs(["116=1", " 117 = 2"]) == {116: 1, 117: 2}
    assert parse_pairs([]) == {}
    for bad in (["116"], ["a=1"], ["116=1", "116=2"], ["116=1", "117=1"], ["116=-1"]):
        with pytest.raises(CompareError):
            parse_pairs(bad)


def test_row_text_skips_volatile_columns_and_labels_run_ids():
    text = row_expression(["run_id", "command", "started_at", "git_commit", "freight_run_id", "cost"],
                          {116: "fit-freight#1", 641: "inputs#2"}).as_string(None)
    assert '"started_at"' not in text and '"git_commit"' not in text
    assert "WHEN 116 THEN 'fit-freight#1' WHEN 641 THEN 'inputs#2'" in text
    assert text.count("CASE") == 2                       # run_id and freight_run_id are both relabelled
    assert '"command"::text' in text and '"cost"::text' in text
    assert {"_loaded_at", "started_at", "finished_at", "git_commit", "hubnet_version", "solve_seconds"} == EXCLUDED


def test_a_run_id_held_as_a_parameter_value_is_relabelled_too():
    text = row_expression(["run_id", "param_key", "value", "unit"], {116: "fit-freight#1"}).as_string(None)
    assert "CASE WHEN \"unit\" = 'run_id' THEN CASE \"value\"::bigint WHEN 116 THEN 'fit-freight#1'" in text
    assert "ELSE \"value\"::text END" in text
    assert "CASE \"value\"" not in row_expression(["value", "unit"], None).as_string(None)


def test_without_runs_every_kept_column_is_plain_text():
    text = row_expression(["run_id", "_loaded_at", "x"], None).as_string(None)
    assert "CASE" not in text and '"_loaded_at"' not in text and '"run_id"::text' in text


def test_summary_marks_missing_and_different_tables():
    a, b = Fingerprint("s.a", 3, "d1"), Fingerprint("s.a", 3, "d2")
    diffs = [TableDiff("s.a", a, a), TableDiff("s.b", a, b), TableDiff("s.c", a, None)]
    assert [d.same for d in diffs] == [True, False, False]
    lines = summary(diffs)
    assert lines[-1] == "1 of 3 tables identical; DIFFERENT: s.b, s.c"
    assert lines[3].split()[-3:] == ["3", "-", "DIFFERENT"]


def test_parser_and_bad_runs_stop_before_the_database(capsys):
    args = build_parser().parse_args(["compare", "--left", "a", "--right", "b_test", "--runs", "1=2"])
    assert (args.command, args.left, args.right, args.runs) == ("compare", "a", "b_test", ["1=2"])
    assert main(["compare", "--left", "a", "--right", "b", "--runs", "x"]) == 1
    assert "compare could not run: run pair 'x'" in capsys.readouterr().out
