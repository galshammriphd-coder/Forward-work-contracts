import { useEffect, useMemo, useRef, useState } from 'react';
import { Label, Notice, Section, ShieldLogo, Spinner, Stepper, TokenPreview, TypeToggles, VaultTable } from './components/ui';
import { buildDetectionRequest, parseDetectionResponse } from './lib/openrouter/detect';
import { buildChatRequest, DEFAULT_MODEL, OpenRouterError, sendChatCompletion, SUGGESTED_MODELS } from './lib/openrouter/client';
import {
  anonymize,
  anonymizeSelection,
  applySuggestedEntities,
  DEFAULT_ENABLED_TYPES,
  ENTITY_LABELS,
  findVaultLeaks,
  restore,
  scanResidual,
  tokensIn,
  TokenVault,
  type EntityType,
  type RestoreReport,
} from './lib/privacy';
import { SAMPLE_INSTRUCTION, SAMPLE_TEXT } from './sample';

const TOGGLEABLE_TYPES: EntityType[] = [
  'PERSON',
  'NATIONAL_ID',
  'IQAMA',
  'PASSPORT',
  'PHONE',
  'EMAIL',
  'IBAN',
  'BANK_ACCOUNT',
  'CARD',
  'DATE',
  'ADDRESS',
  'ORG',
  'MONEY',
];

const INITIAL_MODEL = import.meta.env.VITE_DEFAULT_MODEL?.trim() || DEFAULT_MODEL;
const CUSTOM_MODEL = '__custom__';

type SendStatus = 'idle' | 'sending' | 'done' | 'error';

type AssistState =
  | { phase: 'idle' | 'running' | 'no-key' }
  | { phase: 'done'; tokens: string[] }
  | { phase: 'failed'; message: string };

function countTokens(text: string): Partial<Record<EntityType, number>> {
  const counts: Partial<Record<EntityType, number>> = {};
  for (const m of text.matchAll(/\[([A-Z_]+)_\d{3,}\]/g)) {
    const type = m[1] as EntityType;
    if (type in ENTITY_LABELS) counts[type] = (counts[type] ?? 0) + 1;
  }
  return counts;
}

