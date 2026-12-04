"""Rule-based fact extraction from parsed documents (Arabic + English).
Used by charter analysis and by document comparison. Every fact keeps its source."""
from __future__ import annotations

import re
from datetime import date

from .parsers import Segment
from .text import normalize

SCALAR = {
    "name": ["مسمي المشروع", "اسم المبادره", "عنوان المبادره", "initiative name", "اسم المشروع", "عنوان المشروع", "project name", "project title"],
    "code": ["الرقم المرجعي", "رمز المبادره", "project number", "project no", "project ref", "رمز المشروع", "رقم المشروع", "project id", "project code"],
    "description": ["نبذه عن المشروع", "نبذه مختصره", "وصف مختصر", "ملخص المشروع", "الملخص التنفيذي", "تعريف المشروع", "نبذه", "project summary", "executive summary", "project overview", "background", "وصف المشروع", "نبذه عن المشروع", "الوصف", "project description", "description", "overview"],
    "sponsor": ["الراعي التنفيذي", "راعي المبادره", "الجهه الراعيه", "sponsored by", "sponsor name", "راعي المشروع", "الراعي", "project sponsor", "sponsor", "executive sponsor"],
    "manager": ["مدير المبادره", "قائد المشروع", "مسؤول المشروع", "اسم مدير المشروع", "project lead", "project leader", "pm", "managed by", "مدير المشروع", "project manager"],
    "business_owner": ["مالك المبادره", "الجهه الطالبه", "الجهه المستفيده", "صاحب العمل", "العميل", "المستفيد", "client", "customer", "requesting department", "مالك الاعمال", "مالك المشروع", "الجهه المالكه", "الجهه المستفيده", "business owner", "project owner"],
    "strategic_objective": ["الهدف الاستراتيجي المرتبط", "الاهداف الاستراتيجيه", "المواءمه الاستراتيجيه", "الارتباط بالاستراتيجيه", "strategic goal", "strategic fit", "alignment", "الهدف الاستراتيجي", "الارتباط الاستراتيجي", "strategic objective", "strategic alignment"],
    "business_case": ["خلفيه المشروع", "خلفيه المشروع ومبرراته", "الخلفيه", "مبررات العمل", "الحاجه للمشروع", "دواعي المشروع", "وصف المشكله", "المشكله", "الغرض من المشروع", "غرض المشروع", "الغرض", "purpose", "project purpose", "problem statement", "business need", "rationale", "project background", "مبررات المشروع", "دراسه الجدوي", "المبررات", "مبرر المشروع", "business case", "justification", "project justification"],
    "scope": ["داخل النطاق", "ضمن النطاق", "ما يشمله المشروع", "حدود المشروع", "وصف النطاق", "scope statement", "scope description", "included", "inclusions", "نطاق المشروع", "نطاق العمل", "النطاق", "project scope", "scope", "in scope", "scope of work"],
    "out_of_scope": ["ما لا يشمله المشروع", "غير مشمول", "خارج نطاق العمل", "not in scope", "excluded", "scope exclusions", "خارج النطاق", "خارج نطاق المشروع", "الاستثناءات", "out of scope", "exclusions"],
    "budget": ["الميزانيه المخصصه", "التكلفه التقديريه", "التكلفه المتوقعه", "قيمه المشروع", "قيمه العقد", "اجمالي التكلفه", "التكلفه", "الميزانيه المطلوبه", "estimated cost", "cost estimate", "funding", "project cost", "contract value", "budget estimate", "الميزانيه المعتمده", "ميزانيه المشروع", "الميزانيه", "الميزانيه التقديريه", "اجمالي الميزانيه", "التكلفه الاجماليه", "الموازنه",
               "approved budget", "project budget", "budget", "total budget", "estimated budget", "total cost"],
    "start_date": ["تاريخ بدايه المشروع", "تاريخ البدايه المخطط", "البدايه المخططه", "تاريخ الانطلاق", "البدايه", "start", "commencement date", "kick-off date", "kickoff date", "تاريخ البدايه", "تاريخ البدء", "تاريخ بدء المشروع", "بدايه المشروع", "start date", "project start", "planned start"],
    "end_date": ["تاريخ نهايه المشروع", "تاريخ الانتهاء المخطط", "تاريخ الانجاز", "تاريخ الاغلاق", "تاريخ التسليم", "النهايه المخططه", "النهايه", "end", "finish", "target completion", "target date", "due date", "closing date", "delivery date", "تاريخ النهايه", "تاريخ الانتهاء", "تاريخ انتهاء المشروع", "نهايه المشروع", "end date", "finish date", "project end", "planned finish", "completion date"],
    "duration": ["مده التنفيذ", "الفتره الزمنيه", "فتره التنفيذ", "الاطار الزمني", "timeframe", "time frame", "مده المشروع", "المده الزمنيه", "المده", "project duration", "duration"],
    "department": ["الاداره المسؤوله", "الجهه المنفذه", "الجهه المسؤوله", "الوكاله", "responsible department", "business unit", "organization", "organisation", "الاداره", "الاداره المنفذه", "القطاع", "department", "division"],
    "priority": ["اولويه المشروع", "درجه الاولويه", "project priority", "الاولويه", "priority"],
    "progress": ["نسبه الانجاز", "نسبه الانجاز الكليه", "نسبه الانجاز الفعليه", "الانجاز الفعلي", "overall progress", "progress", "percent complete", "actual progress"],
    "actual_cost": ["المصروفات الفعليه", "المصروف الفعلي", "التكلفه الفعليه", "اجمالي المصروفات", "actual cost", "actual spend", "actual expenditure", "spent to date"],
    "doc_date": ["تاريخ التقرير", "تاريخ الوثيقه", "تاريخ الاصدار", "تاريخ الاجتماع", "التاريخ", "report date", "document date", "issue date", "meeting date", "date"],
}
LIST = {
    "objectives": ["الاهداف التفصيليه", "اهداف المبادره", "الاهداف الرئيسيه", "الهدف من المشروع", "الهدف العام", "اهداف", "project goals", "goals and objectives", "aims", "اهداف المشروع", "الاهداف", "project objectives", "objectives", "goals"],
    "deliverables": ["التسليمات", "المنجزات", "مخرجات", "المخرجات المتوقعه", "النتائج المتوقعه", "outputs", "expected outputs", "main deliverables", "المخرجات", "مخرجات المشروع", "المخرجات الرئيسيه", "deliverables", "key deliverables", "project deliverables"],
    "stakeholders": ["المعنيون", "الجهات ذات العلاقه", "ذوو العلاقه", "فريق المشروع", "الادوار والمسؤوليات", "هيكل المشروع", "اصحاب العلاقه", "project team", "roles and responsibilities", "project organization", "اصحاب المصلحه", "الاطراف المعنيه", "stakeholders", "key stakeholders"],
    "success_criteria": ["معايير نجاح المشروع", "معايير القبول", "مقاييس النجاح", "عوامل النجاح", "acceptance criteria", "success factors", "critical success factors", "success measures", "معايير النجاح", "success criteria"],
    "kpis": ["مؤشرات قياس الاداء", "المؤشرات", "مؤشرات النجاح", "المستهدفات", "metrics", "measures", "targets", "مؤشرات الاداء", "موشرات الاداء", "مؤشرات الاداء الرئيسيه", "kpis", "key performance indicators", "performance indicators"],
    "assumptions": ["الافتراضات والقيود", "الفرضيات", "افتراضات المشروع", "project assumptions", "assumptions and constraints", "الافتراضات", "assumptions"],
    "constraints": ["قيود المشروع", "المعوقات", "project constraints", "limitations", "القيود", "المحددات", "constraints"],
    "dependencies": ["الاعتماديات والارتباطات", "الارتباطات", "العلاقات مع المشاريع الاخري", "المشاريع المرتبطه", "interdependencies", "related projects", "الاعتماديات", "الاعتمادات والمتطلبات", "dependencies"],
    "risks": ["المخاطر المبدئيه", "المخاطر المحتمله", "مخاطر المشروع", "المخاطر المتوقعه", "سجل المخاطر", "المخاطر والتحديات", "project risks", "risk register", "potential risks", "preliminary risks", "risks and issues", "المخاطر", "المخاطر الاوليه", "المخاطر الرئيسيه", "initial risks", "risks", "key risks", "high-level risks"],
    "milestones": ["المراحل والمعالم الرئيسيه", "المراحل الرئيسيه", "مراحل المشروع", "المعالم الزمنيه", "الاحداث الرئيسيه", "الجدول الزمني", "المحطات الرئيسيه", "الخطه الزمنيه", "المراحل", "schedule", "timeline", "project milestones", "high-level schedule", "summary schedule", "project phases", "phases", "key dates", "المعالم الرئيسيه", "المعالم", "الجدول الزمني والمعالم", "milestones", "key milestones", "major milestones"],
    "requirements": ["المتطلبات الرئيسيه", "متطلبات عاليه المستوي", "الاحتياجات", "key requirements", "needs", "المتطلبات", "متطلبات المشروع", "requirements", "high-level requirements"],
    "approvals": ["الاعتماد", "اعتماد الميثاق", "التوقيعات", "approval", "authorization", "charter approval", "الاعتمادات", "التواقيع", "approvals", "sign-off", "signatures"],
    "decisions": ["القرارات", "قرارات الاجتماع", "decisions"],
    "actions": ["الاجراءات", "المهام", "بنود العمل", "الالتزامات", "action items", "actions"],
    "challenges": ["التحديات", "المشكلات", "challenges", "issues"],
}
_SCALAR_N = {k: [normalize(v) for v in vs] for k, vs in SCALAR.items()}
_LIST_N = {k: [normalize(v) for v in vs] for k, vs in LIST.items()}
_CLEAN = re.compile(r"^[\s\d.\-–—•*#()\[\]:：]+|[\s:：*]+$")


