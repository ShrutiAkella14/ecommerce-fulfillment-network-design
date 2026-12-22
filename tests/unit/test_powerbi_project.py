"""The Power BI project in powerbi/ (Phase 12): static checks on the committed .pbip text files. No Power BI and no
database needed. The checks pin the decisions recorded in the Phase 12 log:
  - every table is imported from a bi view on the local olist_network database, and from nothing else, except the
    calculated tables documented in powerbi/measures.md (Phase 12b: the 'Cost part' helper, which reads no data);
  - the 11 hand-drawn relationships, all many-to-one, single direction, active; auto date/time off;
  - the model defines exactly the measures documented in powerbi/measures.md, with the same DAX and home table,
    and exactly the documented calculated tables and columns, with the same DAX;
  - no imported data, password or machine path can sit in a committed file;
  - the report opens on Executive, and Checks is the only hidden page, so the page navigators skip it (Phase 14:
    the page had never been saved as hidden, and the navigators showed a Checks button)."""
import json
import re
from pathlib import Path

import pytest

from hubnet.config import project_root

ROOT = project_root()
PBI = ROOT / "powerbi"
MODEL = PBI / "hubnet_dashboard.SemanticModel" / "definition"
DOC = PBI / "measures.md"
PAGES = PBI / "hubnet_dashboard.Report" / "definition" / "pages"

RELATIONSHIPS = {
    ("bi v_scenario_hub", "case_key", "bi v_scenario", "case_key"),
    ("bi v_scenario_linehaul", "case_key", "bi v_scenario", "case_key"),
    ("bi v_scenario_routing", "case_key", "bi v_scenario", "case_key"),
    ("bi v_scenario_hub", "hub_id", "bi v_dim_hub", "hub_id"),
    ("bi v_scenario_linehaul", "hub_id", "bi v_dim_hub", "hub_id"),
    ("bi v_scenario_routing", "dest_state", "bi v_dim_state", "state"),
    ("bi v_lane_performance", "dest_state", "bi v_dim_state", "state"),
    ("bi v_forecast_line", "month", "bi v_dim_month", "month_start"),
    ("bi v_service_monthly", "month_start", "bi v_dim_month", "month_start"),
    ("bi v_forecast_line", "series", "bi v_forecast_summary", "series"),
    ("bi v_forecast_accuracy", "series", "bi v_forecast_summary", "series"),
}
CONNECTORS = re.compile(r"\b(Sql|Odbc|OleDb|Oracle|MySQL|Csv|Excel|Json|Xml|Web|File|Folder|SharePoint|AzureStorage)"
                        r"\.\w+\s*\(")
MEASURE = re.compile(r"^\tmeasure ('(?:[^']|'')+'|[^\s=]+) =(.*)$")
CALC_COLUMN = re.compile(r"^\tcolumn ('(?:[^']|'')+'|[^\s=]+) =(.*)$")
CALC_PARTITION = re.compile(r"^\tpartition ('(?:[^']|'')+'|\S+) = calculated$")
CALC_SOURCE = re.compile(r"^\t\tsource =(.*)$")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def unquote(name: str) -> str:
    return name[1:-1].replace("''", "'") if name.startswith("'") else name


def norm(dax: str) -> str:
    """DAX compared without whitespace and case (DAX names and functions are case-insensitive)."""
    return re.sub(r"\s+", "", dax.replace("```", "")).lower()


def table_files() -> list[Path]:
    files = sorted((MODEL / "tables").glob("*.tmdl"))
    assert files, f"no table definitions under {MODEL / 'tables'}"
    return files


def table_name(lines: list[str]) -> str:
    return unquote(re.match(r"^table ('(?:[^']|'')+'|\S+)", lines[0])[1])


def expressions(lines: list[str], start: re.Pattern) -> list[tuple[str, str]]:
    """(name, DAX) for every line matching start: the DAX is the rest of that line plus the following lines indented
    three tabs (or blank), which is how TMDL writes a multi-line expression."""
    out, i = [], 0
    while i < len(lines):
        m = start.match(lines[i])
        i += 1
        if not m:
            continue
        body = [m[m.re.groups]]
        while i < len(lines) and (lines[i].startswith("\t\t\t") or not lines[i].strip()):
            body.append(lines[i])
            i += 1
        out.append((unquote(m[1]) if m.re.groups > 1 else "", "\n".join(body)))
    return out


def model_measures() -> dict[str, tuple[str, str]]:
    """measure name -> (home table, DAX) from the TMDL table files."""
    found = {}
    for path in table_files():
        lines = read(path).splitlines()
        for name, dax in expressions(lines, MEASURE):
            assert name not in found, f"measure {name} defined twice"
            found[name] = (table_name(lines), dax)
    return found


