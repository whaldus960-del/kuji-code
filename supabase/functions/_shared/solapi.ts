/**
 * 포코코드 주문 자동화 — 솔라피 메시지 발송 모듈 (네이버 스마트알림 = NSA 전용)
 *
 * ── 1차 자동화 방침 (2026-12-17 정정 반영) ───────────────────────────────────
 *   · 채널은 **네이버 스마트알림(NSA) 단독**. 문자(SMS/LMS) 대체발송은 쓰지 않는다.
 *     사유: 솔라피 「국외 IP 문자발송 차단 대상 확대」(2026-12-11 공지) —
 *     2026-12-14 09:00 이후 발급한 API Key 는 국외 IP 에서 문자·대체발송이 차단되고,
 *     문자 권한 키는 공인 IP 등록이 필수인데 Supabase Edge Function 은 이그레스 IP 가
 *     고정이 아니다. Edge Function 에서 대체발송을 켜면 발송 자체가 거절된다.
 *   · 그래서 `naverOptions.disableSms: true` 를 **코드에 고정**한다(옵션으로 뺄 수 없게).
 *   · 실패하면 문자로 대체하지 않고 send_failed 로 남겨 관리자 화면에서 같은 코드로 재발송한다.
 *
 * ── 시크릿 (Supabase Edge Function Secrets — 코드·저장소·로그에 값 금지) ───────
 *   SOLAPI_API_KEY      : 솔라피 API Key
 *   SOLAPI_API_SECRET   : 솔라피 API Secret (요청마다 HMAC 서명 생성에만 사용)
 *   SOLAPI_DRY_RUN      : "1" 이면 실제 호출 없이 성공으로 응답(테스트용, 기본 꺼짐)
 *   (톡톡 ID·템플릿 ID·발신번호는 DB ck_settings 에서 관리자 화면으로 입력 —
 *    SOLAPI_TALK_ID / SOLAPI_TEMPLATE_ID / SOLAPI_FROM 환경변수는 만들지 않았다.)
 *
 * ── 확인된 API 형식 (솔라피 개발자문서, 2026-12 검색) ─────────────────────────
 *   POST https://api.solapi.com/messages/v4/send-many/detail
 *   Authorization: HMAC-SHA256 apiKey=<key>, date=<ISO8601>, salt=<12~64B 랜덤>, signature=<hex>
 *     signature = HMAC-SHA256(apiSecret, date + salt)  ·  요청마다 새 salt (재사용 금지, ±15분)
 *   body: { messages: [{ to, from?, type: "NSA", naverOptions: { talkId, templateId,
 *           disableSms, variables, buttons? } }], showMessageList: true }
 *   응답: { groupInfo, failedMessageList[], messageList[] }
 *     - failedMessageList 에 1건이라도 있으면 접수 실패
 *     - showMessageList:true 이면 messageList[0].messageId 가 메시지 ID
 *   ※ 응답의 상세 필드(failedMessageList.statusCode 등)는 실제 응답 샘플 1건으로
 *     확인 필요 — 아래 parseResponse 한 곳에서만 다룬다.
 */

import { hmacSha256Hex, randomHex } from "./crypto.ts";
import { sanitizeErrorText } from "./supabase.ts";
import type { NsaButton } from "./message.ts";

export const SOLAPI_API_BASE = "https://api.solapi.com";
export const SOLAPI_SEND_PATH = "/messages/v4/send-many/detail";
export const SOLAPI_TIMEOUT_MS = 12_000;

export interface SendNsaParams {
  /** 수신번호 — 숫자만 */
  to: string;
  talkId: string;
  templateId: string;
  variables: Record<string, string>;
  buttons?: NsaButton[];
  /** 발신번호(선택). NSA 는 from 없이도 보낼 수 있다(대체발송을 안 하므로). 등록된 번호만. */
  from?: string | null;
  apiKey: string;
  apiSecret: string;
  dryRun?: boolean;
  /** 테스트 주입용 */
  fetchImpl?: typeof fetch;
}

