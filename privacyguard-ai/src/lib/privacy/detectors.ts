import { AR_FIRST_NAMES } from './gazetteer';
import { arabicWords, isArabicStopword, type Word } from './names';
import { escapeRegExp, latinizeDigits } from './normalize';
import type { Confidence, Detection, EntityType } from './types';
import { isValidIban, isValidLuhn, isValidSaudiId } from './validators';

/**
 * كل الكاشفات تعمل على نسخة «scan» من النص حُوّلت أرقامها إلى لاتينية بنفس الطول،
 * فتبقى المواضع مطابقة للنص الأصلي، وتؤخذ القيمة دائماً من النص الأصلي.
 */
interface Ctx {
  text: string;
  scan: string;
}

type RuleDetector = (ctx: Ctx) => Detection[];

function hit(ctx: Ctx, type: EntityType, start: number, end: number, rule: string, confidence: Confidence = 'high'): Detection {
  return { type, start, end, value: ctx.text.slice(start, end), confidence, rule };
}

/** يطبق تعبيراً نمطياً؛ إن وُجدت مجموعة التقاط 1 فهي الكيان، وإلا المطابقة كاملة. */
function byRegex(
  ctx: Ctx,
  re: RegExp,
  type: EntityType,
  rule: string,
  opts: { confidence?: Confidence; accept?: (value: string) => boolean | Confidence } = {},
): Detection[] {
  const out: Detection[] = [];
  const flags = re.flags.includes('d') ? re.flags : re.flags + 'd';
  const g = new RegExp(re.source, flags.includes('g') ? flags : flags + 'g');
  for (const m of ctx.scan.matchAll(g)) {
    const [start, end] = (m.indices![1] ?? m.indices![0])!;
    if (end <= start) continue;
    let confidence = opts.confidence ?? 'high';
    if (opts.accept) {
      const verdict = opts.accept(ctx.scan.slice(start, end));
      if (verdict === false) continue;
      if (typeof verdict === 'string') confidence = verdict;
    }
    out.push(hit(ctx, type, start, end, rule, confidence));
  }
  return out;
}

// ───────────────────────── المعرّفات الرقمية ─────────────────────────

const detectSaudiIds: RuleDetector = (ctx) => {
  const out: Detection[] = [];
  for (const m of ctx.scan.matchAll(/(?<![\w+])[12]\d{9}(?![\d\w])/g)) {
    const type: EntityType = m[0][0] === '1' ? 'NATIONAL_ID' : 'IQAMA';
    out.push(hit(ctx, type, m.index, m.index + 10, 'saudi-id', isValidSaudiId(m[0]) ? 'high' : 'medium'));
  }
  return out;
};

