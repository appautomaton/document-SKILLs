"""Copy formula results into Excel's original worksheet parts, preserving other package content."""

import copy
import posixpath
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_to_tuple, range_boundaries, rows_from_range
from openpyxl.utils.datetime import to_excel

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _xml(data):
    return ET.fromstring(data, parser=ET.XMLParser(resolve_entities=False, no_network=True))


def _sheet_paths(package):
    """Resolve sheet names through relationships. Tab order can include chart sheets."""
    rels = _xml(package.read("xl/_rels/workbook.xml.rels"))
    targets = {r.get("Id"): posixpath.normpath(posixpath.join("xl", r.get("Target"))).lstrip("/")
               for r in rels if r.get("Type", "").endswith("/worksheet")}
    workbook = _xml(package.read("xl/workbook.xml"))
    return {s.get("name"): targets[s.get(RID)] for s in workbook.iter(NS + "sheet")
            if s.get(RID) in targets}


def _result(cell, epoch):
    """Convert a calculated value to its Excel cache type and serialized value."""
    value = cell.value
    if value is None:
        return ("str", "") if cell.data_type in ("s", "str", "inlineStr") else None
    if isinstance(value, bool):
        return "b", str(int(value))
    if isinstance(value, str):
        return "str", value
    if cell.data_type == "d":
        value = to_excel(value, epoch)
    return "n", str(value)


def read_results(path, formulas, ranges, epoch):
    """Collect values only at source formulas and their declared result ranges."""
    wb = load_workbook(path, data_only=True)
    results, errors, missing = defaultdict(dict), defaultdict(list), []
    wanted = defaultdict(set)
    for sheet, coord in formulas:
        wanted[sheet].add(coord)
    try:
        for sheet, ref in ranges:
            x1, y1, x2, y2 = range_boundaries(ref)
            # Guard against expanding a huge, mostly absent array into memory.
            if sheet not in wb or (x2 - x1 + 1) * (y2 - y1 + 1) > len(wb[sheet]._cells):
                missing.append(f"{sheet}!{ref}")
                continue
            for row in rows_from_range(ref):
                wanted[sheet].update(row)
        for ws in wb.worksheets:
            cells = wanted[ws.title]
            # A styled cell in a distant row must not materialize a dense grid.
            for cell in ws._cells.values():
                where = f"{ws.title}!{cell.coordinate}"
                if cell.data_type == "e":
                    errors[str(cell.value)].append(where)
                elif cell.coordinate in cells:
                    result = _result(cell, epoch)
                    if result is None:
                        missing.append(where)
                    else:
                        results[ws.title][cell.coordinate] = result
                cells.discard(cell.coordinate)
        for sheet, cells in wanted.items():
            missing.extend(f"{sheet}!{coord}" for coord in sorted(cells))
    finally:
        wb.close()
    return results, errors, missing


def _add_cache_slots(data, remaining):
    """Create missing cells only inside an existing formula's declared result range."""
    rows = {int(row.get("r")): row for row in data.iterchildren(NS + "row")}
    for coord in sorted(remaining, key=coordinate_to_tuple):
        number, column = coordinate_to_tuple(coord)
        row = rows.get(number)
        if row is None:
            row = rows[number] = ET.Element(NS + "row", r=str(number))
            index = next((i for i, item in enumerate(data) if int(item.get("r")) > number), len(data))
            data.insert(index, row)
        cell = ET.Element(NS + "c", r=coord)
        index = next((i for i, item in enumerate(row) if item.tag != NS + "c"
                      or coordinate_to_tuple(item.get("r"))[1] > column), len(row))
        row.insert(index, cell)
        row.attrib.pop("spans", None)
        yield coord, cell


def _changes(package, results):
    paths = _sheet_paths(package)
    replacements, changed = {}, []
    for sheet, values in results.items():
        if sheet not in paths:
            raise ValueError(f"Cannot locate the original worksheet {sheet!r}")
        part = paths[sheet]
        root = _xml(package.read(part))
        data = root.find(NS + "sheetData")
        if data is None:
            raise ValueError(f"Cannot find cells in {sheet!r}")
        cells = {c.get("r"): c for c in data.iterfind(f"{NS}row/{NS}c") if c.get("r") in values}
        missing = values.keys() - cells.keys()
        if missing:
            cells.update(_add_cache_slots(data, missing))
        dirty = False
        for coord, cell in cells.items():
            kind, text = values[coord]
            old = cell.find(NS + "v")
            if cell.get("t", "n") == kind and old is not None and (old.text or "") == text:
                continue
            if cell.find(NS + "is") is not None:
                raise ValueError(f"Unexpected inline text in formula result {sheet}!{coord}")
            if kind == "n":
                cell.attrib.pop("t", None)
            else:
                cell.set("t", kind)
            if old is None:
                old = ET.Element(NS + "v")
                cell.insert(1 if cell.find(NS + "f") is not None else 0, old)
            old.text = text
            dirty = True
            changed.append(f"{sheet}!{coord}")
        if dirty:
            replacements[part] = ET.tostring(root, encoding="UTF-8", xml_declaration=True)
    return replacements, changed


def apply_results(path, results, check_only, version):
    """Stage a complete package on the same volume, then replace only on success."""
    with ZipFile(path) as original:
        parts, changed = _changes(original, results)
    if check_only or not changed:
        return changed
    with tempfile.TemporaryDirectory(dir=path.parent) as stage:
        output = Path(stage) / path.name
        with ZipFile(path) as original, ZipFile(output, "w") as dest:
            dest.comment = original.comment
            for member in original.infolist():
                if member.filename in parts:
                    dest.writestr(copy.copy(member), parts[member.filename])
                else:
                    with original.open(member) as src, dest.open(copy.copy(member), "w") as dst:
                        shutil.copyfileobj(src, dst)
        shutil.copymode(path, output)
        if file_version(path) != version:
            raise ValueError("Workbook changed during recalculation. Read the latest version and retry.")
        output.replace(path)
    return changed


def file_version(path):
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns
