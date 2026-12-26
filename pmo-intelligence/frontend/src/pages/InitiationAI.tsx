import { useMemo, useState } from "react";
import { AlertTriangle, Check, ChevronDown, Download, GitBranch, Pencil, Plus, RefreshCw, RotateCcw, Sparkles, Trash2, X } from "lucide-react";
import { api, saveBlob, useApp } from "../lib/core";
import { Empty, Modal, Status, Tabs } from "../lib/ui";

type Call = (key: string, fn: () => Promise<any>, msg?: string) => Promise<any>;
const ST: Record<string, [string, string, string]> = { complete: ["مكتمل", "Complete", "good"], partial: ["مكتمل جزئياً", "Partly complete", "warning"], missing: ["غير موجود", "Missing", "critical"],
  unclear: ["غير واضح", "Unclear", "warning"], conflict: ["متعارض", "Conflicting", "critical"], verify: ["يحتاج تحققاً بشرياً", "Needs human check", "info"] };
const KIND: Record<string, [string, string, string]> = { confirmed: ["مؤكد من الميثاق", "Confirmed by the charter", "good"], assumption: ["افتراض يحتاج تأكيدك", "Assumption to confirm", "warning"],
  recommendation: ["توصية مهنية", "Professional recommendation", "info"], user: ["من كتابتك", "Written by you", ""] };
const HINTS: [string, string][] = [["زد مستوى التفصيل", "Add more detail"], ["صياغة رسمية مختصرة", "Formal and concise"], ["اقترح حلولاً بديلة", "Offer alternatives"],
  ["راعِ طبيعة القطاع الحكومي", "Fit the government sector"], ["التزم بالمتطلبات التنظيمية ذات الصلة", "Follow the relevant regulations"], ["حسّن وفق معايير PMI و ISO", "Improve to PMI and ISO practice"]];
const Tag = ({ v }: { v: string }) => { const { T } = useApp(); const s = ST[v]; return s ? <span className={`tag ${s[2]}`}>{T(s[0], s[1])}</span> : null; };

/* ------------------------------------------------------------------ charter review */
export function CharterReview({ s, call, done }: { s: any; call: Call; done: boolean }) {
  const { T, num, date } = useApp();
  const d = s.draft, a = d.assessment, gaps: any[] = d.gap_items || [];
  const [open, setOpen] = useState<string | null>(gaps[0]?.id ?? null);
  const [tune, setTune] = useState(false);
  if (!a) return null;
  const accepted = a.elements.filter((e: any) => e.accepted);
  const assess = (body: any) => call("assess", () => api.post(`/initiation/${s.id}/assess`, body), T("أُعيد تقييم الميثاق.", "Charter re-assessed."));
  const R = 54, C = 2 * Math.PI * R, pct = a.completeness, col = pct >= 80 ? "var(--good)" : pct >= 55 ? "#2f8fff" : pct >= 35 ? "var(--warning)" : "var(--critical)";
  return <div className="stack">
    <div className="review-top">
      <div className="review-ring"><svg viewBox="0 0 140 140" role="img" aria-label={`${T("نسبة اكتمال الميثاق", "Charter completeness")} ${pct}%`}>
        <circle cx="70" cy="70" r={R} fill="none" stroke="var(--gauge-track)" strokeWidth="13" /><circle cx="70" cy="70" r={R} fill="none" stroke={col} strokeWidth="13" strokeLinecap="round" strokeDasharray={`${C * pct / 100} ${C}`} transform="rotate(-90 70 70)" />
        <text x="70" y="68" textAnchor="middle" className="ring-n">{num(pct, 0)}%</text><text x="70" y="88" textAnchor="middle" className="ring-l">{T("اكتمال الميثاق", "complete")}</text></svg></div>
      <div className="grow stack tight">
        <div className="row" style={{ gap: 6 }}>{Object.keys(ST).map(k => a.counts[k] ? <span key={k} className={`tag ${ST[k][2]}`}>{num(a.counts[k])} {T(ST[k][0], ST[k][1])}</span> : null)}</div>
        {a.summary ? <p dir="auto" style={{ margin: 0 }}>{a.summary}</p> : null}
        <div className={`note ${a.by === "llm" ? "" : "warning"}`} style={{ margin: 0 }}><Sparkles /><div>{a.by === "llm"
          ? <>{T("قرأ النموذج اللغوي الميثاق كاملاً وقيّم عناصره، وتحققت القواعد من أن كل حكم يستند إلى نص موجود فيه.", "The language model read the whole charter and assessed its elements; the rules checked that every judgement rests on text found in it.")} <bdi>({a.model})</bdi></>
          : <>{T("التقييم بمحرك القواعد: يقيس ما ورد فعلاً في الميثاق لكل عنصر. لفهم المعنى واكتشاف التناقضات الدقيقة اربط نموذجاً لغوياً من الإدارة.", "Assessed by the rule engine: it measures what the charter actually contains for each element. For reading meaning and subtle contradictions, connect a language model in Administration.")}
            {a.llm_error ? <> <bdi>{a.llm_error}</bdi></> : null}</>}</div></div>
        <div className="row" style={{ gap: 8 }}>
          <label className="field inline"><span>{T("نوع المشروع", "Project type")}</span><select className="input" disabled={done} value={a.project_type} onChange={e => assess({ project_type: e.target.value })}>{Object.entries(a.types).map(([k, v]) => <option key={k} value={k}>{v as string}</option>)}</select></label>
          <label className="field inline"><span>{T("حجم المشروع", "Project size")}</span><select className="input" disabled={done} value={a.size} onChange={e => assess({ size: e.target.value })}>{Object.entries(a.sizes).map(([k, v]) => <option key={k} value={k}>{v as string}</option>)}</select></label>
          {!done && <button className="btn sm" onClick={() => setTune(true)}><Pencil />{T("خصّص أوزان المعايير", "Customise weights")}</button>}
          <span className="small muted">{T("معايير التقييم تتغير بحسب نوع المشروع وحجمه.", "The evaluation criteria follow the type and size of project.")}</span></div>
      </div></div>

    <section className="panel"><header><div><h2>{T("عناصر الميثاق الخمسة عشر", "The fifteen charter elements")}</h2><p>{T("حالة كل عنصر ووزنه في نسبة الاكتمال. اضغط عنصراً ناقصاً لمعالجته.", "Each element's status and its weight in the completeness score. Press an open element to work on it.")}</p></div></header>
      <div className="el-grid">{a.elements.map((e: any) => <button key={e.key} className={`el st-${e.status}`} disabled={e.status === "complete"} onClick={() => { setOpen(e.key); document.getElementById(`gap-${e.key}`)?.scrollIntoView({ behavior: "smooth", block: "center" }); }}>
        <span className="el-n" dir="auto">{e.name}</span><span className="row" style={{ justifyContent: "space-between", gap: 6 }}><Tag v={e.status} /><span className="small muted">{T("وزن", "weight")} {num(e.weight, 1)}</span></span>
        {e.accepted ? <span className="small" style={{ color: "var(--good)" }}>{T("استُكمل بمحتوى اعتمدته", "Closed by content you accepted")}</span> : e.finding ? <span className="small muted" dir="auto">{e.finding}</span>
          : e.absent?.length ? <span className="small muted" dir="auto">{e.absent.join(T("، ", ", "))}</span> : e.weak?.length ? <span className="small muted" dir="auto">{e.weak.join(T("، ", ", "))}</span> : null}</button>)}</div></section>

    {(a.contradictions || []).length > 0 && <section className="panel"><header><h2>{T("التناقضات المكتشفة", "Contradictions found")}</h2></header><div className="body stack tight">
      {a.contradictions.map((c: any, i: number) => <div key={i} className="note critical" style={{ margin: 0 }}><AlertTriangle /><div><span dir="auto">{c.message}</span>{c.source?.page ? <span className="small muted"> — {T("ص", "p.")}{c.source.page}</span> : null}</div></div>)}</div></section>}

    {a.recommendations.length > 0 && <section className="panel"><header><div><h2>{T("أهم التوصيات", "Top recommendations")}</h2><p>{T("مرتبة بما تضيفه كل منها إلى نسبة الاكتمال.", "Ordered by what each adds to the completeness score.")}</p></div></header>
      <div className="tbl-wrap"><table className="tbl"><tbody>{a.recommendations.map((r: any) => <tr key={r.element}><td className="strong" style={{ width: "24%" }} dir="auto">{r.name}</td><td dir="auto">{r.text}</td><td className="num" style={{ color: "var(--good)", whiteSpace: "nowrap" }}>+{num(r.gain, 1)}%</td></tr>)}</tbody></table></div></section>}

    <section className="panel"><header><div><h2>{T("النواقص واستكمالها", "Gaps and how to close them")}</h2><p>{T("لكل نقص: وصفه وسبب اكتشافه وأهميته وأثره، ثم محتوى مقترح تعدّله أو تولّده أو ترفضه. لا يدخل شيء في بيانات المشروع قبل قبولك.", "For each gap: what it is, how it was found, why it matters and its effect, then proposed content you can edit, generate or reject. Nothing enters the project data before you accept it.")}</p></div>
      <span className="tag">{num(gaps.filter(g => g.decision !== "rejected").length)} {T("مفتوح", "open")}</span></header>
      {gaps.length === 0 ? <Empty>{T("لا نواقص: كل العناصر مكتملة.", "No gaps: every element is complete.")}</Empty> :
        <div className="gaps">{gaps.map(g => <Gap key={g.id} g={g} s={s} call={call} done={done} open={open === g.id} toggle={() => setOpen(open === g.id ? null : g.id)} />)}</div>}</section>

    {accepted.length > 0 && <section className="panel"><header><h2>{T("ما استكملته في هذه الجلسة", "Closed in this session")}</h2></header><div className="tbl-wrap"><table className="tbl"><thead><tr><th>{T("العنصر", "Element")}</th><th>{T("المحتوى المعتمد", "Accepted content")}</th><th>{T("المصدر", "Source")}</th><th /></tr></thead>
      <tbody>{accepted.map((e: any) => <tr key={e.key}><td className="strong" dir="auto">{e.name}</td><td dir="auto" style={{ whiteSpace: "pre-wrap" }}>{e.accepted.text}</td>
        <td className="small">{e.accepted.source === "llm" ? <>{T("نموذج لغوي", "Language model")} <bdi>{e.accepted.model}</bdi></> : e.accepted.source === "user" ? T("من تعديلك", "Your edit") : T("محرك القواعد", "Rule engine")}<div className="muted"><bdi>{e.accepted.by}</bdi> · {date(e.accepted.at)}</div></td>
        <td className="act">{!done && <button className="btn ghost sm" onClick={() => call("gap", () => api.post(`/initiation/${s.id}/gaps/${e.key}/decide`, { action: "reopen" }))}><RotateCcw />{T("تراجع", "Undo")}</button>}</td></tr>)}</tbody></table></div></section>}

    {tune && <Weights a={a} onClose={() => setTune(false)} save={w => assess({ weights: w }).then(() => setTune(false))} />}
  </div>;
}

