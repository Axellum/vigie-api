"""Measure, at the pixel, the contrast of every text and every line of the dashboard card, page by page, in both themes.

    python tools/build_card_demo.py _site
    python tools/card_contrast.py _site --out contrast-report [--widths 480 1280] [--shots]

The demo (`demo/`, built by `tools/build_card_demo.py`) draws the card of this commit on answers recorded at Biarritz, Chamonix
and Tokyo. This script serves the built folder, opens it in Chromium (Playwright) in the light theme on two card backgrounds
(`#FFFFFF`, Home Assistant's light card, and `#FAFAFA`, its light page) and in the dark theme on the demo's own (`#19232E`),
at each width asked, and walks every page and tab: Home (in its three forecast styles), Details, Place (each of its tabs), Sea
(each beach, Beach with and without what the sea is made of, Surf, Wind), Map (with the tide field of the public instance,
in its Relief and Isolines styles, in the card's view and over the whole coast) and Mountain (each tab).

- A text is measured as the audit of 2026-12-20 did (WCAG 2.x relative luminance): its computed colour (with its opacity, and
  `fill` for an SVG text) is laid on the pixels of its box in a capture where every text is transparent (a halo, drawn by the
  text's shadow or an SVG stroke under it, stays); the median ratio of those pixels is its contrast. The pixels are those within
  `RING` px of its letters (found by the difference with a capture where the texts show), the whole box where the letters are
  too few: what lies under the box away from the letters is not what they are read against. Under 4.5:1 it fails, whatever its
  size.
- A line is an SVG shape that draws a stroke (a curve, an axis, a tick, a ring, a dash), a small filled SVG mark (a dot, a key of
  a legend, at most `MARK_PX` across) or a thin HTML bar (`BAR_PX` thick at most, no text of its own). Its colour is laid on the
  pixels under points spread along it, in a capture where texts, strokes and those marks are transparent, and on the pixels
  just past each side of a stroke; the best of those three medians is its contrast (a stroke along the edge of a shape, the
  top of the sand, reads against the side it stands out from). Under 3:1 it fails (WCAG 1.4.11), unless its colour is the
  palette's own rule, hollow or ground (`filet`, `creux`, `sur`, the card's: the separators, the empty part of a gauge, the
  casing that parts a line from what it crosses), which carry no meaning and stay in the ground it is laid on, or it belongs to
  a drawing (a weather pictogram, the painted scene of the Sea page). A filled mark with an edge of its own is read by that
  edge (the pale snow of the light theme). The words of a disabled control are not measured.
- The tide field of the Map page is drawn by MapLibre in a canvas: each of its line layers is shown alone, and every pixel it
  changes is compared with the same pixel without it (its colour and opacity laid on that pixel, the tenth percentile reported:
  the line's weakest stretch, without the anti-aliased edges).

The JSON report lists every measure (`texts`, `lines`, `tides`) and the failures (`failing`); `--shots` writes a capture of
each view. Exit status 1 when anything fails, 0 otherwise, 2 for a bad call. The Map page reads its background from
OpenFreeMap and the tide field from the public Vigie instance (a few requests, the grid kept in memory): without the network,
its tide part says so and is skipped.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageFilter
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from card_demo_fit import serve, set_width, show_beach  # noqa: E402

TEXT_MIN = 4.5
LINE_MIN = 3.0
# A text is read against the pixels within RING px of its letters (their halo where they have one; WCAG 1.4.3 reads a halo
# that fills around the letters as their background).
RING = 2
# A filled SVG mark at most this wide and high is a dot or a key (bigger, it is an area: a bar, a band, an icon).
MARK_PX = 12
# An HTML box with a background, no text and at most this thick is a bar or a rule.
BAR_PX = 4
SCHEMES = (("light", "#FFFFFF"), ("light", "#FAFAFA"), ("dark", None))
PLACES = {
    "biarritz": ("home", "details", "place", "sea", "map"),
    "chamonix": ("home", "details", "place", "mountain"),
    "tokyo": ("home", "place", "sea"),
}
FORECAST_STYLES = ("clouds", "classic", "sky")
SEA_TABS = (("plage", False), ("plage", True), ("surf", False), ("wind", False))
MOUNTAIN_TABS = ("domain", "avalanche", "altitude")
TIDE_STYLES = ("shaded", "isolines")
TIDE_LAYERS = ("tide-field-contour", "tide-field-iso", "tide-field-bm", "tide-field-pm", "tide-field-ribbon")
INSTANCE = "https://vigie.auxfilsdesidees.fr"
AGENT = "vigie-card-contrast-check"

# Texts, their boxes and their colours; the boxes covered, cut or scrolled away are left out (as the audit did), and so are the
# words of a disabled control.
TEXTS = r"""() => {
  const c = document.querySelector('vigie-card'), sr = c.shadowRoot, out = [];
  const rgba = (s) => { const m = String(s).match(/rgba?\(([^)]+)\)/); if (!m) return null; const a = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return [a[0], a[1], a[2], a.length > 3 ? a[3] : 1]; };
  const opac = (e) => { let o = 1; for (let n = e; n && n.nodeType === 1; n = n.parentNode) o *= Number(getComputedStyle(n).opacity); return o; };
  const root = sr.querySelector('.root') || sr;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const txt = n.textContent.replace(/\s+/g, ' ').trim();
    if (!txt) continue;
    const el = n.parentElement, st = getComputedStyle(el);
    if (st.visibility === 'hidden' || st.display === 'none' || el.closest('style,script')) continue;
    if (el.closest('button:disabled,[aria-disabled="true"]')) continue;  // a control that cannot be used (WCAG 1.4.3 leaves it out)
    const svg = el instanceof SVGElement;
    const col = rgba(svg ? st.fill : st.color);
    if (!col) continue;
    const a = col[3] * opac(el) * (svg ? Number(st.fillOpacity) : 1);
    if (a < 0.05) continue;
    const r = document.createRange(); r.selectNodeContents(n);
    for (const q of r.getClientRects()) {
      if (q.width < 2 || q.height < 4) continue;
      const hit = sr.elementsFromPoint(q.left + q.width / 2, q.top + q.height / 2);
      if (!hit.includes(el)) continue;
      const cls = (e) => (e.getAttribute && (e.getAttribute('class') || '').split(' ')[0]) || (e.tagName || '').toLowerCase();
      out.push({ txt: txt.slice(0, 40), where: cls(el) + '<' + cls(el.parentElement || el), ink: col.slice(0, 3), a: +a.toFixed(3),
        size: parseFloat(st.fontSize), weight: st.fontWeight, x: q.left, y: q.top, w: q.width, h: q.height });
      break;
    }
  }
  return out;
}"""

# Lines: SVG strokes (points spread along each shape), small filled SVG marks and thin HTML bars (their middle line). Each is
# marked (`data-cs` for a stroke, `data-cm` for a mark or a bar) so the capture of the ground can hide it. A stroke or a mark
# in one of the colours that carry no meaning (`RULES`: a separator, a hollow, the card's own ground, the casing that parts a
# line from what it crosses) is not measured and stays in that ground, as it is drawn; so does a casing (class `casing`, a
# darker band laid under a line). A point of a line under a shape painted solid over it, or where hiding the line changes
# nothing, is not seen and is left out.
LINES = r"""([MARK, BAR, RULES]) => {
  const c = document.querySelector('vigie-card'), sr = c.shadowRoot, out = [];
  const root = sr.querySelector('.root') || sr;
  const rgba = (s) => { const m = String(s).match(/rgba?\(([^)]+)\)/); if (!m) return null; const a = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return [a[0], a[1], a[2], a.length > 3 ? a[3] : 1]; };
  const opac = (e) => { let o = 1; for (let n = e; n && n.nodeType === 1 && n !== sr; n = n.parentNode) o *= Number(getComputedStyle(n).opacity); return o; };
  const shown = (e) => { for (let n = e; n && n.nodeType === 1; n = n.parentNode) { const s = getComputedStyle(n); if (s.display === 'none' || s.visibility === 'hidden') return false; } return true; };
  const vw = innerWidth, vh = innerHeight;
  const cls = (e) => (e.getAttribute && (e.getAttribute('class') || '').split(' ')[0]) || (e.tagName || '').toLowerCase();
  const path = (e) => { const p = []; for (let n = e, i = 0; n && n.nodeType === 1 && i < 4; n = n.parentElement, i++) p.push(cls(n)); return p.join('<'); };
  const inside = (x, y) => x >= 0 && y >= 0 && x < vw && y < vh;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const rule = (rgb) => RULES.some((r) => r.every((v, i) => Math.abs(v - rgb[i]) <= 2));
  // a casing (class `casing`): a darker band laid under a line to part it from what it crosses, the ground the line is read
  // against, not a mark of its own (by its class, not its colour, which may be a colour that carries meaning elsewhere)
  const casing = (e) => e.classList.contains('casing');
  // A paint that hides what is under it: a colour at 90 % at least, or a gradient whose stops all are.
  const solid = (n, paint, op) => {
    if (!paint || paint === 'none' || !(op >= 0.9)) return false;
    const c = rgba(paint);
    if (c) return c[3] >= 0.9;
    const m = paint.match(/url\("?#([^")]+)"?\)/), g = m && n.getRootNode().getElementById(m[1]);
    return !!g && g.querySelectorAll('stop').length > 0 && [...g.querySelectorAll('stop')].every((t) => {
      const ts = getComputedStyle(t), tc = rgba(ts.stopColor);
      return Number(ts.stopOpacity) >= 0.9 && (!tc || tc[3] >= 0.9);
    });
  };
  // A point of a line under a shape painted solid over it (the hit list from the top down, with the line in it): the line is not
  // seen there. The cover may be hidden in the capture of the ground (a measured line, the arc in a gradient), where the casing
  // under it stays: read against that casing, a line under the arc of the sun would pass while no one sees it. A casing over the
  // line covers it too; the one laid under a line comes after it in the list. Every element is hit while this runs (`cc-pe`),
  // the layers that let the pointer through included.
  const covers = (n) => {
    if (!(n instanceof SVGGeometryElement)) return false;
    const s = getComputedStyle(n);
    if (s.visibility === 'hidden' || s.display === 'none' || opac(n) < 0.9) return false;
    return solid(n, s.fill, Number(s.fillOpacity)) || solid(n, s.stroke, Number(s.strokeOpacity));
  };
  const under = (e, x, y) => { const hit = sr.elementsFromPoint(x, y), i = hit.indexOf(e); return i > 0 && hit.slice(0, i).some(covers); };
  const pe = document.createElement('style');
  pe.id = 'cc-pe';
  pe.textContent = '*{pointer-events:auto!important}svg *{pointer-events:visiblePainted!important}';
  sr.appendChild(pe);
  // the rectangle that clips this shape (`clip-path` naming a clip of one rectangle, in the shape's own units), if any: a point of
  // the shape outside it is not drawn
  const clipRect = (e) => {
    const m = (e.getAttribute('clip-path') || '').match(/url\(#([^)]+)\)/), cp = m && e.getRootNode().getElementById(m[1]);
    const rs = cp ? cp.querySelectorAll('rect') : [];
    return rs.length === 1 ? rs[0].getBBox() : null;
  };
  // A fill is painted when the shape or one of its parents names it (a stroked line without a fill keeps the default black,
  // which an open path does not show).
  const painted = (e) => { for (let n = e; n && n.nodeType === 1 && !(n instanceof SVGSVGElement); n = n.parentElement) if (n.hasAttribute('fill') || (n.getAttribute('style') || '').includes('fill') || n.getAttribute('class')) return true; return false; };
  // a weather pictogram (its group `v<letter>`) or the painted scene of the Sea page (`mc-scene`, hidden from assistive
  // technologies): drawings, not marks that carry a value
  const picto = (e) => { for (let n = e; n && n.nodeType === 1; n = n.parentElement) if ((n instanceof SVGGElement && /^v[a-z]$/.test(n.getAttribute('class') || '')) || n.classList.contains('mc-scene')) return true; return false; };
  // the box that clips this element (a strip that scrolls, a page): points outside it are not seen
  const clipOf = (e) => { for (let n = e.parentElement; n; n = n.parentElement) { const s = getComputedStyle(n); if (/(hidden|auto|scroll|clip)/.test(s.overflowX + s.overflowY) && !(n instanceof SVGElement)) return n.getBoundingClientRect(); } return null; };
  let id = 0;
  for (const e of root.querySelectorAll('path,line,polyline,polygon,circle,ellipse,rect')) {
    let edge = 0;  // the stroke measured on this shape, if any: a filled mark with an edge is read by its edge
    const fills = e.tagName !== 'line' && e.tagName !== 'polyline';
    if (!shown(e) || e.closest('defs,clipPath,mask,pattern,marker,symbol')) continue;
    const st = getComputedStyle(e), o = opac(e);
    const stroke = rgba(st.stroke), fill = rgba(st.fill);
    const ctm = e.getScreenCTM(); if (!ctm) continue;
    const scale = Math.sqrt(Math.abs(ctm.a * ctm.d - ctm.b * ctm.c)) || 1;
    const sw = parseFloat(st.strokeWidth) * scale;
    const box = e.getBoundingClientRect();
    const clip = clipOf(e);
    const keep = (x, y) => inside(x, y) && (!clip || (x >= clip.left && x <= clip.right && y >= clip.top && y <= clip.bottom));
    // a stroke painted with a gradient (the arc of the sun, a curve of the temperatures) is not measured (no one colour) but is
    // hidden with the measured ones: what lies under another line is not a line drawn over it
    if (/^url\(/.test(st.stroke) && sw >= 0.75) e.setAttribute('data-cs', 'g');
    if (casing(e)) continue;
    const cr = clipRect(e);
    if (stroke && st.stroke !== 'none' && !rule(stroke) && stroke[3] * Number(st.strokeOpacity) * o >= 0.12 && sw >= 0.75) {
      let len = 0; try { len = e.getTotalLength(); } catch (err) { len = 0; }
      if (len > 0) {
        const n = Math.max(3, Math.min(24, Math.round(len * scale / 6))), pts = [], off = sw / 2 + 2;
        let hid = false;
        const at = (l) => { const p = e.getPointAtLength(clamp(l, 0, len)); return new DOMPoint(p.x, p.y).matrixTransform(ctm); };
        for (let i = 0; i < n; i++) {
          const l = len * (i + 0.5) / n, u = e.getPointAtLength(l);
          if (cr && (u.x < cr.x || u.x > cr.x + cr.width || u.y < cr.y || u.y > cr.y + cr.height)) continue;  // clipped away
          const q = at(l), a = at(l - 1), b = at(l + 1);
          const tx = b.x - a.x, ty = b.y - a.y, tn = Math.hypot(tx, ty) || 1, nx = -ty / tn, ny = tx / tn;
          // the point on the line, and one on each side of it, just past its edge
          if (!keep(q.x, q.y)) continue;
          if (under(e, q.x, q.y)) { hid = true; continue; }
          pts.push([q.x, q.y, q.x + nx * off, q.y + ny * off, q.x - nx * off, q.y - ny * off]);
        }
        // a line seen nowhere (covered wherever it was looked at) is not measured, but it is still hidden in the ground: the
        // stem of a pointer stays out of the ground of its own tip, as when it was measured
        if (!pts.length && hid) e.setAttribute('data-cs', 'g');
        if (pts.length) {
          e.setAttribute('data-cs', ++id);
          edge = id;
          // the edge of a filled shape carries its fill: a side that falls on that fill (its own, or a neighbour's of the same
          // kind, a run of bars side by side) is not what the edge is read against
          const own = fills && fill && st.fill !== 'none' && !st.fill.startsWith('url') && painted(e) ? [...fill.slice(0, 3), +(fill[3] * Number(st.fillOpacity) * o).toFixed(3)] : null;
          out.push({ id, kind: 'stroke', picto: picto(e), where: path(e), ink: stroke.slice(0, 3), a: +(stroke[3] * Number(st.strokeOpacity) * o).toFixed(3), width: +sw.toFixed(2), pts, own, dash: st.strokeDasharray !== 'none' });
        }
      }
    }
    if (fills && fill && st.fill !== 'none' && !st.fill.startsWith('url') && !rule(fill) && painted(e) && fill[3] * Number(st.fillOpacity) * o >= 0.12 && box.width > 0.5 && box.height > 0.5 && box.width <= MARK && box.height <= MARK) {
      const x = box.left + box.width / 2, y = box.top + box.height / 2;
      if (keep(x, y)) {
        e.setAttribute('data-cm', ++id);
        out.push({ id, edge, kind: 'mark', picto: picto(e), where: path(e), ink: fill.slice(0, 3), a: +(fill[3] * Number(st.fillOpacity) * o).toFixed(3), width: +Math.min(box.width, box.height).toFixed(2), pts: [[x, y]] });
      }
    }
  }
  for (const e of root.querySelectorAll('*')) {
    if (e instanceof SVGElement || e.childElementCount || (e.textContent || '').trim() || !shown(e)) continue;
    const st = getComputedStyle(e), bg = rgba(st.backgroundColor), box = e.getBoundingClientRect();
    if (!bg || bg[3] * opac(e) < 0.12 || st.backgroundImage !== 'none' || rule(bg)) continue;
    const thin = Math.min(box.width, box.height), long = Math.max(box.width, box.height);
    if (thin <= 0.5 || thin > BAR || long < 6) continue;
    const across = box.width >= box.height, pts = [], clip = clipOf(e);
    for (let i = 0; i < 6; i++) {
      const x = across ? box.left + box.width * (i + 0.5) / 6 : box.left + box.width / 2, y = across ? box.top + box.height / 2 : box.top + box.height * (i + 0.5) / 6;
      if (inside(x, y) && (!clip || (x >= clip.left && x <= clip.right && y >= clip.top && y <= clip.bottom))) pts.push([x, y]);
    }
    if (!pts.length) continue;
    e.setAttribute('data-cm', ++id);
    out.push({ id, kind: 'bar', picto: false, where: path(e), ink: bg.slice(0, 3), a: +(bg[3] * opac(e)).toFixed(3), width: +thin.toFixed(2), pts });
  }
  pe.remove();
  return out;
}"""

CARD_GROUND = """() => { const m = getComputedStyle(document.getElementById('frame')).backgroundColor.match(/\\d+/g); return m.slice(0, 3).map(Number); }"""
HIDE_TEXTS = "*{color:transparent!important;-webkit-text-fill-color:transparent!important}svg text,svg tspan{fill:transparent!important}"
HIDE_LINES = (
    HIDE_TEXTS
    + "[data-cs]{stroke:transparent!important}"
    + "[data-cm]{fill:transparent!important;background:transparent!important;background-color:transparent!important}"
)
ADD_STYLE = """(css) => { const sr = document.querySelector('vigie-card').shadowRoot; const s = document.createElement('style'); s.id = 'cc-hide'; s.textContent = css; sr.appendChild(s); }"""
DROP_STYLE = """() => { const sr = document.querySelector('vigie-card').shadowRoot; sr.getElementById('cc-hide')?.remove(); sr.querySelectorAll('[data-cs],[data-cm]').forEach((e) => { e.removeAttribute('data-cs'); e.removeAttribute('data-cm'); }); }"""


def _lin(v: np.ndarray) -> np.ndarray:
    v = v / 255.0
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def luminance(rgb: np.ndarray) -> np.ndarray:
    """WCAG relative luminance of an array of sRGB colours (..., 3), 0-255."""
    lin = _lin(rgb.astype(float))
    return 0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]


def ratio(ink: np.ndarray, ground: np.ndarray) -> np.ndarray:
    """Contrast ratio of an ink over each ground colour."""
    a, b = luminance(ink), luminance(ground)
    return (np.maximum(a, b) + 0.05) / (np.minimum(a, b) + 0.05)


def laid(ink: Sequence[float], alpha: float, ground: np.ndarray) -> np.ndarray:
    """The colour an ink of this opacity makes on each ground pixel."""
    return np.asarray(ink, dtype=float) * alpha + ground.astype(float) * (1 - alpha)


def capture(page: Any) -> np.ndarray:
    """The page as RGB pixels, at the device scale of 1."""
    return np.asarray(Image.open(io.BytesIO(page.screenshot(full_page=True))).convert("RGB"))


def hexa(rgb: Any) -> str:
    return "#" + "".join(f"{int(round(v)):02x}" for v in rgb)


def palette_rules(card: Path, theme: str) -> list[list[int]]:
    """The palette's colours that carry no meaning, as RGB: the separators (`filet`), a gauge's hollow (`creux`), the card's
    own ground (`sur`, the casing that parts a line from what it crosses). Read from the card's source (a module: its
    `PALETTES` is not seen from the page)."""
    text = card.read_text(encoding="utf-8")
    block = text[text.index("const PALETTES = {") :]
    block = block[: block.index("\n};")]
    part = block[block.index("light: {") :] if theme == "light" else block[: block.index("light: {")]
    out = []
    for name in ("filet", "creux", "sur"):
        m = re.search(name + r": '(#[0-9A-Fa-f]{6})'", part)
        if m:
            out.append([int(m.group(1)[i : i + 2], 16) for i in (1, 3, 5)])
    return out


def near_letters(full: np.ndarray, ground: np.ndarray) -> np.ndarray:
    """The pixels of a box just around its letters (within RING px of a pixel the words change), the letters left out: what
    the words are read against, their halo where they have one (a halo is drawn in both captures, the words in one only)."""
    ink = np.abs(full.astype(int) - ground.astype(int)).max(axis=2) > 24
    if ink.sum() < 6:
        return np.zeros(ink.shape, dtype=bool)
    grown = np.asarray(Image.fromarray(ink.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(2 * RING + 1))) > 0
    return grown & ~ink


def measure_view(page: Any, rules: list[list[int]]) -> dict[str, list[dict[str, Any]]]:
    """Every text and line of the page shown, with its contrast."""
    page.evaluate("() => window.scrollTo(0, 0)")
    texts = page.evaluate(TEXTS)
    full = capture(page)
    page.evaluate(ADD_STYLE, HIDE_TEXTS)
    ground = capture(page)
    page.evaluate(DROP_STYLE)
    lines = page.evaluate(LINES, [MARK_PX, BAR_PX, rules])
    page.evaluate(ADD_STYLE, HIDE_LINES)
    ground_lines = capture(page)
    page.evaluate(DROP_STYLE)
    h, w = ground.shape[:2]
    out_t = []
    for t in texts:
        x0, y0 = max(0, int(t["x"])), max(0, int(t["y"]))
        x1, y1 = min(w, int(np.ceil(t["x"] + t["w"]))), min(h, int(np.ceil(t["y"] + t["h"])))
        if x1 <= x0 or y1 <= y0:
            continue
        px = ground[y0:y1, x0:x1].reshape(-1, 3)
        r = ratio(laid(t["ink"], t["a"], px), px)
        # read against the pixels just around the letters (its halo, where it has one), the whole box where they are too few
        ring = near_letters(full[y0:y1, x0:x1], ground[y0:y1, x0:x1]).reshape(-1)
        box = round(float(np.median(r)), 2)
        if ring.sum() >= 12:
            r = r[ring]
            px = px[ring]
        out_t.append(
            {
                "txt": t["txt"],
                "where": t["where"],
                "ink": hexa(t["ink"]),
                "a": t["a"],
                "size": t["size"],
                "ground": hexa(px.mean(axis=0)),
                "ratio": round(float(np.median(r)), 2),
                "p10": round(float(np.percentile(r, 10)), 2),
                "in_box": box,
                "box": [round(t["x"]), round(t["y"]), round(t["w"]), round(t["h"])],
            }
        )
    out_l = []
    for ln in lines:
        # The points where the line is seen: a point where hiding it changes nothing, though it would show there, is under
        # something drawn over it (the next day's column, a gap of its dashes) and is left out. A line the colour of its ground
        # changes nothing either: it is kept, and fails.
        seen = []
        for p in ln["pts"]:
            x, y = int(p[0]), int(p[1])
            if not (0 <= x < w and 0 <= y < h):
                continue
            g = ground_lines[y, x].astype(float)
            shows = float(np.abs(laid(ln["ink"], ln["a"], g[None, :])[0] - g).max()) > 24
            if shows and float(np.abs(full[y, x].astype(float) - g).max()) <= 3:
                continue
            seen.append(p)
        if not seen:
            continue
        pts = [(int(p[0]), int(p[1])) for p in seen]
        px = np.array([ground_lines[y, x] for x, y in pts])
        r = ratio(laid(ln["ink"], ln["a"], px), px)
        # A stroke along the edge of a shape (the top of the sand, the surface of the sea) is read against one side or the
        # other: its contrast is the better of its two sides, each the median of the points just past its edge. A line over
        # one ground has the same ground on both sides.
        # The edge of a filled shape is not read against its own fill: a side point on a pixel of that fill (laid on whatever
        # is under it) is left out, so a run of bars side by side is read by its outline.
        sides = []
        own = ln.get("own")
        for k in (2, 4):
            sp = [
                (int(p[k]), int(p[k + 1])) for p in seen if len(p) > k and 0 <= int(p[k]) < w and 0 <= int(p[k + 1]) < h
            ]
            if sp:
                spx = np.array([ground_lines[y, x] for x, y in sp])
                if own:
                    # the fill as painted: its colour, moved by what shows through it (at most the rest of its opacity)
                    near = np.abs(spx - np.asarray(own[:3], dtype=float)).max(axis=1) <= 8 + (1 - own[3]) * 120
                    spx = spx[~near]
                if len(spx):
                    sides.append(float(np.median(ratio(laid(ln["ink"], ln["a"], spx), spx))))
        rule = any(max(abs(a - b) for a, b in zip(ln["ink"], c, strict=True)) <= 2 for c in rules)
        out_l.append(
            {
                "id": ln["id"],
                "edge": ln.get("edge", 0),
                "kind": ln["kind"],
                "where": ln["where"],
                "ink": hexa(ln["ink"]),
                "a": ln["a"],
                "width": ln["width"],
                "dash": ln.get("dash", False),
                "rule": rule,
                "picto": bool(ln.get("picto")),
                "ground": hexa(px.mean(axis=0)),
                "ratio": round(max([float(np.median(r)), *sides]), 2),
                "under": round(float(np.median(r)), 2),
                "sides": [round(v, 2) for v in sides],
                "min": round(float(r.min()), 2),
                "at": [pts[0][0], pts[0][1]],
            }
        )
    # A filled mark with an edge of its own (the pale snow of the light theme) is read by that edge where the edge reads.
    edges = {ln["id"]: ln["ratio"] for ln in out_l if ln["kind"] == "stroke"}
    for ln in out_l:
        ln["edged"] = bool(ln["edge"]) and edges.get(ln["edge"], 0) >= LINE_MIN
    return {"texts": out_t, "lines": out_l}


# ---- the tide field of the Map page ----------------------------------------------------------------------------------------
_grids: dict[str, bytes] = {}


def tide_meta() -> dict[str, Any] | None:
    """The tide field's metadata from the public instance, its grid served by this page (`/cc-tide-grid`)."""
    try:
        req = urllib.request.Request(f"{INSTANCE}/v1/tides/field", headers={"User-Agent": AGENT})
        with urllib.request.urlopen(req, timeout=30) as r:
            meta = json.loads(r.read())
    except OSError as err:
        print(f"tide field unavailable ({err}): its lines are not measured", file=sys.stderr)
        return None
    meta["status"] = "ok"
    meta["grid_url"] = "/cc-tide-grid?" + meta["grid_url"].split("?", 1)[1]
    return meta


def serve_grid(route: Any) -> None:
    query = route.request.url.split("?", 1)[1]
    if query not in _grids:
        req = urllib.request.Request(f"{INSTANCE}/v1/tides/field/grid?{query}", headers={"User-Agent": AGENT})
        with urllib.request.urlopen(req, timeout=60) as r:
            _grids[query] = r.read()
    route.fulfill(status=200, body=_grids[query], headers={"content-type": "application/octet-stream"})


PATCH_TIDE = """(meta) => { const h = document.querySelector('vigie-card')._hass; if (!h || h.__cc) return; const o = h.callWS.bind(h);
  h.callWS = async (m) => (m && m.type === 'vigie/card/tide_field' ? JSON.parse(JSON.stringify(meta)) : o(m)); h.__cc = true; }"""
TIDE_READY = """() => { const c = document.querySelector('vigie-card'), m = c._gl; if (!m || !c._glReady || !m.getLayer('tide-field-pm')) return false;
  const s = m.getSource('vigie-tide-vector') || Object.values(m.style?.sourceCaches || {}).length; return !!c._tideDrawn && m.loaded() && m.areTilesLoaded(); }"""


def show_only(page: Any, layer: str | None) -> None:
    """Show one tide layer (or none) and wait for the map to draw."""
    page.evaluate(
        """([only, all]) => { const m = document.querySelector('vigie-card')._gl; for (const id of all) if (m.getLayer(id)) m.setLayoutProperty(id, 'visibility', only === id ? 'visible' : 'none'); m.triggerRepaint(); }""",
        [layer, list(TIDE_LAYERS) + ["tide-field-casing", "tide-field-pm-glow", "tide-field-extrusion"]],
    )
    page.wait_for_function("() => document.querySelector('vigie-card')._gl.loaded()", timeout=20_000)
    page.wait_for_timeout(700)


def tide_paint(page: Any, layer: str) -> dict[str, Any]:
    return page.evaluate(
        """(id) => { const m = document.querySelector('vigie-card')._gl; const t = m.getLayer(id).type;
        const p = (k) => { try { return m.getPaintProperty(id, k); } catch (e) { return null; } };
        return t === 'circle' ? { color: p('circle-color'), opacity: p('circle-opacity') } : { color: p('line-color'), opacity: p('line-opacity') }; }""",
        layer,
    )


def canvas_box(page: Any) -> tuple[int, int, int, int]:
    b = page.evaluate(
        "() => { const r = document.querySelector('vigie-card')._gl.getCanvas().getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }"
    )
    return int(b[0]) + 1, int(b[1]) + 1, int(b[2]) - 2, int(b[3]) - 2


# The view of the whole of France's Atlantic and Channel coasts: the fronts of the tide (high water, low water, in one and two
# hours) lie somewhere along them, seldom in the view of one town.
WIDE_VIEW = {"center": [-2.6, 47.2], "zoom": 5.2}


def measure_tides(page: Any) -> list[dict[str, Any]]:
    """Each tide layer of each style alone, against the map without it, pixel by pixel: in the card's view, then in a view of
    the whole coast."""
    out = []
    for view in ("card", "coast"):
        if view == "coast":
            page.evaluate("(v) => document.querySelector('vigie-card')._gl.jumpTo(v)", WIDE_VIEW)
            page.wait_for_timeout(4000)
        out += [{"zoom": view, **r} for r in measure_tide_styles(page)]
    return out


# The tide's lines, each alone: the fronts in one and two hours (one layer) one kind at a time, as each has its own width and
# opacity.
TIDE_PARTS = (
    ("tide-field-contour", None),
    ("tide-field-iso", "iso1"),
    ("tide-field-iso", "iso2"),
    ("tide-field-bm", None),
    ("tide-field-pm", None),
    ("tide-field-ribbon", None),
)
# the casing of the light theme and the glow of high water go with their line (each is drawn under it)
TIDE_UNDER = {
    "tide-field-iso": "tide-field-casing",
    "tide-field-bm": "tide-field-casing",
    "tide-field-pm": "tide-field-pm-glow",
}
SET_KIND = """([ids, kind]) => { const m = document.querySelector('vigie-card')._gl; const out = {};
  for (const id of ids) if (m.getLayer(id)) { out[id] = m.getFilter(id); if (kind) m.setFilter(id, ['all', out[id], ['==', ['get', 'kind'], kind]]); }
  return out; }"""
PUT_FILTERS = """(filters) => { const m = document.querySelector('vigie-card')._gl; for (const [id, f] of Object.entries(filters)) if (m.getLayer(id)) m.setFilter(id, f); }"""


def at_kind(value: Any, kind: str | None) -> float:
    """A paint value of a line for one kind (`['match', ['get', 'kind'], 'iso1', 1.7, 1.3]`), the largest if no kind."""
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, list) and value and value[0] == "match":
        pairs, default = value[2:-1], value[-1]
        for i in range(0, len(pairs), 2):
            if pairs[i] == kind:
                return float(pairs[i + 1])
        if kind:
            return float(default)
        return max(float(v) for v in [*pairs[1::2], default])
    return 1.0


