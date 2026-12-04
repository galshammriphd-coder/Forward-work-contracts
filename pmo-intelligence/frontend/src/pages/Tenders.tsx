import { ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Check, Crown, Download, FileText, Pencil, Plus, Play, Quote, Sparkles, Trash2, Upload } from "lucide-react";
import { api, saveBlob, useApp, useLoad } from "../lib/core";
import { Async, Confirm, Empty, FormModal, Modal, Tabs } from "../lib/ui";
import { useTip } from "../lib/charts";

/* One colour per bidder, the same on every chart of a competition. */
const HUES = ["#5b8cff", "#ff7ac3", "#2fd3a6", "#ffb547", "#a78bfa", "#38c6f4", "#ff8a65", "#9ccc65", "#f06292", "#7986cb"];
const hue = (i: number) => HUES[i % HUES.length];
const grade = (v: number | null | undefined) => (v == null ? "var(--ink-3)" : v >= 80 ? "var(--good)" : v >= 60 ? "#2f8fff" : v >= 40 ? "var(--warning)" : "var(--critical)");
const STEPS: [string, string, string][] = [["draft", "الكراسة", "Booklet"], ["criteria", "المعايير", "Criteria"], ["bids", "العروض", "Bids"], ["analysed", "التحليل", "Analysis"]];
const stepOf = (s: string) => Math.max(0, ["draft", "criteria", "bids", "analysed", "awarded"].indexOf(s));
const ST: Record<string, [string, string, string]> = { draft: ["بانتظار الكراسة", "Awaiting booklet", ""], criteria: ["بانتظار العروض", "Awaiting bids", "info"], bids: ["جاهزة للتحليل", "Ready to analyse", "warning"],
  analysed: ["تم التحليل", "Analysed", "good"], awarded: ["تمت الترسية", "Awarded", "good"] };

/* ------------------------------------------------------------------ the orbit */
/** Bids as bodies around a core that stands for 100%. The closer to the core, the higher the total.
    The dashed ring is the technical pass mark of the leader board's weakest qualified bid. */
function Orbit({ bids, pick, picked, size = 420, mini }: { bids: any[]; pick?: (id: number) => void; picked?: number | null; size?: number; mini?: boolean }) {
  const { T, num } = useApp();
  const tip = useTip();
  const done = bids.filter(b => b.total != null);
  const C = size / 2, R0 = size * 0.1, R1 = size * 0.46;
  const lo = Math.min(40, ...done.map(b => Math.floor(b.total / 10) * 10 - 10));
  const rOf = (v: number) => R0 + ((100 - v) / (100 - lo)) * (R1 - R0);
  const rings = [100, 80, 60, 40, 20].filter(v => v >= lo && v < 100);
  const stars = useMemo(() => Array.from({ length: mini ? 14 : 46 }, (_, i) => ({ x: (i * 97.3) % size, y: (i * 61.7 + (i % 5) * 23) % size, r: 0.5 + (i % 3) * 0.45, d: (i % 7) * 0.6 })), [size, mini]);
  return <div className={`orbit ${mini ? "mini" : ""}`}>
    <svg viewBox={`0 0 ${size} ${size}`} role="img" aria-label={T("مدار العروض: الأقرب إلى المركز أعلى درجة", "Bid orbit: closer to the core means a higher score")}>
      <defs>
        <radialGradient id="core" cx="50%" cy="50%" r="50%"><stop offset="0" stopColor="#fff" /><stop offset=".35" stopColor="#ffe9a8" /><stop offset="1" stopColor="#ffb547" stopOpacity="0" /></radialGradient>
        <filter id="glow" x="-80%" y="-80%" width="260%" height="260%"><feGaussianBlur stdDeviation="5" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
      </defs>
      {stars.map((s, i) => <circle key={i} className="star" cx={s.x} cy={s.y} r={s.r} style={{ animationDelay: `${s.d}s` }} />)}
      {rings.map(v => <g key={v}><circle className="ring-o" cx={C} cy={C} r={rOf(v)} />{!mini && <text className="ring-t" x={C} y={C - rOf(v) - 4} textAnchor="middle">{v}</text>}</g>)}
      <circle cx={C} cy={C} r={R0 * 1.7} fill="url(#core)" className="core" /><circle cx={C} cy={C} r={R0 * 0.42} fill="#fff7dc" />
      {!mini && <text x={C} y={C + 3.5} textAnchor="middle" className="core-t">100</text>}
      {done.length === 0 && !mini && <text x={C} y={C + R1 * 0.55} textAnchor="middle" className="ring-t">{T("لا عروض محللة بعد", "No analysed bids yet")}</text>}
      {done.map((b, i) => { const idx = bids.indexOf(b), a = -Math.PI / 2 + (i * 2 * Math.PI) / done.length + 0.35, r = rOf(b.total), x = C + r * Math.cos(a), y = C + r * Math.sin(a);
        const pr = mini ? 5.5 : b.rank === 1 ? 19 : 15, on = picked === b.id;
        return <g key={b.id} className={`planet ${on ? "on" : ""} ${b.qualified === false ? "out" : ""}`} tabIndex={pick ? 0 : -1} role={pick ? "button" : undefined}
          aria-label={`${b.bidder} ${num(b.total, 1)}%`} onClick={() => pick?.(b.id)} onKeyDown={e => (e.key === "Enter" || e.key === " ") && pick?.(b.id)}
          onMouseMove={e => tip.show(e, <><b>{b.bidder}</b><br />{T("الدرجة الإجمالية", "Total")}: {num(b.total, 1)}%{b.technical != null ? <><br />{T("الفني", "Technical")}: {num(b.technical, 1)}%</> : null}{b.qualified === false ? <><br />{T("دون حد النجاح الفني", "Below the technical pass mark")}</> : null}</>)} onMouseLeave={tip.hide}>
          {!mini && <line className="tether" x1={C} y1={C} x2={x} y2={y} stroke={hue(idx)} />}
          <circle cx={x} cy={y} r={pr + (on ? 6 : 0)} fill={hue(idx)} opacity={on ? 0.25 : 0} />
          <circle cx={x} cy={y} r={pr} fill={hue(idx)} filter={b.rank === 1 ? "url(#glow)" : undefined} className="body" />
          <circle cx={x - pr * 0.3} cy={y - pr * 0.32} r={pr * 0.34} fill="#fff" opacity=".28" />
          {!mini && <text x={x} y={y + 4.5} textAnchor="middle" className="planet-t">{b.rank}</text>}
        </g>; })}
    </svg>{tip.node}</div>;
}

