"""Step 1 of book conversion: OCR a scanned PDF with Tesseract (offline).

    python tools/convert/ocr_pdf.py <book.pdf> <out_dir> [first_page] [last_page]

Writes one text file per PDF page (p001.txt, ...) to <out_dir>. Pages already done are skipped.

Needs Tesseract 5 (Windows: `winget install UB-Mannheim.TesseractOCR`). It is found on PATH or
in its default install folder; set TESSERACT to point elsewhere. Tesseract was chosen after
comparing it with Windows OCR and EasyOCR on Fine's Chapter I: it disagreed with the hand-checked
text in 26 places against 144 and 262, and runs at about a second a page.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pymupdf

DPI = 300


def tesseract() -> str:
    for candidate in (os.environ.get("TESSERACT"), shutil.which("tesseract"),
                      r"C:\Program Files\Tesseract-OCR\tesseract.exe"):
        if candidate and Path(candidate).exists():
            return candidate
    sys.exit("Tesseract not found: install it (winget install UB-Mannheim.TesseractOCR) "
             "or set TESSERACT to tesseract.exe")


def ocr_page(exe: str, doc: pymupdf.Document, n: int, workdir: Path) -> str:
    """Text of PDF page n (1-based). --psm 6 reads the page as one block of text, in order."""
    png = workdir / "page.png"
    doc[n - 1].get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY).save(png)
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    out = subprocess.run([exe, str(png), "stdout", "--psm", "6"], capture_output=True,
                         text=True, encoding="utf-8", creationflags=flags)
    if out.returncode:
        raise RuntimeError(f"tesseract failed on page {n}: {out.stderr.strip()}")
    return out.stdout


def main(pdf: str, out_dir: str, first: int = 1, last: int | None = None) -> None:
    exe = tesseract()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(pdf)
    last = min(last or doc.page_count, doc.page_count)
    started, done = time.time(), 0
    with tempfile.TemporaryDirectory() as tmp:
        for n in range(first, last + 1):
            target = out / f"p{n:03d}.txt"
            if target.exists():
                continue
            target.write_text(ocr_page(exe, doc, n, Path(tmp)), encoding="utf-8")
            done += 1
            print(f"page {n}/{last}", flush=True)
    print(f"{done} pages in {time.time() - started:.0f}s")


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) < 2:
        sys.exit(__doc__)
    main(args[0], args[1], int(args[2]) if len(args) > 2 else 1,
         int(args[3]) if len(args) > 3 else None)
