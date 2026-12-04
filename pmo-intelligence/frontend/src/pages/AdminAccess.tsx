import { useEffect, useState } from "react";
import { CheckCircle2, KeyRound, ListRestart, PlugZap, RefreshCw, RotateCcw, ShieldCheck, XCircle } from "lucide-react";
import { api, useApp, useLoad } from "../lib/core";
import { Async, Confirm, L2 } from "../lib/ui";

export const MODULE_NAMES: Record<string, L2> = {
  dashboard: ["لوحة القيادة التنفيذية", "Executive Dashboard"], tenders: ["تحليل العروض", "Bid Analysis"], strategy: ["المواءمة الاستراتيجية", "Strategic Alignment"], portfolios: ["إدارة المحافظ", "Portfolio Management"],
  programs: ["إدارة البرامج", "Program Management"], projects: ["إدارة المشاريع", "Project Management"], initiation: ["إنشاء المشروع من الميثاق", "Project Initiation"],
  planning: ["تخطيط المشروع", "Project Planning"], scheduling: ["الجدولة الزمنية", "Project Scheduling"], risks: ["إدارة المخاطر", "Risk Management"],
  financial: ["الإدارة المالية", "Financial Management"], resources: ["إدارة الموارد", "Resource Management"], documents: ["وثائق المشروع", "Project Documents"],
  knowledge: ["معرفة المشروع والمحادثة", "Project Knowledge & AI Chat"], governance: ["حوكمة المكتب", "PMO Governance"], automation: ["سير العمل والأتمتة", "Workflow & Automation"],
  reports: ["التقارير والتحليلات", "Reports & Analytics"], copilot: ["المساعد الذكي", "AI PMO Copilot"], lessons: ["الدروس المستفادة", "Lessons Learned"],
  admin: ["الإدارة والإعدادات (تتضمن أمان الحساب)", "Administration & Settings (includes account security)"],
};
const MODULE_GROUPS: [L2, string[]][] = [[["الصورة العامة", "Overview"], ["dashboard", "tenders", "strategy", "portfolios", "programs", "projects"]],
  [["دورة المشروع", "Project lifecycle"], ["initiation", "planning", "scheduling", "risks", "financial", "resources", "documents", "knowledge"]],
  [["مكتب إدارة المشاريع", "The PMO"], ["governance", "automation", "reports", "copilot", "lessons", "admin"]]];
// capability -> label, grouped the way an administrator thinks about them
const PERM_GROUPS: [L2, [string, L2][]][] = [
  [["الاطلاع", "Viewing"], [["project.read", ["عرض المشاريع ضمن النطاق", "View projects in scope"]], ["portfolio.read", ["عرض المحافظ والبرامج والاستراتيجية", "View portfolios, programmes and strategy"]],
    ["finance.read", ["عرض الميزانيات والتكاليف", "View budgets and costs"]], ["docs.read", ["قراءة وثائق المشروع", "Read project documents"]], ["audit.read", ["قراءة سجل التدقيق", "Read the audit trail"]],
    ["tender.read", ["عرض مؤشرات تحليل العروض", "View bid-analysis indicators"]]]],
  [["إدارة المشروع", "Managing projects"], [["project.write", ["إنشاء المشاريع وتعديل بياناتها", "Create and edit projects"]], ["schedule.write", ["تعديل الأنشطة والجدول وخط الأساس", "Edit activities, schedule and baseline"]],
    ["risk.write", ["تعديل المخاطر وخطط المعالجة", "Edit risks and responses"]], ["finance.write", ["تعديل الميزانيات والمصروفات", "Edit budgets and costs"]], ["resource.write", ["إدارة الموارد والتخصيص", "Manage resources and assignments"]],
    ["docs.write", ["رفع الوثائق وإدارتها", "Upload and manage documents"]], ["benefit.write", ["إدارة المنافع والدروس", "Manage benefits and lessons"]], ["portfolio.write", ["إدارة المحافظ والبرامج", "Manage portfolios and programmes"]]]],
  [["الذكاء الاصطناعي", "AI"], [["initiation.use", ["إنشاء مشروع من ميثاق بالذكاء الاصطناعي", "Create a project from a charter with AI"]], ["chat.use", ["المحادثة مع وثائق المشروع", "Chat with project documents"]], ["copilot.use", ["استخدام المساعد الذكي", "Use the PMO Copilot"]]]],
  [["الحوكمة والتقارير", "Governance and reporting"], [["approve", ["اتخاذ قرارات الاعتماد", "Decide approvals"]], ["governance.write", ["إدارة السياسات ومسارات الاعتماد", "Manage policies and workflows"]],
    ["automation.write", ["إدارة قواعد الأتمتة والإنذار", "Manage automation and alert rules"]], ["report.read", ["إنشاء التقارير وتصديرها", "Build and export reports"]]]],
  [["المنافسات", "Competitions"], [["tender.manage", ["إدارة المنافسات والعروض وتقييمها", "Manage competitions, bids and their evaluation"]]]],
  [["إدارة النظام", "System administration"], [["admin.users", ["إدارة المستخدمين وأنواع الحسابات", "Manage users and account types"]], ["admin.settings", ["تغيير إعدادات المنصة وربط النماذج", "Change platform settings and model connection"]]]],
];
const CLEARANCE: L2[] = [["عام فقط", "Public only"], ["عام وداخلي", "Public and internal"], ["حتى السري", "Up to confidential"], ["حتى المقيّد", "Up to restricted"]];