def measure_tide_styles(page: Any) -> list[dict[str, Any]]:
    out = []
    for style in TIDE_STYLES:
        page.evaluate("(s) => document.querySelector('vigie-card')._tideChooseStyle(s)", style)
        page.wait_for_timeout(1500)
        x, y, w, h = canvas_box(page)
        show_only(page, None)
        bare = capture(page)[y : y + h, x : x + w].astype(int)
        for layer, kind in TIDE_PARTS:
            under_layer = TIDE_UNDER.get(layer)
            filters = page.evaluate(SET_KIND, [[layer, *([under_layer] if under_layer else [])], kind])
            # the line is read against its casing where it has one (the light theme's), else against the map
            cased = bare
            if under_layer:
                show_only(page, under_layer)
                cased = capture(page)[y : y + h, x : x + w].astype(int)
            show_only(page, layer)
            if under_layer:
                page.evaluate(
                    "(id) => { const m = document.querySelector('vigie-card')._gl; if (m.getLayer(id)) m.setLayoutProperty(id, 'visibility', 'visible'); }",
                    under_layer,
                )
            page.wait_for_timeout(500)
            drawn = capture(page)[y : y + h, x : x + w].astype(int)
            page.evaluate(PUT_FILTERS, filters)
            changed = np.abs(drawn - cased).sum(axis=2) > 24
            paint = tide_paint(page, layer)
            n = int(changed.sum())
            row = {"style": style, "layer": layer + (f":{kind}" if kind else ""), "pixels": n, "paint": paint}
            if n >= 20:
                inks = paint["color"]
                inks = (
                    [inks] if isinstance(inks, str) else [v for v in json.dumps(inks).split('"') if v.startswith("#")]
                )
                alpha = at_kind(paint["opacity"], kind)
                ground, under = bare[changed], cased[changed]
                order = np.argsort(_lin(ground.astype(float)) @ np.array([0.2126, 0.7152, 0.0722]))
                for ink in inks:
                    rgb = [int(ink[i : i + 2], 16) for i in (1, 3, 5)]
                    r = ratio(laid(rgb, alpha, ground), ground)
                    r_cased = ratio(laid(rgb, alpha, under), under)
                    row.setdefault("inks", []).append(
                        {
                            "ink": ink,
                            "a": alpha,
                            "p10": round(float(np.percentile(r, 10)), 2),
                            "median": round(float(np.median(r)), 2),
                            "p10_on_casing": round(float(np.percentile(r_cased, 10)), 2),
                            # the ground under the line, darkest, middle and lightest tenth (by luminance)
                            "ground": [hexa(ground[order[int(q * (len(order) - 1))]]) for q in (0.1, 0.5, 0.9)],
                        }
                    )
            out.append(row)
        show_only(page, "__all__")
        page.evaluate(
            """(all) => { const m = document.querySelector('vigie-card')._gl; for (const id of all) if (m.getLayer(id)) m.setLayoutProperty(id, 'visibility', 'visible'); }""",
            list(TIDE_LAYERS) + ["tide-field-casing", "tide-field-pm-glow", "tide-field-extrusion"],
        )
    return out


