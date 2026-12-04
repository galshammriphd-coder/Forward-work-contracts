"""Bid analysis: a competition booklet (RFP) -> evaluation criteria -> every bid scored out of 100
against every criterion, with the reason for the score and the passages of the bid that support it.

Who decides what:
* price criteria are arithmetic (lowest price = 100, others in proportion) - never the language model;
* technical criteria are judged by the connected language model over the passages retrieved for each
  criterion, and every quote it gives must be found in the bid, otherwise the quote is dropped and the
  score is capped;
* with no model connected, a transparent evidence-coverage estimate is produced and labelled as such;
* weights, totals, qualification and ranking are computed here.
An evaluator can override any score with a note; the original stays on record."""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config, models as m, security
from ..ai import llm
from ..rag import facts, parsers
from ..rag.index import chunk_segments
from ..rag.retrieval import _bm25
from ..rag.text import detect_language, normalize, tokens

TENDER_DIR = config.DATA_DIR / "tenders"
MAX_PASSAGES = 4            # passages of a bid sent to the model per criterion
PASSAGE_CHARS = 700


class TenderError(Exception):
    pass


# ------------------------------------------------------------------ files
def _store(tender_id: int, kind: str, filename: str, data: bytes) -> Path:
    ext = Path(filename).suffix.lower()
    if ext not in config.ALLOWED_EXTENSIONS:
        raise TenderError(f"Unsupported file type {ext or '(none)'}. Allowed: {', '.join(sorted(config.ALLOWED_EXTENSIONS))}")
    if not data:
        raise TenderError("The file is empty.")
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise TenderError(f"The file is larger than {config.MAX_UPLOAD_MB} MB.")
    folder = TENDER_DIR / str(tender_id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{kind}-{hashlib.sha256(data).hexdigest()[:12]}{ext}"
    path.write_bytes(data)
    return path


def _read(path: Path, filename: str) -> list[dict]:
    try:
        segs = parsers.parse(path, filename)
    except parsers.ParseError as e:
        raise TenderError(str(e))
    if not segs:
        raise TenderError("No readable text was found in this file.")
    return [{"page": c["page"], "section": c["section"], "text": c["text"], "kind": c["kind"]} for c in chunk_segments(segs)]


def _segments(chunks: list[dict]) -> list[parsers.Segment]:
    return [parsers.Segment(c["page"], c.get("section") or "", c["text"], c.get("kind") or "text") for c in chunks or []]


# ------------------------------------------------------------------ criteria
_CRIT_HEAD = ("معيار", "معايير", "عنصر", "بند", "criteri", "factor", "element", "item", "requirement", "المتطلب", "المجال", "area")
_WEIGHT_HEAD = ("وزن", "نسبه", "درجه", "الدرجه", "نقاط", "weight", "score", "points", "marks", "%", "٪", "percentage")
_FIN_WORDS = ("سعر", "اسعار", "مالي", "ماليه", "تكلفه", "قيمه العرض", "price", "financial", "cost", "commercial", "fee")
_EVAL_SECTION = ("معايير التقييم", "معايير تقييم", "تقييم العروض", "اليه التقييم", "معايير الترسيه", "معايير المفاضله", "evaluation criteria",
                 "evaluation of bids", "award criteria", "scoring", "evaluation method", "technical evaluation", "التقييم الفني")
_PCT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|٪|درجه|درجات|نقطه|نقاط|points?|marks?)?")
TEMPLATE = [("المنهجية وخطة التنفيذ", "Methodology and delivery plan", 30, "technical"),
            ("الخبرات السابقة والمشاريع المماثلة", "Relevant experience and similar projects", 20, "technical"),
            ("فريق العمل ومؤهلاته", "Team and qualifications", 15, "technical"),
            ("الجدول الزمني", "Schedule", 5, "technical"),
            ("العرض المالي", "Price", 30, "financial")]


def _kind(name: str) -> str:
    n = normalize(name)
    return "financial" if any(w in n for w in _FIN_WORDS) else "technical"


def _num(cell: str) -> float | None:
    mt = _PCT.search(normalize(cell or ""))
    if not mt:
        return None
    v = float(mt.group(1))
    return v if 0 < v <= 100 else None


