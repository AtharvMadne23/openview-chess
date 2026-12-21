"""Step 1 of book conversion: OCR a scanned PDF with Windows' built-in OCR (offline).

    python tools/convert/ocr_pdf.py <book.pdf> <out_dir> [first_page] [last_page]

Writes one text file per page (p001.txt, ...) to <out_dir>. Pages already done are skipped.
"""
import asyncio
import sys
from pathlib import Path

import pymupdf
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import BitmapDecoder
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream


async def ocr_png(engine: OcrEngine, png: bytes) -> str:
    stream = InMemoryRandomAccessStream()
    writer = DataWriter(stream)
    writer.write_bytes(png)
    await writer.store_async()
    writer.detach_stream()
    stream.seek(0)
    decoder = await BitmapDecoder.create_async(stream)
    bitmap = await decoder.get_software_bitmap_async()
    result = await engine.recognize_async(bitmap)
    return "\n".join(line.text for line in result.lines)


async def main(pdf: str, out_dir: str, first: int, last: int | None) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    engine = OcrEngine.try_create_from_language(Language("en-US"))
    doc = pymupdf.open(pdf)
    last = min(last or doc.page_count, doc.page_count)
    for n in range(first, last + 1):
        target = out / f"p{n:03d}.txt"
        if target.exists():
            continue
        png = doc[n - 1].get_pixmap(dpi=300, colorspace=pymupdf.csGRAY).tobytes("png")
        target.write_text(await ocr_png(engine, png), encoding="utf-8")
        print(f"page {n}/{last}", flush=True)


if __name__ == "__main__":
    args = sys.argv[1:]
    asyncio.run(main(args[0], args[1], int(args[2]) if len(args) > 2 else 1,
                     int(args[3]) if len(args) > 3 else None))