/* ---------------- account types: what each one sees and may do ---------------- */
export function Accounts() {
  const { T, N, fail, toast, reloadMeta } = useApp();
  const q = useLoad<any>("/admin/roles");
  const [key, setKey] = useState("pmo_director");
  const [reset, setReset] = useState(false);
  const save = (r: any, body: any, msg?: string) => {
    // show the change at once; the server's answer then confirms it (or the reload puts the old value back)
    if (!body.reset) q.setData((d: any) => ({ ...d, roles: d.roles.map((x: any) => (x.id === r.id ? { ...x, ...body } : x)) }));
    return api.patch(`/admin/roles/${r.id}`, body).then(() => { toast(msg || T("حُفظ التغيير ويسري فوراً", "Saved; effective immediately")); q.reload(); reloadMeta(); }).catch(e => { fail(e); q.reload(); });
  };
  return <Async q={q}>{d => { const r = d.roles.find((x: any) => x.key === key) || d.roles[0], locked = r.key === "super_admin";
    const tgl = (list: string[], k: string, on: boolean) => (on ? [...list, k] : list.filter(x => x !== k));
    return <div className="stack">
      <div className="acct-types" role="tablist" aria-label={T("نوع الحساب", "Account type")}>{d.roles.map((x: any) => <button key={x.key} role="tab" aria-selected={x.key === r.key} className={x.key === r.key ? "on" : ""} onClick={() => setKey(x.key)}>
        <b>{N(x)}</b><span>{x.users} {T("مستخدم", "user(s)")} · {x.modules.length} {T("شاشة", "screens")} · {x.permissions.length} {T("صلاحية", "permissions")}</span></button>)}</div>
      {locked ? <div className="note"><ShieldCheck /><div>{T("حساب مدير النظام يملك كل الشاشات والصلاحيات دائماً ولا يمكن تقييده، حتى لا يُقفل النظام على نفسه. اختر نوع حساب آخر لتحديد ما يظهر له.", "The system administrator always has every screen and permission and cannot be restricted, so the platform can never lock itself out. Choose another account type to set what it sees.")}</div></div> : null}
      <div className="grid g2" style={{ alignItems: "start" }}>
        <section className="panel"><header><div><h2>{T("الشاشات الظاهرة", "Visible screens")}</h2><p>{T("الشاشة المخفية تختفي من القائمة وتُغلق خدماتها على الخادم أيضاً.", "A hidden screen leaves the menu and its services are closed on the server too.")}</p></div>
          <span className="tag info">{r.modules.length} / {d.modules.length}</span></header>
          <div className="body stack">{MODULE_GROUPS.map(([g, keys]) => <div key={g[1]} className="stack tight"><h4 className="muted">{T(...g)}</h4>
            {keys.map(k => <label key={k} className="switch-row"><input type="checkbox" role="switch" disabled={locked} checked={r.modules.includes(k)} onChange={e => save(r, { modules: tgl(r.modules, k, e.target.checked) })} />
              <span>{T(...MODULE_NAMES[k])}</span></label>)}</div>)}</div></section>
        <div className="stack">
          <section className="panel"><header><div><h2>{T("القيود على الحساب", "Account restrictions")}</h2></div></header><div className="body stack">
            <label className="field"><span>{T("نطاق المشاريع", "Project scope")}</span><select className="input" disabled={locked} value={r.all_projects ? "all" : "own"} onChange={e => save(r, { all_projects: e.target.value === "all" })}>
              <option value="all">{T("كل مشاريع المؤسسة", "Every project in the organisation")}</option><option value="own">{T("المشاريع المسندة إليه أو التي هو عضو فيها فقط", "Only projects assigned to it or where it is a member")}</option></select></label>
            <label className="field"><span>{T("أعلى مستوى سرية للوثائق يطّلع عليه", "Highest document confidentiality it can read")}</span><select className="input" disabled={locked} value={r.clearance} onChange={e => save(r, { clearance: +e.target.value })}>
              {CLEARANCE.map((c, i) => <option key={i} value={i}>{T(...c)}</option>)}</select>
              <small className="muted">{T("يُطبَّق على البحث والمحادثة والتنزيل، لا على العرض فقط.", "Applied to search, chat and download — not only to display.")}</small></label>
            {!locked ? <div><button className="btn" onClick={() => setReset(true)}><RotateCcw />{T("استعد الإعداد الافتراضي لهذا النوع", "Restore this type's defaults")}</button></div> : null}
          </div></section>
          <section className="panel"><header><div><h2>{T("ما هو متاح للحساب", "What the account may do")}</h2><p>{T("كل صلاحية تُفرض على الخادم مع كل طلب.", "Every permission is enforced on the server with each request.")}</p></div></header>
            <div className="body stack">{PERM_GROUPS.map(([g, items]) => <div key={g[1]} className="stack tight"><h4 className="muted">{T(...g)}</h4>
              {items.map(([k, l]) => <label key={k} className="switch-row"><input type="checkbox" role="switch" disabled={locked} checked={r.permissions.includes(k)} onChange={e => save(r, { permissions: tgl(r.permissions, k, e.target.checked) })} />
                <span>{T(...l)}</span></label>)}</div>)}</div></section>
        </div>
      </div>
      {reset ? <Confirm danger={false} yes={T("استعد الافتراضي", "Restore defaults")} title={T("استعادة الإعداد الافتراضي", "Restore defaults")} text={T(`ستعود شاشات وصلاحيات وقيود «${N(r)}» إلى الإعداد الأصلي.`, `Screens, permissions and restrictions of “${N(r)}” return to the built-in profile.`)}
        onClose={() => setReset(false)} onYes={() => save(r, { reset: true }, T("استُعيد الإعداد الافتراضي", "Defaults restored"))} /> : null}
    </div>; }}</Async>;
}

