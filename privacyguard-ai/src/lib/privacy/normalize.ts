import type { EntityType } from './types';

const ARABIC_INDIC_ZERO = 0x0660;
const PERSIAN_ZERO = 0x06f0;

/**
 * تحويل الأرقام الهندية (٠-٩) والفارسية (۰-۹) إلى أرقام لاتينية.
 * التحويل حرف مقابل حرف، فيبقى طول النص ومواضع الأحرف كما هي.
 */
export function latinizeDigits(text: string): string {
  return text.replace(/[٠-٩۰-۹]/g, (ch) => {
    const code = ch.charCodeAt(0);
    const base = code >= PERSIAN_ZERO ? PERSIAN_ZERO : ARABIC_INDIC_ZERO;
    return String.fromCharCode(48 + (code - base));
  });
}

/** إزالة التشكيل والتطويل وتوحيد أشكال الألف (للمطابقة فقط، لا للمواضع). */
export function normalizeArabicWord(word: string): string {
  return word
    .replace(/[ً-ْٰـ]/g, '')
    .replace(/[أإآٱ]/g, 'ا');
}

export function digitsOnly(value: string): string {
  return latinizeDigits(value).replace(/\D/g, '');
}

/**
 * مفتاح قانوني للقيمة: يحدد متى تُعدّ قيمتان «القيمة نفسها» فتحصلان على الرمز نفسه.
 * التوحيد محافظ عمداً (فراغات، حالة الأحرف، التشكيل، أشكال الألف) حتى يعيد
 * الاسترجاع النص كما كُتب تقريباً حرفياً. الصيغ المختلفة للرقم نفسه
 * (0551234567 و ‎+966 55 123 4567) تحصل على رموز مختلفة ليعود كلٌّ منها بصيغته.
 */
export function canonicalKey(_type: EntityType, value: string): string {
  return normalizeArabicWord(value).replace(/\s+/g, ' ').trim().toLowerCase();
}

export function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}
