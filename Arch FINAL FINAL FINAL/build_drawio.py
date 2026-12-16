#!/usr/bin/env python3
"""Generate pdf-service-architecture.drawio (3 pages, uncompressed).

    python3 build_drawio.py            # writes the file next to this script
    python3 check_drawio.py            # validates it
"""
import os

from drawio_lib import *  # noqa: F401,F403  (palette, styles, Page, layout, esc)

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "pdf-service-architecture.drawio")

MONO = "font-family:Courier New"
SLATE = STRONG  # heavy-lane line + badge colour (#334155): carries both single and bulk docs


def T(title, size=14):
    return f'<b style="font-size:{size}px;color:#0F172A">{title}</b>'


# ------------------------------------------------------------------ shared helpers
def zone(P, local, header, x, y, w, h, fill, stroke, font, dashed=False):
    st = ZONE + f"fillColor={fill};strokeColor={stroke};fontColor={font};"
    if dashed:
        st += "dashed=1;dashPattern=6 4;"
    return P.vertex(local, header, st, x, y, w, h, layer=L_ZONE, tags={"zone"})


def aws_icon(P, local, name, x, y, size=40):
    return P.vertex(local, "", ICON.format(name=name), x, y, size, size, layer=L_SHAPE,
                    tags={"icon"})


def slate_square(P, local, x, y, size=40, arc=8):
    st = (f"rounded=1;absoluteArcSize=1;arcSize={arc};html=1;whiteSpace=wrap;fillColor={BODY};"
          "strokeColor=none;")
    return P.vertex(local, "", st, x, y, size, size, layer=L_SHAPE, tags={"icon"})


def browser_glyph(P, local, x, y):
    """Slate square with a white browser-window outline (no emoji needed)."""
    slate_square(P, local, x, y)
    win = ("rounded=1;absoluteArcSize=1;arcSize=5;html=1;fillColor=none;strokeColor=#FFFFFF;"
           "strokeWidth=1.8;")
    P.vertex(local + "_win", "", win, x + 8, y + 10, 24, 20, layer=L_SHAPE, tags={"icon"})
    bar = "rounded=0;html=1;fillColor=#FFFFFF;strokeColor=none;"
    P.vertex(local + "_bar", "", bar, x + 8, y + 15, 24, 1.8, layer=L_SHAPE, tags={"icon"})


def tray_glyph(P, local, x, y):
    """Slate square with a white 'download to tray' glyph."""
    slate_square(P, local, x, y)
    P.text(local + "_arrow", "↓", x, y + 4, 40, 24, size=20, color="#FFFFFF", align="center",
           valign="middle", bold=True, fit=False, layer=L_SHAPE, tags={"icon"})
    bar = "rounded=1;absoluteArcSize=1;arcSize=2;html=1;fillColor=#FFFFFF;strokeColor=none;"
    P.vertex(local + "_tray", "", bar, x + 11, y + 29, 18, 2.5, layer=L_SHAPE, tags={"icon"})


def card(P, local, x, y, w, h, title, body="", icon=None, kind="card", title_size=14,
         spacing_right=None, tags=()):
    if kind == "compact":
        style = COMPACT
    elif kind == "small":
        style = CARD.replace("spacingLeft=62;", "spacingLeft=52;").replace("spacingTop=12;",
                                                                           "spacingTop=8;")
    else:
        style = CARD
    if spacing_right is not None:
        style = style.replace("spacingRight=10;", f"spacingRight={spacing_right};") \
                     .replace("spacingRight=6;", f"spacingRight={spacing_right};")
    label = T(title, title_size) + (f"<br>{body}" if body else "")
    P.vertex(local, label, style, x, y, w, h, layer=L_CARD, tags={"card", *tags}, fit=True)
    if icon:
        if kind == "compact":
            ix, iy, s = x + (w - 40) / 2, y + 10, 40
        elif kind == "small":
            ix, iy, s = x + 12, y + 12, 32
        else:
            ix, iy, s = x + 12, y + 14, 40
        if icon == "browser":
            browser_glyph(P, local + "_ic", ix, iy)
        elif icon == "tray":
            tray_glyph(P, local + "_ic", ix, iy)
        else:
            aws_icon(P, local + "_ic", icon, ix, iy, s)


def badge(P, local, label, x, y, color=BLUE):
    st = BADGE.replace("fillColor=#2563EB;", f"fillColor={color};")
    flow = {BLUE: "blue", ORANGE: "orange"}.get(color, "heavy")
    return P.vertex(local, label, st, x, y, 22, 22, layer=L_BADGE, tags={"badge", flow})


def chip(P, local, label, x, y, w=34, h=20, color=VIOLET, size=11):
    st = CHIP.replace("fillColor=#7C3AED;", f"fillColor={color};").replace("fontSize=11;",
                                                                         f"fontSize={size};")
    st += "spacing=0;"
    return P.vertex(local, label, st, x, y, w, h, layer=L_BADGE, tags={"chip"})


def flow_style(color):
    return FLOW + f"strokeColor={color};"


def pin(spec, box, axis, coord):
    """Exact port fraction for a pixel coordinate; asserts it rounds to the spec's 3 decimals."""
    x, y, w, h = box
    v = (coord - x) / w if axis == "x" else (coord - y) / h
    assert abs(round(v, 3) - spec) < 1e-9, (spec, v)
    return v


def rect(P, local, x, y, w, h, fill, stroke="none", arc=None, layer=L_SHAPE, extra="", tags=()):
    st = "html=1;whiteSpace=wrap;" + f"fillColor={fill};strokeColor={stroke};"
    if arc is not None:
        st = f"rounded=1;absoluteArcSize=1;arcSize={arc};" + st
    else:
        st = "rounded=0;" + st
    return P.vertex(local, "", st + extra, x, y, w, h, layer=layer, tags=tags)


def bullets(items, gap=6, indent=11, sub=False):
    out = []
    for i, it in enumerate(items):
        mb = gap if i < len(items) - 1 else 0
        out.append(f'<div style="padding-left:{indent}px;text-indent:-{indent}px;'
                   f'margin-bottom:{mb}px">•&nbsp;&nbsp;{it}</div>')
    return "".join(out)


