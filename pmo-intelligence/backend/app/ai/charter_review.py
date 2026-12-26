"""Deep review of a project charter: how complete each of its 15 elements is, what is missing or unclear,
and proposed content to close each gap.

Division of work, same as everywhere else in the platform:
* rules measure what is actually in the charter (so a status can always be traced to evidence);
* the connected language model reads for meaning - it explains, finds contradictions and drafts content;
* nothing a model or a rule proposes enters the project data until the user accepts it, and proposed
  content never contains invented facts: what only the organisation knows is listed as "needed from you".
Every line of proposed content is labelled confirmed / assumption / recommendation."""
from __future__ import annotations

import json
import re
from datetime import datetime

from sqlalchemy.orm import Session

from ..rag.parsers import Segment
from ..rag.text import normalize
from . import llm

STATUSES = ["complete", "partial", "missing", "unclear", "conflict", "verify"]
CREDIT = {"complete": 1.0, "verify": 0.75, "partial": 0.5, "unclear": 0.4, "conflict": 0.25, "missing": 0.0}

# element key -> (ar, en, weight, where accepted content goes)
ELEMENTS = [
    ("background", "خلفية المشروع ومبرراته", "Background and justification", 7, ("profile", "business_case")),
    ("objectives", "الأهداف الاستراتيجية والتشغيلية", "Strategic and operational objectives", 9, ("list", "objectives")),
    ("scope", "نطاق المشروع وحدوده", "Scope and boundaries", 9, ("profile", "scope")),
    ("deliverables", "المخرجات والنتائج المستهدفة", "Deliverables and outcomes", 8, ("list", "deliverables")),
    ("phases", "الأنشطة والمراحل الرئيسية", "Main activities and phases", 6, ("list", "phases_charter")),
    ("schedule", "الجدول الزمني والمعالم", "Schedule and milestones", 8, ("list", "milestones_notes")),
    ("budget", "الميزانية والتكاليف", "Budget and costs", 8, ("list", "budget_notes")),
    ("resources", "الموارد البشرية والتقنية", "Human and technical resources", 5, ("list", "resources")),
    ("stakeholders", "أصحاب المصلحة", "Stakeholders", 6, ("list", "stakeholders")),
    ("roles", "المسؤوليات والصلاحيات", "Roles and authorities", 6, ("list", "roles")),
    ("assumptions", "الافتراضات والقيود", "Assumptions and constraints", 6, ("list", "assumptions")),
    ("dependencies", "الاعتماديات", "Dependencies", 4, ("list", "dependencies")),
    ("success", "مؤشرات الأداء ومعايير النجاح", "KPIs and success criteria", 7, ("list", "success_criteria")),
    ("governance", "آليات الحوكمة والمتابعة", "Governance and monitoring", 6, ("list", "governance")),
    ("risks", "المخاطر المذكورة في الميثاق", "Risks stated in the charter", 5, ("list", "risks_notes")),
]
EL = {k: {"ar": a, "en": e, "weight": w, "target": t} for k, a, e, w, t in ELEMENTS}

# Evaluation criteria by kind and size of project. Multipliers on the base weights; 0 = not required.
PROJECT_TYPES = {
    "general": {"ar": "عام", "en": "General", "w": {}},
    "it": {"ar": "تقنية معلومات وتحول رقمي", "en": "IT and digital", "w": {"dependencies": 1.6, "resources": 1.3, "risks": 1.3, "governance": 1.2},
           "kw": ("منصه", "نظام", "رقمي", "تطبيق", "برمج", "تقني", "بيانات", "شبك", "software", "system", "platform", "digital", "data", "cloud", "application", "it ")},
    "construction": {"ar": "إنشاءات وبنية تحتية", "en": "Construction and infrastructure", "w": {"budget": 1.4, "schedule": 1.3, "risks": 1.4, "deliverables": 1.2, "assumptions": 1.2},
                     "kw": ("انشاء", "بناء", "مبني", "تشييد", "مقاول", "موقع", "طريق", "construction", "building", "civil", "site", "contractor", "infrastructure")},
    "supply": {"ar": "توريد وتركيب", "en": "Supply and installation", "w": {"deliverables": 1.4, "budget": 1.3, "dependencies": 1.4, "phases": 0.7},
               "kw": ("توريد", "تركيب", "اجهزه", "معدات", "supply", "install", "equipment", "procure", "delivery of")},
    "consulting": {"ar": "استشارات ودراسات", "en": "Consulting and studies", "w": {"objectives": 1.3, "deliverables": 1.3, "resources": 0.7, "dependencies": 0.7, "budget": 0.9},
                   "kw": ("دراسه", "استشار", "استراتيجيه", "تقييم", "study", "consult", "assessment", "strategy", "advisory")},
    "change": {"ar": "تحول مؤسسي وتغيير", "en": "Organisational change", "w": {"stakeholders": 1.6, "success": 1.4, "governance": 1.3, "roles": 1.2},
               "kw": ("تحول", "تغيير", "اعاده هيكله", "ثقاف", "transformation", "change management", "restructur", "culture")},
}
SIZES = {"small": {"ar": "صغير", "en": "Small", "w": {"governance": 0.5, "dependencies": 0.5, "resources": 0.6, "roles": 0.7, "phases": 0.7}},
         "medium": {"ar": "متوسط", "en": "Medium", "w": {}},
         "large": {"ar": "كبير", "en": "Large", "w": {"governance": 1.5, "risks": 1.4, "stakeholders": 1.3, "dependencies": 1.3, "roles": 1.2}}}

# headings that show an element is addressed even when no field captured it
HEADINGS = {
    "phases": ("مراحل", "المراحل", "الانشطه", "انشطه المشروع", "خطه العمل", "منهجيه", "phases", "activities", "work plan", "approach", "methodology"),
    "resources": ("الموارد", "فريق المشروع", "فريق العمل", "الكوادر", "المتطلبات التقنيه", "resources", "project team", "staffing", "team"),
    "roles": ("الادوار", "المسؤوليات", "الصلاحيات", "مصفوفه", "roles", "responsibilit", "authorit", "raci"),
    "governance": ("الحوكمه", "اللجنه التوجيهيه", "المتابعه", "التقارير", "اليه الاعتماد", "التصعيد", "اداره التغيير", "governance", "steering",
                   "reporting", "monitoring", "escalation", "change control"),
    "budget": ("تفاصيل التكلفه", "بنود الميزانيه", "توزيع الميزانيه", "cost breakdown", "budget breakdown"),
}
_MEASURE = re.compile(r"\d|٪|%|[٠-٩]")
_VAGUE = ("حسب الحاجه", "لاحقا", "سيتم تحديد", "يحدد لاحقا", "غير محدد", "tbd", "to be defined", "to be determined", "as needed", "n/a")


def detect_type(d: dict) -> str:
    text = normalize(" ".join(str((d["profile"].get(f) or {}).get("value") or "") for f in ("name", "description", "scope", "business_case"))
                     + " " + " ".join(i.get("text", "") for i in d["lists"].get("deliverables", [])))
    best, hits = "general", 0
    for k, spec in PROJECT_TYPES.items():
        n = sum(text.count(w) for w in spec.get("kw", ()))
        if n > hits:
            best, hits = k, n
    return best


