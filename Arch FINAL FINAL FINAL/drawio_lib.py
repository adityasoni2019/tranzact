"""Small helper library for writing draw.io files with ElementTree.

- Page: collects cells (vertices / edges) with a z-layer, writes uncompressed XML.
- Text-fit simulator: Helvetica AFM widths + greedy word wrap, enough to catch
  labels that would overflow their boxes before the file is ever opened.
"""
import html as _html
import re
import xml.etree.ElementTree as ET

FONT = "Helvetica"

# ---------------------------------------------------------------- palette
INK, STRONG, BODY, MUTED, FAINT = "#0F172A", "#334155", "#475569", "#64748B", "#94A3B8"
CARD_FILL, CARD_STROKE, HAIR = "#FFFFFF", "#CBD5E1", "#E2E8F0"
BLUE, ORANGE, VIOLET, NEUTRAL_TAG = "#2563EB", "#EA580C", "#7C3AED", "#334155"
RED = "#DC2626"
NOTE_FILL, NOTE_STROKE, NOTE_TEXT = "#FFFBEB", "#FDE68A", "#78350F"
GREEN, AMBER, TRAY_HEAD = "#16A34A", "#D97706", "#1E293B"
TEAL_FILL, TEAL_STROKE, TEAL_INK = "#F0FDFA", "#5EEAD4", "#115E59"

# z-layers: document order == z-order in draw.io
L_ZONE, L_CONTAINER, L_CARD, L_SHAPE, L_TEXT, L_EDGE, L_BADGE = range(7)

# ---------------------------------------------------------------- styles
ZONE = ("rounded=1;absoluteArcSize=1;arcSize=18;html=1;whiteSpace=wrap;verticalAlign=top;"
        "align=left;spacingLeft=16;spacingTop=10;fontFamily=Helvetica;fontSize=13;fontStyle=1;"
        "strokeWidth=1.5;")
CARD = ("rounded=1;absoluteArcSize=1;arcSize=14;html=1;whiteSpace=wrap;fillColor=#FFFFFF;"
        "strokeColor=#CBD5E1;shadow=1;align=left;verticalAlign=top;spacingLeft=62;spacingTop=12;"
        "spacingRight=10;fontFamily=Helvetica;fontSize=12;fontColor=#475569;")
COMPACT = CARD.replace("align=left;", "align=center;").replace("spacingLeft=62;", "spacingLeft=6;") \
              .replace("spacingTop=12;", "spacingTop=50;").replace("spacingRight=10;", "spacingRight=6;")
NOTE = ("rounded=1;absoluteArcSize=1;arcSize=12;html=1;whiteSpace=wrap;fillColor=#FFFBEB;"
        "strokeColor=#FDE68A;fontColor=#78350F;align=left;verticalAlign=top;spacing=12;"
        "fontFamily=Helvetica;fontSize=12;")
BADGE = ("ellipse;aspect=fixed;html=1;whiteSpace=wrap;fillColor=#2563EB;strokeColor=#FFFFFF;"
         "strokeWidth=2;fontColor=#FFFFFF;fontStyle=1;fontSize=12;fontFamily=Helvetica;")
CHIP = ("rounded=1;arcSize=50;html=1;fillColor=#7C3AED;strokeColor=#FFFFFF;strokeWidth=2;"
        "fontColor=#FFFFFF;fontStyle=1;fontSize=11;fontFamily=Helvetica;")
FLOW = "edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;strokeWidth=2.5;endArrow=block;endFill=1;endSize=7;"
STATUS = ("edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;strokeWidth=1.5;dashed=1;dashPattern=5 4;"
          "strokeColor=#64748B;endArrow=open;endSize=8;")
LINE_LABEL = ("text;html=1;whiteSpace=wrap;align=left;verticalAlign=middle;fontFamily=Helvetica;"
              "fontSize=11;fontStyle=2;fontColor=#475569;")
TEXT = "text;html=1;whiteSpace=wrap;fontFamily=Helvetica;strokeColor=none;fillColor=none;"
ICON = ("sketch=0;outlineConnect=0;html=1;aspect=fixed;dashed=0;fillColor=#475569;"
        "strokeColor=#FFFFFF;shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.{name};")