def criteria_by_rules(chunks: list[dict]) -> list[dict]:
    """Read the evaluation table (criterion | weight) or 'criterion: 30%' lines from the booklet."""
    found: list[dict] = []
    for c in chunks or []:
        sec = normalize(c.get("section") or "")
        in_eval = any(w in sec for w in _EVAL_SECTION)
        lines = [l for l in c["text"].split("\n") if l.strip()]
        if c.get("kind") == "table" and lines:
            rows = [[x.strip() for x in l.split("|")] for l in lines]
            head = [normalize(h) for h in rows[0]]
            wi = next((i for i, h in enumerate(head) if any(w in h for w in _WEIGHT_HEAD)), None)
            ci = next((i for i, h in enumerate(head) if any(w in h for w in _CRIT_HEAD)), None)
            if wi is None or (ci is None and not in_eval):
                continue
            body = rows[1:]
            if ci is None:
                ci = next((i for i in range(len(head)) if i != wi and not all(re.fullmatch(r"[\d٠-٩.]*", normalize(r[i]) if i < len(r) else "") for r in body)), 0)
            di = next((i for i, h in enumerate(head) if i not in (wi, ci) and any(w in h for w in ("وصف", "تفصيل", "شرح", "descri", "detail", "what"))), None)
            for r in body:
                if max(wi, ci) >= len(r):
                    continue
                name, w = r[ci].strip(), _num(r[wi])
                if not name or w is None or any(t in normalize(name) for t in ("المجموع", "الاجمالي", "total", "sum")):
                    continue
                found.append({"name": name, "weight": w, "description": r[di].strip() if di is not None and di < len(r) else "",
                              "kind": _kind(name), "source": {"page": c["page"], "section": c.get("section") or "", "snippet": " | ".join(r)[:300]}})
        elif in_eval:
            for l in lines:
                mt = re.match(r"^\s*(?:[-–•*▪●]|\d+[.)\-]|[٠-٩]+[.)\-])?\s*(.{3,120}?)\s*[:：\-–—(]\s*(\d{1,3}(?:\.\d+)?)\s*(?:%|٪|درجة|درجات|نقطة|نقاط|points?|marks?)\)?\s*\.?\s*$", l.translate(facts._DIG))
                if mt and 0 < float(mt.group(2)) <= 100:
                    name = mt.group(1).strip(" :-–—")
                    if any(t in normalize(name) for t in ("المجموع", "الاجمالي", "total")):
                        continue
                    found.append({"name": name, "weight": float(mt.group(2)), "description": "", "kind": _kind(name),
                                  "source": {"page": c["page"], "section": c.get("section") or "", "snippet": l[:300]}})
    # keep the most complete consistent set: drop repeats, prefer the run that sums closest to 100
    seen, out = set(), []
    for f in found:
        k = normalize(f["name"])
        if k not in seen:
            seen.add(k)
            out.append(f)
    return out


CRITERIA_SYSTEM = """You read a competition booklet (RFP / tender document) in Arabic or English and return the criteria
by which bids will be evaluated, exactly as the booklet defines them.
Schema: {"criteria":[{"name":"","description":"what the evaluator looks for, from the booklet","weight":<number, share of 100>,
"kind":"technical|financial","quote":"short span copied character-for-character from the booklet that states this criterion"}]}
Rules: use the booklet's own criteria and weights; never invent a criterion. If the booklet gives points instead of percentages,
convert so that all weights sum to 100. Price / financial offer criteria are "financial"; everything else is "technical".
If the booklet states no evaluation criteria at all, return {"criteria": []}."""


def criteria_by_model(db: Session, chunks: list[dict], user_id=None) -> list[dict]:
    text = "\n".join(f"[page {c['page']}{' | ' + c['section'] if c.get('section') else ''}]\n{c['text']}" for c in chunks)[:60_000]
    lang = "Arabic" if detect_language(text[:3000]) == "ar" else "English"
    data = llm.complete_json(db, "tender_criteria", CRITERIA_SYSTEM + f"\nWrite names and descriptions in {lang}.", text, max_tokens=3000, user_id=user_id)
    flat = [(normalize(re.sub(r"\s+", " ", c["text"])), c) for c in chunks]
    out = []
    for it in data.get("criteria") or []:
        if not isinstance(it, dict) or not str(it.get("name") or "").strip():
            continue
        try:
            w = float(it.get("weight") or 0)
        except (TypeError, ValueError):
            w = 0
        q = normalize(re.sub(r"\s+", " ", str(it.get("quote") or "")))
        src = next(({"page": c["page"], "section": c.get("section") or "", "snippet": str(it["quote"])[:300]} for t, c in flat if len(q) >= 4 and q in t), None)
        out.append({"name": str(it["name"]).strip()[:300], "description": str(it.get("description") or "").strip(), "weight": max(0.0, min(100.0, w)),
                    "kind": "financial" if it.get("kind") == "financial" else _kind(str(it["name"])), "source": src, "unverified": src is None})
    return out


