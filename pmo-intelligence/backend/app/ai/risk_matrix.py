"""The risk matrix of a new project: risks derived from every activity, scored on four impact dimensions,
with a response plan, a financial analysis, residual risk and the links between risks.

Who decides what:
* which risks an activity carries: the connected language model, or - without one - a transparent rule set that
  reads each activity's nature, duration, cost, float, successors and resources;
* every number: this module. Score, level, escalation, losses, EMV, reserves and residual values are arithmetic
  on declared assumptions; a model never supplies them;
* every activity ends up linked to at least one risk, similar risks are merged, and correlated risks are not
  added twice into the total exposure.
Nothing here becomes project data until the user approves the risk section."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from ..engines import risk as risk_engine
from ..rag.text import normalize, tokens

CATEGORIES = {
    "financial": ("مالية", "Financial"), "governance": ("إدارية وتنظيمية", "Management and organisational"), "technical": ("تقنية", "Technical"),
    "schedule": ("الجدول الزمني", "Schedule"), "people": ("الموارد البشرية", "Human resources"), "procurement": ("المشتريات والتعاقدات", "Procurement and contracts"),
    "legal": ("قانونية وتنظيمية", "Legal and regulatory"), "quality": ("الجودة", "Quality"), "operational": ("تشغيلية", "Operational"),
    "cyber": ("الأمن السيبراني", "Cybersecurity"), "data": ("البيانات والخصوصية", "Data and privacy"), "stakeholder": ("أصحاب المصلحة", "Stakeholders"),
    "reputation": ("السمعة", "Reputation"), "strategic": ("استراتيجية", "Strategic"), "external": ("خارجية وبيئية", "External and environmental"),
}
STRATEGIES = {"avoid": ("تجنب", "Avoid"), "mitigate": ("تخفيف", "Mitigate"), "transfer": ("نقل", "Transfer"), "accept": ("قبول", "Accept")}
DIMS = ["financial", "schedule", "operational", "compliance"]
PROB_PCT = {1: 0.05, 2: 0.15, 3: 0.35, 4: 0.60, 5: 0.80}
SHARE = {1: 0.02, 2: 0.05, 3: 0.10, 4: 0.20, 5: 0.35}          # impact level -> share of the exposed cost / duration
TREAT_COST = {"avoid": 0.18, "mitigate": 0.12, "transfer": 0.06, "accept": 0.0}
OVERHEAD = 0.35                                                # share of the daily budget that keeps running while the project is delayed
DEFAULT_TOLERANCE = {"impact": 5, "residual_level": "moderate"}
ASSUMPTIONS = {
    "ar": ["احتمالية الحدوث تُحوَّل إلى نسبة: 1=5٪، 2=15٪، 3=35٪، 4=60٪، 5=80٪.",
           "الخسارة المرجحة = حصة من تكلفة الأنشطة المتأثرة + أيام التأخير المتوقعة × التكلفة اليومية للمشروع × 35٪ (تكاليف مستمرة أثناء التأخير).",
           "الخسارة المتفائلة = 40٪ من المرجحة، والمتشائمة = 200٪ منها، والخسارة المتوقعة بتقدير PERT = (متفائلة + 4 × مرجحة + متشائمة) ÷ 6.",
           "القيمة النقدية المتوقعة EMV = نسبة الاحتمالية × الخسارة المتوقعة.",
           "تكلفة المعالجة تقدير أولي: تجنب 18٪، تخفيف 12٪، نقل 6٪ من الخسارة المرجحة، والقبول بلا تكلفة معالجة.",
           "المخاطر المترابطة (سبب جذري مشترك أو خطر يسبب آخر) تُحتسب في الإجمالي مرة واحدة: أكبرها كاملاً و50٪ من البقية.",
           "كل هذه القيم تقديرات تخطيط تحتاج مراجعتك، وليست بيانات فعلية."],
    "en": ["Probability is converted to a percentage: 1=5%, 2=15%, 3=35%, 4=60%, 5=80%.",
           "Likely loss = a share of the cost of the affected activities + expected delay days × the project's daily cost × 35% (costs that keep running during a delay).",
           "Optimistic loss = 40% of likely, pessimistic = 200% of it; expected loss by PERT = (optimistic + 4 × likely + pessimistic) ÷ 6.",
           "Expected monetary value EMV = probability percentage × expected loss.",
           "Treatment cost is a first estimate: avoid 18%, mitigate 12%, transfer 6% of the likely loss; acceptance has no treatment cost.",
           "Correlated risks (a shared root cause, or one risk causing another) count once in the total: the largest in full plus 50% of the others.",
           "All of these are planning estimates for you to review, not actual data."],
}

# driver: what in an activity gives rise to a risk. (key, category, sub ar/en, keywords, P, operational, compliance, cost share, delay share, strategy,
#          cause, event, effect, indicators, preventive, corrective, contingency, metric) - each text as (ar, en)
_D = [
 ("procurement", "procurement", ("توريد", "Supply"), ("توريد", "شراء", "مورد", "استلام", "شحن", "supply", "procure", "purchase", "vendor", "deliver", "shipment"), 3, 3, 2, .15, .30, "transfer",
  ("اعتماد النشاط على مورد خارجي وسلسلة إمداد خارج سيطرة الفريق", "the activity depends on an outside supplier and a supply chain the team does not control"),
  ("يتأخر التوريد أو يصل غير مطابق للمواصفات", "the supply arrives late or does not meet the specification"),
  ("توقف الأنشطة اللاحقة وتكاليف إضافية لإعادة التوريد", "following activities stop and re-supply adds cost"),
  [("تجاوز المورد موعد تأكيد أمر الشراء", "The supplier misses the purchase-order confirmation date"), ("تقرير الشحن يتأخر عن الموعد المتفق عليه", "The shipping report is later than agreed")],
  [("تضمين العقد غرامات تأخير وجدول تسليم ملزماً", "Put delay penalties and a binding delivery schedule in the contract"), ("طلب البنود طويلة مدة التوريد في أول المشروع", "Order long-lead items at the start of the project")],
  [("تصعيد للمورد وتفعيل بند الغرامة", "Escalate to the supplier and invoke the penalty clause")], ("التحول إلى مورد بديل مؤهل مسبقاً", "Switch to a pre-qualified alternative supplier"),
  ("نسبة التسليم في الموعد ≥ 95٪", "On-time delivery ≥ 95%")),
 ("contract", "procurement", ("تعاقد", "Contracting"), ("تعاقد", "عقد", "ترسيه", "منافسه", "عروض", "contract", "tender", "award", "bid", "rfp"), 3, 2, 4, .08, .35, "mitigate",
  ("طول إجراءات الطرح والترسية وتعدد جهات الاعتماد", "the tendering and award procedure is long and needs several approvals"),
  ("تتأخر الترسية أو يُعاد الطرح", "the award is delayed or the tender is re-issued"),
  ("تأخر بدء التنفيذ وضغط على بقية الجدول", "the start of execution is delayed and the rest of the schedule is squeezed"),
  [("عدد العروض المستلمة أقل من ثلاثة", "Fewer than three bids received"), ("تجاوز مدة التقييم المخططة", "The planned evaluation period is exceeded")],
  [("تجهيز كراسة الشروط ومعايير التقييم قبل موعد الطرح", "Prepare the tender documents and evaluation criteria before the issue date"), ("حجز مواعيد لجنة الترسية مسبقاً", "Book the award committee's dates in advance")],
  [("طلب تمديد معتمد أو مسار شراء بديل نظامي", "Seek an approved extension or a lawful alternative procurement route")], ("إعادة ترتيب الأنشطة غير المعتمدة على العقد لتبدأ أولاً", "Resequence activities that do not depend on the contract to start first"),
  ("توقيع العقد في موعده المخطط", "Contract signed on the planned date")),
 ("integration", "technical", ("تكامل الأنظمة", "Systems integration"), ("تكامل", "ربط", "واجهات", "integration", "interface", "api", "connect"), 4, 4, 2, .20, .30, "mitigate",
  ("اختلاف المواصفات التقنية بين الأنظمة واعتماد الربط على جهة أخرى", "technical specifications differ between systems and the link depends on another party"),
  ("يفشل التكامل أو يتأخر اكتماله", "the integration fails or completes late"),
  ("تعطل وظائف تعتمد على الربط وتأخر الإطلاق", "functions that rely on the link do not work and the launch slips"),
  [("فشل اختبارات الربط الأولية", "Early interface tests fail"), ("عدم استلام وثائق الواجهات في موعدها", "Interface documents are not received on time")],
  [("الاتفاق على مواصفات الواجهات كتابياً قبل التطوير", "Agree the interface specifications in writing before development"), ("بيئة اختبار مشتركة واختبار ربط مبكر", "A shared test environment and early integration testing")],
  [("فريق مشترك لحل أعطال الربط يومياً", "A joint team resolves integration defects daily")], ("إطلاق مرحلي بوظائف لا تعتمد على الربط", "A phased launch with functions that do not depend on the link"),
  ("نجاح 100٪ من حالات اختبار الربط", "100% of integration test cases pass")),
 ("migration", "data", ("ترحيل البيانات", "Data migration"), ("ترحيل", "نقل البيانات", "تحويل البيانات", "migration", "migrate", "data transfer", "cutover"), 3, 4, 3, .15, .25, "mitigate",
  ("تفاوت جودة البيانات المصدر وحجمها", "the source data varies in quality and volume"),
  ("تُفقد بيانات أو تُرحَّل ناقصة أو خاطئة", "data is lost or migrated incomplete or wrong"),
  ("انقطاع الخدمة وإعادة الترحيل وفقدان الثقة في النظام", "service interruption, a repeat migration and loss of trust in the system"),
  [("نسبة أخطاء مرتفعة في الترحيل التجريبي", "A high error rate in the trial migration"), ("فروق في مطابقة الأعداد بعد الترحيل", "Count reconciliation differences after migration")],
  [("تنظيف البيانات وترحيل تجريبي كامل قبل الفعلي", "Cleanse the data and run a full trial migration first"), ("نسخة احتياطية موثقة قبل كل نافذة ترحيل", "A verified backup before every migration window")],
  [("تصحيح السجلات المرفوضة وإعادة ترحيلها", "Correct and re-migrate rejected records")], ("خطة تراجع إلى النظام السابق خلال نافذة محددة", "A rollback plan to the previous system within a set window"),
  ("مطابقة 100٪ من السجلات بعد الترحيل", "100% of records reconciled after migration")),
 ("development", "technical", ("تطوير وبناء", "Build"), ("تطوير", "برمج", "بناء", "انشاء", "تنفيذ", "develop", "build", "construct", "implement", "coding"), 3, 3, 1, .15, .25, "mitigate",
  ("تعقيد الأعمال وعدم اكتمال المتطلبات عند البدء", "the work is complex and requirements are incomplete at the start"),
  ("تتجاوز أعمال التنفيذ المدة أو تظهر عيوب جوهرية", "the build overruns or major defects appear"),
  ("إعادة عمل وتأخر المخرجات وزيادة التكلفة", "rework, late deliverables and added cost"),
  [("إنجاز أقل من المخطط بـ 15٪ عند منتصف المدة", "Progress 15% under plan at mid-point"), ("ارتفاع عدد العيوب المفتوحة أسبوعاً بعد أسبوع", "Open defects rise week on week")],
  [("تقسيم العمل إلى دورات قصيرة بمراجعة في نهاية كل منها", "Split the work into short cycles with a review at the end of each"), ("تجميد المتطلبات قبل البدء وضبط أي تغيير", "Freeze requirements before starting and control any change")],
  [("إضافة موارد مؤقتة للمهام المتأخرة", "Add temporary resources to late tasks")], ("تأجيل الوظائف منخفضة الأولوية إلى إصدار لاحق باعتماد", "Defer low-priority functions to a later release, with approval"),
  ("انحراف الجدول ≤ 10٪ في كل دورة", "Schedule variance ≤ 10% per cycle")),
 ("design", "technical", ("التصميم", "Design"), ("تصميم", "معماري", "مخطط", "نموذج اولي", "design", "architecture", "blueprint", "prototype"), 3, 3, 2, .10, .25, "mitigate",
  ("تعدد أطراف المراجعة واختلاف توقعاتهم من التصميم", "many reviewers with different expectations of the design"),
  ("يُرفض التصميم أو يُعاد أكثر من مرة", "the design is rejected or reworked more than once"),
  ("تأخر بدء التنفيذ وإعادة عمل مكلفة لاحقاً", "execution starts late and costly rework follows"),
  [("ملاحظات جوهرية في المراجعة الأولى", "Major comments at the first review"), ("تجاوز مهلة المراجعة بخمسة أيام عمل", "The review deadline is missed by five working days")],
  [("ورشة اعتماد للتصميم مع أصحاب القرار", "A design sign-off workshop with the decision-makers"), ("عرض نموذج أولي مبكر قبل التصميم التفصيلي", "Show an early prototype before detailed design")],
  [("جلسة حسم للملاحظات المتعارضة برئاسة الراعي", "A session chaired by the sponsor to settle conflicting comments")], ("البدء بالأجزاء المعتمدة من التصميم", "Start on the approved parts of the design"),
  ("اعتماد التصميم في دورة مراجعة واحدة", "Design approved in one review cycle")),
 ("requirements", "stakeholder", ("المتطلبات", "Requirements"), ("متطلبات", "تحليل", "دراسه الوضع", "احتياجات", "requirement", "analysis", "as-is", "needs"), 3, 3, 2, .10, .20, "mitigate",
  ("عدم توفر أصحاب المصلحة أو اختلافهم على المتطلبات", "stakeholders are unavailable or disagree on the requirements"),
  ("تبقى المتطلبات ناقصة أو تتغير بعد اعتمادها", "requirements stay incomplete or change after approval"),
  ("زحف النطاق وإعادة عمل في التصميم والتنفيذ", "scope creep and rework in design and build"),
  [("غياب ممثلي الجهة عن ورش المتطلبات", "Customer representatives miss requirements workshops"), ("طلبات تغيير متكررة بعد الاعتماد", "Repeated change requests after sign-off")],
  [("تسمية ممثل معتمد لكل جهة مستفيدة", "Name an authorised representative for each benefiting unit"), ("توثيق المتطلبات واعتمادها كتابياً", "Document the requirements and sign them off in writing")],
  [("تحليل أثر كل تغيير واعتماده قبل قبوله", "Analyse and approve the impact of each change before accepting it")], ("تجميد النطاق عند آخر نسخة معتمدة", "Freeze the scope at the last approved version"),
  ("عدد طلبات التغيير بعد الاعتماد ≤ 5", "Change requests after sign-off ≤ 5")),
 ("testing", "quality", ("الاختبار والقبول", "Testing and acceptance"), ("اختبار", "فحص", "تحقق", "قبول", "test", "verification", "acceptance", "uat", "quality"), 3, 3, 3, .10, .25, "mitigate",
  ("ضيق مدة الاختبار واعتمادها على جاهزية ما قبلها", "the test window is short and depends on what precedes it being ready"),
  ("تُكتشف عيوب جوهرية متأخرة أو يُرفض القبول", "major defects are found late or acceptance is refused"),
  ("تأخر الإطلاق وتكلفة تصحيح وإعادة اختبار", "the launch slips, with the cost of fixing and retesting"),
  [("معدل نجاح حالات الاختبار أقل من 85٪", "Test pass rate below 85%"), ("عيوب حرجة مفتوحة قبل أسبوع من القبول", "Critical defects open a week before acceptance")],
  [("إعداد حالات الاختبار ومعايير القبول مع بدء التنفيذ", "Write test cases and acceptance criteria when the build starts"), ("اختبار مبكر متدرج بدل اختبار واحد في النهاية", "Test early and progressively, not once at the end")],
  [("دورة تصحيح مخصصة للعيوب الحرجة", "A dedicated fix cycle for critical defects")], ("قبول مشروط بخطة معالجة للعيوب غير الحرجة", "Conditional acceptance with a plan for non-critical defects"),
  ("صفر عيوب حرجة عند القبول", "Zero critical defects at acceptance")),
 ("approval", "governance", ("الاعتمادات", "Approvals"), ("اعتماد", "موافقه", "توقيع", "مراجعه", "approval", "sign-off", "review", "endorse"), 3, 2, 3, .03, .30, "mitigate",
  ("تعدد مستويات الاعتماد وانشغال أصحاب الصلاحية", "several approval levels and busy approvers"),
  ("يتأخر الاعتماد عن موعده", "the approval is given late"),
  ("توقف الأنشطة المعتمدة عليه وتأخر المعالم", "dependent activities stop and milestones slip"),
  [("مرور ثلاثة أيام عمل دون رد على طلب الاعتماد", "Three working days pass with no reply to the approval request"), ("إلغاء جلسة الاعتماد المجدولة", "The scheduled approval session is cancelled")],
  [("تحديد مهلة اعتماد ملزمة ومفوَّض بديل", "Set a binding approval period and a delegate"), ("جدولة جلسات الاعتماد عند إعداد الخطة", "Schedule approval sessions when the plan is made")],
  [("تصعيد للراعي بعد تجاوز المهلة", "Escalate to the sponsor once the period is exceeded")], ("متابعة الأعمال غير المتأثرة بالتوازي", "Continue unaffected work in parallel"),
  ("متوسط زمن الاعتماد ≤ 5 أيام عمل", "Average approval time ≤ 5 working days")),
 ("training", "people", ("التدريب والتأهيل", "Training"), ("تدريب", "توعيه", "تاهيل", "نقل المعرفه", "train", "awareness", "onboard", "knowledge transfer"), 3, 3, 1, .08, .15, "mitigate",
  ("انشغال المتدربين بأعمالهم وتفاوت مستوياتهم", "trainees are busy with their jobs and vary in level"),
  ("لا يكتمل التدريب أو لا يحقق الكفاءة المطلوبة", "training is not completed or does not reach the required competence"),
  ("ضعف استخدام المخرجات وارتفاع طلبات الدعم بعد الإطلاق", "poor use of the deliverables and more support requests after launch"),
  [("نسبة حضور أقل من 80٪", "Attendance below 80%"), ("نتائج تقييم بعد التدريب دون المستوى", "Post-training assessment results below standard")],
  [("اعتماد جدول التدريب من مديري الإدارات", "Have department heads approve the training schedule"), ("تدريب مدربين داخليين", "Train internal trainers")],
  [("جلسات تعويضية للمتغيبين", "Catch-up sessions for those who missed")], ("دعم ميداني مكثف في أول شهر تشغيل", "Intensive floor support in the first month of operation"),
  ("اجتياز 90٪ من المتدربين التقييم", "90% of trainees pass the assessment")),
 ("security", "cyber", ("الضوابط الأمنية", "Security controls"), ("امن", "سيبراني", "اختراق", "صلاحيات", "تشفير", "security", "cyber", "penetration", "access control", "encryption"), 3, 4, 5, .12, .20, "mitigate",
  ("عدم استيفاء الضوابط الأمنية قبل التشغيل", "security controls are not met before go-live"),
  ("تُكتشف ثغرات أو يُرفض الاعتماد الأمني", "vulnerabilities are found or security approval is refused"),
  ("منع الإطلاق أو تعرض الأنظمة والبيانات للاختراق ومخالفة تنظيمية", "the launch is blocked, or systems and data are exposed and a regulatory breach occurs"),
  [("ثغرات عالية الخطورة في الفحص الأمني", "High-severity findings in the security scan"), ("عدم إغلاق ملاحظات المراجعة الأمنية في موعدها", "Security review findings not closed on time")],
  [("إشراك إدارة الأمن السيبراني من مرحلة التصميم", "Involve the cybersecurity function from the design stage"), ("مراجعة أمنية للتصميم واختبار اختراق قبل الإطلاق", "A security design review and a penetration test before launch")],
  [("معالجة الثغرات حسب خطورتها قبل الاعتماد", "Fix findings by severity before approval")], ("عزل المكون المتأثر وتأجيل تشغيله", "Isolate the affected component and defer its go-live"),
  ("إغلاق 100٪ من الثغرات الحرجة والعالية قبل الإطلاق", "100% of critical and high findings closed before launch")),
 ("data", "data", ("حماية البيانات", "Data protection"), ("بيانات شخصيه", "خصوصيه", "سريه", "بيانات المستفيدين", "personal data", "privacy", "confidential", "pii"), 2, 3, 5, .10, .10, "avoid",
  ("معالجة بيانات شخصية أو حساسة دون ضوابط موثقة", "personal or sensitive data is processed without documented controls"),
  ("تُسرَّب بيانات أو تُعالَج بما يخالف المتطلبات النظامية", "data is leaked or processed in breach of legal requirements"),
  ("مساءلة نظامية وغرامات وضرر على سمعة الجهة", "legal liability, fines and damage to the organisation's reputation"),
  [("وجود بيانات حقيقية في بيئات الاختبار", "Real data present in test environments"), ("صلاحيات وصول أوسع من الحاجة", "Access rights wider than needed")],
  [("تصنيف البيانات وتقييم أثر الخصوصية قبل المعالجة", "Classify the data and assess the privacy impact before processing"), ("إخفاء البيانات في البيئات غير الإنتاجية", "Mask data in non-production environments")],
  [("إيقاف المعالجة المخالفة وتصحيح الصلاحيات", "Stop the non-compliant processing and correct access rights")], ("تفعيل إجراء الإبلاغ عن حوادث البيانات", "Invoke the data-incident notification procedure"),
  ("صفر حوادث تسريب بيانات", "Zero data-leak incidents")),
 ("installation", "operational", ("التركيب والتهيئة", "Installation and setup"), ("تركيب", "تجهيز", "تهيئه", "اعداد البيئه", "install", "setup", "commission", "configure", "environment"), 3, 4, 2, .12, .25, "mitigate",
  ("عدم جاهزية الموقع أو البيئة وتزامن التركيب مع التشغيل القائم", "the site or environment is not ready and installation runs alongside live operations"),
  ("يتعطل التركيب أو تتأثر الخدمات القائمة", "installation is held up or existing services are affected"),
  ("انقطاع خدمة وتأخر التشغيل", "service interruption and a late start of operation"),
  [("عدم اكتمال تجهيز الموقع قبل أسبوع من التركيب", "Site preparation incomplete a week before installation"), ("بلاغات أعطال أثناء نوافذ التركيب", "Fault reports during installation windows")],
  [("معاينة الموقع واعتماد جاهزيته قبل التوريد", "Survey the site and sign off its readiness before delivery"), ("التركيب في نوافذ خارج أوقات الذروة", "Install in windows outside peak hours")],
  [("فريق دعم حاضر أثناء كل نافذة تركيب", "A support team present during every installation window")], ("خطة تراجع لكل نافذة تركيب", "A rollback plan for every installation window"),
  ("صفر انقطاعات غير مخططة أثناء التركيب", "Zero unplanned outages during installation")),
 ("launch", "operational", ("الإطلاق والتشغيل", "Launch and operation"), ("اطلاق", "تشغيل", "تدشين", "انتقال", "launch", "go-live", "rollout", "operate", "deployment", "transition"), 3, 5, 3, .15, .20, "mitigate",
  ("عدم اكتمال الجاهزية التشغيلية والدعم عند الإطلاق", "operational readiness and support are incomplete at launch"),
  ("يتعثر الإطلاق أو تتعطل الخدمة بعده", "the launch falters or the service fails afterwards"),
  ("توقف الخدمة عن المستفيدين وضرر على سمعة الجهة", "the service stops for its users and the organisation's reputation suffers"),
  [("بنود مفتوحة في قائمة جاهزية الإطلاق", "Open items on the launch-readiness checklist"), ("بلاغات حرجة في التشغيل التجريبي", "Critical incidents in the pilot")],
  [("قائمة جاهزية معتمدة وتشغيل تجريبي قبل الإطلاق", "An approved readiness checklist and a pilot before launch"), ("إطلاق مرحلي على مجموعات", "A phased rollout by group")],
  [("غرفة عمليات للإطلاق لمعالجة البلاغات فوراً", "A launch control room to handle incidents at once")], ("التراجع إلى الوضع السابق وفق معايير محددة سلفاً", "Roll back to the previous state against criteria set in advance"),
  ("توفر الخدمة ≥ 99٪ في أول شهر", "Service availability ≥ 99% in the first month")),
 ("change", "stakeholder", ("إدارة التغيير", "Change management"), ("تغيير", "تحول", "تبني", "مقاومه", "change management", "adoption", "transformation"), 3, 3, 1, .08, .15, "mitigate",
  ("تغيّر أساليب العمل المعتادة دون تهيئة كافية للمتأثرين", "familiar ways of working change without enough preparation of those affected"),
  ("يقاوم المستخدمون التغيير أو لا يتبنون المخرجات", "users resist the change or do not adopt the deliverables"),
  ("عدم تحقق المنافع المستهدفة من المشروع", "the project's intended benefits are not realised"),
  [("انخفاض نسب استخدام النظام بعد الإطلاق", "Low usage after launch"), ("شكاوى متكررة من الإدارات المتأثرة", "Repeated complaints from affected departments")],
  [("خطة تواصل وسفراء تغيير في كل إدارة", "A communication plan and change champions in each department"), ("إشراك المستخدمين في الاختبار والتصميم", "Involve users in testing and design")],
  [("جلسات استماع ومعالجة أسباب المقاومة", "Listening sessions and action on the causes of resistance")], ("دعم الإدارة العليا المعلن وربط التبني بالأهداف", "Visible senior backing and adoption tied to objectives"),
  ("نسبة تبني ≥ 80٪ خلال ثلاثة أشهر", "Adoption ≥ 80% within three months")),
 ("mobilise", "people", ("تعبئة الفريق", "Team mobilisation"), ("تعبئه الفريق", "تشكيل الفريق", "انطلاق", "kick-off", "kickoff", "mobilis", "mobiliz", "team formation"), 3, 3, 1, .05, .25, "mitigate",
  ("عدم تفرغ الكفاءات المطلوبة أو تأخر تسميتها", "the required people are not released or are named late"),
  ("يبدأ المشروع بفريق ناقص", "the project starts with an incomplete team"),
  ("تأخر الأنشطة الأولى وضعف جودة التخطيط", "early activities slip and planning quality suffers"),
  [("أدوار رئيسية بلا تسمية عند اجتماع الانطلاق", "Key roles unnamed at kick-off"), ("تخصيص أقل من 80٪ من المخطط", "Allocation below 80% of plan")],
  [("اعتماد تفرغ الفريق من مديري الإدارات قبل البدء", "Have department heads approve the team's release before the start"), ("تسمية بديل لكل دور رئيسي", "Name a backup for each key role")],
  [("تصعيد نقص الموارد للراعي", "Escalate the resource shortfall to the sponsor")], ("الاستعانة بموارد خارجية مؤقتة", "Bring in temporary outside resources"),
  ("اكتمال تسمية الفريق قبل الانطلاق", "Team fully named before kick-off")),
 ("closure", "governance", ("الإغلاق والتسليم", "Closure and handover"), ("اغلاق", "تسليم نهائي", "دروس مستفاده", "ارشفه", "closure", "close-out", "handover", "lessons learned"), 2, 3, 3, .04, .15, "mitigate",
  ("عدم تحديد جهة تستلم المخرجات وتشغلها بعد المشروع", "no unit is named to take over and operate the deliverables after the project"),
  ("يتعذر التسليم النهائي أو تبقى التزامات مفتوحة", "final handover cannot be completed or obligations stay open"),
  ("بقاء المشروع مفتوحاً وتحمل تكاليف تشغيل غير مخططة", "the project stays open and unplanned operating costs are carried"),
  [("عدم تسمية مالك تشغيلي قبل الاختبار", "No operational owner named before testing"), ("بنود معلقة في محضر التسليم", "Open items on the handover record")],
  [("تسمية الجهة المشغلة وإشراكها من مرحلة التصميم", "Name the operating unit and involve it from design"), ("قائمة تسليم معتمدة تشمل الوثائق والتدريب والضمان", "An approved handover list covering documents, training and warranty")],
  [("خطة إقفال للبنود المعلقة بمسؤول وموعد", "A close-out plan for open items with an owner and date")], ("فترة دعم انتقالية محددة المدة", "A fixed-term transition support period"),
  ("توقيع محضر التسليم النهائي دون بنود معلقة", "Final handover signed with no open items")),
]
DRIVERS = {d[0]: {"key": d[0], "cat": d[1], "sub": d[2], "kw": tuple(normalize(k) for k in d[3]), "p": d[4], "op": d[5], "comp": d[6], "cost": d[7], "delay": d[8],
                  "strategy": d[9], "cause": d[10], "event": d[11], "effect": d[12], "ind": d[13], "prev": d[14], "corr": d[15], "cont": d[16], "metric": d[17]} for d in _D}
# structural drivers: read from the plan itself, not from words
DRIVERS.update({
 "critical_path": {"key": "critical_path", "cat": "schedule", "sub": ("المسار الحرج", "Critical path"), "kw": (), "p": 3, "op": 2, "comp": 1, "cost": .05, "delay": .30, "strategy": "mitigate",
  "cause": ("وقوع النشاط على المسار الحرج بلا فائض زمني مع طول مدته", "the activity is on the critical path with no float and a long duration"),
  "event": ("يتأخر النشاط عن مدته المخططة", "the activity overruns its planned duration"), "effect": ("تأخر تاريخ انتهاء المشروع يوماً بيوم", "the project end date slips day for day"),
  "ind": [("إنجاز أقل من المخطط بـ 10٪ عند منتصف المدة", "Progress 10% under plan at mid-point"), ("استهلاك الفائض الزمني للأنشطة السابقة", "Float on preceding activities is used up")],
  "prev": [("متابعة يومية للنشاط وحماية موارده من السحب", "Track the activity daily and protect its resources"), ("تجهيز مدخلات النشاط قبل بدايته بأسبوع", "Have the activity's inputs ready a week before it starts")],
  "corr": [("ضغط المدة بموارد إضافية", "Crash the duration with extra resources")], "cont": ("تنفيذ الأنشطة اللاحقة بالتوازي حيث أمكن", "Fast-track following activities where possible"), "metric": ("انحراف النشاط ≤ 5٪ من مدته", "Activity variance ≤ 5% of its duration")},
 "cost_weight": {"key": "cost_weight", "cat": "financial", "sub": ("تركز التكلفة", "Cost concentration"), "kw": (), "p": 3, "op": 2, "comp": 2, "cost": .15, "delay": .05, "strategy": "mitigate",
  "cause": ("تركز حصة كبيرة من الميزانية في هذا النشاط مع تقدير أولي للتكلفة", "a large share of the budget sits in this activity on a first cost estimate"),
  "event": ("تتجاوز التكلفة الفعلية التقدير", "actual cost exceeds the estimate"), "effect": ("استنزاف احتياطي المشروع أو تقليص النطاق", "the project reserve is drained or scope is cut"),
  "ind": [("عروض الأسعار أعلى من التقدير بأكثر من 10٪", "Quotations more than 10% above the estimate"), ("مؤشر أداء التكلفة CPI أقل من 0.95", "Cost performance index below 0.95")],
  "prev": [("تفصيل تقدير التكلفة والحصول على عروض استرشادية", "Detail the cost estimate and obtain indicative quotations"), ("ضبط الالتزامات قبل التعاقد", "Control commitments before contracting")],
  "corr": [("مراجعة البنود وإعادة التفاوض على الأسعار", "Review the items and renegotiate prices")], "cont": ("السحب من احتياطي الطوارئ باعتماد", "Draw on the contingency reserve, with approval"), "metric": ("انحراف تكلفة النشاط ≤ 5٪", "Activity cost variance ≤ 5%")},
 "hub": {"key": "hub", "cat": "schedule", "sub": ("نشاط محوري", "Hub activity"), "kw": (), "p": 3, "op": 3, "comp": 1, "cost": .05, "delay": .25, "strategy": "mitigate",
  "cause": ("اعتماد عدة أنشطة لاحقة على هذا النشاط", "several following activities depend on this one"),
  "event": ("يتأخر النشاط أو تخرج نتائجه ناقصة", "the activity is late or its output is incomplete"), "effect": ("تعطل متسلسل لعدة مسارات في الوقت نفسه", "a chain of delays across several paths at once"),
  "ind": [("تأخر بدء النشاط عن موعده", "The activity starts late"), ("طلبات توضيح متكررة من الأنشطة اللاحقة", "Repeated clarification requests from following activities")],
  "prev": [("تسليم مخرجات النشاط على دفعات للأنشطة اللاحقة", "Release the activity's output in increments to those that follow"), ("مراجعة جاهزية قبل انتهائه بأسبوع", "A readiness review a week before it ends")],
  "corr": [("إعادة ترتيب الأنشطة اللاحقة حسب ما اكتمل", "Resequence following activities by what is complete")], "cont": ("بدء الأنشطة اللاحقة بافتراضات موثقة", "Start following activities on documented assumptions"), "metric": ("تسليم مخرجات النشاط في موعدها", "Activity output delivered on time")},
 "execution": {"key": "execution", "cat": "operational", "sub": ("أداء التنفيذ", "Delivery performance"), "kw": (), "p": 2, "op": 2, "comp": 1, "cost": .08, "delay": .20, "strategy": "accept",
  "cause": ("تقدير مدة وجهد الأنشطة في مرحلة مبكرة", "durations and effort were estimated at an early stage"),
  "event": ("يتجاوز تنفيذ الأنشطة المدة أو الجهد المقدرين", "the activities take longer or more effort than estimated"), "effect": ("تأخر محدود يستهلك الفائض الزمني", "a limited delay that uses up float"),
  "ind": [("انحراف الإنجاز الأسبوعي عن المخطط", "Weekly progress deviates from plan")], "prev": [("مراجعة التقديرات عند اكتمال التخطيط التفصيلي", "Review the estimates when detailed planning is complete")],
  "corr": [("إعادة توزيع المهام داخل الفريق", "Redistribute tasks within the team")], "cont": ("استخدام الفائض الزمني المتاح", "Use the float available"), "metric": ("انحراف الجدول ≤ 10٪", "Schedule variance ≤ 10%")},
})
_SCHEDULE_TYPE = {"procurement", "contract", "approval", "critical_path", "hub", "design", "requirements", "development", "testing", "execution", "mobilise"}


# ------------------------------------------------------------------ context of the plan
class Plan:
    def __init__(self, d: dict, thresholds=None, tolerance=None):
        self.d, self.ar = d, d.get("language") == "ar"
        self.th = thresholds or risk_engine.DEFAULT_THRESHOLDS
        self.tol = {**DEFAULT_TOLERANCE, **(tolerance or {})}
        acts = d.get("activities", [])
        parents = {a["parent"] for a in acts if a.get("parent")}
        self.leaf = [a for a in acts if a["key"] not in parents and not a.get("is_summary")]
        self.by = {a["key"]: a for a in acts}
        self.budget = float((d["profile"].get("budget") or {}).get("value") or 0)
        self.days = int((d.get("schedule") or {}).get("duration_days") or 0) or sum(a["duration_days"] for a in self.leaf if a.get("is_critical")) or sum(a["duration_days"] for a in self.leaf) or 1
        self.daily = self.budget / self.days if self.budget else 0.0
        self.succ: dict = {}
        for a in acts:
            for dp in a.get("deps", []):
                self.succ.setdefault(dp["pred"], []).append(a["key"])
        self.phase = {p["key"]: p["name"] for p in d.get("phases", [])}
        self.manager = (d["profile"].get("manager") or {}).get("value") or ""

    def T(self, pair):
        return pair[0 if self.ar else 1]

    def cat(self, key):
        return self.T(CATEGORIES.get(key, CATEGORIES["operational"]))


def _scale(ratio: float, cuts: tuple) -> int:
    return 1 + sum(ratio > c for c in cuts)


def _exposure(plan: Plan, keys: list[str]) -> dict:
    acts = [plan.by[k] for k in keys if k in plan.by]
    cost = sum(float(a.get("estimated_cost") or 0) for a in acts)
    crit = [a for a in acts if a.get("is_critical")]
    dur = sum(a["duration_days"] for a in crit) if crit else max((a["duration_days"] for a in acts), default=0)
    flo = 0 if crit else min((int(a.get("total_float") or 0) for a in acts), default=0)
    return {"cost": cost, "days": dur, "float": flo, "critical": bool(crit), "n": len(acts)}


def evaluate(plan: Plan, r: dict) -> dict:
    """Recompute every derived value of one risk from its inputs. The single place where scores and money are calculated."""
    T = lambda a, e: a if plan.ar else e
    ex = _exposure(plan, r.get("related_activities", []))
    drv = DRIVERS.get(r.get("driver") or "")
    manual = r.get("manual") or not drv
    imp = {k: risk_engine.clamp((r.get("impacts") or {}).get(k) or 1) for k in DIMS}
    p = risk_engine.clamp(r.get("probability") or 3)
    if manual:
        cost_share, delay_share = SHARE[imp["financial"]], SHARE[imp["schedule"]]
    else:
        cost_share, delay_share = drv["cost"], drv["delay"]
    delay = max(0, round(delay_share * ex["days"]) - ex["float"]) if ex["days"] else 0
    quant = plan.budget > 0 and (ex["cost"] > 0 or delay > 0)
    likely = round(cost_share * ex["cost"] + delay * plan.daily * OVERHEAD, 2) if quant else 0.0
    if not manual:      # the rule engine derives the two measurable impacts from the plan; operational and compliance come from the driver
        imp["schedule"] = _scale(delay / plan.days, (.01, .03, .06, .12)) if plan.days else 1
        imp["financial"] = _scale(likely / plan.budget, (.005, .015, .04, .08)) if plan.budget else max(1, min(5, round(cost_share * 20)))
        imp["operational"], imp["compliance"] = drv["op"], drv["comp"]
        p = min(5, drv["p"] + (1 if ex["critical"] and drv["key"] in ("critical_path", "hub") else 0) + (1 if ex["n"] >= 4 else 0))
        p = risk_engine.clamp(r["probability"]) if r.get("p_locked") else p
    top = max(imp.values())
    a = risk_engine.assess(p, top, plan.th)
    level, escalate, why = a["level"], False, []
    worst = [k for k in DIMS if imp[k] == top]
    if top >= plan.tol["impact"] and p >= 2 and risk_engine.LEVELS.index(level) < 2:
        level = "high"          # a dimension at the tolerance limit is never reported below "high", whatever the product says
        why.append(T("رُفع المستوى إلى «مرتفع» لأن أحد الآثار بلغ حد التحمل المعتمد.", "The level was raised to “high” because one impact reached the approved tolerance."))
    if level == "critical" or top >= plan.tol["impact"]:
        escalate = True
    dim_name = {"financial": T("المالي", "financial"), "schedule": T("الزمني", "schedule"), "operational": T("التشغيلي", "operational"), "compliance": T("التنظيمي والسمعة", "compliance and reputation")}
    rationale = [T(f"الاحتمالية {p} من 5", f"Probability {p} of 5") + (T(" (النشاط على المسار الحرج)", " (the activity is on the critical path)") if ex["critical"] else "") + ".",
                 T(f"أعلى أثر {top} من 5 وهو الأثر {' و'.join(dim_name[k] for k in worst)}؛ الدرجة = الاحتمالية × أعلى أثر = {a['score']}، ولا يُستخدم المتوسط حتى لا يُخفى أثر حرج.",
                   f"Highest impact {top} of 5 on the {' and '.join(dim_name[k] for k in worst)} dimension; score = probability × highest impact = {a['score']}. No average is used, so a critical impact is not hidden.")]
    if delay:
        rationale.append(T(f"التأخير المتوقع {delay} يوم عمل من أصل {plan.days} ({delay * 100 / plan.days:.1f}٪).", f"Expected delay {delay} working days out of {plan.days} ({delay * 100 / plan.days:.1f}%)."))
    elif ex["float"] and ex["days"]:
        rationale.append(T(f"للأنشطة المرتبطة فائض زمني {ex['float']} يوم يمتص التأخير المتوقع.", f"The linked activities have {ex['float']} days of float, which absorbs the expected delay."))
    if quant:
        rationale.append(T(f"الخسارة المرجحة {likely:,.0f} ({likely * 100 / plan.budget:.2f}٪ من الميزانية).", f"Likely loss {likely:,.0f} ({likely * 100 / plan.budget:.2f}% of the budget)."))
    rationale += why
    # residual: what remains once the plan is carried out - an estimate, not a closure
    strat = r.get("strategy") if r.get("strategy") in STRATEGIES else (drv["strategy"] if drv else "mitigate")
    if r.get("residual_manual"):
        rp = risk_engine.clamp((r.get("residual") or {}).get("probability") or p)
        ri = risk_engine.clamp((r.get("residual") or {}).get("impact") or top)
    else:
        rp = {"avoid": 1, "mitigate": max(1, p - 1), "transfer": p, "accept": p}[strat]
        ri = {"avoid": top, "mitigate": max(1, top - 1) if top >= 4 else top, "transfer": max(1, top - 1), "accept": top}[strat]
    rp, ri = min(rp, p), min(ri, top)
    ra = risk_engine.assess(rp, ri, plan.th)
    rlevel = ra["level"]
    acceptable = risk_engine.LEVELS.index(rlevel) <= risk_engine.LEVELS.index(plan.tol["residual_level"])
    fin = {"quantified": quant}
    if quant:
        low, high = round(likely * 0.4, 2), round(likely * 2.0, 2)
        pert = (low + 4 * likely + high) / 6
        emv = round(PROB_PCT[p] * pert, 2)
        tcost = round(float(r["treatment_cost"]), 2) if r.get("treatment_cost_manual") and r.get("treatment_cost") is not None else round(TREAT_COST[strat] * likely, 2)
        remv = round(PROB_PCT[rp] * pert * (SHARE[ri] / SHARE[top] if top else 1), 2)
        fin.update(loss_low=low, loss_likely=likely, loss_high=high, expected_loss=round(pert, 2), probability_pct=round(PROB_PCT[p] * 100), emv=emv,
                   treatment_cost=tcost, residual_emv=remv, untreated_cost=emv, avoided=round(emv - remv, 2), net_benefit=round(emv - remv - tcost, 2),
                   budget_pct=round(emv * 100 / plan.budget, 2), worth_it=(emv - remv) > tcost,
                   basis=T(f"{cost_share * 100:.0f}٪ من تكلفة الأنشطة المرتبطة ({ex['cost']:,.0f}) + {delay} يوم تأخير × {plan.daily:,.0f} يومياً × 35٪",
                           f"{cost_share * 100:.0f}% of the linked activities' cost ({ex['cost']:,.0f}) + {delay} delay days × {plan.daily:,.0f} a day × 35%"))
    else:
        fin["reason"] = T("لا تقدير مالي: الميثاق بلا ميزانية أو الأنشطة المرتبطة بلا تكلفة.", "No financial estimate: the charter has no budget or the linked activities carry no cost.")
    r.update(probability=p, impacts=imp, impact=top, score=a["score"], level=level, escalate=escalate, rationale=" ".join(rationale), strategy=strat,
             residual={"probability": rp, "impact": ri, "score": ra["score"], "level": rlevel, "acceptable": acceptable,
                       "escalate": not acceptable, "note": T("تقدير لما يتبقى بعد تنفيذ الخطة؛ لا يُغلق الخطر بوجود خطة.", "An estimate of what remains once the plan is carried out; a plan does not close the risk.")},
             residual_probability=rp, residual_impact=ri, residual_score=ra["score"], financial=fin, delay_days=delay,
             on_critical=ex["critical"], multi_activity=ex["n"] >= 2)
    return r


# ------------------------------------------------------------------ rule engine: activities -> risks
def _drivers_for(plan: Plan, a: dict) -> list[str]:
    text = normalize(f"{a['name']} {a.get('required_resources') or ''} {a.get('deliverable') or ''} {a.get('completion_criteria') or ''}")
    hits = [(sum(text.count(k) for k in d["kw"]), key) for key, d in DRIVERS.items() if d["kw"]]
    out = [k for n, k in sorted(hits, reverse=True) if n][:2]
    if a.get("is_critical") and a["duration_days"] >= max(8, 0.06 * plan.days):
        out.append("critical_path")
    if plan.budget and float(a.get("estimated_cost") or 0) >= 0.08 * plan.budget:
        out.append("cost_weight")
    if len(plan.succ.get(a["key"], [])) >= 3:
        out.append("hub")
    return out


def _make(plan: Plan, driver: str, keys: list[str], phase: str | None, n: int, tag="ai", by="rules") -> dict:
    d, T = DRIVERS[driver], plan.T
    acts = [plan.by[k] for k in keys if k in plan.by]
    names = [a["name"] for a in acts]
    label = f"«{names[0]}»" if len(names) == 1 else (f"«{names[0]}» " + (f"و{len(names) - 1} أنشطة أخرى" if plan.ar else f"and {len(names) - 1} more"))
    cause, event, effect = T(d["cause"]), T(d["event"]), T(d["effect"])
    first = min((a.get("planned_start") for a in acts if a.get("planned_start")), default=None)
    start = None
    if first:
        start = max(date.fromisoformat(first) - timedelta(days=14), date.fromisoformat((plan.d.get("schedule") or {}).get("start") or first)).isoformat()
    owner = next((a.get("responsible_name") for a in acts if a.get("responsible_name")), "") or plan.manager
    return {"code": f"R-{n:03d}", "driver": driver, "category": d["cat"], "category_name": plan.cat(d["cat"]), "subcategory": T(d["sub"]),
            "title": (f"{T(d['sub'])}: {event} — {label}"), "description": (f"بسبب {cause}، قد {event} في {label}، مما قد يؤدي إلى {effect}." if plan.ar
                                                                          else f"Because {cause}, {event} in {label}, which may lead to {effect}."),
            "root_cause": cause, "event": event, "effect": effect, "indicators": [T(x) for x in d["ind"]],
            "related_activities": keys, "phase": phase, "scope_level": "activity" if len(keys) == 1 else "work_package",
            "probability": d["p"], "impacts": {"financial": 1, "schedule": 1, "operational": d["op"], "compliance": d["comp"]},
            "owner_name": owner, "strategy": d["strategy"], "preventive": [T(x) for x in d["prev"]], "corrective": [T(x) for x in d["corr"]],
            "contingency": T(d["cont"]), "action_owner": owner, "resources": "", "treatment_start": start, "treatment_due": first,
            "success_metrics": [T(d["metric"])], "status": "open", "tag": tag, "by": by, "source": None}


def by_rules(plan: Plan, only: list[str] | None = None, start_at: int = 1) -> list[dict]:
    """One risk per (driver, phase), linked to every activity that shows that driver. Every leaf activity is covered."""
    groups: dict = {}
    covered = set()
    for a in plan.leaf:
        if only is not None and a["key"] not in only:
            continue
        for drv in _drivers_for(plan, a):
            groups.setdefault((drv, a["phase"]), []).append(a["key"])
            covered.add(a["key"])
    for a in plan.leaf:                      # an activity with no specific driver still carries delivery risk
        if a["key"] not in covered and (only is None or a["key"] in only):
            groups.setdefault(("execution", a["phase"]), []).append(a["key"])
    out, n = [], start_at
    for (drv, phase), keys in groups.items():
        for part in (keys[i:i + 6] for i in range(0, len(keys), 6)):
            out.append(evaluate(plan, _make(plan, drv, part, phase, n)))
            n += 1
    return out


def _charter_risks(plan: Plan, n: int) -> list[dict]:
    """Risks the charter itself states, and the ones its constraints, assumptions and dependencies imply. Kept as written."""
    d, T, out = plan.d, (lambda a, e: a if plan.ar else e), []

    def add(title, cat, p, imp, cause, event, effect, mit, cont, ind, tag, source, est=False):
        nonlocal n
        keys = _closest(plan, title)
        r = {"code": f"R-{n:03d}", "driver": None, "manual": True, "category": cat, "category_name": plan.cat(cat), "subcategory": "", "title": title,
             "description": (f"بسبب {cause}، قد {event}، مما قد يؤدي إلى {effect}." if plan.ar else f"Because {cause}, {event}, which may lead to {effect}."),
             "root_cause": cause, "event": event, "effect": effect, "indicators": [ind] if ind else [], "related_activities": keys,
             "phase": plan.by[keys[0]]["phase"] if keys else None, "scope_level": "project", "probability": p, "impacts": imp, "owner_name": plan.manager,
             "strategy": "mitigate", "preventive": [mit] if mit else [], "corrective": [], "contingency": cont, "action_owner": plan.manager, "resources": "",
             "treatment_start": None, "treatment_due": None, "success_metrics": [], "status": "open", "tag": tag, "by": "rules", "source": source, "rating_estimated": est}
        out.append(evaluate(plan, r))
        n += 1

    for r in d.get("risks_extracted", []):
        p, i = r.get("probability") or 3, r.get("impact") or 3
        add(r["title"], _guess_category(r["title"]), p, {"financial": i, "schedule": i, "operational": max(1, i - 1), "compliance": 1},
            T("ما ذكره الميثاق", "what the charter states"), T(f"يتحقق الخطر: {r['title']}", f"the risk occurs: {r['title']}"), T("أثر على مدة المشروع أو تكلفته", "an effect on the project's time or cost"),
            r.get("mitigation") or "", "", "", "extracted", r.get("source"), r.get("rating_missing", False))
    for c in d["lists"].get("constraints", [])[:4]:
        add(T(f"تعذر الالتزام بالقيد: {c['text']}", f"Constraint cannot be met: {c['text']}"), "governance", 3, {"financial": 3, "schedule": 3, "operational": 2, "compliance": 3},
            T(f"وجود قيد ملزم على المشروع ({c['text']})", f"a binding constraint on the project ({c['text']})"), T("يتعذر الالتزام بالقيد", "the constraint cannot be met"),
            T("طلب تغيير أو مخالفة لما اعتُمد", "a change request or a breach of what was approved"), T("متابعة القيد في تقارير الحالة وتحديد هامش احتياطي", "Track the constraint in status reports and set a buffer"),
            T("رفع طلب تغيير للجنة التوجيهية", "Raise a change request to the steering committee"), T("انحراف يتجاوز 10٪ عن القيد", "Deviation above 10% from the constraint"), "ai", c.get("source"))
    for a in d["lists"].get("assumptions", [])[:4]:
        add(T(f"عدم تحقق الافتراض: {a['text']}", f"Assumption proves false: {a['text']}"), "strategic", 2, {"financial": 3, "schedule": 3, "operational": 3, "compliance": 1},
            T(f"بناء الخطة على افتراض ({a['text']})", f"the plan rests on an assumption ({a['text']})"), T("يثبت عدم صحة الافتراض", "the assumption proves false"),
            T("إعادة تخطيط الأنشطة المبنية عليه", "replanning of the activities built on it"), T("التحقق من الافتراض في مرحلة التخطيط وتوثيق النتيجة", "Validate the assumption during planning and record the result"),
            T("إعادة تخطيط الأنشطة المتأثرة", "Replan the affected activities"), T("دليل يخالف الافتراض", "Evidence contradicting the assumption"), "ai", a.get("source"))
    for x in d["lists"].get("dependencies", [])[:3]:
        add(T(f"تأخر الاعتمادية الخارجية: {x['text']}", f"External dependency slips: {x['text']}"), "external", 3, {"financial": 2, "schedule": 4, "operational": 3, "compliance": 1},
            T(f"اعتماد المشروع على طرف خارجي ({x['text']})", f"the project depends on an outside party ({x['text']})"), T("يتأخر الطرف الخارجي عن التزامه", "the outside party is late"),
            T("توقف الأنشطة المعتمدة عليه", "dependent activities stop"), T("الاتفاق على مواعيد ملزمة ومتابعتها أسبوعياً", "Agree binding dates and track them weekly"),
            T("تفعيل مسار بديل أو إعادة ترتيب الأنشطة", "Use an alternative path or resequence activities"), T("تأخر الطرف عن موعد متفق عليه", "The party misses an agreed date"), "ai", x.get("source"))
    return out


def _guess_category(text: str) -> str:
    t = normalize(text)
    for key, d in DRIVERS.items():
        if d["kw"] and any(k in t for k in d["kw"]):
            return d["cat"]
    for cat, words in (("financial", ("تكلف", "ميزاني", "سعر", "cost", "budget", "price")), ("people", ("موظف", "كفاء", "فريق", "staff", "resource", "team")),
                       ("schedule", ("تاخر", "تاخير", "مده", "delay", "late", "schedule")), ("stakeholder", ("مقاوم", "تقبل", "مستفيد", "resist", "adoption", "stakeholder"))):
        if any(w in t for w in words):
            return cat
    return "operational"


def _closest(plan: Plan, text: str, k: int = 3) -> list[str]:
    """Activities a free-text risk most plausibly bears on (shared meaningful words)."""
    q = set(tokens(text))
    scored = [(len(q & set(tokens(a["name"]))), a["key"]) for a in plan.leaf]
    best = [key for n, key in sorted(scored, reverse=True)[:k] if n >= 1]
    if best:
        return best
    crit = [a["key"] for a in plan.leaf if a.get("is_critical")]
    return crit[:1] or [a["key"] for a in plan.leaf[:1]]


# ------------------------------------------------------------------ duplicates, links, totals
def _sim(a: dict, b: dict) -> float:
    ta, tb = set(tokens(f"{a['title']} {a.get('root_cause') or ''}")), set(tokens(f"{b['title']} {b.get('root_cause') or ''}"))
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def dedupe(plan: Plan, risks: list[dict], threshold: float = 0.62) -> list[dict]:
    """Similar risks become one, linked to the activities of both."""
    out: list[dict] = []
    for r in risks:
        twin = next((x for x in out if x.get("category") == r.get("category") and x.get("phase") == r.get("phase") and _sim(x, r) >= threshold), None)
        if twin:
            twin["related_activities"] = list(dict.fromkeys(twin["related_activities"] + r["related_activities"]))
            twin["merged"] = twin.get("merged", 1) + 1
            evaluate(plan, twin)
        else:
            out.append(r)
    for n, r in enumerate(out, 1):
        r["code"] = f"R-{n:03d}"
    return out


def links(plan: Plan, risks: list[dict]) -> dict:
    """How the risks relate: shared root cause, one risk setting off another, and risks that peak together."""
    edges, T = [], (lambda a, e: a if plan.ar else e)
    cause = lambda r: r.get("driver") or normalize(r.get("root_cause") or "")[:40]
    for i, a in enumerate(risks):
        for b in risks[i + 1:]:
            if cause(a) and cause(a) == cause(b):
                edges.append({"from": a["code"], "to": b["code"], "type": "common_cause", "why": T("سبب جذري مشترك: ", "Shared root cause: ") + (a.get("subcategory") or a.get("root_cause") or "")[:80]})
    sched = {r["code"]: r for r in risks if (r.get("impacts") or {}).get("schedule", 1) >= 3}
    absorbs = {r["code"] for r in risks if r.get("driver") in ("critical_path", "hub", "execution") or (not r.get("driver") and (r.get("impacts") or {}).get("schedule", 1) >= 3)}
    by_act: dict = {}
    for r in risks:
        for k in r["related_activities"]:
            by_act.setdefault(k, []).append(r["code"])
    seen = set()
    for code, r in sched.items():
        for k in r["related_activities"]:
            for s in plan.succ.get(k, []):
                if int(plan.by[s].get("total_float") or 0) > 0:
                    continue                             # the successor has float: the delay is absorbed, nothing is set off
                for other in by_act.get(s, []):
                    if other in absorbs and other != code and (code, other) not in seen and (other, code) not in seen:
                        seen.add((code, other))
                        edges.append({"from": code, "to": other, "type": "triggers",
                                      "why": T(f"تأخر «{plan.by[k]['name']}» يضغط «{plan.by[s]['name']}» الذي يليه", f"A delay in “{plan.by[k]['name']}” squeezes “{plan.by[s]['name']}”, which follows it")})

    def window(r):
        acts = [plan.by[k] for k in r["related_activities"] if k in plan.by and plan.by[k].get("planned_start")]
        return (min(a["planned_start"] for a in acts), max(a["planned_end"] for a in acts)) if acts else None
    hot = [r for r in risks if r["level"] in ("high", "critical")]
    for i, a in enumerate(hot):
        for b in hot[i + 1:]:
            wa, wb = window(a), window(b)
            if wa and wb and wa[0] <= wb[1] and wb[0] <= wa[1] and not any({e["from"], e["to"]} == {a["code"], b["code"]} for e in edges):
                edges.append({"from": a["code"], "to": b["code"], "type": "concurrent", "why": T(f"يتزامنان بين {max(wa[0], wb[0])} و{min(wa[1], wb[1])}", f"Both are live between {max(wa[0], wb[0])} and {min(wa[1], wb[1])}")})
    # clusters of correlated risks (common cause or trigger) - used so the total does not count them twice
    parent = {r["code"]: r["code"] for r in risks}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for e in edges:
        if e["type"] in ("common_cause", "triggers"):
            parent[find(e["from"])] = find(e["to"])
    clusters: dict = {}
    for r in risks:
        clusters.setdefault(find(r["code"]), []).append(r["code"])
    deg: dict = {}
    for e in edges:
        deg[e["from"]] = deg.get(e["from"], 0) + 1
        deg[e["to"]] = deg.get(e["to"], 0) + 1
    return {"edges": edges, "clusters": [c for c in clusters.values() if len(c) > 1], "cluster_of": {c: find(c) for c in parent},
            "most_connected": sorted(deg, key=lambda k: -deg[k])[:5],
            "counts": {t: sum(1 for e in edges if e["type"] == t) for t in ("common_cause", "triggers", "concurrent")},
            "multi_activity": [r["code"] for r in risks if r.get("multi_activity")], "on_critical": [r["code"] for r in risks if r.get("on_critical")],
            "merged": sum(r.get("merged", 1) - 1 for r in risks)}


def _clustered(risks: list[dict], cluster_of: dict, value) -> float:
    groups: dict = {}
    for r in risks:
        groups.setdefault(cluster_of.get(r["code"], r["code"]), []).append(value(r))
    return round(sum(max(v) + 0.5 * (sum(v) - max(v)) for v in groups.values() if v), 2)


def financial_summary(plan: Plan, risks: list[dict], lk: dict) -> dict:
    q = [r for r in risks if r["financial"].get("quantified")]
    if not q:
        return {"quantified": False, "reason": plan.T(("لا تحليل مالي: الميثاق بلا ميزانية، أو لم تُوزَّع التكلفة على الأنشطة.", "No financial analysis: the charter has no budget, or cost is not distributed over the activities.")),
                "assumptions": ASSUMPTIONS["ar" if plan.ar else "en"]}
    co = lk["cluster_of"]
    f = lambda k: (lambda r: r["financial"][k])
    raw = round(sum(r["financial"]["emv"] for r in q), 2)
    emv = _clustered(q, co, f("emv"))
    res = _clustered(q, co, f("residual_emv"))
    treat = round(sum(r["financial"]["treatment_cost"] for r in q), 2)
    opt = _clustered(q, co, lambda r: PROB_PCT[r["probability"]] * r["financial"]["loss_low"])
    pes = _clustered(q, co, lambda r: min(1.0, PROB_PCT[r["probability"]] * 1.5) * r["financial"]["loss_high"])
    by_cat: dict = {}
    for r in q:
        by_cat[r["category"]] = by_cat.get(r["category"], 0) + r["financial"]["emv"]
    return {"quantified": True, "risks": len(q), "not_quantified": len(risks) - len(q), "budget": plan.budget,
            "emv_raw": raw, "emv": emv, "double_count_removed": round(raw - emv, 2), "emv_pct": round(emv * 100 / plan.budget, 2),
            "treatment_cost": treat, "residual_emv": res, "avoided": round(emv - res, 2), "net_benefit": round(emv - res - treat, 2),
            "reserve": res, "reserve_pct": round(res * 100 / plan.budget, 2),
            "scenarios": {"optimistic": opt, "expected": emv, "pessimistic": pes},
            "untreated_cost": emv, "treated_cost": round(res + treat, 2),
            "by_category": sorted(({"category": k, "name": plan.cat(k), "emv": round(v, 2)} for k, v in by_cat.items()), key=lambda x: -x["emv"]),
            "top": [{"code": r["code"], "title": r["title"], "emv": r["financial"]["emv"], "net_benefit": r["financial"]["net_benefit"]} for r in sorted(q, key=lambda r: -r["financial"]["emv"])[:6]],
            "not_worth": [r["code"] for r in q if not r["financial"]["worth_it"] and r["strategy"] != "accept"],
            "assumptions": ASSUMPTIONS["ar" if plan.ar else "en"]}


def grid(risks: list[dict], th, residual=False) -> list[list[dict]]:
    out = []
    for p in range(5, 0, -1):
        row = []
        for i in range(1, 6):
            cell = [r["code"] for r in risks if ((r["residual"]["probability"], r["residual"]["impact"]) if residual else (r["probability"], r["impact"])) == (p, i)]
            row.append({"probability": p, "impact": i, "score": p * i, "level": risk_engine.classify(p * i, th), "count": len(cell), "codes": cell})
        out.append(row)
    return out


def coverage(plan: Plan, risks: list[dict]) -> dict:
    linked = {k for r in risks for k in r["related_activities"]}
    miss = [a["key"] for a in plan.leaf if a["key"] not in linked]
    return {"activities": len(plan.leaf), "covered": len(plan.leaf) - len(miss), "uncovered": miss}


def analyse(plan: Plan, risks: list[dict], meta: dict | None = None) -> dict:
    """Everything the workbench shows besides the register itself."""
    lk = links(plan, risks)
    levels = {l: sum(1 for r in risks if r["level"] == l) for l in risk_engine.LEVELS}
    return {"links": lk, "financial": financial_summary(plan, risks, lk), "grid": grid(risks, plan.th), "grid_residual": grid(risks, plan.th, True),
            "levels": levels, "residual_levels": {l: sum(1 for r in risks if r["residual"]["level"] == l) for l in risk_engine.LEVELS},
            "coverage": coverage(plan, risks), "escalations": [r["code"] for r in risks if r.get("escalate")],
            "unacceptable_residual": [r["code"] for r in risks if not r["residual"]["acceptable"]],
            "categories": [{"key": k, "name": plan.cat(k), "count": sum(1 for r in risks if r["category"] == k)} for k in CATEGORIES if any(r["category"] == k for r in risks)],
            "tolerance": plan.tol, **(meta or {})}


def snapshot(d: dict, label: str) -> None:
    a = d.get("risk_analysis") or {}
    snaps = list(d.get("risk_snapshots") or [])
    snaps.append({"at": datetime.utcnow().isoformat(timespec="seconds"), "label": label, "total": len(d.get("risks") or []), "levels": a.get("levels"),
                  "cells": [[c["count"] for c in row] for row in a.get("grid", [])], "emv": (a.get("financial") or {}).get("emv")})
    d["risk_snapshots"] = snaps[-8:]


def generate_by_rules(d: dict, thresholds=None, tolerance=None) -> list[dict]:
    plan = Plan(d, thresholds, tolerance)
    risks = _charter_risks(plan, 1)
    risks += by_rules(plan, start_at=len(risks) + 1)
    return finish(d, plan, risks)


def finish(d: dict, plan: Plan, risks: list[dict]) -> list[dict]:
    """Shared tail of both paths: merge duplicates, make sure every activity is covered, renumber, add the flat fields the rest of the wizard reads."""
    risks = dedupe(plan, risks)
    miss = coverage(plan, risks)["uncovered"]
    if miss:
        risks = dedupe(plan, risks + by_rules(plan, only=miss, start_at=len(risks) + 1))
    for r in risks:
        flatten(r)
    return risks


def flatten(r: dict) -> dict:
    """Fields the existing register, documents and activation code expect."""
    r["mitigation"] = " · ".join(r.get("preventive") or [])
    r["trigger"] = " · ".join(r.get("indicators") or [])
    r["response_deadline"] = r.get("treatment_due")
    r.setdefault("related_deliverable", None)
    return r


def recalc(d: dict, thresholds=None, tolerance=None) -> None:
    """After the user edits the register: recompute every derived value and the analysis."""
    plan = Plan(d, thresholds, tolerance)
    for r in d.get("risks") or []:
        if "impacts" not in r:              # a register produced before this engine existed
            i = risk_engine.clamp(r.get("impact") or 3)
            r.update(impacts={"financial": i, "schedule": i, "operational": max(1, i - 1), "compliance": 1}, manual=True, related_activities=r.get("related_activities") or [],
                     category=r.get("category") if r.get("category") in CATEGORIES else _guess_category(r.get("title") or ""), indicators=[r["trigger"]] if r.get("trigger") else [],
                     preventive=[r["mitigation"]] if r.get("mitigation") else [], corrective=[], success_metrics=[])
            r["category_name"] = plan.cat(r["category"])
        r["related_activities"] = [k for k in r.get("related_activities", []) if k in plan.by]
        r["category"] = r.get("category") if r.get("category") in CATEGORIES else "operational"
        r["category_name"] = plan.cat(r["category"])
        if r.get("root_cause") and r.get("event") and r.get("effect") and not r.get("driver"):
            c, e, f = (str(r[k]).strip().rstrip(".،,") for k in ("root_cause", "event", "effect"))
            r["description"] = f"بسبب {c}، قد {e}، مما قد يؤدي إلى {f}." if plan.ar else f"Because {c}, {e} may happen, leading to {f}."
        r.setdefault("by", "user"); r.setdefault("tag", "user"); r.setdefault("phase", plan.by[r["related_activities"][0]]["phase"] if r["related_activities"] else None)
        r.setdefault("scope_level", "activity" if len(r["related_activities"]) == 1 else "project")
        flatten(evaluate(plan, r))
    d["risk_analysis"] = analyse(plan, d.get("risks") or [], {k: (d.get("risk_analysis") or {}).get(k) for k in ("by", "model", "generated_at", "version", "llm_error") if (d.get("risk_analysis") or {}).get(k) is not None})


# ------------------------------------------------------------------ the plan changed: which risks does that touch?
def review_changes(d: dict, old_acts: list[dict], thresholds=None, tolerance=None) -> list[dict]:
    """Compare the activities before and after an edit. Returns proposals; nothing is applied until the user accepts each one."""
    plan = Plan(d, thresholds, tolerance)
    T = lambda a, e: a if plan.ar else e
    old = {a["key"]: a for a in old_acts}
    risks = d.get("risks") or []
    out, n = [], 0

    def item(**kw):
        nonlocal n
        n += 1
        out.append({"id": f"C{int(datetime.utcnow().timestamp())}{n}", "at": datetime.utcnow().isoformat(timespec="seconds"), **kw})

    for a in plan.leaf:
        o = old.get(a["key"])
        if o is None:
            new = [flatten(x) for x in by_rules(plan, only=[a["key"]], start_at=len(risks) + n + 1)]
            for r in new:
                twin = next((x for x in risks if x.get("driver") == r.get("driver") and x.get("phase") == r.get("phase")), None)
                if twin:
                    item(type="link", risk=twin["code"], activity=a["key"], activity_name=a["name"],
                         reason=T(f"نشاط جديد «{a['name']}» يحمل الخطر نفسه ({twin.get('subcategory') or twin['title']}). يُقترح ربطه به وإعادة تقييمه.",
                                  f"New activity “{a['name']}” carries the same risk ({twin.get('subcategory') or twin['title']}). Linking it and reassessing is proposed."))
                else:
                    item(type="add", activity=a["key"], activity_name=a["name"], proposed=r,
                         reason=T(f"نشاط جديد «{a['name']}»: حُللت طبيعته ومدته وتكلفته واعتمادياته واقتُرح له هذا الخطر.", f"New activity “{a['name']}”: its nature, duration, cost and dependencies were analysed and this risk is proposed."))
            continue
        changes = []
        if o["duration_days"] != a["duration_days"]:
            changes.append(T(f"المدة من {o['duration_days']} إلى {a['duration_days']} يوم", f"duration from {o['duration_days']} to {a['duration_days']} days"))
        if round(float(o.get("estimated_cost") or 0)) != round(float(a.get("estimated_cost") or 0)):
            changes.append(T(f"التكلفة من {float(o.get('estimated_cost') or 0):,.0f} إلى {float(a.get('estimated_cost') or 0):,.0f}", f"cost from {float(o.get('estimated_cost') or 0):,.0f} to {float(a.get('estimated_cost') or 0):,.0f}"))
        if bool(o.get("is_critical")) != bool(a.get("is_critical")):
            changes.append(T("أصبح على المسار الحرج" if a.get("is_critical") else "خرج من المسار الحرج", "is now on the critical path" if a.get("is_critical") else "left the critical path"))
        if o["name"] != a["name"]:
            changes.append(T("تغيّر اسمه ومحتواه", "its name and content changed"))
        if (o.get("deliverable") or "") != (a.get("deliverable") or ""):
            changes.append(T("تغيّر مخرجه", "its deliverable changed"))
        if not changes:
            continue
        for r in risks:
            if a["key"] not in r.get("related_activities", []):
                continue
            after = evaluate(plan, {**r, "impacts": dict(r["impacts"]), "residual": dict(r["residual"]), "financial": dict(r["financial"])})
            moved = (after["probability"], after["impact"], after["level"]) != (r["probability"], r["impact"], r["level"]) or after["financial"].get("emv") != r["financial"].get("emv")
            item(type="reassess", risk=r["code"], activity=a["key"], activity_name=a["name"], changed=moved,
                 reason=T(f"تعدّل النشاط «{a['name']}» ({'، '.join(changes)}).", f"Activity “{a['name']}” changed ({', '.join(changes)}).")
                 + ("" if moved or not r.get("manual") else T(" الخطر مقيَّم يدوياً أو من الميثاق، فراجع تقييمه.", " This risk is rated by hand or from the charter; review its rating.")),
                 before={"probability": r["probability"], "impact": r["impact"], "score": r["score"], "level": r["level"], "emv": r["financial"].get("emv")},
                 after={"probability": after["probability"], "impact": after["impact"], "impacts": after["impacts"], "score": after["score"], "level": after["level"], "emv": after["financial"].get("emv")})
    for k, o in old.items():
        if k not in plan.by:
            for r in risks:
                if k in r.get("related_activities", []):
                    left = [x for x in r["related_activities"] if x != k and x in plan.by]
                    item(type="orphan" if not left else "unlink", risk=r["code"], activity=k, activity_name=o["name"],
                         reason=T(f"حُذف النشاط «{o['name']}». " + ("لم يبق للخطر نشاط مرتبط؛ يُقترح حذفه." if not left else "يُقترح فك ارتباطه بالخطر وإعادة تقييمه."),
                                  f"Activity “{o['name']}” was removed. " + ("The risk has no linked activity left; removing it is proposed." if not left else "Unlinking it and reassessing the risk is proposed.")))
    return out


def apply_change(d: dict, change: dict, thresholds=None, tolerance=None) -> None:
    risks = d.get("risks") or []
    r = next((x for x in risks if x["code"] == change.get("risk")), None)
    if change["type"] == "add":
        new = dict(change["proposed"])
        new["code"] = f"R-{max([int(x['code'].split('-')[-1]) for x in risks if x['code'].split('-')[-1].isdigit()] or [0]) + 1:03d}"
        risks.append(new)
    elif change["type"] == "link" and r:
        r["related_activities"] = list(dict.fromkeys(r["related_activities"] + [change["activity"]]))
    elif change["type"] == "unlink" and r:
        r["related_activities"] = [k for k in r["related_activities"] if k != change["activity"]]
    elif change["type"] == "orphan" and r:
        risks.remove(r)
    elif change["type"] == "reassess" and r and r.get("manual") and change.get("after"):
        r["probability"] = change["after"]["probability"]
        r["impacts"] = change["after"].get("impacts") or r["impacts"]
    d["risks"] = risks                      # codes stay stable: other pending proposals and the links refer to them
    recalc(d, thresholds, tolerance)
