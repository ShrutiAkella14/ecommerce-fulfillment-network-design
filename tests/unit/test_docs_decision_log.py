"""Decision log and version-1 lessons (Phase 13, CN-85).

docs/decision_log.md must list every change note CN-01 to CN-85 once, in order, with ISO dates that never go
backwards; every CN cited in the documentation must be one of them. The version-1 figures quoted in
docs/version1_lessons.md must appear nowhere else in the documentation, notebooks, code, SQL or config."""
import datetime as dt
import re

from hubnet.config import project_root

ROOT = project_root()
LAST_CN = 85
V1_FIGURES = [r"22\.9\s?%", r"22\.93", r"8,270,6", r"8\.27\s?(billion|B\b)", r"15,481,921", r"15\.48\s?B"]


def log_rows():
    text = (ROOT / "docs/decision_log.md").read_text(encoding="utf-8")
    return re.findall(r"^\| (CN-\d{2}) \| (\d{4}-\d{2}-\d{2}) \|", text, flags=re.M)


def test_every_change_note_listed_once_in_order():
    rows = log_rows()
    assert [cn for cn, _ in rows] == [f"CN-{i:02d}" for i in range(1, LAST_CN + 1)]
    dates = [dt.date.fromisoformat(d) for _, d in rows]
    assert dates == sorted(dates)


def doc_files():
    return [*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md"), ROOT / "powerbi" / "measures.md"]


def test_cited_change_notes_exist():
    listed = {int(cn[3:]) for cn, _ in log_rows()}
    cited = {(p.name, int(n)) for p in doc_files() if p.exists()
             for n in re.findall(r"\bCN-(\d+)", p.read_text(encoding="utf-8"))}
    assert cited
    assert not [(name, n) for name, n in cited if n not in listed]


def test_version1_figures_appear_only_in_the_lessons_doc():
    files = [*doc_files(), *(ROOT / "src").rglob("*.py"), *(ROOT / "notebooks").glob("*.ipynb"),
             *(ROOT / "sql").rglob("*.sql"), *(ROOT / "config").glob("*.yaml")]
    lessons = (ROOT / "docs/version1_lessons.md").read_text(encoding="utf-8")
    assert re.search(V1_FIGURES[0], lessons) and re.search(r"8\.27\s?billion", lessons)
    hits = [(p.relative_to(ROOT).as_posix(), pat) for p in files if p.exists() and p.name != "version1_lessons.md"
            for pat in V1_FIGURES if re.search(pat, p.read_text(encoding="utf-8"))]
    assert not hits, hits