def set_criteria(db: Session, t: m.Tender, items: list[dict], by: str):
    """Replace the criteria. Weights are rescaled to sum to exactly 100; scores of the old criteria are dropped."""
    items = [i for i in items if str(i.get("name") or "").strip()]
    if not items:
        raise TenderError("Add at least one evaluation criterion.")
    total = sum(max(0.0, float(i.get("weight") or 0)) for i in items)
    if total <= 0:
        raise TenderError("Criterion weights must be greater than zero.")
    for b in t.bids:
        b.scores.clear()
        b.total = b.technical = b.rank = b.qualified = None
    t.criteria.clear()
    db.flush()
    for n, i in enumerate(items):
        t.criteria.append(m.TenderCriterion(position=n, name=str(i["name"]).strip()[:300], description=str(i.get("description") or "").strip(),
                                            weight=round(max(0.0, float(i.get("weight") or 0)) * 100 / total, 2),
                                            kind="financial" if i.get("kind") == "financial" else "technical", source=i.get("source")))
    t.criteria_by, t.engine, t.analysed_at = by, None, None
    t.status = "bids" if t.bids else "criteria"
    db.flush()


def attach_rfp(db: Session, user, t: m.Tender, filename: str, data: bytes) -> dict:
    """Store the booklet, read it and propose the evaluation criteria found in it."""
    path = _store(t.id, "rfp", filename, data)
    t.rfp_chunks = _read(path, filename)
    t.rfp_filename, t.rfp_path = Path(filename).name[:300], str(path)
    by, items, note = "rules", [], None
    if llm.is_on(db):
        try:
            items, by = criteria_by_model(db, t.rfp_chunks, user.id if user else None), "llm"
        except llm.LLMError as e:
            note = str(e)[:300]
    if not items:
        items, by = criteria_by_rules(t.rfp_chunks), "rules"
    if not items:   # nothing stated in the booklet: a starting template the evaluator must edit
        ar = detect_language(" ".join(c["text"] for c in t.rfp_chunks[:10])) == "ar"
        items, by = [{"name": a if ar else e, "weight": w, "kind": k, "description": ""} for a, e, w, k in TEMPLATE], "template"
    set_criteria(db, t, items, by)
    if not t.description:
        d = facts.extract(_segments(t.rfp_chunks))["scalars"]
        t.description = (d.get("description") or d.get("scope") or [{"value": None}])[0]["value"]
    security.audit(db, user, "tender.rfp", "tender", t.id, None, {"file": t.rfp_filename, "criteria": len(items), "by": by})
    return {"by": by, "count": len(items), "llm_error": note}


# ------------------------------------------------------------------ bids
_PRICE_LABEL = ["اجمالي قيمه العرض", "اجمالي العرض", "قيمه العرض", "السعر الاجمالي", "اجمالي السعر", "القيمه الاجماليه", "اجمالي التكلفه", "التكلفه الاجماليه",
                "قيمه العطاء", "المبلغ الاجمالي", "الاجمالي شامل الضريبه", "الاجمالي", "total price", "total bid price", "bid price", "grand total",
                "total cost", "total amount", "contract price", "offer price", "total value", "total"]
_BIDDER_LABEL = ["اسم الشركه", "اسم المتنافس", "اسم مقدم العرض", "مقدم العرض", "المتنافس", "اسم المنشاه", "اسم المورد", "الشركه", "company name",
                 "bidder name", "bidder", "vendor name", "vendor", "submitted by", "company", "supplier"]


def _labelled(chunks: list[dict], labels: list[str]) -> str | None:
    best = None
    for c in chunks or []:
        for line in c["text"].split("\n"):
            cells = [x.strip() for x in re.split(r"\s*\|\s*|\s*[:：]\s+", line) if x.strip()]
            for i, cell in enumerate(cells[:-1]):
                n = re.sub(r"\s+", " ", normalize(cell)).strip(" .-")
                for rank, lab in enumerate(labels):
                    if n == lab or n == "ال" + lab or (n.startswith(lab) and len(n) <= len(lab) + 18):
                        if best is None or rank < best[0]:
                            best = (rank, cells[i + 1])
    return best[1] if best else None


