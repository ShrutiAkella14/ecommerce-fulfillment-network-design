"""Phase 10 step 18d: the `db` marker splits off the tests that need PostgreSQL, and the known third-party
pyparsing deprecation warnings are filtered by their exact message shape (nothing else is silenced)."""
import tomllib
from pathlib import Path

pytest_plugins = ["pytester"]

TESTS = Path(__file__).resolve().parents[1]


def test_pyproject_registers_the_marker_and_the_filter():
    cfg = tomllib.loads((TESTS.parent / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["pytest"]["ini_options"]
    assert any(m.startswith("db:") for m in cfg["markers"])
    assert cfg["filterwarnings"] == ["ignore:'[A-Za-z]+' (argument is )?deprecated:DeprecationWarning"]


def test_db_marker_follows_the_folder(pytester):
    pytester.makeconftest((TESTS / "conftest.py").read_text(encoding="utf-8"))
    pytester.makeini("[pytest]\nmarkers =\n    db: needs the database\n")
    for folder in ("sql", "integration", "unit"):
        (pytester.path / folder).mkdir()
        (pytester.path / folder / f"test_{folder}.py").write_text("def test_it():\n    assert True\n", encoding="utf-8")
    pytester.runpytest("-m", "not db", "-q", "-p", "no:cacheprovider").assert_outcomes(passed=1, deselected=2)
    pytester.runpytest("-m", "db", "-q", "-p", "no:cacheprovider").assert_outcomes(passed=2, deselected=1)


def test_this_offline_test_has_no_db_marker(request):
    assert request.node.get_closest_marker("db") is None