def esc(s):
    """Escape literal text that goes inside an HTML label."""
    return _html.escape(s, quote=False)


def parse_style(style):
    d = {}
    for part in style.split(";"):
        if not part:
            continue
        if "=" in part:
            k, v = part.split("=", 1)
            d[k] = v
        else:
            d[part] = None
    return d


def fmt(v):
    if isinstance(v, float):
        if abs(v - round(v)) < 1e-9:
            return str(int(round(v)))
        return ("%.6f" % v).rstrip("0").rstrip(".")
    return str(v)


# ---------------------------------------------------------------- page model
class Page:
    def __init__(self, prefix, name, did, width, height):
        self.prefix, self.name, self.did = prefix, name, did
        self.width, self.height = width, height
        self.cells = []
        self.by_id = {}

    def _add(self, cell):
        cid = cell["id"]
        assert cid not in self.by_id, "duplicate id " + cid
        self.by_id[cid] = cell
        self.cells.append(cell)
        return cell

    def id(self, local):
        return self.prefix + local

    def vertex(self, local, value, style, x, y, w, h, layer=L_SHAPE, tags=(), fit=False):
        return self._add(dict(kind="v", id=self.id(local), value=value, style=style,
                              geo=(x, y, w, h), layer=layer, tags=set(tags), fit=fit))

    def text(self, local, value, x, y, w, h, size=12, color=BODY, align="left", valign="top",
             bold=False, italic=False, extra="", tags=(), fit=True, layer=L_TEXT, safety=None):
        fs = (1 if bold else 0) | (2 if italic else 0)
        style = (TEXT + f"align={align};verticalAlign={valign};fontSize={size};fontColor={color};"
                 f"fontStyle={fs};spacing=2;" + extra)
        c = self.vertex(local, value, style, x, y, w, h, layer=layer, tags=tags, fit=fit)
        if safety:
            c["safety"] = safety  # wrap width verified in a real render
        return c

    def edge(self, local, style, source=None, target=None, ports=None, points=(),
             sp=None, tp=None, layer=L_EDGE, tags=(), value=""):
        st = style
        if ports:
            ex, ey, nx, ny = ports
            st += (f"exitX={fmt(float(ex))};exitY={fmt(float(ey))};exitDx=0;exitDy=0;"
                   f"entryX={fmt(float(nx))};entryY={fmt(float(ny))};entryDx=0;entryDy=0;")
        return self._add(dict(kind="e", id=self.id(local), value=value, style=st,
                              source=self.id(source) if source else None,
                              target=self.id(target) if target else None,
                              points=list(points), sp=sp, tp=tp, layer=layer, tags=set(tags)))

    def geo(self, local_or_id):
        cid = local_or_id if local_or_id in self.by_id else self.id(local_or_id)
        return self.by_id[cid]["geo"]

    # -- XML
    def to_element(self):
        d = ET.Element("diagram", name=self.name, id=self.did)
        m = ET.SubElement(d, "mxGraphModel", dx="1600", dy="1000", grid="1", gridSize="10",
                          guides="1", tooltips="1", connect="1", arrows="1", fold="1", page="1",
                          pageScale="1", pageWidth=fmt(self.width), pageHeight=fmt(self.height),
                          background="#FFFFFF", math="0", shadow="0")
        root = ET.SubElement(m, "root")
        ET.SubElement(root, "mxCell", id="0")
        ET.SubElement(root, "mxCell", id="1", parent="0")
        for c in sorted(self.cells, key=lambda c: c["layer"]):  # stable sort keeps order
            if c["kind"] == "v":
                el = ET.SubElement(root, "mxCell", id=c["id"], value=c["value"], style=c["style"],
                                   vertex="1", parent="1")
                x, y, w, h = c["geo"]
                ET.SubElement(el, "mxGeometry", x=fmt(x), y=fmt(y), width=fmt(w), height=fmt(h),
                              **{"as": "geometry"})
            else:
                attrs = dict(id=c["id"], value=c["value"], style=c["style"], edge="1", parent="1")
                if c["source"]:
                    attrs["source"] = c["source"]
                if c["target"]:
                    attrs["target"] = c["target"]
                el = ET.SubElement(root, "mxCell", **attrs)
                g = ET.SubElement(el, "mxGeometry", relative="1", **{"as": "geometry"})
                if c["sp"]:
                    ET.SubElement(g, "mxPoint", x=fmt(c["sp"][0]), y=fmt(c["sp"][1]),
                                  **{"as": "sourcePoint"})
                if c["tp"]:
                    ET.SubElement(g, "mxPoint", x=fmt(c["tp"][0]), y=fmt(c["tp"][1]),
                                  **{"as": "targetPoint"})
                if c["points"]:
                    arr = ET.SubElement(g, "Array", **{"as": "points"})
                    for (px, py) in c["points"]:
                        ET.SubElement(arr, "mxPoint", x=fmt(px), y=fmt(py))
        return d