# ================================================================== PAGE 1
def page1():
    P = Page("p1-", "1 · Architecture", "page-architecture", 1800, 1270)  # 960 -> 1140 heavy row, -> 1270 cost guard

    # ---- zones (behind everything)
    zone(P, "z_browser", "CUSTOMER'S BROWSER", 20, 100, 250, 1120, "#F8FAFC", "#CBD5E1", "#334155")
    zone(P, "z_erp", "EXISTING ERP — infra unchanged", 290, 100, 270, 1120, "#FAF8F5", "#D6D3D1",
         "#57534E", dashed=True)
    zone(P, "z_pdf", "PDF SERVICE — new, serverless (AWS Mumbai)", 580, 100, 740, 1120, "#F0FDFA",
         "#5EEAD4", "#115E59")

    # ---- containers
    rg = (1045, 145, 265, 572)  # h 392 -> 572: heavy renderer row added (+180)
    P.vertex("r_group", "Same container image<br>HTML templates baked in (versioned)<br>Chromium launched once, then reused<br>"
             "Big tables → 200-row chunks, then merged",
             "rounded=1;absoluteArcSize=1;arcSize=14;html=1;whiteSpace=wrap;fillColor=none;dashed=1;"
             "dashPattern=4 4;strokeColor=#94A3B8;verticalAlign=bottom;align=center;spacingBottom=6;"
             "fontFamily=Helvetica;fontSize=11;fontColor=#475569;", *rg, layer=L_CONTAINER,
             tags={"container"}, fit=True)
    P.vertex("storage", "STORAGE",
             "rounded=1;absoluteArcSize=1;arcSize=14;html=1;whiteSpace=wrap;fillColor=#F8FAFC;"
             "strokeColor=#CBD5E1;verticalAlign=top;align=left;spacingLeft=14;spacingTop=8;"
             "fontFamily=Helvetica;fontSize=11;fontStyle=1;fontColor=#64748B;",
             605, 970, 700, 190, layer=L_CONTAINER, tags={"container"})

    # ---- browser zone
    card(P, "web", 40, 160, 210, 100, "ERP web pages",
         "Download PDF (1 doc)<br>Generate PDFs<br>(up to 100)", icon="browser", title_size=13,
         spacing_right=6)
    card(P, "tray", 40, 420, 210, 180, "Download Tray (new)",
         "Toast for 1 file;<br>Drive-style tray for many<br>live \"23 / 50\" + per-file<br>"
         "status · retry failed<br>ZIP built in the browser", icon="tray", title_size=13, spacing_right=6)
    rect(P, "tray_track", 60, 578, 130, 6, HAIR, arc=6)
    rect(P, "tray_fill", 60, 578, round(130 * 0.46), 6, ORANGE, arc=6, tags={"orange"})
    P.text("tray_count", "23 / 50", 196, 569, 48, 18, size=10.5, color=STRONG, valign="middle",
           bold=True)

    # ---- existing ERP zone
    card(P, "django", 310, 160, 230, 130, "Django monolith",
         f"EC2 r6i.large (unchanged). New <span style=\"{MONO}\">pdf_client</span> module freezes "
         "the data and hands off in ~100 ms; it never waits for a render.", icon="ec2")
    card(P, "pg", 310, 340, 110, 110, "PostgreSQL (RDS)", "source of truth", icon="rds",
         kind="compact", title_size=13)
    card(P, "redis", 430, 340, 110, 110, "Redis", "cache only · untouched", icon="elasticache",
         kind="compact", title_size=13)
    P.vertex("note", "<b style=\"font-size:13px\">Why Django never waits</b><br>"
             "At 1,000 PDFs/min, waiting 2.5 s per render would pin ~42 workers. This 2-vCPU box "
             "runs ~5. So Django hands off, and the browser waits on the PDF service instead.",
             NOTE, 310, 540, 230, 150, layer=L_CARD, tags={"card", "note"}, fit=True)

    # ---- PDF service zone
    card(P, "api", 605, 160, 175, 480, "PDF API", "API Gateway + small Lambda", icon="api_gateway")
    eps = "<br>".join(["POST /docs", "POST /batches", "GET /jobs/:id/wait", "POST /retry",
                       "GET /manifest", "POST /verify", "POST /docs/:id/changed"])
    api_txt = (f'<div style="{MONO};font-size:11px;color:#334155;margin-bottom:12px">{eps}</div>'
               + bullets(["validates JSON", "long-poll ≤ 25 s; checks the status every 100 ms",
                          "cache key = doc + payload hash + template version; same key → reuses the PDF",
                          "Django calls are signed; the browser uses a 15-min job token",
                          "per customer: ≤ 300 single PDFs/min, ≤ 3 batches at once",
                          "verify: receives only a hash + doc ref, never the PDF"], gap=6,
                         indent=10))
    P.text("api_eps", api_txt, 617, 228, 155, 404, size=12, color=BODY)  # h 340 -> 404: more bullets

    card(P, "r_int", 1060, 165, 240, 120, "⚡ Interactive renderer",
         "Lambda<br>up to 80 in parallel (reserved)<br>kept warm: 2 from 09–21 IST Mon–Sat, "
         "1 at all other hours<br>no queue",
         icon="lambda")
    card(P, "r_heavy", 1060, 345, 240, 120, "🧱 Heavy renderer",
         "Lambda<br>4 GB · 120 s timeout<br>pulls from the heavy queue<br>max 20 in parallel", icon="lambda")
    card(P, "r_batch", 1060, 525, 240, 120, "📦 Batch renderer",
         "Lambda<br>pulls from the queue<br>max 70 in parallel (≈ 1,400 PDFs/min), so bulk can never "
         "starve single",
         icon="lambda")
    card(P, "sqs_heavy", 820, 350, 190, 110, "SQS heavy queue",
         "docs of 450+ rows<br>(single or bulk)<br>+ crashed docs<br>3 tries, then DLQ",
         icon="sqs", title_size=13)
    card(P, "sqs", 820, 530, 190, 110, "SQS queue",
         "bulk<br>1 message per PDF<br>(a pointer, not<br>the data)", icon="sqs")
    card(P, "dlq", 820, 670, 190, 56, "Dead-letter queue", "after 3 failed tries", icon="sqs",
         kind="small", title_size=13)
    card(P, "cw", 820, 750, 190, 80, "CloudWatch alarms",  # h 70 -> 80 so 3 body lines fit
         "DLQ &gt; 0<br>queue age &gt; 60 s<br>crash rate · p95", icon="cloudwatch_2", kind="small",
         title_size=13, spacing_right=6)
    # Change 26 (added on request): a stuck bug at full tilt costs ≈ ₹62,600 a day. The guard
    # pauses bulk + heavy after 15 min; Budgets alert at $55 / $87 / $109 (the ₹12,500 ceiling).
    card(P, "guard", 820, 852, 200, 104, "Spend kill-switch",
         "pauses bulk + heavy<br>after 15 min at ≥ 90%<br>Budgets $55/$87/$109<br>+ anomaly alerts", icon="lambda", kind="small", title_size=13, spacing_right=6)
    # Change 22 (added on request): DynamoDB rows can be overwritten, so they are only an index.
    # Each night a job chains the day's hashes with yesterday's digest, locks it in the archive
    # and emails it to compliance; faking a PDF would mean rewriting a locked file.
    P.vertex("digest", T("Daily digest", 13) + "<br>Lambda · 00:30 IST<br>chains the day's hashes"
             "<br>→ locked in the archive<br>→ emailed to compliance",
             CARD.replace("spacingLeft=62;", "spacingLeft=10;").replace("spacingTop=12;", "spacingTop=7;")
             .replace("spacingRight=10;", "spacingRight=6;"), 1150, 830, 160, 100, layer=L_CARD,
             tags={"card"}, fit=True)
    card(P, "ddb", 625, 1002, 220, 140, "Jobs &amp; progress",  # w 230 -> 220: two S3 buckets now
         "DynamoDB · on-demand<br>per-file status<br>batch counters<br>"
         "render cache<br>(same version → reuse)<br>SHA-256 index", icon="dynamodb")
    # Change 20 (added on request): snapshots and PDFs in separate buckets. Only the PDFs need
    # the 8-year lock; snapshots are working data, so they get no lock and a 30-day expiry.
    card(P, "s3_work", 865, 1002, 190, 140, "S3 work bucket",
         f"<span style=\"{MONO}\">snapshots/</span><br>T0 input JSON<br>no lock<br>30-day expiry",
         icon="s3")
    card(P, "s3", 1075, 1002, 210, 140, "PDF archive (S3)",
         f"<span style=\"{MONO}\">pdfs/</span> — every PDF<br>+ its SHA-256<br>"
         "Object Lock (WORM)<br>for 8 years<br>→ Glacier Instant Retrieval after 30 days (small files too)", icon="s3")

    # ---- title, subtitle, legend
    P.text("title", "PDF Generation Service — Architecture", 30, 20, 1200, 36, size=26, color=INK,
           bold=True, valign="middle")
    P.text("subtitle", "Single PDF: download starts in ~3 s · Bulk: up to 100 PDFs with live "
           "per-file progress · Serverless on AWS Mumbai · ≈ ₹5,270/month incl. GST, of a ₹12,500 budget",
           30, 58, 1250, 22, size=13, color=MUTED, valign="middle")
    P.vertex("legend", "", "rounded=1;absoluteArcSize=1;arcSize=14;html=1;whiteSpace=wrap;"
             "fillColor=#FFFFFF;strokeColor=#E2E8F0;", 1340, 10, 440, 80, layer=L_CARD,
             tags={"legend"})
    lg = lambda local, txt, x, y, w: P.text(local, txt, x, y - 9, w, 18, size=11, color=BODY,
                                            valign="middle")
    P.edge("lg_blue", flow_style(BLUE), sp=(1356, 28), tp=(1392, 28), tags={"blue"})
    lg("lg_blue_t", "Single PDF · steps 1–6", 1400, 28, 150)
    P.edge("lg_orange", flow_style(ORANGE), sp=(1560, 28), tp=(1596, 28), tags={"orange"})
    lg("lg_orange_t", "Bulk · steps A–G", 1604, 28, 160)
    P.edge("lg_heavy", flow_style(SLATE), sp=(1356, 50), tp=(1392, 50))
    lg("lg_heavy_t", "Large docs (450+ rows) · steps L1–L2", 1400, 50, 260)
    P.edge("lg_status", STATUS, sp=(1356, 72), tp=(1392, 72))
    lg("lg_status_t", "status / reads", 1400, 72, 92)
    P.edge("lg_fail", STATUS.replace("strokeColor=#64748B;", f"strokeColor={RED};"),
           sp=(1500, 72), tp=(1536, 72))
    lg("lg_fail_t", "failure", 1544, 72, 50)
    chip(P, "lg_chip", "C1", 1606, 62)
    lg("lg_chip_t", "constraint → page 2", 1646, 72, 128)

    # ---- z_pdf header extras
    chip(P, "c6", "C6", 925, 111)
    P.text("cost", "≈ ₹5,270 / month", 966, 110, 170, 22, size=12, color=TEAL_INK, bold=True,
           valign="middle")

    # ---- lines (ports pinned; fractions carried at full precision so lines are pixel-straight)
    g = P.geo
    web, dj, api, rint, rbat = g("web"), g("django"), g("api"), g("r_int"), g("r_batch")
    sqs, dlq, cw, s3, tray, pg = g("sqs"), g("dlq"), g("cw"), g("s3"), g("tray"), g("pg")
    stor = g("storage")
    B, O = flow_style(BLUE), flow_style(ORANGE)
    P.edge("e1a", B, "web", "django", (1, 0.38, 0, pin(0.292, dj, "y", 198)), tags={"blue"})
    P.edge("e1b", O, "web", "django", (1, 0.62, 0, pin(0.477, dj, "y", 222)), tags={"orange"})
    P.edge("e2a", B, "django", "api", (1, pin(0.292, dj, "y", 198), 0, (198 - api[1]) / api[3]),
           tags={"blue"})
    P.edge("e2b", O, "django", "api", (1, pin(0.477, dj, "y", 222), 0, (222 - api[1]) / api[3]),
           tags={"orange"})
    P.edge("e3", B, "api", "r_int", (1, (225 - api[1]) / api[3], 0, 0.5), tags={"blue"})
    P.edge("e4", O, "api", "sqs", (1, (585 - api[1]) / api[3], 0, 0.5), tags={"orange"})
    # Heavy lane (added on request): the API sends docs of 450+ rows, single or bulk, to the
    # heavy queue; the heavy renderer pulls from it. Its PDFs reach S3 / DynamoDB through the
    # renderer group's existing e7 / e13 lines, since it sits inside the same group.
    HV = flow_style(SLATE)
    P.edge("e16", HV, "api", "sqs_heavy", (1, (405 - api[1]) / api[3], 0, 0.5))
    P.edge("e17", HV, "sqs_heavy", "r_heavy", (1, 0.5, 0, 0.5))
    # Single-PDF failure path (added on request): async invoke with 0 retries and a 60 s max
    # event age; the on-failure destination is the heavy queue (retry on 4 GB, then DLQ).
    ri, sh = g("r_int"), g("sqs_heavy")
    P.edge("e18", STATUS.replace("strokeColor=#64748B;", f"strokeColor={RED};"), "r_int",
           "sqs_heavy", (0, (265 - ri[1]) / ri[3], (990 - sh[0]) / sh[2], 0),
           points=[(990, 265)])
    # Bulk crash (added on request, change 9): an OOM kills the whole Lambda, so there is no
    # in-place retry. On its 2nd delivery the batch renderer forwards the doc to the heavy queue.
    # Change 12 (added on request): Django PUTs the T0 snapshot straight to S3, so the batch
    # POST stays small (API Gateway caps a request at 10 MB, Lambda's input at 6 MB). Runs down
    # the gutter between the ERP and PDF zones and under DynamoDB into S3's bottom edge; it
    # hops over the tray's status line (e9) with a line jump.
    s3b = g("s3_work")
    P.edge("e20", O + "jumpStyle=arc;jumpSize=10;", "django", "s3_work",
           (1, (275 - dj[1]) / dj[3], (895 - s3b[0]) / s3b[2], 1),
           points=[(570, 275), (570, 1151), (895, 1151)], tags={"orange"})
    rb = g("r_batch")
    P.edge("e19", STATUS.replace("strokeColor=#64748B;", f"strokeColor={RED};"), "r_batch",
           "sqs_heavy", (0, (545 - rb[1]) / rb[3], 1, (440 - sh[1]) / sh[3]),
           points=[(1030, 545), (1030, 440)])
    P.edge("e5", O, "sqs", "r_batch", (1, 0.5, 0, 0.5), tags={"orange"})
    P.edge("e6", STATUS.replace("strokeColor=#64748B;", f"strokeColor={RED};"), "sqs", "dlq",
           (0.5, 1, 0.5, 0))
    P.edge("e7a", B, "r_group", "s3", (pin(0.208, rg, "x", 1100), 1, (1100 - s3[0]) / s3[2], 0),
           tags={"blue"})
    P.edge("e7b", O, "r_group", "s3", (pin(0.358, rg, "x", 1140), 1, (1140 - s3[0]) / s3[2], 0),
           tags={"orange"})
    P.edge("e8", STATUS, "api", "storage", (pin(0.486, api, "x", 690), 1,
                                            pin(0.121, stor, "x", 690), 0))
    P.edge("e9", STATUS, "tray", "api", (1, pin(0.333, tray, "y", 480), 0,
                                         (480 - api[1]) / api[3]))
    # Downloads. Tray entry points swapped vs. the brief (blue enters at x=165, orange at x=125)
    # so the two U-shaped routes nest instead of crossing; lanes 24 px apart (872 / 896).
    P.edge("e10a", B, "s3", "tray", ((1090 - s3[0]) / s3[2], 1, pin(0.595, tray, "x", 165), 1),
           points=[(1090, 1182), (165, 1182)], tags={"blue"})
    P.edge("e10b", O, "s3", "tray", ((1120 - s3[0]) / s3[2], 1, pin(0.405, tray, "x", 125), 1),
           points=[(1120, 1206), (125, 1206)], tags={"orange"})
    P.edge("e11", STATUS, "django", "pg", (pin(0.239, dj, "x", 365), 1, 0.5, 0))
    P.edge("e12", "edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;strokeWidth=1;dashed=1;"
           "dashPattern=1 3;strokeColor=#94A3B8;endArrow=open;endFill=0;endSize=6;",
           "dlq", "cw", (0.5, 1, 0.5, 0))
    P.edge("e21", "edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;strokeWidth=1;dashed=1;"
           "dashPattern=1 3;strokeColor=#94A3B8;endArrow=open;endFill=0;endSize=6;",
           "cw", "guard", (0.5, 1, (915 - 820) / 200, 0))
    P.edge("e22", "edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;strokeWidth=1;dashed=1;"
           "dashPattern=1 3;strokeColor=#94A3B8;endArrow=open;endFill=0;endSize=6;",
           "digest", "s3", ((1230 - 1150) / 160, 1, (1230 - 1075) / 210, 0))
    # Renderers -> DynamoDB (status, render cache, SHA ledger). Added on request: the brief's
    # e7 lines end at S3 only. Leaves r_group's left edge at y=500, drops at x=1030 (right of
    # the CloudWatch card), runs left in the storage header band at y=676, enters ddb's top.
    ddb = g("ddb")
    P.edge("e13", STATUS, "r_group", "ddb", (0, (680 - rg[1]) / rg[3], (805 - ddb[0]) / ddb[2], 0),
           points=[(1030, 680), (1030, 986), (805, 986)])
    # DLQ consumer (added on request): marks a file Failed after 3 strikes, since a crashed
    # renderer can't write its own status. Sits under the PDF API, right of the e8 line.
    mf = (700, 750, 112, 76)
    P.vertex("markfail", T("Mark failed", 13) + "<br>Lambda on DLQ<br>status → Failed<br>counts as done",
             CARD.replace("spacingLeft=62;", "spacingLeft=10;").replace("spacingTop=12;", "spacingTop=7;")
             .replace("spacingRight=10;", "spacingRight=6;"), *mf, layer=L_CARD, tags={"card"}, fit=True)
    dq = g("dlq")
    P.edge("e14", STATUS.replace("strokeColor=#64748B;", f"strokeColor={RED};"), "dlq", "markfail",
           (0, 0.5, (800 - mf[0]) / mf[2], 0), points=[(800, dq[1] + dq[3] / 2)])
    P.edge("e15", STATUS, "markfail", "ddb", ((740 - mf[0]) / mf[2], 1, (740 - ddb[0]) / ddb[2], 0))

    # ---- line labels
    def ll(local, txt, x, y, w, h, color=BODY):
        P.text(local, txt, x, y, w, h, size=11, color=color, italic=True, valign="middle",
               tags={"linelabel"})
    ll("l_e3", "direct invoke · no queue", 820, 203, 200, 18)
    ll("l_e6", "after 3 tries", 922, 646, 90, 18, color=RED)
    ll("l_e18", "crash or timeout<br>→ retry on 4 GB", 870, 290, 114, 34, color=RED)
    ll("l_e19", "crash → retry<br>on 4 GB", 940, 474, 84, 34, color=RED)
    P.text("l_e20", "PUT T0 snapshot<br>to work bucket", 452, 742, 112, 34, size=11, color=BODY,
           italic=True, align="right", valign="middle", tags={"linelabel"})
    ll("l_e7", "save PDF + SHA-256<br>update status", 1175, 760, 130, 36)
    ll("l_e8", "jobs ·<br>snapshots ·<br>signed URLs", 606, 656, 80, 46)
    ll("l_e9", "status: long-poll / every 2 s", 300, 458, 200, 18)
    ll("l_e10", "PDF downloads · 15-min signed URLs", 300, 1156, 250, 18)
    ll("l_e11", "1 txn · never from cache", 372, 303, 160, 18)
    ll("l_e13", "update<br>DynamoDB", 1036, 726, 62, 36)

    # ---- step badges on the diagram
    for lab, x, y in [("1", 269, 173), ("2", 561, 173), ("3", 792, 200), ("4", 1072, 768),
                      ("5", 508, 455), ("6", 172, 720)]:
        badge(P, "b" + lab, lab, x, y, BLUE)
    for lab, x, y in [("A", 269, 227), ("B", 561, 227), ("C", 789, 560), ("D", 1021, 560),
                      ("E", 1147, 768), ("F", 534, 455), ("G", 98, 720)]:
        badge(P, "b" + lab, lab, x, y, ORANGE)
    for lab, x, y in [("L1", 789, 380), ("L2", 1021, 380)]:
        badge(P, "b" + lab, lab, x, y, SLATE)

    # ---- constraint chips
    for lab, x, y in [("C1", 462, 150), ("C4", 500, 150), ("C3", 208, 410), ("C2", 1266, 135),
                      ("C5", 1243, 992)]:
        chip(P, "chip_" + lab, lab, x, y)

    # ---- step panel
    P.vertex("panel", "", "rounded=1;absoluteArcSize=1;arcSize=14;html=1;whiteSpace=wrap;"
             "fillColor=#FFFFFF;strokeColor=#E2E8F0;", 1340, 100, 440, 1120, layer=L_CARD,
             tags={"panel"})
    P.text("panel_t", "How a request flows", 1360, 116, 400, 24, size=16, color=INK, bold=True,
           valign="middle")
    single = [
        ("1", "User clicks <b>Download PDF</b>."),
        ("2", "Django reads the invoice in one DB transaction (not from cache) and POSTs the JSON "
              "to the PDF API. It gets a job id back in ~100 ms. Django never waits."),
        ("3", "Same doc, payload hash and template already rendered? Reuse it (instant). "
              "<b>450 rows or more?</b> It goes to the heavy renderer instead (steps L1–L2). "
              "Otherwise, invoke the interactive renderer directly, with no queue."),
        ("4", "The render takes ≈ 2–3 s on a warm Chromium. The PDF and its SHA-256 are saved "
              "to S3 (WORM), then DynamoDB is updated. Crash or timeout → heavy queue, retried "
              "on 4 GB; 3 strikes → Failed."),
        ("5", "The browser long-polls <b>GET /jobs/:id/wait</b>; checked every 100 ms, it "
              "returns a 15-min signed URL once ready."),
        ("6", "The native download starts about 3 s after the click. A file of 450+ rows takes "
              "longer (1,000 rows ≈ 10–15 s). Re-downloads are instant."),
    ]
    bulk = [
        ("A", "User selects up to 100 documents and clicks <b>Generate PDFs</b>."),
        ("B", "Django freezes them in <b>one DB snapshot at T0</b>, PUTs it to S3 (gzipped) and "
              "POSTs only the batch metadata."),
        ("C", "The PDF API checks the snapshot is in S3 and queues one message per PDF. The message "
              "is a pointer, not the data."),
        ("D", "Batch renderers take up to 70 at a time (≈ 1,400 PDFs/min) and render only from "
              "the frozen snapshot."),
        ("E", "Each PDF is saved with its SHA-256; its status flips at once. Crash → heavy queue "
              "(4 GB, smaller chunks); 3 strikes → Failed."),
        ("F", "The tray polls every 2 s: \"23 of 50 ready\", plus each file's status."),
        ("G", "When done: <b>Retry failed</b>, or <b>Download ZIP</b>. The ZIP is built in the "
              "browser from individual files, so a dropped connection costs one file, not the "
              "batch."),
    ]

    def rows(steps, y, color, prefix):
        for lab, txt in steps:
            h, n, _, _ = layout(txt, 370 - 4, 12, safety=1.0)
            th = n * 14.4 + 4
            badge(P, f"{prefix}{lab}", lab, 1360, y, color)
            P.text(f"{prefix}{lab}_t", txt, 1392, y - 2, 370, th, size=12, color=STRONG,
                   safety=1.0)
            y += max(26, th) + 12
        return y

    P.text("sec_single", "⚡ SINGLE PDF — download starts in ~3 s (target &lt; 5 s)", 1360, 150,
           400, 20, size=12.5, color=BLUE, bold=True, valign="middle", tags={"blue"})
    P.text("sec_single_note", "Files of 450+ rows take longer: ≈ 2–3 s per 200 rows "
           "(steps L1–L2).", 1360, 170, 400, 18, size=11, color=MUTED, italic=True,
           valign="middle")
    y = rows(single, 198, BLUE, "s_")
    y_bulk = max(480, y + 6)
    P.text("sec_bulk", "📦 BULK — up to 100 PDFs, live progress", 1360, y_bulk, 400, 20,
           size=12.5, color=ORANGE, bold=True, valign="middle", tags={"orange"})
    y_end = rows(bulk, y_bulk + 32, ORANGE, "s_")
    heavy = [
        ("L1", "The PDF API checks the row count first. A document with <b>450 rows or more</b>, single "
               "or bulk, goes to the heavy queue instead of the normal path."),
        ("L2", "The heavy renderer (4 GB, up to 20 at a time) renders it in 200-row chunks, "
               "merges them, and saves it like any other PDF. Crash → retry with smaller "
               "chunks; 3 strikes → Failed."),
    ]
    y_heavy = y_end + 6
    P.text("sec_heavy", "🧱 LARGE DOCUMENTS — 450+ rows, single or bulk", 1360, y_heavy, 400,
           20, size=12.5, color=SLATE, bold=True, valign="middle")
    y_end = rows(heavy, y_heavy + 32, SLATE, "s_")
    assert y_end <= 1182, ("step panel overflows", y_end)
    P.text("panel_foot", "C1–C6 = scenario constraints → page 2 · Tray UX → page 3 · "
           "External services: AWS managed only", 1360, 1180, 400, 30, size=11, color=MUTED)

    # ---- footer
    P.text("footer", "Security: S3 private + encrypted · signed URLs expire in 15 min · Django → "
           "API calls are signed · browser gets a 15-min, job-scoped token · Chromium runs with "
           "JavaScript off and no network access", 20, 1232, 1760, 22, size=11, color=MUTED,
           align="center", valign="middle")
    return P


