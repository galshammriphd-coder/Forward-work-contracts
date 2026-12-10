import { describe, expect, it } from 'vitest';
import { anonymize, anonymizeSelection, restore, scanResidual, findVaultLeaks, tokensIn, TokenVault } from '../src/lib/privacy';
import { SAMPLE_AR, SAMPLE_MIXED, SAMPLE_SECRETS } from './fixtures';

describe('7. تجهيل البيانات', () => {
  it('يطابق المثال المرجعي في المواصفات', () => {
    const vault = new TokenVault();
    const { text } = anonymize(SAMPLE_AR, { vault });
    expect(text).toBe(
      'أوصى الدكتور [PERSON_001]، صاحب الهوية الوطنية [NATIONAL_ID_001]، بالتواصل مع الموظف [PERSON_002] عبر البريد [EMAIL_001].',
    );
    expect(Object.fromEntries(vault.entries().map((e) => [e.token, e.value]))).toEqual({
      '[PERSON_001]': 'أحمد محمد الشمري',
      '[PERSON_002]': 'خالد',
      '[NATIONAL_ID_001]': '1023456789',
      '[EMAIL_001]': 'khalid@example.com',
    });
  });

  it('لا يُبقي أي قيمة حساسة في النص المجهّل', () => {
    const vault = new TokenVault();
    const { text } = anonymize(SAMPLE_MIXED, { vault });
    for (const secret of SAMPLE_SECRETS) expect(text).not.toContain(secret);
    expect(findVaultLeaks(text, vault)).toEqual([]);
  });

  it('يحترم الأنواع التي عطّلها المستخدم', () => {
    const vault = new TokenVault();
    const { text } = anonymize(SAMPLE_AR, { vault, enabledTypes: ['EMAIL'] });
    expect(text).toContain('أحمد محمد الشمري');
    expect(text).toContain('[EMAIL_001]');
  });

  it('يعيد إحصاءً بعدد الكيانات لكل نوع', () => {
    const { counts } = anonymize(SAMPLE_AR, { vault: new TokenVault() });
    expect(counts).toEqual({ PERSON: 2, NATIONAL_ID: 1, EMAIL: 1 });
  });
});

describe('6. معالجة البيانات المكررة والاتساق', () => {
  it('يستخدم الرمز نفسه للاسم المكرر خمس مرات', () => {
    const vault = new TokenVault();
    const text = Array.from({ length: 5 }, (_, i) => `البند ${i + 1}: وافق أحمد محمد على المقترح.`).join('\n');
    const result = anonymize(text, { vault });
    expect(result.text.match(/\[PERSON_001\]/g)).toHaveLength(5);
    expect(vault.size).toBe(1);
  });

  it('يعطي رموزاً مختلفة للأشخاص المختلفين', () => {
    const vault = new TokenVault();
    const { text } = anonymize('اجتمع أحمد محمد مع سارة الحربي ثم غادر أحمد محمد.', { vault });
    expect(text).toBe('اجتمع [PERSON_001] مع [PERSON_002] ثم غادر [PERSON_001].');
  });

  it('يوحّد اختلاف الهمزة والتشكيل وحالة الأحرف', () => {
    const vault = new TokenVault();
    const { text } = anonymize('حضر أحمد محمد ثم كتب احمد محمد إلى Khalid@Example.com و khalid@example.com', { vault });
    expect(text).toBe('حضر [PERSON_001] ثم كتب [PERSON_001] إلى [EMAIL_001] و [EMAIL_001]');
  });

  it('يحافظ على الاتساق بين النص والطلب عند مشاركة القاموس', () => {
    const vault = new TokenVault();
    anonymize(SAMPLE_AR, { vault });
    const instruction = anonymize('لخّص النص وركّز على توصيات أحمد محمد الشمري', { vault });
    expect(instruction.text).toBe('لخّص النص وركّز على توصيات [PERSON_001]');
  });

  it('لا يعيد استخدام رمز موجود حرفياً في النص المصدر', () => {
    const vault = new TokenVault();
    const { text } = anonymize('القالب يستخدم [PERSON_001] كمثال. كتبه الموظف خالد.', { vault });
    expect(text).toBe('القالب يستخدم [PERSON_001] كمثال. كتبه الموظف [PERSON_002].');
    expect(restore(text, vault).text).toBe('القالب يستخدم [PERSON_001] كمثال. كتبه الموظف خالد.');
  });

  it('إعادة تجهيل نص مجهّل لا تغيّره', () => {
    const vault = new TokenVault();
    const first = anonymize(SAMPLE_MIXED, { vault });
    const second = anonymize(first.text, { vault });
    expect(second.text).toBe(first.text);
  });
});

