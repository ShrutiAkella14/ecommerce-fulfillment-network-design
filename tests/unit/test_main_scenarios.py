"""hubnet scenarios: the parser knows the command; a broken scenarios file stops before any database work."""
import shutil

from hubnet.__main__ import build_parser, main
from hubnet.config import project_root


def test_parser_has_scenarios_command():
    assert build_parser().parse_args(["scenarios"]).command == "scenarios"


def test_broken_scenarios_file_is_refused(tmp_path, monkeypatch, capsys):
    root = project_root()
    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    (tmp_path / "config").mkdir()
    for name in ("parameters.yaml", "base.yaml", "scenarios.yaml"):
        shutil.copy(root / "config" / name, tmp_path / "config" / name)
    path = tmp_path / "config" / "scenarios.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("adoption: 0.5", "adoption: 2"), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["scenarios"]) == 1
    assert "scenarios could not start: S07_partial_adoption_50: adoption must be in (0, 1)" in capsys.readouterr().out
