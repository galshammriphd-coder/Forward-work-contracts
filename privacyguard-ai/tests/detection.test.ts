import { describe, expect, it } from 'vitest';
import { detectEntities, isValidIban, isValidLuhn, isValidSaudiId, type EntityType } from '../src/lib/privacy';

/** جميع البيانات في هذا الملف اصطناعية ولا تخص أشخاصاً حقيقيين. */
const valuesOf = (text: string, type: EntityType, enabledTypes?: EntityType[]) =>
  detectEntities(text, enabledTypes ? { enabledTypes } : {})
    .filter((d) => d.type === type)
    .map((d) => d.value);

describe('1. اكتشاف أرقام الهوية الوطنية والإقامة', () => {
  it('يكتشف هوية وطنية من 10 خانات تبدأ بـ 1', () => {
    expect(valuesOf('صاحب الهوية الوطنية 1023456789 حضر الاجتماع.', 'NATIONAL_ID')).toEqual(['1023456789']);
  });

  it('يصنّف الرقم الذي يبدأ بـ 2 كرقم إقامة', () => {
    expect(valuesOf('رقم الإقامة 2345678901 ساري المفعول.', 'IQAMA')).toEqual(['2345678901']);
    expect(valuesOf('رقم الإقامة 2345678901 ساري المفعول.', 'NATIONAL_ID')).toEqual([]);
  });

  it('يكتشف الهوية المكتوبة بالأرقام الهندية', () => {
    expect(valuesOf('هويته ١٠٢٣٤٥٦٧٨٩ فقط', 'NATIONAL_ID')).toEqual(['١٠٢٣٤٥٦٧٨٩']);
  });

  it('لا يعدّ الأرقام الأقصر أو الأطول هوية', () => {
    expect(valuesOf('الرقم 102345678 والرقم 10234567891 والرقم 3023456789', 'NATIONAL_ID')).toEqual([]);
  });

  it('يرفع درجة الثقة عند صحة خانة التحقق', () => {
    expect(isValidSaudiId('1000000008')).toBe(true);
    expect(isValidSaudiId('1023456789')).toBe(false);
    const [valid] = detectEntities('هوية 1000000008');
    const [unchecked] = detectEntities('هوية 1023456789');
    expect(valid.confidence).toBe('high');
    expect(unchecked.confidence).toBe('medium');
  });
});

describe('2. اكتشاف أرقام الجوال', () => {
  it.each([
    ['0551234567'],
    ['055 123 4567'],
    ['055-123-4567'],
    ['+966551234567'],
    ['+966 55 123 4567'],
    ['00966551234567'],
    ['966551234567'],
    ['٠٥٥١٢٣٤٥٦٧'],
  ])('يكتشف الصيغة %s', (phone) => {
    expect(valuesOf(`للتواصل على الرقم ${phone} في أوقات الدوام`, 'PHONE')).toEqual([phone]);
  });

  it('يكتشف الهاتف الثابت والأرقام الدولية', () => {
    expect(valuesOf('هاتف المكتب 0112345678', 'PHONE')).toEqual(['0112345678']);
    expect(valuesOf('Call +1 415 555 0134 today', 'PHONE')).toEqual(['+1 415 555 0134']);
  });

  it('لا يخلط الجوال برقم الهوية', () => {
    const found = detectEntities('الهوية 1023456789 والجوال 0551234567');
    expect(found.map((d) => d.type)).toEqual(['NATIONAL_ID', 'PHONE']);
  });
});

describe('3. اكتشاف البريد الإلكتروني', () => {
  it('يكتشف عناوين متعددة', () => {
    const text = 'راسلنا على khalid@example.com أو sara.al-otaibi+hr@mail.example.org.';
    expect(valuesOf(text, 'EMAIL')).toEqual(['khalid@example.com', 'sara.al-otaibi+hr@mail.example.org']);
  });

  it('لا يلتقط النقطة الختامية للجملة', () => {
    expect(valuesOf('البريد: test.user@example.com.', 'EMAIL')).toEqual(['test.user@example.com']);
  });
});

