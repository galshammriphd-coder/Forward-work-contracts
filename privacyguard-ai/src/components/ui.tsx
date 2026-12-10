import type { ReactNode } from 'react';
import { ENTITY_LABELS, type EntityType, type VaultEntry } from '../lib/privacy';

export function ShieldLogo() {
  return (
    <svg viewBox="0 0 32 32" className="size-11 shrink-0" aria-hidden="true">
      <rect width="32" height="32" rx="8" className="fill-brand" />
      <path d="M16 6l8 3v6.5c0 5-3.4 8.7-8 10.5-4.6-1.8-8-5.5-8-10.5V9l8-3z" className="fill-none stroke-mint" strokeWidth="2" strokeLinejoin="round" />
      <path d="M12.500 16l2.500 2.500 4.500-5" className="fill-none stroke-mint" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Spinner() {
  return (
    <svg viewBox="0 0 24 24" className="spinner size-5" aria-hidden="true">
      <circle cx="12" cy="12" r="9" className="fill-none stroke-current opacity-25" strokeWidth="3" />
      <path d="M21 12a9 9 0 0 0-9-9" className="fill-none stroke-current" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

export const STEPS = ['الإدخال', 'التجهيل والمراجعة', 'معالجة النموذج', 'النتيجة النهائية'] as const;

export function Stepper({ current }: { current: number }) {
  return (
    <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4" aria-label="مراحل العمل">
      {STEPS.map((label, i) => {
        const state = i < current ? 'done' : i === current ? 'current' : 'todo';
        return (
          <li
            key={label}
            aria-current={state === 'current' ? 'step' : undefined}
            className={
              'flex items-center gap-2.5 rounded-lg border px-3 py-2 text-sm ' +
              (state === 'current'
                ? 'border-accent bg-brand-soft font-semibold text-accent-strong'
                : state === 'done'
                  ? 'border-line bg-surface text-ink'
                  : 'border-dashed border-line text-muted')
            }
          >
            <span
              className={
                'grid size-6 shrink-0 place-items-center rounded-full text-xs font-bold ' +
                (state === 'todo' ? 'bg-line text-muted' : 'bg-accent text-white')
              }
            >
              {state === 'done' ? '✓' : i + 1}
            </span>
            {label}
          </li>
        );
      })}
    </ol>
  );
}

export function Section(props: { step: number; title: string; hint?: string; muted?: boolean; children: ReactNode; id?: string }) {
  return (
    <section
      id={props.id}
      aria-labelledby={`${props.id}-title`}
      className={'rounded-2xl border border-line bg-surface p-5 shadow-[0_1px_0_rgba(20,41,42,0.04)] sm:p-7 ' + (props.muted ? 'opacity-60' : '')}
    >
      <header className="mb-5 flex items-start gap-3">
        <span className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-lg bg-brand text-sm font-bold text-mint">{props.step}</span>
        <div>
          <h2 id={`${props.id}-title`} className="text-xl font-bold text-brand">
            {props.title}
          </h2>
          {props.hint && <p className="mt-0.5 text-sm text-muted">{props.hint}</p>}
        </div>
      </header>
      {props.children}
    </section>
  );
}

export function Label(props: { htmlFor: string; children: ReactNode; note?: string }) {
  return (
    <label htmlFor={props.htmlFor} className="mb-1.5 flex flex-wrap items-baseline justify-between gap-x-3 font-semibold text-ink">
      <span>{props.children}</span>
      {props.note && <span className="text-xs font-normal text-muted">{props.note}</span>}
    </label>
  );
}

export function Notice(props: { tone: 'info' | 'warn' | 'danger' | 'ok'; title?: string; children: ReactNode; role?: 'alert' | 'status' }) {
  const tones = {
    info: 'border-line bg-brand-soft/60 text-ink',
    warn: 'border-warn/30 bg-warn-soft text-warn',
    danger: 'border-danger/30 bg-danger-soft text-danger',
    ok: 'border-accent/30 bg-brand-soft text-accent-strong',
  };
  return (
    <div role={props.role} className={`rounded-lg border px-4 py-3 text-sm leading-7 ${tones[props.tone]}`}>
      {props.title && <p className="font-bold">{props.title}</p>}
      {props.children}
    </div>
  );
}

const TOKEN_SPLIT = /(\[[A-Z_]+_\d{3,}\])/g;

/** معاينة للقراءة فقط تُبرز الرموز. تُعرض كنص عادي عبر React (لا HTML خام). */
export function TokenPreview({ text }: { text: string }) {
  const parts = text.split(TOKEN_SPLIT);
  return (
    <div dir="auto" className="max-h-72 overflow-y-auto whitespace-pre-wrap break-words rounded-lg border border-line bg-paper/60 px-3.5 py-2.5 leading-8">
      {parts.map((part, i) =>
        i % 2 === 1 ? (
          <bdi key={i} dir="ltr" className="token-chip">
            {part}
          </bdi>
        ) : (
          <span key={i}>{part}</span>
        ),
      )}
    </div>
  );
}

export function VaultTable({ entries, reveal }: { entries: VaultEntry[]; reveal: boolean }) {
  if (entries.length === 0) return <p className="text-sm text-muted">القاموس فارغ.</p>;
  return (
    <div className="max-h-72 overflow-auto rounded-lg border border-line">
      <table className="w-full min-w-[26rem] text-sm">
        <thead className="sticky top-0 bg-brand-soft text-start text-brand">
          <tr>
            <th scope="col" className="px-3 py-2 text-start font-semibold">الرمز</th>
            <th scope="col" className="px-3 py-2 text-start font-semibold">النوع</th>
            <th scope="col" className="px-3 py-2 text-start font-semibold">القيمة الأصلية</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((e) => (
            <tr key={e.token} className="border-t border-line">
              <td className="px-3 py-1.5">
                <bdi dir="ltr" className="token-chip">{e.token}</bdi>
              </td>
              <td className="px-3 py-1.5 text-muted">{ENTITY_LABELS[e.type]}</td>
              <td className="px-3 py-1.5">{reveal ? <bdi>{e.value}</bdi> : <span className="text-muted" aria-label="قيمة مخفية">••••••</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function TypeToggles(props: { enabled: Set<EntityType>; onToggle: (t: EntityType) => void; types: EntityType[] }) {
  return (
    <div className="flex flex-wrap gap-2">
      {props.types.map((t) => {
        const on = props.enabled.has(t);
        return (
          <button
            key={t}
            type="button"
            role="switch"
            aria-checked={on}
            onClick={() => props.onToggle(t)}
            className={
              'min-h-9 cursor-pointer rounded-full border px-3.5 text-sm transition-colors ' +
              (on ? 'border-accent bg-accent text-white' : 'border-line bg-white text-muted hover:border-accent hover:text-accent-strong')
            }
          >
            {ENTITY_LABELS[t]}
          </button>
        );
      })}
    </div>
  );
}
