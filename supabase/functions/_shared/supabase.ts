/**
 * 포코코드 주문 자동화 — Supabase REST(PostgREST) 얇은 클라이언트 (service_role 전용)
 *
 * · 키는 Edge Function 시크릿 SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY 에서만 읽는다.
 *   (SUPABASE_SERVICE_ROLE_KEY 는 절대 프론트엔드·로그·저장소로 나가지 않는다.)
 * · 01-tables.sql 에서 신규 테이블은 anon/authenticated 권한을 회수했고 service_role 만 접근한다.
 * · 오류 문자열에는 전화번호 원문이 섞일 수 있으므로 sanitizeErrorText 를 거쳐 저장·로그한다.
 */

export class SbError extends Error {
  status: number;
  retryable: boolean;
  constructor(message: string, status = 0, retryable = false) {
    super(message);
    this.name = "SbError";
    this.status = status;
    this.retryable = retryable;
  }
}

export function sbEnv(getEnv: (k: string) => string | undefined = (k) => Deno.env.get(k)): {
  url: string;
  key: string;
} {
  const url = (getEnv("SUPABASE_URL") ?? "").replace(/\/+$/, "");
  const key = getEnv("SUPABASE_SERVICE_ROLE_KEY") ?? "";
  if (!url || !key) throw new Error("SUPABASE_URL_or_SERVICE_ROLE_KEY_missing");
  return { url, key };
}

/** 오류·로그 문자열 정리 — 7자리 이상 연속 숫자(전화번호·긴 식별자)를 가리고 300자로 자른다 */
export function sanitizeErrorText(s: unknown, max = 300): string {
  let out = String(s ?? "")
    .replace(/\d{7,}/g, "***")
    .replace(/[\r\n\t]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (out.length > max) out = out.slice(0, max - 1) + "…";
  return out;
}

function headers(key: string, extra?: Record<string, string>): Record<string, string> {
  return {
    apikey: key,
    Authorization: `Bearer ${key}`,
    "Content-Type": "application/json",
    ...(extra ?? {}),
  };
}

async function readBody(res: Response): Promise<string> {
  try {
    return await res.text();
  } catch {
    return "";
  }
}

/** PostgREST RPC 호출 (POST /rest/v1/rpc/<fn>) */
export async function rpc<T = unknown>(
  fn: string,
  args: Record<string, unknown> = {},
  getEnv: (k: string) => string | undefined = (k) => Deno.env.get(k),
): Promise<T> {
  const { url, key } = sbEnv(getEnv);
  let res: Response;
  try {
    res = await fetch(`${url}/rest/v1/rpc/${fn}`, {
      method: "POST",
      headers: headers(key),
      body: JSON.stringify(args ?? {}),
    });
  } catch (e) {
    throw new SbError(`rpc ${fn} network_error ${sanitizeErrorText(e)}`, 0, true);
  }
  const text = await readBody(res);
  if (!res.ok) {
    // 4xx 는 우리 입력 문제, 5xx/429 는 재시도 가능
    const retryable = res.status >= 500 || res.status === 429;
    throw new SbError(
      `rpc ${fn} HTTP ${res.status} ${sanitizeErrorText(text, 200)}`,
      res.status,
      retryable,
    );
  }
  if (!text) return null as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    throw new SbError(`rpc ${fn} bad_json_response`, res.status, true);
  }
}

export interface InsertOptions {
  onConflict?: string;
  ignoreDuplicates?: boolean;
  select?: string;
}