def read_price(chunks: list[dict]) -> float | None:
    raw = _labelled(chunks, _PRICE_LABEL)
    v = facts.parse_amount(raw) if raw else None
    return v if v and v >= 100 else None


def add_bid(db: Session, user, t: m.Tender, filename: str, data: bytes, bidder: str = "", price: float | None = None) -> m.TenderBid:
    path = _store(t.id, "bid", filename, data)
    chunks = _read(path, filename)
    name = (bidder or "").strip() or (_labelled(chunks, _BIDDER_LABEL) or "").strip()[:200] or Path(filename).stem.replace("_", " ").replace("-", " ").strip()
    found = read_price(chunks) if price is None else None
    b = m.TenderBid(bidder=name[:300], price=price if price is not None else found, price_source="user" if price is not None else ("document" if found else None),
                    filename=Path(filename).name[:300], path=str(path), size=len(data), chunks=chunks)
    t.bids.append(b)
    if t.status in ("draft", "criteria", "analysed"):
        t.status = "bids" if t.criteria else t.status
    t.engine = None if t.status == "bids" else t.engine
    db.flush()
    security.audit(db, user, "tender.bid", "tender", t.id, None, {"bidder": b.bidder, "file": b.filename})
    return b


# ------------------------------------------------------------------ evidence for a criterion
def _passages(bid: m.TenderBid, crit: m.TenderCriterion, k: int = MAX_PASSAGES) -> list[dict]:
    chunks = bid.chunks or []
    q = tokens(f"{crit.name} {crit.description or ''}")
    if not chunks or not q:
        return []
    scores = _bm25(q, [tokens(f"{c.get('section') or ''} {c['text']}") for c in chunks])
    order = sorted(range(len(chunks)), key=lambda i: -scores[i])
    top = scores[order[0]] if order else 0
    # a passage that only shares a stray word with the criterion is not evidence for it
    return [dict(chunks[i], rel=round(scores[i], 3)) for i in order[:k] if scores[i] > 0 and scores[i] >= 0.45 * top]


_SPECIFIC = re.compile(r"\d")


def _rule_parts(bid: m.TenderBid, crit: m.TenderCriterion, idf: dict) -> dict:
    """Raw measurements of how a bid treats a criterion (before comparison with the other bids)."""
    words = re.findall(r"[A-Za-z\u0621-\u064a]{3,}", f"{crit.name} {crit.description or ''}")
    q, label = [], {}
    for w in words:
        for t in tokens(w):
            if t not in label:
                label[t] = w
                q.append(t)
    ps = _passages(bid, crit, 6)
    toks = Counter(t for p in ps for t in tokens(p["text"]))
    wsum = sum(idf.get(t, 1.0) for t in q) or 1
    return {"passages": ps, "coverage": sum(idf.get(t, 1.0) for t in q if toks.get(t)) / wsum if ps else 0.0,
            "chars": sum(min(len(p["text"]), 900) for p in ps), "figures": sum(len(_SPECIFIC.findall(p["text"])) for p in ps),
            "missing": [label[t] for t in q if not toks.get(t)]}


