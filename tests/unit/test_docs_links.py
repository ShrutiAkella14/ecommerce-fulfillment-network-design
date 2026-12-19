"""Links in the documentation (Phase 13): every relative link or image in a Markdown file must point at a file
that exists in the repository, and every #anchor at a heading of the target file."""
import re

from hubnet.config import project_root

ROOT = project_root()
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")


def md_files():
    files = [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"), *(ROOT / "data").glob("*.md"),
             *(ROOT / "powerbi").glob("*.md")]
    return sorted(p for p in files if p.is_file())


def slug(heading):
    s = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return s.replace(" ", "-")


def anchors(path):
    text = path.read_text(encoding="utf-8")
    return {slug(m) for m in re.findall(r"^#{1,6}\s+(.+?)\s*$", text, flags=re.M)}


def test_relative_links_resolve():
    files = md_files()
    assert ROOT / "README.md" in files and len(files) >= 20
    broken = []
    for p in files:
        for target in LINK.findall(p.read_text(encoding="utf-8")):
            if re.match(r"[a-z]+:", target):
                continue
            path, _, anchor = target.partition("#")
            dest = (p.parent / path).resolve() if path else p
            if not dest.exists():
                broken.append((p.relative_to(ROOT).as_posix(), target))
            elif anchor and dest.suffix == ".md" and anchor not in anchors(dest):
                broken.append((p.relative_to(ROOT).as_posix(), target))
    assert not broken, broken


def test_slug_matches_github_style():
    assert slug("Price basis") == "price-basis"
    assert slug("Key definitions") == "key-definitions"
    assert slug("Not reported, and why") == "not-reported-and-why"