function Weights({ a, onClose, save }: { a: any; onClose: () => void; save: (w: any) => Promise<any> }) {
  const { T } = useApp();
  const [w, setW] = useState<Record<string, number>>(() => Object.fromEntries(a.elements.map((e: any) => [e.key, e.weight])));
  return <Modal title={T("أوزان معايير التقييم", "Evaluation weights")} onClose={onClose} footer={<><button className="btn" onClick={() => save({})}>{T("استعد أوزان النوع والحجم", "Restore type and size weights")}</button><button className="btn primary" onClick={() => save(w)}><Check />{T("طبّق وأعد التقييم", "Apply and re-assess")}</button></>}>
    <p className="small muted">{T("الوزن صفر يعني أن العنصر غير مطلوب لهذا المشروع.", "A weight of zero means the element is not required for this project.")}</p>
    <div className="form-grid">{a.elements.map((e: any) => <label className="field" key={e.key}><span dir="auto">{e.name}</span><input className="input num" type="number" min={0} max={30} step={0.5} value={w[e.key]} onChange={x => setW({ ...w, [e.key]: +x.target.value })} /></label>)}</div></Modal>;
}

function Gap({ g, s, call, done, open, toggle }: { g: any; s: any; call: Call; done: boolean; open: boolean; toggle: () => void }) {
  const { T } = useApp();
  const p = g.proposal, base = `/initiation/${s.id}/gaps/${g.id}`;
  const proposed = (p?.lines || []).map((l: any) => l.text).join("\n");
  const [edit, setEdit] = useState<string | null>(null);
  const [ins, setIns] = useState("");
  const gen = (instructions = "") => call(`gen-${g.id}`, () => api.post(`${base}/generate`, { instructions })).then(() => { setEdit(null); setIns(""); });
  const decide = (action: string, text = "") => call(`gap-${g.id}`, () => api.post(`${base}/decide`, { action, text }), action === "accept" ? T("اعتُمد المحتوى وأُعيد تقييم الميثاق.", "Content accepted and the charter re-assessed.") : undefined);
  const rows: [string, string, string][] = [["وصف النقص", "What is missing", g.description], ["سبب اكتشافه", "How it was found", g.reason], ["أهميته للمشروع", "Why it matters", g.importance], ["أثر عدم استكماله", "Effect of leaving it open", g.impact], ["التوصية المهنية", "Professional recommendation", g.recommendation]];
  return <div className={`gap ${g.decision === "rejected" ? "off" : ""}`} id={`gap-${g.id}`}>
    <button className="gap-h" onClick={toggle} aria-expanded={open}><ChevronDown className={open ? "" : "turn"} /><b className="grow" dir="auto">{g.name}</b><Tag v={g.status} />
      {g.decision === "rejected" ? <span className="tag">{T("مرفوض", "Rejected")}</span> : p ? <span className="tag info">{T("محتوى مقترح جاهز", "Proposed content ready")}</span> : null}</button>
    {open && <div className="gap-b stack">
      <dl className="why-list">{rows.map(([a, e, v]) => v ? <div key={e}><dt>{T(a, e)}</dt><dd dir="auto">{v}</dd></div> : null)}
        <div><dt>{T("المرجع", "Reference")}</dt><dd><bdi>{g.reference}</bdi> <span className="tag">{T("استرشادي", "Guidance")}</span></dd></div>
        {g.ksa ? <div><dt>{T("السياق في المملكة", "Saudi context")}</dt><dd dir="auto">{g.ksa} <span className="small muted">{T("تحقق من انطباقه على جهتك.", "Check that it applies to your organisation.")}</span></dd></div> : null}</dl>
      <div className="compare">
        <div><h4>{T("النص الأصلي في الميثاق", "Original text in the charter")}</h4>{g.original ? <pre dir="auto">{g.original}</pre> : <p className="muted small">{T("لا نص لهذا العنصر في الميثاق.", "The charter has no text for this element.")}</p>}</div>
        <div><h4>{T("المحتوى المقترح للإضافة", "Proposed content to add")}{p ? <span className="small muted"> · {T("الإصدار", "version")} {p.version} · {p.by === "llm" ? <>{T("نموذج لغوي", "language model")} <bdi>{p.model}</bdi></> : T("محرك القواعد", "rule engine")}</span> : null}</h4>
          {!p ? <p className="muted small">{T("لم يُولَّد محتوى بعد.", "No content generated yet.")}</p> : edit !== null
            ? <textarea className="input" dir="auto" rows={Math.max(5, edit.split("\n").length + 1)} value={edit} onChange={e => setEdit(e.target.value)} aria-label={T("المحتوى المقترح", "Proposed content")} />
            : <ul className="lines">{p.lines.map((l: any, i: number) => <li key={i}><span className={`tag ${KIND[l.kind]?.[2] || ""}`}>{T(...((KIND[l.kind] || KIND.recommendation).slice(0, 2) as [string, string]))}</span><span dir="auto">{l.text}</span>
              {l.check ? <span className="small" style={{ color: "var(--warning)" }}>{T("يتضمن رقماً ليس في الميثاق؛ تحقق منه.", "Contains a figure that is not in the charter; check it.")}</span> : null}</li>)}</ul>}
          {p?.needs?.length ? <div className="note warning" style={{ marginBlockStart: 8 }}><AlertTriangle /><div><b>{T("بيانات مطلوبة منك لأن النظام لا يختلقها", "Needed from you - the system does not invent it")}</b><ul style={{ margin: "4px 0 0", paddingInlineStart: 18 }}>{p.needs.map((n: string, i: number) => <li key={i} dir="auto">{n}</li>)}</ul></div></div> : null}
          {p?.instructions_ignored ? <p className="small" style={{ color: "var(--warning)" }}>{T("محرك القواعد لا ينفذ تعليمات حرة. اربط نموذجاً لغوياً لإعادة التوليد بتعليماتك.", "The rule engine cannot follow free-text instructions. Connect a language model to regenerate with your instructions.")}</p> : null}
          {p?.llm_error ? <p className="small muted"><bdi>{p.llm_error}</bdi></p> : null}</div></div>
      {!done && <>
        <div className="row" style={{ gap: 6 }}>
          {!p ? <button className="btn primary" onClick={() => gen()}><Sparkles />{T("ولّد المحتوى بالذكاء الاصطناعي", "Generate with AI")}</button> : <>
            <button className="btn primary" disabled={g.decision === "rejected"} onClick={() => decide("accept", edit ?? "")}><Check />{edit !== null && edit !== proposed ? T("اعتمد بعد تعديلي", "Accept my edit") : T("اقبل وأضف للميثاق", "Accept and add")}</button>
            {edit === null ? <button className="btn" onClick={() => setEdit(proposed)}><Pencil />{T("عدّل يدوياً", "Edit by hand")}</button> : <button className="btn" onClick={() => setEdit(null)}><X />{T("ألغِ التعديل", "Discard edit")}</button>}
            {g.decision === "rejected" ? <button className="btn" onClick={() => decide("reopen")}><RotateCcw />{T("أعد فتحه", "Reopen")}</button> : <button className="btn danger" onClick={() => decide("reject")}><X />{T("ارفض", "Reject")}</button>}</>}
</div>
        {p && <div className="regen"><label className="field"><span>{T("إعادة التوليد بتعليمات إضافية", "Regenerate with extra instructions")}</span><textarea className="input" dir="auto" rows={2} value={ins} onChange={e => setIns(e.target.value)} placeholder={T("مثال: اجعل المؤشرات ربع سنوية واذكر مسؤول القياس", "e.g. make the indicators quarterly and name who measures them")} /></label>
          <div className="row" style={{ gap: 5 }}>{HINTS.map(([a, e]) => <button key={e} className="chip" onClick={() => setIns(x => (x ? x + T("، ", ", ") : "") + T(a, e))}>{T(a, e)}</button>)}
            <button className="btn sm" style={{ marginInlineStart: "auto" }} onClick={() => gen(ins)}><RefreshCw />{T("أعد التوليد", "Regenerate")}</button></div>
          {g.history?.length ? <span className="small muted">{T(`${g.history.length} إصدار سابق محفوظ.`, `${g.history.length} earlier version(s) kept.`)}</span> : null}</div>}</>}
    </div>}</div>;
}