def detect_size(d: dict) -> str:
    b = (d["profile"].get("budget") or {}).get("value") or 0
    mo = (d["profile"].get("duration") or {}).get("value") or 0
    if b >= 10_000_000 or mo >= 18:
        return "large"
    if (b and b < 1_000_000) or (mo and mo <= 4):
        return "small"
    return "medium"


def weights(ptype: str, size: str, custom: dict | None = None) -> dict:
    out = {}
    for k in EL:
        w = EL[k]["weight"] * PROJECT_TYPES.get(ptype, PROJECT_TYPES["general"])["w"].get(k, 1) * SIZES.get(size, SIZES["medium"])["w"].get(k, 1)
        if custom and k in custom:
            w = max(0.0, float(custom[k]))
        out[k] = round(w, 2)
    return out


def _headings(segments: list[Segment]) -> dict:
    found = {}
    for s in segments:
        n = normalize(s.section or "")
        for k, words in HEADINGS.items():
            if k not in found and any(w in n for w in words):
                found[k] = {"page": s.page, "section": s.section, "snippet": s.text[:200]}
    return found


def _rule_element(key: str, d: dict, heads: dict, ar: bool) -> dict:
    """What the charter actually contains for one element -> status + what is present + what is absent."""
    T = lambda a, e: a if ar else e
    P = lambda f: d["profile"].get(f)
    val = lambda f: str((P(f) or {}).get("value") or "")
    L = lambda f: d["lists"].get(f, [])
    have, lack, soft, sources = [], [], [], []

    def need(ok, label, src=None):
        (have if ok else lack).append(label)
        if ok and src:
            sources.append(src)

    def weak(cond, text):
        if cond:
            soft.append(text)

    if key == "background":
        need(bool(P("business_case")), T("مبررات المشروع أو خلفيته", "Business case or background"), (P("business_case") or {}).get("source"))
        need(bool(P("description") or P("strategic_objective")), T("وصف المشروع أو ارتباطه الاستراتيجي", "Project description or strategic link"))
        weak(P("business_case") and len(val("business_case")) < 80, T("المبررات مقتضبة ولا تبيّن المشكلة أو الفرصة", "The justification is brief and does not state the problem or opportunity"))
        weak(P("business_case") and not _MEASURE.search(val("business_case")), T("المبررات بلا أرقام تثبت الحاجة", "The justification gives no figures to evidence the need"))
    elif key == "objectives":
        items = L("objectives")
        need(bool(items), T("أهداف المشروع", "Project objectives"), items[0].get("source") if items else None)
        need(bool(P("strategic_objective")), T("الهدف الاستراتيجي المرتبط", "Linked strategic objective"))
        weak(items and not any(_MEASURE.search(i.get("text", "")) for i in items), T("لا هدف واحد قابل للقياس (بلا رقم أو تاريخ)", "No objective is measurable (no figure or date)"))
        weak(0 < len(items) < 2, T("هدف واحد فقط", "Only one objective"))
    elif key == "scope":
        need(bool(P("scope")), T("ما يشمله المشروع", "What is in scope"), (P("scope") or {}).get("source"))
        need(bool(P("out_of_scope")), T("ما لا يشمله المشروع (حدود النطاق)", "What is out of scope (the boundary)"))
        weak(P("scope") and len(val("scope")) < 60, T("وصف النطاق مقتضب جداً", "The scope statement is very brief"))
    elif key == "deliverables":
        items = L("deliverables")
        need(bool(items), T("قائمة المخرجات", "List of deliverables"), items[0].get("source") if items else None)
        weak(items and not L("success_criteria") and not any("قبول" in i.get("text", "") or "accept" in i.get("text", "").lower() for i in items),
             T("لا معايير قبول للمخرجات", "No acceptance criteria for the deliverables"))
    elif key == "phases":
        need(bool(heads.get("phases") or L("phases_charter") or len(d.get("milestones", [])) >= 3), T("المراحل أو الأنشطة الرئيسية", "Main phases or activities"), heads.get("phases"))
    elif key == "schedule":
        need(bool(P("start_date")), T("تاريخ البداية", "Start date"), (P("start_date") or {}).get("source"))
        need(bool(P("end_date")), T("تاريخ النهاية", "End date"))
        ms = d.get("milestones", [])
        need(bool(ms), T("المعالم الرئيسية", "Milestones"))
        weak(any(x.get("date_missing") for x in ms), T("معالم بلا تواريخ", "Milestones without dates"))
    elif key == "budget":
        need(bool(P("budget")), T("إجمالي الميزانية", "Total budget"), (P("budget") or {}).get("source"))
        need(bool(heads.get("budget") or L("budget_notes")), T("توزيع الميزانية على البنود أو المراحل", "Breakdown of the budget by item or phase"), heads.get("budget"))
    elif key == "resources":
        need(bool(heads.get("resources") or L("resources")), T("الموارد البشرية والتقنية المطلوبة", "Human and technical resources required"), heads.get("resources"))
    elif key == "stakeholders":
        items = L("stakeholders")
        need(bool(items), T("قائمة أصحاب المصلحة", "List of stakeholders"), items[0].get("source") if items else None)
        weak(items and not any(i.get("role") for i in items), T("أصحاب المصلحة بلا أدوار أو توقعات", "Stakeholders without roles or expectations"))
    elif key == "roles":
        need(bool(P("sponsor")), T("راعي المشروع", "Project sponsor"), (P("sponsor") or {}).get("source"))
        need(bool(P("manager")), T("مدير المشروع", "Project manager"))
        need(bool(heads.get("roles") or L("roles") or P("business_owner")), T("المسؤوليات والصلاحيات (من يعتمد ومن ينفذ)", "Responsibilities and authorities (who approves, who delivers)"), heads.get("roles"))
    elif key == "assumptions":
        need(bool(L("assumptions")), T("الافتراضات", "Assumptions"))
        need(bool(L("constraints")), T("القيود", "Constraints"))
    elif key == "dependencies":
        need(bool(L("dependencies")), T("الاعتماديات على جهات أو مشاريع أخرى", "Dependencies on other parties or projects"))
    elif key == "success":
        k, sc = L("kpis"), L("success_criteria")
        need(bool(k or sc), T("مؤشرات أداء أو معايير نجاح", "KPIs or success criteria"), (k or sc)[0].get("source") if (k or sc) else None)
        weak((k or sc) and not any(_MEASURE.search(str(i.get("target_raw") or i.get("text") or "")) for i in k + sc), T("لا مستهدفات رقمية", "No numeric targets"))
    elif key == "governance":
        need(bool(heads.get("governance") or L("governance")), T("آلية الحوكمة: اللجنة، التقارير، التصعيد، ضبط التغيير", "Governance: committee, reporting, escalation, change control"), heads.get("governance"))
        need(bool(L("approvals") or heads.get("governance") or L("governance")), T("من يعتمد الميثاق والتغييرات", "Who approves the charter and changes"))
    elif key == "risks":
        rs = d.get("risks_extracted", [])
        need(bool(rs or L("risks_notes")), T("المخاطر الأولية", "Initial risks"), rs[0].get("source") if rs else None)
        weak(any(r.get("rating_missing") for r in rs), T("مخاطر بلا تقدير احتمالية أو أثر", "Risks without probability or impact"))
        weak(rs and not any(r.get("mitigation") for r in rs), T("مخاطر بلا خطة معالجة", "Risks without a response"))

    text = normalize(" ".join(val(f) for f in ("scope", "business_case", "description")))
    if key in ("scope", "background") and any(v in text for v in _VAGUE):
        soft.append(T("صياغة مبهمة مثل «يحدد لاحقاً»", "Vague wording such as “to be defined”"))
    if not have:
        status = "missing"
    elif lack:
        status = "partial"
    elif soft:
        status = "unclear"
    else:
        status = "complete"
    return {"key": key, "status": status, "present": have, "absent": lack, "weak": soft, "sources": [s for s in sources if s][:2]}


