"""scripts/download_data.py and hubnet.download (Phase 10, step 18k), without the network: a fake downloader
returns a zip of synthetic files whose manifest is written for the test, so extraction, the overwrite guard and
the R03 verification are exercised end to end."""
import hashlib
import importlib.util
import sys
import types
import zipfile
from pathlib import Path

import pytest

from hubnet.config import RawFile, project_root
from hubnet.download import DownloadError, extract, get_raw_data, kaggle_download

ROOT = project_root(Path(__file__).parent)
NAMES = ["a_dataset.csv", "b_dataset.csv"]


def _project(tmp_path: Path, archive_folder: str = "") -> tuple[Path, Path]:
    """A throw-away project root with a 2-file manifest, and a zip holding those files (plus one extra)."""
    src = tmp_path / "src"
    src.mkdir()
    entries = []
    for i, name in enumerate(NAMES):
        data = f"id,value\n{i},x\n".encode()
        (src / name).write_bytes(data)
        entries.append(f"  - {{table: t{i}, file: {name}, size_bytes: {len(data)}, "
                       f"sha256: {hashlib.sha256(data).hexdigest()}, rows: 1}}")
    root = tmp_path / "proj"
    (root / "config").mkdir(parents=True)
    (root / "pyproject.toml").write_text("", encoding="utf-8")
    (root / "config" / "raw_files.yaml").write_text("files:\n" + "\n".join(entries) + "\n", encoding="utf-8")
    archive = tmp_path / "olist.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        for name in NAMES:
            zf.write(src / name, archive_folder + name)
        zf.writestr("readme.txt", "not in the manifest")
    return root, archive


def _fake(archive: Path):
    def download(dest: Path) -> Path:
        target = dest / archive.name
        target.write_bytes(archive.read_bytes())
        return target
    return download


def test_download_extracts_only_the_manifest_files_and_verifies_them(tmp_path):
    root, archive = _project(tmp_path, archive_folder="nested/")
    results = get_raw_data(root, downloader=_fake(archive))
    assert [(r.check_id, r.passed) for r in results] == [("R03", True), ("R03", True)]
    assert sorted(p.name for p in (root / "data" / "raw").iterdir()) == NAMES


def test_existing_files_are_never_overwritten_without_force(tmp_path):
    root, archive = _project(tmp_path)
    get_raw_data(root, downloader=_fake(archive))
    with pytest.raises(DownloadError, match="already in .*use --check to verify them, or --force"):
        get_raw_data(root, downloader=_fake(archive))
    (root / "data" / "raw" / NAMES[0]).write_text("edited\n", encoding="utf-8")
    assert [r.passed for r in get_raw_data(root, check_only=True)] == [False, True]
    assert [r.passed for r in get_raw_data(root, force=True, downloader=_fake(archive))] == [True, True]


def test_a_changed_or_missing_file_fails_r03(tmp_path):
    root, archive = _project(tmp_path)
    get_raw_data(root, downloader=_fake(archive))
    (root / "data" / "raw" / NAMES[1]).unlink()
    results = get_raw_data(root, check_only=True)
    assert [r.passed for r in results] == [True, False] and "missing file" in results[1].detail


def test_an_archive_without_a_manifest_file_is_refused(tmp_path):
    files = [RawFile("t0", "a_dataset.csv", 1, "0" * 64, 1), RawFile("t9", "zzz.csv", 1, "0" * 64, 1)]
    _, archive = _project(tmp_path)
    with pytest.raises(DownloadError, match="the archive has no zzz.csv"):
        extract(archive, files, tmp_path / "raw")


def test_script_exit_codes_and_messages(tmp_path, monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location("download_data", ROOT / "scripts" / "download_data.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    root, archive = _project(tmp_path)
    monkeypatch.chdir(root)
    assert script.main(["--check"]) == 1                                  # nothing downloaded yet
    assert "2 of 2 files do not match config/raw_files.yaml" in capsys.readouterr().out
    monkeypatch.setattr(script, "get_raw_data",
                        lambda r, check_only, force: get_raw_data(r, check_only, force, downloader=_fake(archive)))
    assert script.main([]) == 0
    assert "All 2 files match config/raw_files.yaml. Next: hubnet run-all --database <name>" in capsys.readouterr().out
    assert script.main([]) == 1 and "use --check" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        script.main(["--check", "--force"])


def test_without_a_kaggle_token_the_download_stops_with_instructions(tmp_path, monkeypatch):
    """The real client is replaced by a stand-in that fails the way kaggle 1.6 does without a token (the real
    package starts a worker pool on import, which is not wanted in a unit test)."""
    class NoTokenApi:
        def authenticate(self):
            raise OSError("Could not find kaggle.json")

        def dataset_download_files(self, *args, **kwargs):              # pragma: no cover - must not be reached
            raise AssertionError("download attempted without a token")

    fake = types.ModuleType("kaggle.api.kaggle_api_extended")
    fake.KaggleApi = NoTokenApi
    for name in ("kaggle", "kaggle.api"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setitem(sys.modules, "kaggle.api.kaggle_api_extended", fake)
    with pytest.raises(DownloadError) as info:
        kaggle_download(tmp_path)
    assert "Kaggle authentication failed (Could not find kaggle.json)" in str(info.value)
    assert "--check" in str(info.value) and list(tmp_path.glob("*.zip")) == []