/* ------------------------------------------------------------------ risk workbench */
const DIMS: [string, string, string][] = [["financial", "مالي", "Financial"], ["schedule", "زمني", "Schedule"], ["operational", "تشغيلي", "Operational"], ["compliance", "تنظيمي وسمعة", "Compliance"]];
const STRAT: Record<string, [string, string]> = { avoid: ["تجنب", "Avoid"], mitigate: ["تخفيف", "Mitigate"], transfer: ["نقل", "Transfer"], accept: ["قبول", "Accept"] };
const LV = ["low", "moderate", "high", "critical"], LVC: Record<string, string> = { low: "#3dbf8f", moderate: "#f2c14e", high: "#f28c3a", critical: "#e5475c" };
const EDGE: Record<string, [string, string, string]> = { common_cause: ["سبب جذري مشترك", "Shared root cause", "#a78bfa"], triggers: ["خطر يسبب آخر", "One sets off another", "#ff7a59"], concurrent: ["متزامنان بأثر تراكمي", "Live at the same time", "#38c6f4"] };

export function RiskWorkbench({ s, call, patch, gen, done, busy }: { s: any; call: Call; patch: (b: any) => Promise<any>; gen: (w: string) => Promise<any>; done: boolean; busy: string }) {
  const { T, num, money } = useApp();
  const d = s.draft, risks: any[] = d.risks || [], a = d.risk_analysis || {}, queue: any[] = d.risk_review || [];
  const [tab, setTab] = useState(queue.length ? "queue" : "register");
  const [f, setF] = useState({ cat: "", phase: "", act: "", level: "" });
  const [sel, setSel] = useState<any>(null);
  const leaf = useMemo(() => (d.activities || []).filter((x: any) => !x.is_summary), [d.activities]);
  const actName = (k: string) => (d.activities || []).find((x: any) => x.key === k)?.name || k;
  const shown = risks.filter(r => (!f.cat || r.category === f.cat) && (!f.phase || r.phase === f.phase) && (!f.act || r.related_activities?.includes(f.act)) && (!f.level || r.level === f.level));
  if (!a.grid) return <div className="note warning"><AlertTriangle />{T("هذا السجل وُلّد بإصدار سابق. اضغط «ولّد من جديد» لبنائه بمحرك المخاطر الجديد.", "This register was produced by an earlier version. Press “Regenerate” to rebuild it with the new risk engine.")}
    <button className="btn sm" disabled={!!busy || done} onClick={() => gen("risks")}><RefreshCw />{T("ولّد من جديد", "Regenerate")}</button></div>;
  const fin = a.financial || {}, cov = a.coverage || {};
  const save = (r: any) => patch({ risks: risks.some(x => x.code === r.code) ? risks.map(x => (x.code === r.code ? r : x)) : [...risks, r] });
  const filters = <div className="row" style={{ gap: 6 }}>
    <select className="input sm" value={f.cat} onChange={e => setF({ ...f, cat: e.target.value })} aria-label={T("التصنيف", "Category")}><option value="">{T("كل التصنيفات", "All categories")}</option>{(a.categories || []).map((c: any) => <option key={c.key} value={c.key}>{c.name} ({c.count})</option>)}</select>
    <select className="input sm" value={f.phase} onChange={e => setF({ ...f, phase: e.target.value })} aria-label={T("المرحلة", "Phase")}><option value="">{T("كل المراحل", "All phases")}</option>{(d.phases || []).map((p: any) => <option key={p.key} value={p.key}>{p.name}</option>)}</select>
    <select className="input sm" style={{ maxWidth: 240 }} value={f.act} onChange={e => setF({ ...f, act: e.target.value })} aria-label={T("النشاط", "Activity")}><option value="">{T("كل الأنشطة", "All activities")}</option>{leaf.map((x: any) => <option key={x.key} value={x.key}>{x.wbs_code} {x.name}</option>)}</select>
    <select className="input sm" value={f.level} onChange={e => setF({ ...f, level: e.target.value })} aria-label={T("المستوى", "Level")}><option value="">{T("كل المستويات", "All levels")}</option>{LV.map(l => <option key={l} value={l}>{T(...({ low: ["منخفض", "Low"], moderate: ["متوسط", "Moderate"], high: ["مرتفع", "High"], critical: ["حرج", "Critical"] } as any)[l] as [string, string])}</option>)}</select>
    {(f.cat || f.phase || f.act || f.level) && <button className="btn ghost sm" onClick={() => setF({ cat: "", phase: "", act: "", level: "" })}><X />{T("أزل التصفية", "Clear")}</button>}</div>;
  const blank = () => setSel({ code: `R-${String(Math.max(0, ...risks.map(r => +r.code.split("-")[1] || 0)) + 1).padStart(3, "0")}`, _new: true, manual: true, title: "", category: "operational", root_cause: "", event: "", effect: "", indicators: [], related_activities: [],
    probability: 3, impacts: { financial: 2, schedule: 2, operational: 2, compliance: 1 }, strategy: "mitigate", preventive: [], corrective: [], contingency: "", owner_name: d.profile.manager?.value || "", status: "open", tag: "user", by: "user", success_metrics: [] });
  return <div className="stack">
    <div className={`note ${a.by === "llm" ? "" : "warning"}`} style={{ margin: 0 }}><Sparkles /><div>{a.by === "llm"
      ? <>{T("حلّل النموذج اللغوي كل نشاط واستنتج مخاطره، ثم تحقق محرك المخاطر من ارتباط كل خطر بنشاط حقيقي وحسب كل الدرجات والقيم المالية.", "The language model analysed every activity and inferred its risks; the risk engine then verified each link to a real activity and computed every score and financial value.")} <bdi>({a.model})</bdi></>
      : <>{T("ولّد محرك القواعد المخاطر من طبيعة كل نشاط ومدته وتكلفته وفائضه الزمني واعتمادياته. الاحتمالية والأثر تقديرات تخطيط تحتاج مراجعتك؛ لتحليل أعمق اربط نموذجاً لغوياً.", "The rule engine derived the risks from each activity's nature, duration, cost, float and dependencies. Probability and impact are planning estimates for you to review; connect a language model for deeper analysis.")}{a.llm_error ? <> <bdi>{a.llm_error}</bdi></> : null}</>}
      <span className="small muted"> · {T("الإصدار", "version")} {a.version} · <bdi>{String(a.generated_at || "").replace("T", " ")}</bdi></span></div></div>
    <div className="t-kpis risk-kpis">
      <div className="t-kpi k-a"><span>{T("المخاطر", "Risks")}</span><b>{num(risks.length)}</b><small>{T(`تغطي ${cov.covered} من ${cov.activities} نشاطاً`, `covering ${cov.covered} of ${cov.activities} activities`)}</small></div>
      <div className="t-kpi k-d"><span>{T("حرجة ومرتفعة", "Critical and high")}</span><b>{num((a.levels?.critical || 0) + (a.levels?.high || 0))}</b><small>{T(`بعد المعالجة: ${(a.residual_levels?.critical || 0) + (a.residual_levels?.high || 0)}`, `after treatment: ${(a.residual_levels?.critical || 0) + (a.residual_levels?.high || 0)}`)}</small></div>
      <div className="t-kpi k-c"><span>{T("تحتاج تصعيداً", "Need escalation")}</span><b>{num((a.escalations || []).length)}</b><small>{T(`حد التحمل: أثر ${a.tolerance?.impact} من 5`, `tolerance: impact ${a.tolerance?.impact} of 5`)}</small></div>
      <div className="t-kpi k-b"><span>{T("التعرض المالي المتوقع", "Expected exposure")}</span><b>{fin.quantified ? money(fin.emv) : "—"}</b><small>{fin.quantified ? T(`${num(fin.emv_pct, 1)}٪ من الميزانية · احتياطي مقترح ${money(fin.reserve)}`, `${num(fin.emv_pct, 1)}% of budget · suggested reserve ${money(fin.reserve)}`) : T("لا ميزانية في الميثاق", "No budget in the charter")}</small></div></div>
    <Tabs tabs={[["register", T("سجل المخاطر", "Risk register")], ["heat", T("المصفوفة الحرارية", "Heat map")], ["money", T("التحليل المالي", "Financial analysis")], ["map", T("خريطة الترابط", "Dependency map")], ["queue", T(`تغييرات مقترحة (${queue.length})`, `Proposed changes (${queue.length})`)]]} value={tab} onChange={setTab} />

    {tab === "register" && <section className="panel"><header><div><h2>{T("سجل المخاطر التفصيلي", "Detailed risk register")}</h2><p>{T("كل خطر مرتبط بنشاط واحد أو أكثر. اضغط خطراً لعرض سببه وتقييمه المبرر وخطة معالجته وتحليله المالي وتعديلها.", "Every risk is linked to one or more activities. Press a risk for its cause, justified rating, response plan and financial analysis, and to edit them.")}</p></div>
      <div className="row"><button className="btn sm" disabled={!!busy || done} onClick={blank}><Plus />{T("أضف خطراً", "Add a risk")}</button><button className="btn sm" disabled={!!busy || done} onClick={() => gen("risks")}><RefreshCw />{T("ولّد من جديد", "Regenerate")}</button></div></header>
      <div className="body" style={{ paddingBlockEnd: 0 }}>{filters}</div>
      <div className="tbl-wrap" style={{ maxHeight: 620 }}><table className="tbl"><thead><tr><th>{T("الرمز", "ID")}</th><th>{T("الخطر", "Risk")}</th><th>{T("التصنيف", "Category")}</th><th>{T("الأنشطة", "Activities")}</th><th className="num">{T("ح", "P")}</th><th>{T("الآثار", "Impacts")}</th><th className="num">{T("الدرجة", "Score")}</th><th>{T("المستوى", "Level")}</th><th>{T("المعالجة", "Response")}</th><th>{T("المتبقي", "Residual")}</th><th className="num">EMV</th></tr></thead>
        <tbody>{shown.length === 0 ? <tr><td colSpan={11}><Empty>{T("لا مخاطر تطابق التصفية.", "No risks match the filter.")}</Empty></td></tr> : shown.map(r => <tr key={r.code} className="click" onClick={() => setSel(r)}>
          <td className="num">{r.code}</td><td style={{ minWidth: 260 }}><span className="strong" dir="auto">{r.title}</span>{r.escalate && <span className="tag critical" style={{ marginInlineStart: 6 }}>{T("تصعيد", "Escalate")}</span>}
            {r.rating_estimated && <div className="small" style={{ color: "var(--warning)" }}>{T("الميثاق لم يحدد التقييم؛ القيم تقدير يحتاج تأكيدك.", "The charter gives no rating; the values are estimates to confirm.")}</div>}</td>
          <td className="small">{r.category_name}{r.subcategory ? <div className="muted">{r.subcategory}</div> : null}</td>
          <td className="small" title={(r.related_activities || []).map(actName).join("\n")}>{num((r.related_activities || []).length)}{r.on_critical && <span className="tag critical" style={{ marginInlineStart: 4 }}>{T("حرج", "CP")}</span>}</td>
          <td className="num">{r.probability}</td><td><span className="imp">{DIMS.map(([k, ar, en]) => <i key={k} data-v={r.impacts[k]} title={`${T(ar, en)}: ${r.impacts[k]}`}>{r.impacts[k]}</i>)}</span></td>
          <td className="num strong">{r.score}</td><td><Status v={r.level} /></td><td className="small">{T(...STRAT[r.strategy])}</td><td><Status v={r.residual.level} /></td>
          <td className="num small">{r.financial.quantified ? money(r.financial.emv) : "—"}</td></tr>)}</tbody></table></div>
      <div className="body small muted">{T("الآثار بالترتيب: مالي · زمني · تشغيلي · تنظيمي وسمعة. الدرجة = الاحتمالية × أعلى أثر، وليست المتوسط.", "Impacts in order: financial · schedule · operational · compliance. Score = probability × the highest impact, not the average.")}</div></section>}

    {tab === "heat" && <Heat risks={shown} all={risks} d={d} filters={filters} pick={setSel} />}
    {tab === "money" && <Money fin={fin} risks={risks} pick={setSel} />}
    {tab === "map" && <DepMap risks={risks} links={a.links} pick={setSel} actName={actName} />}
    {tab === "queue" && <section className="panel"><header><div><h2>{T("تغييرات مقترحة على السجل", "Proposed changes to the register")}</h2><p>{T("عند تعديل نشاط أو إضافته أو حذفه يحدد النظام المخاطر المتأثرة ويقترح إعادة تقييمها. لا يُطبَّق شيء قبل موافقتك.", "When an activity is edited, added or removed, the system finds the risks it touches and proposes a reassessment. Nothing is applied before you agree.")}</p></div>
      {queue.length > 1 && !done && <button className="btn sm primary" onClick={() => call("rq", () => api.post(`/initiation/${s.id}/risk-review/all`, { action: "apply" }), T("طُبّقت التغييرات.", "Changes applied."))}><Check />{T("طبّق الكل", "Apply all")}</button>}</header>
      {queue.length === 0 ? <Empty>{T("لا تغييرات معلقة. عدّل نشاطاً في خطوة هيكل العمل ليظهر أثره هنا.", "No pending changes. Edit an activity in the WBS step to see its effect here.")}</Empty> : <div className="body stack tight">{queue.map(c => <div key={c.id} className="change">
        <div className="grow"><div className="row" style={{ gap: 6 }}><span className={`tag ${c.type === "add" ? "good" : c.type === "orphan" ? "critical" : "info"}`}>{T(...(({ add: ["خطر جديد مقترح", "New risk proposed"], link: ["ربط بنشاط جديد", "Link to a new activity"], reassess: ["إعادة تقييم", "Reassess"], unlink: ["فك ارتباط", "Unlink"], orphan: ["حذف خطر بلا نشاط", "Remove orphaned risk"] } as any)[c.type] as [string, string]))}</span>
          {c.risk && <b>{c.risk}</b>}<span dir="auto">{c.type === "add" ? c.proposed.title : risks.find(r => r.code === c.risk)?.title}</span></div>
          <p dir="auto" style={{ margin: "4px 0 0" }}>{c.reason}</p>
          {c.before && c.after && <div className="row small" style={{ gap: 14, marginBlockStart: 4 }}><span>{T("قبل", "Before")}: P{c.before.probability} × {c.before.impact} = {c.before.score} <Status v={c.before.level} /></span><span>{T("بعد", "After")}: P{c.after.probability} × {c.after.impact} = {c.after.score} <Status v={c.after.level} /></span>
            {c.after.emv != null && <span>EMV: {money(c.before.emv)} → <b>{money(c.after.emv)}</b></span>}{!c.changed && <span className="muted">{T("لا تغيير في التقييم المحسوب.", "No change in the calculated rating.")}</span>}</div>}</div>
        {!done && <div className="row" style={{ gap: 4, flexWrap: "nowrap" }}><button className="btn sm primary" onClick={() => call("rq", () => api.post(`/initiation/${s.id}/risk-review/${c.id}`, { action: "apply" }))}><Check />{T("وافق", "Apply")}</button>
          <button className="btn sm" onClick={() => call("rq", () => api.post(`/initiation/${s.id}/risk-review/${c.id}`, { action: "dismiss" }))}>{T("تجاهل", "Dismiss")}</button></div>}</div>)}</div>}</section>}

    {sel && <RiskEditor r={sel} d={d} leaf={leaf} done={done} onClose={() => setSel(null)} save={r => save(r).then(() => setSel(null))} remove={() => patch({ risks: risks.filter(x => x.code !== sel.code) }).then(() => setSel(null))} />}
  </div>;
}