def write_file(pages, path):
    mx = ET.Element("mxfile", host="app.diagrams.net", agent="python-etree", version="24.7.17",
                    type="device")
    for p in pages:
        mx.append(p.to_element())
    ET.indent(mx, space="  ")
    ET.ElementTree(mx).write(path, encoding="UTF-8", xml_declaration=True)


# ---------------------------------------------------------------- text metrics
_REG = dict(zip(
    " !\"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~",
    [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
     556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015,
     667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722,
     667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333,
     556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333,
     500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]))
_BOLD = dict(zip(
    " !\"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~",
    [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,
     556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975,
     722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778, 667, 778, 722,
     667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333,
     556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389,
     556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584]))
_SPECIAL = {"·": 278, "—": 1000, "–": 556, "’": 222, "‘": 222, "“": 333, "”": 333, "•": 350,
            "…": 1000, "×": 584, "≈": 584, "≤": 584, "≥": 584, "₹": 600, "→": 1000, "←": 1000,
            "↓": 600, "↻": 900, "⟳": 900, "✓": 800, "✕": 800, "⌄": 600, "⚠": 1000, "÷": 584,
            "①": 1000, "②": 1000, "③": 1000, " ": 278, "%": 889, "✗": 800, "⬇": 1000}
_ZERO = {"︎", "️", "​"}


def char_w(ch, bold=False, mono=False):
    if ch in _ZERO:
        return 0
    if mono:
        return 600
    t = _BOLD if bold else _REG
    if ch in t:
        return t[ch]
    if ch in _SPECIAL:
        return _SPECIAL[ch]
    if ord(ch) >= 0x1F000 or ch in "⚡":
        return 1250  # colour emoji
    return 800


def text_w(s, size, bold=False, mono=False):
    return sum(char_w(c, bold, mono) for c in s) * size / 1000.0


_TAG = re.compile(r"(<[^>]+>)")
_CSS = re.compile(r"([a-z-]+)\s*:\s*([^;]+)")


def _parse_css(tag):
    m = re.search(r'style\s*=\s*"([^"]*)"', tag) or re.search(r"style\s*=\s*'([^']*)'", tag)
    return dict((k.strip(), v.strip()) for k, v in _CSS.findall(m.group(1))) if m else {}


