import { describe, expect, it, vi } from 'vitest';
import {
  buildChatRequest,
  DEFAULT_MODEL,
  OPENROUTER_URL,
  OpenRouterError,
  sendChatCompletion,
} from '../src/lib/openrouter/client';
import { anonymize, findVaultLeaks, TokenVault } from '../src/lib/privacy';
import { SAMPLE_MIXED, SAMPLE_SECRETS } from './fixtures';

const FAKE_KEY = 'sk-or-v1-test-0000000000000000';

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

function okFetch(content = 'تم: [PERSON_001]') {
  return vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
    jsonResponse(200, { model: DEFAULT_MODEL, choices: [{ message: { role: 'assistant', content } }] }),
  );
}

describe('9. عدم إرسال القاموس أو النص الأصلي إلى API', () => {
  it('الحمولة الصادرة تحتوي النص المجهّل فقط', async () => {
    const vault = new TokenVault();
    const text = anonymize(SAMPLE_MIXED, { vault });
    const instruction = anonymize('لخّص المحضر واذكر دور أحمد محمد الشمري', { vault });
    const fetchImpl = okFetch();

    await sendChatCompletion({
      apiKey: FAKE_KEY,
      body: buildChatRequest({ model: DEFAULT_MODEL, anonymizedText: text.text, anonymizedInstruction: instruction.text }),
      fetchImpl,
    });

    expect(fetchImpl).toHaveBeenCalledTimes(1);
    const [url, init] = fetchImpl.mock.calls[0];
    const wire = String(init!.body);
    expect(url).toBe(OPENROUTER_URL);

    for (const secret of SAMPLE_SECRETS) expect(wire).not.toContain(secret);
    for (const entry of vault.entries()) expect(wire).not.toContain(entry.value);
    expect(findVaultLeaks(wire, vault)).toEqual([]);
    expect(wire).toContain('[PERSON_001]');

    const sent = JSON.parse(wire);
    expect(Object.keys(sent).sort()).toEqual(['messages', 'model', 'temperature']);
    expect(sent.model).toBe('openai/gpt-4o-mini');
  });

  it('القاموس لا يتسلسل حتى لو أُدرج خطأً في كائن', () => {
    const vault = new TokenVault();
    anonymize(SAMPLE_MIXED, { vault });
    const serialized = JSON.stringify({ vault, nested: [vault] }) + String(vault) + JSON.stringify(Object.entries(vault));
    for (const entry of vault.entries()) expect(serialized).not.toContain(entry.value);
  });

  it('المفتاح يُرسل في ترويسة Authorization فقط وبإعدادات آمنة', async () => {
    const fetchImpl = okFetch();
    await sendChatCompletion({
      apiKey: FAKE_KEY,
      body: buildChatRequest({ model: '', anonymizedText: 'نص [PERSON_001]', anonymizedInstruction: 'لخّص' }),
      fetchImpl,
    });
    const init = fetchImpl.mock.calls[0][1]!;
    expect((init.headers as Record<string, string>).Authorization).toBe(`Bearer ${FAKE_KEY}`);
    expect(String(init.body)).not.toContain(FAKE_KEY);
    expect(init.credentials).toBe('omit');
    expect(init.referrerPolicy).toBe('no-referrer');
    expect(JSON.parse(String(init.body)).model).toBe(DEFAULT_MODEL);
  });

  it('يدعم تغيير النموذج وخيار منع جمع البيانات', () => {
    const body = buildChatRequest({
      model: 'anthropic/claude-3.5-sonnet',
      anonymizedText: 'x',
      anonymizedInstruction: 'y',
      denyDataCollection: true,
    });
    expect(body.model).toBe('anthropic/claude-3.5-sonnet');
    expect(body.provider).toEqual({ data_collection: 'deny' });
  });
});

