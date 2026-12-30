# Document Skills

Skills for creating, reading, and manipulating PDF, PPTX, XLSX, and DOCX files.

> `CLAUDE.md` in this directory is a symlink to this file (`AGENTS.md`).

## Python

- Always use `uv run` to execute Python scripts in these skills.
- When testing the same scripts on two Python versions at once, give each interpreter its own `UV_CACHE_DIR`. Otherwise one process can replace the other interpreter's script environment during an import. A normal single-version run can use the default cache.
- All directly-run scripts declare their dependencies via PEP 723 inline metadata — `uv run` resolves them automatically. (Library modules imported by those scripts inherit the runner's environment and need no header of their own.) No manual `pip install` needed.
- When writing a new script, add a PEP 723 header:
  ```python
  # /// script
  # requires-python = ">=3.12"
  # dependencies = ["pypdf", "Pillow"]
  # ///
  ```
- Never run bare `pip install`. Never use the system Python (`/usr/bin/python3`).

### Python Packages

| Package | PyPI name | Used by | Purpose |
|---------|-----------|---------|---------|
| pypdf | `pypdf` | pdf | PDF reading/writing, form fields, annotations |
| pdf2image | `pdf2image` | all four | Render pages with Poppler |
| Pillow | `Pillow` | all four | WebP previews, drawing and fonts |
| pdfplumber | `pdfplumber` | pdf | Text and table extraction |
| reportlab | `reportlab` | pdf | PDF creation from scratch |
| pytesseract | `pytesseract` | pdf | OCR wrapper for Tesseract |
| pypdfium2 | `pypdfium2` | pdf | PDF rendering using PDFium engine |
| python-pptx | `python-pptx` | pptx | PowerPoint file manipulation |
| markitdown | `markitdown[pptx]` | pptx | Extract PPTX text as Markdown |
| openpyxl | `openpyxl` | xlsx | Excel file manipulation |
| pandas | `pandas` | xlsx | Data analysis, table operations |
| matplotlib | `matplotlib` | xlsx | Chart and visualization creation |
| lxml | `lxml` | pptx, docx, xlsx | OOXML validation and targeted updates to formula caches |
| defusedxml | `defusedxml` | pptx, docx | Secure XML parsing (XXE protection) |

## Node.js

Each Node-based skill has its own package manifest and lockfile. Use `npm ci` in a clean checkout to reproduce the tested versions. After updating a dependency, check the lockfile and run the corresponding document tests.

| Skill | Packages |
|-------|----------|
| pptx | `pptxgenjs` (pinned exactly: `pptxgenjs-repairs.js` corrects its output), `jszip`, `playwright-core` (drives the installed Google Chrome; it never downloads a browser), `sharp` (rasterizes SVG icons and gradients in agent-written scripts) |
| docx | `docx` |

pdf and xlsx do not use Node packages.

## System Tools (`brew` or `apt-get`)

On macOS, `brew bundle` at the repo root installs the required tools. The Brewfile keeps optional tools commented out and skips uv and node when they are already on the PATH.

### Required

| Package | Install | Provides | Used by |
|---------|---------|----------|---------|
| poppler | `brew install poppler` | `pdftoppm`, `pdftotext`, `pdfimages` | all four |
| LibreOffice | `brew install --cask libreoffice` | `soffice` | pptx, xlsx, docx |
| pandoc | `brew install pandoc` | `pandoc` | docx |

### Optional

| Package | Install | Provides | Used by |
|---------|---------|----------|---------|
| tesseract | `brew install tesseract` | `tesseract` | pdf |
| tesseract-lang | `brew install tesseract-lang` | language packs | pdf |

## Skill Structure

Each skill has:
- `SKILL.md` — the prompt/instructions for the skill
- `scripts/` — scripts the agent runs by absolute path (`uv run <skill>/scripts/...`) from the user's working directory
- `package.json` — Node.js dependencies (docx, pptx only)
- `ooxml/` — unpack, pack, validate and render tooling for Office XML (docx, pptx only)

PptxGenJS 4.0.1 makes mistakes that we correct after it has written the file. The repairs are in `pptx/scripts/pptxgenjs-repairs.js`, and the presentation repository carries an identical copy in `deck-design-ppt/masters/`. Edit the one here, copy it over, and run the test in both:

```bash
cp pptx/scripts/pptxgenjs-repairs.js ../presentation/deck-design-ppt/masters/
cp tests/pptxgenjs-repairs.test.js ../presentation/
node tests/pptxgenjs-repairs.test.js pptx/scripts
```

When you update PptxGenJS, change the exact version in both `package.json` files and run that test. It names every fault that the new version no longer has, so you can remove the repair. To go back, restore `package.json`, `package-lock.json` and the repair file from Git and run `npm ci`.

Each skill folder is the unit of distribution, so shared code is copied rather than linked. `docx/ooxml/` and `pptx/ooxml/` must stay identical, as must the Office copies of `soffice.py` and `render.py`. All four skills share `preview.py`. Edit the docx copy and sync the others. The test suite checks that the copies match.

```bash
rsync -a --delete --exclude __pycache__ docx/ooxml/ pptx/ooxml/
cp docx/ooxml/scripts/{soffice,render,preview}.py xlsx/scripts/
cp docx/ooxml/scripts/preview.py pdf/scripts/
```

Preview scripts write WebP. They use lossless compression for pages with few shades and quality 95 for continuous tones. This applies to review images only.

LibreOffice always runs through `soffice.py`, which gives every run a private, throwaway profile and a timeout. Never call `soffice` directly from a script: a shared profile collides with any LibreOffice window the user has open.

## Tests

`tests/` runs every skill script through `uv run`, the way an agent does, against generated documents:

```bash
uv run --with pytest --with openpyxl --with python-docx --with python-pptx --with Pillow --with pypdf --with reportlab pytest tests -q
```

Every bug fix comes with a test that fails on the old code. python-docx is used only to build test fixtures. GitHub runs the same suite on Ubuntu for every pull request and every push to master (`.github/workflows/tests.yml`).