# ================================================================== PAGE 2
P2_CARD = ("rounded=1;absoluteArcSize=1;arcSize=14;html=1;whiteSpace=wrap;fillColor=#FFFFFF;"
           "strokeColor=#E2E8F0;shadow=1;")
VPANEL = ("rounded=1;absoluteArcSize=1;arcSize=10;html=1;whiteSpace=wrap;fillColor=#F8FAFC;"
          "strokeColor=#E2E8F0;")
ARROW = ("edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;strokeWidth=1.5;strokeColor=#64748B;"
         "endArrow=block;endFill=1;endSize=5;")


def box_style(fill="#FFFFFF", stroke=CARD_STROKE, size=11, color=STRONG, bold=False, arc=6,
              shape="", extra=""):
    return (f"{shape}rounded=1;absoluteArcSize=1;arcSize={arc};html=1;whiteSpace=wrap;"
            f"fillColor={fill};strokeColor={stroke};fontFamily=Helvetica;fontSize={size};"
            f"fontColor={color};fontStyle={1 if bold else 0};align=center;verticalAlign=middle;"
            f"spacing=2;{extra}")


def vis_c1(P, k, px, py):
    P.text(k + "l1", "Django time per PDF — hand-off", px + 8, py + 10, 134, 30, size=11,
           color=BODY, align="right", valign="middle")
    rect(P, k + "b1", px + 152, py + 16, 7, 18, BODY, arc=3)
    P.text(k + "v1", "0.1 s", px + 165, py + 15, 60, 20, size=11, color=STRONG, bold=True,
           valign="middle")
    P.text(k + "l2", "if Django waited", px + 8, py + 48, 134, 22, size=11, color=BODY,
           align="right", valign="middle")
    P.vertex(k + "b2", "2.5–3 s", box_style("#FFFFFF", RED, 11, RED, True, 3,
                                            extra="align=right;spacingRight=8;strokeWidth=1.5;"),
             px + 152, py + 50, 210, 18, tags={"shape"}, fit=True)
    P.text(k + "cap", "~30× less time holding a worker", px + 8, py + 82, 372, 20, size=11.5,
           color=STRONG, bold=True, align="center", valign="middle")