def model_calcs() -> dict[tuple[str, str, str], str]:
    """(kind, table, name) -> DAX for the calculated tables and calculated columns in the TMDL table files."""
    found = {}
    for path in table_files():
        lines = read(path).splitlines()
        table = table_name(lines)
        for name, dax in expressions(lines, CALC_COLUMN):
            found[("column", table, name)] = dax
        if any(CALC_PARTITION.match(line) for line in lines):
            sources = expressions(lines, CALC_SOURCE)
            assert len(sources) == 1, f"{path.name}: one calculated source expected"
            found[("table", table, table)] = sources[0][1]
    return found


def doc_measures() -> dict[str, tuple[str, str]]:
    """measure name -> (home table, DAX) from the ```dax blocks of measures.md."""
    found, table, in_dax, chunk = {}, None, False, []

    def flush():
        if chunk:
            first = re.match(r"^(.+?) =(.*)$", chunk[0])
            assert first, f"unreadable DAX block line: {chunk[0]}"
            assert first[1] not in found, f"{first[1]} documented twice"
            found[first[1]] = (table, "\n".join([first[2]] + chunk[1:]))
            chunk.clear()

    for line in read(DOC).splitlines():
        home = re.match(r"^Home table `([^`]+)`", line)
        if home:
            table = home[1]
        elif line.strip() == "```dax":
            in_dax = True
        elif in_dax and line.startswith("```"):
            flush()
            in_dax = False
        elif in_dax and not line.strip():
            flush()
        elif in_dax:
            chunk.append(line)
    return found


def doc_calcs() -> dict[tuple[str, str, str], str]:
    """(kind, table, name) -> DAX from the ```dax-calc blocks of measures.md, each under a line
    "Calculated table `T`" or "Calculated column `C` in table `T`"."""
    found, key, block = {}, None, None
    for line in read(DOC).splitlines():
        tab = re.match(r"^Calculated table `([^`]+)`", line)
        col = re.match(r"^Calculated column `([^`]+)` in table `([^`]+)`", line)
        if tab:
            key = ("table", tab[1], tab[1])
        elif col:
            key = ("column", col[2], col[1])
        elif line.strip() == "```dax-calc":
            assert key, "a dax-calc block without its 'Calculated ...' line"
            block = []
        elif block is not None and line.startswith("```"):
            first = re.match(r"^(.+?) =(.*)$", block[0])
            assert first and first[1] == key[2], f"block for {key} starts {block[0]!r}"
            assert key not in found, f"{key} documented twice"
            found[key] = "\n".join([first[2]] + block[1:])
            key, block = None, None
        elif block is not None:
            block.append(line)
    return found


def test_project_files_exist():
    assert (PBI / "hubnet_dashboard.pbip").is_file()
    assert (PBI / "hubnet_dashboard.Report" / "definition.pbir").is_file()
    assert '"../hubnet_dashboard.SemanticModel"' in read(PBI / "hubnet_dashboard.Report" / "definition.pbir")
    assert (MODEL / "model.tmdl").is_file() and (MODEL / "relationships.tmdl").is_file()


def test_every_table_is_imported_from_a_local_bi_view():
    views_sql = "".join(read(p) for d in ("60_bi", "70_model") for p in (ROOT / "sql" / d).glob("*.sql"))
    created = set(re.findall(r"CREATE VIEW bi\.(\w+)", views_sql))
    calc_tables = {k[1] for k in doc_calcs() if k[0] == "table"}
    for path in table_files():
        text = read(path)
        table = re.match(r"^table '([^']+)'", text)[1]
        assert len(re.findall(r"^\tpartition ", text, re.M)) == 1, f"{path.name}: one partition expected"
        assert re.search(r"^\t\tmode: import$", text, re.M), f"{path.name}: import mode expected"
        if re.search(r"^\tpartition .* = calculated$", text, re.M):
            assert table in calc_tables, f"{path.name}: calculated table not documented in measures.md"
            assert "PostgreSQL" not in text and "Source{" not in text, f"{path.name}: a calculated table reads data"
            assert not CONNECTORS.search(text), f"{path.name}: another data source"
            continue
        sources = re.findall(r'PostgreSQL\.Database\("([^"]*)", "([^"]*)"', text)
        assert sources == [("localhost:5432", "olist_network")], f"{path.name}: {sources}"
        items = re.findall(r'Source\{\[Schema="([^"]*)",Item="([^"]*)"\]\}', text)
        assert len(items) == 1 and items[0][0] == "bi", f"{path.name}: {items}"
        assert table == f"bi {items[0][1]}", f"{path.name}: table {table} reads {items[0][1]}"
        assert items[0][1] in created, f"{path.name}: bi.{items[0][1]} is not a view in sql/"
        assert not CONNECTORS.search(text), f"{path.name}: another data source"
    refs = re.findall(r"^ref table '([^']+)'", read(MODEL / "model.tmdl"), re.M)
    assert sorted(refs) == sorted(re.match(r"^table '([^']+)'", read(p))[1] for p in table_files())


