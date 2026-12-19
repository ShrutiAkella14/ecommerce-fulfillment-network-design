"""References (Phase 13): every web link in the documentation is listed in docs/references.md, so the reference
list cannot fall behind the documents that cite it."""
import re

from hubnet.config import project_root

ROOT = project_root()
URL = re.compile(r"https?://[^\s)>|`]+")


def doc_texts():
    files = [*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md"), ROOT / "powerbi" / "measures.md",
             ROOT / "data" / "README.md"]
    return {p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8") for p in files if p.exists()}


def test_every_link_is_in_the_reference_list():
    texts = doc_texts()
    listed = set(URL.findall(texts.pop("docs/references.md")))
    assert len(listed) >= 25
    missing = sorted({(name, u.rstrip(".,;")) for name, text in texts.items() for u in URL.findall(text)
                      if u.rstrip(".,;") not in listed and "github.com/ShrutiAkella14" not in u
                      and "linkedin.com" not in u and "claude.ai" not in u and "anthropic.com" not in u})
    assert not missing, missing


def test_cited_works_are_listed():
    refs = (ROOT / "docs/references.md").read_text(encoding="utf-8")
    for work in ["Chopra, S. (2019)", "Hyndman, R. J., & Koehler, A. B. (2006)", "Ballou, R. H., Rahardja, H., & Sakai, N. (2002)",
                 "Duan, N. (1983)", "Huangfu, Q., & Hall, J. A. J. (2018)", "Resolução nº 5.820", "SIDRA table 1737"]:
        assert work in refs, work
