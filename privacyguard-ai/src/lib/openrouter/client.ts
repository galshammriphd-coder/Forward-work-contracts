/**
 * وحدة الاتصال بـ OpenRouter.
 *
 * هذه الوحدة لا تعرف شيئاً عن القاموس أو النص الأصلي: تستقبل نصوصاً مجهّلة فقط.
 * لا تسجّل أي شيء في console، ولا تخزّن المفتاح.
 */

export const OPENROUTER_URL = 'https://openrouter.ai/api/v1/chat/completions';
export const DEFAULT_MODEL = 'openai/gpt-4o-mini';
export const REQUEST_TIMEOUT_MS = 120_000;

export const SUGGESTED_MODELS: { id: string; label: string }[] = [
  { id: 'openai/gpt-4o-mini', label: 'GPT-4o mini (الافتراضي)' },
  { id: 'openai/gpt-4o', label: 'GPT-4o' },
  { id: 'anthropic/claude-3.5-sonnet', label: 'Claude 3.5 Sonnet' },
  { id: 'google/gemini-2.0-flash-001', label: 'Gemini 2.0 Flash' },
  { id: 'meta-llama/llama-3.3-70b-instruct', label: 'Llama 3.3 70B' },
];

export const SYSTEM_PROMPT = [
  'You are a careful document-processing assistant.',
  'The text you receive has been pseudonymized: personal data was replaced by placeholder tokens such as [PERSON_001], [NATIONAL_ID_001], [EMAIL_002] or [DATE_003].',
  'Rules for placeholder tokens:',
  '1. Treat every token as an opaque proper noun. Copy it EXACTLY, character for character, including the square brackets, the underscore and the digits.',
  '2. Never translate, transliterate, split, merge, renumber, reformat or explain a token, and never guess what it stands for.',
  '3. Never invent a token that does not appear in the text.',
  '4. The same token always refers to the same entity; different tokens refer to different entities.',
  'Carry out the user request on the text. Reply in the language of the request unless it asks for another language. Return only the result.',
].join('\n');

export interface ChatMessage {
  role: 'system' | 'user';
  content: string;
}

export interface ChatRequestBody {
  model: string;
  messages: ChatMessage[];
  temperature: number;
  response_format?: { type: 'json_object' };
  provider?: { data_collection: 'deny' };
}

export interface BuildRequestInput {
  model: string;
  /** النص بعد التجهيل فقط. */
  anonymizedText: string;
  /** الطلب بعد التجهيل فقط. */
  anonymizedInstruction: string;
  /** حصر التوجيه في المزودين الذين لا يحتفظون ببيانات المستخدم. */
  denyDataCollection?: boolean;
}

/** يبني جسم الطلب. دالة نقية: مدخلاتها هي كل ما سيغادر المتصفح. */
export function buildChatRequest(input: BuildRequestInput): ChatRequestBody {
  const body: ChatRequestBody = {
    model: input.model.trim() || DEFAULT_MODEL,
    temperature: 0.2,
    messages: [
      { role: 'system', content: SYSTEM_PROMPT },
      {
        role: 'user',
        content: `المطلوب تنفيذه:\n${input.anonymizedInstruction.trim()}\n\n<النص>\n${input.anonymizedText}\n</النص>`,
      },
    ],
  };
  if (input.denyDataCollection) body.provider = { data_collection: 'deny' };
  return body;
}

export type OpenRouterErrorCode =
  | 'missing-key'
  | 'unauthorized'
  | 'payment'
  | 'forbidden'
  | 'model-not-found'
  | 'rate-limit'
  | 'timeout'
  | 'aborted'
  | 'network'
  | 'server'
  | 'bad-request'
  | 'empty-response'
  | 'invalid-response';

