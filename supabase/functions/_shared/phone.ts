/**
 * 포코코드 주문 자동화 — 수신번호 암호화/복호화 (AES-256-GCM)
 *
 * ── 저장 형식 (ck_orders.buyer_phone_enc bytea) ──────────────────────────────
 *   [0]       버전 = 0x01 (앞으로 키 교체·형식 변경 대비)
 *   [1..12]   IV 12바이트 (암호화할 때마다 랜덤)
 *   [13..]    암호문 + GCM 인증태그(16바이트)
 *   → 바이너리 그대로 bytea 에 넣는다. PostgREST 로는 "\x<hex>" 문자열로 오간다.
 *
 * ── 키 (Supabase Edge Function 시크릿) ───────────────────────────────────────
 *   PHONE_ENC_KEY = 32바이트(256비트) 키. 아래 두 형식 중 하나를 받는다.
 *     · base64 44자 (예: `openssl rand -base64 32`)   ← 권장
 *     · 16진수 64자
 *   값은 저장소·코드·로그·관리자 화면 어디에도 적지 않는다.
 *
 * ── 회전 ─────────────────────────────────────────────────────────────────────
 *   버전 바이트(0x01)가 있어, 키를 바꿀 때는 "새 키(예: PHONE_ENC_KEY_NEXT)로
 *   기존 행을 다시 암호화하는 배치 → 키 교체" 순서로 올리면 된다.
 *   phone_retention_days(기본 30일)가 지난 행은 파기 대상이므로(phone_purged_at)
 *   자연 소멸하는 범위를 기다리는 방법도 있다. 이번 단계에는 회전 배치를 넣지 않았다.
 *
 * ── 로그 규칙 ────────────────────────────────────────────────────────────────
 *   평문 번호는 절대 console.log / 오류 메시지 / DB text 컬럼에 넣지 않는다.
 *   화면·로그에는 뒷4자리(maskPhone)만 쓴다.
 */

import { base64ToUint8, bytesToHex, hexToBytes, utf8 } from "./crypto.ts";

const VERSION_AES_GCM_V1 = 1;
const IV_LEN = 12;

function parseKey(raw: string | null | undefined): Uint8Array {
  const v = String(raw ?? "").trim();
  if (!v) throw new Error("PHONE_ENC_KEY_missing");
  let bytes: Uint8Array;
  if (/^[0-9a-fA-F]{64}$/.test(v)) bytes = hexToBytes(v);
  else bytes = base64ToUint8(v);
  if (bytes.length !== 32) throw new Error("PHONE_ENC_KEY_must_be_32_bytes");
  return bytes;
}

async function importKey(raw: string | null | undefined): Promise<CryptoKey> {
  const bytes = parseKey(raw);
  return await crypto.subtle.importKey("raw", bytes as BufferSource, { name: "AES-GCM" }, false, [
    "encrypt",
    "decrypt",
  ]);
}

/** 입력된 번호 문자열을 숫자만 남긴다. +82 로 시작하면 0 으로 바꾼다. 비면 null. */
export function normalizePhone(raw: string | number | null | undefined): string | null {
  if (raw === null || raw === undefined) return null;
  let s = String(raw).trim();
  if (!s) return null;
  s = s.replace(/[\s\-().]/g, "");
  if (s.startsWith("+82")) s = "0" + s.slice(3);
  const digits = s.replace(/[^0-9]/g, "");
  if (!digits) return null;
  return digits.slice(0, 20);
}

export function last4Of(phone: string | null | undefined): string | null {
  if (!phone) return null;
  const digits = String(phone).replace(/[^0-9]/g, "");
  if (digits.length < 4) return null;
  return digits.slice(-4);
}

/** 휴대폰 형식(010/011/016/017/018/019). 안심번호(050x)·해외·유선이면 false */
export function isMobilePhone(phone: string | null | undefined): boolean {
  return /^01[016789][0-9]{7,8}$/.test(String(phone ?? "").replace(/[^0-9]/g, ""));
}

/** 050x 안심번호 여부 — 발송 가능 여부는 확인 필요(2-3단계 메모 §8 #6) */
export function isSafeNumber(phone: string | null | undefined): boolean {
  return /^050[0-9]/.test(String(phone ?? "").replace(/[^0-9]/g, ""));
}

/** 화면·로그 표시용 마스킹. 전체 번호를 모르면 뒷4자리만 표시한다. */
export function maskPhone(last4: string | null | undefined): string {
  return last4 && /^[0-9]{4}$/.test(last4) ? `***-****-${last4}` : "(번호 없음)";
}

/**
 * 평문(숫자만) → AES-256-GCM 암호문 바이트.
 * 반환: [version 1B][iv 12B][ciphertext+tag]
 */
export async function encryptPhone(
  plain: string,
  keyRaw: string | null | undefined = Deno.env.get("PHONE_ENC_KEY"),
): Promise<Uint8Array> {
  const phone = normalizePhone(plain);
  if (!phone) throw new Error("phone_empty");
  const key = await importKey(keyRaw);
  const iv = new Uint8Array(IV_LEN);
  crypto.getRandomValues(iv);
  const ct = new Uint8Array(
    await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv as BufferSource }, key, utf8(phone)),
  );
  const out = new Uint8Array(1 + IV_LEN + ct.length);
  out[0] = VERSION_AES_GCM_V1;
  out.set(iv, 1);
  out.set(ct, 1 + IV_LEN);
  return out;
}

/** 암호문 바이트 → 평문(숫자만). 키가 틀리거나 손상되면 예외. */
export async function decryptPhone(
  blob: Uint8Array,
  keyRaw: string | null | undefined = Deno.env.get("PHONE_ENC_KEY"),
): Promise<string> {
  if (blob.length < 1 + IV_LEN + 16) throw new Error("phone_blob_too_short");
  if (blob[0] !== VERSION_AES_GCM_V1) throw new Error("phone_blob_unknown_version");
  const key = await importKey(keyRaw);
  const iv = blob.subarray(1, 1 + IV_LEN);
  const ct = blob.subarray(1 + IV_LEN);
  const plain = await crypto.subtle.decrypt(
    { name: "AES-GCM", iv: iv as BufferSource },
    key,
    ct as BufferSource,
  );
  return new TextDecoder().decode(plain);
}

/** bytea → PostgREST 가 보내는 값. "\x..." 16진 문자열로 넘긴다. */
export function toPgBytea(bytes: Uint8Array): string {
  return "\\x" + bytesToHex(bytes);
}

/**
 * PostgREST / JSONB 에서 받은 bytea 값을 Uint8Array 로.
 * 보통 "\x..." 16진 문자열이지만, base64 문자열로 오는 경우도 방어한다.
 */
export function fromPgBytea(v: unknown): Uint8Array | null {
  if (v === null || v === undefined) return null;
  if (v instanceof Uint8Array) return v;
  if (Array.isArray(v)) {
    // bytea 가 숫자 배열 [1,2,...] 로 오는 경우(드묾)
    return new Uint8Array(v.map((x) => Number(x) & 0xff));
  }
  const s = String(v).trim();
  if (!s) return null;
  if (s.startsWith("\\x") || s.startsWith("\\X")) return hexToBytes(s);
  if (/^[0-9a-fA-F]+$/.test(s) && s.length % 2 === 0) return hexToBytes(s);
  try {
    return base64ToUint8(s);
  } catch {
    return null;
  }
}
