#!/usr/bin/env python3
"""Build or rebrand Word files in the PSDSARC visual identity.

  psdsarc_docx.py build content.json out.docx
  psdsarc_docx.py rebrand in.docx out.docx [--title T] [--classification C] [--keep-header]

content.json is described in references/content-format.md.
"""
import argparse, json, re, shutil, subprocess, sys, tempfile, uuid
from pathlib import Path

from docx import Document
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt
from lxml import etree

ASSETS = Path(__file__).resolve().parent.parent / "assets"
BRAND = json.loads((ASSETS / "brand.json").read_text(encoding="utf-8"))
C, F, PG = BRAND["colors"], BRAND["fonts"], BRAND["page"]
PAGE_W, PAGE_H = Cm(21), Cm(29.7)
BODY_W = 21 - 2 * PG["margin_side_cm"]
ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFEFC]")
LATIN = re.compile(r"[A-Za-z][A-Za-z0-9 .,:/@&_+'\-]*[A-Za-z0-9]|[A-Za-z]")
LABELS = {
    "ar": dict(toc="المحتويات", ref="الرقم", date="التاريخ", cls="درجة السرية", to="إلى", frm="من",
               subject="الموضوع", page="صفحة", of="من", att="المرفقات", source="المصدر", version="الإصدار", by="الإعداد"),
    "en": dict(toc="Contents", ref="Ref.", date="Date", cls="Classification", to="To", frm="From",
               subject="Subject", page="Page", of="of", att="Attachments", source="Source", version="Version", by="Prepared by"),
}
# (size pt, bold, colour key, space before, space after, line spacing)
STYLES = {
    "Normal": (12, False, "ink", 0, 8, 1.25), "Title": (30, True, "primary", 0, 10, 1.1),
    "Subtitle": (15, False, "muted", 0, 8, 1.2), "Heading 1": (20, True, "primary", 24, 10, 1.1),
    "Heading 2": (15, True, "accent_text", 16, 6, 1.15), "Heading 3": (12.5, True, "primary", 12, 4, 1.15),
    "Caption": (10, True, "muted", 10, 4, 1.15), "PS Table": (10.5, False, "ink", 3, 3, 1.1),
    "PS Small": (9, False, "muted", 0, 0, 1.1), "PS Callout": (12, False, "ink", 2, 2, 1.25),
    "PS Figure": (24, True, "primary", 4, 0, 1.0), "PS List": (12, False, "ink", 0, 4, 1.25),
    "PS Contents": (20, True, "primary", 0, 12, 1.1), "PS TOC 1": (12, True, "ink", 8, 2, 1.1),
    "PS TOC 2": (11, False, "muted", 0, 2, 1.1),
}


def el(tag, **attrs):
    e = OxmlElement(tag)
    for k, v in attrs.items():
        e.set(qn("w:" + k), str(v))
    return e


def color(key):
    return C.get(key, key)


def drop(parent, *tags):
    for t in tags:
        for e in parent.findall(qn(t)):
            parent.remove(e)


RPR = ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "strike", "color", "spacing", "sz", "szCs", "highlight",
       "u", "shd", "vertAlign", "rtl", "cs", "lang"]


def put_rpr(rpr, *els):
    """Insert run properties in schema order: Word rejects some misordered files."""
    for e in els:
        old = rpr.find(e.tag)
        if old is not None:
            rpr.remove(old)
        name = e.tag.split("}")[1]
        later = {qn("w:" + n) for n in RPR[RPR.index(name) + 1:]}
        ref = next((c for c in rpr if c.tag in later), None)
        rpr.append(e) if ref is None else ref.addprevious(e)


def fonts_el():
    return el("w:rFonts", ascii=F["en"], hAnsi=F["en"], cs=F["ar"], eastAsia=F["en"])


def set_bidi(p, on=True):
    ppr = p._p.get_or_add_pPr()
    drop(ppr, "w:bidi")
    e = el("w:bidi", val="1" if on else "0")
    later = [qn("w:" + n) for n in ("adjustRightInd", "snapToGrid", "spacing", "ind", "contextualSpacing", "mirrorIndents",
             "suppressOverlap", "jc", "textDirection", "textAlignment", "textboxTightWrap", "outlineLvl", "divId",
             "cnfStyle", "rPr", "sectPr", "pPrChange")]
    ref = next((c for c in ppr if c.tag in later), None)
    ppr.append(e) if ref is None else ref.addprevious(e)


