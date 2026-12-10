/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** النموذج الافتراضي (قيمة غير سرية). لا تضع مفتاح API في متغيرات البيئة. */
  readonly VITE_DEFAULT_MODEL?: string;
}
