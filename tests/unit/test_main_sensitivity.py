"""hubnet sensitivity: the parser knows the command; bad sweep ids stop before any database work."""
from hubnet.__main__ import build_parser, main


def test_parser_has_sensitivity_command():
    args = build_parser().parse_args(["sensitivity", "--sweep", "SW1", "DM1"])
    assert args.command == "sensitivity" and args.sweep == ["SW1", "DM1"]


def test_unknown_or_repeated_sweeps_are_refused(capsys):
    assert main(["sensitivity", "--sweep", "SW99"]) == 1
    assert "unknown or repeated sweep id(s) SW99" in capsys.readouterr().out
    assert main(["sensitivity", "--sweep", "SW1", "sw1"]) == 1
    assert "choose from SW1, SW2" in capsys.readouterr().out