/** Criteria web: each spoke is a criterion, each shape a bid. */
function Radar({ criteria, bids, show }: { criteria: any[]; bids: any[]; show: Set<number> }) {
  const n = criteria.length, S = 400, C = S / 2, R = 112;
  if (n < 3) return null;
  const at = (i: number, v: number) => { const a = -Math.PI / 2 + (i * 2 * Math.PI) / n; return [C + (R * v / 100) * Math.cos(a), C + (R * v / 100) * Math.sin(a)]; };
  return <div className="chart"><svg viewBox={`0 0 ${S} ${S}`} style={{ maxWidth: 420 }}>
    {[25, 50, 75, 100].map(v => <polygon key={v} className="grid-l" fill="none" points={criteria.map((_, i) => at(i, v).join(",")).join(" ")} />)}
    {criteria.map((c, i) => { const [x, y] = at(i, 100), [lx, ly] = at(i, 132); return <g key={c.id}><line className="grid-l" x1={C} y1={C} x2={x} y2={y} />
      <text x={lx} y={ly} textAnchor="middle" dominantBaseline="middle" style={{ fontSize: 10.5 }}>{c.name.length > 22 ? c.name.slice(0, 21) + "…" : c.name}</text></g>; })}
    {bids.map((b, bi) => !show.has(b.id) || b.total == null ? null : <polygon key={b.id} className="radar-shape" fill={hue(bi)} stroke={hue(bi)}
      points={criteria.map((c, i) => at(i, b.scores.find((s: any) => s.criterion_id === c.id)?.score ?? 0).join(",")).join(" ")} />)}
  </svg></div>;
}

/** Value map: what each bid costs against how well it scores technically. */
function ValueMap({ bids, pass, pick }: { bids: any[]; pass: number; pick: (id: number) => void }) {
  const { T, money, num } = useApp();
  const tip = useTip();
  const pts = bids.filter(b => b.price && b.technical != null);
  if (pts.length < 2) return <Empty>{T("تحتاج الخريطة إلى عرضين مسعَّرين على الأقل.", "The map needs at least two priced bids.")}</Empty>;
  const W = 520, H = 290, L = 46, B = 34, min = Math.min(...pts.map(b => b.price)), max = Math.max(...pts.map(b => b.price)), pad = (max - min || max) * 0.15;
  const x = (p: number) => L + ((p - (min - pad)) / (max - min + 2 * pad)) * (W - L - 16), y = (v: number) => 12 + ((100 - v) / 100) * (H - B - 12);
  return <div className="chart"><svg viewBox={`0 0 ${W} ${H}`}>
    <rect x={L} y={12} width={W - L - 16} height={y(pass) - 12} className="value-zone" />
    {[0, 25, 50, 75, 100].map(v => <g key={v}><line className="grid-l" x1={L} x2={W - 16} y1={y(v)} y2={y(v)} /><text x={L - 8} y={y(v) + 4} textAnchor="end">{v}</text></g>)}
    <line x1={L} x2={W - 16} y1={y(pass)} y2={y(pass)} stroke="var(--warning)" strokeDasharray="5 4" /><text x={W - 18} y={y(pass) - 5} textAnchor="end" style={{ fill: "var(--warning)" }}>{T("حد النجاح الفني", "Technical pass mark")} {pass}%</text>
    <text x={(W + L) / 2} y={H - 6} textAnchor="middle">{T("السعر ←  أقل  ·  أعلى", "Price: lower → higher")}</text>
    {pts.map(b => <g key={b.id} className="planet" tabIndex={0} role="button" onClick={() => pick(b.id)} onKeyDown={e => e.key === "Enter" && pick(b.id)}
      onMouseMove={e => tip.show(e, <><b>{b.bidder}</b><br />{money(b.price)}<br />{T("الفني", "Technical")}: {num(b.technical, 1)}%</>)} onMouseLeave={tip.hide}>
      <circle cx={x(b.price)} cy={y(b.technical)} r={b.rank === 1 ? 13 : 10} fill={hue(bids.indexOf(b))} className="body" /><text x={x(b.price)} y={y(b.technical) + 4} textAnchor="middle" className="planet-t">{b.rank}</text></g>)}
  </svg>{tip.node}</div>;
}