_FIELD_EL = {"budget": "budget", "start_date": "schedule", "end_date": "schedule", "duration": "schedule", "milestones": "schedule", "sponsor": "roles", "manager": "roles",
             "scope": "scope", "name": "background", "charter": "background", "objectives": "objectives", "deliverables": "deliverables", "risks": "risks"}

WHY = {  # importance | impact of leaving it open | professional recommendation | reference
    "background": ("يثبت أن المشروع يعالج حاجة حقيقية ويبرر الصرف عليه.", "قرار تمويل لا يستند إلى مبرر موثق، وصعوبة الدفاع عن المشروع عند المراجعة.",
                   "اكتب المشكلة أو الفرصة بأرقامها، والبدائل التي دُرست، وسبب اختيار هذا الحل.",
                   "Shows the project answers a real need and justifies the spend.", "Funding rests on no documented case; the project is hard to defend at review.",
                   "State the problem or opportunity with figures, the options considered, and why this one was chosen.", "PMBOK: Business Case · ISO 21502 §4.5"),
    "objectives": ("الأهداف هي المرجع الذي يقاس به نجاح المشروع وتُحسم به قرارات النطاق.", "لا يمكن إثبات نجاح المشروع ولا رفض طلبات التغيير الخارجة عن غايته.",
                   "صغ كل هدف بصيغة قابلة للقياس: ما الذي سيتغير، بكم، ومتى.", "Objectives are the yardstick for success and the test for scope decisions.",
                   "Success cannot be shown and off-purpose change requests cannot be refused.", "Write each objective so it can be measured: what changes, by how much, by when.", "PMBOK: Project Charter · ISO 21502 §6.2"),
    "scope": ("حدود النطاق تمنع الزحف وتحدد ما يُسعَّر ويُجدول.", "زحف النطاق: أعمال غير ممولة تدخل المشروع فتؤخره وترفع تكلفته.",
              "حدد ما يشمله المشروع وما لا يشمله صراحةً، واربط كل بند بمخرج.", "The scope boundary stops creep and fixes what is priced and scheduled.",
              "Scope creep: unfunded work enters the project, delaying it and raising its cost.", "State what is in and what is out explicitly, and tie each item to a deliverable.", "PMBOK: Scope Statement · ISO 21502 §7.4"),
    "deliverables": ("المخرجات هي ما يستلمه المستفيد ويُبنى عليه هيكل العمل.", "خلاف عند الاستلام على ما كان مطلوباً، وهيكل عمل لا يغطي المطلوب.",
                     "عدّد المخرجات واكتب معيار قبول لكل منها ومن يعتمده.", "Deliverables are what the customer receives and what the WBS is built on.",
                     "Disputes at handover over what was required; a WBS that misses required work.", "List the deliverables with an acceptance criterion and an approver for each.", "PMBOK: Deliverables / WBS"),
    "phases": ("المراحل تبيّن طريقة التنفيذ ونقاط القرار.", "جدول وتكاليف مبنية على تصور غير متفق عليه لطريقة التنفيذ.",
               "اذكر المراحل الرئيسية وما يُنجز في كل منها وبوابة الانتقال بينها.", "Phases show how the work will be done and where decisions fall.",
               "Schedule and cost rest on an unagreed picture of how the work is delivered.", "Name the main phases, what each achieves and the gate between them.", "ISO 21502 §4.6 · PMBOK: Life cycle"),
    "schedule": ("التواريخ والمعالم أساس خط الأساس الزمني والالتزام أمام الجهة.", "لا خط أساس يقاس عليه التأخر، ولا مواعيد ملزمة للأطراف.",
                 "حدد تاريخي البداية والنهاية ومعلماً واحداً على الأقل لكل مرحلة بتاريخه.", "Dates and milestones are the schedule baseline and the commitment to the organisation.",
                 "No baseline to measure delay against and no binding dates for the parties.", "Give start and end dates and at least one dated milestone per phase.", "PMBOK: Milestone schedule · ISO 21502 §7.5"),
    "budget": ("الميزانية وتوزيعها أساس ضبط التكلفة والقيمة المكتسبة.", "لا يمكن ضبط الصرف ولا حساب مؤشرات الأداء المالي ولا تقدير الاحتياطي.",
               "اذكر الإجمالي ومصدر التمويل وتوزيعه على المراحل أو البنود واحتياطي الطوارئ.", "The budget and its breakdown are the basis of cost control and earned value.",
               "Spend cannot be controlled, cost indices cannot be computed, no reserve can be sized.", "Give the total, the funding source, its breakdown by phase or item and the contingency reserve.", "PMBOK: Cost baseline · ISO 21502 §7.6"),
    "resources": ("الموارد تحدد إمكانية التنفيذ في المدة المطلوبة.", "خطة غير قابلة للتنفيذ لغياب الكفاءات أو الأنظمة عند الحاجة.",
                  "حدد الأدوار المطلوبة وعددها ونسبة تفرغها والموارد التقنية اللازمة.", "Resources decide whether the plan is achievable in the time given.",
                  "A plan that cannot be delivered because skills or systems are not there when needed.", "State the roles needed, how many, their allocation and the technical resources.", "PMBOK: Resource requirements · ISO 21502 §7.7"),
    "stakeholders": ("معرفة أصحاب المصلحة وتوقعاتهم شرط لقبول المخرجات.", "مقاومة أو رفض متأخر من طرف لم يُشرك.",
                     "عدّد أصحاب المصلحة ودور كل منهم وتأثيره وما يتوقعه من المشروع.", "Knowing the stakeholders and what they expect is a condition for acceptance.",
                     "Late resistance or rejection from a party that was not engaged.", "List the stakeholders with each one's role, influence and expectation.", "PMBOK: Stakeholder register · ISO 21502 §7.12"),
    "roles": ("وضوح من يقرر ومن ينفذ يمنع تعطل القرارات.", "قرارات معلقة وتداخل في الصلاحيات.",
              "سمِّ الراعي ومدير المشروع وصلاحيات كل منهما، ومن يعتمد التغييرات والصرف.", "Clear decision and delivery roles stop decisions from stalling.",
              "Stalled decisions and overlapping authority.", "Name the sponsor and project manager with their authority, and who approves changes and spend.", "PMBOK: Authority of the PM · ISO 21502 §4.5"),
    "assumptions": ("الافتراضات والقيود هي ما بُنيت عليه الخطة وما يحدّها.", "افتراض غير معلن يسقط فيسقط معه الجدول دون إنذار.",
                    "اكتب الافتراضات التي تقوم عليها الخطة والقيود الزمنية والمالية والتنظيمية.", "Assumptions and constraints are what the plan rests on and what limits it.",
                    "An unstated assumption fails and takes the schedule with it without warning.", "Record the assumptions the plan depends on and the time, cost and regulatory constraints.", "PMBOK: Assumption log"),
    "dependencies": ("الاعتماديات الخارجية خارج سيطرة الفريق وتحتاج التزاماً من أصحابها.", "تأخر جهة خارجية يوقف المشروع دون اتفاق مسبق على موعد.",
                     "عدّد ما يعتمد عليه المشروع من جهات وأنظمة ومشاريع، ومن المسؤول عن كل منها.", "External dependencies are outside the team's control and need a commitment from their owners.",
                     "An outside party runs late and stops the project with no agreed date.", "List the parties, systems and projects the project depends on, and who owns each.", "ISO 21502 §7.5 · PMBOK: Dependencies"),
    "success": ("المؤشرات تحول الأهداف إلى أرقام تُتابع.", "لا دليل موضوعي على تحقق المنفعة عند الإغلاق.",
                "ضع لكل هدف مؤشراً بقيمة أساس ومستهدف وموعد قياس.", "KPIs turn objectives into numbers that can be tracked.",
                "No objective evidence at closure that the benefit was achieved.", "Give each objective an indicator with a baseline, a target and a measurement date.", "PMBOK: Success criteria · ISO 21502 §4.4"),
    "governance": ("الحوكمة تحدد كيف يُتابع المشروع ومتى يُصعَّد.", "مشكلات لا تصل إلى صاحب القرار في وقتها، وتغييرات بلا اعتماد.",
                   "حدد اللجنة التوجيهية ودورية اجتماعها، ودورية التقارير، وحدود التصعيد، وآلية ضبط التغيير.", "Governance sets how the project is monitored and when it is escalated.",
                   "Problems do not reach the decision-maker in time; changes go unapproved.", "Define the steering committee and its cadence, reporting cadence, escalation thresholds and change control.", "ISO 21502 §4.3 · PMBOK: Governance"),
    "risks": ("المخاطر الأولية تنبه الراعي لما قد يهدد القرار منذ البداية.", "اعتماد المشروع دون علم بأكبر ما يهدده، واحتياطي غير مبرر.",
              "اذكر أهم المخاطر مع احتمالية وأثر ومعالجة أولية لكل منها.", "Initial risks tell the sponsor what could threaten the decision from the start.",
              "The project is approved without sight of its largest threats and with an unjustified reserve.", "State the main risks with a probability, an impact and an initial response each.", "ISO 31000 §6.4 · PMBOK: Risk register"),
}
# Saudi context: which frameworks are binding and when (named for the user to verify applicability)
KSA = {
    "budget": ("ملزم للجهات الحكومية: نظام المنافسات والمشتريات الحكومية ولائحته التنفيذية عند التعاقد على بنود الميزانية.",
               "Binding for government entities: the Government Tenders and Procurement Law and its regulations when contracting budget items."),
    "governance": ("استرشادي: منهجيات مكاتب إدارة المشاريع الحكومية ومتطلبات الجهة الداخلية. تحقق من اللائحة المعتمدة في جهتك.",
                   "Guidance: government PMO methodologies and the entity's own requirements. Check the regulation adopted by your organisation."),
    "risks": ("ملزم للجهات الحكومية والجهات المالكة لبنية وطنية حساسة عند وجود أنظمة تقنية: الضوابط الأساسية للأمن السيبراني (الهيئة الوطنية للأمن السيبراني). "
              "ملزم عند معالجة بيانات شخصية: نظام حماية البيانات الشخصية.",
              "Binding for government entities and operators of critical national infrastructure where IT systems are involved: the Essential Cybersecurity Controls (National Cybersecurity Authority). "
              "Binding where personal data is processed: the Personal Data Protection Law."),
    "dependencies": ("استرشادي: التكامل مع المنصات الحكومية المشتركة يتطلب اتفاقاً مسبقاً مع الجهة المالكة.",
                     "Guidance: integration with shared government platforms needs prior agreement with the owning entity."),
}


