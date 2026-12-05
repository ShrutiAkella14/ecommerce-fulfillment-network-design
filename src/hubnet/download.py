"""Get the 9 Olist CSVs into data/raw and prove they are the files the project was built on (Phase 10, step 18k).

The archive comes from Kaggle (dataset olistbr/brazilian-ecommerce, CC BY-NC-SA 4.0); it is never committed.
Only the 9 files named in config/raw_files.yaml are extracted, and each is then checked with R03 (size and
SHA-256 against the manifest), the same check `hubnet load` runs. A file that does not match is reported and
the run fails, so a changed upstream release cannot slip into the pipeline unnoticed.
"""

from __future__ import annotations

import shutil
import tempfile
import zipfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from hubnet.config import RawFile, load_raw_manifest
from hubnet.ingest import CheckResult, verify_files

DATASET = "olistbr/brazilian-ecommerce"


class DownloadError(RuntimeError):
    """The archive could not be fetched or does not hold the expected files."""


def kaggle_download(dest: Path) -> Path:
    """Download the dataset archive with the Kaggle API into `dest`; return the zip path.

    Needs a Kaggle API token (kaggle.json in the folder the Kaggle client expects, or the KAGGLE_USERNAME /
    KAGGLE_KEY environment variables). The token is read by the Kaggle client only, never by this project.
    """
    try:
        # importing the kaggle package already authenticates, and raises OSError when no token is found
        from kaggle.api.kaggle_api_extended import KaggleApi

        api = KaggleApi()
        api.authenticate()
    except Exception as exc:
        raise DownloadError(f"Kaggle authentication failed ({exc}). Put your API token in kaggle.json "
                            "(see https://github.com/Kaggle/kaggle-api) or set KAGGLE_USERNAME and KAGGLE_KEY; "
                            "or download the archive by hand from "
                            f"https://www.kaggle.com/datasets/{DATASET}, put the 9 CSVs in data/raw and run "
                            "with --check") from exc
    api.dataset_download_files(DATASET, path=str(dest), unzip=False, quiet=False)
    zips = sorted(dest.glob("*.zip"))
    if len(zips) != 1:
        raise DownloadError(f"expected one archive from Kaggle in {dest}, found {[z.name for z in zips]}")
    return zips[0]


def extract(archive: Path, files: list[RawFile], raw_dir: Path, force: bool = False) -> list[str]:
    """Copy the manifest's files out of the archive into raw_dir (matched by file name, any folder inside the
    zip). Refuses to overwrite an existing file unless force is set. Returns the names written."""
    wanted = {f.file for f in files}
    with zipfile.ZipFile(archive) as zf:
        members = {PurePosixPath(m.filename).name: m for m in zf.infolist() if not m.is_dir()}
        missing = sorted(wanted - set(members))
        if missing:
            raise DownloadError(f"the archive has no {', '.join(missing)}")
        existing = sorted(name for name in wanted if (raw_dir / name).exists())
        if existing and not force:
            raise DownloadError(f"{len(existing)} file(s) already in {raw_dir} ({', '.join(existing)}); "
                                "use --check to verify them, or --force to replace them")
        raw_dir.mkdir(parents=True, exist_ok=True)
        for name in sorted(wanted):
            with zf.open(members[name]) as src, (raw_dir / name).open("wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
    return sorted(wanted)


def get_raw_data(root: Path, check_only: bool = False, force: bool = False,
                 downloader: Callable[[Path], Path] = kaggle_download) -> list[CheckResult]:
    """Download (unless check_only), extract and verify; return the R03 results, one per manifest file."""
    files = load_raw_manifest(root)
    raw_dir = root / "data" / "raw"
    if not check_only:
        with tempfile.TemporaryDirectory(prefix="olist_") as tmp:
            extract(downloader(Path(tmp)), files, raw_dir, force=force)
    return verify_files(files, raw_dir)