export default function App() {
  // ── الإعدادات (في الذاكرة فقط؛ لا LocalStorage ولا SessionStorage) ──
  const [apiKey, setApiKey] = useState('');
  const [showKey, setShowKey] = useState(false);
  const [modelChoice, setModelChoice] = useState(SUGGESTED_MODELS.some((m) => m.id === INITIAL_MODEL) ? INITIAL_MODEL : CUSTOM_MODEL);
  const [customModel, setCustomModel] = useState(SUGGESTED_MODELS.some((m) => m.id === INITIAL_MODEL) ? '' : INITIAL_MODEL);
  const [denyDataCollection, setDenyDataCollection] = useState(false);
  const [autoDestroy, setAutoDestroy] = useState(false);
  const [llmAssist, setLlmAssist] = useState(true);
  const [assist, setAssist] = useState<AssistState>({ phase: 'idle' });

  // ── المدخلات ──
  const [original, setOriginal] = useState('');
  const [instruction, setInstruction] = useState('');
  const [enabledTypes, setEnabledTypes] = useState<Set<EntityType>>(() => new Set(DEFAULT_ENABLED_TYPES));
  const [customTerms, setCustomTerms] = useState('');

  // ── التجهيل ──
  const vaultRef = useRef(new TokenVault());
  const [vaultVersion, setVaultVersion] = useState(0);
  const [anonymized, setAnonymized] = useState(false);
  const [anonText, setAnonText] = useState('');
  const [anonInstruction, setAnonInstruction] = useState('');
  const [counts, setCounts] = useState<Partial<Record<EntityType, number>>>({});
  const [reviewed, setReviewed] = useState(false);
  const [showPreview, setShowPreview] = useState(true);
  const [showVault, setShowVault] = useState(false);
  const [revealValues, setRevealValues] = useState(false);
  const anonRef = useRef<HTMLTextAreaElement>(null);

  // ── النموذج والنتيجة ──
  const [status, setStatus] = useState<SendStatus>('idle');
  const [error, setError] = useState<{ message: string; detail?: string } | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [modelAnswer, setModelAnswer] = useState('');
  const [sentTokens, setSentTokens] = useState<string[]>([]);
  const [finalText, setFinalText] = useState('');
  const [report, setReport] = useState<RestoreReport | null>(null);
  const [vaultDestroyed, setVaultDestroyed] = useState(false);
  const [copied, setCopied] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  const model = modelChoice === CUSTOM_MODEL ? customModel.trim() : modelChoice;
  const detectionOptions = useMemo(
    () => ({ enabledTypes: [...enabledTypes, 'CUSTOM' as const], customTerms: customTerms.split('\n') }),
    [enabledTypes, customTerms],
  );

  const residual = useMemo(
    () => (anonymized ? scanResidual(`${anonInstruction}\n${anonText}`, vaultRef.current, detectionOptions) : { leaks: [], warnings: [] }),
    // vaultVersion: القاموس مرجع متغيّر، فنعيد الحساب عند تغيّره.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [anonymized, anonText, anonInstruction, detectionOptions, vaultVersion],
  );
  const vaultEntries = useMemo(
    () => vaultRef.current.entries(),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [vaultVersion],
  );

  useEffect(() => {
    if (status !== 'sending') return;
    const started = Date.now();
    setElapsed(0);
    const id = setInterval(() => setElapsed(Math.round((Date.now() - started) / 1000)), 1000);
    return () => clearInterval(id);
  }, [status]);

  const currentStep = finalText ? 3 : status === 'sending' || modelAnswer ? 2 : anonymized ? 1 : 0;

  function resetDownstream() {
    abortRef.current?.abort();
    setStatus('idle');
    setError(null);
    setModelAnswer('');
    setSentTokens([]);
    setFinalText('');
    setReport(null);
  }

  async function handleAnonymize() {
    const vault = vaultRef.current;
    vault.clear();
    setVaultDestroyed(false);
    resetDownstream();
    setAssist({ phase: 'idle' });

    // ── المرحلة الأولى: اكتشاف محلي بالقواعد (لا اتصال شبكي) ──
    vault.reserveFromText(`${original}\n${instruction}`);
    let text = anonymize(original, { vault, ...detectionOptions }).text;
    // الطلب قد يحتوي أسماء أيضاً؛ يُجهَّل بالقاموس نفسه للحفاظ على الاتساق.
    let request = anonymize(instruction, { vault, ...detectionOptions }).text;
    const publish = () => {
      setAnonText(text);
      setAnonInstruction(request);
      setCounts(countTokens(`${text}\n${request}`));
      setAnonymized(true);
      setReviewed(false);
      setVaultVersion((v) => v + 1);
    };
    publish();

    // ── المرحلة الثانية: النموذج اللغوي يفحص النص «بعد» التجهيل المحلي ──
    if (!llmAssist) return;
    if (!apiKey.trim() || !model) {
      setAssist({ phase: 'no-key' });
      return;
    }
    const outgoing = `${request}\n\n${text}`;
    if (findVaultLeaks(outgoing, vault).length > 0) {
      setAssist({ phase: 'failed', message: 'أُلغي الفحص بالنموذج لأن النص ما زال يحتوي قيماً من القاموس.' });
      return;
    }
    const controller = new AbortController();
    abortRef.current = controller;
    setAssist({ phase: 'running' });
    try {
      const before = new Set(vault.entries().map((e) => e.token));
      const result = await sendChatCompletion({
        apiKey,
        signal: controller.signal,
        body: buildDetectionRequest({ model, anonymizedText: outgoing, enabledTypes: detectionOptions.enabledTypes, denyDataCollection }),
      });
      const suggested = parseDetectionResponse(result.content, outgoing, detectionOptions.enabledTypes);
      text = applySuggestedEntities(text, suggested, { vault, ...detectionOptions }).text;
      request = applySuggestedEntities(request, suggested, { vault, ...detectionOptions }).text;
      publish();
      setAssist({ phase: 'done', tokens: vault.entries().map((e) => e.token).filter((t) => !before.has(t)) });
    } catch (err) {
      if (err instanceof OpenRouterError && err.code === 'aborted') setAssist({ phase: 'idle' });
      else setAssist({ phase: 'failed', message: err instanceof OpenRouterError ? err.message : 'حدث خطأ غير متوقع أثناء الفحص بالنموذج.' });
    }
  }

  function handleAnonymizeSelection() {
    const el = anonRef.current;
    if (!el) return;
    const selection = anonText.slice(el.selectionStart, el.selectionEnd);
    if (!selection.trim()) return;
    const vault = vaultRef.current;
    const nextText = anonymizeSelection(anonText, selection, vault);
    const nextInstruction = anonymizeSelection(anonInstruction, selection, vault);
    setAnonText(nextText);
    setAnonInstruction(nextInstruction);
    setCounts(countTokens(`${nextText}\n${nextInstruction}`));
    setReviewed(false);
    setVaultVersion((v) => v + 1);
  }

  async function handleSend() {
    setError(null);
    if (!apiKey.trim()) {
      setStatus('error');
      setError({ message: 'أدخل مفتاح OpenRouter API في الإعدادات أولاً.' });
      document.getElementById('api-key')?.focus();
      return;
    }
    // بوابة أخيرة: لا يغادر المتصفح أي نص يحتوي قيمة أصلية من القاموس.
    const outgoing = `${anonInstruction}\n${anonText}`;
    if (findVaultLeaks(outgoing, vaultRef.current).length > 0) {
      setStatus('error');
      setError({ message: 'أُوقف الإرسال: النص يحتوي قيماً أصلية من القاموس. أعد التجهيل أو احذفها يدوياً.' });
      return;
    }

    const controller = new AbortController();
    abortRef.current = controller;
    setStatus('sending');
    setFinalText('');
    setReport(null);
    try {
      const result = await sendChatCompletion({
        apiKey,
        signal: controller.signal,
        body: buildChatRequest({ model, anonymizedText: anonText, anonymizedInstruction: anonInstruction, denyDataCollection }),
      });
      setModelAnswer(result.content);
      setSentTokens(tokensIn(outgoing));
      setStatus('done');
    } catch (err) {
      if (err instanceof OpenRouterError && err.code === 'aborted') {
        setStatus('idle');
        return;
      }
      setStatus('error');
      setError(
        err instanceof OpenRouterError
          ? { message: err.message, detail: err.detail ? `${err.status ?? ''} ${err.detail}`.trim() : undefined }
          : { message: 'حدث خطأ غير متوقع أثناء الاتصال بالنموذج.' },
      );
    }
  }

  function handleRestore() {
    const result = restore(modelAnswer, vaultRef.current, sentTokens);
    setFinalText(result.text);
    setReport(result);
    if (autoDestroy) destroyVault();
  }

  function destroyVault() {
    vaultRef.current.clear();
    setVaultDestroyed(true);
    setRevealValues(false);
    setVaultVersion((v) => v + 1);
  }

  function handleClearAll() {
    abortRef.current?.abort();
    vaultRef.current.clear();
    setOriginal('');
    setInstruction('');
    setCustomTerms('');
    setAnonText('');
    setAnonInstruction('');
    setCounts({});
    setAnonymized(false);
    setReviewed(false);
    setRevealValues(false);
    setShowVault(false);
    setVaultDestroyed(false);
    setStatus('idle');
    setAssist({ phase: 'idle' });
    setError(null);
    setModelAnswer('');
    setSentTokens([]);
    setFinalText('');
    setReport(null);
    setVaultVersion((v) => v + 1);
    window.scrollTo({ top: 0 });
  }

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(finalText);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setError({ message: 'تعذّر النسخ تلقائياً. حدّد النص وانسخه يدوياً.' });
    }
  }

  function handleDownload() {
    // BOM ليفتح الملف بترميز صحيح في «المفكرة» على Windows.
    const blob = new Blob(['﻿', finalText], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'privacyguard-result.txt';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function toggleType(type: EntityType) {
    setEnabledTypes((prev) => {
      const next = new Set(prev);
      if (next.has(type)) next.delete(type);
      else next.add(type);
      return next;
    });
  }

  const totalDetected = Object.values(counts).reduce((a, b) => a + (b ?? 0), 0);
  const hasLeaks = residual.leaks.length > 0;
  const detecting = assist.phase === 'running';
  const canSend = !detecting && anonymized && anonText.trim() !== '' && anonInstruction.trim() !== '' && reviewed && !hasLeaks && status !== 'sending' && model !== '';
  const hasAnyData = Boolean(original || instruction || anonText || modelAnswer || finalText || vaultEntries.length);

  return (
    <div className="mx-auto flex min-h-dvh max-w-5xl flex-col gap-6 px-4 py-6 sm:px-6 sm:py-10">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3.5">
          <ShieldLogo />
          <div>
            <h1 className="text-2xl font-bold text-brand sm:text-[1.7rem]">
              <bdi dir="ltr">PrivacyGuard AI</bdi>
            </h1>
            <p className="text-sm text-muted">منصة حماية البيانات الشخصية باستخدام الذكاء الاصطناعي</p>
          </div>
        </div>
        <p className="flex items-center gap-2 rounded-full border border-accent/30 bg-brand-soft px-3.5 py-1.5 text-sm font-medium text-accent-strong">
          <span className="size-2 rounded-full bg-accent" aria-hidden="true" />
          التجهيل والاسترجاع يجريان داخل متصفحك
        </p>
      </header>

      <Notice tone="warn" title="تنبيه مهم قبل الاستخدام">
        <p>
          الاكتشاف الآلي يعتمد على قواعد وأنماط محلية وقد لا يلتقط جميع البيانات الشخصية أو الحساسة، خصوصاً الأسماء غير الشائعة والأوصاف التي
          تدل على شخص بعينه. راجع النص المجهّل بنفسك قبل إرساله. هذه الأداة تقلّل انكشاف البيانات ولا تضمن إخفاءً كاملاً للهوية، ولا تُعدّ
          بذاتها امتثالاً لنظام حماية البيانات الشخصية.
        </p>
      </Notice>

      <Stepper current={currentStep} />

      {/* ───────── الإعدادات ───────── */}
      <section aria-labelledby="settings-title" className="rounded-2xl border border-line bg-surface p-5 sm:p-7">
        <h2 id="settings-title" className="mb-4 text-lg font-bold text-brand">
          إعدادات الاتصال بالنموذج
        </h2>
        <div className="grid gap-5 md:grid-cols-2">
          <div>
            <Label htmlFor="api-key" note="يبقى في ذاكرة الصفحة فقط ويُمحى عند إغلاقها">
              مفتاح OpenRouter API
            </Label>
            <div className="flex gap-2">
              <input
                id="api-key"
                type={showKey ? 'text' : 'password'}
                dir="ltr"
                className="field text-end font-mono text-sm"
                placeholder="sk-or-v1-…"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                autoComplete="off"
                spellCheck={false}
                autoCapitalize="off"
                autoCorrect="off"
                data-lpignore="true"
                data-1p-ignore="true"
              />
              <button type="button" className="btn-secondary shrink-0 px-3.5" onClick={() => setShowKey((s) => !s)} aria-pressed={showKey}>
                {showKey ? 'إخفاء' : 'إظهار'}
              </button>
            </div>
          </div>
          <div>
            <Label htmlFor="model">النموذج اللغوي</Label>
            <select id="model" className="field" value={modelChoice} onChange={(e) => setModelChoice(e.target.value)}>
              {SUGGESTED_MODELS.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label} — {m.id}
                </option>
              ))}
              <option value={CUSTOM_MODEL}>نموذج آخر (أدخل المعرّف)…</option>
            </select>
            {modelChoice === CUSTOM_MODEL && (
              <input
                aria-label="معرّف النموذج في OpenRouter"
                dir="ltr"
                className="field mt-2 text-end font-mono text-sm"
                placeholder="provider/model-name"
                value={customModel}
                onChange={(e) => setCustomModel(e.target.value)}
                spellCheck={false}
              />
            )}
          </div>
        </div>
        <div className="mt-4 flex flex-col gap-2 text-sm">
          <label className="flex cursor-pointer items-start gap-2.5">
            <input type="checkbox" className="mt-1.5 size-4 accent-accent" checked={denyDataCollection} onChange={(e) => setDenyDataCollection(e.target.checked)} />
            <span>
              حصر الطلب في مزودين لا يجمعون بيانات المستخدم <bdi dir="ltr" className="font-mono text-xs text-muted">(data_collection: deny)</bdi>
              <span className="block text-muted">قد لا يتوفر مزود مطابق لبعض النماذج فيعيد OpenRouter خطأ 404.</span>
            </span>
          </label>
          <label className="flex cursor-pointer items-start gap-2.5">
            <input type="checkbox" className="mt-1.5 size-4 accent-accent" checked={autoDestroy} onChange={(e) => setAutoDestroy(e.target.checked)} />
            <span>
              إتلاف قاموس الاسترجاع تلقائياً بعد استرجاع البيانات
              <span className="block text-muted">عند تفعيله لن تتمكن من إعادة تنفيذ الطلب دون إعادة التجهيل.</span>
            </span>
          </label>
        </div>
      </section>

      {/* ───────── 1. الإدخال ───────── */}
      <Section id="input" step={1} title="النص الأصلي والطلب" hint="النص الأصلي لا يغادر متصفحك في أي مرحلة.">
        <div className="grid gap-5 lg:grid-cols-5">
          <div className="lg:col-span-3">
            <Label htmlFor="original" note={original ? `${original.length.toLocaleString('en')} حرفاً` : undefined}>
              النص الأصلي
            </Label>
            <textarea
              id="original"
              dir="auto"
              className="textarea min-h-64"
              placeholder="الصق هنا الخطاب أو المحضر أو التقرير الذي يحتوي بيانات شخصية…"
              value={original}
              onChange={(e) => setOriginal(e.target.value)}
              spellCheck={false}
            />
          </div>
          <div className="lg:col-span-2">
            <Label htmlFor="instruction">الطلب المطلوب تنفيذه</Label>
            <textarea
              id="instruction"
              dir="auto"
              className="textarea min-h-64"
              placeholder="مثال: لخّص النص في خمس نقاط واستخرج التوصيات والقرارات."
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
            />
          </div>
        </div>

        <details className="mt-5 rounded-lg border border-line bg-paper/50 px-4 py-3">
          <summary className="cursor-pointer font-semibold text-brand">خيارات التجهيل: الأنواع المستهدفة ومصطلحاتك الخاصة</summary>
          <div className="mt-4 grid gap-5 lg:grid-cols-5">
            <div className="lg:col-span-3">
              <p className="mb-2 text-sm text-muted">الجهات والمبالغ معطّلة افتراضياً لأنها غالباً لازمة لفهم النص؛ فعّلها عند الحاجة.</p>
              <TypeToggles types={TOGGLEABLE_TYPES} enabled={enabledTypes} onToggle={toggleType} />
            </div>
            <div className="lg:col-span-2">
              <Label htmlFor="custom-terms" note="مصطلح في كل سطر">
                بيانات حساسة تحددها أنت
              </Label>
              <textarea
                id="custom-terms"
                dir="auto"
                className="field min-h-24 resize-y"
                placeholder={'اسم مشروع سري\nرقم ملف\nاسم غير شائع'}
                value={customTerms}
                onChange={(e) => setCustomTerms(e.target.value)}
              />
            </div>
          </div>
        </details>

        <label className="mt-5 flex cursor-pointer items-start gap-3 rounded-lg border border-line bg-paper/50 px-4 py-3">
          <input type="checkbox" className="mt-1.5 size-5 accent-accent" checked={llmAssist} onChange={(e) => setLlmAssist(e.target.checked)} />
          <span>
            <span className="font-semibold">الاستعانة بالنموذج اللغوي لاكتشاف ما فات القواعد المحلية</span>
            <span className="block text-sm text-muted">
              يُجهَّل النص محلياً أولاً، ثم يُرسل <strong className="text-ink">النص بعد التجهيل المحلي</strong> (لا النص الأصلي) إلى النموذج ليدلّ على ما بقي من
              بيانات حساسة، فتُستبدل برموز. ما لم تلتقطه القواعد المحلية يراه النموذج في هذه الخطوة قبل مراجعتك.
            </span>
          </span>
        </label>

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <button type="button" className="btn-primary" onClick={handleAnonymize} disabled={!original.trim() || !instruction.trim() || detecting}>
            {detecting && <Spinner />}
            تجهيل البيانات
          </button>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => {
              setOriginal(SAMPLE_TEXT);
              setInstruction(SAMPLE_INSTRUCTION);
            }}
          >
            تحميل مثال تجريبي
          </button>
          {(!original.trim() || !instruction.trim()) && <span className="text-sm text-muted">أدخل النص والطلب لتفعيل التجهيل.</span>}
        </div>
      </Section>

      {/* ───────── 2. المراجعة ───────── */}
      <Section
        id="review"
        step={2}
        title="النص المجهّل"
        hint="راجع النص وعدّله يدوياً عند الحاجة. هذا النص والطلب المجهّل هما كل ما سيُرسل إلى النموذج."
        muted={!anonymized}
      >
        {!anonymized ? (
          <p className="text-muted">سيظهر النص المجهّل هنا بعد الضغط على «تجهيل البيانات».</p>
        ) : (
          <div className="flex flex-col gap-5">
            <div className="flex flex-wrap items-center gap-2 text-sm" aria-live="polite">
              <span className="font-semibold text-brand">
                {totalDetected === 0 ? 'لم يُكتشف أي كيان حساس' : `استُبدل ${totalDetected} موضعاً بـ ${vaultEntries.length} رمزاً:`}
              </span>
              {(Object.entries(counts) as [EntityType, number][]).map(([type, n]) => (
                <span key={type} className="rounded-full bg-brand-soft px-2.5 py-0.5 text-accent-strong">
                  {ENTITY_LABELS[type]} × {n}
                </span>
              ))}
            </div>

            {assist.phase === 'running' && (
              <Notice tone="info" role="status">
                <span className="flex items-center gap-2">
                  <Spinner /> اكتمل التجهيل المحلي. النموذج اللغوي يفحص النص المجهّل بحثاً عن بيانات لم تُكتشف…
                  <button type="button" className="font-semibold underline" onClick={() => abortRef.current?.abort()}>
                    إلغاء
                  </button>
                </span>
              </Notice>
            )}
            {assist.phase === 'done' && (
              <Notice tone="ok" role="status">
                {assist.tokens.length === 0 ? (
                  'فحص النموذج اللغوي النص المجهّل ولم يجد بيانات إضافية. تبقى مراجعتك لازمة.'
                ) : (
                  <>
                    اكتشف النموذج اللغوي {assist.tokens.length} عنصراً إضافياً فاتت القواعد المحلية وجُهّلت:{' '}
                    {assist.tokens.slice(0, 20).map((t) => (
                      <bdi key={t} dir="ltr" className="token-chip me-1">
                        {t}
                      </bdi>
                    ))}
                    <span className="block">تحقق منها في قاموس الاسترجاع؛ النموذج قد يخطئ بالزيادة أو النقص.</span>
                  </>
                )}
              </Notice>
            )}
            {assist.phase === 'no-key' && (
              <Notice tone="warn" role="status">
                جرى التجهيل بالقواعد المحلية فقط، لأن الفحص بالنموذج اللغوي يحتاج مفتاح OpenRouter. أدخل المفتاح ثم اضغط «تجهيل البيانات» من جديد.
              </Notice>
            )}
            {assist.phase === 'failed' && (
              <Notice tone="warn" role="alert" title="تعذّر الفحص بالنموذج اللغوي — النتيجة من القواعد المحلية فقط">
                <p>{assist.message}</p>
              </Notice>
            )}

            {totalDetected === 0 && (
              <Notice tone="warn" role="status">
                لم يعثر الكاشف على بيانات حساسة. هذا لا يعني خلو النص منها؛ افحصه بعناية قبل الإرسال.
              </Notice>
            )}

            <div>
              <div className="mb-1.5 flex flex-wrap items-end justify-between gap-2">
                <label htmlFor="anon-text" className="font-semibold">
                  النص المجهّل <span className="text-xs font-normal text-muted">(قابل للتحرير)</span>
                </label>
                <div className="flex flex-wrap gap-2">
                  <button type="button" className="btn-secondary min-h-9 px-3 text-sm" onClick={handleAnonymizeSelection} disabled={detecting} title="حدّد نصاً داخل المربع ثم اضغط">
                    تجهيل النص المحدد
                  </button>
                  <button type="button" className="btn-secondary min-h-9 px-3 text-sm" onClick={() => setShowPreview((s) => !s)} aria-pressed={showPreview}>
                    {showPreview ? 'إخفاء المعاينة' : 'معاينة الرموز'}
                  </button>
                </div>
              </div>
              <textarea
                id="anon-text"
                ref={anonRef}
                dir="auto"
                className="textarea min-h-56"
                readOnly={detecting}
                value={anonText}
                onChange={(e) => {
                  setAnonText(e.target.value);
                  setReviewed(false);
                }}
                spellCheck={false}
              />
              {showPreview && (
                <div className="mt-3">
                  <p className="mb-1.5 text-sm text-muted">معاينة للقراءة مع إبراز الرموز:</p>
                  <TokenPreview text={anonText} />
                </div>
              )}
            </div>

            <div>
              <Label htmlFor="anon-instruction" note="جُهّل بالقاموس نفسه">
                الطلب بعد التجهيل
              </Label>
              <textarea
                id="anon-instruction"
                dir="auto"
                className="field min-h-20 resize-y leading-8"
                readOnly={detecting}
                value={anonInstruction}
                onChange={(e) => {
                  setAnonInstruction(e.target.value);
                  setReviewed(false);
                }}
              />
            </div>

            {hasLeaks && (
              <Notice tone="danger" role="alert" title="قيم أصلية ظاهرة في النص — الإرسال موقوف">
                <p>
                  النص يحتوي حرفياً قيماً مسجّلة في القاموس للرموز التالية:{' '}
                  {residual.leaks.map((t) => (
                    <bdi key={t} dir="ltr" className="token-chip me-1">
                      {t}
                    </bdi>
                  ))}
                  . احذفها أو اضغط «تجهيل البيانات» من جديد.
                </p>
              </Notice>
            )}

            {residual.warnings.length > 0 && (
              <Notice tone="warn" role="status" title={`بيانات قد تكون حساسة ولم تُجهَّل (${residual.warnings.length})`}>
                <ul className="mt-1 list-disc space-y-0.5 ps-5">
                  {residual.warnings.slice(0, 8).map((w, i) => (
                    <li key={i}>
                      {w.message}: <bdi className="rounded bg-white/70 px-1 font-mono text-xs">…{w.snippet}…</bdi>
                    </li>
                  ))}
                </ul>
                {residual.warnings.length > 8 && <p className="mt-1">وغيرها {residual.warnings.length - 8}.</p>}
                <p className="mt-1">حدّد الجزء الحساس داخل المربع واضغط «تجهيل النص المحدد»، أو أضفه إلى مصطلحاتك وأعد التجهيل.</p>
              </Notice>
            )}

            <div className="rounded-lg border border-line">
              <button
                type="button"
                className="flex w-full cursor-pointer items-center justify-between gap-3 px-4 py-3 text-start font-semibold text-brand"
                onClick={() => setShowVault((s) => !s)}
                aria-expanded={showVault}
              >
                <span>قاموس الاسترجاع المحلي ({vaultEntries.length} رمزاً)</span>
                <span className="text-sm font-normal text-muted">{showVault ? 'إخفاء' : 'عرض'}</span>
              </button>
              {showVault && (
                <div className="flex flex-col gap-3 border-t border-line p-4">
                  <p className="text-sm text-muted">يوجد في ذاكرة هذه الصفحة فقط، ولا يُرسل إلى OpenRouter ولا يُحفظ على القرص.</p>
                  <VaultTable entries={vaultEntries} reveal={revealValues} />
                  <div className="flex flex-wrap gap-2">
                    <button type="button" className="btn-secondary min-h-9 px-3 text-sm" onClick={() => setRevealValues((s) => !s)} disabled={vaultEntries.length === 0}>
                      {revealValues ? 'إخفاء القيم الأصلية' : 'إظهار القيم الأصلية'}
                    </button>
                    <button type="button" className="btn-danger min-h-9 px-3 text-sm" onClick={destroyVault} disabled={vaultEntries.length === 0}>
                      إتلاف القاموس الآن
                    </button>
                  </div>
                </div>
              )}
            </div>

            <label className="flex cursor-pointer items-start gap-3 rounded-lg border border-line bg-paper/50 px-4 py-3">
              <input type="checkbox" className="mt-1.5 size-5 accent-accent" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} />
              <span>
                <span className="font-semibold">راجعتُ النص المجهّل والطلب وأوافق على إرسالهما إلى النموذج.</span>
                <span className="block text-sm text-muted">
                  سيُرسلان إلى OpenRouter لمعالجتهما بالنموذج <bdi dir="ltr" className="font-mono text-xs">{model || '—'}</bdi>.
                </span>
              </span>
            </label>

            <div className="flex flex-wrap items-center gap-3">
              <button type="button" className="btn-primary" onClick={handleSend} disabled={!canSend}>
                {status === 'sending' && <Spinner />}
                إرسال النص المجهّل إلى النموذج
              </button>
              {status === 'sending' && (
                <button type="button" className="btn-secondary" onClick={() => abortRef.current?.abort()}>
                  إلغاء
                </button>
              )}
            </div>

            <div aria-live="polite" role="status" className="min-h-6 text-sm">
              {status === 'sending' && <p className="text-accent-strong">جارٍ معالجة النص المجهّل لدى النموذج… ({elapsed} ث)</p>}
              {status === 'done' && <p className="text-accent-strong">✓ وصل رد النموذج. انتقل إلى الخطوة التالية.</p>}
            </div>
            {status === 'error' && error && (
              <Notice tone="danger" role="alert" title="تعذّر إتمام الطلب">
                <p>{error.message}</p>
                {error.detail && (
                  <p className="mt-1 text-xs">
                    تفاصيل الخادم: <bdi dir="ltr">{error.detail}</bdi>
                  </p>
                )}
              </Notice>
            )}
          </div>
        )}
      </Section>

      {/* ───────── 3. إجابة النموذج ───────── */}
      <Section id="answer" step={3} title="إجابة النموذج المجهّلة" hint="الإجابة كما وردت من النموذج، بالرموز دون بيانات أصلية." muted={!modelAnswer}>
        {!modelAnswer ? (
          <p className="text-muted">ستظهر إجابة النموذج هنا بعد الإرسال.</p>
        ) : (
          <div className="flex flex-col gap-4">
            <div>
              <Label htmlFor="model-answer" note="قابلة للتحرير قبل الاسترجاع">
                إجابة النموذج
              </Label>
              <textarea id="model-answer" dir="auto" className="textarea min-h-56" value={modelAnswer} onChange={(e) => setModelAnswer(e.target.value)} spellCheck={false} />
            </div>
            {vaultDestroyed && (
              <Notice tone="warn" role="status">
                أُتلف قاموس الاسترجاع، فلا يمكن استرجاع القيم الأصلية لهذه الإجابة. أعد التجهيل والإرسال إن احتجت إلى ذلك.
              </Notice>
            )}
            <div>
              <button type="button" className="btn-primary" onClick={handleRestore} disabled={vaultDestroyed}>
                استرجاع البيانات الأصلية
              </button>
            </div>
          </div>
        )}
      </Section>

      {/* ───────── 4. النتيجة ───────── */}
      <Section id="result" step={4} title="النتيجة النهائية بعد استرجاع البيانات" hint="الاسترجاع جرى محلياً من القاموس." muted={!report}>
        {!report ? (
          <p className="text-muted">ستظهر النتيجة النهائية هنا بعد الضغط على «استرجاع البيانات الأصلية».</p>
        ) : (
          <div className="flex flex-col gap-4">
            <Notice tone="ok" role="status">
              استُرجع {report.restoredCount} موضعاً من {Object.keys(report.restored).length} رمزاً.
            </Notice>
            {report.missing.length > 0 && (
              <Notice tone="warn" title={`رموز لم ترد في إجابة النموذج (${report.missing.length})`}>
                <p>
                  حذفها النموذج أو لم يحتج إليها، ولم تُدرج قيمها في النص:{' '}
                  {report.missing.slice(0, 12).map((t) => (
                    <bdi key={t} dir="ltr" className="token-chip me-1">
                      {t}
                    </bdi>
                  ))}
                  {report.missing.length > 12 && '…'}
                </p>
              </Notice>
            )}
            {report.unknown.length > 0 && (
              <Notice tone="danger" role="alert" title={`رموز غير معروفة تُركت كما هي (${report.unknown.length})`}>
                <p>
                  غيّرها النموذج أو اختلقها، ولا يقابلها شيء في القاموس. راجع مواضعها في النتيجة:{' '}
                  {report.unknown.map((t) => (
                    <bdi key={t} dir="ltr" className="token-chip me-1">
                      {t}
                    </bdi>
                  ))}
                </p>
              </Notice>
            )}
            <div>
              <Label htmlFor="final-text">النتيجة النهائية بعد استرجاع البيانات</Label>
              <textarea id="final-text" dir="auto" className="textarea min-h-64" value={finalText} onChange={(e) => setFinalText(e.target.value)} />
            </div>
            <div className="flex flex-wrap gap-3">
              <button type="button" className="btn-primary" onClick={handleCopy}>
                {copied ? '✓ نُسخت' : 'نسخ النتيجة'}
              </button>
              <button type="button" className="btn-secondary" onClick={handleDownload}>
                تحميل كملف TXT
              </button>
              <button type="button" className="btn-secondary" onClick={handleSend} disabled={!canSend}>
                إعادة تنفيذ الطلب
              </button>
            </div>
          </div>
        )}
      </Section>

      <footer className="flex flex-wrap items-center justify-between gap-4 border-t border-line pt-5">
        <p className="max-w-xl text-sm text-muted">
          «مسح البيانات» يحذف النصوص والإجابات وقاموس الاسترجاع من ذاكرة الصفحة. لا يُحفظ شيء على جهازك، وإغلاق الصفحة يمحو كل شيء بما فيه المفتاح.
        </p>
        <button type="button" className="btn-danger" onClick={handleClearAll} disabled={!hasAnyData}>
          مسح البيانات
        </button>
      </footer>
    </div>
  );
}