def assess(d: dict, segments: list[Segment], ptype: str | None = None, size: str | None = None, custom: dict | None = None) -> dict:
    """Rule assessment of the 15 elements -> statuses, completeness %, gaps."""
    ar = d.get("language") == "ar"
    ptype = ptype if ptype in PROJECT_TYPES else detect_type(d)
    size = size if size in SIZES else detect_size(d)
    w = weights(ptype, size, custom)
    heads = _headings(segments)
    conflicts = d.get("conflicts", [])
    unverified = {f for f, v in d["profile"].items() if v.get("unverified")}
    prose = {f for f, v in d["profile"].items() if v.get("tag") == "ai" and not v.get("accepted_gap")}
    accepted = d.get("accepted_gaps") or {}
    els = []
    for key in EL:
        e = _rule_element(key, d, heads, ar)
        cf = [c for c in conflicts if _FIELD_EL.get(c.get("field"), c.get("field")) == key]
        if cf and e["status"] != "missing":
            e["status"], e["conflicts"] = "conflict", [c["message_ar" if ar else "message_en"] for c in cf]
        elif e["status"] == "complete" and any(_FIELD_EL.get(f) == key for f in unverified | prose):
            e["status"] = "verify"
        if key == "risks" and e["status"] == "complete" and any(r.get("rating_missing") for r in d.get("risks_extracted", [])):
            e["status"] = "verify"
        if key in accepted and e["status"] != "conflict":      # closed by content the user accepted in this session
            e["status"], e["accepted"] = "complete", accepted[key]
        e.update(name=EL[key]["ar" if ar else "en"], weight=w[key], credit=CREDIT[e["status"]], by="rules")
        els.append(e)
    return _finish(d, els, ptype, size, ar)


def _finish(d: dict, els: list[dict], ptype: str, size: str, ar: bool) -> dict:
    total = sum(e["weight"] for e in els) or 1
    pct = round(sum(e["weight"] * CREDIT[e["status"]] for e in els) * 100 / total, 1)
    counts = {s: sum(1 for e in els if e["status"] == s) for s in STATUSES}
    open_ = sorted([e for e in els if e["status"] != "complete" and e["weight"] > 0], key=lambda e: -(e["weight"] * (1 - CREDIT[e["status"]])))
    recs = []
    for e in open_[:6]:
        y = WHY[e["key"]]
        recs.append({"element": e["key"], "name": e["name"], "text": y[2] if ar else y[5], "gain": round(e["weight"] * (1 - CREDIT[e["status"]]) * 100 / total, 1)})
    return {"completeness": pct, "counts": counts, "elements": els, "recommendations": recs, "project_type": ptype, "size": size,
            "types": {k: v["ar" if ar else "en"] for k, v in PROJECT_TYPES.items()}, "sizes": {k: v["ar" if ar else "en"] for k, v in SIZES.items()},
            "at": datetime.utcnow().isoformat(timespec="seconds")}


