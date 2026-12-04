"""Document parsing: file -> ordered segments with page, section and kind.
All parsing happens on this machine; nothing is sent anywhere."""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .text import clean_text, has_arabic, looks_reversed, readability, visual_to_logical


class ParseError(Exception):
    pass


@dataclass
class Segment:
    page: int
    section: str
    text: str
    kind: str = "text"  # text | table


_MD_H = re.compile(r"^\s{0,3}(#{1,6})\s+(.*)$")
_NUM_H = re.compile(r"^\s*(\d+(?:\.\d+)*[.)-]?|[أ-ي]\)|[٠-٩]+[.)-])\s+(\S.{1,90})$")


def _is_heading(line: str, numbered_ok: bool = True) -> str | None:
    s = line.strip()
    if not s or len(s) > 100:
        return None
    mh = _MD_H.match(s)
    if mh:
        return mh.group(2).strip(" #*")
    if s.endswith((":", "：")) and len(s) < 70 and "|" not in s and len(s.split()) <= 8:
        return s.rstrip(":： ")
    if s.isupper() and len(s.split()) <= 8 and len(s) > 3:
        return s
    mn = _NUM_H.match(s)
    if numbered_ok and mn and not s.endswith((".", "؛", "،")) and len(s.split()) <= 10 and not re.search(r"\d{4}", mn.group(2)):
        return s
    return None


def _known_label(text: str) -> bool:
    from . import facts                      # late import: facts imports this module
    return facts.is_label(text)


def _table_text(rows: list[list[str]]) -> str:
    rows = [[(c or "").strip().replace("\n", " ") for c in r] for r in rows if any((c or "").strip() for c in r)]
    return "\n".join(" | ".join(r) for r in rows)


def _text_segments(text: str, page: int, section: str = "") -> tuple[list[Segment], str]:
    segs, buf, table = [], [], []

    def flush():
        nonlocal buf, table
        if buf:
            segs.append(Segment(page, section, "\n".join(buf).strip()))
            buf = []
        if table:
            segs.append(Segment(page, section, "\n".join(table), "table"))
            table = []

    lines = text.splitlines()
    numbered = [bool(_NUM_H.match(l.strip())) for l in lines]

    def neighbour(i, step):
        j = i + step
        while 0 <= j < len(lines) and not lines[j].strip():
            j += step
        return numbered[j] if 0 <= j < len(lines) else False

    for idx, line in enumerate(lines):
        if line.count("|") >= 2 or " | " in line:
            if re.fullmatch(r"[\s|:\-]+", line):
                continue
            if buf:
                flush()
            table.append(" | ".join(c.strip() for c in line.strip().strip("|").split("|")))
            continue
        if table:
            flush()
        # a numbered line inside a run of numbered lines is a list item, not a heading
        h = _is_heading(line, numbered_ok=not (neighbour(idx, 1) or neighbour(idx, -1)))
        if not h and numbered[idx] and len(line.strip()) <= 70 and _known_label(_NUM_H.match(line.strip()).group(2)):
            h = line.strip()
        if h:
            flush()
            section = h
            continue
        if line.strip():
            buf.append(line.strip())
        elif buf:
            flush()
    flush()
    return [s for s in segs if s.text], section


def decode_bytes(raw: bytes) -> str:
    """Pick the encoding that yields readable text. UTF-16 only with a BOM - without one it 'decodes'
    any even-length file into nonsense."""
    if raw[:3] == b"\xef\xbb\xbf":
        return raw[3:].decode("utf-8", "replace")
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    best, score = "", -1.0
    for enc in ("cp1256", "cp1252", "iso-8859-6", "cp720"):
        try:
            t = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        sc = readability(t)
        if sc > score:
            best, score = t, sc
    return best or raw.decode("latin-1")


def parse_txt(path: Path) -> list[Segment]:
    text = decode_bytes(path.read_bytes())
    segs, section = [], ""
    for i, page in enumerate(text.split("\f"), 1):
        s, section = _text_segments(page, i, section)
        segs += s
    return segs


