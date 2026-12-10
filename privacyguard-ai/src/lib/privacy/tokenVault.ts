import { canonicalKey } from './normalize';
import { ENTITY_TYPES, type EntityType } from './types';

export interface VaultEntry {
  token: string;
  type: EntityType;
  value: string;
}

/** الصيغة القياسية للرمز: [TYPE_001] */
export const TOKEN_PATTERN = new RegExp(`\\[(${ENTITY_TYPES.join('|')})_(\\d{3,})\\]`, 'g');

export function formatToken(type: EntityType, index: number): string {
  return `[${type}_${String(index).padStart(3, '0')}]`;
}

/**
 * قاموس الاسترجاع: يربط الرموز بالقيم الأصلية.
 *
 * - يعيش في ذاكرة المتصفح فقط (لا تخزين دائم ولا إرسال عبر الشبكة).
 * - الحقول خاصة (#private) فلا تظهر عند التعداد أو التسلسل.
 * - toJSON / toString يعيدان نصاً محجوباً حتى لا يتسرب القاموس عرضاً
 *   عبر JSON.stringify أو console.log أو جسم طلب HTTP.
 */
export class TokenVault {
  #tokenToEntry = new Map<string, VaultEntry>();
  #keyToToken = new Map<string, string>();
  #counters = new Map<EntityType, number>();
  #reserved = new Set<string>();

  /** حجز الرموز الموجودة حرفياً في النص المصدر حتى لا يُعاد استخدامها. */
  reserveFromText(text: string): void {
    for (const m of text.matchAll(TOKEN_PATTERN)) {
      if (!this.#tokenToEntry.has(m[0])) this.#reserved.add(m[0]);
    }
  }

  /** يعيد الرمز المرتبط بالقيمة، وينشئ رمزاً جديداً إن لم توجد. القيمة نفسها ← الرمز نفسه دائماً. */
  tokenFor(type: EntityType, value: string): string {
    const key = `${type}\u0000${canonicalKey(type, value)}`;
    const existing = this.#keyToToken.get(key);
    if (existing) return existing;

    let index = this.#counters.get(type) ?? 0;
    let token: string;
    do {
      index += 1;
      token = formatToken(type, index);
    } while (this.#reserved.has(token) || this.#tokenToEntry.has(token));
    this.#counters.set(type, index);

    this.#keyToToken.set(key, token);
    this.#tokenToEntry.set(token, { token, type, value });
    return token;
  }

  resolve(token: string): string | undefined {
    return this.#tokenToEntry.get(token)?.value;
  }

  has(token: string): boolean {
    return this.#tokenToEntry.has(token);
  }

  entries(): VaultEntry[] {
    return [...this.#tokenToEntry.values()].map((e) => ({ ...e }));
  }

  get size(): number {
    return this.#tokenToEntry.size;
  }

  /** إتلاف القاموس: بعد الاستدعاء لا يمكن استرجاع أي قيمة أصلية. */
  clear(): void {
    this.#tokenToEntry.clear();
    this.#keyToToken.clear();
    this.#counters.clear();
    this.#reserved.clear();
  }

  toJSON(): string {
    return '[TokenVault: محجوب]';
  }

  toString(): string {
    return '[TokenVault: محجوب]';
  }
}