def build_gaps(d: dict, assessment: dict, previous: list[dict] | None = None) -> list[dict]:
    """One gap per element that is not complete. Decisions already taken on a gap survive a re-assessment."""
    ar = d.get("language") == "ar"
    T = lambda a, e: a if ar else e
    old = {g["element"]: g for g in previous or []}
    out = []
    for e in assessment["elements"]:
        if e["status"] == "complete" or e["weight"] <= 0:
            continue
        y = WHY[e["key"]]
        what = []
        if e["absent"]:
            what.append(T("غير موجود: ", "Not present: ") + T("، ", ", ").join(e["absent"]))
        if e["weak"]:
            what.append(T("يحتاج تحسيناً: ", "Needs improvement: ") + T("، ", ", ").join(e["weak"]))
        if e.get("conflicts"):
            what.append(T("تعارض: ", "Conflict: ") + " ".join(e["conflicts"]))
        if e["status"] == "verify":
            what.append(T("قيمة استُنتجت ولم تُطابَق حرفياً مع نص الميثاق، وتحتاج تأكيدك.", "A value was inferred and not matched verbatim to the charter text; it needs your confirmation."))
        how = {"missing": T("لم يُعثر في الميثاق على حقل أو قسم أو جملة تتناول هذا العنصر.", "No field, section or sentence of the charter addresses this element."),
               "partial": T("وُجد جزء من العنصر وغاب الباقي عند مطابقة مكوناته مع محتوى الميثاق.", "Part of the element was found and the rest was absent when its components were checked against the charter."),
               "unclear": T("العنصر موجود لكن صياغته لا تكفي للتخطيط عليه.", "The element is present but its wording is not enough to plan on."),
               "conflict": T("قيمتان في الميثاق لا تتفقان.", "Two values in the charter do not agree."),
               "verify": T("العنصر موجود، ومصدر إحدى قيمه استنتاج لا نص صريح.", "The element is present; one of its values comes from inference, not explicit text.")}[e["status"]]
        g = {"id": e["key"], "element": e["key"], "name": e["name"], "status": e["status"], "weight": e["weight"],
             "description": " ".join(what), "reason": e.get("finding") or how, "importance": y[0] if ar else y[3], "impact": y[1] if ar else y[4],
             "recommendation": e.get("recommendation") or (y[2] if ar else y[5]), "reference": y[6], "ksa": (KSA.get(e["key"]) or (None, None))[0 if ar else 1],
             "original": _original(d, e["key"]), "proposal": None, "decision": "open", "history": [], "by": e.get("by", "rules")}
        prev = old.get(e["key"])
        if prev:
            g.update(proposal=prev.get("proposal"), history=prev.get("history", []), decision=prev.get("decision", "open") if prev.get("decision") != "accepted" else "open")
        out.append(g)
    return out


def _original(d: dict, key: str) -> str:
    kind, f = EL[key]["target"]
    P = lambda x: str((d["profile"].get(x) or {}).get("value") or "")
    L = lambda x: "\n".join("- " + str(i.get("name") or i.get("text") or "") + (f" — {i['role']}" if i.get("role") else "") for i in d["lists"].get(x, []))
    extra = {"scope": lambda: "\n".join(x for x in (P("scope"), ("خارج النطاق: " if d.get("language") == "ar" else "Out of scope: ") + P("out_of_scope") if P("out_of_scope") else "") if x),
             "assumptions": lambda: "\n".join(x for x in (L("assumptions"), L("constraints")) if x), "success": lambda: "\n".join(x for x in (L("kpis"), L("success_criteria")) if x),
             "schedule": lambda: "\n".join([f"{P('start_date')} → {P('end_date')}".strip(" →")] + [f"- {x['name']}: {x.get('target_date') or '?'}" for x in d.get("milestones", [])]).strip(),
             "budget": lambda: P("budget"), "roles": lambda: "\n".join(x for x in (P("sponsor"), P("manager"), P("business_owner"), L("roles")) if x),
             "risks": lambda: "\n".join("- " + r["title"] for r in d.get("risks_extracted", [])), "background": lambda: P("business_case") or P("description")}
    return (extra[key]() if key in extra else (P(f) if kind == "profile" else L(f))).strip()


# ------------------------------------------------------------------ proposed content
def _context(d: dict) -> dict:
    P = lambda f: (d["profile"].get(f) or {}).get("value")
    lst = lambda f: [str(i.get("name") or i.get("text")) for i in d["lists"].get(f, [])][:12]
    return {"name": P("name"), "description": P("description"), "business_case": P("business_case"), "scope": P("scope"), "out_of_scope": P("out_of_scope"),
            "sponsor": P("sponsor"), "manager": P("manager"), "budget": P("budget"), "start_date": P("start_date"), "end_date": P("end_date"),
            "objectives": lst("objectives"), "deliverables": lst("deliverables"), "stakeholders": lst("stakeholders"), "assumptions": lst("assumptions"),
            "constraints": lst("constraints"), "dependencies": lst("dependencies"), "kpis": lst("kpis"), "success_criteria": lst("success_criteria"),
            "milestones": [f"{x['name']} ({x.get('target_date') or 'no date'})" for x in d.get("milestones", [])][:10],
            "charter_risks": [r["title"] for r in d.get("risks_extracted", [])][:10]}