def parse_docx(path: Path) -> list[Segment]:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d = docx.Document(str(path))
    segs, section, page, buf = [], "", 1, []

    def flush():
        nonlocal buf
        if buf:
            segs.append(Segment(page, section, "\n".join(buf)))
            buf = []

    for child in d.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(child, d)
            text = p.text.strip()
            style = (p.style.name or "").lower() if p.style is not None else ""
            if text and (style.startswith("heading") or style.startswith("title") or "عنوان" in style):
                flush()
                section = text
            elif text:
                h = _is_heading(text) if len(text) < 80 and text.endswith(":") else None
                if h:
                    flush()
                    section = h
                else:
                    buf.append(text)
            if 'w:br w:type="page"' in child.xml or "lastRenderedPageBreak" in child.xml:
                flush()
                page += 1
        elif tag == "tbl":
            flush()
            t = Table(child, d)
            rows = []
            for r in t.rows:
                cells, seen = [], set()
                for c in r.cells:
                    if id(c._tc) in seen:
                        continue
                    seen.add(id(c._tc))
                    cells.append(c.text)
                rows.append(cells)
            txt = _table_text(rows)
            if txt:
                segs.append(Segment(page, section, txt, "table"))
    flush()
    return segs


def _ocr_pdf_page(path: Path, index: int) -> str:
    try:
        import pypdfium2
        import pytesseract
    except ImportError:
        return ""
    if not shutil.which("tesseract"):
        return ""
    pdf = pypdfium2.PdfDocument(str(path))
    img = pdf[index].render(scale=2.5).to_pil()
    try:
        return pytesseract.image_to_string(img, lang="ara+eng")
    except Exception:
        return pytesseract.image_to_string(img)


_BULLET_START = re.compile(r"^\s*(?:[-–—•*▪◦●■✓]|\d{1,2}[.)\-]|[٠-٩]{1,2}[.)\-]|[a-zأ-ي][.)])\s")


def _cell(text: str) -> str:
    """One table cell or run of words as drawn -> readable text."""
    return clean_text(" ".join(visual_to_logical(l) for l in (text or "").split("\n") if l.strip()))