def _key(label: str, table: dict) -> str | None:
    n = _CLEAN.sub("", normalize(label))
    n = re.sub(r"[()\[\]/\\]+", " ", n)
    n = re.sub(r"\s+", " ", n).strip()
    if not n or len(n) > 70:
        return None
    forms = {n, re.sub(r"(^| )و(?=ال)", r"\1", n), re.sub(r"^ال", "", n)}
    best = None
    for k, variants in table.items():
        for v in variants:
            for f in forms:
                if f == v or f == "ال" + v:
                    return k
                if (f.startswith(v + " ") or f.endswith(" " + v)) and len(f) <= len(v) + 16 and len(v) >= 4:
                    if best is None or len(v) > best[1]:
                        best = (k, len(v))
    return best[0] if best else None


def is_label(text: str) -> bool:
    """True when the text is a known charter heading/label (used to tell a numbered heading from a list item)."""
    return bool(_key(text, _LIST_N) or _key(text, _SCALAR_N))


_MULT = {"مليار": 1e9, "billion": 1e9, "bn": 1e9, "مليون": 1e6, "ملايين": 1e6, "million": 1e6, "m": 1e6, "mn": 1e6,
         "الف": 1e3, "آلاف": 1e3, "الاف": 1e3, "thousand": 1e3, "k": 1e3}
