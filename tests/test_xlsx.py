import subprocess
import zipfile
from xml.etree import ElementTree as ET

import pytest
from openpyxl import Workbook, load_workbook
from PIL import Image
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.formula import DataTableFormula

RECALC = "xlsx/scripts/recalc.py"


def book(path, cells, names=None):
    wb = Workbook()
    wb.active.title = "S"
    for ref, value in cells.items():
        sheet, _, coord = ref.rpartition("!")
        ws = wb[sheet] if sheet in wb.sheetnames else wb.create_sheet(sheet) if sheet else wb.active
        ws[coord] = value
    for name, target in (names or {}).items():
        wb.defined_names[name] = DefinedName(name, attr_text=target)
    wb.save(path)
    return path


def test_preview_a_printed_page_without_saving_the_workbook(run, tmp_path):
    path = book(tmp_path / "Fees [2027].xlsx", {"A1": "Q1", "B1": 1600, "B2": "=B1*4"})
    before = path.read_bytes()
    result = run("xlsx/scripts/render.py", path, "pages", "--pages", "1")
    assert result.code == 0, result.err
    with Image.open(tmp_path / result.out.strip()) as im:
        assert im.format == "WEBP" and im.convert("L").getextrema()[0] < 128
    assert path.read_bytes() == before


def test_clean_workbook_gets_values(run, tmp_path):
    path = book(tmp_path / "ok.xlsx", {"A1": 2, "A2": "=A1*21", "O!A1": "=S!A2+1"})
    result = run(RECALC, path)
    report = result.json()
    assert result.code == 0, result.out
    assert report["status"] == "success" and report["total_formulas"] == 2
    wb = load_workbook(path, data_only=True)
    assert wb["S"]["A2"].value == 42 and wb["O"]["A1"].value == 43


@pytest.mark.parametrize("prior", [{"E3": 1000, "E4": 1200}, {}])
def test_recalc_preserves_excel_table_definition_and_refreshes_its_results(run, tmp_path, prior):
    path = book(tmp_path / "scenario.xlsx", {
        "B1": 10, "B2": 200, "B3": "=B1*B2", "E1": "=B3",
        "D2": 8, "D3": 10, "D4": 12,
        "E2": DataTableFormula(ref="E2:E4", r1="B1"), **prior,
    })
    result = run(RECALC, path)
    assert result.code == 0, result.out + result.err
    values = load_workbook(path, data_only=True)["S"]
    assert [values[f"E{i}"].value for i in range(2, 5)] == [1600, 2000, 2400]
    formula = load_workbook(path)["S"]["E2"].value
    assert isinstance(formula, DataTableFormula) and (formula.ref, formula.r1) == ("E2:E4", "B1")


def test_incomplete_table_refresh_cannot_publish_corrupted_outputs(run, tmp_path, monkeypatch):
    import os
    path = book(tmp_path / "incomplete.xlsx", {
        "B1": 5, "B2": 3, "B3": "=B1*B2", "D2": 5, "D3": 25,
        "E1": "=B3", "E2": DataTableFormula(ref="E2:E3", r1="B1"),
    })
    original = path.read_bytes()
    fake = tmp_path / "soffice"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    result = run(RECALC, path)
    assert result.code == 2 and not result.json()["updated"]
    assert path.read_bytes() == original


def test_recalc_changes_only_cached_results(run, tmp_path):
    path = book(tmp_path / "model.xlsx", {
        "A1": 20, "A2": "=A1*2", "A3": '=IF(A2=40,"已确认","错误")',
        "A4": "=A1<99", "A5": '=IF(A1=20,"","not empty")', "A6": '=DATE(2027,1,2)',
        "A7": '="A & B < C"', "Forecast data!D2": "=S!A2/4",
    })
    wb = load_workbook(path)
    wb.active["A6"].number_format = "yyyy-mm-dd"
    wb.active.freeze_panes = "B2"
    wb.save(path)
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("customXml/provenance.xml", "<source>Invoice 17</source>")
    def parts():
        with zipfile.ZipFile(path) as zf:
            return {n: zf.read(n) for n in zf.namelist()}
    before = parts()
    result = run(RECALC, path)
    assert result.code == 0, result.out + result.err
    after = parts()
    assert before.keys() == after.keys()
    assert [n for n in before if before[n] != after[n]] == [
        "xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml"]
    def formulas(data):
        return [(n.attrib, n.text) for n in ET.fromstring(data).findall(".//{*}f")]
    assert formulas(before["xl/worksheets/sheet1.xml"]) == formulas(after["xl/worksheets/sheet1.xml"])
    values = load_workbook(path, data_only=True)
    assert values["S"]["A2"].value == 40
    assert values["S"]["A3"].value == "已确认"
    assert values["S"]["A4"].value is True
    assert values["S"]["A5"].value in (None, "")
    assert values["S"]["A6"].value.date().isoformat() == "2027-01-02"
    assert values["S"]["A7"].value == "A & B < C"
    assert values["Forecast data"]["D2"].value == 10
    assert values["S"].freeze_panes == "B2"
    saved = path.read_bytes()
    again = run(RECALC, path)
    assert again.code == 0 and not again.json()["updated"]
    assert path.read_bytes() == saved


