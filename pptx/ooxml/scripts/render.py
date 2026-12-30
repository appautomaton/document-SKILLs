# /// script
# requires-python = ">=3.12"
# dependencies = ["pdf2image>=1.17", "Pillow>=10"]
# ///
"""Render Office or PDF pages to WebP. Print one path per rendered page.

Usage:
    uv run render.py <file.docx|.pptx|.xlsx|.pdf> <out_dir> [--pages 2-5] [--dpi 110]
"""

import argparse
import sys
import tempfile
from pathlib import Path

from pdf2image import convert_from_path, pdfinfo_from_path
from pdf2image.exceptions import PDFPageCountError, PopplerNotInstalledError

sys.path.insert(0, str(Path(__file__).parent))
import soffice  # noqa: E402
from preview import page_numbers, save_preview  # noqa: E402


def render(src, out_dir, pages=None, dpi=110):
    src, out_dir = Path(src).resolve(), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    with tempfile.TemporaryDirectory() as tmp:
        pdf = src if src.suffix.lower() == ".pdf" else soffice.convert(src, tmp, "pdf", timeout=180)
        count = pdfinfo_from_path(pdf)["Pages"]
        for n in page_numbers(pages, count):
            # Poppler returns one page in memory. Never sweep a user's directory
            # for old previews or write a second set of full-size images.
            path = out_dir / f"{src.stem}-{n:0{len(str(count))}d}.webp"
            rendered = convert_from_path(pdf, dpi=dpi, first_page=n, last_page=n)
            if not rendered:
                raise ValueError(f"Poppler produced no image for page {n}")
            with rendered[0] as image:
                save_preview(image, path)
            written.append(path)
    return written


def main():
    parser = argparse.ArgumentParser(description="Render document pages to WebP")
    parser.add_argument("file")
    parser.add_argument("out_dir")
    parser.add_argument("--pages", help="page or range, 1-based, e.g. 3 or 2-5")
    parser.add_argument("--dpi", type=int, default=110)
    args = parser.parse_args()
    try:
        for image in render(args.file, args.out_dir, args.pages, args.dpi):
            print(image)
    except (soffice.SofficeError, PDFPageCountError, PopplerNotInstalledError, OSError, ValueError) as exc:
        sys.exit(f"Could not render {args.file}: {exc}")


if __name__ == "__main__":
    main()
