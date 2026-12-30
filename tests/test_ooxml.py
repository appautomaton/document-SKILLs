"""The shared OOXML scripts (unpack, pack, validate, render), as bundled in docx and pptx."""

import os
import re
import sys
import zipfile
from pathlib import Path

import pytest
from docx import Document
from PIL import Image
from pptx import Presentation

OOXML = "docx/ooxml/scripts"
JANE = 'w:author="Jane" w:date="2026-01-01T00:00:00Z"'
BOT = 'w:author="Bot" w:date="2026-02-01T00:00:00Z"'


def docx_with_body(path, body):
    """A .docx whose body is `body` (WordprocessingML paragraphs)."""
    doc = Document()
    doc.add_paragraph("PLACEHOLDER")
    doc.save(path)
    with zipfile.ZipFile(path) as zf:
        parts = {name: zf.read(name) for name in zf.namelist()}
    xml = parts["word/document.xml"].decode()
    parts["word/document.xml"] = re.sub(r"<w:p>(?:(?!<w:p>).)*?PLACEHOLDER.*?</w:p>", body, xml, flags=re.S).encode()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in parts.items():
            zf.writestr(name, data)
    return path


def unpack(run, src, dest):
    assert run(f"{OOXML}/unpack.py", src, dest).code == 0
    return dest / "word" / "document.xml"


def edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert re.search(old, text, flags=re.S), f"pattern not found: {old}"
    path.write_text(re.sub(old, new, text, count=1, flags=re.S), encoding="utf-8")


def validate(run, target, original, *extra):
    return run(f"{OOXML}/validate.py", target, "--original", original, *extra)


@pytest.fixture
def contract(tmp_path):
    body = '<w:p><w:r><w:t>The term is 30 days.</w:t></w:r></w:p>'
    return docx_with_body(tmp_path / "contract.docx", body)


@pytest.fixture
def reviewed(tmp_path):
    """A document already carrying another author's tracked changes."""
    body = (
        f'<w:p><w:r><w:t xml:space="preserve">Fee is </w:t></w:r>'
        f'<w:ins w:id="1" {JANE}><w:r><w:t>ten</w:t></w:r></w:ins>'
        f'<w:r><w:t xml:space="preserve"> dollars.</w:t></w:r></w:p>'
        f'<w:p><w:del w:id="2" {JANE}><w:r><w:delText xml:space="preserve"> </w:delText></w:r></w:del>'
        f'<w:r><w:t>End.</w:t></w:r></w:p>'
    )
    return docx_with_body(tmp_path / "reviewed.docx", body)


def test_untracked_edit_fails_whatever_the_author(run, tmp_path, contract):
    xml = unpack(run, contract, tmp_path / "u")
    edit(xml, "30 days", "5 days")
    result = validate(run, tmp_path / "u", contract, "--author", "Jane Lawyer")
    assert result.code == 1 and "not tracked" in result.out


@pytest.mark.parametrize("part", ["header", "footer"])
def test_review_checks_text_outside_the_body(run, tmp_path, part):
    src = tmp_path / "review.docx"
    doc = Document()
    doc.add_paragraph("The body is unchanged.")
    getattr(doc.sections[0], part).paragraphs[0].text = "内部审阅"
    doc.save(src)
    dest = tmp_path / "unpacked"
    unpack(run, src, dest)
    xml = dest / "word" / f"{part}1.xml"
    original = xml.read_text()
    edit(xml, "内部审阅", "Approved")
    result = validate(run, dest, src)
    assert result.code == 1 and xml.name in result.out and "not tracked" in result.out
    xml.write_text(original.replace("<w:r>", f'<w:ins w:id="101" {BOT}>'
                                    '<w:r><w:t>New </w:t></w:r></w:ins><w:r>', 1))
    result = validate(run, dest, src)
    assert result.code == 0, result.out