def test_relationships_are_the_documented_eleven():
    text = read(MODEL / "relationships.tmdl")
    pairs = re.findall(r"^\tfromColumn: '([^']+)'\.(\w+)\n\ttoColumn: '([^']+)'\.(\w+)$", text, re.M)
    assert len(pairs) == len(re.findall(r"^relationship ", text, re.M)) == 11
    assert set(pairs) == RELATIONSHIPS
    assert "isActive: false" not in text
    assert "bothDirections" not in text
    assert not re.search(r"(from|to)Cardinality", text)


def test_auto_date_time_is_off():
    assert "annotation __PBI_TimeIntelligenceEnabled = 0" in read(MODEL / "model.tmdl")
    assert not list(MODEL.glob("tables/LocalDateTable_*.tmdl"))
    assert not list(MODEL.glob("tables/DateTableTemplate_*.tmdl"))


def test_model_measures_are_the_documented_ones():
    model, doc = model_measures(), doc_measures()
    assert sorted(model) == sorted(doc), (sorted(set(model) - set(doc)), sorted(set(doc) - set(model)))
    assert len(model) == 25


def test_calculated_tables_and_columns_are_the_documented_ones():
    model, doc = model_calcs(), doc_calcs()
    assert sorted(model) == sorted(doc), (sorted(set(model) - set(doc)), sorted(set(doc) - set(model)))
    assert sorted(model) == [("column", "bi v_sensitivity", "Input"), ("table", "Cost part", "Cost part")]
    for key in model:
        assert norm(model[key]) == norm(doc[key]), f"{key}:\nmodel: {norm(model[key])}\ndoc:   {norm(doc[key])}"


def test_the_cost_part_helper_has_no_relationship():
    assert "'Cost part'" not in read(MODEL / "relationships.tmdl")


@pytest.mark.parametrize("name", sorted(doc_measures()))
def test_measure_dax_and_home_table_match_the_doc(name):
    model = model_measures()
    assert name in model, f"{name} is documented but not in the model"
    (m_table, m_dax), (d_table, d_dax) = model[name], doc_measures()[name]
    assert m_table == d_table, f"{name}: model home table {m_table}, doc says {d_table}"
    assert norm(m_dax) == norm(d_dax), f"{name}:\nmodel: {norm(m_dax)}\ndoc:   {norm(d_dax)}"


def test_no_data_secret_or_machine_path_in_committed_files():
    ignored = {"cache.abf", "localSettings.json"}
    assert not list(PBI.rglob("*.pbix")), "a .pbix holds the imported data; keep it outside the repo"
    bad = re.compile(r"password|pwd\s*=|[A-Za-z]:\\\\?(Users|Documents)|/home/|/Users/|OneDrive", re.I)
    for path in PBI.rglob("*"):
        if not path.is_file() or path.name in ignored:
            continue
        assert path.suffix in {".pbip", ".pbir", ".pbism", ".json", ".tmdl", ".md"} or path.name == ".platform", path
        hit = bad.search(read(path))
        assert not hit, f"{path.relative_to(ROOT)}: {hit[0]!r}"


def test_report_opens_on_executive_and_only_checks_is_hidden():
    pages = {p.parent.name: json.loads(read(p)) for p in PAGES.glob("*/page.json")}
    names = {key: page["displayName"] for key, page in pages.items()}
    assert sorted(names.values()) == sorted(["Executive", "Demand & forecast", "Current network", "Network design",
                                             "Scenario & risk", "Sensitivity explorer", "Recommendations", "Checks"])
    assert names[json.loads(read(PAGES / "pages.json"))["activePageName"]] == "Executive"
    hidden = {page["displayName"] for page in pages.values() if page.get("visibility") == "HiddenInViewMode"}
    assert hidden == {"Checks"}


def test_gitignore_keeps_the_imported_data_out():
    rules = read(ROOT / ".gitignore").splitlines()
    for rule in ("powerbi/**/.pbi/cache.abf", "powerbi/**/.pbi/localSettings.json", "*.pbix"):
        assert rule in rules, rule
