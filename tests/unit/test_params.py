"""Unit tests for hubnet.params (no database needed)."""
import pytest

from hubnet.params import ParameterError, load_parameters


def _write(tmp_path, body):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "parameters.yaml").write_text("parameters:\n" + body, encoding="utf-8")
    return tmp_path


def test_project_file_loads_30_parameters_with_2_pointers():
    params = load_parameters()
    assert len(params) == 30
    assert sorted(p.name for p in params.values() if p.is_pointer) == ["hub.rent", "linehaul.tariff"]
    assert all(p.low <= p.value <= p.high for p in params.values() if not p.is_pointer)


def test_value_outside_range_is_rejected(tmp_path):
    root = _write(tmp_path, '  a: {value: 5, low: 6, high: 9, unit: u, class: ASM, source: s}\n')
    with pytest.raises(ParameterError, match="low <= value <= high"):
        load_parameters(root)


def test_missing_source_is_rejected(tmp_path):
    root = _write(tmp_path, '  a: {value: 5, low: 1, high: 9, unit: u, class: ASM}\n')
    with pytest.raises(ParameterError, match="missing source"):
        load_parameters(root)


def test_duplicate_key_is_rejected(tmp_path):
    line = '  a: {value: 5, low: 1, high: 9, unit: u, class: ASM, source: s}\n'
    root = _write(tmp_path, line + line)
    with pytest.raises(ParameterError, match="duplicate key"):
        load_parameters(root)


def test_pointer_with_typed_number_is_rejected(tmp_path):
    root = _write(tmp_path, '  a: {value: 5, unit: u, class: EXT, source: s, ref: {view: ref.v, column: c}}\n')
    with pytest.raises(ParameterError, match="must not also carry typed numbers"):
        load_parameters(root)


def test_assumption_cannot_point_to_ref(tmp_path):
    root = _write(tmp_path, '  a: {unit: u, class: ASM, source: s, ref: {view: ref.v, column: c}}\n')
    with pytest.raises(ParameterError, match="only EXT"):
        load_parameters(root)