def propose_by_rules(d: dict, gap: dict) -> dict:
    """Without a model: what can be derived from the charter is derived; standard practice is offered as a recommendation;
    everything only the organisation knows is asked for. No fact is invented."""
    ar = d.get("language") == "ar"
    T = lambda a, e: a if ar else e
    c = _context(d)
    lines, needs = [], []

    def add(kind, text):
        lines.append({"kind": kind, "text": text})          # kind: confirmed | assumption | recommendation

    k = gap["element"]
    if k == "background":
        if c["description"]:
            add("confirmed", c["description"][:400])
        needs += [T("المشكلة أو الفرصة التي يعالجها المشروع بأرقامها", "The problem or opportunity the project addresses, with figures"), T("البدائل التي دُرست وسبب اختيار هذا الحل", "The options considered and why this one was chosen")]
        if c["objectives"]:
            add("assumption", T("يُنفَّذ المشروع لتحقيق: ", "The project is undertaken to achieve: ") + T("؛ ", "; ").join(c["objectives"][:3]))
    elif k == "objectives":
        for kp in c["kpis"][:4]:
            add("assumption", T(f"تحقيق المستهدف في مؤشر «{kp}»", f"Reach the target on the indicator “{kp}”"))
        for dl in c["deliverables"][:3]:
            add("assumption", T(f"تسليم «{dl}» ضمن المدة والميزانية المعتمدتين", f"Deliver “{dl}” within the approved time and budget"))
        needs.append(T("القيمة المستهدفة وتاريخ التحقق لكل هدف", "The target value and date for each objective"))
        if not c.get("business_case"):
            needs.append(T("الهدف الاستراتيجي للجهة الذي يخدمه المشروع", "The organisational strategic objective the project serves"))
    elif k == "scope":
        for dl in c["deliverables"][:6]:
            add("assumption", T(f"يشمل النطاق كل الأعمال اللازمة لإنتاج «{dl}» وقبوله", f"In scope: all work needed to produce “{dl}” and have it accepted"))
        add("recommendation", T("خارج النطاق: أي عمل لا يرتبط بمخرج من المخرجات المذكورة يحتاج طلب تغيير معتمداً.", "Out of scope: any work not tied to a listed deliverable needs an approved change request."))
        needs.append(T("ما تستثنيه الجهة صراحةً من المشروع", "What the organisation explicitly excludes from the project"))
    elif k == "deliverables":
        for o in c["objectives"][:4]:
            add("assumption", T(f"مخرج يحقق الهدف: {o}", f"A deliverable that achieves the objective: {o}"))
        add("recommendation", T("لكل مخرج: معيار قبول قابل للتحقق، ومن يعتمده، وموعد تسليمه.", "For each deliverable: a verifiable acceptance criterion, its approver and its due date."))
        needs.append(T("أسماء المخرجات كما يتوقعها المستفيد", "The deliverables as the customer expects them"))
    elif k == "phases":
        for n, (a, e) in enumerate([("التهيئة والانطلاق: تشكيل الفريق واعتماد خطة المشروع", "Initiation: form the team and approve the project plan"),
                                    ("التخطيط والتصميم: المتطلبات التفصيلية والتصميم واعتمادهما", "Planning and design: detailed requirements and design, both approved"),
                                    ("التنفيذ: إنتاج المخرجات", "Execution: produce the deliverables"),
                                    ("الاختبار والقبول: التحقق من المخرجات وقبولها", "Testing and acceptance: verify and accept the deliverables"),
                                    ("الإغلاق: التسليم والدروس المستفادة", "Closure: handover and lessons learned")], 1):
            add("recommendation", f"{n}. {T(a, e)}")
        add("assumption", T("دورة حياة تنبؤية من خمس مراحل؛ عدّلها إن كان التنفيذ تكرارياً.", "A five-phase predictive life cycle; change it if delivery is iterative."))
    elif k == "schedule":
        if c["start_date"] and c["end_date"]:
            add("confirmed", f"{c['start_date']} → {c['end_date']}")
        else:
            needs.append(T("تاريخا البداية والنهاية المعتمدان", "The approved start and end dates"))
        for m_ in c["milestones"]:
            add("confirmed", m_)
        add("recommendation", T("معلم واحد على الأقل لكل مرحلة: اعتماد الخطة، اعتماد التصميم، اكتمال التنفيذ، القبول النهائي.", "At least one milestone per phase: plan approved, design approved, execution complete, final acceptance."))
        needs.append(T("تاريخ كل معلم", "The date of each milestone"))
    elif k == "budget":
        if c["budget"]:
            add("confirmed", T(f"إجمالي الميزانية: {c['budget']:,.0f}", f"Total budget: {c['budget']:,.0f}"))
            add("recommendation", T("وزّع الميزانية على المراحل أو البنود، وخصص احتياطي طوارئ بناءً على تحليل المخاطر (يُحسب في خطوة المخاطر).", "Break the budget down by phase or item and set a contingency reserve from the risk analysis (calculated in the risk step)."))
        else:
            needs.append(T("إجمالي الميزانية المعتمدة ومصدر التمويل", "The approved total budget and the funding source"))
        needs.append(T("توزيع الميزانية على البنود الرئيسية", "The breakdown of the budget by main item"))
    elif k == "resources":
        add("recommendation", T("مدير مشروع متفرغ، ومحلل أعمال، وقائد تقني، وممثل عن الجهة المستفيدة، وممثل للجودة.", "A dedicated project manager, a business analyst, a technical lead, a customer representative and a quality representative."))
        needs += [T("عدد كل دور ونسبة تفرغه", "How many of each role and their allocation"), T("الأنظمة والتجهيزات التقنية اللازمة", "The systems and technical equipment needed")]
    elif k == "stakeholders":
        for who, role in ((c["sponsor"], T("راعي المشروع: يعتمد ويحل التصعيدات", "Sponsor: approves and resolves escalations")), (c["manager"], T("مدير المشروع: يقود التنفيذ", "Project manager: leads delivery"))):
            if who:
                add("confirmed", f"{who} — {role}")
        add("recommendation", T("أضف: الجهة المستفيدة، المستخدمون النهائيون، الإدارات المساندة (المالية، المشتريات، تقنية المعلومات)، والموردون.", "Add: the benefiting unit, end users, supporting departments (finance, procurement, IT) and suppliers."))
        needs.append(T("أسماء الأطراف المعنية وتوقعات كل منها", "The parties concerned and what each expects"))
    elif k == "roles":
        if not c["sponsor"]:
            needs.append(T("اسم راعي المشروع", "The project sponsor's name"))
        if not c["manager"]:
            needs.append(T("اسم مدير المشروع", "The project manager's name"))
        add("recommendation", T("الراعي: يعتمد الميثاق والتغييرات الجوهرية والصرف فوق حد الصلاحية، ويرأس اللجنة التوجيهية.", "Sponsor: approves the charter, major changes and spend above the authority limit; chairs the steering committee."))
        add("recommendation", T("مدير المشروع: يدير الخطة والفريق والتقارير، ويعتمد التغييرات ضمن حدود الانحراف المتفق عليها.", "Project manager: runs the plan, team and reporting; approves changes inside the agreed tolerances."))
        needs.append(T("حدود صلاحية مدير المشروع في الصرف والتغيير", "The project manager's authority limits for spend and change"))
    elif k == "assumptions":
        add("assumption", T("توفر الفريق والموارد المعتمدة طوال مدة المشروع.", "The approved team and resources stay available for the whole project."))
        add("assumption", T("اعتماد المخرجات خلال مهلة مراجعة متفق عليها.", "Deliverables are approved within an agreed review period."))
        if c["budget"]:
            add("confirmed", T(f"قيد مالي: عدم تجاوز الميزانية {c['budget']:,.0f}.", f"Cost constraint: not to exceed the budget of {c['budget']:,.0f}."))
        if c["end_date"]:
            add("confirmed", T(f"قيد زمني: الانتهاء في {c['end_date']}.", f"Time constraint: finish by {c['end_date']}."))
        needs.append(T("القيود التنظيمية أو التعاقدية الخاصة بالمشروع", "Regulatory or contractual constraints specific to the project"))
    elif k == "dependencies":
        needs.append(T("الجهات والأنظمة والمشاريع التي يعتمد عليها المشروع، ومسؤول كل منها", "The parties, systems and projects the project depends on, and each one's owner"))
        add("recommendation", T("وثّق لكل اعتمادية: ما المطلوب، ممن، ومتى، وما البديل إن تأخر.", "For each dependency record: what is needed, from whom, by when, and the fallback if it slips."))
    elif k == "success":
        for o in c["objectives"][:5]:
            add("assumption", T(f"مؤشر يقيس: {o}", f"An indicator that measures: {o}"))
        add("recommendation", T("معايير إدارة المشروع: التسليم ضمن ±10٪ من المدة والتكلفة المعتمدتين، وقبول كل المخرجات دون ملاحظات جوهرية.", "Project-management criteria: delivery within ±10% of approved time and cost, and all deliverables accepted without major findings."))
        needs.append(T("قيمة الأساس والمستهدف لكل مؤشر", "The baseline and target for each indicator"))
    elif k == "governance":
        for a, e in (("لجنة توجيهية برئاسة الراعي تجتمع شهرياً لمراجعة الأداء واعتماد التغييرات.", "A steering committee chaired by the sponsor meets monthly to review performance and approve changes."),
                     ("تقرير حالة أسبوعي من مدير المشروع، وتقرير شهري للجنة يتضمن مؤشري SPI و CPI والمخاطر الحرجة.", "A weekly status report from the project manager and a monthly committee report with SPI, CPI and critical risks."),
                     ("التصعيد: أي انحراف يتجاوز 10٪ في المدة أو التكلفة يُرفع للراعي خلال ثلاثة أيام عمل.", "Escalation: any deviation above 10% in time or cost goes to the sponsor within three working days."),
                     ("ضبط التغيير: طلب تغيير مكتوب، تحليل أثره، ثم اعتماده قبل التنفيذ.", "Change control: a written change request, impact analysis, then approval before work.")):
            add("recommendation", T(a, e))
        needs.append(T("أعضاء اللجنة التوجيهية وحدود الانحراف المعتمدة في جهتك", "The steering committee members and the tolerances adopted by your organisation"))
    elif k == "risks":
        for x in c["constraints"][:3]:
            add("assumption", T(f"خطر: تعذر الالتزام بالقيد «{x}»", f"Risk: the constraint “{x}” cannot be met"))
        for x in c["dependencies"][:3]:
            add("assumption", T(f"خطر: تأخر الاعتمادية «{x}»", f"Risk: the dependency “{x}” slips"))
        add("recommendation", T("السجل التفصيلي المرتبط بكل نشاط يُولَّد في خطوة «إطار المخاطر» بعد بناء هيكل العمل والجدول.", "The detailed register linked to every activity is generated in the “Risk framework” step, after the WBS and schedule."))
        needs.append(T("احتمالية وأثر كل خطر مذكور في الميثاق", "The probability and impact of each risk the charter states"))
    if not lines:
        add("recommendation", gap["recommendation"])
    return {"lines": lines, "needs": needs, "by": "rules", "model": None}


