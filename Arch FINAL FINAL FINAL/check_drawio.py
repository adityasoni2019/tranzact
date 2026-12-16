#!/usr/bin/env python3
"""Validate pdf-service-architecture.drawio against the brief's checklist (section 10)."""
import html
import re
import sys
import xml.etree.ElementTree as ET

import build_drawio as B
from drawio_lib import fit_report, parse_style

VERBOSE = "-v" in sys.argv
errors, warnings = [], []


def err(msg):
    errors.append(msg)


def warn(msg):
    warnings.append(msg)


pages = B.build()
tree = ET.parse(B.OUT)
root = tree.getroot()

# ---------------------------------------------------------------- 1. structure
names = [d.get("name") for d in root.findall("diagram")]
if names != ["1 · Architecture", "2 · Hard parts", "3 · Download Tray UX"]:
    err(f"page names {names}")
all_ids = []
for d in root.findall("diagram"):
    m = d.find("mxGraphModel")
    if m is None or (d.text and d.text.strip()):
        err(f"{d.get('name')}: not an uncompressed mxGraphModel")
        continue
    cells = m.find("root").findall("mxCell")
    if cells[0].get("id") != "0" or cells[1].get("id") != "1" or cells[1].get("parent") != "0":
        err(f"{d.get('name')}: root cells 0/1 missing")
    ids = {c.get("id") for c in cells}
    for c in cells[2:]:
        if c.get("parent") != "1":
            err(f"{c.get('id')} parent != 1")
        if c.get("edge") == "1":
            for end in ("source", "target"):
                if c.get(end) and c.get(end) not in ids:
                    err(f"{c.get('id')}: {end} {c.get(end)} missing")
    all_ids += [c.get("id") for c in cells[2:]]
dups = {i for i in all_ids if all_ids.count(i) > 1}
if dups:
    err(f"duplicate ids: {sorted(dups)}")

# ---------------------------------------------------------------- 2. page-1 inventory
p1 = pages[0]
want_edges = ["e1a", "e1b", "e2a", "e2b", "e3", "e4", "e5", "e6", "e7a", "e7b", "e8", "e9",
              "e10a", "e10b", "e11", "e12", "e13", "e14", "e15", "e16", "e17", "e18", "e19", "e20", "e21", "e22"]
have = [c["id"][3:] for c in p1.cells if c["kind"] == "e" and re.fullmatch(r"p1-e\d+[ab]?", c["id"])]
if sorted(have) != sorted(want_edges):
    err(f"page 1 lines: {have}")
diag_badges = [c for c in p1.cells if re.fullmatch(r"p1-b[1-6A-G]", c["id"])]
if len(diag_badges) != 13:
    err(f"page 1 diagram badges: {len(diag_badges)}")
chips = [c for c in p1.cells if re.fullmatch(r"p1-(chip_C\d|c6)", c["id"])]
if sorted(c["value"] for c in chips) != ["C1", "C2", "C3", "C4", "C5", "C6"]:
    err(f"page 1 chips: {[c['value'] for c in chips]}")
for need in ("p1-legend", "p1-panel", "p1-footer"):
    if need not in p1.by_id:
        err(f"missing {need}")


# ---------------------------------------------------------------- geometry helpers
def inter(a, b, pad=0.0):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return (min(ax + aw, bx + bw) - max(ax, bx) > pad) and (min(ay + ah, by + bh) - max(ay, by) > pad)


def contains(outer, inner):
    ox, oy, ow, oh = outer
    ix, iy, iw, ih = inner
    return ox <= ix and oy <= iy and ix + iw <= ox + ow and iy + ih <= oy + oh


def polyline(P, e):
    sd = parse_style(e["style"])
    if e["source"]:
        sx, sy, sw, sh = P.by_id[e["source"]]["geo"]
        tx, ty, tw, th = P.by_id[e["target"]]["geo"]
        a = (sx + float(sd["exitX"]) * sw, sy + float(sd["exitY"]) * sh)
        b = (tx + float(sd["entryX"]) * tw, ty + float(sd["entryY"]) * th)
    else:
        a, b = e["sp"], e["tp"]
    return [a] + list(e["points"]) + [b]


def seg_hits_rect(p, q, r, pad=1.0):
    x, y, w, h = r
    x0, x1 = sorted((p[0], q[0]))
    y0, y1 = sorted((p[1], q[1]))
    return x0 < x + w - pad and x1 > x + pad and y0 < y + h - pad and y1 > y + pad


