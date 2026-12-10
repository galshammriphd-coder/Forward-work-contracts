import {
  AR_AMBIGUOUS_NAMES,
  AR_FAMILY_NAMES,
  AR_FIRST_NAMES,
  AR_NAME_CONNECTORS,
  AR_NISBA_STOP,
  AR_ROLE_TRIGGERS,
  AR_ROLE_WORDS,
  AR_STOPWORDS,
  AR_STRONG_TITLES,
  AR_TITLE_ABBREVIATIONS,
  EN_AMBIGUOUS_NAMES,
  EN_FIRST_NAMES,
  EN_NAME_PARTICLES,
  EN_STOPWORDS,
} from './gazetteer';
import { normalizeArabicWord } from './normalize';
import type { Detection } from './types';

export interface Word {
  start: number;
  end: number;
  raw: string;
  norm: string;
}

const AR_WORD = /[ء-يٮ-ۓً-ْٰـ]+/g;
const SPACE_GAP = /^[ \t ]+$/;
const MAX_NAME_WORDS = 6;
/** أدوات يمكن أن يبدأ بها الاسم: عبد الله، أبو بكر، آل سعود. */
const AR_NAME_STARTERS = new Set(['عبد', 'ابو', 'ال']);
/** حروف الجر والعطف المتصلة: وخالد، لأحمد، بمحمد ... */
const AR_PREFIXES = ['ول', 'وب', 'فل', 'و', 'ف', 'ب', 'ل', 'ك'];

export function arabicWords(text: string): Word[] {
  const out: Word[] = [];
  for (const m of text.matchAll(AR_WORD)) {
    out.push({ start: m.index, end: m.index + m[0].length, raw: m[0], norm: normalizeArabicWord(m[0]) });
  }
  return out;
}

export function isArabicStopword(norm: string): boolean {
  if (AR_STOPWORDS.has(norm)) return true;
  return norm.length > 2 && norm[0] === 'و' && AR_STOPWORDS.has(norm.slice(1));
}

function isArFirstName(norm: string): boolean {
  if (AR_FIRST_NAMES.has(norm)) return true;
  // عبدالـ + اسم من أسماء الله الحسنى (عبدالرحمن، عبدالمحسن ...)
  return norm.length >= 7 && norm.startsWith('عبدال');
}

function isNisba(norm: string): boolean {
  return norm.length >= 5 && norm.startsWith('ال') && norm.endsWith('ي') && !AR_NISBA_STOP.has(norm);
}

/** يفصل حرف الجر/العطف المتصل إن كان ما بعده اسماً معروفاً. يعيد طول البادئة. */
function prefixLength(w: Word, test: (norm: string) => boolean): number {
  if (test(w.norm)) return 0;
  if (w.raw.length !== w.norm.length) return -1; // تشكيل: لا نغامر بحساب المواضع
  for (const p of AR_PREFIXES) {
    if (w.norm.length > p.length + 1 && w.norm.startsWith(p) && test(w.norm.slice(p.length))) {
      return p.length;
    }
  }
  return -1;
}

function gapIsSpace(text: string, a: Word, b: Word): boolean {
  return SPACE_GAP.test(text.slice(a.end, b.start));
}

interface NameSpan {
  start: number;
  end: number;
  wordCount: number;
  lastIndex: number;
  firstNorm: string;
}

/**
 * يحاول قراءة اسم يبدأ من الكلمة i.
 * strong: الكلمة مسبوقة بلقب قوي (الدكتور، السيد ...) فتُقبل ولو لم تكن في القائمة.
 */