PROPOSE_SYSTEM = """You are a senior PMO consultant completing ONE element of a project charter. Work only from the project context given.
Write professional charter content in the charter's language, specific to this project, following PMI/PMBOK and ISO 21502 practice
(ISO 31000 for risk). Saudi regulations may be cited only as "check applicability", never as a fact about this organisation.
ABSOLUTE RULE: never invent a fact - no names, dates, amounts, counts or commitments that the context does not contain.
Where such a fact is required, put it in "needs" (what the user must supply) and write the line with a bracketed blank, e.g. [اسم الراعي].
Label every line: "confirmed" = taken from the context; "assumption" = a reasonable inference the user must confirm;
"recommendation" = standard practice you advise. Return 3 to 8 lines.
Schema: {"lines":[{"kind":"confirmed|assumption|recommendation","text":""}],"needs":["data only the organisation can supply"]}"""
_BLANK = re.compile(r"\[[^\]]{2,60}\]")
_NUMBER = re.compile(r"\d[\d,.]*")


def propose_by_model(db: Session, d: dict, gap: dict, instructions: str = "", user_id=None) -> dict:
    lang = "Arabic" if d.get("language") == "ar" else "English"
    ctx = _context(d)
    prev = (gap.get("proposal") or {}).get("lines") or []
    user = json.dumps({"element": gap["name"], "what_is_missing": gap["description"], "current_text": gap.get("original") or None, "project": ctx,
                       "previous_draft": [l["text"] for l in prev] or None, "user_instructions": instructions or None}, ensure_ascii=False)
    data = llm.complete_json(db, "charter_gap", PROPOSE_SYSTEM + f"\nWrite in {lang}.", user, max_tokens=1800, user_id=user_id, cache=not instructions)
    known = json.dumps(ctx, ensure_ascii=False)
    nums = set(x.replace(",", "") for x in _NUMBER.findall(normalize(known + " " + instructions)))
    lines = []
    for l in data.get("lines") or []:
        if not isinstance(l, dict) or not str(l.get("text") or "").strip():
            continue
        text, kind = str(l["text"]).strip()[:700], l.get("kind") if l.get("kind") in ("confirmed", "assumption", "recommendation") else "recommendation"
        body = _BLANK.sub("", normalize(text))
        new = [n for n in (x.replace(",", "") for x in _NUMBER.findall(body)) if len(n.replace(".", "")) >= 2 and n not in nums]
        if kind == "confirmed" and new:
            kind = "assumption"            # a figure the context does not contain cannot be "confirmed"
        lines.append({"kind": kind, "text": text, **({"check": True} if new else {})})
    if len(lines) < 2:
        raise llm.LLMError("The model returned no usable content.")
    return {"lines": lines[:10], "needs": [str(x)[:300] for x in (data.get("needs") or [])][:8], "by": "llm", "model": llm.public(db)["model"]}


def propose(db: Session, d: dict, gap: dict, instructions: str = "", user_id=None) -> dict:
    out, err = None, None
    if llm.is_on(db):
        try:
            out = propose_by_model(db, d, gap, instructions, user_id)
        except llm.LLMError as e:
            err = str(e)[:300]
    if out is None:
        out = propose_by_rules(d, gap)
        if err:
            out["llm_error"] = err
        if instructions:
            out["instructions_ignored"] = True      # the rule engine cannot follow free-text instructions; say so
    out.update(at=datetime.utcnow().isoformat(timespec="seconds"), instructions=instructions or None,
               version=len(gap.get("history") or []) + 1)
    return out