function Heat({ risks, all, d, filters, pick }: { risks: any[]; all: any[]; d: any; filters: any; pick: (r: any) => void }) {
  const { T, num } = useApp();
  const [after, setAfter] = useState(false);
  const [cell, setCell] = useState<[number, number] | null>(null);
  const snaps: any[] = d.risk_snapshots || [];
  const [cmp, setCmp] = useState(-1);
  const th = { low: 4, moderate: 9, high: 14 };
  const lvl = (sc: number) => (sc <= th.low ? "low" : sc <= th.moderate ? "moderate" : sc <= th.high ? "high" : "critical");
  const pi = (r: any) => (after ? [r.residual.probability, r.residual.impact] : [r.probability, r.impact]);
  const inCell = (p: number, i: number) => risks.filter(r => pi(r)[0] === p && pi(r)[1] === i);
  const list = cell ? inCell(cell[0], cell[1]) : risks.filter(r => (after ? r.residual.level : r.level) === "critical" || (after ? r.residual.level : r.level) === "high");
  const csv = () => { const rows = [["ID", "Risk", "Category", "Probability", "Impact", "Score", "Level", "Residual level", "Strategy", "Owner", "Activities"], ...all.filter(r => r.level === "critical" || r.level === "high").map(r => [r.code, r.title, r.category_name, r.probability, r.impact, r.score, r.level, r.residual.level, r.strategy, r.owner_name || "", (r.related_activities || []).length])];
    saveBlob(new Blob(["\ufeff" + rows.map(x => x.map(v => `"${String(v).replace(/"/g, '""')}"`).join(",")).join("\n")], { type: "text/csv;charset=utf-8" }), "critical-risks.csv"); };
  return <section className="panel"><header><div><h2>{T("المصفوفة الحرارية 5×5", "5×5 heat map")}</h2><p>{T("الاحتمالية عمودياً والأثر الأعلى أفقياً. اضغط خلية لعرض مخاطرها.", "Probability vertically, highest impact horizontally. Press a cell to list its risks.")}</p></div>
    <div className="row"><div className="seg"><button aria-pressed={!after} onClick={() => setAfter(false)}>{T("قبل المعالجة", "Before treatment")}</button><button aria-pressed={after} onClick={() => setAfter(true)}>{T("بعد المعالجة", "After treatment")}</button></div>
      <button className="btn sm" onClick={csv}><Download />{T("صدّر المخاطر الحرجة والمرتفعة", "Export critical and high risks")}</button></div></header>
    <div className="body stack">{filters}
      <div className="heat-wrap"><div className="hm"><div className="hm-y">{T("الاحتمالية", "Probability")}</div>
        <div className="hm-g">{[5, 4, 3, 2, 1].map(p => [1, 2, 3, 4, 5].map(i => { const rs = inCell(p, i), old = cmp >= 0 ? snaps[cmp]?.cells?.[5 - p]?.[i - 1] ?? 0 : null, on = cell?.[0] === p && cell?.[1] === i;
          return <button key={`${p}-${i}`} className={`hm-c ${on ? "on" : ""}`} style={{ background: LVC[lvl(p * i)] }} onClick={() => setCell(on ? null : [p, i])} aria-label={`P${p} I${i}: ${rs.length}`}>
            <b>{rs.length || ""}</b>{old != null && !after && rs.length - old !== 0 ? <small>{rs.length - old > 0 ? "+" : ""}{rs.length - old}</small> : null}<span>{p * i}</span></button>; }))}</div>
        <div className="hm-x">{T("الأثر", "Impact")} →</div></div>
        <div className="grow stack tight" style={{ minWidth: 260 }}>
          <div className="row" style={{ gap: 10 }}>{LV.map(l => <span key={l} className="row small" style={{ gap: 4 }}><i className="dot" style={{ background: LVC[l] }} />{num(risks.filter(r => (after ? r.residual.level : r.level) === l).length)} <Status v={l} /></span>)}</div>
          {snaps.length > 1 && !after && <label className="field inline"><span>{T("قارن مع إصدار سابق", "Compare with an earlier version")}</span><select className="input sm" value={cmp} onChange={e => setCmp(+e.target.value)}><option value={-1}>{T("بلا مقارنة", "No comparison")}</option>{snaps.slice(0, -1).map((x, i) => <option key={i} value={i}>{x.label} — {num(x.total)} {T("خطراً", "risks")}</option>)}</select></label>}
          <h4 style={{ margin: 0 }}>{cell ? T(`مخاطر الخلية: احتمالية ${cell[0]} × أثر ${cell[1]}`, `Risks in the cell: probability ${cell[0]} × impact ${cell[1]}`) : T("المخاطر الحرجة والمرتفعة", "Critical and high risks")} ({num(list.length)})</h4>
          <div className="mini-list">{list.length === 0 ? <span className="muted small">{T("لا مخاطر هنا.", "No risks here.")}</span> : list.map(r => <button key={r.code} className="cite" onClick={() => pick(r)}><span className="row" style={{ gap: 6, flexWrap: "nowrap" }}><b>{r.code}</b><span className="grow" dir="auto">{r.title}</span><Status v={after ? r.residual.level : r.level} /></span></button>)}</div></div></div></div></section>;
}

