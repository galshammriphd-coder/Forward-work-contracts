import { describe, expect, it } from 'vitest';
import { anonymize, restore, TokenVault } from '../src/lib/privacy';
import { SAMPLE_AR } from './fixtures';

function sampleVault(): TokenVault {
  const vault = new TokenVault();
  anonymize(SAMPLE_AR, { vault });
  return vault;
}

describe('8. استرجاع البيانات الأصلية', () => {
  it('يطابق مثال المواصفات', () => {
    const report = restore('أوصى الدكتور [PERSON_001] بضرورة التواصل مع الموظف [PERSON_002].', sampleVault());
    expect(report.text).toBe('أوصى الدكتور أحمد محمد الشمري بضرورة التواصل مع الموظف خالد.');
    expect(report.restoredCount).toBe(2);
  });

  it('يحافظ على التنسيق والأسطر والترتيب', () => {
    const answer = '## الملخص\n\n- **[PERSON_001]**: أوصى بالتواصل.\n- البريد: `[EMAIL_001]`\n\n\tانتهى.';
    expect(restore(answer, sampleVault()).text).toBe(
      '## الملخص\n\n- **أحمد محمد الشمري**: أوصى بالتواصل.\n- البريد: `khalid@example.com`\n\n\tانتهى.',
    );
  });

  it('يسترجع الرمز المتكرر في كل مواضعه', () => {
    const report = restore('[PERSON_002] و[PERSON_002] ثم [PERSON_002]', sampleVault());
    expect(report.text).toBe('خالد وخالد ثم خالد');
    expect(report.restored).toEqual({ '[PERSON_002]': 3 });
  });

  it('يتسامح مع تشويهات النماذج الشائعة للرمز', () => {
    const vault = sampleVault();
    expect(restore('[person_001]', vault).text).toBe('أحمد محمد الشمري');
    expect(restore('[ PERSON_001 ]', vault).text).toBe('أحمد محمد الشمري');
    expect(restore('\\[PERSON\\_001\\]', vault).text).toBe('أحمد محمد الشمري');
    expect(restore('【PERSON_001】', vault).text).toBe('أحمد محمد الشمري');
    expect(restore('[PERSON_1]', vault).text).toBe('أحمد محمد الشمري');
    expect(restore('[PERSON_٠٠١]', vault).text).toBe('أحمد محمد الشمري');
    expect(restore('[NATIONAL ID 001]', vault).text).toBe('1023456789');
    expect(restore('الاسم PERSON_001 ورد بلا أقواس', vault).text).toBe('الاسم أحمد محمد الشمري ورد بلا أقواس');
  });

  it('لا يعيد الاستبدال داخل القيم المسترجعة (مرور واحد)', () => {
    const vault = new TokenVault();
    const a = vault.tokenFor('CUSTOM', 'انظر [CUSTOM_002]');
    const b = vault.tokenFor('CUSTOM', 'قيمة سرية');
    expect(restore(`${a} / ${b}`, vault).text).toBe('انظر [CUSTOM_002] / قيمة سرية');
  });

  it('لا يسترجع شيئاً بعد إتلاف القاموس', () => {
    const vault = sampleVault();
    vault.clear();
    const report = restore('كتب [PERSON_001]', vault);
    expect(report.text).toBe('كتب [PERSON_001]');
    expect(report.unknown).toEqual(['[PERSON_001]']);
  });
});

describe('10. التعامل مع الرموز التي يحذفها أو يغيّرها النموذج', () => {
  it('لا يُدرج قيمة الرمز المحذوف في النص ويبلّغ عنه', () => {
    const report = restore('أوصى الدكتور [PERSON_001] بالتواصل مع الموظف المختص.', sampleVault());
    expect(report.text).toBe('أوصى الدكتور أحمد محمد الشمري بالتواصل مع الموظف المختص.');
    expect(report.text).not.toContain('خالد');
    expect(report.text).not.toContain('1023456789');
    expect(report.missing.sort()).toEqual(['[EMAIL_001]', '[NATIONAL_ID_001]', '[PERSON_002]']);
  });

  it('يترك الرمز الذي اختلقه النموذج كما هو ويبلّغ عنه', () => {
    const report = restore('وافق [PERSON_001] و[PERSON_099] و[ORG_001].', sampleVault());
    expect(report.text).toBe('وافق أحمد محمد الشمري و[PERSON_099] و[ORG_001].');
    expect(report.unknown).toEqual(['[PERSON_099]', '[ORG_001]']);
  });

  it('لا يمسّ الأقواس التي ليست رموزاً', () => {
    const text = 'انظر [1] و[ملاحظة 2] و[TODO_001] و array[PERSON] و[link](https://example.com)';
    const report = restore(text, sampleVault());
    expect(report.text).toBe(text);
    expect(report.unknown).toEqual([]);
  });

  it('رد بلا أي رمز يعود كما هو دون إدراج عشوائي', () => {
    const report = restore('ملخص عام لا يذكر أحداً.', sampleVault());
    expect(report.text).toBe('ملخص عام لا يذكر أحداً.');
    expect(report.restoredCount).toBe(0);
    expect(report.missing).toHaveLength(4);
  });

  it('يقصر تقرير المفقود على الرموز التي أُرسلت فعلاً', () => {
    const report = restore('كتب [PERSON_001]', sampleVault(), ['[PERSON_001]', '[PERSON_002]']);
    expect(report.missing).toEqual(['[PERSON_002]']);
  });
});
