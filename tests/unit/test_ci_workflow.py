"""The CI workflow (Phase 10, step 18j) runs what it should and nothing that needs the real database or data:
the offline suite, and on a throw-away PostgreSQL service only the test-database modules, on the Python
version pyproject.toml requires."""
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = yaml.safe_load((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))
JOBS = WORKFLOW["jobs"]
TEST_DB_MODULES = ["tests/integration/test_dq_fixtures.py", "tests/integration/test_status_gate.py",
                   "tests/integration/test_no_speedup_store.py", "tests/integration/test_run_timing_store.py",
                   "tests/integration/test_kpi_store.py", "tests/integration/test_export_store.py",
                   "tests/integration/test_freeze_store.py"]


def _runs(job: str) -> str:
    return "\n".join(step.get("run", "") for step in JOBS[job]["steps"])


def test_runs_on_every_push_and_pull_request():
    triggers = WORKFLOW.get("on", WORKFLOW.get(True))          # PyYAML reads the bare key `on` as True
    assert set(triggers) == {"push", "pull_request"}
    assert set(JOBS) == {"offline", "database"}


def test_python_version_matches_pyproject():
    requires = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["requires-python"]
    assert requires == ">=3.12,<3.13"
    for job in JOBS.values():
        setup = next(s for s in job["steps"] if s.get("uses", "").startswith("actions/setup-python"))
        assert setup["with"]["python-version"] == "3.12"


def test_both_jobs_install_the_pinned_requirements_and_the_package():
    for job in JOBS:
        assert "pip install -r requirements.txt" in _runs(job) and "pip install -e ." in _runs(job)


def test_offline_job_runs_the_offline_suite_without_a_database():
    assert 'pytest -m "not db"' in _runs("offline")
    assert "services" not in JOBS["offline"] and "env" not in JOBS["offline"]


def test_database_job_runs_only_the_test_database_modules_on_a_test_database():
    command = next(line for line in _runs("database").splitlines() if "pytest" in line)
    assert command.split()[3:-1] == TEST_DB_MODULES and "tests/sql" not in command
    env = JOBS["database"]["env"]
    assert env["PGDATABASE"] == env["HUBNET_TEST_DATABASE"] == "olist_network_test"
    service = JOBS["database"]["services"]["postgres"]
    assert service["image"] == "postgres:17" and service["env"]["POSTGRES_DB"] == "olist_network_test"
    assert "--locale=C" in service["env"]["POSTGRES_INITDB_ARGS"]
    assert all((ROOT / m).is_file() for m in TEST_DB_MODULES)