@pytest.mark.parametrize("kind", ["footnote", "endnote"])
def test_review_checks_note_text(run, tmp_path, kind):
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    doc = Document()
    mark = f'<w:{kind}Reference {nsdecls("w")} w:id="1"/>'
    doc.add_paragraph("A claim.").add_run()._r.append(parse_xml(mark))
    name = f"word/{kind}s.xml"
    data = (f'<w:{kind}s {nsdecls("w")}><w:{kind} w:id="1">'
            f'<w:p><w:r><w:t>Old note</w:t></w:r></w:p></w:{kind}></w:{kind}s>')
    part = Part(PackURI("/" + name),
                f"application/vnd.openxmlformats-officedocument.wordprocessingml.{kind}s+xml",
                data.encode(), doc.part.package)
    doc.part.relate_to(part, f"http://schemas.openxmlformats.org/officeDocument/2006/relationships/{kind}s")
    src = tmp_path / "notes.docx"
    doc.save(src)
    dest = tmp_path / "unpacked"
    unpack(run, src, dest)
    assert validate(run, dest, src).code == 0
    edit(dest / name, "Old note", "New note")
    result = validate(run, dest, src)
    assert result.code == 1 and name in result.out and "not tracked" in result.out


def test_tracked_edit_passes(run, tmp_path, contract):
    xml = unpack(run, contract, tmp_path / "u")
    edit(xml, r"<w:r>\s*<w:t>The term is 30 days.</w:t>\s*</w:r>",
         f'<w:r><w:t xml:space="preserve">The term is </w:t></w:r>'
         f'<w:del w:id="9" {BOT}><w:r><w:delText>30</w:delText></w:r></w:del>'
         f'<w:ins w:id="10" {BOT}><w:r><w:t>60</w:t></w:r></w:ins>'
         f'<w:r><w:t xml:space="preserve"> days.</w:t></w:r>')
    result = validate(run, tmp_path / "u", contract)
    assert result.code == 0, result.out


def test_editing_inside_another_authors_insertion_fails(run, tmp_path, reviewed):
    xml = unpack(run, reviewed, tmp_path / "u")
    edit(xml, "<w:t>ten</w:t>", "<w:t>twelve</w:t>")
    result = validate(run, tmp_path / "u", reviewed, "--author", "Bot")
    assert result.code == 1 and "edited directly" in result.out


def test_rejecting_another_authors_insertion_properly_passes(run, tmp_path, reviewed):
    xml = unpack(run, reviewed, tmp_path / "u")
    edit(xml, r"<w:r>\s*<w:t>ten</w:t>\s*</w:r>",
         f'<w:del w:id="11" {BOT}><w:r><w:delText>ten</w:delText></w:r></w:del>')
    edit(xml, r"(</w:ins>)", rf'\1<w:ins w:id="12" {BOT}><w:r><w:t>twelve</w:t></w:r></w:ins>')
    result = validate(run, tmp_path / "u", reviewed, "--author", "Bot")
    assert result.code == 0, result.out


def test_pack_keeps_whitespace_only_text(run, tmp_path, reviewed):
    unpack(run, reviewed, tmp_path / "u")
    out = tmp_path / "repacked.docx"
    assert run(f"{OOXML}/pack.py", tmp_path / "u", out).code == 0
    xml = zipfile.ZipFile(out).read("word/document.xml").decode()
    assert '<w:delText xml:space="preserve"> </w:delText>' in xml


def test_unpack_rejects_a_reused_folder_before_writing(run, tmp_path, contract):
    dest = tmp_path / "unpacked"
    dest.mkdir()
    (dest / "old-header.xml").write_text("Earlier client")
    result = run(f"{OOXML}/unpack.py", contract, dest)
    assert result.code != 0 and "empty" in result.err
    assert [p.name for p in dest.iterdir()] == ["old-header.xml"]


