"""Grounded answer generation with citations, plus knowledge tasks (summaries,
extraction, version diff). Document text is always treated as data, never as instructions."""
from __future__ import annotations

import difflib
import re
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from . import facts, retrieval
from .text import detect_language, looks_like_injection, sentences, tokens

MIN_EVIDENCE = 0.5
FOLLOW_UP = re.compile(r"^(و\s?ما|وماذا|ماذا عن|وكم|ومن|ومتى|and\b|what about|how about)|\b(it|its|that one|those|them)\b", re.I)
NOT_FOUND = {"ar": "لم يتم العثور على معلومة موثقة حول هذا الموضوع في وثائق المشروع المتاحة.",
             "en": "No documented information on this topic was found in the available project documents."}


# ---------- evidence units ----------
_BULLET = re.compile(r"^\s*[-–•*▪●]\s+")
_LABEL = re.compile(r"^(.{2,60}?)\s*(?:[:：]| — )\s*\S")
def units_of(chunk: m.DocumentChunk) -> list[str]:
    if chunk.kind == "table":
        lines = [l for l in chunk.text.split("\n") if l.strip()]
        if len(lines) < 2:
            return lines
        rows = [[c.strip() for c in l.split("|")] for l in lines]
        # a form (label | value | label | value) has no header row: read it as label-value pairs
        form = sum(1 for r in rows if facts.is_label(r[0])) >= max(2, len(rows) // 2) or any(ch.isdigit() for ch in " ".join(rows[0]))
        if form:
            out = []
            for cells in rows:
                cells = [c for c in cells if c]
                pairs = [f"{cells[k]}: {cells[k + 1]}" for k in range(0, len(cells) - 1, 2)] if len(cells) % 2 == 0 else []
                out.append("؛ ".join(pairs) if pairs else " — ".join(cells))
            return out
        head = rows[0]
        out = []
        for cells in rows[1:]:
            if len(cells) == len(head) and len(head) > 2:
                out.append("؛ ".join(f"{h}: {c}" for h, c in zip(head, cells) if c and facts.normalize(h).strip(" .") not in facts._SERIAL))
            else:
                out.append(" — ".join(c for c in cells if c))
        return out
    out = []
    for ln in chunk.text.split("\n"):
        ln = _BULLET.sub("", ln).strip()
        out += sentences(ln) if len(ln) > 220 else ([ln] if ln else [])
    return out


def _citation(n: int, hit, snippet: str) -> dict:
    d, c = hit.doc, hit.chunk
    return {"n": n, "document_id": d.id, "document": d.name, "version": c.version, "page": c.page,
            "section": c.section or "", "snippet": snippet[:400], "chunk_id": c.id,
            "doc_date": d.doc_date.isoformat() if d.doc_date else None, "approval_status": d.approval_status,
            "doc_type": d.doc_type}


def answer(db: Session, user: m.User, project_id: int, question: str, ai_settings: dict | None = None,
           history: list[str] | None = None, doc_ids=None, date_from=None, date_to=None,
           versions="current", k: int = 8) -> dict:
    lang = detect_language(question)
    hint = ""
    # a follow-up ("and its end date?", "وماذا عن المخاطر؟") borrows context from the previous question
    if history and (not tokens(question) or FOLLOW_UP.search(question.strip())):
        hint = history[-1]
    hits = retrieval.retrieve(db, user, project_id, question, k=k, doc_ids=doc_ids, date_from=date_from,
                              date_to=date_to, versions=versions, context_hint=hint)
    base = {"question": question, "lang": lang, "retrieved": [
        {"chunk_id": h.chunk.id, "document_id": h.doc.id, "page": h.chunk.page, "score": round(h.score, 3),
         "coverage": round(h.coverage, 2)} for h in hits]}
    from ..ai import llm, llm_tasks
    model_on = llm.is_on(db)
    good = [h for h in hits if h.coverage >= MIN_EVIDENCE]
    if not good and model_on:
        # The wording of the question may differ from the document's. Give the model the few best passages
        # and let it either answer with citations or say NOT_FOUND; its figures are still checked.
        loose = [h for h in hits[:4] if h.coverage >= 0.2 and not h.chunk.flagged]
        ev = [_citation(i + 1, h, h.chunk.text[:700]) for i, h in enumerate(loose)]
        if ev:
            try:
                text = llm_tasks.grounded_answer(db, question, ev, lang, confidential=any((h.doc.confidentiality or 0) >= 2 for h in loose),
                                                 user_id=user.id, project_id=project_id)
            except llm.LLMError:
                text = None
            if text:
                used = sorted({int(x) for x in re.findall(r"\[(\d+)\]", text)})
                remap = {n: i + 1 for i, n in enumerate(used)}
                text = re.sub(r"\[(\d+)\]", lambda mt: f"[{remap[int(mt.group(1))]}]", text)
                cites = [{**ev[n - 1], "n": remap[n]} for n in used]
                return {**base, "grounded": True, "answer": text, "blocks": [{"kind": "documented", "text": text, "by": "llm"}],
                        "citations": cites, "provider": llm.public(db)["model"], "quarantined": 0}
    if not good:
        return {**base, "grounded": False, "answer": NOT_FOUND[lang], "citations": [], "provider": "none",
                "blocks": [{"kind": "not_found", "text": NOT_FOUND[lang]}], "quarantined": 0}

    w = good[0].weights or {}
    w_total = sum(w.values()) or 1.0
    cov_of = lambda toks: sum(w[t] for t in w if t in toks) / w_total
    scored, quarantined = [], 0
    for rank, h in enumerate(good):
        # a chunk whose *section title* answers the question ("Constraints", "Decisions") is relevant
        # as a whole; otherwise each line must carry the question's terms itself
        sec_cov = cov_of(set(tokens(h.chunk.section or "")))
        for i, u in enumerate(units_of(h.chunk)):
            if looks_like_injection(u):
                quarantined += 1  # instruction-like text inside a document is never used or obeyed
                continue
            own = cov_of(set(tokens(u)))
            lab = _LABEL.match(u)
            is_label = bool(lab) and cov_of(set(tokens(lab.group(1)))) >= 0.99  # "Approved budget: 5,000,000"
            if sec_cov >= 0.6 and i < 8:
                scored.append((1 + sec_cov + own * 0.2 - rank * 0.05 - i * 0.001, max(sec_cov, own), u, h, True))
            elif own >= MIN_EVIDENCE:
                scored.append((own + (0.5 if is_label else 0) - rank * 0.02, own, u, h, is_label))
    if any(x[4] for x in scored):  # a direct statement exists: drop lines that merely mention the terms
        scored = [x for x in scored if x[4]]
    if retrieval.TEMPORAL.search(question) and scored:
        # "current / latest": keep only what the most recent dated document says
        dates = [x[3].doc.doc_date for x in scored if x[3].doc.doc_date]
        if dates:
            scored = [x for x in scored if x[3].doc.doc_date in (None, max(dates))]
    scored.sort(key=lambda x: -x[0])
    top = max((x[1] for x in scored), default=0)
    picked, seen = [], set()
    for s_, cov, u, h, _direct in scored:
        key = (h.doc.id, re.sub(r"\W+", "", u)[:80])  # the same fact in two documents is two sources
        if cov < top * 0.75 or key in seen:
            continue
        seen.add(key)
        picked.append((u, h))
        if len(picked) >= 8:
            break
    if not picked:
        return {**base, "grounded": False, "answer": NOT_FOUND[lang], "citations": [], "provider": "none",
                "blocks": [{"kind": "not_found", "text": NOT_FOUND[lang]}], "quarantined": quarantined}

    citations, lines = [], []
    for u, h in picked:
        citations.append(_citation(len(citations) + 1, h, u))
        lines.append(f"• {u} [{len(citations)}]")
    docs_used = {c["document_id"] for c in citations}
    blocks = []
    text, provider_name = None, "local-extractive"
    if model_on:
        try:
            text = llm_tasks.grounded_answer(db, question, citations, lang, confidential=any((h.doc.confidentiality or 0) >= 2 for _, h in picked),
                                             user_id=user.id, project_id=project_id)
        except llm.LLMBlocked as e:
            blocks.append({"kind": "security", "text": ("لم يُرسل المحتوى إلى النموذج اللغوي لأن بعض المصادر سرية؛ الإجابة مستخلصة محلياً." if lang == "ar"
                                                        else "Nothing was sent to the language model because some sources are confidential; the answer was extracted locally.")})
        except llm.LLMError:
            text = None
    if text:
        provider_name = llm.public(db)["model"]
        blocks.insert(0, {"kind": "documented", "text": text, "by": "llm"})
    else:
        intro = "بحسب وثائق المشروع:" if lang == "ar" else "According to the project documents:"
        text = intro + "\n" + "\n".join(lines)
        blocks.insert(0, {"kind": "documented", "text": text})
    if len(docs_used) > 1:
        note = (f"جُمعت هذه الإجابة من {len(docs_used)} وثائق؛ راجع كل مصدر على حدة." if lang == "ar"
                else f"This answer combines {len(docs_used)} documents; check each source.")
        blocks.append({"kind": "inferred", "text": note})
    if retrieval.TEMPORAL.search(question):
        dated = sorted({(c["doc_date"], c["document"], c["approval_status"]) for c in citations if c["doc_date"]}, reverse=True)
        if dated:
            d0 = dated[0]
            blocks.append({"kind": "inferred", "text": (
                f"أحدث وثيقة استُند إليها: «{d0[1]}» بتاريخ {d0[0]} (الحالة: {d0[2]})." if lang == "ar"
                else f"Most recent document used: “{d0[1]}” dated {d0[0]} (status: {d0[2]}).")})
    return {**base, "grounded": True, "answer": "\n\n".join(b["text"] for b in blocks), "blocks": blocks,
            "citations": citations, "provider": provider_name, "quarantined": quarantined}


# ---------- knowledge tasks ----------
def _doc_chunks(db: Session, doc: m.Document, version: int | None = None) -> list[m.DocumentChunk]:
    return list(db.scalars(select(m.DocumentChunk).where(
        m.DocumentChunk.document_id == doc.id, m.DocumentChunk.version == (version or doc.current_version)
    ).order_by(m.DocumentChunk.ordinal)))


def summarize(db: Session, docs: list[m.Document], max_sentences: int = 6) -> dict:
    """Extractive summary: the most central sentences, in document order, each cited."""
    cands = []
    for d in docs:
        for c in _doc_chunks(db, d):
            if c.flagged:
                continue
            for u in units_of(c):
                if 25 <= len(u) <= 400:
                    cands.append((u, d, c))
    freq = Counter(t for u, _, _ in cands for t in set(tokens(u)))
    scored = []
    for i, (u, d, c) in enumerate(cands):
        toks = set(tokens(u))
        if len(toks) < 3:
            continue
        s = sum(freq[t] for t in toks) / (len(toks) ** 0.5)
        if re.search(r"\d", u):
            s *= 1.25  # facts and figures over boilerplate
        scored.append((s, i, u, d, c))
    keep = sorted(sorted(scored, key=lambda x: -x[0])[:max_sentences * max(1, min(len(docs), 2))], key=lambda x: x[1])
    cites = [{"n": n + 1, "document_id": d.id, "document": d.name, "version": c.version, "page": c.page,
              "section": c.section or "", "snippet": u, "chunk_id": c.id,
              "doc_date": d.doc_date.isoformat() if d.doc_date else None, "approval_status": d.approval_status,
              "doc_type": d.doc_type} for n, (_, _, u, d, c) in enumerate(keep)]
    return {"text": "\n".join(f"• {c['snippet']} [{c['n']}]" for c in cites), "citations": cites}


EXTRACT_CONCEPTS = {"decisions": {"decision"}, "actions": {"action", "responsible"}, "risks": {"risk"},
                    "recommendations": {"recommendation"}, "challenges": {"challenge", "delay"},
                    "pending": {"pending"}}
_SECTION_HINT = {"decisions": "decision", "actions": "action", "risks": "risk", "recommendations": "recommendation",
                 "challenges": "challenge", "pending": "pending"}


def extract_items(db: Session, docs: list[m.Document], what: str) -> dict:
    """Lines that state decisions / actions / risks…, found by section title or wording."""
    concepts = EXTRACT_CONCEPTS[what]
    cites = []
    for d in docs:
        for c in _doc_chunks(db, d):
            if c.flagged:
                continue
            in_section = bool(concepts & set(tokens(c.section or "")))
            units = units_of(c)
            for u in units:
                if in_section or (concepts & set(tokens(u)) and len(u) > 20):
                    if len(u) < 6:
                        continue
                    cites.append({"n": len(cites) + 1, "document_id": d.id, "document": d.name, "version": c.version,
                                  "page": c.page, "section": c.section or "", "snippet": u, "chunk_id": c.id,
                                  "doc_date": d.doc_date.isoformat() if d.doc_date else None,
                                  "approval_status": d.approval_status, "doc_type": d.doc_type})
    cites = cites[:40]
    return {"text": "\n".join(f"• {c['snippet']} [{c['n']}]" for c in cites), "citations": cites}


def tables(db: Session, doc: m.Document) -> list[dict]:
    return [{"page": c.page, "section": c.section, "rows": [[x.strip() for x in ln.split("|")] for ln in c.text.split("\n")]}
            for c in _doc_chunks(db, doc) if c.kind == "table"]


def version_diff(db: Session, doc: m.Document, v_old: int, v_new: int) -> dict:
    def lines(v):
        return [u for c in _doc_chunks(db, doc, v) for u in units_of(c)]
    a, b = lines(v_old), lines(v_new)
    added, removed = [], []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag in ("replace", "delete"):
            removed += a[i1:i2]
        if tag in ("replace", "insert"):
            added += b[j1:j2]
    return {"document": doc.name, "from": v_old, "to": v_new, "added": added, "removed": removed,
            "unchanged": len(b) - len(added)}