function consumeArabicName(text: string, words: Word[], i: number, strong: boolean): NameSpan | null {
  const first = words[i];
  if (!first) return null;

  let offset = prefixLength(first, (n) => isArFirstName(n) || AR_NAME_STARTERS.has(n));
  let firstNorm = first.norm;
  if (offset > 0) firstNorm = first.norm.slice(offset);
  if (offset < 0) {
    const acceptable =
      strong &&
      first.norm.length >= 2 &&
      !isArabicStopword(first.norm) &&
      !AR_ROLE_WORDS.has(first.norm) &&
      !AR_STRONG_TITLES.has(first.norm) &&
      !AR_ROLE_TRIGGERS.has(first.norm) &&
      (!first.norm.startsWith('ال') || isNisba(first.norm) || AR_FAMILY_NAMES.has(first.norm));
    if (!acceptable) return null;
    offset = 0;
  }

  let last = i;
  let count = 1;
  let prevConnector = AR_NAME_CONNECTORS.has(firstNorm);
  let familySeen = false;

  for (let j = i + 1; j < words.length && count < MAX_NAME_WORDS; j++) {
    const w = words[j];
    if (!gapIsSpace(text, words[j - 1], w)) break;
    const n = w.norm;
    const isConnector = AR_NAME_CONNECTORS.has(n);
    let ok: boolean;
    if (prevConnector) {
      // بعد «بن / آل / عبد / أبو» تُقبل أي كلمة ليست أداة.
      ok = n === 'الله' || (!isArabicStopword(n) && n.length >= 2);
    } else if (isArabicStopword(n) || AR_ROLE_WORDS.has(n) || AR_STRONG_TITLES.has(n)) {
      ok = false;
    } else {
      const family = AR_FAMILY_NAMES.has(n) || isNisba(n);
      // بعد اسم العائلة لا يستمر الاسم إلا بأداة ربط (آل ...).
      ok = isConnector || (!familySeen && (isArFirstName(n) || family));
      if (ok && family) familySeen = true;
    }
    if (!ok) break;
    prevConnector = isConnector;
    last = j;
    count++;
  }

  // لا ينتهي الاسم بأداة ربط.
  while (last > i && AR_NAME_CONNECTORS.has(words[last].norm)) {
    last--;
    count--;
  }
  if (count === 1 && AR_NAME_CONNECTORS.has(firstNorm)) return null;

  return { start: first.start + offset, end: words[last].end, wordCount: count, lastIndex: last, firstNorm };
}