def _pdf_page_lines(page) -> list[dict]:
    """Rebuild the page from positioned words: reading order, table cells kept apart, wrapped lines joined.
    -> [{"top", "text", "table": bool}]"""
    tables = []
    try:
        tables = [t for t in page.find_tables() if t.bbox]
    except Exception:
        tables = []
    out = []
    rest = page
    for t in tables:
        rows = [[_cell(c) for c in r] for r in (t.extract() or [])]
        rows = [r for r in rows if any(r)]
        if not rows or max(len(r) for r in rows) < 2:
            continue
        if sum(has_arabic(c) for r in rows for c in r) * 2 >= sum(bool(c) for r in rows for c in r):
            rows = [r[::-1] for r in rows]            # right-to-left table: first column is on the right
        step = (t.bbox[3] - t.bbox[1]) / max(len(rows), 1)
        for n, r in enumerate(rows):
            out.append({"top": t.bbox[1] + n * step, "text": " | ".join(r), "table": True})
        try:
            rest = rest.outside_bbox(t.bbox)
        except Exception:
            pass
    words = rest.extract_words(x_tolerance=2, y_tolerance=3, keep_blank_chars=False, extra_attrs=["size", "fontname"])
    sizes: dict = {}
    for w in words:
        k = round(w.get("size") or 10, 1)
        sizes[k] = sizes.get(k, 0) + len(w["text"])
    body = max(sizes, key=sizes.get) if sizes else 10
    words.sort(key=lambda w: (round(w["top"]), w["x0"]))
    rows, cur = [], []
    for w in words:
        if cur and abs(w["top"] - cur[-1]["top"]) > max(3, 0.45 * (w.get("size") or 10)):
            rows.append(cur); cur = []
        cur.append(w)
    if cur:
        rows.append(cur)
    width = max((r[-1]["x1"] - r[0]["x0"] for r in ([sorted(x, key=lambda w: w["x0"]) for x in rows] or [[{"x0": 0, "x1": 1}]])), default=1)
    prev = None
    for r in rows:
        r.sort(key=lambda w: w["x0"])
        size = max((w.get("size") or 10) for w in r)
        cells, run = [], [r[0]]
        for a, b in zip(r, r[1:]):
            if b["x0"] - a["x1"] > max(1.6 * size, 14):   # a wide gap = a column boundary (borderless table/form)
                cells.append(run); run = []
            run.append(b)
        cells.append(run)
        parts = [_cell(" ".join(w["text"] for w in c)) for c in cells]
        rtl = has_arabic(" ".join(parts))
        if rtl:
            parts = parts[::-1]
        parts = [x for x in parts if x]
        if not parts:
            continue
        whole = " ".join(parts)
        toks = whole.split()
        if len(toks) >= 4 and sum(len(x) == 1 or x == "|" for x in toks) >= 0.6 * len(toks) and not any(ch.isdigit() for ch in whole):
            continue                                   # overlapping/letter-spaced debris, not a sentence
        bold = all(re.search(r"bold|black|heavy|semibold", (w.get("fontname") or ""), re.I) for w in r)
        one = whole
        short = len(one) <= 90 and len(toks) <= 12 and not one.endswith((".", "؛", "،", ","))
        numbered_title = bool(re.match(r"^[\d٠-٩]+[.)\-]\s", one))
        plain_title = not _BULLET_START.match(one) and ":" not in one and "：" not in one
        if short and ((size >= 1.12 * body and (len(parts) == 1 or not bold)) or (len(parts) == 1 and bold and (plain_title or numbered_title))):
            out.append({"top": r[0]["top"], "text": "## " + one, "table": False, "size": size, "full": False, "head": True,
                        "bold": bold, "plain": " | ".join(parts)})
            prev = None
            continue
        item = {"top": r[0]["top"], "text": " | ".join(parts), "table": len(parts) > 1, "size": size,
                "full": (r[-1]["x1"] - r[0]["x0"]) >= 0.86 * width}
        # a wrapped paragraph or bullet continues on the next line: join it back into one sentence
        if (prev and not prev["table"] and not item["table"] and prev.get("full") and abs(prev.get("size", size) - size) < 0.6
                and 0 < item["top"] - prev["top"] < 1.75 * size and not _BULLET_START.match(item["text"])
                and not prev["text"].rstrip().endswith((":", "："))):
            glue = "" if re.search(r"[A-Za-z]-$", prev["text"].rstrip()) else " "      # a word hyphenated at the line end
            prev["text"] = prev["text"].rstrip() + glue + item["text"]
            prev["top"], prev["full"] = item["top"], item["full"]
            continue
        out.append(item)
        prev = item
    out.sort(key=lambda x: x["top"])
    # rows of a borderless form set in a larger font are not a stack of headings
    i = 0
    while i < len(out):
        j = i
        while (j + 1 < len(out) and out[j].get("head") and out[j + 1].get("head") and not out[j].get("bold") and not out[j + 1].get("bold")
               and abs(out[j]["size"] - out[j + 1]["size"]) < 0.5 and out[j + 1]["top"] - out[j]["top"] < 2.4 * out[j]["size"]):
            j += 1
        if j > i:
            for k in range(i, j + 1):
                out[k]["text"], out[k]["head"] = out[k]["plain"], False
                out[k]["table"] = " | " in out[k]["plain"]
        i = j + 1
    return out


def _pdf_text_plumber(path: Path) -> list[str]:
    import pdfplumber
    pages = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            try:
                pages.append("\n".join(l["text"] for l in _pdf_page_lines(page)))
            except Exception:
                pages.append("")
    return pages