const Dial = ({ v, size = 64, label }: { v: number | null | undefined; size?: number; label?: string }) => { const r = size / 2 - 5, c = 2 * Math.PI * r, f = Math.max(0, Math.min(100, v ?? 0)) / 100;
  return <svg className="dial" width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`${label || ""} ${v ?? "—"}`}>
    <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--gauge-track)" strokeWidth="6" />
    <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={grade(v)} strokeWidth="6" strokeLinecap="round" strokeDasharray={`${c * f} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
    <text x={size / 2} y={size / 2 + 5} textAnchor="middle" style={{ fontSize: size * 0.27, fontWeight: 700, fill: "var(--ink)" }}>{v == null ? "—" : Math.round(v)}</text></svg>; };

function By({ v }: { v?: string }) {
  const { T } = useApp();
  const m: Record<string, [string, string, string]> = { llm: ["نموذج لغوي", "Language model", "info"], rules: ["تقدير آلي", "Automatic estimate", "warning"], engine: ["حساب", "Calculated", "good"], user: ["معدّل يدوياً", "Changed by evaluator", ""] };
  const x = m[v || ""]; return x ? <span className={`tag ${x[2]}`}>{T(x[0], x[1])}</span> : null;
}

/* ------------------------------------------------------------------ all competitions */
export default function Tenders() {
  const { T, num, money, date, fail, toast } = useApp();
  const go = useNavigate();
  const q = useLoad<any>("/tenders/overview");
  const [make, setMake] = useState(false);
  const fields: any[] = [{ key: "title", label: ["اسم المنافسة", "Competition title"], required: true }, { key: "reference", label: ["رقم المنافسة", "Reference"] }, { key: "entity", label: ["الجهة الطالبة", "Requesting entity"] },
    { key: "estimate", label: ["القيمة التقديرية", "Estimated value"], type: "number" }, { key: "closing_date", label: ["تاريخ الإقفال", "Closing date"], type: "date" }, { key: "pass_mark", label: ["حد النجاح الفني %", "Technical pass mark %"], type: "number" }];
  return <div className="page tenders">
    <div className="page-head"><div><h1>{T("تحليل العروض", "Bid analysis")}</h1><p>{T("كراسة المنافسة ومعاييرها، ثم العروض المقدمة، ثم تقييم كل عرض من 100٪ مع سبب كل درجة.", "The competition booklet and its criteria, then the bids received, then every bid scored out of 100% with the reason for each mark.")}</p></div>
      {q.data?.can_manage && <button className="btn create" onClick={() => setMake(true)}><Plus />{T("منافسة جديدة", "New competition")}</button>}</div>
    <Async q={q}>{d => { const t = d.totals; return <div className="stack">
      <div className="t-kpis">
        {[[T("المنافسات", "Competitions"), num(t.tenders), T(`${num(t.analysed)} محللة · ${num(t.open)} مفتوحة`, `${num(t.analysed)} analysed · ${num(t.open)} open`), "a"],
          [T("العروض المستلمة", "Bids received"), num(t.bids), T(`بمتوسط ${num(t.avg_bids, 1)} عرض لكل منافسة`, `${num(t.avg_bids, 1)} per competition on average`), "b"],
          [T("متوسط درجة المتصدر", "Average leading score"), t.avg_winning == null ? "—" : `${num(t.avg_winning, 1)}%`, t.avg_margin == null ? "" : T(`يتقدم على الثاني بـ ${num(t.avg_margin, 1)} نقطة`, `${num(t.avg_margin, 1)} points ahead of second place`), "c"],
          [T("قيمة العروض المتصدرة", "Value of leading bids"), money(t.value), t.avg_saving == null ? "" : T(`${num(t.avg_saving, 1)}٪ دون القيمة التقديرية`, `${num(t.avg_saving, 1)}% under the estimates`), "d"]]
          .map(([l, v, s, k]) => <div key={k as string} className={`t-kpi k-${k}`}><span>{l}</span><b>{v}</b><small>{s}</small></div>)}
      </div>
      {d.tenders.length === 0 ? <div className="panel"><Empty action={d.can_manage ? <button className="btn primary" onClick={() => setMake(true)}><Plus />{T("أنشئ أول منافسة", "Create the first competition")}</button> : undefined}>{T("لا منافسات بعد.", "No competitions yet.")}</Empty></div> :
        <div className="galaxy">{d.tenders.map((c: any) => { const lead = c.insights.leader; return <Link key={c.id} to={`/tenders/${c.id}`} className="system">
          <Orbit bids={c.bids} size={150} mini />
          <div className="system-b"><div className="row" style={{ justifyContent: "space-between", gap: 6 }}><bdi className="small muted">{c.reference || "—"}</bdi><span className={`tag ${ST[c.status]?.[2] || ""}`}>{T(ST[c.status]?.[0] || c.status, ST[c.status]?.[1] || c.status)}</span></div>
            <h3 dir="auto">{c.title}</h3><div className="small muted" dir="auto">{c.entity || ""}</div>
            <div className="system-f"><span><b>{num(c.bids.length)}</b> {T("عروض", "bids")}</span><span><b>{num(c.criteria)}</b> {T("معايير", "criteria")}</span>{c.closing_date && <span>{date(c.closing_date)}</span>}</div>
            {lead ? <div className="lead"><Crown size={14} /><span dir="auto" className="grow">{lead.bidder}</span><b>{num(lead.total, 1)}%</b></div> : <div className="lead idle">{T(STEPS[stepOf(c.status)][1], STEPS[stepOf(c.status)][2])} ←</div>}</div></Link>; })}</div>}
      <div className="grid g2">
        <section className="panel"><header><div><h2>{T("المتنافسون", "Bidders")}</h2><p>{T("عدد المشاركات، مرات التصدر، ومتوسط الدرجة الإجمالية.", "Participations, times in the lead and average total score.")}</p></div></header>
          <div className="tbl-wrap"><table className="tbl"><thead><tr><th>{T("المتنافس", "Bidder")}</th><th>{T("المشاركات", "Bids")}</th><th>{T("التصدر", "Leads")}</th><th style={{ width: "40%" }}>{T("متوسط الدرجة", "Average score")}</th></tr></thead>
            <tbody>{d.bidders.length === 0 ? <tr><td colSpan={4}><Empty>{T("لا عروض بعد.", "No bids yet.")}</Empty></td></tr> : d.bidders.map((b: any) => <tr key={b.bidder}><td className="strong" dir="auto">{b.bidder}</td><td className="num">{num(b.bids)}</td><td className="num">{b.wins ? <span className="row" style={{ gap: 4 }}><Crown size={13} color="#e0a500" />{num(b.wins)}</span> : "—"}</td>
              <td>{b.avg == null ? "—" : <div className="meter"><i style={{ width: `${b.avg}%`, background: grade(b.avg) }} /><b>{num(b.avg, 1)}%</b></div>}</td></tr>)}</tbody></table></div></section>
        <section className="panel"><header><div><h2>{T("أداء العروض حسب المعيار", "How bids perform by criterion")}</h2><p>{T("متوسط درجات كل العروض في كل معيار، مرتبة بوزن المعيار.", "Average score of all bids on each criterion, ordered by weight.")}</p></div></header>
          <div className="body stack" style={{ gap: 10 }}>{d.criteria.length === 0 ? <Empty>{T("تظهر بعد تحليل أول منافسة.", "Appears after the first analysis.")}</Empty> : d.criteria.map((c: any) => <div key={c.name} className="crit-row"><div className="row" style={{ justifyContent: "space-between" }}><span dir="auto">{c.name}</span><span className="small muted">{T("الوزن", "weight")} {num(c.weight)}%</span></div>
            <div className="meter"><i style={{ width: `${c.avg}%`, background: grade(c.avg) }} /><b>{num(c.avg, 1)}%</b></div></div>)}</div></section>
      </div></div>; }}</Async>
    {make && <FormModal title={T("منافسة جديدة", "New competition")} fields={fields} initial={{ pass_mark: 60 }} onClose={() => setMake(false)}
      onSave={v => api.post("/tenders", v).then(t => { toast(T("أُنشئت المنافسة. ارفع الكراسة الآن.", "Competition created. Upload the booklet now.")); go(`/tenders/${t.id}`); }).catch(e => { fail(e); throw e; })} />}
  </div>;
}

/* ------------------------------------------------------------------ one competition */
export function TenderDetail() {
  const { id } = useParams();
  const { T, num, money, date, fail, toast } = useApp();
  const go = useNavigate();
  const q = useLoad<any>(`/tenders/${id}`);
  const d = q.data;
  const [tab, setTab] = useState("board");
  const [sel, setSel] = useState<number | null>(null);
  const [busy, setBusy] = useState("");
  const [edit, setEdit] = useState(false);
  const [del, setDel] = useState(false);
  const rfp = useRef<HTMLInputElement>(null);
  const bidIn = useRef<HTMLInputElement>(null);
  useEffect(() => { if (d && (sel == null || !d.bids.some((b: any) => b.id === sel))) setSel(d.bids[0]?.id ?? null); }, [d]);  // eslint-disable-line
  const run = (key: string, p: Promise<any>, ok?: string | ((r: any) => string)) => { setBusy(key); return p.then(r => { q.setData(x => ({ ...x, ...r })); ok && toast(typeof ok === "string" ? ok : ok(r)); return r; }).catch(fail).finally(() => setBusy("")); };
  const upload = (path: string, file: File, extra: Record<string, string> = {}) => { const f = new FormData(); f.append("file", file); Object.entries(extra).forEach(([k, v]) => f.append(k, v)); return api.post(path, f); };
  const sendRfp = (f?: File) => f && run("rfp", upload(`/tenders/${id}/rfp`, f), r => r.read.by === "template" ? T("لم نجد معايير تقييم في الكراسة. وضعنا قالباً مبدئياً عدّله.", "No evaluation criteria were found in the booklet. A starting template was added for you to edit.")
    : T(`قُرئت الكراسة واستُخرج ${r.read.count} معايير.`, `Booklet read: ${r.read.count} criteria found.`)).then(() => setTab("criteria"));
  const sendBids = async (files: FileList | null) => { if (!files?.length) return; setBusy("bids");
    try { let last: any; for (const f of Array.from(files)) last = await upload(`/tenders/${id}/bids`, f); q.setData(x => ({ ...x, ...last })); toast(T(`أُضيف ${files.length} عرض.`, `${files.length} bid(s) added.`)); setTab("bids"); } catch (e) { fail(e); q.reload(); } finally { setBusy(""); if (bidIn.current) bidIn.current.value = ""; } };
  const analyse = () => run("analyse", api.post(`/tenders/${id}/analyse`), r => r.run.engine === "llm" ? T("حلّل النموذج اللغوي العروض وتحققت القواعد من الأدلة.", "The language model analysed the bids and the rules verified the evidence.")
    : T("حُللت العروض بالتقدير الآلي لتغطية الأدلة.", "Bids analysed with the automatic evidence-coverage estimate.")).then(r => r && setTab("board"));

  if (!d) return <div className="page"><Async q={q}>{() => null}</Async></div>;
  const M = d.can_manage, ins = d.insights, step = stepOf(d.status), bid = d.bids.find((b: any) => b.id === sel), cOf = (cid: number) => d.criteria.find((c: any) => c.id === cid);
  const tabs: [string, string][] = [["board", T("لوحة المنافسة", "Competition board")], ...(M ? [["criteria", T(`المعايير (${d.criteria.length})`, `Criteria (${d.criteria.length})`)], ["bids", T(`العروض (${d.bids.length})`, `Bids (${d.bids.length})`)], ["why", T("تفسير الدرجات", "Why these scores")]] as [string, string][] : [])];
  return <div className="page tenders">
    <div className="page-head"><div><Link to="/tenders" className="small row" style={{ gap: 4 }}><ArrowLeft size={14} className="flip" />{T("كل المنافسات", "All competitions")}</Link>
      <h1 dir="auto">{d.title}</h1><p><bdi>{d.reference || ""}</bdi>{d.entity ? ` · ${d.entity}` : ""}{d.closing_date ? ` · ${T("الإقفال", "closes")} ${date(d.closing_date)}` : ""}{d.estimate ? ` · ${T("القيمة التقديرية", "estimate")} ${money(d.estimate)}` : ""}</p></div>
      {M && <div className="row"><button className="btn sm" onClick={() => setEdit(true)}><Pencil />{T("تعديل", "Edit")}</button><button className="btn sm danger" onClick={() => setDel(true)}><Trash2 /></button></div>}</div>
    <input ref={rfp} type="file" hidden accept=".pdf,.docx,.doc,.txt,.md,.xlsx" onChange={e => { sendRfp(e.target.files?.[0]); e.target.value = ""; }} />
    <input ref={bidIn} type="file" hidden multiple accept=".pdf,.docx,.doc,.txt,.md,.xlsx,.pptx" onChange={e => sendBids(e.target.files)} />

    <div className="flight">{STEPS.map(([k, a, e], i) => <div key={k} className={`leg ${i < step ? "done" : i === step ? "now" : ""}`}><i>{i < step ? <Check size={13} /> : i + 1}</i><span>{T(a, e)}</span></div>)}
      {M && <div className="flight-act">
        {step === 0 && <button className="btn primary" disabled={!!busy} onClick={() => rfp.current?.click()}>{busy === "rfp" ? <i className="spin" /> : <Upload />}{T("ارفع كراسة المنافسة", "Upload the booklet")}</button>}
        {step === 1 && <button className="btn primary" disabled={!!busy} onClick={() => bidIn.current?.click()}>{busy === "bids" ? <i className="spin" /> : <Upload />}{T("أضف العروض", "Add bids")}</button>}
        {step >= 2 && <button className="btn primary" disabled={!!busy || !d.bids.length || !d.criteria.length} onClick={analyse}>{busy === "analyse" ? <i className="spin" /> : step === 2 ? <Play /> : <Sparkles />}{step === 2 ? T("حلّل العروض", "Analyse the bids") : T("أعد التحليل", "Analyse again")}</button>}</div>}</div>

    {d.engine === "rules" && <div className="note warning">{M ? T("هذه الدرجات تقدير آلي لتغطية الأدلة في كل عرض (ما يطلبه المعيار، اكتمال المعالجة، والتحديد بالأرقام)، وليست حكماً على جودة العرض. للتحليل بالفهم والاستدلال اربط نموذجاً لغوياً من الإدارة ثم أعد التحليل. الدرجة المالية حسابية في الحالتين.",
      "These scores are an automatic estimate of the evidence each bid gives (what the criterion asks, completeness, concreteness) - not a judgement of quality. For analysis with understanding and reasoning, connect a language model in Administration and analyse again. The price score is arithmetic either way.")
      : T("الدرجات الفنية تقدير آلي لتغطية الأدلة، لا حكم خبير.", "Technical scores are an automatic evidence estimate, not an expert judgement.")}</div>}
    {M && d.note && <div className="note warning">{T("تعذر استخدام النموذج اللغوي في جزء من التحليل: ", "The language model could not be used for part of the analysis: ")}<bdi>{d.note}</bdi></div>}
    <Tabs tabs={tabs} value={tab} onChange={setTab} />

    {tab === "board" && (ins.analysed === 0 ? <div className="panel"><Empty>{step === 0 ? T("ارفع كراسة المنافسة ليستخرج النظام معايير التقييم.", "Upload the booklet so the system can read the evaluation criteria.") : step === 1 ? T("المعايير جاهزة. أضف العروض المقدمة.", "Criteria are ready. Add the bids received.") : T("العروض جاهزة. اضغط «حلّل العروض».", "Bids are ready. Press “Analyse the bids”.")}</Empty></div> :
      <div className="stack">
        <div className="arena">
          <div className="arena-stage"><Orbit bids={d.bids} pick={setSel} picked={sel} />
            <p className="arena-hint">{T("كل جرم عرض. الأقرب إلى المركز أعلى درجة. الباهت دون حد النجاح الفني.", "Each body is a bid. Closer to the core means a higher score. Faded bodies are below the technical pass mark.")}</p></div>
          <div className="arena-side">
            <div className="podium">{d.bids.filter((b: any) => b.total != null).map((b: any) => <button key={b.id} className={`pod ${sel === b.id ? "on" : ""} ${b.qualified === false ? "out" : ""}`} onClick={() => setSel(b.id)}>
              <i style={{ background: hue(d.bids.indexOf(b)) }}>{b.rank}</i><span className="grow" dir="auto">{b.bidder}{b.rank === 1 && <Crown size={13} />}</span>
              <span className="dna" aria-hidden="true">{b.scores.map((s: any) => <u key={s.id} style={{ width: `${s.weighted}%`, background: cOf(s.criterion_id)?.kind === "financial" ? "#ffd27a" : hue(d.bids.indexOf(b)), opacity: 0.45 + 0.55 * (s.score / 100) }} title={`${cOf(s.criterion_id)?.name}: ${s.weighted}`} />)}</span>
              <b>{num(b.total, 1)}%</b></button>)}</div>
            <div className="facts">
              {ins.margin != null && <div><span>{T("فارق المتصدر عن الثاني", "Lead over second place")}</span><b>{num(ins.margin, 2)} {T("نقطة", "pts")}</b></div>}
              <div><span>{T("المتأهلون فنياً", "Technically qualified")}</span><b>{num(ins.qualified)} / {num(ins.analysed)}</b></div>
              {ins.decisive && <div><span>{T("المعيار الحاسم للمتصدر", "What decided the lead")}</span><b dir="auto">{ins.decisive.criterion}</b></div>}
              {ins.closest && <div><span>{T("أين يتفوق الثاني", "Where second place is stronger")}</span><b dir="auto">{ins.closest.criterion}</b></div>}
              {ins.saving != null && <div><span>{T("سعر المتصدر مقابل التقديري", "Leader's price vs estimate")}</span><b className={ins.saving >= 0 ? "good" : "critical"}>{ins.saving >= 0 ? "−" : "+"}{num(Math.abs(ins.saving), 1)}%</b></div>}
            </div></div></div>

        <section className="panel"><header><div><h2>{T("منشور المعايير", "Criteria prism")}</h2><p>{T("درجة كل عرض في كل معيار من 100. اضغط خلية لقراءة سبب الدرجة.", "Each bid's score on each criterion out of 100. Press a cell to read why.")}</p></div></header>
          <div className="tbl-wrap"><table className="tbl prism"><thead><tr><th>{T("المعيار", "Criterion")}</th><th className="num">{T("الوزن", "Weight")}</th>{d.bids.filter((b: any) => b.total != null).map((b: any) => <th key={b.id}><span className="row" style={{ gap: 5, flexWrap: "nowrap" }}><i className="dot" style={{ background: hue(d.bids.indexOf(b)) }} /><span dir="auto">{b.bidder}</span></span></th>)}</tr></thead>
            <tbody>{d.criteria.map((c: any) => <tr key={c.id}><td className="strong" dir="auto">{c.name}{c.kind === "financial" && <span className="tag" style={{ marginInlineStart: 6 }}>{T("مالي", "Price")}</span>}</td><td className="num">{num(c.weight)}%</td>
              {d.bids.filter((b: any) => b.total != null).map((b: any) => { const s = b.scores.find((x: any) => x.criterion_id === c.id); return <td key={b.id}><button className="cell" disabled={!M} style={{ ["--v" as any]: (s?.score ?? 0) / 100, ["--h" as any]: grade(s?.score) }} onClick={() => { setSel(b.id); setTab("why"); }}>{s ? num(s.score, 0) : "—"}</button></td>; })}</tr>)}
              <tr className="sum"><td>{T("الدرجة الإجمالية الموزونة", "Weighted total")}</td><td className="num">100%</td>{d.bids.filter((b: any) => b.total != null).map((b: any) => <td key={b.id}><b style={{ color: grade(b.total) }}>{num(b.total, 1)}%</b></td>)}</tr></tbody></table></div></section>

        <div className="grid g2">
          <section className="panel"><header><div><h2>{T("شبكة المعايير", "Criteria web")}</h2><p>{T("شكل كل عرض عبر المعايير. اختر العروض المعروضة.", "The shape of each bid across the criteria. Choose which bids to show.")}</p></div></header>
            <div className="body"><RadarBox d={d} /></div></section>
          <section className="panel"><header><div><h2>{T("خريطة القيمة", "Value map")}</h2><p>{T("السعر مقابل الدرجة الفنية: الأعلى واليسار أفضل قيمة.", "Price against technical score: higher and further left is better value.")}</p></div></header>
            <div className="body"><ValueMap bids={d.bids} pass={d.pass_mark ?? 60} pick={setSel} /></div></section>
        </div>
      </div>)}

    {tab === "criteria" && M && <Criteria d={d} busy={busy} onUpload={() => rfp.current?.click()} save={c => run("crit", api.put(`/tenders/${id}/criteria`, { criteria: c }), T("حُفظت المعايير.", "Criteria saved."))} />}
    {tab === "bids" && M && <Bids d={d} busy={busy} add={() => bidIn.current?.click()} analyse={analyse} run={run} />}
    {tab === "why" && M && (!bid || bid.total == null ? <div className="panel"><Empty>{T("حلّل العروض أولاً.", "Analyse the bids first.")}</Empty></div> : <Why d={d} bid={bid} sel={sel} setSel={setSel} run={run} />)}

    {edit && <FormModal title={T("بيانات المنافسة", "Competition details")} initial={d} onClose={() => setEdit(false)} fields={[{ key: "title", label: ["اسم المنافسة", "Competition title"], required: true }, { key: "reference", label: ["رقم المنافسة", "Reference"] }, { key: "entity", label: ["الجهة الطالبة", "Requesting entity"] },
      { key: "estimate", label: ["القيمة التقديرية", "Estimated value"], type: "number" }, { key: "closing_date", label: ["تاريخ الإقفال", "Closing date"], type: "date" }, { key: "pass_mark", label: ["حد النجاح الفني %", "Technical pass mark %"], type: "number" }] as any}
      onSave={v => api.patch(`/tenders/${id}`, { title: v.title, reference: v.reference, entity: v.entity, estimate: v.estimate, closing_date: v.closing_date, pass_mark: v.pass_mark }).then(r => q.setData(x => ({ ...x, ...r }))).catch(e => { fail(e); throw e; })} />}
    {del && <Confirm title={T("حذف المنافسة", "Delete the competition")} text={T("ستُحذف المنافسة ومعاييرها وعروضها وتحليلها نهائياً.", "The competition, its criteria, bids and analysis will be permanently deleted.")} onClose={() => setDel(false)} onYes={() => api.del(`/tenders/${id}`).then(() => go("/tenders")).catch(fail)} />}
  </div>;
}

function RadarBox({ d }: { d: any }) {
  const { T } = useApp();
  const done = d.bids.filter((b: any) => b.total != null);
  const [show, setShow] = useState<Set<number>>(() => new Set(done.slice(0, 3).map((b: any) => b.id)));
  if (d.criteria.length < 3) return <Empty>{T("تحتاج الشبكة إلى ثلاثة معايير على الأقل.", "The web needs at least three criteria.")}</Empty>;
  return <><Radar criteria={d.criteria} bids={d.bids} show={show} />
    <div className="row" style={{ justifyContent: "center", gap: 6 }}>{done.map((b: any) => <button key={b.id} className={`chip ${show.has(b.id) ? "on" : ""}`} aria-pressed={show.has(b.id)} onClick={() => { const n = new Set(show); n.has(b.id) ? n.delete(b.id) : n.add(b.id); setShow(n); }}>
      <i className="dot" style={{ background: hue(d.bids.indexOf(b)) }} /><span dir="auto">{b.bidder}</span></button>)}</div></>;
}

function Criteria({ d, save, busy, onUpload }: { d: any; save: (c: any[]) => any; busy: string; onUpload: () => void }) {
  const { T, num } = useApp();
  const [rows, setRows] = useState<any[]>(d.criteria);
  useEffect(() => setRows(d.criteria), [d.criteria]);
  const sum = rows.reduce((a, r) => a + (+r.weight || 0), 0), set = (i: number, k: string, v: any) => setRows(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  const how: Record<string, [string, string]> = { llm: ["استخرجها النموذج اللغوي من الكراسة وتحققت القواعد من موضع كل معيار.", "Read from the booklet by the language model; the rules checked where each one is stated."], rules: ["استُخرجت من جدول أو قائمة معايير التقييم في الكراسة.", "Read from the evaluation table or list in the booklet."],
    template: ["لم ترد معايير تقييم في الكراسة، فهذا قالب مبدئي. عدّله ليطابق المنافسة قبل التحليل.", "The booklet states no evaluation criteria, so this is a starting template. Edit it to fit the competition before analysing."], user: ["عُدّلت يدوياً.", "Edited by hand."] };
  return <section className="panel"><header><div><h2>{T("معايير تقييم المنافسة", "Evaluation criteria")}</h2><p>{d.rfp_filename ? <>{T("الكراسة:", "Booklet:")} <bdi>{d.rfp_filename}</bdi> · </> : null}{d.criteria_by ? T(...how[d.criteria_by]) : T("ارفع الكراسة ليقرأ النظام المعايير، أو أضفها يدوياً.", "Upload the booklet so the system reads the criteria, or add them by hand.")}</p></div>
    <button className="btn sm" disabled={!!busy} onClick={onUpload}>{busy === "rfp" ? <i className="spin" /> : <Upload />}{d.rfp_filename ? T("استبدل الكراسة", "Replace the booklet") : T("ارفع الكراسة", "Upload the booklet")}</button></header>
    <div className="tbl-wrap"><table className="tbl"><thead><tr><th style={{ width: "26%" }}>{T("المعيار", "Criterion")}</th><th>{T("ما الذي يُقيَّم", "What is assessed")}</th><th style={{ width: 110 }}>{T("الوزن %", "Weight %")}</th><th style={{ width: 130 }}>{T("النوع", "Type")}</th><th style={{ width: 44 }} /></tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}><td><input className="input" dir="auto" value={r.name} onChange={e => set(i, "name", e.target.value)} aria-label={T("المعيار", "Criterion")} />{r.source?.page ? <span className="small muted">{T("ص", "p.")}{r.source.page}{r.source.section ? ` · ${r.source.section}` : ""}</span> : null}</td>
        <td><textarea className="input" dir="auto" rows={2} value={r.description || ""} onChange={e => set(i, "description", e.target.value)} aria-label={T("الوصف", "Description")} /></td>
        <td><input className="input num" type="number" min={0} max={100} value={r.weight} onChange={e => set(i, "weight", e.target.value)} aria-label={T("الوزن", "Weight")} /></td>
        <td><select className="input" value={r.kind} onChange={e => set(i, "kind", e.target.value)} aria-label={T("النوع", "Type")}><option value="technical">{T("فني", "Technical")}</option><option value="financial">{T("مالي (السعر)", "Price")}</option></select></td>
        <td><button className="btn ghost icon" onClick={() => setRows(rows.filter((_, j) => j !== i))} aria-label={T("احذف", "Remove")}><Trash2 /></button></td></tr>)}</tbody></table></div>
    <div className="body row" style={{ justifyContent: "space-between" }}><button className="btn sm" onClick={() => setRows([...rows, { name: "", description: "", weight: 10, kind: "technical" }])}><Plus />{T("أضف معياراً", "Add a criterion")}</button>
      <div className="row"><span className={`tag ${Math.abs(sum - 100) < 0.01 ? "good" : "warning"}`}>{T("مجموع الأوزان", "Weights total")} {num(sum, 1)}%</span>
        {Math.abs(sum - 100) >= 0.01 && <span className="small muted">{T("سيُعاد توزيعها لتساوي 100٪ عند الحفظ.", "They will be rescaled to 100% on save.")}</span>}
        <button className="btn primary" disabled={!!busy || rows.every(r => !r.name?.trim())} onClick={() => save(rows)}>{busy === "crit" ? <i className="spin" /> : <Check />}{T("احفظ المعايير", "Save criteria")}</button></div></div>
    {d.bids.some((b: any) => b.total != null) && <div className="body small muted" style={{ paddingBlockStart: 0 }}>{T("حفظ المعايير يمسح الدرجات الحالية، ويلزم بعده إعادة التحليل.", "Saving the criteria clears the current scores; analyse again afterwards.")}</div>}</section>;
}

function Bids({ d, add, analyse, busy, run }: { d: any; add: () => void; analyse: () => void; busy: string; run: (k: string, p: Promise<any>, ok?: string) => any }) {
  const { T, num, money, fail } = useApp();
  const [edit, setEdit] = useState<any>(null);
  const [del, setDel] = useState<any>(null);
  return <section className="panel"><header><div><h2>{T("العروض المقدمة", "Bids received")}</h2><p>{T("ارفع ملف كل عرض (يمكن اختيار عدة ملفات معاً). يُقرأ اسم المتنافس والسعر من الملف إن وُجدا، ويمكنك تصحيحهما.", "Upload each bid's file (several at once is fine). The bidder's name and price are read from the file when stated; you can correct them.")}</p></div>
    <div className="row"><button className="btn" disabled={!!busy} onClick={add}>{busy === "bids" ? <i className="spin" /> : <Upload />}{T("أضف عروضاً", "Add bids")}</button>
      <button className="btn primary" disabled={!!busy || !d.bids.length || !d.criteria.length} onClick={analyse}>{busy === "analyse" ? <i className="spin" /> : <Play />}{T("حلّل العروض", "Analyse the bids")}</button></div></header>
    <div className="tbl-wrap"><table className="tbl"><thead><tr><th>{T("المتنافس", "Bidder")}</th><th>{T("الملف", "File")}</th><th className="num">{T("السعر", "Price")}</th><th className="num">{T("الفني", "Technical")}</th><th className="num">{T("الإجمالي", "Total")}</th><th>{T("الترتيب", "Rank")}</th><th /></tr></thead>
      <tbody>{d.bids.length === 0 ? <tr><td colSpan={7}><Empty action={<button className="btn primary" onClick={add}><Upload />{T("أضف العروض", "Add bids")}</button>}>{T("لم يُرفع أي عرض بعد.", "No bid uploaded yet.")}</Empty></td></tr> : d.bids.map((b: any, i: number) => <tr key={b.id}>
        <td className="strong"><span className="row" style={{ gap: 6, flexWrap: "nowrap" }}><i className="dot" style={{ background: hue(i) }} /><span dir="auto">{b.bidder}</span></span></td>
        <td><button className="btn ghost sm" onClick={() => api.blob(`/tenders/bids/${b.id}/file`).then(x => saveBlob(x, b.filename)).catch(fail)} title={T("تنزيل", "Download")}><FileText /><bdi>{b.filename}</bdi><Download size={13} /></button><div className="small muted">{num(b.pages)} {T("صفحة", "pages")} · {num(b.passages)} {T("مقطعاً", "passages")}</div></td>
        <td className="num">{b.price ? money(b.price) : <span className="tag warning">{T("غير محدد", "Not set")}</span>}{b.price_source === "document" && <div className="small muted">{T("من الملف", "from the file")}</div>}</td>
        <td className="num">{b.technical == null ? "—" : `${num(b.technical, 1)}%`}</td><td className="num strong">{b.total == null ? "—" : `${num(b.total, 1)}%`}</td>
        <td>{b.rank ? <span className="row" style={{ gap: 4 }}>{b.rank === 1 && <Crown size={13} color="#e0a500" />}{num(b.rank)}{b.qualified === false && <span className="tag critical">{T("غير متأهل فنياً", "Not qualified")}</span>}</span> : "—"}</td>
        <td><span className="row" style={{ gap: 2, flexWrap: "nowrap" }}><button className="btn ghost icon" onClick={() => setEdit(b)} aria-label={T("تعديل", "Edit")}><Pencil /></button><button className="btn ghost icon" onClick={() => setDel(b)} aria-label={T("حذف", "Delete")}><Trash2 /></button></span></td></tr>)}</tbody></table></div>
    {edit && <FormModal title={T("بيانات العرض", "Bid details")} initial={edit} onClose={() => setEdit(null)} fields={[{ key: "bidder", label: ["اسم المتنافس", "Bidder"], required: true }, { key: "price", label: ["السعر الإجمالي", "Total price"], type: "number" }] as any}
      onSave={v => run("bid", api.patch(`/tenders/bids/${edit.id}`, { bidder: v.bidder, price: v.price }))} />}
    {del && <Confirm title={T("حذف العرض", "Delete the bid")} text={<bdi>{del.bidder}</bdi>} onClose={() => setDel(null)} onYes={() => run("bid", api.del(`/tenders/bids/${del.id}`))} />}</section>;
}

function Why({ d, bid, sel, setSel, run }: { d: any; bid: any; sel: number | null; setSel: (n: number) => void; run: (k: string, p: Promise<any>, ok?: string) => any }) {
  const { T, num, money } = useApp();
  const [ov, setOv] = useState<any>(null);
  const [v, setV] = useState({ score: "", note: "" });
  const i = d.bids.indexOf(bid);
  const list = (title: string, items: string[], cls: string): ReactNode => items?.length ? <div className={`pts ${cls}`}><b>{title}</b><ul>{items.map((x, k) => <li key={k} dir="auto">{x}</li>)}</ul></div> : null;
  return <div className="stack">
    <div className="row" style={{ gap: 6 }}>{d.bids.filter((b: any) => b.total != null).map((b: any) => <button key={b.id} className={`chip ${sel === b.id ? "on" : ""}`} onClick={() => setSel(b.id)}><i className="dot" style={{ background: hue(d.bids.indexOf(b)) }} /><span dir="auto">{b.bidder}</span><b>{num(b.total, 1)}%</b></button>)}</div>
    <section className="capsule" style={{ ["--h" as any]: hue(i) }}>
      <Dial v={bid.total} size={104} label={T("الدرجة الإجمالية", "Total")} />
      <div className="grow"><div className="row" style={{ gap: 8 }}><h2 dir="auto">{bid.bidder}</h2>{bid.rank === 1 && <span className="tag good"><Crown size={12} /> {T("المتصدر", "Leading")}</span>}{bid.qualified === false && <span className="tag critical">{T(`دون حد النجاح الفني ${d.pass_mark}%`, `Below the ${d.pass_mark}% technical pass mark`)}</span>}<By v={bid.by} /></div>
        <div className="capsule-f"><span>{T("الترتيب", "Rank")} <b>{num(bid.rank)} / {num(d.insights.analysed)}</b></span><span>{T("الدرجة الفنية", "Technical")} <b>{bid.technical == null ? "—" : `${num(bid.technical, 1)}%`}</b></span><span>{T("السعر", "Price")} <b>{bid.price ? money(bid.price) : "—"}</b></span></div>
        {bid.summary && <p dir="auto" style={{ marginBlockStart: 8 }}>{bid.summary}</p>}
        <div className="grid g2" style={{ marginBlockStart: 8 }}>{list(T("أبرز نقاط القوة", "Main strengths"), bid.strengths, "good")}{list(T("أبرز نقاط الضعف", "Main weaknesses"), bid.weaknesses, "warn")}</div></div></section>
    {bid.scores.map((s: any) => { const c = d.criteria.find((x: any) => x.id === s.criterion_id); if (!c) return null; return <section key={s.id} className="why">
      <div className="why-s"><Dial v={s.score} label={c.name} /><span className="small muted">{T("من 100", "of 100")}</span></div>
      <div className="grow stack" style={{ gap: 8 }}>
        <div className="row" style={{ justifyContent: "space-between" }}><div className="row" style={{ gap: 8 }}><h3 dir="auto">{c.name}</h3><By v={s.by} /></div>
          <div className="row" style={{ gap: 10 }}><span className="small muted">{T("الوزن", "Weight")} {num(c.weight)}% → <b style={{ color: "var(--ink)" }}>{num(s.weighted, 2)}</b> {T("نقطة من الإجمالي", "points of the total")}</span>
            <button className="btn ghost sm" onClick={() => { setOv(s); setV({ score: String(s.score), note: "" }); }}><Pencil />{T("عدّل الدرجة", "Change score")}</button></div></div>
        {c.description && <div className="small muted" dir="auto">{T("المطلوب:", "Asked for:")} {c.description}</div>}
        <p dir="auto">{s.rationale}</p>
        {s.by === "user" && <div className="note info">{T("عدّلها المقيّم من", "Changed by the evaluator from")} {num(s.model_score, 1)} {T("إلى", "to")} {num(s.score, 1)}: <span dir="auto">{s.note}</span></div>}
        {s.by !== "user" && s.note && <div className="note warning"><bdi>{s.note}</bdi></div>}
        <div className="grid g2">{list(T("ما رفع الدرجة", "What earned marks"), s.strengths, "good")}{list(s.by === "rules" ? T("لم يرد في العرض بلفظه", "Not found in the bid as worded") : T("ما أنقص الدرجة", "What cost marks"), s.gaps, "warn")}</div>
        {s.evidence?.length > 0 && <div className="quotes">{s.evidence.map((e: any, k: number) => <blockquote key={k}><Quote size={13} /><span dir="auto">{e.quote}</span><cite>{T("ص", "p.")}{e.page}{e.section ? ` · ${e.section}` : ""}</cite></blockquote>)}</div>}
      </div></section>; })}
    {ov && <Modal title={T("تعديل الدرجة", "Change the score")} onClose={() => setOv(null)} footer={<><button className="btn" onClick={() => setOv(null)}>{T("إلغاء", "Cancel")}</button>
      <button className="btn primary" disabled={!v.note.trim() || v.score === ""} onClick={() => run("ov", api.patch(`/tenders/scores/${ov.id}`, { score: +v.score, note: v.note }), T("عُدّلت الدرجة وأعيد حساب الترتيب.", "Score changed and ranking recalculated.")).then(() => setOv(null))}>{T("احفظ", "Save")}</button></>}>
      <div className="stack"><label className="field"><span>{T("الدرجة من 100", "Score out of 100")}</span><input className="input" type="number" min={0} max={100} value={v.score} onChange={e => setV({ ...v, score: e.target.value })} /></label>
        <label className="field"><span>{T("سبب التعديل (يُحفظ في سجل التدقيق)", "Reason (kept in the audit trail)")}</span><textarea className="input" rows={3} dir="auto" value={v.note} onChange={e => setV({ ...v, note: e.target.value })} /></label></div></Modal>}
  </div>;
}