function isTitleAbbreviation(text: string, w: Word): boolean {
  if (!AR_TITLE_ABBREVIATIONS.has(w.norm)) return false;
  const next = text[w.end];
  if (next !== '.' && next !== '/') return false;
  const prev = text[w.start - 1];
  return prev === undefined || /[\s(«"'،,:؛-]/.test(prev);
}

function stripTitlePrefix(norm: string): string {
  // «للدكتور»، «والدكتور»، «بالأستاذ» ...
  if (norm.startsWith('لل')) return 'ال' + norm.slice(2);
  for (const p of ['وال', 'بال', 'فال', 'كال']) {
    if (norm.startsWith(p)) return norm.slice(1);
  }
  return norm;
}

export function detectArabicNames(text: string): Detection[] {
  const words = arabicWords(text);
  const out: Detection[] = [];

  let i = 0;
  while (i < words.length) {
    const w = words[i];
    const titleNorm = stripTitlePrefix(w.norm);
    const abbreviation = isTitleAbbreviation(text, w);
    const strong = AR_STRONG_TITLES.has(titleNorm) || abbreviation;
    const role = AR_ROLE_TRIGGERS.has(titleNorm);

    if ((strong || role) && words[i + 1]) {
      const gap = text.slice(w.end, words[i + 1].start);
      const gapOk = abbreviation ? /^[./][ \t ]*$/.test(gap) : /^[ \t ]*[:/]?[ \t ]+$/.test(gap);
      if (gapOk) {
        const span = consumeArabicName(text, words, i + 1, strong);
        if (span) {
          out.push(toDetection(text, span, strong ? 'ar-title' : 'ar-role', 'high'));
          i = span.lastIndex + 1;
          continue;
        }
      }
      if (strong && !role) {
        i++;
        continue;
      }
    }

    const span = consumeArabicName(text, words, i, false);
    if (span) {
      const single = span.wordCount === 1;
      if (!single || !AR_AMBIGUOUS_NAMES.has(span.firstNorm)) {
        out.push(toDetection(text, span, single ? 'ar-first-name' : 'ar-full-name', single ? 'medium' : 'high'));
        i = span.lastIndex + 1;
        continue;
      }
    }
    i++;
  }
  return out;
}

function toDetection(text: string, span: { start: number; end: number }, rule: string, confidence: Detection['confidence']): Detection {
  return { type: 'PERSON', start: span.start, end: span.end, value: text.slice(span.start, span.end), confidence, rule };
}

// ───────────────────────── الأسماء الإنجليزية ─────────────────────────

const EN_WORD = /[A-Za-z][A-Za-z]*(?:[-'’][A-Za-z]+)*/g;
const EN_TITLE = /^(?:Mr|Mrs|Ms|Miss|Dr|Prof|Eng|Sheikh|Sir|Madam|Mx)$/;

function isCapitalized(raw: string): boolean {
  return /^[A-Z]/.test(raw);
}

function titleCase(raw: string): string {
  return raw[0].toUpperCase() + raw.slice(1).toLowerCase();
}

function isEnFirstName(raw: string): boolean {
  if (!isCapitalized(raw)) return false;
  return EN_FIRST_NAMES.has(raw) || (raw === raw.toUpperCase() && raw.length > 2 && EN_FIRST_NAMES.has(titleCase(raw)));
}

export function detectEnglishNames(text: string): Detection[] {
  const words: Word[] = [];
  for (const m of text.matchAll(EN_WORD)) {
    words.push({ start: m.index, end: m.index + m[0].length, raw: m[0], norm: m[0] });
  }
  const out: Detection[] = [];

  const consume = (i: number, strong: boolean): NameSpan | null => {
    const first = words[i];
    if (!first || !isCapitalized(first.raw)) return null;
    if (EN_STOPWORDS.has(first.raw) || EN_STOPWORDS.has(titleCase(first.raw))) return null;
    if (!strong && !isEnFirstName(first.raw)) return null;
    let last = i;
    let count = 1;
    for (let j = i + 1; j < words.length && count < 5; j++) {
      const w = words[j];
      if (!SPACE_GAP.test(text.slice(words[j - 1].end, w.start))) break;
      const particle = EN_NAME_PARTICLES.has(w.raw);
      if (!particle && (!isCapitalized(w.raw) || EN_STOPWORDS.has(w.raw) || EN_STOPWORDS.has(titleCase(w.raw)))) break;
      if (!particle && w.raw.length < 2) break;
      last = j;
      count++;
    }
    while (last > i && EN_NAME_PARTICLES.has(words[last].raw)) {
      last--;
      count--;
    }
    return { start: first.start, end: words[last].end, wordCount: count, lastIndex: last, firstNorm: titleCase(first.raw) };
  };

  let i = 0;
  while (i < words.length) {
    const w = words[i];
    if (EN_TITLE.test(w.raw) && words[i + 1] && /^\.?[ \t ]+$/.test(text.slice(w.end, words[i + 1].start))) {
      const span = consume(i + 1, true);
      if (span) {
        out.push(toDetection(text, span, 'en-title', 'high'));
        i = span.lastIndex + 1;
        continue;
      }
    }
    const span = consume(i, false);
    if (span) {
      const single = span.wordCount === 1;
      if (!single || !EN_AMBIGUOUS_NAMES.has(span.firstNorm)) {
        out.push(toDetection(text, span, single ? 'en-first-name' : 'en-full-name', single ? 'medium' : 'high'));
        i = span.lastIndex + 1;
        continue;
      }
    }
    i++;
  }
  return out;
}

/**
 * مرور ثانٍ: مكوّنات الأسماء المكتشفة (مثل اسم العائلة) إذا وردت منفردة في مواضع أخرى.
 * الخطأ هنا في اتجاه الحماية الزائدة، وهو الاتجاه الآمن.
 */
export function detectNameComponents(text: string, names: string[]): Detection[] {
  const arParts = new Set<string>();
  const enParts = new Set<string>();
  for (const name of names) {
    const parts = name.split(/\s+/);
    if (parts.length < 2) continue;
    for (const p of parts) {
      if (/[A-Za-z]/.test(p)) {
        if (p.length >= 3 && !EN_NAME_PARTICLES.has(p)) enParts.add(p.toLowerCase());
      } else {
        const n = normalizeArabicWord(p);
        if (n.length >= 3 && !AR_NAME_CONNECTORS.has(n) && n !== 'الله') arParts.add(n);
      }
    }
  }
  const out: Detection[] = [];
  if (arParts.size) {
    for (const w of arabicWords(text)) {
      const offset = prefixLength(w, (n) => arParts.has(n));
      if (offset >= 0) {
        out.push({ type: 'PERSON', start: w.start + offset, end: w.end, value: text.slice(w.start + offset, w.end), confidence: 'medium', rule: 'name-component' });
      }
    }
  }
  if (enParts.size) {
    for (const m of text.matchAll(EN_WORD)) {
      if (isCapitalized(m[0]) && enParts.has(m[0].toLowerCase())) {
        out.push({ type: 'PERSON', start: m.index, end: m.index + m[0].length, value: m[0], confidence: 'medium', rule: 'name-component' });
      }
    }
  }
  return out;
}