@pytest.mark.parametrize("failure", ["no_output", "partial_export"])
def test_pack_preserves_existing_destination_on_open_failure(run, tmp_path, contract, monkeypatch, failure):
    unpack(run, contract, tmp_path / "input")
    out = tmp_path / "deliverable.docx"
    out.write_bytes(b"previous output")
    fake = tmp_path / "soffice"
    fake.write_text(
        "#!/bin/sh\n"
        + ('while [ "$1" != "--outdir" ] && [ "$#" -gt 0 ]; do shift; done\n'
           'if [ "$#" -ge 3 ]; then echo broken > "$2/$(basename "$3" .docx).html"; fi\n'
           if failure == "partial_export" else "")
        + "echo 'conversion failed' >&2\nexit 1\n"
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    result = run(f"{OOXML}/pack.py", tmp_path / "input", out)
    assert result.code != 0 and "conversion failed" in result.err
    assert out.read_bytes() == b"previous output"


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS font discovery")
def test_render_chinese_writes_visible_glyphs(run, tmp_path, monkeypatch):
    monkeypatch.delenv("FONTCONFIG_FILE", raising=False)
    monkeypatch.delenv("FONTCONFIG_PATH", raising=False)
    src = docx_with_body(tmp_path / "zh.docx", "<w:p><w:r><w:t>合同期限为三十天</w:t></w:r></w:p>")
    result = run(f"{OOXML}/render.py", src, tmp_path / "pages")
    assert result.code == 0, result.err
    with Image.open(Path(result.out.strip())) as im:
        assert im.convert("L").getextrema()[0] < 128, "Chinese document rendered as a blank page"


def test_literal_non_ascii_text_survives_unpack_edit_pack(run, tmp_path):
    src = docx_with_body(tmp_path / "zh.docx", "<w:p><w:r><w:t>期限为30天</w:t></w:r></w:p>")
    xml = unpack(run, src, tmp_path / "u")
    assert "期限为30天" in xml.read_text(encoding="utf-8")
    edit(xml, r"(<w:t>期限为30天</w:t>\s*</w:r>)", rf'\1<w:ins w:id="5" {BOT}><w:r><w:t>“补充”—条款</w:t></w:r></w:ins>')
    assert validate(run, tmp_path / "u", src).code == 0
    out = tmp_path / "zh-out.docx"
    assert run(f"{OOXML}/pack.py", tmp_path / "u", out).code == 0
    assert "“补充”—条款" in zipfile.ZipFile(out).read("word/document.xml").decode()


@pytest.fixture
def deck(tmp_path):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Quarterly review"
    slide.placeholders[1].text = "Revenue up 18%"
    path = tmp_path / "deck.pptx"
    prs.save(path)
    return path


def test_validate_checks_slide_xml(run, tmp_path, deck):
    unpack(run, deck, tmp_path / "u")
    assert validate(run, tmp_path / "u", deck).code == 0
    slide = tmp_path / "u" / "ppt" / "slides" / "slide1.xml"
    edit(slide, r"(<p:cSld>)", r"\1<p:bogus/>")
    result = validate(run, tmp_path / "u", deck)
    assert result.code == 1 and "slide1.xml" in result.out


def test_validate_a_generated_file_without_an_original(run, deck):
    result = run(f"{OOXML}/validate.py", deck)
    assert result.code == 0, result.out


@pytest.mark.parametrize("fixture", ["contract", "deck"])
def test_render_produces_page_images(run, tmp_path, fixture, request):
    src = request.getfixturevalue(fixture)
    result = run(f"{OOXML}/render.py", src, tmp_path / "pages")
    images = result.out.split()
    assert result.code == 0 and images and all(i.endswith(".webp") for i in images)
    assert all(Image.open(i).format == "WEBP" for i in images)


def test_render_leaves_other_images_alone(run, tmp_path, contract):
    out = tmp_path / "pages"
    out.mkdir()
    for name in ("contract-logo.png", "contract-logo.webp", "contract-2.webp"):
        (out / name).write_bytes(b"keep")
    result = run(f"{OOXML}/render.py", contract, out, "--pages", "1")
    assert result.code == 0 and len(result.out.splitlines()) == 1, result.err
    for name in ("contract-logo.png", "contract-logo.webp", "contract-2.webp"):
        assert (out / name).read_bytes() == b"keep"


def test_webp_preserves_linework_and_compresses_continuous_tones(tmp_path):
    import importlib.util
    from conftest import ROOT

    spec = importlib.util.spec_from_file_location("preview", ROOT / OOXML / "preview.py")
    preview = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(preview)
    page = Image.new("RGB", (256, 256), "white")
    page.paste("red", (10, 10, 240, 11))
    dest = tmp_path / "page.webp"
    preview.save_preview(page, dest)
    with Image.open(dest) as loaded:
        assert loaded.convert("RGB").tobytes() == page.tobytes()
    gradient = Image.linear_gradient("L").convert("RGB")
    preview.save_preview(gradient, dest)
    expected = tmp_path / "q95.webp"
    gradient.save(expected, quality=95)
    assert dest.read_bytes() == expected.read_bytes()


def test_shared_copies_are_identical():
    from conftest import ROOT

    def files(root):
        return {p.relative_to(root): p.read_bytes() for p in root.rglob("*")
                if p.is_file() and "__pycache__" not in p.parts}

    assert files(ROOT / "docx/ooxml") == files(ROOT / "pptx/ooxml"), "docx/ooxml and pptx/ooxml differ"
    for script in ("soffice.py", "render.py", "preview.py"):
        assert (ROOT / "xlsx/scripts" / script).read_bytes() == (ROOT / OOXML / script).read_bytes()
    assert (ROOT / "pdf/scripts/preview.py").read_bytes() == (ROOT / OOXML / "preview.py").read_bytes()


def test_inserting_inside_another_authors_insertion_passes(run, tmp_path, reviewed):
    """Word splits their <w:ins> around yours; that is a tracked change, not an edit."""
    xml = unpack(run, reviewed, tmp_path / "u")
    edit(xml, rf'<w:ins w:id="1" {JANE}>\s*<w:r>\s*<w:t>ten</w:t>\s*</w:r>\s*</w:ins>',
         f'<w:ins w:id="1" {JANE}><w:r><w:t>t</w:t></w:r></w:ins>'
         f'<w:ins w:id="20" {BOT}><w:r><w:t>w</w:t></w:r></w:ins>'
         f'<w:ins w:id="21" {JANE}><w:r><w:t>en</w:t></w:r></w:ins>')
    result = validate(run, tmp_path / "u", reviewed, "--author", "Bot")
    assert result.code == 0, result.out


def test_removing_another_authors_insertion_fails(run, tmp_path, reviewed):
    xml = unpack(run, reviewed, tmp_path / "u")
    edit(xml, rf'<w:ins w:id="1" {JANE}>.*?</w:ins>', "")
    result = validate(run, tmp_path / "u", reviewed, "--author", "Bot")
    assert result.code == 1 and "was removed" in result.out


def test_powerpoint_integer_bullet_size_is_valid(run, tmp_path, deck):
    unpack(run, deck, tmp_path / "u")
    slide = tmp_path / "u" / "ppt" / "slides" / "slide1.xml"
    edit(slide, r"<a:p>", '<a:p><a:pPr><a:buSzPct val="100000"/></a:pPr>')
    result = run(f"{OOXML}/validate.py", tmp_path / "u", "--original", deck)
    assert result.code == 0, result.out


def test_absolute_and_external_relationship_targets(run, tmp_path, deck):
    unpack(run, deck, tmp_path / "u")
    rels = tmp_path / "u" / "ppt" / "slides" / "_rels" / "slide1.xml.rels"
    edit(rels, r'Target="\.\./slideLayouts/', 'Target="/ppt/slideLayouts/')
    edit(rels, r"(</Relationships>)",
         r'<Relationship Id="rId99" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
         r'Target="https://example.com/a b" TargetMode="External"/>\1')
    result = run(f"{OOXML}/validate.py", tmp_path / "u", "--original", deck)
    assert result.code == 0, result.out


def test_masters_sharing_a_theme_are_caught(run, tmp_path, deck):
    """PowerPoint repairs a deck whose masters share a theme, though the schema allows it."""
    prs = Presentation(deck)
    prs.slides[0].notes_slide.notes_text_frame.text = "Notes"
    prs.save(deck)
    unpack(run, deck, tmp_path / "u")
    assert run(f"{OOXML}/validate.py", tmp_path / "u").code == 0
    rels = tmp_path / "u" / "ppt" / "notesMasters" / "_rels" / "notesMaster1.xml.rels"
    edit(rels, r"\.\./theme/theme\d+\.xml", "../theme/theme1.xml")
    result = run(f"{OOXML}/validate.py", tmp_path / "u")
    assert result.code == 1 and "share a theme" in result.out