def _pdf_text_basic(path: Path) -> list[str]:
    """Fallback when pdfplumber is not installed: PDFium, then pypdf. Glyph forms and reversed lines are repaired."""
    pages = []
    try:
        import pypdfium2
        pdf = pypdfium2.PdfDocument(str(path))
        pages = [pdf[i].get_textpage().get_text_range() or "" for i in range(len(pdf))]
    except Exception:
        from pypdf import PdfReader
        pages = [(pg.extract_text() or "") for pg in PdfReader(str(path)).pages]
    fixed = []
    for t in pages:
        t = clean_text(t.replace("\r", ""))
        if looks_reversed(t):
            t = "\n".join(clean_text(visual_to_logical(l)) for l in t.split("\n"))
        fixed.append(t)
    return fixed


def _drop_running_lines(pages: list[str]) -> list[str]:
    """Headers, footers and page numbers repeat on every page and are not content."""
    def norm(l):
        return re.sub(r"[\d٠-٩]+", "#", l.strip())
    out = []
    counts: dict = {}
    if len(pages) >= 3:
        for t in pages:
            lines = [l for l in t.split("\n") if l.strip()]
            for l in set(norm(x) for x in lines[:2] + lines[-2:]):
                counts[l] = counts.get(l, 0) + 1
    for t in pages if len(pages) == 2 else []:
        lines = [l for l in t.split("\n") if l.strip()]
        for l in set(norm(x) for x in lines[-1:]):
            counts[l] = counts.get(l, 0) + 1
    repeated = {l for l, c in counts.items() if c >= (2 if len(pages) == 2 else max(3, 0.6 * len(pages)))}
    for t in pages:
        keep = []
        for l in t.split("\n"):
            st = l.strip()
            if norm(l) in repeated:
                continue
            if re.fullmatch(r"(?:page|صفحه|صفحة|ص)?\s*[\d٠-٩]{1,3}\s*(?:(?:of|من|/)\s*[\d٠-٩]{1,3})?", st, re.I) or re.fullmatch(r"[-–—\s]*[\d٠-٩]{1,3}[-–—\s]*", st):
                continue
            keep.append(l)
        out.append("\n".join(keep))
    return out


def parse_pdf(path: Path) -> list[Segment]:
    try:
        pages = _pdf_text_plumber(path)
    except ImportError:
        pages = _pdf_text_basic(path)
        if has_arabic(" ".join(pages)):
            # without the layout reader Arabic comes out with reversed words: refuse rather than store nonsense
            raise ParseError("Reading Arabic PDF files needs the 'pdfplumber' package, which is not installed on the server. "
                             "Run: pip install -r requirements.txt  - then upload the file again.")
    if sum(len(t.strip()) for t in pages) < 20 * max(len(pages), 1) // 2:
        basic = _pdf_text_basic(path)
        if sum(map(len, basic)) > sum(map(len, pages)) and not has_arabic(" ".join(basic)):
            pages = basic
    pages = _drop_running_lines(pages)
    segs, section, empty, broken = [], "", 0, 0
    for i, text in enumerate(pages):
        text = text.strip()
        unreadable = len(text) >= 20 and readability(text) < 0.45
        if len(text) < 20 or unreadable:
            ocr = clean_text(_ocr_pdf_page(path, i))
            if len(ocr) >= 20:
                text = ocr
            elif unreadable:
                broken += 1
                continue
            else:
                empty += 1
                continue
        s, section = _text_segments(text, i + 1, section)
        segs += s
    if not segs and broken:
        raise ParseError("The text inside this PDF cannot be read correctly (its fonts carry no character map), and no OCR "
                         "engine is installed to read it from the page image. Upload the Word version of the document, "
                         "or install Tesseract with Arabic language data (tesseract-ocr, tesseract-ocr-ara).")
    if not segs and empty:
        raise ParseError("This PDF is scanned images and no OCR engine is installed on the server. "
                         "Install Tesseract with Arabic language data (tesseract-ocr, tesseract-ocr-ara) and re-index.")
    return segs


