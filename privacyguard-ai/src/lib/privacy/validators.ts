import { digitsOnly, latinizeDigits } from './normalize';

/**
 * التحقق من خانة الاختبار لرقم الهوية الوطنية/الإقامة السعودية (خوارزمية شبيهة بـ Luhn).
 * الرقم 10 خانات ويبدأ بـ 1 (مواطن) أو 2 (مقيم).
 */
export function isValidSaudiId(value: string): boolean {
  const d = digitsOnly(value);
  if (!/^[12]\d{9}$/.test(d)) return false;
  let sum = 0;
  for (let i = 0; i < 10; i++) {
    const n = d.charCodeAt(i) - 48;
    if (i % 2 === 0) {
      const doubled = n * 2;
      sum += doubled > 9 ? doubled - 9 : doubled;
    } else {
      sum += n;
    }
  }
  return sum % 10 === 0;
}

export function saudiIdKind(value: string): 'NATIONAL_ID' | 'IQAMA' | null {
  const d = digitsOnly(value);
  if (!/^[12]\d{9}$/.test(d)) return null;
  return d[0] === '1' ? 'NATIONAL_ID' : 'IQAMA';
}

/** خوارزمية Luhn لأرقام البطاقات البنكية. */
export function isValidLuhn(value: string): boolean {
  const d = digitsOnly(value);
  if (d.length < 13 || d.length > 19) return false;
  let sum = 0;
  let double = false;
  for (let i = d.length - 1; i >= 0; i--) {
    let n = d.charCodeAt(i) - 48;
    if (double) {
      n *= 2;
      if (n > 9) n -= 9;
    }
    sum += n;
    double = !double;
  }
  return sum % 10 === 0;
}

/** التحقق من IBAN وفق ISO 13616 (باقي القسمة على 97 يساوي 1). */
export function isValidIban(value: string): boolean {
  const iban = latinizeDigits(value).replace(/[^A-Za-z0-9]/g, '').toUpperCase();
  if (!/^[A-Z]{2}\d{2}[A-Z0-9]{10,30}$/.test(iban)) return false;
  if (iban.startsWith('SA') && iban.length !== 24) return false;
  const rearranged = iban.slice(4) + iban.slice(0, 4);
  let remainder = 0;
  for (const ch of rearranged) {
    const code = ch.charCodeAt(0);
    const chunk = code >= 65 ? String(code - 55) : ch;
    for (const digit of chunk) {
      remainder = (remainder * 10 + (digit.charCodeAt(0) - 48)) % 97;
    }
  }
  return remainder === 1;
}