def layout(label, width, size=12, bold=False, italic=False, mono=False, safety=0.975):
    """Return (height, n_lines, widest_line_px, lines) for an html label wrapped at width."""
    state = [dict(size=size, bold=bold, mono=mono)]
    blocks = []  # each: dict(pl, ti, mt, mb, lines=[[(text, st), ...], ...])

    def new_block(pl=0.0, ti=0.0, mt=0.0, mb=0.0):
        blocks.append(dict(pl=pl, ti=ti, mt=mt, mb=mb, lines=[[]]))

    new_block()
    for tok in _TAG.split(label):
        if not tok:
            continue
        if tok.startswith("<"):
            t = tok.lower()
            name = re.match(r"</?\s*([a-z0-9]+)", t).group(1)
            closing = t.startswith("</")
            if name == "br":
                blocks[-1]["lines"].append([])
            elif name == "div":
                if closing:
                    state.pop()
                    new_block()
                else:
                    css = _parse_css(tok)
                    px = lambda k: float(css.get(k, "0").replace("px", "") or 0)
                    if any(blocks[-1]["lines"]) or len(blocks[-1]["lines"]) > 1:
                        pass
                    new_block(px("padding-left"), px("text-indent"), px("margin-top"),
                              px("margin-bottom"))
                    st = dict(state[-1])
                    if "font-size" in css:
                        st["size"] = float(css["font-size"].replace("px", ""))
                    state.append(st)
            elif name in ("b", "strong", "i", "em", "span", "font", "u", "code"):
                if closing:
                    state.pop()
                else:
                    st = dict(state[-1])
                    if name in ("b", "strong"):
                        st["bold"] = True
                    if name == "code":
                        st["mono"] = True
                    css = _parse_css(tok)
                    if "font-size" in css:
                        st["size"] = float(css["font-size"].replace("px", ""))
                    if "font-weight" in css:
                        st["bold"] = css["font-weight"] in ("bold", "700", "600")
                    if "font-family" in css and "courier" in css["font-family"].lower():
                        st["mono"] = True
                    state.append(st)
            continue
        blocks[-1]["lines"][-1].append((_html.unescape(tok), dict(state[-1])))

    total_h, n_lines, widest, out_lines = 0.0, 0, 0.0, []
    for b in blocks:
        if b["lines"] == [[]] and not (b["mt"] or b["mb"]):
            continue
        total_h += b["mt"] + b["mb"]
        first = True
        for hard in b["lines"]:
            # tokens: (word, width, size, is_space)
            toks = []
            for txt, st in hard:
                for w in re.findall(r"\s+|[^\s]+", txt):
                    sp = w.isspace()
                    toks.append((w, text_w(" " if sp else w, st["size"], st["bold"], st["mono"]),
                                 st["size"], sp))
            sizes = [t[2] for t in toks] or [hard[0][1]["size"] if hard else size]
            cur_w, cur_txt, cur_sizes, pending = 0.0, "", [], 0.0
            lines_here = []
            for (w, ww, sz, sp) in toks:
                avail = (width - b["pl"] - (b["ti"] if first and not lines_here else 0)) * safety
                if sp:
                    pending = ww if cur_txt else 0.0
                    continue
                if cur_txt and cur_w + pending + ww > avail:
                    lines_here.append((cur_txt, cur_w, max(cur_sizes)))
                    cur_w, cur_txt, cur_sizes, pending = ww, w, [sz], 0.0
                else:
                    cur_w += pending + ww
                    cur_txt += (" " if pending else "") + w
                    cur_sizes.append(sz)
                    pending = 0.0
            lines_here.append((cur_txt, cur_w, max(cur_sizes) if cur_sizes else max(sizes)))
            for (t, w, sz) in lines_here:
                total_h += sz * 1.2
                n_lines += 1
                widest = max(widest, w)
                out_lines.append(t)
            first = False
    return total_h, n_lines, widest, out_lines


def label_box(style_d, w, h):
    """Available text box (width, height) for a vertex label given its style."""
    sp = float(style_d.get("spacing", 2))
    sl = float(style_d.get("spacingLeft", 0)) + sp
    sr = float(style_d.get("spacingRight", 0)) + sp
    st = float(style_d.get("spacingTop", 0)) + sp
    sb = float(style_d.get("spacingBottom", 0)) + sp
    return w - sl - sr, h - st - sb


def fit_report(cell):
    sd = parse_style(cell["style"])
    x, y, w, h = cell["geo"]
    aw, ah = label_box(sd, w, h)
    fs = int(sd.get("fontStyle", 0) or 0)
    mono = "courier" in sd.get("fontFamily", "").lower()
    th, n, widest, lines = layout(cell["value"], aw, float(sd.get("fontSize", 11)),
                                  bold=bool(fs & 1), mono=mono, safety=cell.get("safety", 0.975))
    return dict(id=cell["id"], avail_w=aw, avail_h=ah, need_h=th, lines=n, widest=widest,
                text=lines, ok=th <= ah + 0.5)