def vis_c2(P, k, px, py):
    P.vertex(k + "po", "PO ·<br>512<br>rows", box_style(stroke=FAINT, bold=True), px + 16, py + 10,
             64, 74, fit=True)
    ys = [py + 10, py + 36, py + 62]
    for i, (lab, yy) in enumerate(zip(["rows 1–200", "201–400", "401–512"], ys)):
        P.vertex(k + f"ch{i}", lab, box_style(), px + 120, yy, 96, 22, fit=True)
    P.vertex(k + "doc", "1 PDF<br>Page 1 of 21",
             box_style(stroke=FAINT, shape="shape=note;size=12;", extra="spacingTop=6;"),
             px + 256, py + 10, 100, 74, fit=True)
    P.edge(k + "a1", ARROW, k + "po", k + "ch1", (1, 0.5, 0, 0.5))
    P.edge(k + "a2", ARROW, k + "ch1", k + "doc", (1, 0.5, 0, 0.5))
    P.text(k + "cap", "memory per step stays flat", px + 8, py + 90, 372, 18, size=10.5,
           color=MUTED, italic=True, align="center", valign="middle")


def vis_c3(P, k, px, py):
    states = ["ok"] * 15 + ["retry"] + ["wait"] * 4
    for i, s in enumerate(states):
        r, c = divmod(i, 5)
        x, y = px + 16 + c * 20, py + 10 + r * 20
        fill, glyph = {"ok": (GREEN, "✓"), "retry": (AMBER, "↻"), "wait": (CARD_STROKE, "")}[s]
        P.vertex(k + f"f{i}", glyph, box_style(fill, "none", 10.5, "#FFFFFF", True, 4,
                                               extra="spacing=0;"), x, y, 16, 16)
    P.vertex(k + "grid", "", "html=1;fillColor=none;strokeColor=none;", px + 16, py + 10, 96, 76)
    P.vertex(k + "zip", "ZIP", box_style(BODY, "none", 12, "#FFFFFF", True, 6), px + 152, py + 22,
             48, 52)
    P.edge(k + "a1", ARROW, k + "grid", k + "zip", (1, 0.5, 0, 0.5))
    P.text(k + "zl", "<b>ZIP</b> · built in the browser", px + 210, py + 36, 170, 24, size=11.5,
           color=STRONG, valign="middle")
    P.text(k + "cap", "a drop costs 1 file (≤ 1 MB), not the whole ZIP", px + 8, py + 90, 372,
           18, size=11, color=MUTED, italic=True, align="center", valign="middle")


