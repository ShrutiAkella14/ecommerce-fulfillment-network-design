"""Unit tests for hubnet.ingest helpers (no database needed)."""

import hashlib

from hubnet.config import RawFile
from hubnet.ingest import count_records, read_header, sha256_of, verify_files


def test_sha256_matches_known_value(tmp_path):
    path = tmp_path / "abc.txt"
    path.write_bytes(b"abc")
    assert sha256_of(path) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_read_header_strips_utf8_bom(tmp_path):
    path = tmp_path / "bom.csv"
    path.write_bytes(b"\xef\xbb\xbfa,b\n1,2\n")
    assert read_header(path) == ["a", "b"]


def test_count_records_counts_records_not_lines(tmp_path):
    path = tmp_path / "multi.csv"
    path.write_bytes(b'id,comment\n1,"first line\nsecond line"\n2,plain\n')
    assert count_records(path) == 2


def test_verify_files_flags_edited_and_missing_files(tmp_path):
    original = b"x\n1\n"
    (tmp_path / "good.csv").write_bytes(original)
    (tmp_path / "edited.csv").write_bytes(b"x\n2\n")
    reference = hashlib.sha256(original).hexdigest()
    files = [
        RawFile("good", "good.csv", len(original), reference, 1),
        RawFile("edited", "edited.csv", len(original), reference, 1),
        RawFile("missing", "missing.csv", 4, "0" * 64, 1),
    ]
    outcome = {r.table: r.passed for r in verify_files(files, tmp_path)}
    assert outcome == {"good": True, "edited": False, "missing": False}