function Money({ fin, risks, pick }: { fin: any; risks: any[]; pick: (r: any) => void }) {
  const { T, num, money } = useApp();
  if (!fin.quantified) return <section className="panel"><div className="body stack"><div className="note warning"><AlertTriangle />{fin.reason}</div><Assume a={fin.assumptions} /></div></section>;
  const sc = fin.scenarios, max = Math.max(sc.pessimistic, 1), catMax = Math.max(...fin.by_category.map((c: any) => c.emv), 1);
  return <div className="stack">
    <div className="money-grid">{[[T("إجمالي القيمة النقدية المتوقعة (EMV)", "Total expected monetary value"), money(fin.emv), T(`${num(fin.emv_pct, 2)}٪ من الميزانية`, `${num(fin.emv_pct, 2)}% of the budget`)],
      [T("ازدواج أُزيل من الإجمالي", "Double counting removed"), money(fin.double_count_removed), T(`المجموع الخام ${money(fin.emv_raw)}`, `raw sum ${money(fin.emv_raw)}`)],
      [T("تكلفة معالجة المخاطر", "Cost of treating the risks"), money(fin.treatment_cost), T("تقدير أولي حسب الاستراتيجية", "first estimate by strategy")],
      [T("التعرض المتبقي بعد المعالجة", "Exposure left after treatment"), money(fin.residual_emv), T(`يُتجنب ${money(fin.avoided)}`, `${money(fin.avoided)} avoided`)],
      [T("احتياطي الطوارئ المقترح", "Suggested contingency reserve"), money(fin.reserve), T(`${num(fin.reserve_pct, 2)}٪ من الميزانية`, `${num(fin.reserve_pct, 2)}% of the budget`)],
      [T("صافي منفعة المعالجة", "Net benefit of treatment"), money(fin.net_benefit), fin.net_benefit >= 0 ? T("المعالجة أقل كلفة من الخسارة المتجنبة", "treatment costs less than the loss it avoids") : T("المعالجة أعلى كلفة من الخسارة المتجنبة", "treatment costs more than the loss it avoids")]]
      .map(([l, v, sub]) => <div key={l as string} className="money"><span>{l}</span><b>{v}</b><small>{sub}</small></div>)}</div>
    <div className="grid g2">
      <section className="panel"><header><div><h2>{T("السيناريوهات", "Scenarios")}</h2><p>{T("أثر المخاطر المتوقع على ميزانية المشروع.", "The expected effect of the risks on the project budget.")}</p></div></header><div className="body stack tight">
        {[["optimistic", "متفائل", "Optimistic", "#3dbf8f"], ["expected", "متوقع", "Expected", "#2f8fff"], ["pessimistic", "متشائم", "Pessimistic", "#e5475c"]].map(([k, ar, en, c]) => <div key={k} className="crit-row"><div className="row" style={{ justifyContent: "space-between" }}><span>{T(ar, en)}</span><b>{money(sc[k])}</b></div><div className="meter"><i style={{ width: `${sc[k] * 100 / max}%`, background: c }} /></div></div>)}
        <h4 style={{ marginBlockEnd: 0 }}>{T("المعالجة مقابل عدم المعالجة", "Treating versus not treating")}</h4>
        <div className="crit-row"><div className="row" style={{ justifyContent: "space-between" }}><span>{T("تكلفة عدم المعالجة (الخسارة المتوقعة)", "Cost of not treating (expected loss)")}</span><b>{money(fin.untreated_cost)}</b></div><div className="meter"><i style={{ width: "100%", background: "#e5475c" }} /></div></div>
        <div className="crit-row"><div className="row" style={{ justifyContent: "space-between" }}><span>{T("مع المعالجة (تكلفتها + المتبقي)", "With treatment (its cost + what remains)")}</span><b>{money(fin.treated_cost)}</b></div><div className="meter"><i style={{ width: `${Math.min(100, fin.treated_cost * 100 / Math.max(fin.untreated_cost, 1))}%`, background: "#3dbf8f" }} /></div></div>
        {fin.not_worth.length > 0 && <div className="note warning" style={{ margin: 0 }}><AlertTriangle /><div>{T("مخاطر تكلفة معالجتها أعلى من الخسارة التي تتجنبها؛ راجع استراتيجيتها: ", "Risks whose treatment costs more than the loss it avoids; review their strategy: ")}{fin.not_worth.map((c: string) => <button key={c} className="chip" onClick={() => pick(risks.find(r => r.code === c))}>{c}</button>)}</div></div>}</div></section>
      <section className="panel"><header><div><h2>{T("التعرض حسب التصنيف", "Exposure by category")}</h2></div></header><div className="body stack tight">{fin.by_category.map((c: any) => <div key={c.category} className="crit-row"><div className="row" style={{ justifyContent: "space-between" }}><span>{c.name}</span><b>{money(c.emv)}</b></div><div className="meter"><i style={{ width: `${c.emv * 100 / catMax}%`, background: "#7b5cff" }} /></div></div>)}</div></section></div>
    <section className="panel"><header><h2>{T("أعلى المخاطر تعرضاً مالياً", "Largest financial exposures")}</h2></header><div className="tbl-wrap"><table className="tbl"><thead><tr><th>{T("الرمز", "ID")}</th><th>{T("الخطر", "Risk")}</th><th className="num">{T("خسارة متفائلة", "Optimistic loss")}</th><th className="num">{T("مرجحة", "Likely")}</th><th className="num">{T("متشائمة", "Pessimistic")}</th><th className="num">EMV</th><th className="num">{T("تكلفة المعالجة", "Treatment cost")}</th><th className="num">{T("صافي المنفعة", "Net benefit")}</th></tr></thead>
      <tbody>{fin.top.map((t: any) => { const r = risks.find(x => x.code === t.code); if (!r) return null; const x = r.financial; return <tr key={t.code} className="click" onClick={() => pick(r)}><td className="num">{r.code}</td><td dir="auto">{r.title}</td><td className="num">{money(x.loss_low)}</td><td className="num">{money(x.loss_likely)}</td><td className="num">{money(x.loss_high)}</td><td className="num strong">{money(x.emv)}</td><td className="num">{money(x.treatment_cost)}</td><td className="num" style={{ color: x.net_benefit >= 0 ? "var(--good)" : "var(--critical)" }}>{money(x.net_benefit)}</td></tr>; })}</tbody></table></div></section>
    <section className="panel"><header><h2>{T("الافتراضات المعلنة", "Declared assumptions")}</h2></header><div className="body"><Assume a={fin.assumptions} />
      {fin.not_quantified > 0 && <p className="small muted">{T(`${fin.not_quantified} خطراً بلا تقدير مالي لأن أنشطته بلا تكلفة.`, `${fin.not_quantified} risk(s) have no financial estimate because their activities carry no cost.`)}</p>}</div></section></div>;
}
const Assume = ({ a }: { a: string[] }) => <ol className="small" style={{ margin: 0, paddingInlineStart: 20, display: "grid", gap: 3 }}>{(a || []).map((x, i) => <li key={i} dir="auto">{x}</li>)}</ol>;