_AMOUNT = re.compile(r"(\d{1,3}(?:[,٬]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(مليار|مليون|ملايين|ألف|الف|آلاف|الاف|billion|million|thousand|bn|mn|m|k)?\b", re.I)


def parse_amount(text: str) -> float | None:
    t = normalize(text).replace("٬", ",")
    best = None
    for mt in _AMOUNT.finditer(t):
        num = float(mt.group(1).replace(",", ""))
        unit = (mt.group(2) or "").lower()
        val = num * _MULT.get(normalize(unit), 1)
        if re.fullmatch(r"(19|20)\d\d", mt.group(1)) and not unit:
            continue
        if best is None or val > best:
            best = val
    return best


_MONTHS = {"يناير": 1, "فبراير": 2, "مارس": 3, "ابريل": 4, "مايو": 5, "يونيو": 6, "يوليو": 7, "اغسطس": 8, "سبتمبر": 9,
           "اكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12, "january": 1, "february": 2, "march": 3, "april": 4, "may": 5,
           "june": 6, "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
           "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}


def parse_date(text: str) -> date | None:
    t = normalize(text)
    try:
        mt = re.search(r"(20\d\d)[-/.](\d{1,2})[-/.](\d{1,2})", t)
        if mt:
            return date(int(mt.group(1)), int(mt.group(2)), int(mt.group(3)))
        mt = re.search(r"(\d{1,2})[-/.](\d{1,2})[-/.](20\d\d)", t)
        if mt:
            return date(int(mt.group(3)), int(mt.group(2)), int(mt.group(1)))
        mt = re.search(r"(\d{1,2})\s+([a-zء-ي]+)\s+(20\d\d)", t)
        if mt and mt.group(2) in _MONTHS:
            return date(int(mt.group(3)), _MONTHS[mt.group(2)], int(mt.group(1)))
        mt = re.search(r"([a-z]+)\s+(\d{1,2}),?\s+(20\d\d)", t)
        if mt and mt.group(1) in _MONTHS:
            return date(int(mt.group(3)), _MONTHS[mt.group(1)], int(mt.group(2)))
        mt = re.search(r"([a-zء-ي]+)\s+(20\d\d)", t)
        if mt and mt.group(1) in _MONTHS:
            return date(int(mt.group(2)), _MONTHS[mt.group(1)], 1)
    except ValueError:
        return None
    return None


def parse_duration_months(text: str) -> float | None:
    t = normalize(text)
    mt = re.search(r"(\d+(?:\.\d+)?)\s*(شهر|اشهر|شهرا|month|months|سنه|سنوات|year|years|اسبوع|اسابيع|week|weeks|يوم|ايام|day|days)", t)
    if not mt:
        return None
    n, u = float(mt.group(1)), mt.group(2)
    if u in ("سنه", "سنوات", "year", "years"):
        return n * 12
    if u in ("اسبوع", "اسابيع", "week", "weeks"):
        return n / 4.345
    if u in ("يوم", "ايام", "day", "days"):
        return n / 30.44
    return n


def parse_percent(text: str) -> float | None:
    mt = re.search(r"(\d+(?:\.\d+)?)\s*[%٪]", normalize(text))
    return float(mt.group(1)) if mt else None


def _src(seg: Segment, snippet: str, doc: str = "") -> dict:
    return {"document": doc, "page": seg.page, "section": seg.section, "snippet": snippet.strip()[:300]}


_BULLET = re.compile(r"^\s*(?:[-–—•*▪◦●]|\d+[.)\-]|[٠-٩]+[.)\-]|[a-zأ-ي][.)])\s+")


_SERIAL = {"م", "#", "no", "no.", "رقم", "الرقم", "ت", "s/n", "sn", "sr", "sr.", "id", "مسلسل", "التسلسل", "الترتيب", "n", "№"}
_TITLE_COL = {
    "milestones": ("معلم", "مرحله", "حدث", "milestone", "phase", "event", "وصف", "description", "name", "اسم", "بند", "item", "مخرج", "deliverable", "نشاط", "activity"),
    "risks": ("خطر", "مخاطر", "risk", "وصف", "description", "threat"),
    "stakeholders": ("اسم", "جهه", "صاحب", "name", "stakeholder", "party", "عضو", "member"),
    "kpis": ("مؤشر", "موشر", "kpi", "indicator", "metric", "measure", "اسم", "name"),
}
_HEADER_HINT = [  # a table says what it is through its header, wherever it sits in the document
    ("risks", ("خطر", "مخاطر", "risk"), ("احتمال", "probab", "likelihood", "اثر", "تاثير", "impact", "استجاب", "معالج", "mitigat", "response")),
    ("milestones", ("معلم", "مرحله", "milestone", "phase"), ("تاريخ", "date", "موعد", "due")),
    ("stakeholders", ("صاحب المصلحه", "اصحاب المصلحه", "جهه", "stakeholder", "اسم", "name"), ("دور", "role", "مسؤوليه", "responsib", "اهتمام", "interest", "تاثير", "influence")),
    ("kpis", ("مؤشر", "موشر", "kpi", "indicator"), ("مستهدف", "target", "قياس", "baseline", "اساس")),
    ("deliverables", ("مخرج", "deliverable", "تسليم"), ("وصف", "description", "تاريخ", "date", "معيار", "criteria", "قبول")),
]


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.split("|")]


