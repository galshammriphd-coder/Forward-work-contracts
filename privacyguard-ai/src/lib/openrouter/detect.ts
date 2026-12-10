/**
 * الاكتشاف بمساعدة النموذج اللغوي (مرحلة ثانية اختيارية بعد التجهيل المحلي).
 *
 * يُرسل إلى النموذج النص «بعد» التجهيل المحلي، لا النص الأصلي: ما التقطته القواعد
 * المحلية يكون قد استُبدل برموز، فيرى النموذج فقط ما فات تلك القواعد ويدلّ عليه.
 */
import { ENTITY_TYPES, type EntityType } from '../privacy/types';
import type { ChatRequestBody } from './client';

export const DETECTION_SYSTEM_PROMPT = [
  'You are a personal-data (PII) detection engine for Arabic and English documents.',
  'The text was already partially pseudonymized: placeholders such as [PERSON_001] or [PHONE_002] are safe. Ignore them and never output them.',
  'Find every REMAINING piece of personal or sensitive data that a rule-based detector missed.',
  'Return ONLY a JSON object of this shape: {"entities":[{"text":"...","type":"..."}]}',
  'Rules:',
  '1. "text" must be an exact substring copied verbatim from the input (same spelling, diacritics, digits and spacing).',
  '2. Use the shortest span that identifies the item: a name without its title (no "الدكتور", "Mr."), a number without its label.',
  '3. Do not list generic words, job titles on their own, common nouns, or country and city names on their own.',
  '4. List each distinct item once.',
  '5. If nothing remains, return {"entities":[]}.',
].join('\n');

const TYPE_HINTS: Partial<Record<EntityType, string>> = {
  PERSON: 'person name, nickname or family name',
  NATIONAL_ID: 'national identity number',
  IQAMA: 'residence permit (iqama) number',
  PASSPORT: 'passport number',
  PHONE: 'phone or mobile number',
  EMAIL: 'email address',
  IBAN: 'IBAN',
  BANK_ACCOUNT: 'bank account number',
  CARD: 'payment card number',
  DATE: 'personal date such as a birth date',
  ADDRESS: 'street address, district, building, postal code or P.O. box',
  ORG: 'organization or company name',
  MONEY: 'monetary amount',
};

export function buildDetectionRequest(input: { model: string; anonymizedText: string; enabledTypes: EntityType[]; denyDataCollection?: boolean }): ChatRequestBody {
  const types = input.enabledTypes.filter((t) => TYPE_HINTS[t]);
  const typeList = types.map((t) => `- ${t}: ${TYPE_HINTS[t]}`).join('\n');
  const body: ChatRequestBody = {
    model: input.model,
    temperature: 0,
    response_format: { type: 'json_object' },
    messages: [
      {
        role: 'system',
        content: `${DETECTION_SYSTEM_PROMPT}\nAllowed values for "type":\n${typeList}\n- OTHER: any other identifier or secret that points to a specific person (employee number, file number, licence plate, username, medical record number)`,
      },
      { role: 'user', content: `<text>\n${input.anonymizedText}\n</text>` },
    ],
  };
  if (input.denyDataCollection) body.provider = { data_collection: 'deny' };
  return body;
}

export interface SuggestedEntity {
  text: string;
  type: EntityType;
}

const MAX_ENTITIES = 300;
const MAX_LENGTH = 160;

/**
 * يحلّل رد النموذج ويتحقق منه. رد النموذج مدخل غير موثوق، لذا:
 * - لا يُقبل إلا ما هو نص فرعي حرفي من النص المُرسل (فلا أثر للهلوسة).
 * - تُرفض العناصر التي تمسّ الرموز، والقصيرة جداً، والطويلة جداً.
 * - الأنواع التي عطّلها المستخدم تُهمل.
 */
export function parseDetectionResponse(content: string, sourceText: string, enabledTypes: EntityType[]): SuggestedEntity[] {
  const start = content.indexOf('{');
  const end = content.lastIndexOf('}');
  if (start < 0 || end <= start) return [];
  let parsed: unknown;
  try {
    parsed = JSON.parse(content.slice(start, end + 1));
  } catch {
    return [];
  }
  const list = (parsed as { entities?: unknown } | null)?.entities;
  if (!Array.isArray(list)) return [];

  const enabled = new Set(enabledTypes);
  const seen = new Set<string>();
  const out: SuggestedEntity[] = [];
  for (const item of list.slice(0, MAX_ENTITIES * 2)) {
    const rawText = (item as { text?: unknown } | null)?.text;
    const rawType = (item as { type?: unknown } | null)?.type;
    if (typeof rawText !== 'string') continue;
    const text = rawText.trim();
    if (text.length < 2 || text.length > MAX_LENGTH || /[[\]]/.test(text)) continue;
    if (!/[\p{L}\p{N}]/u.test(text) || !sourceText.includes(text)) continue;

    const upper = typeof rawType === 'string' ? rawType.trim().toUpperCase() : 'OTHER';
    const type: EntityType = (ENTITY_TYPES as readonly string[]).includes(upper) && upper !== 'CUSTOM' ? (upper as EntityType) : 'CUSTOM';
    if (type !== 'CUSTOM' && !enabled.has(type)) continue;
    if (seen.has(text)) continue;
    seen.add(text);
    out.push({ text, type });
    if (out.length >= MAX_ENTITIES) break;
  }
  return out;
}