describe('4. اكتشاف الأسماء العربية', () => {
  it('يكتشف الاسم الثلاثي بعد اللقب دون ضم اللقب', () => {
    expect(valuesOf('أوصى الدكتور أحمد محمد الشمري بذلك.', 'PERSON')).toEqual(['أحمد محمد الشمري']);
  });

  it('يكتشف الاسم المنفرد بعد صفة وظيفية', () => {
    expect(valuesOf('تواصل مع الموظف خالد غداً.', 'PERSON')).toEqual(['خالد']);
  });

  it('يكتشف الأسماء المركبة: بن / بنت / آل / عبد', () => {
    expect(valuesOf('حضرت السيدة نورة بنت عبدالله القحطاني.', 'PERSON')).toEqual(['نورة بنت عبدالله القحطاني']);
    expect(valuesOf('وقّع فهد بن سلطان آل سعيد العقد.', 'PERSON')).toEqual(['فهد بن سلطان آل سعيد']);
    expect(valuesOf('استلم عبد الرحمن العتيبي الخطاب.', 'PERSON')).toEqual(['عبد الرحمن العتيبي']);
  });

  it('يفصل حرف العطف والجر المتصل بالاسم', () => {
    expect(valuesOf('حضر فيصل وخالد الاجتماع، وأُرسل المحضر لأحمد.', 'PERSON')).toEqual(['فيصل', 'خالد', 'أحمد']);
  });

  it('يكتشف اختصار اللقب «د.» و«م.»', () => {
    expect(valuesOf('اعتمد د. فيصل العتيبي وم. سارة الحربي التقرير.', 'PERSON')).toEqual(['فيصل العتيبي', 'سارة الحربي']);
  });

  it('يكتشف اسم العائلة إذا ورد منفرداً لاحقاً', () => {
    const text = 'قدّم أحمد محمد الشمري العرض. ثم أجاب الشمري عن الأسئلة.';
    expect(valuesOf(text, 'PERSON')).toEqual(['أحمد محمد الشمري', 'الشمري']);
  });

  it('لا يعدّ الكلمات الملتبسة اسماً دون قرينة', () => {
    expect(valuesOf('كان الجميع سعيد بالنتيجة، وعلى الفريق العمل بأمل كبير.', 'PERSON')).toEqual([]);
  });

  it('لا يضم الكلمات التالية للاسم', () => {
    expect(valuesOf('قال خالد إن المشروع متأخر.', 'PERSON')).toEqual(['خالد']);
    expect(valuesOf('محمد العتيبي مدير الإدارة المالي الحالي.', 'PERSON')).toEqual(['محمد العتيبي']);
  });
});

describe('5. اكتشاف الأسماء الإنجليزية', () => {
  it('يكتشف الاسم بعد اللقب', () => {
    expect(valuesOf('Dr. John Smith approved the plan.', 'PERSON')).toEqual(['John Smith']);
    expect(valuesOf('Please contact Mrs. Eleanor Whitfield today.', 'PERSON')).toEqual(['Eleanor Whitfield']);
  });

  it('يكتشف الأسماء العربية بحروف لاتينية', () => {
    expect(valuesOf('Khalid bin Fahd met Sarah Al-Otaibi.', 'PERSON')).toEqual(['Khalid bin Fahd', 'Sarah Al-Otaibi']);
  });

  it('يكتشف الاسم الأول المنفرد غير الملتبس', () => {
    expect(valuesOf('Please ask Ahmed about it.', 'PERSON')).toEqual(['Ahmed']);
  });

  it('لا يعدّ العناوين والكلمات العامة أسماء', () => {
    expect(valuesOf('The Project Report was sent in May to the Finance Department.', 'PERSON')).toEqual([]);
  });
});

describe('الحسابات البنكية والآيبان والبطاقات', () => {
  it('يتحقق من صحة الآيبان', () => {
    expect(isValidIban('SA03 8000 0000 6080 1016 7519')).toBe(true);
    expect(isValidIban('SA03 8000 0000 6080 1016 7510')).toBe(false);
    expect(isValidIban('GB82 WEST 1234 5698 7654 32')).toBe(true);
  });

  it('يكتشف الآيبان السعودي بالمسافات وبدونها', () => {
    expect(valuesOf('الآيبان SA0380000000608010167519 معتمد', 'IBAN')).toEqual(['SA0380000000608010167519']);
    expect(valuesOf('IBAN: SA03 8000 0000 6080 1016 7519.', 'IBAN')).toEqual(['SA03 8000 0000 6080 1016 7519']);
  });

  it('يكتشف آيبان دولياً صحيح خانة التحقق', () => {
    expect(valuesOf('Transfer to GB82 WEST 1234 5698 7654 32 please', 'IBAN')).toEqual(['GB82 WEST 1234 5698 7654 32']);
  });

  it('يكتشف رقم الحساب من السياق', () => {
    expect(valuesOf('رقم الحساب: 12345678901234 لدى البنك', 'BANK_ACCOUNT')).toEqual(['12345678901234']);
    expect(valuesOf('Account number: 4455667788', 'BANK_ACCOUNT')).toEqual(['4455667788']);
  });

  it('يكتشف رقم البطاقة الصحيح وفق Luhn', () => {
    expect(isValidLuhn('4111 1111 1111 1111')).toBe(true);
    expect(valuesOf('البطاقة 4111 1111 1111 1111 منتهية', 'CARD')).toEqual(['4111 1111 1111 1111']);
  });
});

