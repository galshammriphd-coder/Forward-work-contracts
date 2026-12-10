import { detectEntities } from './anonymizer';
import { latinizeDigits } from './normalize';
import { tokensIn } from './restorer';
import { TokenVault } from './tokenVault';
import { ENTITY_LABELS, type EntityType } from './types';

export interface ResidualWarning {
  kind: 'detector' | 'digits' | 'at-sign' | 'unknown-token';
  message: string;
  snippet: string;
}

export interface ResidualReport {
  /** رموز القيم الأصلية التي عادت للظهور حرفياً في النص (تمنع الإرسال). */
  leaks: string[];
  warnings: ResidualWarning[];
}

function containsValue(haystack: string, value: string): boolean {
  const v = value.trim();
  if (v.length < 3) {
    // القيم القصيرة جداً تُطابق ككلمة مستقلة فقط لتفادي الإنذارات الكاذبة.
    return v.length > 0 && new RegExp(`(?<![\\p{L}\\p{N}])${v.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\p{L}\\p{N}])`, 'u').test(haystack);
  }
  return haystack.includes(v);
}

/**
 * بوابة الأمان قبل الإرسال: هل تحتوي الحمولة الصادرة أي قيمة أصلية من القاموس؟
 * تُستدعى على النص النهائي الذي سيغادر المتصفح.
 */
export function findVaultLeaks(outgoing: string, vault: TokenVault): string[] {
  const haystack = latinizeDigits(outgoing);
  return vault
    .entries()
    .filter((e) => containsValue(haystack, latinizeDigits(e.value)))
    .map((e) => e.token);
}

/** فحص النص المجهّل بحثاً عن بيانات حساسة محتملة لم تُجهَّل. */
export function scanResidual(
  text: string,
  vault: TokenVault,
  options: { enabledTypes?: EntityType[]; customTerms?: string[] } = {},
): ResidualReport {
  const warnings: ResidualWarning[] = [];
  const snippetAround = (start: number, end: number) =>
    text.slice(Math.max(0, start - 12), Math.min(text.length, end + 12)).replace(/\s+/g, ' ');

  for (const d of detectEntities(text, options)) {
    warnings.push({ kind: 'detector', message: `${ENTITY_LABELS[d.type]} محتمل لم يُجهَّل`, snippet: snippetAround(d.start, d.end) });
  }

  const masked = latinizeDigits(text).replace(/\[[A-Z_]+_\d+\]/g, (m) => ' '.repeat(m.length));
  const covered = (i: number) => warnings.some((w) => w.kind === 'detector' && w.snippet.includes(text.slice(i, i + 4)));
  for (const m of masked.matchAll(/\d(?:[\s-]?\d){5,}/g)) {
    if (!covered(m.index)) {
      warnings.push({ kind: 'digits', message: 'سلسلة أرقام طويلة قد تكون معرّفاً شخصياً', snippet: snippetAround(m.index, m.index + m[0].length) });
    }
  }
  for (const m of masked.matchAll(/@/g)) {
    if (!covered(m.index)) {
      warnings.push({ kind: 'at-sign', message: 'علامة @ قد تدل على بريد أو معرّف حساب', snippet: snippetAround(m.index, m.index + 1) });
    }
  }
  for (const token of tokensIn(text)) {
    if (!vault.has(token)) {
      warnings.push({ kind: 'unknown-token', message: 'رمز غير موجود في القاموس ولن يُسترجع', snippet: token });
    }
  }

  return { leaks: findVaultLeaks(text, vault), warnings };
}
