"""Render the text area of PDF pages to PNGs for reading:  render_pages.py <pdf> <out_dir> <first> <last>"""
import sys
import pymupdf
pdf, out, a, b = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
doc = pymupdf.open(pdf)
for n in range(a, b + 1):
    doc[n - 1].get_pixmap(dpi=160, clip=pymupdf.Rect(135, 150, 465, 690),
                          colorspace=pymupdf.csGRAY).save(f"{out}/p{n:03d}.png")