def setup_styles(doc, rtl):
    st = doc.styles
    for name, (size, bold, col, before, after, line) in STYLES.items():
        try:
            s = st[name]
        except KeyError:
            s = st.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
            s.base_style = st["Normal"]
        rpr = s.element.get_or_add_rPr()
        for child in list(rpr):
            rpr.remove(child)
        put_rpr(rpr, fonts_el(), el("w:b", val=int(bold)), el("w:bCs", val=int(bold)), el("w:color", val=color(col)),
                el("w:sz", val=int(size * 2)), el("w:szCs", val=int(size * 2)))
        pf = s.paragraph_format
        pf.space_before, pf.space_after, pf.line_spacing = Pt(before), Pt(after), line
        pf.widow_control = True
        if name.startswith("Heading") or name == "Caption":
            pf.keep_with_next = True
        ppr = s.element.get_or_add_pPr()
        if name == "Title":
            drop(ppr, "w:pBdr")
        drop(ppr, "w:jc")


def add_runs(p, text, rtl, bold=False, col=None, size=None):
    """Write text, splitting Latin from Arabic so each takes its own font and direction."""
    for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", str(text))):
        if not part:
            continue
        segs, pos = [], 0
        if rtl:
            for m in LATIN.finditer(part):
                if m.start() > pos:
                    segs.append((part[pos:m.start()], True))
                segs.append((m.group(), False))
                pos = m.end()
        if pos < len(part):
            segs.append((part[pos:], rtl or bool(ARABIC.search(part))))
        for s, is_rtl in segs:
            r = p.add_run(s)
            rpr = r._r.get_or_add_rPr()
            if i % 2 or bold:
                put_rpr(rpr, el("w:b"), el("w:bCs"))
            if col:
                put_rpr(rpr, el("w:color", val=color(col)))
            if size:
                put_rpr(rpr, el("w:sz", val=int(size * 2)), el("w:szCs", val=int(size * 2)))
            if is_rtl:
                put_rpr(rpr, el("w:rtl"))
    return p


def field(p, instr, cached="1", rtl=False, dirty=False):
    for kind in ("begin", "instr", "separate", "text", "end"):
        r = p.add_run()
        if rtl:
            put_rpr(r._r.get_or_add_rPr(), el("w:rtl"))
        if kind == "instr":
            e = el("w:instrText"); e.set(qn("xml:space"), "preserve"); e.text = f" {instr} "
            r._r.append(e)
        elif kind == "text":
            r.text = str(cached)
        else:
            e = el("w:fldChar", fldCharType=kind)
            if dirty and kind == "begin":
                e.set(qn("w:dirty"), "true")
            r._r.append(e)


def para(where, text="", style="Normal", rtl=True, first=False, **kw):
    p = where.paragraphs[0] if first else where.add_paragraph()
    p.style = style
    if rtl:
        set_bidi(p)
    return add_runs(p, text, rtl, **kw) if text else p


def cell_props(cell, fill=None, borders=None, margins=None, valign=None):
    pr = cell._tc.get_or_add_tcPr()
    drop(pr, "w:tcBorders", "w:shd", "w:tcMar", "w:vAlign")
    if borders:
        b = el("w:tcBorders")
        for side in ("top", "start", "left", "bottom", "end", "right"):
            if side in borders:
                sz, col = borders[side]
                b.append(el("w:" + side, val="single" if sz else "nil", sz=sz, space=0, color=color(col)))
        pr.append(b)
    if fill:
        pr.append(el("w:shd", val="clear", color="auto", fill=color(fill)))
    if margins:
        m = el("w:tcMar")
        for side in ("top", "left", "bottom", "right"):
            if side in margins:
                m.append(el("w:" + side, w=int(margins[side] * 567), type="dxa"))
        pr.append(m)
    if valign:
        pr.append(el("w:vAlign", val=valign))