def _drop_serial(rows: list[list[str]], header: list[str]) -> tuple[list[list[str]], list[str]]:
    """Remove a leading '#'/'م' numbering column so the first cell is the item itself."""
    if not rows or min(len(r) for r in rows) < 2:
        return rows, header
    first = [normalize(r[0]).strip(" .)-") for r in rows]
    head_is_serial = bool(header) and normalize(header[0]).strip(" .") in _SERIAL
    if head_is_serial or all(re.fullmatch(r"\d{1,3}", x or "") for x in first):
        return [r[1:] for r in rows], header[1:] if header else header
    return rows, header


def _title_first(rows, header, kind):
    """Put the column that names the item first (tables are not always 'name' first)."""
    names = _TITLE_COL.get(kind)
    if not names or not header:
        return rows, header
    idx = next((i for i, h in enumerate(header) if any(x in normalize(h) for x in names)), 0)
    if idx == 0:
        return rows, header
    mv = lambda r: [r[idx]] + r[:idx] + r[idx + 1:] if idx < len(r) else r
    return [mv(r) for r in rows], mv(header)


def _table_kind(header: list[str]) -> str | None:
    hn = [normalize(h) for h in header]
    for kind, a, b in _HEADER_HINT:
        if any(any(x in h for x in a) for h in hn) and any(any(x in h for x in b) for h in hn):
            return kind
    return None