describe('11. النصوص العربية والإنجليزية المختلطة', () => {
  it('يجهّل النص المختلط ثم يسترجعه حرفياً', () => {
    const vault = new TokenVault();
    const { text } = anonymize(SAMPLE_MIXED, { vault });
    expect(text).toContain('Attendees: Dr. [PERSON_');
    expect(text).toContain('ترأس الاجتماع الدكتور [PERSON_001]');
    expect(restore(text, vault).text).toBe(SAMPLE_MIXED);
  });

  it('يستخدم الرمز نفسه للبريد الوارد في سياق عربي وإنجليزي', () => {
    const vault = new TokenVault();
    const { text } = anonymize('البريد khalid@example.com\nEmail: khalid@example.com', { vault });
    expect(text).toBe('البريد [EMAIL_001]\nEmail: [EMAIL_001]');
  });
});

describe('12. معالجة النصوص الطويلة', () => {
  it('يعالج نصاً من مئات آلاف الأحرف بسرعة واتساق ويسترجعه كاملاً', () => {
    const vault = new TokenVault();
    const paragraphs = Array.from({ length: 1500 }, (_, i) => {
      const id = 1000000000 + i * 7919;
      const phone = `05${String(50000000 + i * 13).padStart(8, '0')}`;
      return `الفقرة ${i}: راجع الدكتور أحمد محمد الشمري طلب الموظف خالد، هوية ${id}، جوال ${phone}، بريد user${i}@example.com.`;
    });
    const text = paragraphs.join('\n');
    expect(text.length).toBeGreaterThan(150_000);

    const started = performance.now();
    const result = anonymize(text, { vault });
    const elapsed = performance.now() - started;

    expect(elapsed).toBeLessThan(5000);
    expect(result.text.match(/\[PERSON_001\]/g)).toHaveLength(1500);
    expect(result.text).not.toMatch(/\d{10}/);
    expect(result.text).not.toContain('@example.com');
    expect(vault.size).toBe(2 + 1500 * 3);
    expect(restore(result.text, vault).text).toBe(text);
  });
});

describe('التجهيل اليدوي وفحص المتبقي', () => {
  it('يجهّل تحديد المستخدم في كل مواضعه', () => {
    const vault = new TokenVault();
    const out = anonymizeSelection('مشروع نيزك بدأ. ميزانية مشروع نيزك معتمدة.', 'مشروع نيزك', vault);
    expect(out).toBe('[CUSTOM_001] بدأ. ميزانية [CUSTOM_001] معتمدة.');
    expect(restore(out, vault).text).toBe('مشروع نيزك بدأ. ميزانية مشروع نيزك معتمدة.');
  });

  it('يحذّر من بيانات حساسة أعادها المستخدم أثناء التحرير', () => {
    const vault = new TokenVault();
    const { text } = anonymize(SAMPLE_AR, { vault });
    const edited = text + ' للتواصل 0559876543 أو new.person@example.com';
    const report = scanResidual(edited, vault);
    expect(report.warnings.map((w) => w.message).join('|')).toMatch(/رقم هاتف/);
    expect(report.warnings.map((w) => w.message).join('|')).toMatch(/بريد إلكتروني/);
  });

  it('يرصد عودة قيمة أصلية إلى النص كتسرّب يمنع الإرسال', () => {
    const vault = new TokenVault();
    const { text } = anonymize(SAMPLE_AR, { vault });
    const report = scanResidual(text.replace('[NATIONAL_ID_001]', '1023456789'), vault);
    expect(report.leaks).toEqual(['[NATIONAL_ID_001]']);
  });

  it('يحذّر من سلاسل الأرقام الطويلة غير المصنفة ومن الرموز المجهولة', () => {
    const vault = new TokenVault();
    const report = scanResidual('المرجع 778899001 والرمز [PERSON_042]', vault);
    expect(report.warnings.map((w) => w.kind)).toEqual(['digits', 'unknown-token']);
  });

  it('النص المجهّل النظيف لا يولّد تحذيرات', () => {
    const vault = new TokenVault();
    const { text } = anonymize(SAMPLE_MIXED, { vault });
    expect(scanResidual(text, vault)).toEqual({ leaks: [], warnings: [] });
    expect(tokensIn(text).every((t) => vault.has(t))).toBe(true);
  });
});