def vis_c4(P, k, px, py):
    rect(P, k + "line", px + 60, py + 21, 268, 2, CARD_STROKE)
    cols = [(px + 4, VIOLET, "<b>T0</b> · click → all docs frozen in one snapshot"),
            (px + 133, AMBER, "<b>T0 + 1 min</b> · invoice #87 edited"
                              "<br><i style=\"color:#D97706\">not in this batch → flagged</i>"),
            (px + 262, GREEN, "<b>T0 + 3 min</b> · PDF #87 rendered from the T0 snapshot")]
    for i, (x, col, txt) in enumerate(cols):
        P.vertex(k + f"d{i}", "", f"ellipse;html=1;aspect=fixed;fillColor={col};"
                 "strokeColor=#FFFFFF;strokeWidth=2;", x + 54, py + 14, 16, 16)
        P.text(k + f"t{i}", txt, x, py + 36, 124, 72, size=11, color=STRONG, align="center")


def vis_c5(P, k, px, py):
    P.vertex(k + "pdf", "PDF bytes", box_style(stroke=FAINT, shape="shape=note;size=10;"),
             px + 14, py + 12, 74, 44, fit=True)
    P.vertex(k + "hash", "SHA-256 a3f9…",
             box_style("#FFFFFF", BODY, 11, STRONG, True, 28, extra="fontFamily=Courier New;"),
             px + 114, py + 20, 120, 28, fit=True)
    P.vertex(k + "lock", "🔒 S3 Object Lock<br>8 yrs", box_style("#FFFFFF", BODY, 11, STRONG, True),
             px + 260, py + 12, 116, 44, fit=True)
    P.edge(k + "a1", ARROW, k + "pdf", k + "hash", (1, 0.5, 0, 0.5))
    P.edge(k + "a2", ARROW, k + "hash", k + "lock", (1, 0.5, 0, 0.5))
    P.text(k + "ver", "<b>Verify:</b> re-hash → <b style=\"color:#16A34A\">✓ matches original</b>"
           " / <b style=\"color:#DC2626\">✕ modified</b>", px + 8, py + 70, 372, 30, size=11.5,
           color=STRONG, align="center", valign="middle")


def vis_c6(P, k, px, py):
    x0, w = px + 16, 356
    fill_w = round(w * 0.42)
    P.text(k + "used", "≈ ₹5,270 (~$46)*", x0, py + 30, 180, 20, size=12, color=TEAL_INK,
           bold=True, valign="middle")
    P.text(k + "bud", "₹12,500 budget", x0 + w - 180, py + 30, 180, 20, size=12, color=BODY,
           align="right", valign="middle")
    rect(P, k + "fill", x0, py + 54, fill_w, 26, TEAL_STROKE, arc=6)
    P.vertex(k + "pct", "42 %", "text;html=1;align=center;verticalAlign=middle;fontFamily=Helvetica;"
             f"fontSize=11;fontStyle=1;fontColor={TEAL_INK};", x0, py + 54, fill_w, 26)
    rect(P, k + "bar", x0, py + 54, w, 26, "none", FAINT, arc=6, extra="strokeWidth=1.5;")


def vis_math(P, k, px, py):
    tiles = [("42", "renders in flight<br>at peak<br>(16.7/s × 2.5 s)"),
             ("80 + 70", "parallel caps:<br>single + bulk"),
             ("~400×", "peak ÷<br>average load")]
    for i, (num, cap) in enumerate(tiles):
        x = px + 10 + i * 125
        P.vertex(k + f"t{i}", "", box_style("#FFFFFF", HAIR, arc=8), x, py + 8, 117, 96)
        P.text(k + f"n{i}", num, x, py + 12, 117, 36, size=26, color=INK, bold=True,
               align="center", valign="middle")
        P.text(k + f"c{i}", cap, x + 6, py + 50, 105, 48, size=11, color=BODY, align="center")


def table_html(rows, widths, size=11.5, header=True, stripe=True, total_last=False, align2="left"):
    out = [f'<table style="width:100%;border-collapse:collapse;font-size:{size}px;'
           f'color:#334155;line-height:1.2">']
    for i, row in enumerate(rows):
        is_head = header and i == 0
        is_total = total_last and i == len(rows) - 1
        bg = "#F8FAFC" if (stripe and not is_head and i % 2 == 1) else "#FFFFFF"
        bt = "border-top:1px solid #CBD5E1;" if is_total else ""
        bb = "border-bottom:1px solid #CBD5E1;" if is_head else ""
        cells = []
        for j, c in enumerate(row):
            al = align2 if j == len(row) - 1 else "left"
            wt = "font-weight:bold;" if (is_head or is_total) else ""
            cells.append(f'<td style="width:{widths[j]}px;padding:2px 6px;vertical-align:top;'
                         f'text-align:{al};background:{bg};{bt}{bb}{wt}">{c}</td>')
        out.append("<tr>" + "".join(cells) + "</tr>")
    out.append("</table>")
    return "".join(out)


def table_height(rows, widths, size=11.5, header=True, total_last=False):
    h = 0
    for i, row in enumerate(rows):
        bold = (header and i == 0) or (total_last and i == len(rows) - 1)
        row_h = 0
        for j, c in enumerate(row):
            th, _, _, _ = layout(c, widths[j] - 12, size, bold=bold)
            row_h = max(row_h, th)
        h += row_h + 4 + 1
    return h