def apply(d: dict, gap: dict, lines: list[dict], edited: bool) -> None:
    """Write accepted content into the draft, tagged AI (accepted as proposed) or user (edited) - never as extracted.
    Statements (confirmed / assumption / the user's own text) go where that element lives; recommendations are advice and are
    kept as the element's notes, so a list of stakeholders or deliverables never fills with instructions."""
    kind, f = EL[gap["element"]]["target"]
    tag = "user" if edited else "ai"
    clean = lambda x: re.sub(r"^\s*(?:[-–•*▪]|\d+[.)\-])\s*", "", x).strip()
    facts_ = [clean(l["text"]) for l in lines if l.get("kind") != "recommendation" and len(clean(l["text"])) > 1]
    advice = [clean(l["text"]) for l in lines if l.get("kind") == "recommendation" and len(clean(l["text"])) > 1]
    undo(d, gap["id"])
    if kind == "profile" and facts_:
        old = d["profile"].get(f)
        joined = "\n".join(facts_)
        if old and old.get("value"):
            d["profile"][f] = {**old, "value": f"{old['value']}\n{joined}", "added": joined, "added_tag": tag, "accepted_gap": gap["id"], "before_gap": old["value"]}
        else:
            d["profile"][f] = {"value": joined, "raw": joined, "tag": tag, "source": None, "accepted_gap": gap["id"]}
    elif facts_:
        cur = list(d["lists"].get(f, []))
        for x in facts_:
            row = {"text": x, "tag": tag, "source": None, "accepted_gap": gap["id"]}
            if f == "stakeholders":
                parts = re.split(r"\s+[—–-]\s+|:\s+", x, 1)
                row.update(name=parts[0], role=parts[1] if len(parts) > 1 else "")
            cur.append(row)
        d["lists"][f] = cur
    if advice:
        d["lists"][f"{gap['element']}_notes"] = [{"text": x, "tag": tag, "source": None, "accepted_gap": gap["id"]} for x in advice]
    d["missing"] = [x for x in d.get("missing", []) if x not in d["profile"] and not d["lists"].get(x)]


def undo(d: dict, gid: str) -> None:
    """Remove what an accepted gap added (used when the user reopens it or accepts a new version)."""
    for f, v in list(d["profile"].items()):
        if v.get("accepted_gap") == gid:
            if "before_gap" in v:
                d["profile"][f] = {k: x for k, x in {**v, "value": v["before_gap"]}.items() if k not in ("added", "added_tag", "accepted_gap", "before_gap")}
            else:
                d["profile"].pop(f)
    for f, items in list(d["lists"].items()):
        kept = [i for i in items if i.get("accepted_gap") != gid]
        if kept:
            d["lists"][f] = kept
        elif len(kept) != len(items):
            d["lists"].pop(f)


# ------------------------------------------------------------------ the model's reading
REVIEW_SYSTEM = """You are a senior PMO reviewer assessing a project charter against 15 elements. You receive the charter text and a rule-based
pre-assessment. Read the charter for meaning: an element can be present under another heading or inside a paragraph, and it can be
present yet too vague to plan on. Find contradictions between elements (dates vs duration, budget vs scope, objectives vs deliverables,
owner vs approver ...). Do not invent content.
For each element return a status: complete | partial | missing | unclear | conflict | verify, with:
 "finding" - what you found or did not find, one or two sentences, specific to this charter;
 "recommendation" - the concrete action to fix it; "quote" - a short span copied character-for-character from the charter that
 supports a status of complete/partial/unclear/conflict (empty for missing).
Schema: {"elements":[{"key":"","status":"","finding":"","recommendation":"","quote":""}],
"contradictions":[{"elements":["key","key"],"message":"","quote":""}],"summary":"3 sentences: overall quality and the most important fix"}
Element keys: background, objectives, scope, deliverables, phases, schedule, budget, resources, stakeholders, roles, assumptions,
dependencies, success, governance, risks."""


def assess_by_model(db: Session, d: dict, segments: list[Segment], base: dict, user_id=None) -> dict:
    """Overlay the model's reading on the rule assessment. A status the model raises must be backed by a quote found in the charter."""
    ar = d.get("language") == "ar"
    text = "\n".join(f"[page {s.page}{' | ' + s.section if s.section else ''}]\n{s.text}" for s in segments)[:50_000]
    pre = [{"key": e["key"], "status": e["status"], "present": e["present"], "absent": e["absent"]} for e in base["elements"]]
    data = llm.complete_json(db, "charter_review", REVIEW_SYSTEM + f"\nWrite findings and recommendations in {'Arabic' if ar else 'English'}.",
                             json.dumps({"pre_assessment": pre}, ensure_ascii=False) + "\n\nCHARTER:\n" + text, max_tokens=4500, user_id=user_id)
    flat = [(re.sub(r"\s+", " ", normalize(s.text)), s) for s in segments]

    def located(q):
        qn = re.sub(r"\s+", " ", normalize(str(q or "")))
        return next(({"page": s.page, "section": s.section, "snippet": str(q)[:300]} for t, s in flat if len(qn) >= 5 and (qn in t or (len(qn) > 40 and qn[:40] in t))), None)

    by = {e["key"]: e for e in base["elements"]}
    rank = {"missing": 0, "conflict": 1, "unclear": 2, "partial": 3, "verify": 4, "complete": 5}
    for it in data.get("elements") or []:
        e = by.get(it.get("key")) if isinstance(it, dict) else None
        if not e or it.get("status") not in STATUSES:
            continue
        src = located(it.get("quote"))
        st = it["status"]
        if rank[st] > rank[e["status"]] and not src:
            st = "verify" if e["status"] != "missing" else e["status"]      # an upgrade without evidence is not accepted
        if st == "complete" and e["status"] == "missing" and src:
            st = "verify"                                                    # the rules found nothing: a person confirms
        e.update(status=st, finding=str(it.get("finding") or "")[:500], recommendation=str(it.get("recommendation") or "")[:500] or None, by="llm")
        if src:
            e["sources"] = [src] + e.get("sources", [])[:1]
    extra = []
    for c in data.get("contradictions") or []:
        if isinstance(c, dict) and c.get("message"):
            keys = [k for k in (c.get("elements") or []) if k in by]
            extra.append({"elements": keys, "message": str(c["message"])[:500], "source": located(c.get("quote")), "by": "llm"})
            for k in keys[:1]:
                if by[k]["status"] != "missing":
                    by[k]["status"] = "conflict"
                    by[k].setdefault("conflicts", []).append(str(c["message"])[:300])
    for e in base["elements"]:
        e["credit"] = CREDIT[e["status"]]
    out = _finish(d, base["elements"], base["project_type"], base["size"], ar)
    out.update(contradictions=extra, summary=str(data.get("summary") or "")[:900], by="llm", model=llm.public(db)["model"])
    return out


def review(db: Session, d: dict, segments: list[Segment], ptype=None, size=None, custom=None, user_id=None) -> dict:
    """Assessment + gaps, stored on the draft. Returns the draft."""
    base = assess(d, segments, ptype, size, custom)
    base.update(by="rules", contradictions=[], summary="")
    if llm.is_on(db):
        try:
            base = assess_by_model(db, d, segments, base, user_id)
        except llm.LLMError as e:
            base["llm_error"] = str(e)[:300]
    ar = d.get("language") == "ar"
    for c in d.get("conflicts", []):
        base["contradictions"].append({"elements": [_FIELD_EL.get(c.get("field"), c.get("field"))], "message": c["message_ar" if ar else "message_en"],
                                       "source": (c.get("sources") or [None])[0], "by": "llm" if c.get("tag") == "ai" else "rules"})
    seen, uniq = set(), []
    for c in base["contradictions"]:
        k = normalize(c["message"])[:80]
        if k not in seen:
            seen.add(k)
            uniq.append(c)
    base["contradictions"] = uniq
    if custom:
        base["custom_weights"] = custom
    d["assessment"] = base
    d["gap_items"] = build_gaps(d, base, d.get("gap_items"))
    return d