# ---- walking the pages -----------------------------------------------------------------------------------------------------
def go(page: Any, target: str, more: dict[str, Any] | None = None) -> bool:
    shown = page.evaluate(
        """async ([p, more]) => { const c = document.querySelector('vigie-card'); c._go(p); if (more) { Object.assign(c, more); c._render(); }
        await new Promise((r) => setTimeout(r, 500)); if (more) { Object.assign(c, more); c._render(); } await new Promise((r) => setTimeout(r, 250));
        return c._page === p; }""",
        [target, more],
    )
    return bool(shown)


def reconf(page: Any, more: dict[str, Any]) -> None:
    page.evaluate(
        """async (more) => { const c = document.querySelector('vigie-card'); const base = Object.fromEntries(Object.entries(c._config).filter(([k]) => !k.startsWith('_')));
        c.setConfig({ ...base, ...more }); c._go('home'); await new Promise((r) => setTimeout(r, 400)); }""",
        more,
    )


def views(page: Any, place: str, pages: tuple[str, ...]) -> Any:
    """Each view of the place: (name, function that shows it, or None when the page is not there)."""
    for p in pages:
        if p == "home":
            for s in FORECAST_STYLES:
                yield f"home:{s}", lambda s=s: (reconf(page, {"forecast_style": s}), True)[1]
            reconf(page, {"forecast_style": "clouds"})
        elif p == "place":
            if not go(page, "place"):
                continue
            for v in page.evaluate("() => document.querySelector('vigie-card')._placeViews || []"):
                yield f"place:{v}", lambda v=v: go(page, "place", {"_placeView": v})
        elif p == "sea":
            if not go(page, "sea"):
                continue
            beaches = page.evaluate("() => (document.querySelector('vigie-card')._config.beaches || []).length") or 1
            for i in range(beaches):
                for tab, parts in SEA_TABS:

                    def show(i: int = i, tab: str = tab, parts: bool = parts, many: bool = beaches > 1) -> bool:
                        go(page, "sea")
                        if many:
                            try:
                                show_beach(page, i)
                            except Exception:  # noqa: BLE001  a beach the demo did not record
                                return False
                        return go(page, "sea", {"_seaTab": tab, "_seaParts": parts})

                    yield f"sea:{i}:{tab}{'+parts' if parts else ''}", show
        elif p == "mountain":
            for t in MOUNTAIN_TABS:
                yield f"mountain:{t}", lambda t=t: go(page, "mountain", {"_mtnTab": t})
        else:
            yield p, lambda p=p: go(page, p)