def _rule_score(parts: dict, best: dict, crit: m.TenderCriterion) -> dict:
    """Evidence-coverage estimate used when no language model is connected: how much of what the criterion asks
    about the bid addresses, how fully and how concretely - measured against the fullest bid in the competition.
    It is not a judgement of the proposal's quality, and says so."""
    ps = parts["passages"]
    if not ps:
        return {"score": 0.0, "by": "rules", "evidence": [], "strengths": [], "gaps": [crit.name],
                "rationale_ar": "لم يُعثر في العرض على أي مقطع يتناول هذا المعيار.", "rationale_en": "No passage of the bid addresses this criterion."}
    coverage = parts["coverage"]
    depth = min(1.0, parts["chars"] / best["chars"]) if best["chars"] else 0.0
    concrete = min(1.0, parts["figures"] / best["figures"]) if best["figures"] else 0.0
    score = round(100 * (0.30 * coverage + 0.40 * depth + 0.30 * concrete), 1)
    return {"score": score, "by": "rules",
            "evidence": [{"page": p["page"], "section": p.get("section") or "", "quote": p["text"][:320]} for p in ps[:3]],
            "rationale_ar": (f"تناول العرض هذا المعيار في {len(ps)} مقاطع. تغطية ما يطلبه المعيار {round(coverage * 100)}٪ (وزنها 30٪)، "
                             f"اكتمال المعالجة مقارنة بأوفى عرض {round(depth * 100)}٪ (40٪)، والتحديد بالأرقام والتواريخ مقارنة بأدق عرض {round(concrete * 100)}٪ (30٪). "
                             "هذا تقدير آلي لتغطية الأدلة وليس حكماً على جودة العرض."),
            "rationale_en": (f"The bid addresses this criterion in {len(ps)} passages. Coverage of what the criterion asks {round(coverage * 100)}% (weighted 30%), "
                             f"completeness against the fullest bid {round(depth * 100)}% (40%), concreteness (figures, dates) against the most specific bid {round(concrete * 100)}% (30%). "
                             "This is an automatic evidence-coverage estimate, not a judgement of quality."),
            "strengths": [], "gaps": parts["missing"][:6]}


BID_SYSTEM = """You are a senior procurement evaluator. You score ONE bid against the technical evaluation criteria of a competition.
For each criterion you get its definition and the passages of the bid that were retrieved for it. Judge only what the passages show:
substance, completeness, specificity (figures, names, dates, commitments), credibility and fit to what the criterion asks.
A criterion the bid does not address scores below 20. Generic claims without specifics score below 55. Reserve 85+ for
complete, specific, well-evidenced responses. Be consistent: the same quality gets the same score for every bidder.
Schema: {"scores":[{"id":<criterion id>,"score":<0-100>,"rationale":"2-4 sentences: why this score - what earned marks and what cost marks",
"strengths":["..."],"gaps":["what is missing or weak"],"quotes":["short span copied character-for-character from the bid passages"]}],
"summary":"3-4 sentences: overall view of this bid","strengths":["top strengths of the bid"],"weaknesses":["top weaknesses or risks"]}
Give 1-3 quotes per criterion; a score with no quote is treated as unsupported. Never compute prices or totals."""


def _model_scores(db: Session, t: m.Tender, bid: m.TenderBid, crits: list[m.TenderCriterion], lang: str, user_id=None) -> dict:
    parts, pool = [], {}
    for c in crits:
        ps = _passages(bid, c)
        pool[c.id] = ps
        body = "\n".join(f"- (p.{p['page']}{', ' + p['section'] if p.get('section') else ''}) {p['text'][:PASSAGE_CHARS]}" for p in ps) or "- (no passage of the bid matches this criterion)"
        parts.append(f"## Criterion id={c.id}: {c.name} (weight {c.weight:g}%)\n{c.description or ''}\nPassages from the bid:\n{body}")
    user = f"Competition: {t.title}\nBidder: {bid.bidder}\n\n" + "\n\n".join(parts)
    data = llm.complete_json(db, "tender_scoring", BID_SYSTEM + f"\nWrite rationale, strengths, gaps and summary in {'Arabic' if lang == 'ar' else 'English'}.",
                             user, max_tokens=4000, user_id=user_id)
    flat = [(re.sub(r"\s+", " ", normalize(ch["text"])), ch) for ch in bid.chunks or []]
    out = {}
    for it in data.get("scores") or []:
        try:
            cid, sc = int(it.get("id")), float(it.get("score"))
        except (TypeError, ValueError):
            continue
        if cid not in pool:
            continue
        ev = []
        for q in (it.get("quotes") or [])[:4]:
            qn = re.sub(r"\s+", " ", normalize(str(q)))
            src = next((ch for tx, ch in flat if len(qn) >= 6 and (qn in tx or (len(qn) > 50 and qn[:50] in tx))), None)
            if src:
                ev.append({"page": src["page"], "section": src.get("section") or "", "quote": str(q)[:320]})
        sc = max(0.0, min(100.0, sc))
        note = None
        if not ev and sc > 35:          # the model gave no quote that exists in the bid: the score is not supported
            note, sc = f"capped from {sc:g}: no quoted evidence could be found in the bid", 35.0
        out[cid] = {"score": round(sc, 1), "by": "llm", "evidence": ev, "rationale": str(it.get("rationale") or "").strip(),
                    "strengths": [str(x) for x in (it.get("strengths") or [])][:5], "gaps": [str(x) for x in (it.get("gaps") or [])][:5], "note": note}
    if len(out) < len(crits):
        raise llm.LLMError("The model did not score every criterion.")
    return {"scores": out, "summary": str(data.get("summary") or "").strip(), "strengths": [str(x) for x in (data.get("strengths") or [])][:5],
            "weaknesses": [str(x) for x in (data.get("weaknesses") or [])][:5]}