C6_ROWS = [["Item", "$/month"],
           ["Rendering: Lambda, 30k × 3 s × 2 GB", "$4"],
           ["2 warm renderers 09–21 Mon–Sat, 1 at other hours", "$31"],
           ["API Gateway + API Lambda + SQS", "$2"],
           ["DynamoDB on-demand", "$1"],
           ["S3 + archive lifecycle + downloads*", "$3"],
           ["CloudWatch, ECR, Secrets", "$5"],
           ["Total ≈ ₹5,270 / month*", "$46"]]
C6_W = [300, 88]
C6_FOOT = ("*At ₹97/$ plus 18% GST (≈ ₹5,050 at ₹93/$) · first 100 GB/month of egress free · "
           "~₹0.02–0.03 per extra PDF → the budget holds ~220–360k PDFs/month")
RISK_ROWS = [["What breaks", "What happens"],
             ["Chromium tab crash / OOM",
              "Retried on 4 GB with smaller chunks; DLQ after 3; tray shows "
              "\"Failed · Retry\""],
             ["SQS delivers a message twice",
              "Deterministic S3 keys + conditional status updates → no duplicate PDFs, no double "
              "counts"],
             ["Double-click / client retry",
              "Idempotency key (doc + version + template) → the same job is returned"],
             ["Cold start on a burst",
              "2 kept warm 09–21 IST Mon–Sat, 1 at all other hours; lean image; Chromium "
              "reused across renders"],
             ["Django restarts mid-batch",
              "The batch keeps going, because the snapshot is self-contained"],
             ["Bad data / template bug", "Fail fast, no retries; error shown per file; alarm raised"],
             ["Hindi/Tamil text or ₹ shows as boxes", "Noto fonts bundled in the image"],
             ["One customer floods the queue",
              "Fair queue (group = customer); ≤ 300 PDFs/min and ≤ 3 batches per customer"],
             ["Lambda concurrency quota too low",
              "Ask AWS for ≥ 500 before launch (peak needs ≈ 300); alarm on throttles"],
             ["Renders slower than 2–3 s",
              "Benchmark + load test before launch; alarm if p95 > 4 s; fix template or 3 GB"],
             ["Chromium relaunched per PDF",
              "Launched once per sandbox, recycled every 200; alarm if reuse < 95%"]]
RISK_W = [140, 248]

P2 = [
    dict(key="c1", chip="C1", title="Don't overload the existing Django box",
         problem="Rendering in Django, or even waiting for a render, at 1,000/min would pin ~42 "
                 "workers. A 2-vCPU box runs ~5.", vis=vis_c1,
         answer=["Django only builds the JSON and hands it off (~100 ms). The browser waits on "
                 "the PDF service, not on Django.",
                 f"Changes to the monolith: one <span style=\"{MONO}\">pdf_client</span> module, "
                 "2 new endpoints + a post-save hook, 2 IAM permissions (call the API, write "
                 "snapshots to S3). "
                 "Nothing existing changes. Before launch it must pass a peak load test (1,000 "
                 "PDFs/min + 10 batches/min).",
                 "Redis stays a cache. Job state lives in DynamoDB, because an evictable cache "
                 "must never hold jobs.",
                 "Renderers never query RDS. That means no new DB connections, and no VPC or NAT "
                 "Gateway (≈ ₹3,500/month saved)."]),
    dict(key="c2", chip="C2", title="500+ line items crash Chromium",
         problem="Memory grows with table size, so big purchase orders crash mid-render.",
         vis=vis_c2,
         answer=["<b>Measure first:</b> plot memory against rows (50 → 2,000) on the real "
                 "template, and set the chunk threshold from that curve.",
                 "At or above the threshold (start at 450 rows), the doc goes to the heavy "
                 "renderer (4 GB, its own queue). It renders 200-row chunks one at a time, then "
                 "merges them and stamps \"Page x of y\" (pdf-lib).",
                 "Keep pages lean: JavaScript off, no network, print CSS with a fixed table "
                 f"layout. Use <span style=\"{MONO}\">--disable-dev-shm-usage</span>, which fixes "
                 "a classic hidden cause of crashes.",
                 "A crash kills the whole Lambda, so the doc moves to the heavy renderer (4 GB) "
                 "and retries with smaller chunks (200 → 100 → 50). After 3: DLQ, \"Failed · "
                 "Retry\"."]),
    dict(key="c3", chip="C3", title="Flaky internet breaks big ZIP downloads",
         problem="A 50-PDF ZIP is 15–50 MB, and one dropped connection used to restart it from "
                 "zero.", vis=vis_c3,
         answer=["The browser fetches each PDF (≤ 1 MB) separately, 4 at a time, and retries "
                 "each one with backoff.",
                 "Each file is checked against its SHA-256. Then the ZIP is put together locally "
                 "(client-zip, STORE mode, since PDFs don't compress further).",
                 "The tray resumes where it stopped and survives page reloads (batch id kept in "
                 "localStorage; fresh signed URLs on demand).",
                 "Ready PDFs can be downloaded one by one before the batch finishes."]),
    dict(key="c4", chip="C4", title="Bulk PDFs showed stale, mixed data",
         problem="PDF #87, rendered 3 min after the click, read the database again and saw "
                 "different data than PDF #1.", vis=vis_c4,
         answer=["Django reads all N documents in <b>one REPEATABLE READ transaction at T0</b>, "
                 "from Postgres and never from Redis.",
                 "The frozen snapshot goes to S3, and renderers read only that. A batch is one "
                 "moment in time, retries included.",
                 "Every PDF prints its data version: \"v7 · last changed 12 Dec 2026, 18:40 IST\".",
                 "Edited after T0? Django's save hook reports it (POST /docs/:id/changed), and the "
                 "tray shows \"Changed since generation → Regenerate\". Visible, never silent."]),
    dict(key="c5", chip="C5", title="Prove a PDF wasn't modified",
         problem="Compliance must be able to prove a PDF is byte-for-byte what we generated.",
         vis=vis_c5,
         answer=["On save, the SHA-256 of the final bytes (after the QR and page stamps) goes "
                 "into the S3 checksum and a DynamoDB index. A daily digest chains them, locked "
                 "in S3 and emailed to compliance.",
                 "The archive uses S3 Object Lock in Compliance mode for 8 years (GST law: 72 "
                 "months after the annual-return due date). Nobody, not even root, can edit or "
                 "delete it.",
                 "Verify page: the browser hashes the PDF and sends only the hash + doc ref (from "
                 "the QR); the invoice is never uploaded → \"Matches the original\" or "
                 "\"Modified\".",
                 "Later, for Adobe's \"unmodified\" tick, add a PAdES signature (AWS KMS key, "
                 "≈ ₹150/month). No blockchain needed."]),
    dict(key="c6", chip="C6", title="₹12,500 / month for ~30k PDFs",
         problem="Peaks of 1,000/min must fit a budget sized for ~30k PDFs a month.", vis=vis_c6,
         table="c6"),
    dict(key="math", chip="MATH", neutral=True, title="Capacity math",
         problem_raw="Little's Law: PDFs in flight = arrival rate × time per render",
         vis=vis_math,
         answer=["Bulk: 10 jobs/min × ≤ 100 = ≤ 1,000 PDFs/min. A cap of 70 in parallel gives "
                 "1,400/min at 3 s each, so the peak drains (≈ 70% busy). A lone 100-PDF batch "
                 "takes ≈ 6 s; at full peak, ≤ 1.5 min.",
                 "Memory: 42 × 400 MB ≈ 17 GB at peak, spread over isolated 2 GB Lambda "
                 "sandboxes. There is no shared box to run out of memory.",
                 "30k/month is ≈ 2–3 PDFs/min in office hours. 1,000/min all day would be ~10M "
                 "PDFs/month (~₹1.3 lakh), so peaks must be short bursts (month-end, before "
                 "GSTR-1 on the 11th).",
                 "<b>Rejected:</b> one c6i.xlarge (~$125/month) manages only ~100 PDFs/min, a "
                 "tenth of peak. ECS or EC2 autoscaling takes 60–90 s to react, which misses the "
                 "5 s target."]),
    dict(key="risk", chip="RISK", neutral=True, title="What can still break, and what happens",
         table="risk"),
]