# ---------------------------------------------------------------- 3. per-page geometry checks
for P in pages:
    cards = [c for c in P.cells if c["kind"] == "v" and "card" in c["tags"]]
    for i, a in enumerate(cards):
        for b in cards[i + 1:]:
            if inter(a["geo"], b["geo"]) and not (contains(a["geo"], b["geo"])
                                                  or contains(b["geo"], a["geo"])):
                err(f"cards overlap: {a['id']} / {b['id']}")
    texts = [c for c in P.cells if c["kind"] == "v" and c["style"].startswith("text;")
             and "icon" not in c["tags"]]
    badges = [c for c in P.cells if c["kind"] == "v" and ({"badge", "chip"} & c["tags"])]
    for e in [c for c in P.cells if c["kind"] == "e"]:
        pts = polyline(P, e)
        for p, q in zip(pts, pts[1:]):
            if abs(p[0] - q[0]) > 0.01 and abs(p[1] - q[1]) > 0.01:
                err(f"{e['id']}: diagonal segment {p}->{q}")
            for c in cards:
                if c["id"] in (e["source"], e["target"]):
                    continue
                if all(contains(c["geo"], (px_, py_, 0, 0)) for px_, py_ in pts):
                    continue  # edge drawn wholly inside this card (page-2 visuals)
                if seg_hits_rect(p, q, c["geo"]):
                    err(f"{e['id']}: runs through card {c['id']}")
            for t in texts:
                if seg_hits_rect(p, q, t["geo"], pad=2):
                    warn(f"{e['id']}: crosses text cell {t['id']} (check its text extent)")
            for bd in badges:
                if seg_hits_rect(p, q, bd["geo"], pad=1):
                    warn(f"{e['id']}: touches badge/chip {bd['id']}")
    for bd in badges:
        for t in texts:
            if inter(bd["geo"], t["geo"], pad=1):
                warn(f"badge/chip {bd['id']} overlaps text cell {t['id']}")

# ---------------------------------------------------------------- 4. colour discipline
for P in pages[:2]:
    for c in P.cells:
        blob = (c["style"] + " " + c["value"]).upper()
        if "#2563EB" in blob and "blue" not in c["tags"]:
            err(f"blue used outside the single flow: {c['id']}")
        if "#EA580C" in blob and "orange" not in c["tags"]:
            err(f"orange used outside the bulk flow: {c['id']}")
for P in pages:
    for c in P.cells:
        if "resourceIcon" in c["style"] and "fillColor=#475569" not in c["style"]:
            err(f"icon not slate: {c['id']}")

# ---------------------------------------------------------------- 5. fonts and text fit
for P in pages:
    for c in P.cells:
        sd = parse_style(c["style"])
        sizes = [float(sd["fontSize"])] if "fontSize" in sd and c["value"] else []
        sizes += [float(s) for s in re.findall(r"font-size:\s*([\d.]+)px", c["value"])]
        if sizes and min(sizes) < 10.5:
            err(f"{c['id']}: font {min(sizes)} px < 10.5")
        if sd.get("fontFamily") not in (None, "Helvetica", "Courier New"):
            err(f"{c['id']}: font family {sd.get('fontFamily')}")
        if c["kind"] == "v" and c.get("fit"):
            r = fit_report(c)
            if not r["ok"]:
                err(f"text overflow {c['id']}: needs {r['need_h']:.0f}px, has {r['avail_h']:.0f}px "
                    f"({r['lines']} lines)")
            if VERBOSE:
                print(f"{c['id']:<22} {r['need_h']:5.0f}/{r['avail_h']:<5.0f} {r['text']}")

# ---------------------------------------------------------------- 6. numbers from the brief
txt = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", c["value"])) for P in pages for c in P.cells)
txt = re.sub(r"\s+", " ", txt)
for needle in ["~3 s", "< 5 s", "42", "80 + 70", "200-row chunks", "450 rows", "every 2 s",
               "15-min", "3 tries", "8 years", "≈ ₹5,270", "$46", "42 %", "~220–360k", "80 in parallel",
               "max 70 in parallel", "≈ ₹5,270 / month"]:
    if needle not in txt:
        err(f"number/text missing: {needle!r}")

print(f"{len(errors)} error(s), {len(warnings)} warning(s)")
for e in errors:
    print("  ERROR", e)
for w in warnings:
    print("  warn ", w)
sys.exit(1 if errors else 0)