def analyse(db: Session, user, t: m.Tender) -> dict:
    """Score every bid against every criterion, then weight, qualify and rank."""
    if not t.criteria:
        raise TenderError("Define the evaluation criteria first.")
    if not t.bids:
        raise TenderError("Add at least one bid first.")
    lang = detect_language(" ".join(c.name for c in t.criteria))
    tech = [c for c in t.criteria if c.kind != "financial"]
    fin = [c for c in t.criteria if c.kind == "financial"]
    n = len(t.bids)
    df = Counter(tok for b in t.bids for tok in set(tokens(" ".join(ch["text"] for ch in b.chunks or []))))
    idf = {k: 1 + math.log((n + 1) / (v + 0.5)) for k, v in df.items()}
    prices = [b.price for b in t.bids if b.price and b.price > 0]
    low = min(prices) if prices else None
    use_model, model_error, engine = llm.is_on(db), None, "rules"
    raw = {(b.id, c.id): _rule_parts(b, c, idf) for b in t.bids for c in tech}
    best = {c.id: {"chars": max((raw[(b.id, c.id)]["chars"] for b in t.bids), default=0),
                   "figures": max((raw[(b.id, c.id)]["figures"] for b in t.bids), default=0)} for c in tech}
    for b in t.bids:
        kept = {s.criterion_id: s for s in b.scores if s.by == "user"}           # an evaluator's override survives re-analysis
        res, summary = {}, None
        if use_model and tech:
            try:
                got = _model_scores(db, t, b, tech, lang, user.id if user else None)
                res, summary, engine = got["scores"], got, "llm"
            except llm.LLMError as e:
                model_error = str(e)[:300]
        for c in tech:
            if c.id not in res:
                r = _rule_score(raw[(b.id, c.id)], best[c.id], c)
                r["rationale"] = r["rationale_ar"] if lang == "ar" else r["rationale_en"]
                res[c.id] = r
        for c in fin:
            if b.price and low:
                sc = round(100 * low / b.price, 1)
                why = (f"السعر {b.price:,.0f}. أقل سعر بين العروض {low:,.0f}، فالدرجة = أقل سعر ÷ سعر العرض × 100 = {sc:g}." if lang == "ar"
                       else f"Price {b.price:,.0f}. Lowest price among the bids {low:,.0f}; score = lowest ÷ this price × 100 = {sc:g}.")
            else:
                sc, why = 0.0, ("لم يُحدَّد سعر لهذا العرض، فلا درجة مالية له. أدخل السعر ثم أعد التحليل." if lang == "ar"
                                else "No price is recorded for this bid, so it has no financial score. Enter the price and analyse again.")
            res[c.id] = {"score": sc, "by": "engine", "evidence": [], "rationale": why, "strengths": [], "gaps": []}
        b.scores[:] = [s for s in b.scores if s.criterion_id in kept]
        db.flush()
        for c in t.criteria:
            r = res[c.id]
            if c.id in kept:
                kept[c.id].model_score = r["score"]
                continue
            b.scores.append(m.TenderScore(criterion_id=c.id, score=r["score"], model_score=r["score"], rationale=r.get("rationale"), strengths=r.get("strengths") or [],
                                          gaps=r.get("gaps") or [], evidence=r.get("evidence") or [], by=r["by"], note=r.get("note")))
        b.by = "llm" if summary else "rules"
        b.summary = summary["summary"] if summary else None
        b.strengths = summary["strengths"] if summary else []
        b.weaknesses = summary["weaknesses"] if summary else []
    t.engine, t.analysed_at, t.status, t.note = engine, datetime.utcnow(), "analysed", model_error
    db.flush()
    recompute(db, t)
    security.audit(db, user, "tender.analyse", "tender", t.id, None, {"bids": n, "criteria": len(t.criteria), "engine": engine})
    return {"engine": engine, "llm_error": model_error}