/** 테이블 INSERT (POST /rest/v1/<table>). 기본은 return=representation */
export async function insertRows<T = Record<string, unknown>>(
  table: string,
  rows: Record<string, unknown> | Record<string, unknown>[],
  opts: InsertOptions = {},
  getEnv: (k: string) => string | undefined = (k) => Deno.env.get(k),
): Promise<T[]> {
  const { url, key } = sbEnv(getEnv);
  const qs = new URLSearchParams();
  if (opts.select) qs.set("select", opts.select);
  if (opts.onConflict) qs.set("on_conflict", opts.onConflict);
  const prefer: string[] = ["return=representation"];
  if (opts.ignoreDuplicates) prefer.push("resolution=ignore-duplicates");
  let res: Response;
  try {
    res = await fetch(`${url}/rest/v1/${table}${qs.toString() ? "?" + qs : ""}`, {
      method: "POST",
      headers: headers(key, { Prefer: prefer.join(",") }),
      body: JSON.stringify(Array.isArray(rows) ? rows : [rows]),
    });
  } catch (e) {
    throw new SbError(`insert ${table} network_error ${sanitizeErrorText(e)}`, 0, true);
  }
  const text = await readBody(res);
  if (!res.ok) {
    throw new SbError(
      `insert ${table} HTTP ${res.status} ${sanitizeErrorText(text, 200)}`,
      res.status,
      res.status >= 500 || res.status === 429,
    );
  }
  if (!text) return [];
  try {
    return JSON.parse(text) as T[];
  } catch {
    return [];
  }
}

/** 테이블 SELECT. filter 는 PostgREST 필터 문자열 그대로 (예: `id=eq.5&select=*`) */
export async function getRows<T = Record<string, unknown>>(
  table: string,
  filter: string,
  getEnv: (k: string) => string | undefined = (k) => Deno.env.get(k),
): Promise<T[]> {
  const { url, key } = sbEnv(getEnv);
  let res: Response;
  try {
    res = await fetch(`${url}/rest/v1/${table}?${filter}`, {
      method: "GET",
      headers: headers(key),
    });
  } catch (e) {
    throw new SbError(`select ${table} network_error ${sanitizeErrorText(e)}`, 0, true);
  }
  const text = await readBody(res);
  if (!res.ok) {
    throw new SbError(
      `select ${table} HTTP ${res.status} ${sanitizeErrorText(text, 200)}`,
      res.status,
      res.status >= 500 || res.status === 429,
    );
  }
  if (!text) return [];
  try {
    return JSON.parse(text) as T[];
  } catch {
    return [];
  }
}

/** 테이블 PATCH. filter 예: `id=eq.5&process_status=in.(received,error)` */
export async function patchRows<T = Record<string, unknown>>(
  table: string,
  filter: string,
  patch: Record<string, unknown>,
  getEnv: (k: string) => string | undefined = (k) => Deno.env.get(k),
): Promise<T[]> {
  const { url, key } = sbEnv(getEnv);
  let res: Response;
  try {
    res = await fetch(`${url}/rest/v1/${table}?${filter}`, {
      method: "PATCH",
      headers: headers(key, { Prefer: "return=representation" }),
      body: JSON.stringify(patch),
    });
  } catch (e) {
    throw new SbError(`patch ${table} network_error ${sanitizeErrorText(e)}`, 0, true);
  }
  const text = await readBody(res);
  if (!res.ok) {
    throw new SbError(
      `patch ${table} HTTP ${res.status} ${sanitizeErrorText(text, 200)}`,
      res.status,
      res.status >= 500 || res.status === 429,
    );
  }
  if (!text) return [];
  try {
    return JSON.parse(text) as T[];
  } catch {
    return [];
  }
}

/** ck_setting(p_key) 읽기 — 없거나 오류면 null */
export async function safeSetting(
  keyName: string,
  getEnv: (k: string) => string | undefined = (k) => Deno.env.get(k),
): Promise<string | null> {
  try {
    const v = await rpc<string | null>("ck_setting", { p_key: keyName }, getEnv);
    return v === null || v === undefined || String(v).trim() === "" ? null : String(v).trim();
  } catch (e) {
    console.warn(`[supabase] ck_setting(${keyName}) failed: ${sanitizeErrorText(e)}`);
    return null;
  }
}