def open_demo(browser: Any, base: str, place: str, theme: str, width: int, ground: str | None) -> Any:
    vw = max(1400, width + 200)
    context = browser.new_context(
        viewport={"width": vw, "height": 3000}, device_scale_factor=1, reduced_motion="reduce"
    )
    kept = {
        "vigie-demo": {"place": place, "theme": theme, "lang": "fr", "width": 480},
        "vigie-card-map-layers": {"towns": True, "tide": True},
    }
    context.add_init_script(
        "try { for (const [k, v] of Object.entries(%s)) localStorage.setItem(k, JSON.stringify(v)); } catch (e) {}"
        % json.dumps(kept)
    )
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)[:200]))
    page.route("**/cc-tide-grid*", serve_grid)
    page.goto(base + "/index.html")
    page.wait_for_function(
        "() => { const c = document.querySelector('vigie-card'); return c && c.shadowRoot && c.shadowRoot.querySelector('.page'); }",
        timeout=20_000,
    )
    if ground:
        page.evaluate("(g) => document.getElementById('frame').style.setProperty('--ha-card-background', g)", ground)
    if width != 480:
        # the demo's page is at most 1,120 px wide: a wider card (a panel view of a 1,280 px window) needs it wider
        page.add_style_tag(content=".page{max-width:none!important}")
        set_width(page, width)
    page.wait_for_timeout(300)
    return context, page, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("site", type=Path, help="the folder written by tools/build_card_demo.py")
    parser.add_argument("--out", type=Path, default=Path("contrast-report"))
    parser.add_argument("--widths", type=int, nargs="+", default=[480, 1280])
    parser.add_argument("--themes", nargs="+", default=["light", "dark"], choices=["light", "dark"])
    parser.add_argument("--places", nargs="+", default=list(PLACES), choices=list(PLACES))
    parser.add_argument("--pages", nargs="+", help="only these pages (home, details, place, sea, map, mountain)")
    parser.add_argument("--no-tides", action="store_true", help="do not measure the tide field of the Map page")
    parser.add_argument("--shots", action="store_true", help="write a capture of each view")
    args = parser.parse_args(argv)
    if not (args.site / "vigie-card.js").is_file():
        print(
            f"{args.site} has no vigie-card.js: run python tools/build_card_demo.py {args.site} first", file=sys.stderr
        )
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    meta = None if args.no_tides else tide_meta()
    server, base = serve(args.site)
    report: dict[str, Any] = {"texts": [], "lines": [], "tides": [], "errors": []}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                args=["--enable-unsafe-swiftshader", "--use-gl=angle", "--use-angle=swiftshader"]
            )
            for theme, ground in [s for s in SCHEMES if s[0] in args.themes]:
                scheme = f"{theme}{ground or ''}"
                for width in args.widths:
                    for place in args.places:
                        context, page, errors = open_demo(browser, base, place, theme, width, ground)
                        if meta:
                            page.evaluate(PATCH_TIDE, meta)
                        rules = palette_rules(args.site / "vigie-card.js", theme)
                        # the card's own ground too (`--vc-carte`): the casing of a line or of a dot is drawn in it
                        rules.append(page.evaluate(CARD_GROUND))
                        pages = tuple(x for x in PLACES[place] if not args.pages or x in args.pages)
                        for name, show in views(page, place, pages):
                            if not show():
                                continue
                            tag = f"{scheme}/{width}/{place}/{name}"
                            if name == "map":
                                page.wait_for_timeout(2500)
                            got = measure_view(page, rules)
                            for k in ("texts", "lines"):
                                report[k] += [{"view": tag, **r} for r in got[k]]
                            if args.shots:
                                (
                                    args.out / (tag.replace("/", "_").replace(":", "-").replace("#", "") + ".png")
                                ).write_bytes(page.screenshot(full_page=True))
                            if name == "map" and meta:
                                try:
                                    page.wait_for_function(TIDE_READY, timeout=40_000)
                                    report["tides"] += [{"view": tag, **r} for r in measure_tides(page)]
                                except Exception as err:  # noqa: BLE001  no network, no WebGL: said, not measured
                                    report["errors"].append(f"{tag}: tide field not measured ({str(err)[:120]})")
                        report["errors"] += [f"{scheme}/{width}/{place}: {e}" for e in errors]
                        context.close()
            browser.close()
    finally:
        server.shutdown()
    failing = [
        *({"what": "text", **t} for t in report["texts"] if t["ratio"] < TEXT_MIN),
        *(
            {"what": "line", **ln}
            for ln in report["lines"]
            if ln["ratio"] < LINE_MIN and not ln["rule"] and not ln["picto"] and not ln["edged"]
        ),
        *(
            {"what": "tide", "view": t["view"], "zoom": t["zoom"], "style": t["style"], "layer": t["layer"], **i}
            for t in report["tides"]
            for i in t.get("inks", [])
            if max(i["p10"], i["p10_on_casing"]) < LINE_MIN
        ),
    ]
    report["failing"] = failing
    (args.out / "contrast.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(
        f"texts {len(report['texts'])}, lines {len(report['lines'])}, tide layers {len(report['tides'])}: {len(failing)} under the line"
    )
    for e in report["errors"][:10]:
        print("note:", e)
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