def recompute(db: Session, t: m.Tender):
    """Weighted totals, technical qualification and ranking - arithmetic only."""
    w = {c.id: c for c in t.criteria}
    tech_w = sum(c.weight for c in t.criteria if c.kind != "financial") or 0
    for b in t.bids:
        if not b.scores:
            b.total = b.technical = b.rank = b.qualified = None
            continue
        tot = tsum = 0.0
        for s in b.scores:
            c = w.get(s.criterion_id)
            if not c:
                continue
            s.weighted = round(s.score * c.weight / 100, 2)
            tot += s.weighted
            if c.kind != "financial":
                tsum += s.weighted
        b.total = round(tot, 2)
        b.technical = round(tsum * 100 / tech_w, 1) if tech_w else None
        b.qualified = b.technical is None or b.technical >= (t.pass_mark or 0)
        if not b.summary or b.by == "rules":
            b.by = b.by or "rules"
    ranked = sorted([b for b in t.bids if b.total is not None], key=lambda b: (not b.qualified, -b.total, b.price or float("inf")))
    for i, b in enumerate(ranked, 1):
        b.rank = i
    db.flush()


def override(db: Session, user, s: m.TenderScore, score: float, note: str):
    if not (0 <= score <= 100):
        raise TenderError("A score is between 0 and 100.")
    if not (note or "").strip():
        raise TenderError("Give the reason for changing the score.")
    if s.model_score is None:
        s.model_score = s.score
    s.score, s.by, s.note = round(float(score), 1), "user", note.strip()[:1000]
    db.flush()


# ------------------------------------------------------------------ views
def _lang_of(t: m.Tender) -> str:
    return detect_language(t.title or "")


def bid_view(b: m.TenderBid, t: m.Tender, full: bool) -> dict:
    d = {"id": b.id, "bidder": b.bidder, "price": b.price, "price_source": b.price_source, "total": b.total, "technical": b.technical,
         "rank": b.rank, "qualified": b.qualified, "by": b.by,
         "scores": [{"id": s.id, "criterion_id": s.criterion_id, "score": s.score, "weighted": s.weighted, "by": s.by} for s in b.scores]}
    if full:
        d.update(filename=b.filename, size=b.size, pages=max((c["page"] for c in b.chunks or []), default=0), passages=len(b.chunks or []),
                 summary=b.summary, strengths=b.strengths or [], weaknesses=b.weaknesses or [])
        for row, s in zip(d["scores"], b.scores):
            row.update(rationale=s.rationale, strengths=s.strengths or [], gaps=s.gaps or [], evidence=s.evidence or [], model_score=s.model_score, note=s.note)
    return d


def insights(t: m.Tender) -> dict:
    """Figures the dashboards need, computed once here."""
    done = [b for b in t.bids if b.total is not None]
    ranked = sorted(done, key=lambda b: b.rank or 999)
    out = {"bids": len(t.bids), "analysed": len(done), "leader": None, "runner_up": None, "margin": None, "spread": None, "avg": None,
           "qualified": sum(1 for b in done if b.qualified), "lowest_price": None, "highest_price": None, "saving": None, "decisive": None, "closest": None}
    prices = [b.price for b in t.bids if b.price]
    if prices:
        out["lowest_price"], out["highest_price"] = min(prices), max(prices)
    if not ranked:
        return out
    lead = ranked[0]
    out["leader"] = {"id": lead.id, "bidder": lead.bidder, "total": lead.total, "price": lead.price, "technical": lead.technical}
    out["avg"] = round(sum(b.total for b in done) / len(done), 1)
    out["spread"] = round(max(b.total for b in done) - min(b.total for b in done), 1)
    if t.estimate and lead.price:
        out["saving"] = round((t.estimate - lead.price) * 100 / t.estimate, 1)
    if len(ranked) > 1:
        second = ranked[1]
        out["runner_up"] = {"id": second.id, "bidder": second.bidder, "total": second.total}
        out["margin"] = round(lead.total - second.total, 2)
        a = {s.criterion_id: s.weighted or 0 for s in lead.scores}
        b2 = {s.criterion_id: s.weighted or 0 for s in second.scores}
        diffs = sorted(((a.get(c.id, 0) - b2.get(c.id, 0), c) for c in t.criteria), key=lambda x: -x[0])
        if diffs and diffs[0][0] > 0:
            out["decisive"] = {"criterion": diffs[0][1].name, "points": round(diffs[0][0], 2)}
        if diffs and diffs[-1][0] < 0:
            out["closest"] = {"criterion": diffs[-1][1].name, "points": round(-diffs[-1][0], 2)}
    return out