_INLINE = re.compile(r"^(.{2,60}?)\s*[:：]\s*(.+)$")
_LABEL_AT = re.compile(r"(?<=[.؛;])\s+(?=([^.:：؛;\n]{2,40})[:：]\s)")


def _split_labels(line: str) -> list[str]:
    """'In scope: a, b. Out of scope: c.' -> two labelled statements."""
    out, last = [], 0
    for mt in _LABEL_AT.finditer(line):
        if _key(mt.group(1), _SCALAR_N):
            out.append(line[last:mt.start()].strip())
            last = mt.end()
    out.append(line[last:].strip())
    return [x for x in out if x]


def extract(segments: list[Segment], doc_name: str = "") -> dict:
    """-> {"scalars": {field: [{value, source}]}, "lists": {field: [{text, cells, source}]}}"""
    scalars: dict = {}
    lists: dict = {}

    def put(field, value, seg, snippet):
        value = re.sub(r"\s+", " ", value).strip(" :：|-–")
        if value and value not in ("-", "—", "n/a", "N/A", "لا يوجد", "غير محدد", "TBD", "tbd"):
            scalars.setdefault(field, []).append({"value": value, "source": _src(seg, snippet, doc_name)})

    def add_list(kind, rows, header, seg):
        rows, header = _drop_serial(rows, header)
        rows, header = _title_first(rows, header, kind)
        for cells in rows:
            if cells and cells[0] and len(cells[0]) > 1:
                lists.setdefault(kind, []).append({"text": cells[0], "cells": cells, "header": header,
                                                   "source": _src(seg, " | ".join(cells), doc_name)})

    for seg in segments:
        sec_list = _key(seg.section, _LIST_N) if seg.section else None
        sec_scalar = _key(seg.section, _SCALAR_N) if seg.section and not sec_list else None
        lines = seg.text.split("\n")
        if seg.kind == "table":
            rows = [_cells(l) for l in lines]
            rows = [r for r in rows if any(r)]
            if not rows:
                continue
            labelled = sum(1 for r in rows if _key(r[0], _SCALAR_N))
            looks_header = (len(rows) > 1 and len(rows[0]) > 1 and not any(ch.isdigit() for ch in normalize(" ".join(rows[0])))
                            and labelled < max(2, len(rows) // 2))
            header = rows[0] if looks_header else []
            kind = (_table_kind(header) if header else None) or sec_list
            # a form (label | value | label | value) is not a list even under a list heading
            if kind and (kind == _table_kind(header) or labelled < max(2, len(rows) // 2)):
                add_list(kind, rows[1:] if looks_header else rows, header, seg)
                continue
            # header row of labels with one row of values under it
            if len(rows) == 2 and sum(bool(_key(c, _SCALAR_N)) for c in rows[0]) >= max(2, len(rows[0]) - 1) \
                    and not any(_key(c, _SCALAR_N) for c in rows[1]):
                for lab, val in zip(rows[0], rows[1]):
                    k = _key(lab, _SCALAR_N)
                    if k and val:
                        put(k, val, seg, f"{lab}: {val}")
                continue
            for cells in rows:
                i = 0
                while i < len(cells):
                    k = _key(cells[i], _SCALAR_N) if cells[i] else None
                    if not k:
                        mt = _INLINE.match(cells[i]) if cells[i] else None      # "Label: value" inside one cell
                        k2 = _key(mt.group(1), _SCALAR_N) if mt else None
                        if k2:
                            put(k2, mt.group(2), seg, cells[i])
                        i += 1
                        continue
                    vals, j = [], i + 1
                    while j < len(cells) and not (cells[j] and _key(cells[j], _SCALAR_N)):
                        if cells[j]:
                            vals.append(cells[j])
                        j += 1
                    if vals:
                        put(k, " ".join(vals), seg, f"{cells[i]}: {' '.join(vals)}")
                    i = j
            continue
        consumed = []
        for ln in [x for l in lines for x in _split_labels(l)]:
            mt = _INLINE.match(ln)
            k = _key(mt.group(1), _SCALAR_N) if mt else None
            if k and (k != "doc_date" or parse_date(mt.group(2))):
                put(k, mt.group(2), seg, ln)
            else:
                consumed.append(ln)
        if sec_list:
            items = []
            for ln in consumed:                       # a paragraph of several statements = several items
                bare = _BULLET.sub("", ln).strip()
                parts = re.split(r"(?<=[.؛;])\s+(?=\S)", bare) if len(bare) > 110 and not _BULLET.match(ln) else [bare]
                items += [(x.strip(" ؛;"), ln) for x in parts]
            for item, ln in items:
                if len(item) > 2:
                    lists.setdefault(sec_list, []).append({"text": item, "cells": [item], "header": [],
                                                           "source": _src(seg, ln, doc_name)})
        elif sec_scalar and consumed:
            body = " ".join(_BULLET.sub("", l).strip() for l in consumed)
            put(sec_scalar, body, seg, body)
    return {"scalars": scalars, "lists": lists}


# ------------------------------------------------------------------ reading prose
# Charters written as running text state the same facts in sentences. Each pattern captures the value
# and the sentence is kept as the source, so the reader can check the reading.
_D = (r"(\d{1,2}\s*[/\-.]\s*\d{1,2}\s*[/\-.]\s*20\d\d|20\d\d\s*[/\-.]\s*\d{1,2}\s*[/\-.]\s*\d{1,2}"
      r"|\d{1,2}\s+[A-Za-zء-ي]+\s+20\d\d|[A-Za-z]+\s+\d{1,2},?\s+20\d\d|[A-Za-zء-ي]+\s+20\d\d)")
_MONEY = (r"((?:SAR|USD|AED|\$|ر\.س\.?)?\s*\d[\d,.]*\s*(?:مليار|مليون|ملايين|الف|billion|million|thousand|bn|mn|m|k)?"
          r"\s*(?:ريال(?:\s+سعودي)?|ر\.س\.?|دولار|درهم|SAR|USD|AED|riyals?|dollars?)?)")
_NAME = r"((?:(?:د|م|أ|ا)\.\s*|(?:Dr|Mr|Ms|Mrs|Eng)\.?\s+|المهندس[ة]?\s+|الدكتور[ة]?\s+|الأستاذ[ة]?\s+|السيد[ة]?\s+)?[^\d،,.;؛:\n()]{4,50}?)(?=\s*(?:[،,.;؛\n(]|$|\s(?:و|and|with|who|الذي|التي|وذلك|بصفته|as)\s))"
_PROSE = {
    "sponsor": [r"(?:راعي المشروع(?: هو)?|يرعى المشروع|برعاية(?: من)?|راع[ٍي] للمشروع)\s+" + _NAME,
                r"(?:sponsored by|project sponsor is|the sponsor is|executive sponsor is)\s+" + _NAME],
    "manager": [r"(?:مدير المشروع(?: هو)?|يدير المشروع|بإدارة|مديراً للمشروع|مديرا للمشروع|تكليف)\s+" + _NAME,
                r"(?:managed by|project manager is|led by|appointed as project manager is)\s+" + _NAME],
    "budget": [r"(?:بميزاني[ةه]|ميزاني[ةه]|بتكلف[ةه]|تكلف[ةه]|بقيم[ةه]|بمبلغ|مبلغ)(?:\s+[^\d\s]\S*){0,4}?\s+" + _MONEY,
               r"(?:budget|cost|funding|value)(?:\s+[^\d\s$]\S*){0,4}?\s+" + _MONEY],
    "start_date": [r"(?:يبدأ|يبدا|تبدأ|تبدا|بدء|انطلاق|بداي[ةه])(?:\s+[^\d\s]\S*){0,4}?\s+" + _D,
                   r"(?:start(?:s|ing|ed)?|commenc(?:e|es|ing)|begin(?:s|ning)?|kick[- ]?off)(?:\s+[^\d\s]\S*){0,4}?\s+" + _D,
                   r"(?:من|from)\s+" + _D + r"\s+(?:إلى|الى|حتى|to|until|through)\s+" + _D],
    "end_date": [r"(?:ينتهي|تنتهي|الانتهاء|انتهاء|نهاي[ةه]|حتى|يكتمل|إنجازه|انجازه|التسليم النهائي)(?:\s+[^\d\s]\S*){0,4}?\s+" + _D,
                 r"(?:end(?:s|ing)?|finish(?:es)?|complet(?:e|es|ed|ion)|deliver(?:ed|y)|go[- ]live)(?:\s+[^\d\s]\S*){0,4}?\s+" + _D],
    "duration": [r"(?:مد[ةه]|لمد[ةه]|خلال|على مدى|يستغرق|تستغرق)(?:\s+[^\d\s]\S*){0,3}?\s+(\d+(?:\.\d+)?\s*(?:شهر[اً]*|أشهر|اشهر|سن[ةه]|سنوات|أسبوع[اً]*|اسبوع|أسابيع|اسابيع|يوم[اً]*|أيام|ايام))",
                 r"(?:duration|over|within|period of|lasting|take[s]?)(?:\s+[^\d\s]\S*){0,3}?\s+(\d+(?:\.\d+)?\s*(?:months?|years?|weeks?|days?))"],
}
_PROSE["out_of_scope"] = [r"(?:ولا يشمل|لا يشمل(?: المشروع)?|يستثنى من (?:النطاق|المشروع)|لا يتضمن)\s+([^.\n]{8,220})",
                          r"(?:does not include|will not include|excludes|excluding|is not responsible for)\s+([^.\n]{8,220})"]
_TRIM = re.compile(r"\s+(?:مدير[اًا]* للمشروع|راعي[اًا]* للمشروع|as (?:the )?project manager|as (?:the )?sponsor)\b.*$", re.I)
_AIMS = [re.compile(r"(?:يهدف|يسعى|تهدف) (?:هذا )?(?:المشروع|المبادرة) إلى\s+([^.\n]{15,400})"),
         re.compile(r"(?:the project|this project|the initiative) (?:aims|seeks|is intended) to\s+([^.\n]{15,400})", re.I),
         re.compile(r"(?:the )?(?:objectives?|goals?) (?:of (?:the|this) project )?(?:is|are) to\s+([^.\n]{15,400})", re.I)]


def infer_objectives(segments: list[Segment], doc_name: str) -> list[dict]:
    """'The project aims to A, B and C' -> three objectives, each traced to that sentence."""
    for seg in segments:
        if seg.kind == "table":
            continue
        for rx in _AIMS:
            mt = rx.search(seg.text)
            if not mt:
                continue
            body = mt.group(1)
            parts = re.split(r"،\s*و(?=\S)|؛\s*|;\s*|,\s+and\s+(?:to\s+)?|,\s+(?=to\s)|\s+and\s+(?=to\s)", body)
            parts = [re.sub(r"^(?:to|و)\s+", "", x.strip(" ،,")) for x in parts if len(x.strip()) > 6]
            if parts:
                return [{"text": x, "cells": [x], "header": [], "how": "prose", "source": _src(seg, mt.group(0), doc_name)} for x in parts]
    return []


_PROSE_RE = {k: [re.compile(p, re.I) for p in v] for k, v in _PROSE.items()}
_TITLE = [re.compile(r"^(?:ميثاق|وثيقة تأسيس|وثيقه تاسيس)\s+(?:مشروع|المشروع|مبادرة|مبادره)\s*[:：\-–—]?\s*(.{4,90})$"),
          re.compile(r"^project charter\s*[:：\-–—]\s*(.{4,90})$", re.I),
          re.compile(r"^(.{4,90}?)\s*[\-–—:]?\s*project charter$", re.I),
          re.compile(r"^(?:مشروع|project)\s*[:：\-–—]\s*(.{4,90})$", re.I)]
_DIG = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def infer(segments: list[Segment], doc_name: str, have: set) -> dict:
    """Facts stated in sentences rather than in a labelled field. -> {field: [{value, source}]}"""
    out: dict = {}

    def put(f, v, seg, sent):
        v = re.sub(r"\s+", " ", v).strip(" :،,.-–")
        if v and f not in have and f not in out:
            out[f] = [{"value": v, "source": _src(seg, sent, doc_name), "how": "prose"}]

    for n, seg in enumerate(segments[:4]):               # the document title names the project
        if "name" in have or "name" in out:
            break
        for cand in [seg.section] + seg.text.split("\n")[:2]:
            c = (cand or "").strip().lstrip("# ").strip()
            for rx in _TITLE:
                mt = rx.match(c)
                if mt and not is_label(mt.group(1)):
                    put("name", mt.group(1), seg, c)
    for seg in segments:
        if seg.kind == "table":
            continue
        for para in seg.text.split("\n"):
            t = para.translate(_DIG).replace("٫", ".").replace("٬", ",")
            if len(t) < 12:
                continue
            for f, pats in _PROSE_RE.items():
                if f in have or f in out:
                    continue
                for rx in pats:
                    mt = rx.search(t)
                    if not mt:
                        continue
                    a = max(t.rfind(". ", 0, mt.start()) + 2, mt.start() - 120, 0)
                    b = t.find(". ", mt.end())
                    sent = para[a: (b + 1 if 0 <= b < mt.end() + 120 else mt.end() + 60)]
                    if f == "start_date" and mt.lastindex == 2:          # "from A to B"
                        if parse_date(mt.group(1)) and parse_date(mt.group(2)):
                            put("start_date", mt.group(1), seg, sent)
                            put("end_date", mt.group(2), seg, sent)
                        break
                    v = _TRIM.sub("", mt.group(1)).strip()
                    ok = {"budget": lambda: (parse_amount(v) or 0) >= 1000 and re.search(r"[^\d\s,.]", v),
                          "start_date": lambda: parse_date(v), "end_date": lambda: parse_date(v),
                          "duration": lambda: parse_duration_months(v),
                          "out_of_scope": lambda: len(v) > 8}.get(f, lambda: len(v.split()) >= 2 and not is_label(v))()
                    if ok:
                        put(f, v, seg, sent)
                        break
    return out