const detectPassports: RuleDetector = (ctx) =>
  byRegex(
    ctx,
    /(?:جواز(?:\s+ال?سفر)?(?:\s+رقم)?|رقم\s+الجواز|passport(?:\s+(?:no\.?|number|#))?)\s*[:：#]?\s*([A-Z]{1,2}\d{6,8})(?![\w])/i,
    'PASSPORT',
    'passport-context',
  );

const detectPhones: RuleDetector = (ctx) => [
  // جوال سعودي بصيغة دولية: ‎+966 5X XXX XXXX / 009665XXXXXXXX / 9665XXXXXXXX
  ...byRegex(ctx, /(?<![\w+])(?:\+|00)?966[\s-]?\(?0?\)?[\s-]?5\d(?:[\s-]?\d){7}(?!\d)/, 'PHONE', 'sa-mobile-intl'),
  // جوال سعودي محلي: 05XXXXXXXX
  ...byRegex(ctx, /(?<![\w+])05\d(?:[\s-]?\d){7}(?!\d)/, 'PHONE', 'sa-mobile-local'),
  // هاتف ثابت سعودي: 011XXXXXXX أو ‎+966 11 XXX XXXX
  ...byRegex(ctx, /(?<![\w+])(?:(?:\+|00)966[\s-]?|0)1[1-7][\s-]?\d{3}[\s-]?\d{4}(?!\d)/, 'PHONE', 'sa-landline'),
  // أي رقم دولي يبدأ بـ +
  ...byRegex(ctx, /(?<![\w+])\+\d{1,3}[\s-]?\(?\d{1,4}\)?(?:[\s-]?\d){6,10}(?!\d)/, 'PHONE', 'intl-phone', { confidence: 'medium' }),
];

const detectEmails: RuleDetector = (ctx) =>
  byRegex(ctx, /[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+/, 'EMAIL', 'email');

const detectIbans: RuleDetector = (ctx) => [
  ...byRegex(ctx, /(?<![A-Za-z0-9])SA\d{2}(?:[\s-]?[A-Z0-9]{4}){5}(?![A-Za-z0-9])/i, 'IBAN', 'sa-iban', {
    accept: (v) => (isValidIban(v) ? 'high' : 'medium'),
  }),
  ...byRegex(ctx, /(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,3})?(?![A-Za-z0-9])/, 'IBAN', 'iban', {
    accept: (v) => isValidIban(v),
  }),
];

const detectCards: RuleDetector = (ctx) =>
  byRegex(ctx, /(?<![\w+])\d(?:[ -]?\d){12,18}(?![\d\w])/, 'CARD', 'card-luhn', { accept: (v) => isValidLuhn(v) });

const detectBankAccounts: RuleDetector = (ctx) =>
  byRegex(
    ctx,
    /(?:رقم\s+ال?حساب|الحساب\s+(?:البنكي|المصرفي|الجاري)|حساب(?:ه|ها|هم)?\s+(?:البنكي|المصرفي|الجاري)|ال?حساب\s+رقم|account\s*(?:number|no\.?|#)?|acct\.?|a\/c)(?:\s+(?:البنكي|المصرفي|الجاري|رقم|هو))*\s*[:：#-]?\s*(\d(?:[\s-]?\d){7,23})(?!\d)/i,
    'BANK_ACCOUNT',
    'bank-account-context',
  );

// ───────────────────────── التواريخ ─────────────────────────

const AR_MONTHS =
  'يناير|فبراير|مارس|أبريل|ابريل|إبريل|مايو|يونيو|يونيه|يوليو|يوليه|أغسطس|اغسطس|سبتمبر|أكتوبر|اكتوبر|نوفمبر|ديسمبر|' +
  'كانون\\s+الثاني|شباط|آذار|نيسان|أيار|حزيران|تموز|آب|أيلول|تشرين\\s+الأول|تشرين\\s+الثاني|كانون\\s+الأول|' +
  'محرم|صفر|ربيع\\s+الأول|ربيع\\s+الآخر|ربيع\\s+الثاني|جمادى\\s+الأولى|جمادى\\s+الآخرة|جمادى\\s+الثانية|رجب|شعبان|رمضان|شوال|' +
  'ذو\\s+القعدة|ذي\\s+القعدة|ذو\\s+الحجة|ذي\\s+الحجة';
const EN_MONTHS =
  'Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?';
const ERA = '(?:\\s*(?:هـ|ه(?![\\u0621-\\u064A])|م(?![\\u0621-\\u064A])|AH\\b|AD\\b))?';

function plausibleNumericDate(v: string): boolean {
  const parts = v.match(/\d+/g)?.map(Number) ?? [];
  if (parts.length < 3) return false;
  const [a, b, c] = parts;
  const yearFirst = String(parts[0]).length === 4;
  const [d, m] = yearFirst ? [c, b] : [a, b];
  // يوم/شهر أو شهر/يوم
  return (d >= 1 && d <= 31 && m >= 1 && m <= 12) || (m >= 1 && m <= 31 && d >= 1 && d <= 12);
}

const detectDates: RuleDetector = (ctx) => [
  ...byRegex(
    ctx,
    new RegExp(`(?<![\\d\\w/.-])(?:\\d{1,2}[/.-]\\d{1,2}[/.-]\\d{2,4}|\\d{4}[/.-]\\d{1,2}[/.-]\\d{1,2})(?![\\d/-])${ERA}`),
    'DATE',
    'numeric-date',
    { accept: plausibleNumericDate },
  ),
  ...byRegex(
    ctx,
    new RegExp(`(?<![\\d\\w])\\d{1,2}\\s+(?:من\\s+)?(?:شهر\\s+)?(?:${AR_MONTHS})(?![\\u0621-\\u064A])(?:\\s+(?:من\\s+)?(?:عام\\s+|سنة\\s+)?\\d{4})?${ERA}`),
    'DATE',
    'arabic-date',
  ),
  ...byRegex(ctx, new RegExp(`(?<![\\w])(?:${EN_MONTHS})\\.?\\s+\\d{1,2}(?:st|nd|rd|th)?,?\\s+\\d{4}(?!\\d)`), 'DATE', 'english-date'),
  ...byRegex(ctx, new RegExp(`(?<![\\w])\\d{1,2}(?:st|nd|rd|th)?\\s+(?:of\\s+)?(?:${EN_MONTHS})\\.?,?\\s+\\d{4}(?!\\d)`), 'DATE', 'english-date'),
];

// ───────────────────────── العناوين ─────────────────────────

const STREET_TRIGGERS = new Set(['شارع', 'بشارع', 'طريق', 'بطريق', 'حي', 'بحي', 'جادة', 'زقاق', 'ممر']);

function walkArabicPlace(ctx: Ctx, words: Word[], i: number): Detection | null {
  const trigger = words[i];
  const base = trigger.norm.replace(/^ب/, '');
  const first = words[i + 1];
  if (!first || !/^[ \t ]+$/.test(ctx.text.slice(trigger.end, first.start))) return null;
  if (isArabicStopword(first.norm)) return null;
  // «حي» و«طريق» كلمتان شائعتان بمعانٍ أخرى؛ نشترط اسماً معرّفاً بعدهما.
  if ((base === 'حي' || base === 'طريق') && !first.norm.startsWith('ال')) return null;
  if (base === 'طريق' && words[i - 1]?.norm === 'عن') return null;

  const CONNECTORS = ['بن', 'بنت', 'ال', 'عبد', 'ابو'];
  const HONORIFICS = ['الملك', 'الامير', 'الاميرة', 'الامام', 'الشيخ'];
  let last = i + 1;
  for (let j = i + 2; j < words.length && j - i <= 5; j++) {
    const w = words[j];
    const prev = words[j - 1];
    if (!/^[ \t\u00A0]+$/.test(ctx.text.slice(prev.end, w.start))) break;
    if (isArabicStopword(w.norm) || STREET_TRIGGERS.has(w.norm)) break;
    if (/^(?:بال|لل|وال|فال)/.test(w.norm)) break;
    const ok =
      w.norm.startsWith('ال') ||
      CONNECTORS.includes(w.norm) ||
      CONNECTORS.includes(prev.norm) ||
      HONORIFICS.includes(prev.norm) ||
      AR_FIRST_NAMES.has(w.norm) ||
      w.norm.startsWith('عبدال');
    if (!ok) break;
    last = j;
  }
  const start = trigger.norm.startsWith('ب') && trigger.raw.length === trigger.norm.length ? trigger.start + 1 : trigger.start;
  return hit(ctx, 'ADDRESS', start, words[last].end, 'ar-street', 'medium');
}

const detectAddresses: RuleDetector = (ctx) => {
  const out: Detection[] = [
    // سطر عنوان مُعنون: «العنوان: ...» حتى نهاية الجملة
    ...byRegex(
      ctx,
      /(?:العنوان(?:\s+(?:الوطني|السكني|البريدي))?|عنوان\s+(?:السكن|المنزل|الإقامة)|مقر\s+(?:الإقامة|السكن)|(?<![A-Za-z])address)\s*[:：]\s*((?:ص\.\s?ب\.?|(?!\.(?:\s|$))[^\n;؛])+)/im,
      'ADDRESS',
      'labeled-address',
    ),
    ...byRegex(ctx, /(?:ص\.?\s?ب\.?|صندوق\s+(?:ال)?بريد|P\.?\s?O\.?\s?Box)\s*[:：]?\s*\d{1,7}(?!\d)/i, 'ADDRESS', 'po-box'),
    ...byRegex(ctx, /(?:الرمز\s+البريد[يى]|postal\s+code|zip(?:\s+code)?)\s*[:：]?\s*\d{5}(?:-\d{4})?(?!\d)/i, 'ADDRESS', 'postal-code'),
    ...byRegex(ctx, /(?<![؀-ۿ])(?:مبنى|عمارة|فيلا|شقة|منزل|بناية|الدور|وحدة)\s+(?:رقم\s+)?\d{1,5}(?!\d)/, 'ADDRESS', 'building-number', { confidence: 'medium' }),
    // العنوان الوطني المختصر: أربعة أحرف وأربعة أرقام (RRRD2929)
    ...byRegex(ctx, /(?<![A-Za-z0-9])[A-Z]{4}\d{4}(?![A-Za-z0-9])/, 'ADDRESS', 'sa-short-address', { confidence: 'medium' }),
    ...byRegex(
      ctx,
      /(?<![\w])(?:\d{1,5}\s+)?(?:[A-Z][a-z]+\.?\s+){1,4}(?:Street|St\.|Road|Rd\.|Avenue|Ave\.|Boulevard|Blvd\.|Lane|Drive|District)(?![A-Za-z])/,
      'ADDRESS',
      'en-street',
      { confidence: 'medium' },
    ),
  ];
  const words = arabicWords(ctx.text);
  for (let i = 0; i < words.length; i++) {
    if (STREET_TRIGGERS.has(words[i].norm)) {
      const d = walkArabicPlace(ctx, words, i);
      if (d) out.push(d);
    }
  }
  // تنظيف أطراف العناوين المُعنونة من الفراغات وعلامات الترقيم.
  for (const d of out) {
    const trimmed = d.value.replace(/[\s،,.]+$/u, '');
    d.end -= d.value.length - trimmed.length;
    d.value = trimmed;
  }
  return out.filter((d) => d.value.trim().length >= 3);
};

// ───────────────────────── الجهات والمبالغ (اختيارية) ─────────────────────────

const ORG_TRIGGERS = new Set(['شركة', 'مؤسسة', 'وزارة', 'جامعة', 'هيئة', 'بنك', 'مصرف', 'مستشفى', 'جمعية', 'مجموعة', 'كلية', 'معهد', 'أمانة', 'امانة', 'مصنع']);

const detectOrgs: RuleDetector = (ctx) => {
  const out: Detection[] = [];
  const words = arabicWords(ctx.text);
  for (let i = 0; i < words.length; i++) {
    const norm = words[i].norm;
    const stripped = /^[بلو]/.test(norm) && ORG_TRIGGERS.has(norm.slice(1)) ? 1 : ORG_TRIGGERS.has(norm) ? 0 : -1;
    if (stripped < 0) continue;
    let last = i;
    for (let j = i + 1; j < words.length && j - i <= 4; j++) {
      const w = words[j];
      if (!/^[ \t ]+$/.test(ctx.text.slice(words[j - 1].end, w.start))) break;
      if (isArabicStopword(w.norm) || /^(?:بال|وال|فال)/.test(w.norm)) break;
      const prev = words[j - 1].norm;
      const ok = j === i + 1 || /^(?:ال|لل)/.test(w.norm) || ['الملك', 'الامير', 'الاميرة', 'الامام'].includes(prev) || AR_FIRST_NAMES.has(w.norm) || ['بن', 'بنت', 'عبد'].includes(prev) || ['بن', 'بنت', 'عبد'].includes(w.norm);
      if (!ok) break;
      last = j;
    }
    if (last > i) out.push(hit(ctx, 'ORG', words[i].start + stripped, words[last].end, 'ar-org', 'medium'));
  }
  out.push(
    ...byRegex(
      ctx,
      /(?<![\w])(?:[A-Z][\w&-]*\s+){1,4}(?:Company|Co\.|Corp(?:oration)?\.?|Inc\.?|Ltd\.?|LLC|University|Bank|Group|Authority|Hospital|Institute)(?![A-Za-z])/,
      'ORG',
      'en-org',
      { confidence: 'medium' },
    ),
    ...byRegex(ctx, /(?<![\w])(?:Ministry|University|Bank|Institute|College)\s+of\s+(?:[A-Z][\w-]*\s?){1,3}/, 'ORG', 'en-org-of', { confidence: 'medium' }),
  );
  for (const d of out) {
    const trimmed = d.value.trimEnd();
    d.end -= d.value.length - trimmed.length;
    d.value = trimmed;
  }
  return out;
};

const CURRENCY = 'ريال(?:\\s+سعودي)?|ريالاً|ريالا|ر\\.\\s?س\\.?|دولار(?:\\s+أمريكي)?|درهم|دينار|يورو|جنيه|SAR|SR|USD|EUR|AED|GBP';
const AMOUNT = '\\d[\\d,٬]*(?:[.٫]\\d+)?(?:\\s*(?:ألف|الف|مليون|مليار))?';

const detectMoney: RuleDetector = (ctx) => [
  ...byRegex(ctx, new RegExp(`(?<![\\d\\w])${AMOUNT}\\s*(?:${CURRENCY})(?![A-Za-z\\u0621-\\u064A])`), 'MONEY', 'amount-currency'),
  ...byRegex(ctx, new RegExp(`(?<![\\w])(?:SAR|SR|USD|EUR|AED|GBP|[$€£])\\s?${AMOUNT}`), 'MONEY', 'currency-amount'),
];

// ───────────────────────── مصطلحات المستخدم ─────────────────────────

export function detectCustomTerms(text: string, terms: string[]): Detection[] {
  const out: Detection[] = [];
  const unique = [...new Set(terms.map((t) => t.trim()).filter((t) => t.length >= 2))].sort((a, b) => b.length - a.length);
  for (const term of unique) {
    const edgeStart = /^[\p{L}\p{N}]/u.test(term) ? '(?<![\\p{L}\\p{N}])' : '';
    const edgeEnd = /[\p{L}\p{N}]$/u.test(term) ? '(?![\\p{L}\\p{N}])' : '';
    const re = new RegExp(edgeStart + escapeRegExp(term).replace(/\s+/g, '\\s+') + edgeEnd, 'giu');
    for (const m of text.matchAll(re)) {
      out.push({ type: 'CUSTOM', start: m.index, end: m.index + m[0].length, value: m[0], confidence: 'high', rule: 'custom-term' });
    }
  }
  return out;
}

/** كل مواضع ورود عناصر محددة حرفياً (مثل ما يقترحه النموذج اللغوي) بأنواعها. */
export function detectLiteralTerms(text: string, items: { text: string; type: EntityType }[], rule = 'llm'): Detection[] {
  const out: Detection[] = [];
  for (const item of items) {
    for (const d of detectCustomTerms(text, [item.text])) out.push({ ...d, type: item.type, confidence: 'medium', rule });
  }
  return out;
}

export const RULE_DETECTORS: Partial<Record<EntityType, RuleDetector>> = {
  NATIONAL_ID: detectSaudiIds,
  IQAMA: detectSaudiIds,
  PASSPORT: detectPassports,
  PHONE: detectPhones,
  EMAIL: detectEmails,
  IBAN: detectIbans,
  CARD: detectCards,
  BANK_ACCOUNT: detectBankAccounts,
  DATE: detectDates,
  ADDRESS: detectAddresses,
  ORG: detectOrgs,
  MONEY: detectMoney,
};

export function makeContext(text: string): Ctx {
  return { text, scan: latinizeDigits(text) };
}
