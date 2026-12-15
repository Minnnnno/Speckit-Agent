"""Turns a PDF into one image per page, so Claude can read it whatever its length.

Claude Code opens a PDF of more than 10 pages only if pdftoppm (Poppler) is installed. Page images need nothing
extra to read. Uses pdftoppm if it is there, otherwise the PDF support built into Windows.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

MAX_PAGES = 100


def pdf_to_images(pdf: Path) -> list[Path]:
    """Write <name>.pdf.pages/page-001.png ... next to the PDF. Raises ValueError with a message for the person."""
    out = pdf.parent / (pdf.name + ".pages")
    out.mkdir()
    try:
        pages = _render(pdf, out)
        if pages > MAX_PAGES:
            raise ValueError(f"This PDF has more than {MAX_PAGES} pages. Upload only the part that matters.")
        images = sorted(out.glob("page-*.png"))
        if not images:
            raise ValueError("This PDF has no pages that can be read.")
        return images
    except (OSError, subprocess.SubprocessError) as e:
        shutil.rmtree(out, ignore_errors=True)
        raise ValueError("This PDF could not be opened. It may be damaged or need a password.") from e
    except ValueError:
        shutil.rmtree(out, ignore_errors=True)
        raise


def _render(pdf: Path, out: Path) -> int:
    run = {"capture_output": True, "text": True, "check": True, "timeout": 300, "stdin": subprocess.DEVNULL}
    if shutil.which("pdftoppm"):
        # One page over the limit is enough to know that the PDF is too long.
        subprocess.run(["pdftoppm", "-png", "-scale-to", "1600", "-l", str(MAX_PAGES + 1), str(pdf), str(out / "raw")], **run)
        raw = sorted(out.glob("raw-*.png"))
        for i, p in enumerate(raw, 1):
            p.rename(out / f"page-{i:03d}.png")
        return len(raw)
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(Path(__file__).with_name("pdf_pages.ps1")), str(pdf.resolve()), str(out.resolve()), str(MAX_PAGES)], **run)
    return int(r.stdout.split()[-1])