def grid(where, rows, widths, rtl):
    """Borderless fixed table; first column sits on the leading side in both directions."""
    t = where.add_table(rows, len(widths)) if hasattr(where, "add_section") else where.add_table(rows, len(widths), Cm(sum(widths)))
    pr = t._tbl.tblPr
    for child in list(pr):
        pr.remove(child)
    if rtl:
        pr.append(el("w:bidiVisual"))
    pr.append(el("w:tblW", w=int(sum(widths) * 567), type="dxa"))
    pr.append(el("w:tblLayout", type="fixed"))
    m = el("w:tblCellMar")
    for side in ("left", "right"):
        m.append(el("w:" + side, w=0, type="dxa"))
    pr.append(m)
    for gc, w in zip(t._tbl.tblGrid.findall(qn("w:gridCol")), widths):
        gc.set(qn("w:w"), str(int(w * 567)))
    for row in t.rows:
        for c, w in zip(row.cells, widths):
            c.width = Cm(w)
        row._tr.get_or_add_trPr().append(el("w:cantSplit"))
    return t


def align(p, side, rtl):
    """side: lead | trail | center. In a bidi paragraph Word mirrors left and right."""
    ppr = p._p.get_or_add_pPr()
    drop(ppr, "w:jc")
    if side != "lead":
        p.alignment = {"center": 1, "trail": 2}[side]
    return p


# ---------- anchored artwork ----------
_id = [500]


def anchor_picture(p, path, x, y, w=None, h=None, behind=True):
    r = p.add_run()
    shape = r.add_picture(str(path), width=w, height=h)
    inline = shape._inline
    _id[0] += 1
    a = parse_xml(
        f'<wp:anchor {nsdecls("wp", "a", "pic", "r")} distT="0" distB="0" distL="0" distR="0" simplePos="0" '
        f'relativeHeight="{_id[0]}" behindDoc="{int(behind)}" locked="0" layoutInCell="1" allowOverlap="1">'
        f'<wp:simplePos x="0" y="0"/><wp:positionH relativeFrom="page"><wp:posOffset>{int(x)}</wp:posOffset></wp:positionH>'
        f'<wp:positionV relativeFrom="page"><wp:posOffset>{int(y)}</wp:posOffset></wp:positionV></wp:anchor>')
    kids = {k.tag: k for k in inline}
    a.append(kids[qn("wp:extent")])
    a.append(OxmlElement("wp:wrapNone"))
    for t in ("wp:docPr", "wp:cNvGraphicFramePr", "a:graphic"):
        if qn(t) in kids:
            a.append(kids[qn(t)])
    inline.getparent().replace(inline, a)
    return a


def logo(kind="color"):
    f = ASSETS / BRAND["logo"].get(kind, "")
    if f.is_file():
        return f
    sys.exit(f"Logo file missing: {f}. Put the official logo there; do not substitute another mark.")


def logo_size(path, max_w, max_h):
    from PIL import Image
    w, h = Image.open(path).size
    k = min(max_w / w, max_h / h)
    return Cm(w * k), Cm(h * k)


def inline_picture(p, path, w, h):
    i = p.add_run().add_picture(str(path), width=w, height=h)._inline
    for k in ("distT", "distB", "distL", "distR"):
        i.set(k, "0")


def alt(p, text):
    for d in p._p.iter(qn("wp:docPr")):
        d.set("descr", text)