export interface SendResult {
  ok: boolean;
  channel: "smart_alert";
  providerMessageId: string | null;
  statusCode: string | null;
  errorCode: string | null;
  errorMessage: string | null;
  httpStatus: number | null;
  /** true 면 같은 요청을 자동 재시도하면 안 된다(결과 불명 타임아웃·설정 오류) */
  noRetry?: boolean;
}

function fail(
  errorCode: string,
  errorMessage: string,
  extra: Partial<SendResult> = {},
): SendResult {
  return {
    ok: false,
    channel: "smart_alert",
    providerMessageId: null,
    statusCode: null,
    errorCode,
    errorMessage: sanitizeErrorText(errorMessage, 300),
    httpStatus: null,
    ...extra,
  };
}

/** 솔라피 HMAC Authorization 헤더 (문서 확인된 형식) */
export async function buildSolapiAuthHeader(
  apiKey: string,
  apiSecret: string,
  now: Date = new Date(),
): Promise<string> {
  const date = now.toISOString();
  const salt = randomHex(16); // 32자 16바이트 → 12~64바이트 제약 충족
  const signature = await hmacSha256Hex(apiSecret, date + salt);
  return `HMAC-SHA256 apiKey=${apiKey}, date=${date}, salt=${salt}, signature=${signature}`;
}

function last4Of(to: string): string {
  const d = String(to ?? "").replace(/[^0-9]/g, "");
  return d.length >= 4 ? d.slice(-4) : "????";
}

/**
 * NSA 발송. 문자 대체발송 없음(disableSms:true 고정).
 * 실패해도 예외를 던지지 않고 SendResult{ok:false} 로 돌려준다(워커가 기록·재시도 판단).
 */