describe('13. التعامل مع فشل OpenRouter API', () => {
  const body = buildChatRequest({ model: DEFAULT_MODEL, anonymizedText: 'نص', anonymizedInstruction: 'لخّص' });
  const failWith = async (fetchImpl: typeof fetch, extra: Partial<Parameters<typeof sendChatCompletion>[0]> = {}) => {
    try {
      await sendChatCompletion({ apiKey: FAKE_KEY, body, fetchImpl, ...extra });
    } catch (error) {
      return error as OpenRouterError;
    }
    throw new Error('كان يجب أن يفشل الطلب');
  };

  it('يرفض الإرسال دون مفتاح ولا يجري أي اتصال', async () => {
    const fetchImpl = okFetch();
    const error = await failWith(fetchImpl, { apiKey: '   ' });
    expect(error.code).toBe('missing-key');
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  it.each([
    [401, 'unauthorized'],
    [402, 'payment'],
    [403, 'forbidden'],
    [404, 'model-not-found'],
    [408, 'timeout'],
    [429, 'rate-limit'],
    [400, 'bad-request'],
    [500, 'server'],
    [502, 'server'],
    [503, 'server'],
  ])('يحوّل الحالة %i إلى الخطأ %s برسالة عربية', async (status, code) => {
    const error = await failWith(async () => jsonResponse(status, { error: { message: 'upstream detail', code: status } }));
    expect(error).toBeInstanceOf(OpenRouterError);
    expect(error.code).toBe(code);
    expect(error.status).toBe(status);
    expect(error.message).toMatch(/[؀-ۿ]/);
    expect(error.detail).toBe('upstream detail');
  });

  it('يتعامل مع انقطاع الشبكة', async () => {
    const error = await failWith(async () => {
      throw new TypeError('Failed to fetch');
    });
    expect(error.code).toBe('network');
  });

  it('يتعامل مع انتهاء المهلة', async () => {
    const hanging: typeof fetch = (_url, init) =>
      new Promise((_, reject) => init!.signal!.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError'))));
    const error = await failWith(hanging, { timeoutMs: 20 });
    expect(error.code).toBe('timeout');
  });

  it('يتعامل مع إلغاء المستخدم', async () => {
    const controller = new AbortController();
    const hanging: typeof fetch = (_url, init) =>
      new Promise((_, reject) => init!.signal!.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError'))));
    const pending = failWith(hanging, { signal: controller.signal });
    controller.abort();
    expect((await pending).code).toBe('aborted');
  });

  it('يتعامل مع خطأ المزود داخل رد 200', async () => {
    const error = await failWith(async () => jsonResponse(200, { error: { message: 'provider overloaded', code: 503 } }));
    expect(error.code).toBe('server');
  });

  it('يتعامل مع الرد الفارغ والرد غير المتوقع', async () => {
    expect((await failWith(async () => jsonResponse(200, { choices: [{ message: { content: '  ' } }] }))).code).toBe('empty-response');
    expect((await failWith(async () => jsonResponse(200, { hello: 'world' }))).code).toBe('invalid-response');
    expect((await failWith(async () => new Response('<html>bad gateway</html>', { status: 200 }))).code).toBe('invalid-response');
  });

  it('لا يُظهر المفتاح في رسالة الخطأ أو تفاصيله', async () => {
    const error = await failWith(async () => jsonResponse(401, { error: { message: `Invalid key ${FAKE_KEY}` } }));
    expect(error.message).not.toContain(FAKE_KEY);
    expect(error.detail).not.toContain(FAKE_KEY);
    expect(JSON.stringify(error)).not.toContain(FAKE_KEY);
  });

  it('ينجح عند الرد السليم ويعيد المحتوى كما هو', async () => {
    const result = await sendChatCompletion({ apiKey: FAKE_KEY, body, fetchImpl: okFetch('ملخص: [PERSON_001]\nانتهى') });
    expect(result.content).toBe('ملخص: [PERSON_001]\nانتهى');
  });
});