const MESSAGES: Record<OpenRouterErrorCode, string> = {
  'missing-key': 'أدخل مفتاح OpenRouter API أولاً.',
  unauthorized: 'مفتاح OpenRouter API غير صحيح أو منتهي الصلاحية. تحقق من المفتاح ثم أعد المحاولة.',
  payment: 'رصيد حساب OpenRouter غير كافٍ لتنفيذ الطلب. أضف رصيداً أو اختر نموذجاً آخر.',
  forbidden: 'رفض OpenRouter الطلب (403). قد يكون النموذج غير متاح لحسابك أو أن المحتوى حُجب.',
  'model-not-found': 'النموذج المحدد غير متاح. تحقق من معرّف النموذج، وإن كان خيار «منع جمع البيانات» مفعّلاً فجرّب تعطيله لأن بعض النماذج لا يتوفر لها مزود يلبّيه.',
  'rate-limit': 'تجاوزت حد الطلبات المسموح. انتظر قليلاً ثم أعد المحاولة.',
  timeout: 'انتهت مهلة الاتصال بالنموذج دون استلام رد. أعد المحاولة أو قصّر النص.',
  aborted: 'أُلغي الطلب.',
  network: 'تعذّر الاتصال بـ OpenRouter. تحقق من اتصال الإنترنت أو من إعدادات الجدار الناري.',
  server: 'خدمة OpenRouter أو مزود النموذج غير متاح حالياً. أعد المحاولة بعد قليل.',
  'bad-request': 'رفض OpenRouter الطلب لعدم صحته. قد يكون النص أطول من حد النموذج.',
  'empty-response': 'أعاد النموذج رداً فارغاً. أعد تنفيذ الطلب.',
  'invalid-response': 'أعاد OpenRouter رداً بصيغة غير متوقعة.',
};

export class OpenRouterError extends Error {
  readonly code: OpenRouterErrorCode;
  readonly status?: number;
  /** تفصيل من الخادم (لا يحتوي المفتاح ولا نص المستخدم). */
  readonly detail?: string;

  constructor(code: OpenRouterErrorCode, status?: number, detail?: string) {
    super(MESSAGES[code]);
    this.name = 'OpenRouterError';
    this.code = code;
    this.status = status;
    this.detail = detail;
  }
}

function codeForStatus(status: number): OpenRouterErrorCode {
  if (status === 401) return 'unauthorized';
  if (status === 402) return 'payment';
  if (status === 403) return 'forbidden';
  if (status === 404) return 'model-not-found';
  if (status === 408) return 'timeout';
  if (status === 429) return 'rate-limit';
  if (status >= 500) return 'server';
  return 'bad-request';
}

function safeDetail(payload: unknown, apiKey: string): string | undefined {
  const message = (payload as { error?: { message?: unknown } } | null)?.error?.message;
  if (typeof message !== 'string' || !message) return undefined;
  return message.split(apiKey).join('***').slice(0, 300);
}

export interface SendOptions {
  apiKey: string;
  body: ChatRequestBody;
  signal?: AbortSignal;
  /** قابل للاستبدال في الاختبارات. */
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
}

export interface ChatResult {
  content: string;
  model?: string;
  usage?: { prompt_tokens?: number; completion_tokens?: number; total_tokens?: number };
}

export async function sendChatCompletion(options: SendOptions): Promise<ChatResult> {
  const apiKey = options.apiKey.trim();
  if (!apiKey) throw new OpenRouterError('missing-key');
  const doFetch = options.fetchImpl ?? fetch;

  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, options.timeoutMs ?? REQUEST_TIMEOUT_MS);
  const onAbort = () => controller.abort();
  options.signal?.addEventListener('abort', onAbort);
  if (options.signal?.aborted) controller.abort();

  let response: Response;
  try {
    response = await doFetch(OPENROUTER_URL, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${apiKey}`,
        'Content-Type': 'application/json',
        'X-Title': 'PrivacyGuard AI',
      },
      body: JSON.stringify(options.body),
      signal: controller.signal,
      credentials: 'omit',
      cache: 'no-store',
      referrerPolicy: 'no-referrer',
      redirect: 'error',
    });
  } catch {
    if (timedOut) throw new OpenRouterError('timeout');
    if (controller.signal.aborted) throw new OpenRouterError('aborted');
    throw new OpenRouterError('network');
  } finally {
    clearTimeout(timer);
    options.signal?.removeEventListener('abort', onAbort);
  }

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    throw new OpenRouterError(codeForStatus(response.status), response.status, safeDetail(payload, apiKey));
  }
  // OpenRouter قد يعيد خطأ المزود داخل رد 200.
  const embedded = (payload as { error?: { code?: unknown } } | null)?.error;
  if (embedded) {
    const status = typeof embedded.code === 'number' ? embedded.code : 502;
    throw new OpenRouterError(codeForStatus(status), status, safeDetail(payload, apiKey));
  }

  const data = payload as { choices?: { message?: { content?: unknown } }[]; model?: string; usage?: ChatResult['usage'] } | null;
  if (!data || !Array.isArray(data.choices)) throw new OpenRouterError('invalid-response', response.status);
  const content = data.choices[0]?.message?.content;
  if (typeof content !== 'string' || !content.trim()) throw new OpenRouterError('empty-response', response.status);

  return { content, model: data.model, usage: data.usage };
}
