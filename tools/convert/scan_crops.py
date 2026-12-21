"""Crops of the scan around flagged OCR text, stacked into a few images to read by eye.

    python tools/convert/scan_crops.py <book.pdf> <items.json> <out_dir> [--per 10]

items.json: [{"id": "...", "page": 74, "text": "4 Kt-KB3, B-OQ3; 5 B-OQ3"}, ...]  (PDF pages)
For each item the line of the page whose OCR text best matches `text` is found from
Tesseract's line boxes (cached as <out_dir>/tsv/pNNN.tsv) and cropped with the line after it
(sequences run on). Crops are stacked, each under its id, into out_dir/batchNN.png, so a
reader (a person, or a model that reads images) checks many places per image.
"""
from __future__ import annotations

import difflib
import json
import re
import subprocess
import sys
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ocr_pdf import tesseract  # noqa: E402

DPI = 300


def norm(s: str) -> str:
    s = re.sub(r"[—–-]+", "-", s)
    return re.sub(r"[^A-Za-z0-9\-;,.]", "", s)


def lines_of(exe: str, doc, n: int, cache: Path) -> tuple[Image.Image, list[tuple[str, tuple]]]:
    png = cache / f"p{n:03d}.png"
    tsv = cache / f"p{n:03d}.tsv"
    if not png.exists():
        doc[n - 1].get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY).save(png)
    if not tsv.exists():
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        out = subprocess.run([exe, str(png), "stdout", "--psm", "6", "tsv"], capture_output=True,
                             text=True, encoding="utf-8", creationflags=flags).stdout
        tsv.write_text(out, encoding="utf-8")
    rows = [r.split("\t") for r in tsv.read_text(encoding="utf-8").splitlines()[1:]]
    lines: dict[tuple, list] = {}
    for r in rows:
        if len(r) < 12 or r[0] != "5":
            continue
        k = (int(r[2]), int(r[3]), int(r[4]))
        x, y, w, h = map(int, r[6:10])
        e = lines.setdefault(k, [[], [x, y, x + w, y + h]])
        e[0].append(r[11])
        b = e[1]
        b[0], b[1], b[2], b[3] = min(b[0], x), min(b[1], y), max(b[2], x + w), max(b[3], y + h)
    out = [(" ".join(ws), tuple(box)) for ws, box in (lines[k] for k in sorted(lines))]
    return Image.open(png), out


def find(lines: list, text: str) -> int:
    want = norm(text)[:28]
    best, at = 0.0, 0
    for i, (t, _) in enumerate(lines):
        t2 = norm(t)
        # the sequence may start mid-line: compare with every window of the line
        for j in range(0, max(1, len(t2) - len(want) // 2)):
            r = difflib.SequenceMatcher(None, want, t2[j:j + len(want)]).ratio()
            if r > best:
                best, at = r, i
    return at


def main() -> None:
    pdf, items_file, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    per = int(sys.argv[sys.argv.index("--per") + 1]) if "--per" in sys.argv else 10
    items = json.loads(items_file.read_text(encoding="utf-8"))
    cache = out / "tsv"
    cache.mkdir(parents=True, exist_ok=True)
    exe, doc = tesseract(), pymupdf.open(pdf)
    crops, pages, ocr_lines = [], {}, {}
    for it in items:
        if it["page"] not in pages:
            pages[it["page"]] = lines_of(exe, doc, it["page"], cache)
        img, lines = pages[it["page"]]
        i = find(lines, it["text"])
        boxes = [lines[k][1] for k in range(i, min(i + 2, len(lines)))]
        x0 = 0
        y0 = max(0, min(b[1] for b in boxes) - 8)
        y1 = min(img.height, max(b[3] for b in boxes) + 8)
        x1 = img.width
        crop = img.crop((x0, y0, x1, y1))
        left = min(b[0] for b in boxes) - 20
        right = max(b[2] for b in boxes) + 20
        crop = crop.crop((max(0, left), 0, min(crop.width, right), crop.height))
        crops.append((it["id"], crop))
        ocr_lines[it["id"]] = [lines[k][0] for k in range(i, min(i + 2, len(lines)))]
    manifest = []
    for b in range(0, len(crops), per):
        group = crops[b:b + per]
        width = 1400
        scaled = [(i, c.resize((width, int(c.height * width / c.width)))) for i, c in group]
        height = sum(c.height + 30 for _, c in scaled)
        sheet = Image.new("L", (width, height), 255)
        draw = ImageDraw.Draw(sheet)
        y = 0
        for i, c in scaled:
            draw.text((4, y + 4), f"[{i}]", fill=0)
            y += 26
            sheet.paste(c, (0, y))
            y += c.height + 4
        name = out / f"batch{b // per:02d}.png"
        sheet.save(name)
        manifest.append({"image": name.name, "ids": [i for i, _ in group],
                         "ocr": {i: ocr_lines[i] for i, _ in group}})
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"{len(crops)} crops in {len(manifest)} images -> {out}")


if __name__ == "__main__":
    main()
