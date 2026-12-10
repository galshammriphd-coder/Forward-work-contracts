/** أنواع الكيانات الحساسة التي يدعمها المحرك. */
export const ENTITY_TYPES = [
  'PERSON',
  'NATIONAL_ID',
  'IQAMA',
  'PASSPORT',
  'PHONE',
  'EMAIL',
  'IBAN',
  'BANK_ACCOUNT',
  'CARD',
  'DATE',
  'ADDRESS',
  'ORG',
  'MONEY',
  'CUSTOM',
] as const;

export type EntityType = (typeof ENTITY_TYPES)[number];

export type Confidence = 'high' | 'medium' | 'low';

/** نتيجة اكتشاف واحدة: موضع داخل النص الأصلي [start, end). */
export interface Detection {
  type: EntityType;
  start: number;
  end: number;
  value: string;
  confidence: Confidence;
  /** اسم القاعدة التي اكتشفت الكيان (لأغراض التشخيص فقط، لا يحتوي بيانات). */
  rule: string;
}

export interface AppliedDetection extends Detection {
  token: string;
}

export const ENTITY_LABELS: Record<EntityType, string> = {
  PERSON: 'اسم شخص',
  NATIONAL_ID: 'هوية وطنية',
  IQAMA: 'رقم إقامة',
  PASSPORT: 'جواز سفر',
  PHONE: 'رقم هاتف',
  EMAIL: 'بريد إلكتروني',
  IBAN: 'آيبان',
  BANK_ACCOUNT: 'حساب بنكي',
  CARD: 'بطاقة بنكية',
  DATE: 'تاريخ',
  ADDRESS: 'عنوان',
  ORG: 'جهة',
  MONEY: 'مبلغ مالي',
  CUSTOM: 'مخصص',
};

/** الأنواع المفعّلة افتراضياً (الجهات والمبالغ اختيارية لأنها غالباً لازمة لفهم النص). */
export const DEFAULT_ENABLED_TYPES: EntityType[] = [
  'PERSON',
  'NATIONAL_ID',
  'IQAMA',
  'PASSPORT',
  'PHONE',
  'EMAIL',
  'IBAN',
  'BANK_ACCOUNT',
  'CARD',
  'DATE',
  'ADDRESS',
  'CUSTOM',
];
