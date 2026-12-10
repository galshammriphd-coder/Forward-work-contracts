import { detectCustomTerms, detectLiteralTerms, makeContext, RULE_DETECTORS } from './detectors';
import { detectArabicNames, detectEnglishNames, detectNameComponents } from './names';
import { TOKEN_PATTERN, TokenVault } from './tokenVault';
import { DEFAULT_ENABLED_TYPES, type AppliedDetection, type Detection, type EntityType } from './types';

export interface AnonymizeOptions {
  /** القاموس الذي تُسجَّل فيه الرموز. مرّر القاموس نفسه لعدة نصوص للحفاظ على الاتساق بينها. */
  vault: TokenVault;
  enabledTypes?: EntityType[];
  /** مصطلحات حساسة يحددها المستخدم. */
  customTerms?: string[];
  /**
   * نتائج كاشف إضافي محلي (مثل نموذج NER يعمل داخل المتصفح).
   * تُدمج مع نتائج القواعد وتخضع لنفس حل التعارض.
   */
  extraDetections?: Detection[];
}

export interface AnonymizeResult {
  text: string;
  detections: AppliedDetection[];
  counts: Partial<Record<EntityType, number>>;
}

/** أولوية الأنواع عند تداخل الاكتشافات (الأصغر يفوز). */
const PRIORITY: Record<EntityType, number> = {
  CUSTOM: 0,
  EMAIL: 1,
  IBAN: 2,
  CARD: 3,
  PHONE: 4,
  PASSPORT: 5,
  BANK_ACCOUNT: 6,
  NATIONAL_ID: 7,
  IQAMA: 7,
  DATE: 8,
  MONEY: 9,
  ADDRESS: 10,
  ORG: 11,
  PERSON: 12,
};

interface Span {
  start: number;
  end: number;
}

function overlaps(a: Span, b: Span): boolean {
  return a.start < b.end && b.start < a.end;
}

/** المواضع التي تحتوي رموزاً جاهزة (عند إعادة التجهيل) لا تُمسّ. */
function protectedSpans(text: string): Span[] {
  return [...text.matchAll(TOKEN_PATTERN)].map((m) => ({ start: m.index, end: m.index + m[0].length }));
}

/** يكتشف كل الكيانات الحساسة ويعيدها غير متداخلة ومرتبة حسب الموضع. */
export function detectEntities(text: string, options: Omit<AnonymizeOptions, 'vault'> = {}): Detection[] {
  const enabled = new Set(options.enabledTypes ?? DEFAULT_ENABLED_TYPES);
  const ctx = makeContext(text);
  let candidates: Detection[] = [];

  const ran = new Set<unknown>();
  for (const type of enabled) {
    const detector = RULE_DETECTORS[type];
    if (!detector || ran.has(detector)) continue;
    ran.add(detector);
    candidates.push(...detector(ctx));
  }
  if (enabled.has('PERSON')) {
    const names = [...detectArabicNames(text), ...detectEnglishNames(text)];
    candidates.push(...names, ...detectNameComponents(text, names.map((n) => n.value)));
  }
  if (enabled.has('CUSTOM') && options.customTerms?.length) {
    candidates.push(...detectCustomTerms(text, options.customTerms));
  }
  if (options.extraDetections) {
    candidates.push(
      ...options.extraDetections
        .filter((d) => d.start >= 0 && d.end <= text.length && d.end > d.start)
        .map((d) => ({ ...d, value: text.slice(d.start, d.end) })),
    );
  }
  candidates = candidates.filter((d) => enabled.has(d.type));

  candidates.sort(
    (a, b) => PRIORITY[a.type] - PRIORITY[b.type] || b.end - b.start - (a.end - a.start) || a.start - b.start,
  );

  const blocked = protectedSpans(text);
  const accepted: Detection[] = [];
  for (const cand of candidates) {
    if (blocked.some((s) => overlaps(s, cand))) continue;
    const clash = accepted.filter((a) => overlaps(a, cand));
    if (clash.length === 0) {
      accepted.push(cand);
      continue;
    }
    // العنوان الذي يحتوي كياناً أدق (هاتف، رمز...) يُقسَّم حوله بدلاً من إسقاطه.
    if (cand.type === 'ADDRESS') {
      for (const piece of subtract(cand, clash)) {
        const raw = text.slice(piece.start, piece.end);
        const lead = raw.length - raw.replace(/^[\s،,:-]+/u, '').length;
        const value = raw.slice(lead).replace(/[\s،,:-]+$/u, '');
        if (value.replace(/\s/g, '').length >= 3) {
          accepted.push({ ...cand, start: piece.start + lead, end: piece.start + lead + value.length, value });
        }
      }
    }
  }
  return accepted.sort((a, b) => a.start - b.start);
}

function subtract(span: Span, holes: Span[]): Span[] {
  const out: Span[] = [];
  let cursor = span.start;
  for (const h of [...holes].sort((a, b) => a.start - b.start)) {
    if (h.start > cursor) out.push({ start: cursor, end: Math.min(h.start, span.end) });
    cursor = Math.max(cursor, h.end);
  }
  if (cursor < span.end) out.push({ start: cursor, end: span.end });
  return out;
}

/**
 * تجهيل النص: استبدال كل كيان حساس برمز من القاموس.
 * يعمل محلياً بالكامل ولا يجري أي اتصال شبكي.
 */
export function anonymize(text: string, options: AnonymizeOptions): AnonymizeResult {
  const { vault } = options;
  vault.reserveFromText(text);
  const detections = detectEntities(text, options);

  const applied: AppliedDetection[] = [];
  const counts: Partial<Record<EntityType, number>> = {};
  let out = '';
  let cursor = 0;
  for (const d of detections) {
    const token = vault.tokenFor(d.type, d.value);
    out += text.slice(cursor, d.start) + token;
    cursor = d.end;
    applied.push({ ...d, token });
    counts[d.type] = (counts[d.type] ?? 0) + 1;
  }
  out += text.slice(cursor);
  return { text: out, detections: applied, counts };
}

/** تجهيل يدوي: يستبدل كل ورود لنص محدد داخل نص مجهّل برمز جديد. */
export function anonymizeSelection(text: string, selection: string, vault: TokenVault, type: EntityType = 'CUSTOM'): string {
  const value = selection.trim();
  // لا نجهّل تحديداً فارغاً أو تحديداً يقطع رمزاً موجوداً.
  if (value.length < 1 || /[[\]]/.test(value)) return text;
  const token = vault.tokenFor(type, value);
  return text.split(value).join(token);
}

/**
 * يطبّق عناصر اقترحها كاشف خارجي (النموذج اللغوي) على نص مجهّل مسبقاً:
 * كل ورود حرفي للعنصر يُستبدل برمز من القاموس نفسه. الرموز الموجودة لا تُمسّ.
 */
export function applySuggestedEntities(
  text: string,
  items: { text: string; type: EntityType }[],
  options: AnonymizeOptions,
): AnonymizeResult {
  const enabledTypes = [...new Set<EntityType>([...(options.enabledTypes ?? DEFAULT_ENABLED_TYPES), 'CUSTOM'])];
  return anonymize(text, { ...options, enabledTypes, extraDetections: detectLiteralTerms(text, items) });
}
