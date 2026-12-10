import { latinizeDigits } from './normalize';
import { formatToken, TokenVault } from './tokenVault';
import { ENTITY_TYPES, type EntityType } from './types';

export interface RestoreReport {
  /** النص بعد إعادة القيم الأصلية. */
  text: string;
  /** عدد مرات الاسترجاع لكل رمز. */
  restored: Record<string, number>;
  restoredCount: number;
  /** رموز موجودة في القاموس ولم ترد في النص (حذفها النموذج أو لم يستخدمها). لا تُدرج قيمها. */
  missing: string[];
  /** رموز وردت في النص وليست في القاموس (اختلقها النموذج أو حرّفها). تُترك كما هي. */
  unknown: string[];
}

const TYPES = ENTITY_TYPES.join('|');
const TYPE_BODY = TYPES.replace(/_/g, '(?:\\\\?_|[ -])');

/**
 * رمز بين أقواس مع تسامح محدود مع تشويهات النماذج الشائعة:
 * [person_1]، [ PERSON_001 ]، \[PERSON\_001\]، 【PERSON_001】، [PERSON_٠٠١]
 */
const BRACKETED = new RegExp(
  `\\\\?[\\[【［]\\s*(${TYPE_BODY})(?:\\\\?_|[ -])?([0-9\\u0660-\\u0669\\u06F0-\\u06F9]{1,6})\\s*\\\\?[\\]】］]`,
  'gi',
);
/** رمز بلا أقواس بالصيغة القياسية تماماً: PERSON_001 */
const BARE = new RegExp(`(?<![A-Za-z0-9_\\[])(${TYPES})_(\\d{3,6})(?![A-Za-z0-9_\\]])`, 'g');

function canonicalToken(rawType: string, rawNumber: string): string {
  const type = rawType.replace(/\\/g, '').replace(/[ -]/g, '_').toUpperCase() as EntityType;
  return formatToken(type, parseInt(latinizeDigits(rawNumber), 10));
}

/**
 * استرجاع القيم الأصلية محلياً.
 *
 * - مرور واحد على النص: القيم المُدرجة لا يُعاد فحصها، فلا استبدال متسلسل.
 * - لا يُستبدل إلا رمز موجود في القاموس. الرمز المجهول يبقى كما هو ويُبلَّغ عنه.
 * - الرمز الذي حذفه النموذج لا تُدرج قيمته في أي مكان.
 */
export function restore(text: string, vault: TokenVault, expectedTokens?: Iterable<string>): RestoreReport {
  const restored: Record<string, number> = {};
  const unknown = new Set<string>();
  let restoredCount = 0;

  const swap = (match: string, rawType: string, rawNumber: string): string => {
    const token = canonicalToken(rawType, rawNumber);
    const value = vault.resolve(token);
    if (value === undefined) {
      unknown.add(match);
      return match;
    }
    restored[token] = (restored[token] ?? 0) + 1;
    restoredCount++;
    return value;
  };

  // دمج النمطين في مرور واحد حتى لا تُفحص القيم المسترجعة مرة ثانية.
  const combined = new RegExp(`${BRACKETED.source}|${BARE.source}`, 'gi');
  const out = text.replace(combined, (match, t1?: string, n1?: string, t2?: string, n2?: string) => {
    if (t1 !== undefined && n1 !== undefined) return swap(match, t1, n1);
    // النمط بلا أقواس حساس لحالة الأحرف عمداً.
    if (t2 !== undefined && n2 !== undefined && t2 === t2.toUpperCase()) return swap(match, t2, n2);
    return match;
  });

  const expected = expectedTokens ? [...new Set(expectedTokens)] : vault.entries().map((e) => e.token);
  const missing = expected.filter((t) => vault.has(t) && !restored[t]);

  return { text: out, restored, restoredCount, missing, unknown: [...unknown] };
}

/** الرموز القياسية الواردة في نص ما. */
export function tokensIn(text: string): string[] {
  const re = new RegExp(`\\[(?:${TYPES})_\\d{3,}\\]`, 'g');
  return [...new Set(text.match(re) ?? [])];
}
