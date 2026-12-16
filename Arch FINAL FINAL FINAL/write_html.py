"""Rebuild pdf-service-architecture.html from pdf-service-architecture.drawio,
in the same format as the Arch - Main Chat HTML (one <section> per page, full mxfile
embedded in each data-mxgraph, viewer.diagrams.net script)."""
import html, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "pdf-service-architecture.drawio")
OUT = os.path.join(HERE, "pdf-service-architecture.html")
TITLE = "PDF Generation Service — Architecture"

HEAD = ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>%s</title>\n'
        '<style>body{margin:0;padding:24px;background:#F1F5F9;font-family:Helvetica,Arial,sans-serif}'
        'section{background:#fff;margin:0 auto 24px;padding:16px;border-radius:12px;'
        'box-shadow:0 1px 3px rgba(0,0,0,.08);max-width:1840px;overflow:auto}'
        'h2{margin:0 0 12px;font-size:18px;color:#0F172A}</style></head><body>\n')
TAIL = '<script src="https://viewer.diagrams.net/js/viewer-static.min.js"></script></body></html>'


def main():
    xml = open(SRC, encoding="utf-8").read()
    names = [html.unescape(n) for n in re.findall(r'<diagram[^>]*\bname="([^"]*)"', xml)]
    out = [HEAD % TITLE]
    for i, name in enumerate(names):
        cfg = {"xml": xml, "page": i, "toolbar": "zoom lightbox", "nav": True, "lightbox": True,
               "highlight": "none", "resize": True, "zoom": 1, "border": 0}
        out.append('<section><h2>%s</h2><div class="mxgraph" data-mxgraph="%s"></div></section>\n'
                   % (html.escape(name, quote=False), html.escape(json.dumps(cfg), quote=True)))
    out.append(TAIL)
    open(OUT, "w", encoding="utf-8").write("".join(out))
    print("wrote", OUT, "|", len(names), "pages")


if __name__ == "__main__":
    main()