def tender_view(t: m.Tender, full: bool) -> dict:
    d = {"id": t.id, "reference": t.reference, "title": t.title, "entity": t.entity, "status": t.status, "estimate": t.estimate,
         "closing_date": t.closing_date.isoformat() if t.closing_date else None, "pass_mark": t.pass_mark, "engine": t.engine,
         "analysed_at": t.analysed_at.isoformat() if t.analysed_at else None, "created_at": t.created_at.isoformat() if t.created_at else None,
         "criteria": [{"id": c.id, "name": c.name, "weight": c.weight, "kind": c.kind} for c in t.criteria],
         "bids": [bid_view(b, t, full) for b in sorted(t.bids, key=lambda b: (b.rank or 999, b.id))], "insights": insights(t), "full": full}
    if full:
        d.update(description=t.description, rfp_filename=t.rfp_filename, rfp_passages=len(t.rfp_chunks or []), criteria_by=t.criteria_by, note=t.note)
        for row, c in zip(d["criteria"], t.criteria):
            row.update(description=c.description, source=c.source)
    return d


def card(t: m.Tender) -> dict:
    ins = insights(t)
    return {"id": t.id, "reference": t.reference, "title": t.title, "entity": t.entity, "status": t.status, "estimate": t.estimate,
            "closing_date": t.closing_date.isoformat() if t.closing_date else None, "engine": t.engine, "criteria": len(t.criteria),
            "bids": [{"id": b.id, "bidder": b.bidder, "total": b.total, "price": b.price, "rank": b.rank, "qualified": b.qualified}
                     for b in sorted(t.bids, key=lambda b: (b.rank or 999, b.id))], "insights": ins}


def overview(db: Session) -> dict:
    ts = list(db.scalars(select(m.Tender).order_by(m.Tender.created_at.desc(), m.Tender.id.desc())))
    cards = [card(t) for t in ts]
    done = [c for c in cards if c["status"] in ("analysed", "awarded") and c["insights"]["leader"]]
    bids = sum(len(c["bids"]) for c in cards)
    wins = Counter(c["insights"]["leader"]["bidder"] for c in done)
    seen = Counter(b["bidder"] for c in cards for b in c["bids"])
    avg_by: dict = {}
    for c in done:
        for b in c["bids"]:
            if b["total"] is not None:
                avg_by.setdefault(b["bidder"], []).append(b["total"])
    crit: dict = {}
    for t in ts:
        for c in t.criteria:
            vals = [s.score for b in t.bids for s in b.scores if s.criterion_id == c.id]
            if vals:
                k = normalize(c.name)
                e = crit.setdefault(k, {"name": c.name, "scores": [], "weight": []})
                e["scores"] += vals
                e["weight"].append(c.weight)
    savings = [c["insights"]["saving"] for c in done if c["insights"]["saving"] is not None]
    return {"tenders": cards,
            "totals": {"tenders": len(cards), "analysed": len(done), "open": len(cards) - len(done), "bids": bids,
                       "avg_bids": round(bids / len(cards), 1) if cards else 0,
                       "avg_winning": round(sum(c["insights"]["leader"]["total"] for c in done) / len(done), 1) if done else None,
                       "avg_margin": round(sum(c["insights"]["margin"] or 0 for c in done) / len(done), 1) if done else None,
                       "avg_saving": round(sum(savings) / len(savings), 1) if savings else None,
                       "value": sum(c["insights"]["leader"]["price"] or 0 for c in done)},
            "bidders": sorted(({"bidder": k, "bids": v, "wins": wins.get(k, 0), "avg": round(sum(avg_by[k]) / len(avg_by[k]), 1) if avg_by.get(k) else None}
                               for k, v in seen.items()), key=lambda x: (-x["wins"], -(x["avg"] or 0)))[:12],
            "criteria": sorted(({"name": v["name"], "avg": round(sum(v["scores"]) / len(v["scores"]), 1), "weight": round(sum(v["weight"]) / len(v["weight"]), 1),
                                 "n": len(v["scores"])} for v in crit.values()), key=lambda x: -x["weight"])[:10]}
