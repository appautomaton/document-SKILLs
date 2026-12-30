# /// script
# requires-python = ">=3.12"
# dependencies = ["Pillow>=10"]
# ///
"""Helpers shared by the four standalone document skills."""

from pathlib import Path
from tempfile import TemporaryDirectory


def page_numbers(spec, count):
    if not spec:
        return range(1, count + 1)
    try:
        first, sep, last = spec.partition("-")
        first = int(first)
        last = int(last) if sep else first
        if 1 <= first <= last and first <= count:
            return range(first, min(last, count) + 1)
    except ValueError:
        pass
    raise SystemExit(f"Invalid --pages {spec!r} for {count} pages. Use a page or range such as 1 or 2-5.")


def save_preview(image, path):
    """Prefer exact pixels for text and linework. Use quality 95 for continuous tones."""
    path = Path(path)
    if path.suffix.lower() != ".webp":
        raise ValueError("Use a .webp extension for the preview")
    # Text pages tend to use a few shades repeatedly. Measuring the grayscale
    # histogram avoids encoding a large scan twice just to compare file sizes.
    lossless = image.convert("L").entropy() < 4
    with TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / path.name
        image.save(staged, "WEBP", **({"lossless": True} if lossless else {"quality": 95}))
        staged.replace(path)