def parse_xlsx(path: Path) -> list[Segment]:
    import openpyxl
    wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
    segs = []
    for i, ws in enumerate(wb.worksheets, 1):
        rows = [["" if c is None else str(c) for c in row] for row in ws.iter_rows(values_only=True)]
        rows = [r for r in rows if any(x.strip() for x in r)]
        for start in range(0, len(rows), 25):  # keep header with every slice
            part = rows[start:start + 25]
            if start and rows:
                part = [rows[0]] + part
            txt = _table_text(part)
            if txt:
                segs.append(Segment(i, ws.title, txt, "table"))
    return segs


def parse_pptx(path: Path) -> list[Segment]:
    from pptx import Presentation
    prs = Presentation(str(path))
    segs = []
    for i, slide in enumerate(prs.slides, 1):
        title = slide.shapes.title.text.strip() if slide.shapes.title is not None and slide.shapes.title.has_text_frame else f"Slide {i}"
        body = []
        for sh in slide.shapes:
            if sh.has_text_frame and sh != slide.shapes.title:
                t = "\n".join(p.text for p in sh.text_frame.paragraphs if p.text.strip())
                if t:
                    body.append(t)
            if getattr(sh, "has_table", False) and sh.has_table:
                txt = _table_text([[c.text for c in r.cells] for r in sh.table.rows])
                if txt:
                    segs.append(Segment(i, title, txt, "table"))
        if body or title:
            segs.append(Segment(i, title, "\n".join([title] + body)))
    return segs


def _convert_legacy(path: Path, target: str) -> Path:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise ParseError(f"Legacy {path.suffix} files need LibreOffice on the server to be converted. "
                         f"Install it, or save the file as .{target} and upload again.")
    out = Path(tempfile.mkdtemp())
    subprocess.run([soffice, "--headless", "--convert-to", target, "--outdir", str(out), str(path)],
                   check=True, capture_output=True, timeout=120)
    res = list(out.glob(f"*.{target}"))
    if not res:
        raise ParseError("LibreOffice could not convert this file.")
    return res[0]


MAGIC = {".pdf": b"%PDF", ".docx": b"PK", ".xlsx": b"PK", ".pptx": b"PK", ".doc": b"\xd0\xcf\x11\xe0", ".xls": b"\xd0\xcf\x11\xe0"}


def validate(path: Path, filename: str):
    ext = Path(filename).suffix.lower()
    head = path.read_bytes()[:8]
    if not head:
        raise ParseError("The file is empty.")
    sig = MAGIC.get(ext)
    if sig and not head.startswith(sig):
        raise ParseError(f"The file content does not match its {ext} extension.")


def parse(path: Path, filename: str) -> list[Segment]:
    """File -> segments of readable text. Every segment is repaired (glyph forms, invisible marks) before use."""
    out = []
    for s in _parse(path, filename):
        s.text, s.section = clean_text(s.text), clean_text(s.section)
        if s.text:
            out.append(s)
    return out


def _parse(path: Path, filename: str) -> list[Segment]:
    ext = Path(filename).suffix.lower()
    validate(path, filename)
    try:
        if ext in (".txt", ".md", ".csv"):
            return parse_txt(path)
        if ext == ".docx":
            return parse_docx(path)
        if ext == ".pdf":
            return parse_pdf(path)
        if ext == ".xlsx":
            return parse_xlsx(path)
        if ext == ".pptx":
            return parse_pptx(path)
        if ext == ".doc":
            return parse_docx(_convert_legacy(path, "docx"))
        if ext == ".xls":
            return parse_xlsx(_convert_legacy(path, "xlsx"))
    except ParseError:
        raise
    except Exception as e:  # corrupt file, encrypted PDF, …
        raise ParseError(f"Could not read this file: {e}") from e
    raise ParseError(f"Unsupported file type {ext}")