export async function sendSmartAlert(params: SendNsaParams): Promise<SendResult> {
  const to = String(params.to ?? "").replace(/[^0-9]/g, "");
  const talkId = String(params.talkId ?? "").trim();
  const templateId = String(params.templateId ?? "").trim();

  if (!to) return fail("no_phone", "수신번호 없음", { noRetry: true });
  if (!/^[0-9]{8,15}$/.test(to)) return fail("bad_phone", "수신번호 형식 오류", { noRetry: true });
  if (!talkId || !templateId) {
    return fail("missing_config", "톡톡 ID 또는 템플릿 ID 미설정", { noRetry: true });
  }
  if (!params.dryRun && (!params.apiKey || !params.apiSecret)) {
    return fail("missing_api_key", "솔라피 API 키 미설정", { noRetry: true });
  }

  // ── 요청 본문 ──────────────────────────────────────────────────────────────
  // naverOptions.disableSms 는 항상 true — 문자 대체발송 없음(국외 IP 차단). 옵션으로 빼지 않는다.
  const naverOptions: Record<string, unknown> = {
    talkId,
    templateId,
    disableSms: true,
    variables: params.variables,
  };
  if (params.buttons && params.buttons.length) naverOptions.buttons = params.buttons;

  const message: Record<string, unknown> = { to, type: "NSA", naverOptions };
  if (params.from && String(params.from).trim()) message.from = String(params.from).trim();

  const body = { messages: [message], showMessageList: true };

  if (params.dryRun) {
    // 실제 호출 없음 — 로그에는 뒷4자리만.
    console.log(`[solapi:dryrun] NSA to=****${last4Of(to)} template=${templateId} vars=${Object.keys(params.variables).length}`);
    return {
      ok: true,
      channel: "smart_alert",
      providerMessageId: `DRYRUN-${templateId.slice(0, 12)}`,
      statusCode: "2000",
      errorCode: null,
      errorMessage: null,
      httpStatus: 200,
    };
  }

  const authHeader = await buildSolapiAuthHeader(params.apiKey, params.apiSecret);
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), SOLAPI_TIMEOUT_MS);
  const doFetch = params.fetchImpl ?? fetch;

  let res: Response;
  try {
    res = await doFetch(SOLAPI_API_BASE + SOLAPI_SEND_PATH, {
      method: "POST",
      headers: {
        Authorization: authHeader,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
      signal: ctl.signal,
    });
  } catch (e) {
    clearTimeout(timer);
    const aborted = e instanceof Error && (e.name === "AbortError" || /abort/i.test(e.message));
    if (aborted) {
      // 결과 불명(발송됐을 수도 있음) → 자동 재시도 금지. 관리자가 발송 내역 확인 후 판단.
      return fail("timeout", "솔라피 응답 시간 초과 — 발송 여부 확인 필요", { noRetry: true });
    }
    return fail("network_error", `솔라피 연결 실패: ${sanitizeErrorText(e, 120)}`);
  }

  const httpStatus = res.status;
  let json: Record<string, unknown> | null = null;
  const text = await res.text().catch(() => "");
  clearTimeout(timer);
  try {
    json = text ? (JSON.parse(text) as Record<string, unknown>) : null;
  } catch {
    json = null;
  }

  // 실패 목록이 있으면 접수 실패 (1건만 보내므로 하나라도 있으면 실패)
  const failed = Array.isArray(json?.failedMessageList)
    ? (json!.failedMessageList as Array<Record<string, unknown>>)
    : [];
  if (failed.length > 0) {
    const f = failed[0] ?? {};
    const errCode = sanitizeErrorText(
      f.statusCode ?? f.errorCode ?? `http_${httpStatus}`,
      60,
    );
    const errMsg = sanitizeErrorText(
      f.statusMessage ?? f.errorMessage ?? "솔라피 접수 실패",
      300,
    );
    // noRetry 판단: 인증·설정·수신번호류(4xx/특정 코드)는 재시도해도 같다.
    const noRetry =
      httpStatus === 400 ||
      httpStatus === 401 ||
      httpStatus === 403 ||
      /^(3|4)\d{3}$/.test(String(f.statusCode ?? ""));
    return fail(errCode || "failed", errMsg || "솔라피 접수 실패", {
      httpStatus,
      statusCode: f.statusCode != null ? String(f.statusCode) : null,
      noRetry,
    });
  }

  if (!res.ok) {
    const errCode = sanitizeErrorText(
      json?.errorCode ?? json?.code ?? `http_${httpStatus}`,
      60,
    );
    const errMsg = sanitizeErrorText(
      json?.errorMessage ?? json?.message ?? `솔라피 HTTP ${httpStatus}`,
      300,
    );
    const noRetry = httpStatus >= 400 && httpStatus < 500 && httpStatus !== 429;
    return fail(errCode || `http_${httpStatus}`, errMsg || "솔라피 요청 실패", {
      httpStatus,
      noRetry,
    });
  }

  // 성공 — messageList[0].messageId (showMessageList:true)
  const list = Array.isArray(json?.messageList)
    ? (json!.messageList as Array<Record<string, unknown>>)
    : [];
  const first = list[0] ?? {};
  const statusCode = first.statusCode != null ? String(first.statusCode) : null;
  const providerMessageId = first.messageId != null ? String(first.messageId) : null;

  // messageList 의 statusCode 가 성공(2000) 이 아닌 경우 방어
  if (statusCode && !/^2\d{3}$/.test(statusCode)) {
    return fail(statusCode, String(first.statusMessage ?? "솔라피 접수 실패"), {
      httpStatus,
      statusCode,
      noRetry: /^4\d{3}$/.test(statusCode),
    });
  }

  return {
    ok: true,
    channel: "smart_alert",
    providerMessageId,
    statusCode,
    errorCode: null,
    errorMessage: null,
    httpStatus: httpStatus ? httpStatus : 200,
  };
}