/* ---------------- language-model connection ---------------- */
const PURPOSE: Record<string, L2> = { charter_analysis: ["تحليل الميثاق واكتشاف النواقص", "Charter analysis and gaps"], wbs: ["توليد هيكل العمل", "WBS generation"], risk_register: ["توليد سجل المخاطر", "Risk register"],
  project_documents: ["كتابة وثائق المشروع", "Project documents"], document_chat: ["المحادثة مع الوثائق", "Document chat"], document_summary: ["تلخيص الوثائق", "Document summaries"],
  copilot: ["المساعد الذكي", "PMO Copilot"], connection_test: ["اختبار الاتصال", "Connection test"] };

export function LlmSettings() {
  const { T, fail, toast, reloadMeta, num, date } = useApp();
  const q = useLoad<any>("/admin/llm");
  const [v, setV] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const [res, setRes] = useState<any>(null);
  const [models, setModels] = useState<string[]>([]);
  useEffect(() => { if (q.data && !v) setV({ ...q.data.config, api_key: "" }); }, [q.data]);  // eslint-disable-line
  if (!q.data || !v) return <Async q={q}>{() => null}</Async>;
  const P = q.data.providers, spec = P[v.provider], cfg = q.data.config, u = q.data.usage;
  const pick = (provider: string) => { setV({ ...v, provider, model: P[provider]?.default_model || "", base_url: P[provider]?.base_url || "", api_key: "" }); setModels(P[provider]?.models || []); setRes(null); };
  const save = async () => { await api.put("/admin/llm", v); setV((x: any) => ({ ...x, api_key: "" })); await q.reload(); reloadMeta(); };
  const run = async (what: string, fn: () => Promise<any>) => { setBusy(what); try { await fn(); } catch (e) { fail(e); } finally { setBusy(""); } };
  return <div className="stack">
    <div className="grid g2" style={{ alignItems: "start" }}>
      <section className="panel"><header><div><h2>{T("الربط مع النموذج اللغوي", "Language-model connection")}</h2><p>{T("النموذج المختار يكتب كل ما تولّده المنصة: تحليل الميثاق، هيكل العمل، المخاطر، الوثائق، الإجابات والملخصات. القواعد المبنية تتحقق من مخرجاته.", "The chosen model writes everything the platform generates: charter analysis, WBS, risks, documents, answers and summaries. The built-in rules verify its output.")}</p></div>
        <span className={`tag ${cfg.on ? "good" : ""}`}>{cfg.on ? T("متصل", "Connected") : T("غير متصل", "Not connected")}</span></header>
        <div className="body stack">
          <div className="field"><span>{T("المزود أو الخدمة", "Provider or service")}</span>
            <div className="providers">{[["none", T("بلا نموذج (القواعد المبنية فقط)", "No model (built-in rules only)")], ...Object.entries(P).map(([k, p]: any) => [k, p.label])].map(([k, label]) =>
              <button key={k} type="button" className={v.provider === k ? "on" : ""} aria-pressed={v.provider === k} onClick={() => pick(k)}>{label}{P[k]?.local ? <small>{T("محلي", "local")}</small> : null}</button>)}</div></div>
          {spec ? <>
            <label className="field"><span>{T("اسم النموذج", "Model name")}<em> *</em></span>
              <div className="row" style={{ flexWrap: "nowrap" }}><input className="input" dir="ltr" list="llm-models" value={v.model} placeholder={spec.default_model || T("مثال: اسم النموذج كما يعرضه المزود", "e.g. the model id as the provider lists it")} onChange={e => setV({ ...v, model: e.target.value })} />
                <button type="button" className="btn" disabled={!!busy} title={T("يُحفظ الإعداد أولاً ثم تُقرأ القائمة من المزود", "Saves the settings, then reads the list from the provider")} onClick={() => run("models", async () => { await save(); setModels(await api.get("/admin/llm/models")); })}>{busy === "models" ? <i className="spin" /> : <ListRestart />}{T("اجلب النماذج", "Load models")}</button></div>
              <datalist id="llm-models">{(models.length ? models : spec.models).map((m: string) => <option key={m} value={m} />)}</datalist>
              {models.length ? <small className="muted">{T(`${models.length} نموذجاً متاحاً لهذا المفتاح؛ ابدأ الكتابة للاختيار.`, `${models.length} models available to this key; start typing to choose.`)}</small> : null}</label>
            {spec.needs_key || v.provider === "custom" ? <label className="field"><span>{T("مفتاح الربط API Key", "API key")}{spec.needs_key ? <em> *</em> : null}</span>
              <input className="input" dir="ltr" type="password" autoComplete="off" value={v.api_key} placeholder={cfg.key_set && cfg.provider === v.provider ? T(`محفوظ ${cfg.key_hint} — اتركه فارغاً للإبقاء عليه`, `Saved ${cfg.key_hint} — leave empty to keep it`) : T("الصق المفتاح هنا", "Paste the key here")} onChange={e => setV({ ...v, api_key: e.target.value })} />
              <small className="muted"><KeyRound size={12} /> {T("يُخزَّن مشفّراً على الخادم ولا يُعاد عرضه ولا يُكتب في سجل التدقيق.", "Stored encrypted on the server; never shown again and never written to the audit trail.")}</small></label> : null}
            {v.provider === "custom" || v.provider === "ollama" || v.provider === "anthropic" ? <label className="field"><span>{v.provider === "anthropic" ? T("عنوان بديل (اختياري، للبوابات الداخلية)", "Alternative base URL (optional, for internal gateways)") : T("عنوان الخدمة", "Service URL")}</span>
              <input className="input" dir="ltr" value={v.base_url} placeholder={spec.base_url || "https://…/v1"} onChange={e => setV({ ...v, base_url: e.target.value })} /></label> : null}
            <label className="switch-row"><input type="checkbox" role="switch" checked={!!v.allow_confidential} disabled={spec.local} onChange={e => setV({ ...v, allow_confidential: e.target.checked })} />
              <span>{T("اسمح بإرسال مقتطفات الوثائق السرية والمقيّدة إلى هذا النموذج", "Allow excerpts of confidential and restricted documents to be sent to this model")}</span></label>
            <p className="small muted">{spec.local ? T("نموذج محلي: لا يغادر أي محتوى شبكة المؤسسة.", "Local model: no content leaves the organisation's network.")
              : T("بلا هذا الخيار، الأسئلة التي تستند إلى وثيقة سرية تُجاب محلياً دون إرسال شيء. ما يُرسل دائماً هو المقتطفات المختارة فقط، لا الملفات.", "Without it, questions that rest on a confidential document are answered locally with nothing sent. Only the selected excerpts are ever sent — never the files.")}</p>
          </> : <div className="note">{T("بلا نموذج متصل تعمل المنصة بمحرك القواعد المبني: استخراج واستشهاد دقيقان، لكن بلا صياغة أو تحليل مولَّد.", "With no model connected the platform uses its built-in rule engine: exact extraction and citations, but no generated writing or analysis.")}</div>}
          <div className="row"><button className="btn primary" disabled={!!busy} onClick={() => run("save", async () => { await save(); toast(T("حُفظ إعداد الربط", "Connection settings saved")); })}>{busy === "save" ? <i className="spin" /> : null}{T("احفظ", "Save")}</button>
            {spec ? <button className="btn" disabled={!!busy} onClick={() => run("test", async () => { await save(); setRes(await api.post("/admin/llm/test")); q.reload(); })}>{busy === "test" ? <i className="spin" /> : <PlugZap />}{T("احفظ واختبر الاتصال", "Save and test connection")}</button> : null}
            {cfg.key_set ? <button className="btn danger" disabled={!!busy} onClick={() => run("clear", async () => { await api.put("/admin/llm", { ...v, api_key: "", clear_key: true }); await q.reload(); reloadMeta(); toast(T("حُذف المفتاح", "Key removed")); })}>{T("احذف المفتاح المحفوظ", "Remove saved key")}</button> : null}</div>
          {res ? res.ok ? <div className="note" style={{ background: "var(--good-bg)" }} role="status"><CheckCircle2 /><div><b>{T("نجح الاتصال الفعلي بالنموذج", "A real round trip to the model succeeded")}</b>
            <div className="small">{T("النموذج", "Model")}: <bdi>{res.model}</bdi> · {T("زمن الاستجابة", "Latency")}: <bdi>{num(res.latency_ms)} ms</bdi> · {T("التوكن", "Tokens")}: <bdi>{res.input_tokens} → {res.output_tokens}</bdi> · {T("الرد", "Reply")}: <bdi>{res.reply}</bdi></div></div></div>
            : <div className="note critical" role="alert"><XCircle /><div><b>{T("فشل الاتصال", "Connection failed")}</b><div className="small" dir="ltr" style={{ textAlign: "start" }}>{res.error}</div></div></div> : null}
        </div></section>
      <section className="panel"><header><div><h2>{T("استهلاك التوكن", "Token usage")}</h2><p>{T("كل استدعاء مسجَّل. الإجابة المتكررة على الدليل نفسه تُخدم من الذاكرة بلا توكن.", "Every call is logged. A repeated answer over the same evidence is served from memory at no token cost.")}</p></div>
        <button className="btn ghost sm icon" onClick={() => q.reload()} aria-label={T("حدّث", "Refresh")}><RefreshCw /></button></header>
        <div className="kpis" style={{ boxShadow: "none", border: 0, background: "none", backdropFilter: "none" }}>
          {[[T("الاستدعاءات", "Calls"), u.calls], [T("توكن الإدخال", "Input tokens"), u.total_input], [T("توكن الإخراج", "Output tokens"), u.total_output], [T("من الذاكرة (مجاناً)", "From cache (free)"), u.cache_hits]].map(([l, n]) =>
            <div className="kpi" key={l as string} style={{ cursor: "default" }}><span>{l}</span><b>{num(n)}</b></div>)}</div>
        {u.by_purpose.length ? <div className="tbl-wrap"><table className="tbl"><thead><tr><th>{T("الغرض", "Purpose")}</th><th className="num">{T("استدعاءات", "Calls")}</th><th className="num">{T("إدخال", "Input")}</th><th className="num">{T("إخراج", "Output")}</th><th className="num">{T("من الذاكرة", "Cached")}</th><th className="num">{T("فشل", "Failed")}</th></tr></thead>
          <tbody>{u.by_purpose.map((r: any) => <tr key={r.purpose}><td>{T(...(PURPOSE[r.purpose] || [r.purpose, r.purpose]))}</td><td className="num">{num(r.calls)}</td><td className="num">{num(r.input_tokens)}</td><td className="num">{num(r.output_tokens)}</td><td className="num">{num(r.cache_hits)}</td><td className="num">{r.failed ? <span className="tag critical">{r.failed}</span> : 0}</td></tr>)}</tbody></table></div>
          : <div className="empty">{T("لا استدعاءات بعد.", "No calls yet.")}</div>}
        {u.recent.some((r: any) => r.error) ? <div className="body stack tight"><h4>{T("آخر الأخطاء", "Latest errors")}</h4>{u.recent.filter((r: any) => r.error).slice(0, 4).map((r: any, i: number) =>
          <div key={i} className="small"><bdi className="muted">{date(r.at)}</bdi> · {T(...(PURPOSE[r.purpose] || [r.purpose, r.purpose]))} · <bdi style={{ color: "var(--critical)" }}>{r.error}</bdi></div>)}</div> : null}
      </section>
    </div>
    <section className="panel"><header><h2>{T("كيف تُستخدم التقنية بأقل توكن", "How tokens are kept low")}</h2></header><div className="body"><ul className="small" style={{ margin: 0, paddingInlineStart: 18, lineHeight: 2 }}>
      <li>{T("كل ملف يُرفع يُحفظ ويُقسَّم ويُفهرس مرة واحدة على الخادم؛ البحث (كلمات + متجهات + إعادة ترتيب) لا يستهلك أي توكن.", "Every uploaded file is stored, chunked and indexed once on the server; search (keywords + vectors + reranking) uses no tokens.")}</li>
      <li>{T("يُرسل إلى النموذج الأسطر الداعمة المختارة فقط (حتى 8 مقتطفات)، لا الوثائق ولا المحادثة كاملة.", "Only the selected supporting lines (up to 8 excerpts) go to the model — not documents, not the whole conversation.")}</li>
      <li>{T("السؤال نفسه على الدليل نفسه يُجاب من ذاكرة الإجابات دون استدعاء.", "The same question over the same evidence is answered from the answer cache without a call.")}</li>
      <li>{T("الحسابات (الجدولة، القيمة المكتسبة، درجات المخاطر، الإنذارات) تبقى في المحركات الحسابية ولا تُرسل للنموذج.", "Calculations (scheduling, earned value, risk scores, alerts) stay in the engines and are never sent to the model.")}</li>
      <li>{T("ما يكتبه النموذج يُفحص: الاقتباس يجب أن يوجد حرفياً في الوثيقة، والأرقام يجب أن ترد في الدليل، وإلا عُرض كاقتراح أو استُبدل بالاستخلاص المحلي.", "What the model writes is checked: a quote must exist verbatim in the document and figures must occur in the evidence, otherwise it is shown as a suggestion or replaced by local extraction.")}</li></ul></div></section>
  </div>;
}