def test_check_only_reports_stale_values_without_writing(run, tmp_path):
    path = book(tmp_path / "check.xlsx", {"A1": 3, "A2": "=A1*2"})
    before = path.read_bytes()
    result = run(RECALC, path, "--check-only")
    assert result.code == 1 and not result.json()["updated"]
    assert result.json()["stale"]["locations"] == ["S!A2"]
    assert path.read_bytes() == before
    assert run(RECALC, path).code == 0
    assert run(RECALC, path, "--check-only").code == 0


def test_errors_are_located_and_text_is_not_mistaken_for_one(run, tmp_path):
    path = book(tmp_path / "e.xlsx", {"A1": 0, "A2": "=1/A1", "A3": "note: #N/A means missing"})
    original = path.read_bytes()
    result = run(RECALC, path)
    report = result.json()
    assert result.code == 1
    assert report["errors"] == {"#DIV/0!": {"count": 1, "locations": ["S!A2"]}}
    assert path.read_bytes() == original


def test_missing_xlfn_prefix_is_reported_and_file_untouched(run, tmp_path):
    path = book(tmp_path / "p.xlsx", {"A1": 1, "A2": '=XLOOKUP(1,A1:A1,A1:A1)', "A3": '=FILTER(A1:A1,A1:A1>0)'})
    before = path.read_bytes()
    report = run(RECALC, path).json()
    assert report["recalculated"] is False
    fixes = {i["cell"]: i["fix"] for i in report["missing_prefix"]}
    assert fixes == {
        "S!A2": "=_xlfn.XLOOKUP(1,A1:A1,A1:A1)",
        "S!A3": "=_xlfn._xlws.FILTER(A1:A1,A1:A1>0)",
    }
    assert path.read_bytes() == before


def test_prefixed_modern_functions_evaluate(run, tmp_path):
    # TEXTJOIN, because every LibreOffice in use has it; XLOOKUP needs 24.8 or later.
    path = book(tmp_path / "x.xlsx", {"A1": 5, "B1": "five", "A2": '=_xlfn.TEXTJOIN("-",TRUE,A1,B1)'})
    assert run(RECALC, path).code == 0
    assert load_workbook(path, data_only=True)["S"]["A2"].value == "5-five"


def test_circular_references_including_through_names(run, tmp_path):
    path = book(
        tmp_path / "c.xlsx",
        {"A1": "=A2+1", "A2": "=A1+1", "B1": "=loop+1", "B2": "=B1*2", "C1": "=SUM(D1:D9)"},
        names={"loop": "S!$B$2"},
    )
    report = run(RECALC, path).json()
    assert sorted(report["circular_references"]) == [["S!A1", "S!A2"], ["S!B1", "S!B2"]]


def test_csv_is_refused_quickly(run, tmp_path):
    path = tmp_path / "d.csv"
    path.write_text("a,b\n1,2\n")
    result = run(RECALC, path, timeout=30)
    assert result.code == 2 and "xlsx" in result.json()["error"]


def test_external_links_need_force(run, tmp_path):
    path = book(tmp_path / "l.xlsx", {"A1": 1})
    with zipfile.ZipFile(path, "a") as zf:
        zf.writestr("xl/externalLinks/externalLink1.xml", "<externalLink/>")
    result = run(RECALC, path)
    assert result.code == 2 and "--force" in result.json()["error"]


def test_users_libreoffice_profile_is_never_touched(run, tmp_path, monkeypatch):
    # Keep uv's cache and Python installs where they are, so only LibreOffice sees the new HOME.
    for var, cmd in (("UV_CACHE_DIR", ["uv", "cache", "dir"]),
                     ("UV_PYTHON_INSTALL_DIR", ["uv", "python", "dir"])):
        monkeypatch.setenv(var, subprocess.check_output(cmd, text=True).strip())
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    path = book(tmp_path / "h.xlsx", {"A1": "=1+1"})
    assert run(RECALC, path).code == 0
    assert not any(home.rglob("*.xba")), "recalc wrote into the user's LibreOffice profile"