def embed_fonts(doc):
    """Carry the identity font inside the file, so it shows on machines that lack it."""
    table = next((r.target_part for r in doc.part.rels.values() if r.reltype.endswith("/fontTable")), None)
    if table is None or b"embedRegular" in table.blob:
        return
    root = etree.fromstring(table.blob)
    name = F["ar"]
    for f in root.findall(qn("w:font")):
        if f.get(qn("w:name")) == name:
            root.remove(f)
    font = etree.SubElement(root, qn("w:font"), {qn("w:name"): name})
    for tag, val in (("charset", "00"), ("family", "swiss"), ("pitch", "variable")):
        etree.SubElement(font, qn("w:" + tag), {qn("w:val"): val})
    for style, rel in F.get("embed", {}).items():
        guid = str(uuid.uuid4()).upper()
        key = bytes.fromhex(guid.replace("-", ""))[::-1]
        data = bytearray((ASSETS / rel).read_bytes())
        for i in range(32):
            data[i] ^= key[i % 16]
        part = Part(PackURI(f"/word/fonts/psdsarc-{style.lower()}.odttf"),
                    "application/vnd.openxmlformats-officedocument.obfuscatedFont", bytes(data), doc.part.package)
        rid = table.relate_to(part, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/font")
        etree.SubElement(font, qn("w:embed" + style), {qn("r:id"): rid, qn("w:fontKey"): "{" + guid + "}"})
    table._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    st = doc.settings.element
    if st.find(qn("w:embedTrueTypeFonts")) is None:
        e = el("w:embedTrueTypeFonts")
        ref = next((c for c in st if c.tag not in {qn("w:" + n) for n in ("writeProtection", "view", "zoom", "removePersonalInformation",
                    "removeDateAndTime", "doNotDisplayPageBoundaries", "displayBackgroundShape", "printPostScriptOverText",
                    "printFractionalCharacterWidth", "printFormsData")}), None)
        st.append(e) if ref is None else ref.addprevious(e)


# ---------- header and footer ----------
def furnish(section, rtl, title="", classification="", letter=False):
    L = LABELS["ar" if rtl else "en"]
    section.header.is_linked_to_previous = section.footer.is_linked_to_previous = False
    for part in (section.header, section.footer):
        for child in list(part._element):
            part._element.remove(child)
    width = (section.page_width - section.left_margin - section.right_margin) / 360000
    t = grid(section.header, 1, [width * .5, width * .5], rtl)
    a, b = t.rows[0].cells
    rule = {"bottom": (6, "line")}
    for c in (a, b):
        cell_props(c, borders=rule, margins={"bottom": .25}, valign="center")
    p = para(a, "", "PS Small", rtl, first=True)
    w, h = logo_size(logo(), 7.5, 1.7)
    inline_picture(p, logo(), w, h)
    alt(p, BRAND["name_ar" if rtl else "name_en"])
    if title and not letter:
        align(para(b, title, "PS Small", rtl, first=True), "trail", rtl)
    para(section.header, "", "PS Small", rtl)
    t = grid(section.footer, 1, [width * .36, width * .28, width * .36], rtl)
    for c in t.rows[0].cells:
        cell_props(c, borders={"top": (6, "line")}, margins={"top": .2}, valign="center")
    a, b, c = t.rows[0].cells
    para(a, BRAND["website"], "PS Small", rtl, first=True)
    p = para(b, classification, "PS Small", rtl, first=True, bold=True, col="ink")
    align(p, "center", rtl)
    p = align(para(c, L["page"] + " ", "PS Small", rtl, first=True), "trail", rtl)
    field(p, "PAGE", rtl=rtl)
    add_runs(p, f" {L['of']} ", rtl)
    field(p, "NUMPAGES", rtl=rtl)
    para(section.footer, "", "PS Small", rtl)


# ---------- numbering ----------
def make_list(doc, ordered):
    num = doc.part.numbering_part.element
    ids = [int(a.get(qn("w:abstractNumId"))) for a in num.findall(qn("w:abstractNum"))]
    aid = max(ids, default=0) + 1
    a = el("w:abstractNum", abstractNumId=aid)
    a.append(el("w:multiLevelType", val="hybridMultilevel"))
    for lvl in range(2):
        n = el("w:lvl", ilvl=lvl)
        n.append(el("w:start", val=1))
        n.append(el("w:numFmt", val="decimal" if ordered else "bullet"))
        n.append(el("w:lvlText", val=f"%{lvl + 1}." if ordered else ("■" if lvl == 0 else "–")))
        n.append(el("w:lvlJc", val="left"))
        ppr = el("w:pPr"); ppr.append(el("w:ind", left=454 * (lvl + 1), hanging=454)); n.append(ppr)
        rpr = el("w:rPr")
        put_rpr(rpr, fonts_el(), el("w:color", val=color("accent" if not ordered else "primary")))
        if ordered:
            put_rpr(rpr, el("w:b"), el("w:bCs"))
        elif lvl == 0:
            put_rpr(rpr, el("w:sz", val=14), el("w:szCs", val=14))
        n.append(rpr)
        a.append(n)
    first_num = num.find(qn("w:num"))
    num.append(a) if first_num is None else first_num.addprevious(a)
    nid = max([int(n.get(qn("w:numId"))) for n in num.findall(qn("w:num"))], default=0) + 1
    n = el("w:num", numId=nid); n.append(el("w:abstractNumId", val=aid)); num.append(n)
    return nid


def list_block(doc, items, ordered, rtl):
    nid = make_list(doc, ordered)
    for it in items:
        lvl, text = (1, it["text"]) if isinstance(it, dict) else (0, it)
        p = para(doc, text, "PS List", rtl)
        npr = p._p.get_or_add_pPr().get_or_add_numPr()
        npr.get_or_add_ilvl().val = lvl
        npr.get_or_add_numId().val = nid
    p.paragraph_format.space_after = Pt(10)


# ---------- blocks ----------
NUMERIC = re.compile(r"^[\s\d٠-٩.,٫٬%٪+\-−–/$()]+$")


def table_block(doc, b, rtl):
    head, rows = b["header"], b["rows"]
    if b.get("caption"):
        para(doc, b["caption"], "Caption", rtl)
    n = len(head)
    bad = [i for i, r in enumerate(rows, 1) if len(r) != n]
    if bad:
        sys.exit(f"Table rows {bad} do not have {n} cells like the header")
    ws = b.get("widths") or [1] * n
    ws = [w / sum(ws) * BODY_W for w in ws]
    t = grid(doc, len(rows) + 1, ws, rtl)
    numeric = [all(NUMERIC.match(str(r[i])) for r in rows) and bool(rows) for i in range(n)]
    pad = {"left": .2, "right": .2, "top": .05, "bottom": .05}
    for ri, r in enumerate([head] + rows):
        total = b.get("total") and ri == len(rows)
        if ri == 0:
            t.rows[0]._tr.get_or_add_trPr().append(el("w:tblHeader"))
        for ci, val in enumerate(r):
            c = t.rows[ri].cells[ci]
            if ri == 0:
                cell_props(c, "primary", None, pad, "center")
            elif total:
                cell_props(c, "tint", {"top": (12, "primary"), "bottom": (4, "line")}, pad, "center")
            else:
                cell_props(c, None, {"bottom": (4, "line")}, pad, "center")
            p = para(c, val, "PS Table", rtl, first=True, bold=ri == 0 or bool(total), col="on_primary" if ri == 0 else None)
            if numeric[ci]:
                align(p, "center", rtl)
            if ri < min(2, len(rows)):
                p.paragraph_format.keep_with_next = True
    source(doc, b, rtl)


def source(doc, b, rtl):
    L = LABELS["ar" if rtl else "en"]
    p = para(doc, f"{L['source']}: {b['source']}" if b.get("source") else "", "PS Small", rtl)
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(4), Pt(10)


def callout_block(doc, b, rtl):
    t = grid(doc, 1, [BODY_W], rtl)
    c = t.rows[0].cells[0]
    # Word reads left/right in a bidiVisual table as start/end, so the leading edge is always "left"
    cell_props(c, "tint", {"left": (36, "accent")}, {"top": .3, "bottom": .3, "left": .5, "right": .5})
    first = True
    if b.get("title"):
        para(c, b["title"], "PS Callout", rtl, first=True, bold=True, col="primary"); first = False
    for tx in b["text"] if isinstance(b["text"], list) else [b["text"]]:
        para(c, tx, "PS Callout", rtl, first=first); first = False
    source(doc, {}, rtl)


def figures_block(doc, b, rtl):
    items = b["items"]
    if not 2 <= len(items) <= 4:
        sys.exit("figures block takes 2 to 4 items")
    t = grid(doc, 1, [BODY_W / len(items)] * len(items), rtl)
    for c, it in zip(t.rows[0].cells, items):
        cell_props(c, None, {"top": (12, "primary")}, {"top": .15, "bottom": .1, "left": .1, "right": .1})
        para(c, it["value"], "PS Figure", rtl, first=True).paragraph_format.keep_with_next = True
        para(c, it["label"], "PS Table", rtl, col="muted")
    source(doc, b, rtl)


def image_block(doc, b, rtl, base):
    path = (base / b["path"]).resolve()
    if b.get("caption"):
        para(doc, b["caption"], "Caption", rtl)
    p = align(para(doc, "", "Normal", rtl), "center", rtl)
    w, h = logo_size(path, b.get("width_cm", BODY_W), 18)
    inline_picture(p, path, w, h)
    alt(p, b.get("alt") or b.get("caption", ""))
    source(doc, b, rtl)


def signature_block(doc, b, rtl):
    t = grid(doc, 1, [BODY_W * .5, BODY_W * .5], rtl)
    c = t.rows[0].cells[1]
    first = True
    for k in ("closing", "title", "name"):
        if b.get(k):
            p = align(para(c, b[k], "Normal", rtl, first=first, bold=k == "name"), "center", rtl)
            if k == "title":
                p.paragraph_format.space_after = Pt(48)
            first = False


def heading(doc, text, level, rtl, marks):
    p = para(doc, text, f"Heading {level}", rtl)
    name = f"_Toc{len(marks) + 9000}"
    s, e = el("w:bookmarkStart", id=len(marks) + 1, name=name), el("w:bookmarkEnd", id=len(marks) + 1)
    p._p.get_or_add_pPr().addnext(s); p._p.append(e)
    marks.append((level, text, name))


def blocks(doc, items, rtl, base, marks):
    for i, b in enumerate(items):
        if isinstance(b, str):
            b = {"type": "p", "text": b}
        k = b["type"]
        if k in ("h1", "h2", "h3"):
            heading(doc, b["text"], int(k[1]), rtl, marks)
        elif k == "p": para(doc, b["text"], "Normal", rtl)
        elif k in ("bullets", "numbered"): list_block(doc, b["items"], k == "numbered", rtl)
        elif k == "table": table_block(doc, b, rtl)
        elif k == "callout": callout_block(doc, b, rtl)
        elif k == "figures": figures_block(doc, b, rtl)
        elif k == "image": image_block(doc, b, rtl, base)
        elif k == "signature": signature_block(doc, b, rtl)
        elif k == "pagebreak": doc.add_page_break()
        else: sys.exit(f"Unknown block type {k!r} (item {i})")


def toc(doc, items, rtl, pages):
    """Real TOC field whose cached text is already filled in, so it reads right before any update."""
    L = LABELS["ar" if rtl else "en"]
    para(doc, L["toc"], "PS Contents", rtl)
    heads = [(int(b["type"][1]), b["text"]) for b in items if isinstance(b, dict) and b["type"] in ("h1", "h2")]
    allh = [b for b in items if isinstance(b, dict) and b["type"] in ("h1", "h2", "h3")]
    idx = [i for i, b in enumerate(allh) if b["type"] != "h3"]
    for n, ((lvl, text), i) in enumerate(zip(heads, idx)):
        p = para(doc, "", f"PS TOC {lvl}", rtl)
        ppr = p._p.get_or_add_pPr()
        p.paragraph_format.tab_stops.add_tab_stop(Cm(BODY_W), 2, 1)
        if lvl == 2:
            p.paragraph_format.left_indent = Cm(.8)
        if n == 0:
            for kind in ("begin", "instr", "separate"):
                r = p.add_run()
                if kind == "instr":
                    e = el("w:instrText"); e.set(qn("xml:space"), "preserve"); e.text = ' TOC \\o "1-2" \\h \\z \\u '
                else:
                    e = el("w:fldChar", fldCharType=kind)
                r._r.append(e)
        h = el("w:hyperlink", anchor=f"_Toc{i + 9000}", history=1)
        mark = len(p.runs)
        add_runs(p, text, rtl)
        p.add_run().add_tab()
        field(p, f"PAGEREF _Toc{i + 9000} \\h", pages[i] if i < len(pages) else "", rtl=rtl)
        for r in p.runs[mark:]:
            h.append(r._r)
        p._p.append(h)
        if n == len(heads) - 1:
            p.add_run()._r.append(el("w:fldChar", fldCharType="end"))
    doc.add_page_break()


def meta_rows(doc, spec, rtl, keys):
    L = LABELS["ar" if rtl else "en"]
    rows = [(L[lab], spec[k]) for k, lab in keys if spec.get(k)]
    if not rows:
        return
    t = grid(doc, len(rows), [3.4, BODY_W - 3.4], rtl)
    for r, (k, v) in zip(t.rows, rows):
        for c in r.cells:
            cell_props(c, None, {"bottom": (4, "line")}, {"top": .05, "bottom": .05}, "center")
        para(r.cells[0], k, "PS Table", rtl, first=True, col="muted")
        para(r.cells[1], v, "PS Table", rtl, first=True, bold=True)
    para(doc, "", "PS Small", rtl).paragraph_format.space_after = Pt(10)


def cover(doc, spec, rtl):
    p = doc.paragraphs[0] if doc.paragraphs else doc.add_paragraph()
    p.style = doc.styles["Normal"]
    if rtl:
        set_bidi(p)
    art = ASSETS / BRAND["cover_art"]["ar" if rtl else "en"]
    art_h = PAGE_W * 94 // 210
    anchor_picture(p, art, 0, PAGE_H - art_h, PAGE_W, art_h)
    alt(p, "")
    w, h = logo_size(logo(), 9.5, 3.4)
    m = Cm(PG["margin_side_cm"])
    a = anchor_picture(p, logo(), PAGE_W - m - w if rtl else m, Cm(2.2), w, h)
    a.find(qn("wp:docPr")).set("descr", BRAND["name_ar" if rtl else "name_en"])
    p.paragraph_format.space_after = Pt(104)
    long = len(spec["title"]) > 60   # keeps a three-line title clear of the artwork
    para(doc, spec["title"], "Title", rtl, size=23 if long else None)
    if spec.get("subtitle"):
        para(doc, spec["subtitle"], "Subtitle", rtl)
    para(doc, "", "PS Small", rtl).paragraph_format.space_after = Pt(14)
    meta_rows(doc, spec, rtl, [("author", "by"), ("ref", "ref"), ("version", "version"), ("date", "date"), ("classification", "cls")])
    doc.add_page_break()


def page_setup(s):
    s.page_width, s.page_height = PAGE_W, PAGE_H
    s.left_margin = s.right_margin = Cm(PG["margin_side_cm"])
    s.top_margin, s.bottom_margin = Cm(PG["margin_top_cm"]), Cm(PG["margin_bottom_cm"])
    s.header_distance, s.footer_distance = Cm(PG["header_cm"]), Cm(PG["footer_cm"])


def compose(spec, base, pages=()):
    rtl = spec.get("lang", "ar") == "ar"
    kind = spec.get("kind", "report")
    doc = Document()
    setup_styles(doc, rtl)
    s = doc.sections[0]
    page_setup(s)
    cp = doc.core_properties
    cp.title, cp.author, cp.comments, cp.language = spec.get("title", ""), BRAND["name_ar" if rtl else "name_en"], "", "ar-SA" if rtl else "en-US"
    furnish(s, rtl, spec.get("title", ""), spec.get("classification", ""), letter=kind == "letter")
    doc.settings.element.find(qn("w:zoom")).set(qn("w:percent"), "100")
    embed_fonts(doc)
    items, marks = spec["blocks"], []
    if kind == "report":
        s.different_first_page_header_footer = True
        cover(doc, spec, rtl)
        if spec.get("toc", True) and any(isinstance(b, dict) and b["type"] == "h1" for b in items):
            toc(doc, items, rtl, pages)
    elif kind == "letter":
        meta_rows(doc, spec, rtl, [("ref", "ref"), ("date", "date"), ("attachments", "att")])
        if spec.get("recipient"):
            for line in spec["recipient"] if isinstance(spec["recipient"], list) else [spec["recipient"]]:
                para(doc, line, "Normal", rtl, bold=True)
        if spec.get("title"):
            para(doc, f"{LABELS['ar' if rtl else 'en']['subject']}: {spec['title']}", "Heading 2", rtl)
    elif kind == "memo":
        para(doc, spec["title"], "Heading 1", rtl).paragraph_format.space_before = Pt(0)
        meta_rows(doc, spec, rtl, [("to", "to"), ("from", "frm"), ("ref", "ref"), ("date", "date"), ("classification", "cls")])
    else:
        sys.exit(f"Unknown kind {kind!r}: use report, letter or memo")
    blocks(doc, items, rtl, base, marks)
    return doc


def outline_pages(path):
    """Page number of every heading, read from a rendered PDF's outline."""
    so = shutil.which("soffice") or shutil.which("libreoffice")
    if not so:
        return []
    try:
        from pypdf import PdfReader
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([so, f"-env:UserInstallation=file://{d}/p", "--headless", "--convert-to", "pdf", "--outdir", d, str(path)],
                           check=True, capture_output=True, timeout=180)
            pdf = PdfReader(next(Path(d).glob("*.pdf")))
            out = []
            def walk(o):
                for x in o:
                    walk(x) if isinstance(x, list) else out.append(pdf.get_destination_page_number(x) + 1)
            walk(pdf.outline)
            return out
    except Exception as e:
        print(f"note: contents page numbers not pre-filled ({e}); press F9 in Word", file=sys.stderr)
        return []


def save(doc, out):
    if str(out).endswith(".dotx"):
        doc.part._content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml"
    doc.save(out)


def build(src, out):
    spec = json.loads(Path(src).read_text(encoding="utf-8"))
    base = Path(src).resolve().parent
    save(compose(spec, base), out)
    if spec.get("kind", "report") == "report" and spec.get("toc", True):
        save(compose(spec, base, outline_pages(out)), out)
    missing = [k for k in ("ref", "date", "classification") if not spec.get(k)]
    if missing:
        print("not given, left out of the document:", ", ".join(missing))


def rebrand(src, out, title, classification, keep_header):
    """Restyle an existing file. Text, order, images and numbering stay as they are."""
    doc = Document(src)
    text = lambda d: [t.text for t in d.element.body.iter(qn("w:t"))]
    before = text(doc)
    body = "".join(before)
    rtl = len(ARABIC.findall(body)) > len(re.findall("[A-Za-z]", body))
    setup_styles(doc, rtl)
    for r in doc.element.body.iter(qn("w:rPr")):
        drop(r, "w:rFonts")
        if r.getparent().tag == qn("w:r"):
            c = r.find(qn("w:color"))
            if c is not None and c.get(qn("w:val"), "").upper() not in ("FF0000", "C00000"):   # red usually carries meaning
                r.remove(c)
    heads = {f"Heading {i}" for i in (1, 2, 3)} | {"Title", "Subtitle"}
    for p in doc.paragraphs:
        if p.style.name in heads:
            for r in p.runs:
                if r._r.rPr is not None:
                    drop(r._r.rPr, "w:sz", "w:szCs")
    for t in doc.tables:
        if len(t.rows) < 2 or len(t.columns) < 2:
            continue   # a layout box, not a data table
        for ri, row in enumerate(t.rows):
            for c in row.cells:
                pr = c._tc.get_or_add_tcPr()
                fill = pr.find(qn("w:shd"))   # body shading may be a status colour, so it stays
                margins = pr.find(qn("w:tcMar"))
                cell_props(c, "primary" if ri == 0 else None, {"top": (0, "line"), "left": (0, "line"), "bottom": (4, "line"), "right": (0, "line")}, None, "center")
                va = pr.find(qn("w:vAlign"))
                if ri and fill is not None:
                    va.addprevious(fill)
                if margins is not None:
                    va.addprevious(margins)
                if ri == 0:
                    for p in c.paragraphs:
                        for r in p.runs:
                            put_rpr(r._r.get_or_add_rPr(), el("w:b"), el("w:bCs"), el("w:color", val=color("on_primary")))
        trpr = t.rows[0]._tr.get_or_add_trPr()
        if trpr.find(qn("w:tblHeader")) is None:
            trpr.append(el("w:tblHeader"))
    if not keep_header:
        for s in doc.sections:
            s.top_margin = max(s.top_margin, Cm(PG["margin_top_cm"]))
            s.bottom_margin = max(s.bottom_margin, Cm(PG["margin_bottom_cm"]))
            s.header_distance, s.footer_distance = Cm(PG["header_cm"]), Cm(PG["footer_cm"])
            if s.different_first_page_header_footer:
                print("note: the original first-page header was kept; check it")
            furnish(s, rtl, title or doc.core_properties.title or "", classification)
    embed_fonts(doc)
    assert text(doc) == before, "body text changed"
    doc.save(out)
    if not any(p.style.name.startswith("Heading") for p in doc.paragraphs):
        print("note: this file uses no heading styles, so its titles keep their manual look; assign Heading 1-3 for the full identity")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build"); b.add_argument("src"); b.add_argument("out")
    r = sub.add_parser("rebrand"); r.add_argument("src"); r.add_argument("out")
    r.add_argument("--title", default=""); r.add_argument("--classification", default=""); r.add_argument("--keep-header", action="store_true")
    a = ap.parse_args()
    build(a.src, a.out) if a.cmd == "build" else rebrand(a.src, a.out, a.title, a.classification, a.keep_header)
    print("wrote", a.out)