def page2():
    P = Page("p2-", "2 · Hard parts", "page-hard-parts", 1800, 990)
    P.text("title", "How the hard parts are handled", 30, 20, 1200, 36, size=26, color=INK,
           bold=True, valign="middle")
    P.text("subtitle", "Six scenario constraints (C1–C6), the capacity math, and what can still "
           "break", 30, 58, 1250, 22, size=13, color=MUTED, valign="middle")

    # Answer heights decide the (uniform) card height.
    need = []
    for c in P2:
        if c.get("table") == "c6":
            th = table_height(C6_ROWS, C6_W, total_last=True)
            fh, _, _, _ = layout(C6_FOOT, 388 - 4, 10.5)
            c["answer_h"] = th + 6 + fh + 4
            need.append(222 + c["answer_h"] + 12)
        elif c.get("table") == "risk":
            th = table_height(RISK_ROWS, RISK_W)
            c["answer_h"] = th + 4
            need.append(52 + c["answer_h"] + 12)
        else:
            html_ = bullets(c["answer"], gap=6)
            th, _, _, _ = layout(html_, 388 - 4, 12)
            c["answer_html"], c["answer_h"] = html_, th + 4
            need.append(222 + c["answer_h"] + 12)
    H = max(410, int(-(-max(need) // 10) * 10))
    rows_y = [110, 110 + H + 20]
    P.height = max(990, rows_y[1] + H + 20)
    P.meta_card_h = H

    xs = [30, 470, 910, 1350]
    for i, c in enumerate(P2):
        cx, cy = xs[i % 4], rows_y[i // 4]
        k = c["key"] + "_"
        P.vertex(k + "card", "", P2_CARD, cx, cy, 420, H, layer=L_CARD, tags={"card"})
        if c.get("neutral"):
            chip(P, k + "chip", c["chip"], cx + 16, cy + 18, 46, 22, NEUTRAL_TAG, 11)
            tx = cx + 70
        else:
            chip(P, k + "chip", c["chip"], cx + 16, cy + 18, 36, 22, VIOLET, 11)
            tx = cx + 60
        P.text(k + "title", c["title"], tx, cy + 14, cx + 404 - tx, 30, size=15, color=INK,
               bold=True, valign="middle")
        if c.get("table") == "risk":
            P.text(k + "table", table_html(RISK_ROWS, RISK_W), cx + 16, cy + 52, 388,
                   H - 52 - 12, size=11.5, color=STRONG, extra="spacing=0;", fit=False)
            continue
        if "problem_raw" in c:
            prob = c["problem_raw"]
        else:
            prob = "<b>Problem:</b> " + c["problem"]
        P.text(k + "prob", prob, cx + 16, cy + 52, 388, 40, size=12, color=MUTED, italic=True)
        P.vertex(k + "vis", "", VPANEL, cx + 16, cy + 98, 388, 112, layer=L_CARD, tags={"panel"})
        c["vis"](P, k, cx + 16, cy + 98)
        if c.get("table") == "c6":
            th = table_height(C6_ROWS, C6_W, total_last=True)
            P.text(k + "table", table_html(C6_ROWS, C6_W, stripe=True, total_last=True,
                                           align2="right"),
                   cx + 16, cy + 222, 388, th + 2, size=11.5, color=STRONG, extra="spacing=0;",
                   fit=False)
            P.text(k + "foot", C6_FOOT, cx + 16, cy + 222 + th + 6, 388, H - 222 - th - 6 - 10,
                   size=10.5, color=MUTED)
        else:
            P.text(k + "ans", c["answer_html"], cx + 16, cy + 222, 388, H - 222 - 12, size=12,
                   color=STRONG)
    return P


# ================================================================== PAGE 3
def pdf_glyph(P, local, x, y):
    rect(P, local, x, y, 22, 22, BODY, arc=6)
    P.vertex(local + "_pg", "", "shape=note;size=4;html=1;whiteSpace=wrap;fillColor=#FFFFFF;"
             "strokeColor=#FFFFFF;", x + 6, y + 4, 10, 14)


def tray(P, k, x, y, title, prog_text, segments, rows, more, footer=None, banner=None,
         buttons=None):
    rows_y0 = 156 if banner else 110
    footer_y = rows_y0 + 40 * (len(rows) + 1)
    h = footer_y + 52
    P.vertex(k + "box", "", "rounded=1;absoluteArcSize=1;arcSize=12;html=1;whiteSpace=wrap;"
             "fillColor=#FFFFFF;strokeColor=#E2E8F0;shadow=1;", x, y, 380, h, layer=L_CARD,
             tags={"card"})
    rect(P, k + "head", x, y, 380, 48, TRAY_HEAD, arc=12)
    rect(P, k + "head_sq", x, y + 36, 380, 12, TRAY_HEAD)
    P.text(k + "head_t", title, x + 16, y, 290, 48, size=14, color="#FFFFFF", bold=True,
           valign="middle")
    P.text(k + "head_ic", "⌄&nbsp;&nbsp;✕", x + 300, y, 64, 48, size=14, color=CARD_STROKE,
           align="right", valign="middle")
    P.text(k + "prog_t", prog_text, x + 16, y + 56, 348, 22, size=12, color=STRONG,
           valign="middle")
    rect(P, k + "track", x + 16, y + 84, 348, 8, HAIR, arc=8)
    sx = x + 16
    for i, (frac, col) in enumerate(segments):
        w = round(348 * frac)
        rect(P, k + f"seg{i}", sx, y + 84, w, 8, col, arc=8)
        sx += w
    if banner:
        P.vertex(k + "banner", banner, "rounded=1;absoluteArcSize=1;arcSize=8;html=1;"
                 "whiteSpace=wrap;fillColor=#FFFBEB;strokeColor=#FDE68A;fontColor=#92400E;"
                 "fontFamily=Helvetica;fontSize=12;align=left;verticalAlign=middle;spacingLeft=10;",
                 x + 12, y + 112, 356, 36, fit=True)
    for i, (fname, status, col) in enumerate(rows):
        ry = y + rows_y0 + 40 * i
        rect(P, k + f"sep{i}", x, ry, 380, 1, "#F1F5F9")
        pdf_glyph(P, k + f"g{i}", x + 16, ry + 9)
        P.text(k + f"fn{i}", fname, x + 48, ry, 110, 40, size=12.5, color=INK, valign="middle")
        P.text(k + f"st{i}", status, x + 160, ry, 204, 40, size=12, color=col, align="right",
               valign="middle")
    ry = y + rows_y0 + 40 * len(rows)
    rect(P, k + "sep_more", x, ry, 380, 1, "#F1F5F9")
    P.text(k + "more", more, x + 16, ry, 348, 40, size=12, color=MUTED, align="center",
           valign="middle")
    fy = y + footer_y
    rect(P, k + "sep_foot", x, fy, 380, 1, HAIR)
    if footer:
        P.text(k + "foot", footer, x + 16, fy, 348, 52, size=12, color=MUTED, valign="middle")
    if buttons:
        P.vertex(k + "btn1", buttons[0], box_style("#FFFFFF", CARD_STROKE, 12, STRONG, True, 8),
                 x + 16, fy + 10, 140, 34, fit=True)
        P.vertex(k + "btn2", buttons[1], box_style(BLUE, "none", 12, "#FFFFFF", True, 8),
                 x + 166, fy + 10, 198, 34, fit=True)
    return y + h


def page3():
    P = Page("p3-", "3 · Download Tray UX", "page-tray-ux", 1800, 1000)
    P.text("title", "Download Tray — what the user sees", 30, 20, 1200, 36, size=26, color=INK,
           bold=True, valign="middle")
    P.text("subtitle", "Bulk generation never leaves the user guessing: a live count, per-file "
           "status, one-click retry and a ZIP that survives bad connections", 30, 58, 1400, 22,
           size=13, color=MUTED, valign="middle")
    DL = "⬇︎"
    retry = lambda s: f"✕ {s} · <b style=\"color:#2563EB\">Retry</b>"
    cols = [30, 470, 910, 1350]

    def caption(local, txt, x, y):
        P.text(local, txt, x, y, 380, 24, size=15, color=INK, bold=True, valign="middle")

    def explain(local, txt, x):
        P.text(local, txt, x, 620, 380, 50, size=12, color=BODY)

    # ① while generating
    x = cols[0] + 20
    caption("cap1", "① While generating", x, 112)
    tray(P, "t1_", x, 150, "Generating 50 PDFs", "23 of 50 ready · about 1 min left",
         [(0.46, ORANGE)],
         [("INV-1043.pdf", f"✓ Ready {DL}", GREEN), ("INV-1044.pdf", f"✓ Ready {DL}", GREEN),
          ("PO-0981.pdf", "⟳ Large (512 rows) · ~15 s", BLUE),
          ("INV-1045.pdf", "⟳ Rendering…", BLUE), ("INV-1046.pdf", "Queued", MUTED)],
         "+ 45 more", footer="You can keep working — this tray follows you across pages.")
    explain("ex1", "Progress counts files (23 of 50), not a vague spinner. Large documents say so "
            "up front. The tray polls every 2 s.", x)

    # ② finished, 3 failed
    x = cols[1] + 20
    caption("cap2", "② Finished — 3 failed", x, 112)
    tray(P, "t2_", x, 150, "47 ready · 3 failed", "Finished in 1 min 12 s",
         [(0.94, GREEN), (0.06, RED)],
         [("INV-1077.pdf", retry("Failed"), RED), ("INV-1081.pdf", retry("Failed"), RED),
          ("PO-0990.pdf", retry("Timed out"), RED), ("INV-1043.pdf", f"✓ Ready {DL}", GREEN)],
         "+ 46 ready", banner="⚠ 2 invoices changed after you started · <b>Regenerate</b>",
         buttons=("Retry 3 failed", f"{DL} Download ZIP (47)"))
    explain("ex2", "Failures are listed first, each with one-click Retry (same frozen snapshot). "
            "Edits made after the click are flagged, never silently mixed in.", x)

    # ③ downloading the ZIP
    x = cols[2] + 20
    caption("cap3", "③ Downloading the ZIP", x, 112)
    bottom = tray(P, "t3_", x, 150, "Downloading ZIP · 31 of 47",
                  "12.1 of 18.4 MB · connection dropped, retrying 1 file", [(0.66, BLUE)],
                  [("INV-1060.pdf", "↻ Retrying (2 of 5)…", AMBER),
                   ("INV-1059.pdf", "✓ Added to ZIP", GREEN),
                   ("INV-1058.pdf", "✓ Added to ZIP", GREEN), ("INV-1061.pdf", "Waiting", MUTED)],
                  "+ 43 more",
                  footer="If the connection drops, we resume from file 32 — not from zero.")
    P.vertex("toast_ok", "✓ <b>Invoices_13-Dec-2026.zip</b> saved · 47 files · 18.4 MB · "
             "SHA256SUMS.txt included",
             "rounded=1;absoluteArcSize=1;arcSize=8;html=1;whiteSpace=wrap;fillColor=#F0FDF4;"
             "strokeColor=#86EFAC;fontColor=#166534;fontFamily=Helvetica;fontSize=12;align=left;"
             "verticalAlign=middle;spacingLeft=10;spacingRight=8;", x, bottom + 14, 380, 40,
             layer=L_CARD, tags={"card"}, fit=True)
    explain("ex3", "Files download one by one into a ZIP built in the browser, and each is "
            "checked against its SHA-256. A drop retries one file.", x)

    # column 4: single toast, state diagram, polling note
    x = cols[3] + 20
    caption("cap4", "Single PDF — just a toast", x, 112)
    for i, t in enumerate(["⟳ Preparing INV-1043.pdf…", "✓ INV-1043.pdf downloaded (2.8 s)",
                           "⟳ Large document (512 rows) — about 15 s"]):
        P.vertex(f"toast{i}", t, "rounded=1;absoluteArcSize=1;arcSize=8;html=1;whiteSpace=wrap;"
                 "fillColor=#1E293B;strokeColor=none;shadow=1;fontColor=#FFFFFF;"
                 "fontFamily=Helvetica;fontSize=12.5;align=left;verticalAlign=middle;"
                 "spacingLeft=14;", x, 150 + 50 * i, 380, 40, layer=L_CARD, tags={"card"},
                 fit=True)
    P.text("toast_cap", "Same widget in minimal mode. Re-downloading an unchanged invoice is "
           "instant (render cache).", x, 298, 380, 36, size=12, color=MUTED)

    caption("cap5", "Status of each file", x, 350)
    P.vertex("sd_frame", "", VPANEL, x, 385, 380, 220, layer=L_CARD, tags={"panel"})
    pill = lambda col, size=11: box_style(col, "none", size, "#FFFFFF", True, 28,
                                          extra="spacing=0;")
    pills = {"queued": ("Queued", MUTED, x + 14, 405, 76),
             "rendering": ("Rendering", BLUE, x + 114, 405, 96),
             "ready": ("Ready", GREEN, x + 234, 405, 76),
             "failed": ("Failed", RED, x + 114, 475, 72),
             "changed": ("Changed since generation", AMBER, x + 220, 475, 150)}
    for key, (lab, col, px, py, w) in pills.items():
        P.vertex("sd_" + key, lab, pill(col), px, py, w, 28, layer=L_SHAPE, fit=True)
    A = ("edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;strokeWidth=1.5;strokeColor=#64748B;"
         "endArrow=block;endFill=1;endSize=6;")
    R = ("edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;strokeWidth=1.5;dashed=1;"
         "dashPattern=5 4;strokeColor=#64748B;endArrow=block;endFill=1;endSize=6;")
    q, rn, rd = P.geo("sd_queued"), P.geo("sd_rendering"), P.geo("sd_ready")
    fl, ch = P.geo("sd_failed"), P.geo("sd_changed")
    P.edge("sd_a1", A, "sd_queued", "sd_rendering", (1, 0.5, 0, 0.5))
    P.edge("sd_a2", A, "sd_rendering", "sd_ready", (1, 0.5, 0, 0.5))
    xr = fl[0] + fl[2] / 2
    P.edge("sd_a3", A, "sd_rendering", "sd_failed", ((xr - rn[0]) / rn[2], 1, 0.5, 0))
    xc = rd[0] + 30
    P.edge("sd_a4", A, "sd_ready", "sd_changed", ((xc - rd[0]) / rd[2], 1,
                                                  (xc - ch[0]) / ch[2], 0))
    x_retry = q[0] + 56
    P.edge("sd_r1", R, "sd_failed", "sd_queued", (0, 0.5, (x_retry - q[0]) / q[2], 1),
           points=[(x_retry, fl[1] + 14)])
    x_regen, y_regen = q[0] + 26, 548
    x_ch = ch[0] + ch[2] / 2
    P.edge("sd_r2", R, "sd_changed", "sd_queued", (0.5, 1, (x_regen - q[0]) / q[2], 1),
           points=[(x_ch, y_regen), (x_regen, y_regen)])
    P.text("sd_l1", "Retry", x_retry + 4, 469, 40, 18, size=11, color=MUTED, italic=True,
           valign="middle")
    P.text("sd_l2", "Regenerate", x + 140, y_regen + 3, 90, 18, size=11, color=MUTED,
           italic=True, align="center", valign="middle")

    caption("cap6", "How live progress works", x, 630)
    mono = MONO
    note = (bullets([f"The tray polls <span style=\"{mono}\">GET /batches/{{id}}</span> every 2 s. "
                     "It gets \"304 Not Modified\" (ETag) when nothing changed, and slows to "
                     "every 5 s when the tab is hidden.",
                     "<b>Why polling and not SSE, for now:</b>"], gap=3)
            + "".join('<div style="padding-left:24px;text-indent:-11px;margin-bottom:%dpx">'
                      '–&nbsp;&nbsp;%s</div>' % (mb, t) for mb, t in [
                          (1, "Django's sync workers can't hold streams open."),
                          (1, "Office proxies often buffer SSE."),
                          (6, "On a flaky link, a poll simply succeeds next time.")])
            + bullets(["Load: 10 active batches × 1 poll every 2 s = 5 requests/s, which is "
                       "trivial.",
                       f"Active batch ids live in <span style=\"{mono}\">localStorage</span>, so "
                       "the tray reappears on every ERP page (Django pages are full reloads).",
                       "Upgrade path: SSE from the PDF API with the same JSON, if it's ever "
                       "needed."], gap=6))
    P.vertex("poll_note", note, "rounded=1;absoluteArcSize=1;arcSize=12;html=1;whiteSpace=wrap;"
             "fillColor=#F8FAFC;strokeColor=#E2E8F0;fontColor=#334155;fontFamily=Helvetica;"
             "fontSize=12;align=left;verticalAlign=top;spacing=12;", x, 665, 380, 250,
             layer=L_CARD, tags={"card"}, fit=True)
    return P


def build():
    pages = [page1(), page2(), page3()]
    write_file(pages, OUT)
    return pages


if __name__ == "__main__":
    ps = build()
    print("wrote", OUT, "| page-2 card height:", ps[1].meta_card_h, "| page-2 height:",
          ps[1].height)