function DepMap({ risks, links, pick, actName }: { risks: any[]; links: any; pick: (r: any) => void; actName: (k: string) => string }) {
  const { T, num } = useApp();
  const [on, setOn] = useState<Record<string, boolean>>({ common_cause: true, triggers: true, concurrent: true });
  const [hot, setHot] = useState<string | null>(null);
  const S = 560, C = S / 2, R = 215, n = risks.length || 1;
  const pos = useMemo(() => Object.fromEntries(risks.map((r, i) => { const a = -Math.PI / 2 + (i * 2 * Math.PI) / n; return [r.code, [C + R * Math.cos(a), C + R * Math.sin(a)]]; })), [risks]);  // eslint-disable-line
  const edges = (links?.edges || []).filter((e: any) => on[e.type] && pos[e.from] && pos[e.to]);
  const mine = hot ? edges.filter((e: any) => e.from === hot || e.to === hot) : [];
  const hr = risks.find(r => r.code === hot);
  return <section className="panel"><header><div><h2>{T("خريطة ترابط المخاطر", "Risk dependency map")}</h2><p>{T("كل دائرة خطر، وحجمها بعدد أنشطته. اضغط خطراً لعرض علاقاته وأسبابها.", "Each circle is a risk, sized by its number of activities. Press one to see its relations and why.")}</p></div>
    <div className="row" style={{ gap: 5 }}>{Object.entries(EDGE).map(([k, [ar, en, c]]) => <button key={k} className={`chip ${on[k] ? "on" : ""}`} aria-pressed={on[k]} onClick={() => setOn({ ...on, [k]: !on[k] })}><i className="dot" style={{ background: c }} />{T(ar, en)} ({num(links?.counts?.[k] || 0)})</button>)}</div></header>
    <div className="body depmap"><svg viewBox={`0 0 ${S} ${S}`} role="img" aria-label={T("خريطة ترابط المخاطر", "Risk dependency map")}>
      <defs>{Object.entries(EDGE).map(([k, v]) => <marker key={k} id={`ar-${k}`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill={v[2]} /></marker>)}</defs>
      {edges.map((e: any, i: number) => { const [x1, y1] = pos[e.from], [x2, y2] = pos[e.to], dim = hot && e.from !== hot && e.to !== hot;
        return <path key={i} d={`M${x1},${y1} Q${C},${C} ${x2},${y2}`} fill="none" stroke={EDGE[e.type][2]} strokeWidth={dim ? 0.8 : 1.8} opacity={dim ? 0.12 : 0.75} strokeDasharray={e.type === "concurrent" ? "4 4" : undefined} markerEnd={e.type === "triggers" ? `url(#ar-${e.type})` : undefined} />; })}
      {risks.map(r => { const [x, y] = pos[r.code], rad = 9 + Math.min(9, (r.related_activities?.length || 1) * 2), dim = hot && hot !== r.code && !mine.some((e: any) => e.from === r.code || e.to === r.code), out = x >= C;
        return <g key={r.code} className="planet" tabIndex={0} role="button" aria-label={`${r.code} ${r.title}`} opacity={dim ? 0.3 : 1} onClick={() => setHot(hot === r.code ? null : r.code)} onKeyDown={e => e.key === "Enter" && setHot(hot === r.code ? null : r.code)}>
          <circle cx={x} cy={y} r={rad} fill={LVC[r.level]} className="body" stroke={hot === r.code ? "var(--ink)" : "#fff"} strokeWidth={hot === r.code ? 3 : 1.5} />
          <text x={x + (out ? rad + 5 : -rad - 5)} y={y + 4} textAnchor={out ? "start" : "end"} style={{ fontSize: 11, fill: "var(--ink-2)" }}>{r.code}</text></g>; })}</svg>
      <div className="stack tight" style={{ minWidth: 260 }}>
        {hr ? <><div className="row" style={{ gap: 6 }}><b>{hr.code}</b><Status v={hr.level} /><button className="btn ghost sm" onClick={() => pick(hr)}>{T("افتح تفاصيله", "Open details")}</button></div><p dir="auto" style={{ margin: 0 }}>{hr.title}</p>
          <div className="small muted" dir="auto">{T("الأنشطة: ", "Activities: ")}{(hr.related_activities || []).map(actName).join(T("، ", ", "))}</div>
          {mine.length === 0 ? <span className="small muted">{T("لا علاقات لهذا الخطر ضمن الأنواع المعروضة.", "No relations for this risk among the types shown.")}</span> : mine.map((e: any, i: number) => <div key={i} className="rel" style={{ borderInlineStartColor: EDGE[e.type][2] }}><b>{e.from === hot ? e.to : e.from}</b> <span className="small">{T(EDGE[e.type][0], EDGE[e.type][1])}{e.type === "triggers" ? (e.from === hot ? T(" (يسببه)", " (sets it off)") : T(" (يتسبب به)", " (is set off by it)")) : ""}</span><div className="small muted" dir="auto">{e.why}</div></div>)}</>
          : <><h4 style={{ margin: 0 }}><GitBranch size={15} /> {T("ما تكشفه الخريطة", "What the map shows")}</h4>
            <ul className="small" style={{ margin: 0, paddingInlineStart: 18, display: "grid", gap: 4 }}>
              <li>{T(`${num(links?.clusters?.length || 0)} مجموعة مخاطر مترابطة تُحتسب مالياً مرة واحدة.`, `${num(links?.clusters?.length || 0)} group(s) of correlated risks, counted once financially.`)}</li>
              <li>{T(`${num(links?.multi_activity?.length || 0)} خطراً يؤثر على أكثر من نشاط.`, `${num(links?.multi_activity?.length || 0)} risk(s) affect more than one activity.`)}</li>
              <li>{T(`${num(links?.on_critical?.length || 0)} خطراً على أنشطة المسار الحرج.`, `${num(links?.on_critical?.length || 0)} risk(s) sit on critical-path activities.`)}</li>
              {links?.merged ? <li>{T(`${num(links.merged)} خطراً متكرراً دُمج في مثيله.`, `${num(links.merged)} duplicate risk(s) merged into their twin.`)}</li> : null}</ul>
            {links?.most_connected?.length ? <div className="small">{T("الأكثر ترابطاً: ", "Most connected: ")}{links.most_connected.map((c: string) => <button key={c} className="chip" onClick={() => setHot(c)}>{c}</button>)}</div> : null}</>}</div></div></section>;
}

function RiskEditor({ r, d, leaf, save, remove, onClose, done }: { r: any; d: any; leaf: any[]; save: (r: any) => Promise<any>; remove: () => Promise<any>; onClose: () => void; done: boolean }) {
  const { T, money, num } = useApp();
  const [v, setV] = useState<any>(() => JSON.parse(JSON.stringify(r)));
  const set = (k: string, x: any) => setV((o: any) => ({ ...o, [k]: x }));
  const rated = (k: string, x: number) => setV((o: any) => ({ ...o, manual: true, p_locked: true, rating_estimated: false, ...(k === "probability" ? { probability: x } : { impacts: { ...o.impacts, [k]: x } }) }));
  const lines = (k: string) => <textarea className="input" dir="auto" rows={Math.max(2, (v[k] || []).length)} disabled={done} value={(v[k] || []).join("\n")} onChange={e => set(k, e.target.value.split("\n"))} />;
  const x = r.financial || {}, out = () => save({ ...v, tag: v._new ? "user" : v.tag, indicators: (v.indicators || []).filter((s: string) => s.trim()), preventive: (v.preventive || []).filter((s: string) => s.trim()), corrective: (v.corrective || []).filter((s: string) => s.trim()), success_metrics: (v.success_metrics || []).filter((s: string) => s.trim()), _new: undefined });
  const sel = (k: string, val: number) => <select className="input" disabled={done} value={val} onChange={e => rated(k, +e.target.value)}>{[1, 2, 3, 4, 5].map(n => <option key={n}>{n}</option>)}</select>;
  return <Modal wide title={<>{v.code} <span className="small muted">{v.category_name}</span></>} onClose={onClose} footer={!done && <>{!v._new && <button className="btn danger" onClick={remove}><Trash2 />{T("احذف الخطر", "Delete risk")}</button>}<span className="grow" /><button className="btn" onClick={onClose}>{T("إلغاء", "Cancel")}</button>
    <button className="btn primary" disabled={!v.title?.trim()} onClick={out}><Check />{T("احفظ وأعد الحساب", "Save and recalculate")}</button></>}>
    <div className="stack">
      {!v._new && <div className="statement" dir="auto">{r.description}</div>}
      <div className="form-grid">
        <label className="field" style={{ gridColumn: "1 / -1" }}><span>{T("اسم الخطر", "Risk name")}</span><input className="input" dir="auto" disabled={done} value={v.title} onChange={e => set("title", e.target.value)} /></label>
        <label className="field"><span>{T("السبب الجذري (بسبب…)", "Root cause (because…)")}</span><textarea className="input" dir="auto" rows={2} disabled={done} value={v.root_cause || ""} onChange={e => set("root_cause", e.target.value)} /></label>
        <label className="field"><span>{T("الحدث المحتمل (قد…)", "Risk event (may…)")}</span><textarea className="input" dir="auto" rows={2} disabled={done} value={v.event || ""} onChange={e => set("event", e.target.value)} /></label>
        <label className="field"><span>{T("الأثر المتوقع (مما قد يؤدي إلى…)", "Effect (leading to…)")}</span><textarea className="input" dir="auto" rows={2} disabled={done} value={v.effect || ""} onChange={e => set("effect", e.target.value)} /></label>
        <label className="field"><span>{T("مؤشرات الإنذار المبكر (سطر لكل مؤشر)", "Early-warning indicators (one per line)")}</span>{lines("indicators")}</label>
        <label className="field"><span>{T("التصنيف", "Category")}</span><select className="input" disabled={done} value={v.category} onChange={e => set("category", e.target.value)}>{Object.entries(CATS).map(([k, [ar, en]]) => <option key={k} value={k}>{T(ar, en)}</option>)}</select></label>
        <label className="field"><span>{T("مالك الخطر", "Risk owner")}</span><input className="input" dir="auto" disabled={done} value={v.owner_name || ""} onChange={e => set("owner_name", e.target.value)} /></label>
        <label className="field" style={{ gridColumn: "1 / -1" }}><span>{T("الأنشطة المرتبطة", "Linked activities")} ({num((v.related_activities || []).length)})</span>
          <div className="act-pick">{leaf.map(a => { const on = (v.related_activities || []).includes(a.key); return <button key={a.key} type="button" disabled={done} className={`chip ${on ? "on" : ""}`} aria-pressed={on} onClick={() => set("related_activities", on ? v.related_activities.filter((k: string) => k !== a.key) : [...(v.related_activities || []), a.key])}>{a.wbs_code} <span dir="auto">{a.name}</span>{a.is_critical ? " ◆" : ""}</button>; })}</div></label></div>

      <h4>{T("التقييم", "Rating")}</h4>
      <div className="rate"><label className="field"><span>{T("الاحتمالية", "Probability")}</span>{sel("probability", v.probability)}</label>{DIMS.map(([k, ar, en]) => <label className="field" key={k}><span>{T(`الأثر ال${ar}`, `${en} impact`)}</span>{sel(k, v.impacts[k])}</label>)}
        {!v._new && <div className="rate-out"><span>{T("الدرجة", "Score")} <b>{r.score}</b></span><Status v={r.level} />{r.escalate && <span className="tag critical">{T("يتجاوز حد التحمل: تصعيد", "Above tolerance: escalate")}</span>}</div>}</div>
      {!v._new && <p className="small" dir="auto" style={{ margin: 0 }}><b>{T("مبرر التقييم: ", "Why this rating: ")}</b>{r.rationale}{r.model_why ? <> <span className="muted">{T("رأي النموذج: ", "Model's reasoning: ")}{r.model_why}</span></> : null}</p>}
      {v.driver && !v.manual && <p className="small muted" style={{ margin: 0 }}>{T("الاحتمالية والأثران المالي والزمني محسوبة من الخطة. تعديلك لأي منها يثبّت القيم يدوياً.", "Probability and the financial and schedule impacts are computed from the plan. Changing any of them fixes the values by hand.")}</p>}

      <h4>{T("خطة المعالجة", "Response plan")}</h4>
      <div className="form-grid">
        <label className="field"><span>{T("الاستراتيجية", "Strategy")}</span><select className="input" disabled={done} value={v.strategy} onChange={e => set("strategy", e.target.value)}>{Object.entries(STRAT).map(([k, [ar, en]]) => <option key={k} value={k}>{T(ar, en)}</option>)}</select></label>
        <label className="field"><span>{T("المسؤول عن التنفيذ", "Action owner")}</span><input className="input" dir="auto" disabled={done} value={v.action_owner || ""} onChange={e => set("action_owner", e.target.value)} /></label>
        <label className="field"><span>{T("الإجراءات الوقائية (سطر لكل إجراء)", "Preventive actions (one per line)")}</span>{lines("preventive")}</label>
        <label className="field"><span>{T("الإجراءات التصحيحية", "Corrective actions")}</span>{lines("corrective")}</label>
        <label className="field"><span>{T("خطة الطوارئ", "Contingency plan")}</span><textarea className="input" dir="auto" rows={2} disabled={done} value={v.contingency || ""} onChange={e => set("contingency", e.target.value)} /></label>
        <label className="field"><span>{T("مؤشرات نجاح المعالجة", "Success measures")}</span>{lines("success_metrics")}</label>
        <label className="field"><span>{T("الموارد المطلوبة", "Resources needed")}</span><input className="input" dir="auto" disabled={done} value={v.resources || ""} onChange={e => set("resources", e.target.value)} /></label>
        <label className="field"><span>{T("تكلفة المعالجة التقديرية", "Estimated treatment cost")}</span><input className="input num" type="number" min={0} disabled={done} value={v.treatment_cost_manual ? v.treatment_cost : x.treatment_cost ?? ""} onChange={e => setV((o: any) => ({ ...o, treatment_cost: +e.target.value, treatment_cost_manual: true }))} /></label>
        <label className="field"><span>{T("بدء التنفيذ", "Start")}</span><input className="input" type="date" disabled={done} value={v.treatment_start || ""} onChange={e => set("treatment_start", e.target.value)} /></label>
        <label className="field"><span>{T("الانتهاء المستهدف", "Target finish")}</span><input className="input" type="date" disabled={done} value={v.treatment_due || ""} onChange={e => set("treatment_due", e.target.value)} /></label>
        <label className="field"><span>{T("حالة الخطر", "Risk status")}</span><select className="input" disabled={done} value={v.status || "open"} onChange={e => set("status", e.target.value)}><option value="open">{T("مفتوح", "Open")}</option><option value="mitigating">{T("قيد المعالجة", "Being treated")}</option></select>
          <span className="small muted">{T("لا يُغلق الخطر بوجود خطة؛ يُغلق بعد زوال سببه في مرحلة التنفيذ.", "A plan does not close a risk; it closes once its cause is gone, during execution.")}</span></label></div>

      {!v._new && <><h4>{T("المخاطر المتبقية بعد المعالجة", "Residual risk after treatment")}</h4>
        <div className="rate"><label className="field"><span>{T("الاحتمالية المتبقية", "Residual probability")}</span><select className="input" disabled={done} value={v.residual.probability} onChange={e => setV((o: any) => ({ ...o, residual_manual: true, residual: { ...o.residual, probability: +e.target.value } }))}>{[1, 2, 3, 4, 5].map(n => <option key={n}>{n}</option>)}</select></label>
          <label className="field"><span>{T("الأثر المتبقي", "Residual impact")}</span><select className="input" disabled={done} value={v.residual.impact} onChange={e => setV((o: any) => ({ ...o, residual_manual: true, residual: { ...o.residual, impact: +e.target.value } }))}>{[1, 2, 3, 4, 5].map(n => <option key={n}>{n}</option>)}</select></label>
          <div className="rate-out"><span>{T("الدرجة الجديدة", "New score")} <b>{r.residual.score}</b></span><Status v={r.residual.level} />{r.residual.acceptable ? <span className="tag good">{T("مقبول", "Acceptable")}</span> : <span className="tag critical">{T("غير مقبول: يحتاج تصعيداً", "Not acceptable: escalate")}</span>}</div></div>
        <p className="small muted" style={{ margin: 0 }}>{r.residual.note}</p>
        <h4>{T("التحليل المالي", "Financial analysis")}</h4>
        {x.quantified ? <><div className="money-grid sm">{[[T("خسارة متفائلة", "Optimistic loss"), x.loss_low], [T("مرجحة", "Likely"), x.loss_likely], [T("متشائمة", "Pessimistic"), x.loss_high], [`EMV (${x.probability_pct}%)`, x.emv], [T("تكلفة المعالجة", "Treatment cost"), x.treatment_cost], [T("المتبقي بعد المعالجة", "Residual EMV"), x.residual_emv], [T("تكلفة عدم المعالجة", "Cost of not treating"), x.untreated_cost], [T("صافي المنفعة", "Net benefit"), x.net_benefit]]
          .map(([l, val]) => <div key={l as string} className="money"><span>{l}</span><b>{money(val)}</b></div>)}</div><p className="small muted" style={{ margin: 0 }} dir="auto">{T("أساس الحساب: ", "Basis: ")}{x.basis}. {x.worth_it ? "" : T("تكلفة المعالجة أعلى من الخسارة المتجنبة.", "Treatment costs more than the loss it avoids.")}</p></> : <p className="small muted">{x.reason}</p>}</>}
    </div></Modal>;
}
const CATS: Record<string, [string, string]> = { financial: ["مالية", "Financial"], governance: ["إدارية وتنظيمية", "Management and organisational"], technical: ["تقنية", "Technical"], schedule: ["الجدول الزمني", "Schedule"], people: ["الموارد البشرية", "Human resources"],
  procurement: ["المشتريات والتعاقدات", "Procurement and contracts"], legal: ["قانونية وتنظيمية", "Legal and regulatory"], quality: ["الجودة", "Quality"], operational: ["تشغيلية", "Operational"], cyber: ["الأمن السيبراني", "Cybersecurity"],
  data: ["البيانات والخصوصية", "Data and privacy"], stakeholder: ["أصحاب المصلحة", "Stakeholders"], reputation: ["السمعة", "Reputation"], strategic: ["استراتيجية", "Strategic"], external: ["خارجية وبيئية", "External and environmental"] };
