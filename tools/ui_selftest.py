"""Open the real window on a fresh userdata folder, click through the study features,
report what the UI shows and take screenshots.   python tools/ui_selftest.py <shot_dir>
"""
import json
import tempfile
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import webview  # noqa: E402

import openview.app as ova  # noqa: E402
from openview.app import Api, create_window  # noqa: E402

shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
# A throwaway profile, so the test never touches your saved lines and notes.
_profile = Path(tempfile.mkdtemp(prefix="openview-selftest-"))
ova.user_data_dir = lambda: _profile
api = Api()
window = create_window(api, "OpenView Chess (self-test)")
result = {}


def js(code):
    return window.evaluate_js(code)


def text(sel):
    return js(f"(document.querySelector({json.dumps(sel)})||{{}}).innerText") or ""


def shot(name):
    if not shots:
        return
    from PIL import ImageGrab
    k = js("window.devicePixelRatio") or 1
    ImageGrab.grab(bbox=tuple(round(v * k) for v in (
        window.x, window.y, window.x + window.width, window.y + window.height))).save(shots / name)


def test():
    try:
        run_steps()
    finally:
        try:
            print(json.dumps(result, indent=1))
        finally:
            window.destroy()


def run_steps():
    window.events.loaded.wait(20)
    js("window.__errs=[]; addEventListener('error', e => __errs.push(e.message))")
    api._start_engine()
    time.sleep(1.5)
    result["book tabs"] = js("[...document.querySelectorAll('#book-tabs .tab')].map(t=>t.innerText)")
    result["section tabs"] = js("[...document.querySelectorAll('#section-tabs .tab')].map(t=>t.innerText)")
    result["intro figure boards"] = js("document.querySelectorAll('.fig .mini cg-board').length")

    js("openSection('fine-ideas','scotch-game')"); time.sleep(0.6)
    js("goto(8)"); time.sleep(0.6)
    result["after 4...Nf6: explanation"] = text("#explain-body")[:120]
    result["after 4...Nf6: variations"] = js("[...document.querySelectorAll('#vars .var')].map(r=>r.innerText.replace(/\\s+/g,' '))")
    result["variation count badge"] = text("#var-count")
    js("document.querySelector('#explain-body .mref').click()"); time.sleep(0.6)
    result["clicked first link -> ply"] = js("state.ply")

    js("goto(8)"); time.sleep(0.4)
    js("showSideTab('vars')")
    js("[...document.querySelectorAll('#vars .var')].find(r=>r.innerText.includes('Nxc6')).click()"); time.sleep(0.6)
    result["after picking 5.Nxc6: main line"] = text("#moves").replace("\n", " ")[:160]

    js("goto(9)"); time.sleep(0.4)
    js("onUserMove('d8','e7')"); time.sleep(0.6)   # 5...Qe7: not in the book
    result["off book: button"] = js("document.getElementById('self-btn').className + ' / ' + document.getElementById('self-btn').innerText")
    result["off book: explanation"] = text("#explain-body")[:90]
    shot("ui_offbook.png")
    js("document.getElementById('self-btn').click()"); time.sleep(0.5)
    result["after click 1"] = js("document.getElementById('self-btn').innerText")
    js("onUserMove('f1','d3')"); time.sleep(1.5)
    js("document.getElementById('self-btn').click()"); time.sleep(2.5)
    result["after save"] = js("document.getElementById('self-btn').className")
    result["notes enabled"] = js("!document.getElementById('note').disabled")
    js("goto(9)"); time.sleep(0.5)
    result["variations at ply 9"] = js("[...document.querySelectorAll('#vars .var')].map(r=>r.className+': '+r.innerText.replace(/\\s+/g,' '))")
    shot("ui_variations.png")
    js("openSection('fine-ideas','center-game')"); time.sleep(0.5)
    js("goto(9)"); time.sleep(2.5)
    js("showSideTab('main')")
    shot("ui_center.png")
    result["js errors"] = js("window.__errs")


webview.start(test)