describe('التواريخ والعناوين', () => {
  it('يكتشف التواريخ الرقمية والهجرية والنصية', () => {
    expect(valuesOf('وُلد بتاريخ 15/03/1990م في المدينة', 'DATE')).toEqual(['15/03/1990م']);
    expect(valuesOf('صدر في 1445-09-12 هـ', 'DATE')).toEqual(['1445-09-12 هـ']);
    expect(valuesOf('تاريخ الميلاد 12 رمضان 1410هـ', 'DATE')).toEqual(['12 رمضان 1410هـ']);
    expect(valuesOf('في 5 مارس 2024 عُقد الاجتماع', 'DATE')).toEqual(['5 مارس 2024']);
    expect(valuesOf('Born on March 5, 1990 in Riyadh', 'DATE')).toEqual(['March 5, 1990']);
  });

  it('لا يعدّ الكسور وأرقام الإصدارات تواريخ', () => {
    expect(valuesOf('الإصدار 99.45.2024 والنسبة 3/4', 'DATE')).toEqual([]);
  });

  it('يكتشف سطر العنوان المُعنون كاملاً', () => {
    const text = 'العنوان: حي النرجس، شارع الأمير محمد بن عبدالعزيز، مبنى 12، الرياض 13327. وشكراً';
    expect(valuesOf(text, 'ADDRESS')).toEqual(['حي النرجس، شارع الأمير محمد بن عبدالعزيز، مبنى 12، الرياض 13327']);
  });

  it('يكتشف الشارع والحي وصندوق البريد داخل الجملة', () => {
    expect(valuesOf('يسكن في شارع التحلية في جدة', 'ADDRESS')).toEqual(['شارع التحلية']);
    expect(valuesOf('مقره بحي الملقا بالرياض', 'ADDRESS')).toEqual(['حي الملقا']);
    expect(valuesOf('المراسلات على ص.ب 12345 الرياض', 'ADDRESS')).toEqual(['ص.ب 12345']);
    expect(valuesOf('Office at 12 King Fahd Road, Riyadh', 'ADDRESS')).toEqual(['12 King Fahd Road']);
  });

  it('لا يعدّ «عن طريق» عنواناً', () => {
    expect(valuesOf('تم الإرسال عن طريق البريد الرسمي', 'ADDRESS')).toEqual([]);
  });
});

describe('الأنواع الاختيارية ومصطلحات المستخدم', () => {
  it('لا يجهّل الجهات والمبالغ افتراضياً', () => {
    const text = 'حوّلت شركة النخبة التقنية مبلغ 15,000 ريال.';
    expect(valuesOf(text, 'ORG')).toEqual([]);
    expect(valuesOf(text, 'MONEY')).toEqual([]);
  });

  it('يجهّلها عند تفعيلها', () => {
    const text = 'حوّلت شركة النخبة التقنية مبلغ 15,000 ريال.';
    expect(valuesOf(text, 'ORG', ['ORG', 'MONEY'])).toEqual(['شركة النخبة التقنية']);
    expect(valuesOf(text, 'MONEY', ['ORG', 'MONEY'])).toEqual(['15,000 ريال']);
  });

  it('يكتشف المصطلحات التي يحددها المستخدم بأولوية قصوى', () => {
    const found = detectEntities('مشروع العنقاء السري يديره خالد.', { customTerms: ['مشروع العنقاء'] });
    expect(found.map((d) => [d.type, d.value])).toEqual([
      ['CUSTOM', 'مشروع العنقاء'],
      ['PERSON', 'خالد'],
    ]);
  });

  it('يدمج نتائج كاشف NER خارجي محلي', () => {
    const text = 'زار زلفى المعرض.';
    const start = text.indexOf('زلفى');
    const found = detectEntities(text, {
      extraDetections: [{ type: 'PERSON', start, end: start + 4, value: 'زلفى', confidence: 'medium', rule: 'ner' }],
    });
    expect(found.map((d) => d.value)).toEqual(['زلفى']);
  });
});
