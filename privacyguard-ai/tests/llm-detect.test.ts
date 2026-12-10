import { describe, expect, it, vi } from 'vitest';
import { sendChatCompletion } from '../src/lib/openrouter/client';
import { buildDetectionRequest, parseDetectionResponse } from '../src/lib/openrouter/detect';
import { anonymize, applySuggestedEntities, DEFAULT_ENABLED_TYPES, findVaultLeaks, restore, TokenVault } from '../src/lib/privacy';

/** بيانات اصطناعية: «زلفى الدهمشي» اسم غير موجود في القوائم المحلية، و«EMP-44817» رقم وظيفي. */
const SOURCE = 'راجع الدكتور أحمد محمد الشمري (هوية 1023456789) ملف زلفى الدهمشي ذات الرقم الوظيفي EMP-44817، ثم اتصلت زلفى الدهمشي بالإدارة.';

function localPass() {
  const vault = new TokenVault();
  const local = anonymize(SOURCE, { vault });
  return { vault, local };
}

describe('الاكتشاف بمساعدة النموذج اللغوي', () => {
  it('يرسل النص بعد التجهيل المحلي لا النص الأصلي', async () => {
    const { vault, local } = localPass();
    const fetchImpl = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) =>
      new Response(JSON.stringify({ choices: [{ message: { content: '{"entities":[]}' } }] }), { status: 200 }),
    );
    await sendChatCompletion({
      apiKey: 'sk-or-v1-test',
      body: buildDetectionRequest({ model: 'openai/gpt-4o-mini', anonymizedText: local.text, enabledTypes: DEFAULT_ENABLED_TYPES }),
      fetchImpl,
    });
    const wire = String(fetchImpl.mock.calls[0][1]!.body);
    expect(wire).not.toContain('أحمد محمد الشمري');
    expect(wire).not.toContain('1023456789');
    expect(findVaultLeaks(wire, vault)).toEqual([]);
    expect(wire).toContain('[PERSON_001]');
    expect(JSON.parse(wire).response_format).toEqual({ type: 'json_object' });
  });

  it('يجهّل ما فات القواعد المحلية بالقاموس نفسه ثم يسترجعه حرفياً', () => {
    const { vault, local } = localPass();
    expect(local.text).toContain('زلفى الدهمشي');

    const reply = '{"entities":[{"text":"زلفى الدهمشي","type":"PERSON"},{"text":"EMP-44817","type":"OTHER"}]}';
    const suggested = parseDetectionResponse(reply, local.text, DEFAULT_ENABLED_TYPES);
    const merged = applySuggestedEntities(local.text, suggested, { vault });

    expect(merged.text).toBe(
      'راجع الدكتور [PERSON_001] (هوية [NATIONAL_ID_001]) ملف [PERSON_002] ذات الرقم الوظيفي [CUSTOM_001]، ثم اتصلت [PERSON_002] بالإدارة.',
    );
    expect(merged.counts).toEqual({ PERSON: 2, CUSTOM: 1 });
    expect(restore(merged.text, vault).text).toBe(SOURCE);
  });

  it('يقبل الرد المحاط بسياج Markdown أو بنص زائد', () => {
    const text = 'ملف زلفى الدهمشي';
    const reply = 'Here you go:\n```json\n{"entities":[{"text":"زلفى الدهمشي","type":"person"}]}\n```';
    expect(parseDetectionResponse(reply, text, DEFAULT_ENABLED_TYPES)).toEqual([{ text: 'زلفى الدهمشي', type: 'PERSON' }]);
  });

  it('يرفض ما ليس نصاً فرعياً حرفياً، وما يمسّ الرموز، والعناصر التافهة', () => {
    const text = 'كتب [PERSON_001] إلى زلفى في 3 أيام.';
    const reply = JSON.stringify({
      entities: [
        { text: 'اسم مختلق غير موجود', type: 'PERSON' },
        { text: '[PERSON_001]', type: 'PERSON' },
        { text: 'PERSON_001]', type: 'PERSON' },
        { text: '3', type: 'OTHER' },
        { text: '.', type: 'OTHER' },
        { text: 42, type: 'PERSON' },
        null,
        { text: 'زلفى', type: 'PERSON' },
        { text: 'زلفى', type: 'PERSON' },
      ],
    });
    expect(parseDetectionResponse(reply, text, DEFAULT_ENABLED_TYPES)).toEqual([{ text: 'زلفى', type: 'PERSON' }]);
  });

  it('يهمل الأنواع التي عطّلها المستخدم ويحوّل النوع المجهول إلى مخصص', () => {
    const text = 'شركة النخبة دفعت للسيد زلفى برقم ملف F-9911';
    const reply = JSON.stringify({
      entities: [
        { text: 'شركة النخبة', type: 'ORG' },
        { text: 'زلفى', type: 'PERSON' },
        { text: 'F-9911', type: 'FILE_NUMBER' },
      ],
    });
    expect(parseDetectionResponse(reply, text, ['PERSON'])).toEqual([
      { text: 'زلفى', type: 'PERSON' },
      { text: 'F-9911', type: 'CUSTOM' },
    ]);
  });

  it('الرد التالف أو الفارغ لا يغيّر شيئاً', () => {
    for (const bad of ['', 'لا توجد بيانات', '{"entities": "none"}', '{"entities":[', '[]', '{}']) {
      expect(parseDetectionResponse(bad, 'نص', DEFAULT_ENABLED_TYPES)).toEqual([]);
    }
    const { vault, local } = localPass();
    expect(applySuggestedEntities(local.text, [], { vault }).text).toBe(local.text);
  });

  it('لا يستبدل جزءاً من كلمة أطول', () => {
    const vault = new TokenVault();
    const out = applySuggestedEntities('حضر رام ثم سافر إلى رام الله وبرامج', [{ text: 'رام', type: 'PERSON' }], { vault });
    expect(out.text).toBe('حضر [PERSON_001] ثم سافر إلى [PERSON_001] الله وبرامج');
  });
});
